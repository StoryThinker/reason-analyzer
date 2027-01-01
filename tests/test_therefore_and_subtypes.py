"""Therefore clauses, self-reasons, new sub-types, WHY locations, and steady judging.
Made-up sentences only.

    python3 tests/test_therefore_and_subtypes.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import reason_analyzer as RA
import review as RV
import report_pdf as RP
import app as APP
import ai_judge as AJ


def _analyze(text):
    tmp = tempfile.mkdtemp(prefix="ra_sub_")
    src = os.path.join(tmp, "notes.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(text)
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    return result["records"]


def _find(recs, bit):
    for r in recs:
        if bit.lower() in (r.get("text") or "").lower():
            return r
    raise AssertionError(bit)


def check_therefore_kept():
    sentences = [
        "Yet the goals of our team can only be met if we are ready, and, therefore, we intend to be ready.",
        "But the hall stays open if the clerk is there, and, therefore, the late class can meet.",
        "And the lamp is warm if the bulb is new, so the reader can stay.",
        "The ink is dry, thus the clerk can file the page.",
        "The gate is shut, hence the crew can leave.",
    ]
    rows = _analyze("\n\n".join(sentences))
    for text in sentences:
        row = _find(rows, text[:18])
        assert row["status"] == "argument", row
        assert row.get("reason") and row.get("assertion"), row
        if "therefore" in text or ", so " in text or ", thus " in text or ", hence " in text:
            assert RV.bridge_arrow(row, rows) == "↑", (text, row.get("assertion"), row.get("reason"))


def check_self_reason_and_subtypes():
    assert not A.is_assertion("Because it is there.")[0]
    assert not A.is_assertion("Because we can.")[0]
    rows = _analyze(
        "Why raise the mast?\n\nBecause it is there.\n\n"
        "We raise the mast because it is there.\n\n"
        "I used the spare cord because it was there.\n\n"
        "We chose the simpler clamp because it's easier to support.\n\n"
        "They kept the old latch because they were there.\n"
    )
    climb = _find(rows, "raise the mast because")
    assert climb["status"] == "argument", climb
    assert climb.get("type") == "Motivation" and climb.get("keyword") == "autotelic", climb
    assert "because it is there" not in (climb.get("assertion") or "").lower(), climb
    pen = _find(rows, "spare cord")
    assert pen.get("type") == "Reaction" and pen.get("keyword") == "convenience", pen
    trade = _find(rows, "simpler clamp")
    assert trade.get("keyword") != "convenience", trade
    bare = [r for r in rows if (r.get("text") or "").strip().lower().startswith("because it is there")]
    assert not bare or bare[0].get("status") != "argument" or "because" not in (bare[0].get("assertion") or "").lower()

    judged = [{"sid": 1, "text": "Because it is there.", "status": "argument",
               "assertion": "Because it is there.", "reason": "it is there.",
               "type": "Motivation", "explanation": "The reason supports the claim."}]
    RV.enforce_after_judging(judged)
    assert judged[0]["status"] != "argument" or (judged[0].get("reason") or "").lower() not in (judged[0].get("assertion") or "").lower()


def check_why_locations_and_seed():
    assert "p. 1" not in RV.strip_why_locations("The reason names a source, p. 1 ¶ 3.")
    assert "12:04" not in RV.strip_why_locations("The reason points to the later turn at 12:04.")
    seen = {}
    def transport(payload):
        seen.update(payload)
        return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}
    AJ.chat([{"role": "user", "content": "hello"}], "xai-test", transport=transport)
    assert seen.get("temperature") == 0
    assert seen.get("seed") == 7
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False
    page = open(os.path.join(os.path.dirname(HERE), "app.py"), encoding="utf-8").read()
    assert "<b>Without a key</b>" in page and "<b>With a key</b>" in page


def main():
    check_therefore_kept()
    check_self_reason_and_subtypes()
    check_why_locations_and_seed()
    print("OK: therefore clauses, self-reasons, sub-types, WHY locations, and steady judging.")


if __name__ == "__main__":
    main()
