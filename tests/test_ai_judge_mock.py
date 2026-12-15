"""Offline test of the AI judging step. No API key and no network: a fake Grok answer is built from the first guess.

    python3 tests/test_ai_judge_mock.py
"""
import json, os, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pipeline as PL
import reason_types as RT


def fake_transport(analysis_holder):
    calls = {"batch": 0, "summary": 0}
    def send(payload):
        user = payload["messages"][-1]["content"] if len(payload["messages"]) == 2 else payload["messages"][1]["content"]
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "Topics and the main points, with locations taken from the input."})}}]}
        if "Recheck these orphaned assertions." in user:
            sids = [int(x) for x in re.findall(r"^\[(\d+)\] ", user, re.M)]
            dec = [{"sid": s, "s": "O", "n": "Still no reason."} for s in sids]
            return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}
        if "Assertions in order" in user:
            calls["summary"] += 1
            sig = {k: {"v": "partly", "ex": "example (sid 1)"} for k in ("1", "2", "3R", "4R", "5", "6")}
            ans = {"overall": {"signals": sig, "assessment": "Test assessment.",
                               "strength": "{supported} of {assertions} assertions ({supportedPct}%) have a reason.",
                               "suggestions": ["Test suggestion."], "questions": ["Test question?"]}}
            return {"choices": [{"message": {"content": json.dumps(ans)}}]}
        calls["batch"] += 1
        if calls["batch"] == 1:   # first answer is broken on purpose: the judge must retry once
            return {"choices": [{"message": {"content": "not json at all"}}]}
        sids = [int(x) for x in re.search(r"these sentence ids: ([\d, ]+)\.", user).group(1).split(",")]
        with open(analysis_holder["path"], encoding="utf-8") as f:
            by = {r["sid"]: r for r in json.load(f)["records"]}
        out = []
        for s in sids:
            r = by[s]
            if r["status"] == "argument":
                t = r.get("type") if r.get("type") in RT.TYPE_NAMES else "Definition"
                d = {"sid": s, "s": "S", "t": t, "k": r.get("keyword", ""), "w": "Test decision."}
                if r.get("reasonSid"): d["rs"] = [r["reasonSid"]]
            elif r["status"] == "reason":
                d = {"sid": s, "s": "R", "of": r["reasonOf"]}
            else:
                d = {"sid": s, "s": "O", "n": "Test orphan."}
            out.append(d)
        return {"choices": [{"message": {"content": json.dumps({"decisions": out})}}]}
    return send, calls


def main():
    tmp = tempfile.mkdtemp(prefix="ra_test_")
    try:
        src = os.path.join(tmp, "sample_meeting.txt")
        shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)
        holder = {"path": os.path.join(tmp, "out", "sample_meeting_analysis.json")}
        send, calls = fake_transport(holder)
        res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="not-a-real-key", progress=print, transport=send)
        assert res["judged"], "expected a judged report"
        assert os.path.getsize(res["pdf"]) > 10000, "judged PDF is missing or empty"
        assert res["stats"]["totalsOk"], "totals do not add up"
        assert res["missing"] == 0, f"{res['missing']} sentences without a decision"
        assert calls["batch"] == 2 and calls["summary"] == 1, calls
        s = res["stats"]
        assert s["supported"] + s["orphaned"] == s["assertions"]
        print(f"OK: judged report with {s['assertions']} assertions, {s['supported']} supported, {s['orphaned']} orphaned; totals add up.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
