"""Abstract exclusion, nearby-support rules, and concurrent recheck. No network.

    python3 tests/test_nearby_speed_abstract.py
"""
import json, os, re, shutil, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import pipeline as PL
import reason_analyzer as RA
import report_pdf as RP
import app as APP


def _words(n, token):
    return (f"{token} is mentioned here as a plain description without a reason. " * ((n // 8) + 1)).strip()


def _claims(recs):
    return [r["text"] for r in recs if r["status"] in ("argument", "orphan")]


def check_abstract():
    tmp = tempfile.mkdtemp(prefix="ra_abs_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("Abstract\n\n" + _words(60, "bluelamp") + "\n\nIntroduction\n\n"
                "The lamp stays on the desk because the cord is short.\n")
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=True, write_pdf=True, quiet=True)
    claims = " ".join(_claims(result["records"]))
    assert "bluelamp" not in claims
    assert any(r.get("skipReason") == "abstract" and "bluelamp" in r["text"] for r in result["records"])
    assert "cord is short" in claims
    assert any("the abstract" in n.lower() for n in result["notes"])
    batches = [open(p, encoding="utf-8").read() for p in _out["review"]["batches"]]
    assert batches and any("section:" in b for b in batches)
    assert "bluelamp" not in "\n".join(batches)

    plain = os.path.join(tmp, "plain.txt")
    with open(plain, "w", encoding="utf-8") as f:
        f.write("People stored the spare chairs in the hall. The hall was already full of boxes.\n\n"
                "The team moved the chairs because the hall was full.\n")
    result2, _ = RA.analyze(plain, os.path.join(tmp, "plainout"), review=False, write_pdf=False, quiet=True)
    assert not any("abstract" in n.lower() for n in result2["notes"])
    assert any("spare chairs" in t for t in _claims(result2["records"]))

    two = os.path.join(tmp, "two.txt")
    with open(two, "w", encoding="utf-8") as f:
        f.write(_words(50, "bluelamp") + "\n\n" + _words(50, "oaktables") + "\n\nIntroduction\n\n"
                "The lamp stays on the desk because the cord is short.\n")
    result3, _ = RA.analyze(two, os.path.join(tmp, "twoout"), review=False, write_pdf=False, quiet=True)
    assert not any("the abstract was left out" in n.lower() for n in result3["notes"])
    joined = " ".join(_claims(result3["records"]))
    assert "bluelamp" in joined and "oaktables" in joined

    talk = os.path.join(tmp, "talk.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), talk)
    result4, _ = RA.analyze(talk, os.path.join(tmp, "talkout"), review=False, write_pdf=False, quiet=True)
    assert result4["meta"]["isTranscript"]
    assert not any("the abstract was left out" in n.lower() for n in result4["notes"])


def check_rules():
    text = AJ.system_prompt()
    for phrase in ("same paragraph", "immediately before or after", "see Section 4", "Introduction", "stays O"):
        assert phrase in text, phrase
    guide = open(os.path.join(os.path.dirname(HERE), "REVIEW_GUIDE.md"), encoding="utf-8").read()
    for phrase in ("same paragraph", "see Section 4", "Conclusion or Discussion", "stays an orphan"):
        assert phrase in guide, phrase
    prompt = AJ.recheck_prompt([{"kind": "orphan", "text": "[1] p. 2 ¶ 1 section: Results A claim."}], "An outline.")
    for phrase in ("same paragraph", "see Section 4", "stays O", "Do not mark a body claim supported merely"):
        assert phrase in prompt, phrase
    assert "supported anywhere in the document" not in prompt
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_recheck_parallel_and_backoff():
    records = [{"sid": i, "unitId": i, "status": "orphan", "text": f"Claim {i} stands alone today.",
                "location": f"p. 1 ¶ {i}", "section": "Results"} for i in range(1, 13)]
    decisions = {i: {"sid": i, "s": "O", "n": "No reason."} for i in range(1, 13)}
    state = {"cur": 0, "max": 0}
    lock = threading.Lock()

    def send(payload):
        user = payload["messages"][-1]["content"]
        if "Recheck these orphaned assertions." not in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        with lock:
            state["cur"] += 1
            state["max"] = max(state["max"], state["cur"])
        time.sleep(0.25)
        with lock:
            state["cur"] -= 1
        sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
        dec = [{"sid": s, "s": "O", "n": "No."} for s in sids]
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}

    t0 = time.time()
    _accepted, n = AJ.recheck_orphans(records, decisions, "Outline of results.", "k", "grok-4.3", send, workers=2)
    elapsed = time.time() - t0
    assert n == 12
    assert state["max"] == 2, state
    assert elapsed < 0.45, elapsed

    sleeps = []
    calls = {"n": 0}
    orig = AJ.time.sleep

    def send_limit(payload):
        calls["n"] += 1
        if calls["n"] == 1:
            raise AJ.JudgeError("Grok was busy. Wait a moment and try again.", code=429)
        return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}

    try:
        AJ.time.sleep = lambda s: sleeps.append(s)
        AJ.chat([{"role": "user", "content": "hi"}], "k", transport=send_limit)
    finally:
        AJ.time.sleep = orig
    assert calls["n"] == 2, calls
    assert sleeps and sleeps[0] >= 1


def check_recheck_fallback():
    tmp = tempfile.mkdtemp(prefix="ra_fb_")
    src = os.path.join(tmp, "sample_meeting.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)

    def send(payload):
        user = payload["messages"][-1]["content"]
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "Topics only."})}}]}
        if "Recheck these orphaned assertions." in user:
            raise AJ.JudgeError("Grok was busy. Wait a moment and try again.", code=429)
        if "Assertions in order" in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
        dec = [{"sid": s, "s": "O", "n": "No reason."} for s in sids]
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}

    # The busy error is retried inside chat, so a recheck that always fails must keep failing.
    def always_busy(payload):
        user = payload["messages"][-1]["content"]
        if "Recheck these orphaned assertions." in user:
            raise AJ.JudgeError("Grok was busy. Wait a moment and try again.", code=429)
        return send(payload)

    orig = AJ.time.sleep
    AJ.time.sleep = lambda s: None
    try:
        res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", model="grok-4.3",
                     progress=lambda m: None, transport=always_busy)
    finally:
        AJ.time.sleep = orig
    assert res["judged"] is True
    assert any("did not finish" in n for n in res["notes"])


def main():
    check_abstract()
    check_rules()
    check_recheck_parallel_and_backoff()
    check_recheck_fallback()
    print("OK: abstracts are left out only when clear, nearby rules are in the prompts, and recheck runs within the cap.")


if __name__ == "__main__":
    main()
