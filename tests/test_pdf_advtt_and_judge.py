"""Elsevier font names must not be treated as code, and a bad Grok answer must not
wipe a report or be labeled a judged review. No network.

    python3 tests/test_pdf_advtt_and_judge.py
"""
import json, os, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import pdf_extract as P
import pipeline as PL
import ai_judge as AJ
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter


def check_fonts():
    assert not P.is_mono_family("AdvTT6120e2aa"), "AdvTT hex name is body text"
    assert not P.is_mono_family("JDYDRV+AdvTT6120e2aa")
    assert not P.is_mono_family("YUPMBS+AdvTT50a2f13e.I")
    assert not P.is_mono_family("PMMSUU+AdvTTb8864ccf.B")
    assert P.is_italic_family("AdvTT50a2f13e.I")
    assert not P.is_bold_family("AdvTT50a2f13e.I")
    assert P.is_bold_family("AdvTTb8864ccf.B")
    assert not P.is_italic_family("AdvTTb8864ccf.B")
    assert P.is_mono_family("Courier")
    assert P.is_mono_family("CMTT10")
    assert not P.is_mono_family("Times-Roman")
    # a normal paper keeps most of its sentences, so this is not a failed read
    assert not P.extraction_is_poor(60000, int(60000 * 0.44), 24, 200)
    # Elsevier-style: almost every character dropped, almost no sentences left
    assert P.extraction_is_poor(80000, 80, 12, 1)


def check_empty_pdf():
    tmp = tempfile.mkdtemp(prefix="ra_empty_")
    path = os.path.join(tmp, "scan.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    c.rect(72, 400, 400, 200, fill=1, stroke=0)
    c.save()
    try:
        PL.run(path, outdir=os.path.join(tmp, "out"))
        raise SystemExit("a picture PDF must not become a 0/0/0 report")
    except P.PdfReadError as e:
        assert "scan" in str(e).lower() or "pictures" in str(e).lower(), e


def _raise(message):
    def send(payload):
        raise AJ.JudgeError(message)
    return send


def check_judge():
    tmp = tempfile.mkdtemp(prefix="ra_judge_")
    src = os.path.join(tmp, "sample_meeting.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)
    out = os.path.join(tmp, "out")

    try:
        PL.run(src, outdir=out + "_auth", api_key="xai-test", transport=_raise("Grok didn't accept the key."))
        raise SystemExit("a rejected key must not produce a report")
    except AJ.JudgeError as e:
        assert "didn't accept the key" in str(e), e

    try:
        PL.run(src, outdir=out + "_model", api_key="xai-test", transport=_raise("Grok model not found. Try grok-4.7, or type another name under Model."))
        raise SystemExit("a missing model must not produce a report")
    except AJ.JudgeError as e:
        assert "model not found" in str(e).lower(), e

    assert "didn't accept the key" in AJ.plain_api_error(401, "Incorrect API key provided")
    assert "model not found" in AJ.plain_api_error(404, "The model grok-nope does not exist").lower()
    assert "busy" in AJ.plain_api_error(429, "rate limit").lower()

    def bad_json(payload):
        return {"choices": [{"message": {"content": "this is not json at all"}}]}

    res = PL.run(src, outdir=out + "_bad", api_key="xai-test", transport=bad_json)
    assert res["judged"] is False, res
    assert res["stats"]["assertions"] > 0, res
    assert "could not be read" in " ".join(res["notes"]).lower()

    def all_x(payload):
        user = payload["messages"][-1]["content"]
        if "Assertions in order" in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        m = re.search(r"these sentence ids: ([0-9, ]+)\.", user)
        sids = [int(x) for x in m.group(1).split(",") if x.strip()] if m else []
        dec = [{"sid": s, "s": "X"} for s in sids]
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}

    res = PL.run(src, outdir=out + "_wipe", api_key="xai-test", transport=all_x)
    assert res["judged"] is False, res
    assert res["stats"]["assertions"] > 0, "judging must not wipe every claim"
    assert "removed every claim" in " ".join(res["notes"]).lower()


def main():
    check_fonts()
    check_empty_pdf()
    check_judge()
    print("OK: AdvTT fonts stay body text, empty PDFs do not become a zero report, and a bad Grok answer is not called judged.")


if __name__ == "__main__":
    main()
