"""First-pass examples, separate recheck slots, page controls, and cut-off words. No network.

    python3 tests/test_single_model_speed.py
"""
import json, os, re, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import pipeline as PL
import pdf_extract as PX
import reason_analyzer as RA
import report_pdf as RP
import app as APP


def check_examples_and_text():
    text = AJ.system_prompt()
    for phrase in ("The bulb runs hot.", "modeled on an old library lamp", "Rain is common in April",
                   "The switch is white"):
        assert phrase in text, phrase
    assert A.strip_run_in_label("Warm light: The desk lamp throws a wide pool of light.") == (
        "The desk lamp throws a wide pool of light.")
    assert A.strip_run_in_label("To keep a late reader awake, we want a warm bulb.") == (
        "To keep a late reader awake, we want a warm bulb.")
    kept = "The desk lamp throws a wide pool of light across the page."
    broken = "This frame mance gain, while the cord stays short and the room stays bright."
    assert not A.broken_fragment(broken)
    assert not A.broken_fragment(kept)
    assert not A.broken_fragment("The importance of a warm bulb is clear.")
    assert PX.join_broken_line("The frame shows a perfor", "mance gain today.") == "The frame shows a performance gain today."
    assert PX.join_broken_line("The lamp is bright", "mance gain today.") is None
    tmp = tempfile.mkdtemp(prefix="ra_label_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("Warm light: The desk lamp throws a wide pool of light across the page.\n\n"
                "This frame mance gain, while the cord stays short and the room stays bright.\n\n"
                "The shade is blue.\n")
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    claims = [r["text"] for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert any(t.startswith("The desk lamp throws") for t in claims), claims
    assert not any(t.lower().startswith("warm light") for t in claims)
    assert any("frame" in t and "gain" in t for t in claims)
    assert A.broken_fragment("mance")
    assert not A.broken_fragment("This frame mance gain, while the cord stays short and the room stays bright.")
    os.environ.pop("JUDGE_WORKERS", None)
    assert PL.worker_count() == 8
    assert PL.recheck_worker_count() == 4
    assert APP.effort_requested({}) == "low"
    assert APP.effort_requested({"effort": "high"}) == "high"
    assert APP.effort_requested({"effort": "max"}) == "low"
    assert APP.recheck_requested({}) is False
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_slots_effort_and_model():
    tmp = tempfile.mkdtemp(prefix="ra_slots_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("The desk lamp should stay warm because a late reader needs the light.\n\n"
                "The shade is blue.\n\n"
                "Rain is common in April.\n\n"
                "The cord is short.\n")
    spans = []
    efforts = []

    def send(payload):
        efforts.append(payload.get("reasoning_effort"))
        user = payload["messages"][-1]["content"]
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "A short note about a desk lamp."})}}]}
        if "Assertions in order" in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        kind = "recheck" if "Recheck these orphaned assertions." in user else "batch"
        t0 = time.time()
        if kind in ("recheck", "batch"):
            time.sleep(0.25)
        spans.append((kind, t0, time.time(), payload.get("model")))
        if kind == "recheck":
            sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
            dec = [{"sid": s, "s": "O", "n": "No."} for s in sids]
            return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}
        sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
        dec = [{"sid": s, "s": "O", "n": "No."} for s in sids]
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}

    os.environ["JUDGE_WORKERS"] = "1"
    os.environ["RECHECK_WORKERS"] = "1"
    try:
        res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", model="grok-4.3",
                     batch_size=2, progress=lambda m: None, transport=send, effort="medium")
    finally:
        os.environ.pop("JUDGE_WORKERS", None)
        os.environ.pop("RECHECK_WORKERS", None)
    assert res["judged"] is True
    batches = [s for s in spans if s[0] == "batch"]
    rechecks = [s for s in spans if s[0] == "recheck"]
    assert len(batches) >= 2 and rechecks, (len(batches), len(rechecks))

    def overlaps(a, b):
        return a[1] < b[2] and b[1] < a[2]

    first_recheck = min(r[1] for r in rechecks)
    first_pass = [b for b in batches if b[1] < first_recheck]
    assert first_pass and first_recheck >= max(b[2] for b in first_pass), "recheck waits until the first pass and the code checks finish"
    assert "medium" in efforts
    assert any(s[3] == "grok-4.7" for s in rechecks)
    text = re.sub(r"\s+", " ", subprocess.check_output(["pdftotext", "-layout", res["pdf"], "-"], text=True))
    assert "Thinking effort was medium." in text
    assert "rechecked by Grok (grok-4.7)" in text


def check_rate_limit_shrinks():
    pace = PL.Pace(4, "First pass")
    calls = {"n": 0}

    def send(payload):
        calls["n"] += 1
        if calls["n"] == 1:
            raise AJ.JudgeError("Grok was busy. Wait a moment and try again.", code=429)
        return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}

    orig = AJ.time.sleep
    AJ.time.sleep = lambda s: None
    try:
        AJ.chat([{"role": "user", "content": "hi"}], "k", transport=send, pace=pace)
    finally:
        AJ.time.sleep = orig
    assert calls["n"] == 2, calls
    assert pace.limit == 2, pace.limit


def main():
    check_examples_and_text()
    check_slots_effort_and_model()
    check_rate_limit_shrinks()
    print("OK: examples, separate recheck slots, effort, recheck model, and cut-off words.")


if __name__ == "__main__":
    main()
