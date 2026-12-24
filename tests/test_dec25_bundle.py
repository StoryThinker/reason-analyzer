"""PDF joins, steps, page prompts, sentence counts, and Teams transcripts. No network.

    python3 tests/test_dec25_bundle.py
"""
import os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import app as APP
import reason_analyzer as RA
import report_pdf as RP
import review as RV
from reportlab.pdfbase import pdfmetrics


def _rec(sid, text, status="orphan", unit=1):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk",
            "location": f"p. 1 ¶ {sid}", "unitId": unit}


def check_pdf_and_counts():
    cleaned = A.clean_sentence("The system11 is ready and fully12,13 done.")[0]
    assert "system11" not in cleaned and "fully12" not in cleaned
    assert "system" in cleaned and "fully" in cleaned
    joined = A.clean_sentence("The sensor11reads the lamp.")[0]
    assert "sensor reads" in joined
    kept = A.clean_sentence("Use v1.8 and A0–A5 with GPT-4.")[0]
    assert "v1.8" in kept and "A0" in kept and "GPT-4" in kept
    html = (
        "<html><body><p>Key parts of the desk lamp.</p><ul>"
        + "".join(f"<li>Part {i} of the lamp stays in place</li>" for i in range(1, 16))
        + "</ul><p>The shade is wide enough for an open book.</p></body></html>"
    )
    tmp = tempfile.mkdtemp(prefix="ra25_")
    path = os.path.join(tmp, "lamp.html")
    open(path, "w").write(html)
    result, _ = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    assert result["meta"]["sentences"] >= result["stats"]["totalAssertions"]


def check_steps_and_because():
    steps = [
        _rec(1, "First, the sensor reads the signal from the lamp."),
        _rec(2, "At each cycle, the controller updates its state using the previous output."),
    ]
    RV.apply_decisions(steps, {
        1: {"sid": 1, "s": "S", "t": "Succession", "r": steps[0]["text"], "a": steps[0]["text"], "w": "Succession."},
        2: {"sid": 2, "s": "S", "t": "Succession", "r": steps[1]["text"], "a": steps[1]["text"], "w": "Succession."},
    })
    assert steps[1]["status"] == "argument" and steps[1]["type"] == "Succession"
    assert "sensor reads" in (steps[1].get("reason") or "")
    pair = [
        _rec(3, "Simple routines are not always bad."),
        _rec(4, "Habits save mental energy."),
    ]
    RV.apply_decisions(pair, {
        3: {"sid": 3, "s": "O", "n": "No reason."},
        4: {"sid": 4, "s": "O", "n": "No reason."},
    })
    assert pair[0]["status"] == "argument"
    assert pair[1]["status"] != "orphan"
    prompt = AJ.system_prompt()
    assert "Succession" in prompt and "inserting because" in prompt


def check_teams_and_report():
    vtt = (
        "WEBVTT\n\n"
        "00:00:01.000 --> 00:00:04.000\n"
        "<v Alex Kim>The desk lamp stays warm.</v>\n\n"
        "00:00:05.000 --> 00:00:08.000\n"
        "<v Blair Chen>The shade is blue.</v>\n"
    )
    parsed = A.parse_transcript(vtt, "teams.vtt")
    assert parsed["isTranscript"] is True
    assert parsed["speakers"] == ["Alex Kim", "Blair Chen"]
    assert all("<v" not in t["text"] and "</v>" not in t["text"] for t in parsed["turns"])
    docx = (
        "Alex Kim   0:03\n"
        "The desk lamp stays warm because a late reader needs the light.\n\n"
        "Blair Chen   0:08\n"
        "The shade is blue and the cord is short.\n"
    )
    talk = A.parse_transcript(docx, "teams.docx")
    assert talk["isTranscript"] is True
    assert "Alex Kim" in talk["speakers"] and "Blair Chen" in talk["speakers"]
    assert talk["turns"][0]["time"]
    line = "Recognize when defending existing beliefs (abduction) versus building understanding from evidence (induction)."
    assert line in RP.WHY
    width = pdfmetrics.stringWidth(line, "Times-Roman", 9.4)
    assert width <= RP.CW - 50, width
    tmp = tempfile.mkdtemp(prefix="ra25pdf_")
    src = os.path.join(tmp, "note.txt")
    open(src, "w").write("The desk lamp stays warm because a late reader needs the light.\n")
    result, out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
    text = subprocess.check_output(["pdftotext", "-layout", out["pdf"], "-"], text=True)
    assert line in text.replace("\n", " ")
    assert "(induction)." in text
    assert "Not reviewed in free report" in text
    assert "AI judging is needed to score these six traits." in text
    assert "Not reviewed." not in text


def check_page_and_busy():
    assert "Use link as source" in APP.PAGE
    assert "Pasted text only" in APP.PAGE
    assert "Open page in new tab" in APP.PAGE
    assert "rechecks unsupported claims" in APP.PAGE
    assert "confirm(" not in APP.PAGE
    assert APP.SHOW_CSV_DOWNLOAD is False
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False
    seen = []
    AJ.set_busy_hook(seen.append)
    calls = {"n": 0}
    def transport(payload):
        calls["n"] += 1
        if calls["n"] == 1:
            raise AJ.JudgeError("busy", code=429)
        return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}
    AJ.chat([{"role": "user", "content": "hi"}], "key", transport=transport)
    AJ.set_busy_hook(None)
    assert seen and "busy right now" in seen[0]


def main():
    check_pdf_and_counts()
    check_steps_and_because()
    check_teams_and_report()
    check_page_and_busy()
    print("OK: PDF joins, steps, page prompts, sentence counts, and Teams transcripts.")


if __name__ == "__main__":
    main()
