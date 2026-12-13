"""The judged report names the model, and the judging prompt carries the short checklist. No network.

    python3 tests/test_judge_rules_and_model.py
"""
import json, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import pipeline as PL
import reason_analyzer as RA


def check_prompt():
    text = AJ.system_prompt()
    for phrase in (
        "Before marking any sentence O",
        "given in the assertion itself",
        "Do NOT truncate",
        "figure or table caption",
        "exclamation point",
        "This is a promising direction",
    ):
        assert phrase in text, phrase
    guide = open(os.path.join(os.path.dirname(HERE), "REVIEW_GUIDE.md"), encoding="utf-8").read()
    assert "Pre-orphan check" in guide
    assert "No lazy reason placeholders" in guide
    assert "Automation habit" in guide


def check_model_in_pdf():
    tmp = tempfile.mkdtemp(prefix="ra_model_")
    src = os.path.join(tmp, "sample_meeting.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)

    def send(payload):
        user = payload["messages"][-1]["content"]
        if "Assertions in order" in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
        dec = [{"sid": s, "s": "O", "n": "No reason is attached."} for s in sids]
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}

    res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", model="grok-4.3",
                 progress=lambda m: None, transport=send)
    assert res["judged"] is True
    text = subprocess.check_output(["pdftotext", "-layout", res["pdf"], "-"], text=True)
    assert "AI-judged report using Grok (grok-4.3)" in text, "model name missing from About this report"

    _result, free_out = RA.analyze(src, os.path.join(tmp, "free"), review=False, write_pdf=True, quiet=True)
    free = subprocess.check_output(["pdftotext", "-layout", free_out["pdf"], "-"], text=True)
    assert "This is the explicit-reason report:" in free
    assert "explicit-reason pass" not in free.lower()


def main():
    check_prompt()
    check_model_in_pdf()
    print("OK: judging checklist is in the prompt, and the report names the model that was used.")


if __name__ == "__main__":
    main()
