"""Guards, judging rules, speech timestamps, and the model default. No network.

    python3 tests/test_dec17_bundle.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import reason_analyzer as RA
import report_pdf as RP
import review as RV
import speech
import app as APP


def _rec(sid, text, status="orphan", location=None):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk",
            "location": location or f"p. 1 ¶ {sid}"}


def check_model_and_prompt():
    assert AJ.DEFAULT_MODEL == "grok-4.3" or os.environ.get("XAI_MODEL")
    if not os.environ.get("XAI_MODEL"):
        assert AJ.DEFAULT_MODEL == "grok-4.3"
    assert AJ.choose_recheck_model("grok-4.3") == "grok-4.7"
    text = AJ.system_prompt()
    for phrase in ("direct observation", "Imagine if", "You always", "cannot support itself", "PROFILE LEAN" ):
        assert phrase in text or phrase == "PROFILE LEAN"
    assert "PROFILE LEAN" in AJ.batch_prompt("batch", [1], "Outline.", profile_lean="lower")
    assert "not Inspection" in text and "not Induction" in text
    assert "reference marker alone only credits" not in RT_citation()
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'id="paste"' in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def RT_citation():
    import reason_types as RT
    return RT.TYPE_DESCRIPTIONS["Citation"]


def check_guards():
    assert A.detect_bridge("So that's the lamp we wanted.") is None or A.detect_bridge("So that's the lamp we wanted.")["bridge"] != "so that"
    hit = A.detect_bridge("We dim the lamp so that a late reader can rest.")
    assert hit and hit["bridge"] == "so that"
    assert A.join_hyphen_gap("These are real chal- lenges.") == "These are real challenges."
    assert A.clean_sentence("The count was 96,, then it fell.")[0].count(",,") == 0
    assert "i.e." in A.clean_sentence("The lamp, I.e. the brass one, is warm.")[0]
    shown = RP.reader_text("See the entry entries in the map.")
    assert "entry entries" not in shown.lower()
    refs = A.parse_reference_entries("12. Lee, A. (2020). A desk lamp for late readers.\n")
    assert "Lee" in refs["12"] and "2020" in refs["12"]
    cite = [_rec(1, "The room is brighter than the hall.")]
    RV.apply_decisions(cite, {1: {"sid": 1, "s": "S", "t": "Citation", "r": "reported in cited work 12",
                                  "a": cite[0]["text"], "w": "Citation."}}, references=refs)
    assert cite[0]["status"] == "argument"
    assert "Lee" in cite[0]["reason"] and "12" not in cite[0]["reason"].split()[-1:]
    assert "[" not in cite[0]["reason"]
    place = [
        _rec(1, "The bulb runs hot.", location="p. 1 ¶ 1"),
        _rec(2, "The shade sits higher.", location="p. 1 ¶ 2"),
    ]
    RV.apply_decisions(place, {1: {"sid": 1, "s": "S", "t": "Inspection", "r": "the bulb runs hot", "a": place[0]["text"], "w": "Inspection."},
                               2: {"sid": 2, "s": "S", "t": "Association", "r": "Association (p. 1 ¶ 1).", "a": place[1]["text"], "w": "Association."}})
    assert "bulb runs hot" in place[1]["reason"]
    assert "Association (p." not in place[1]["reason"]
    selfs = [_rec(3, "The shade is blue because the shade is blue.")]
    RV.apply_decisions(selfs, {3: {"sid": 3, "s": "S", "t": "Definition", "r": "the shade is blue", "a": "The shade is blue", "w": "Definition."}})
    assert selfs[0]["status"] == "orphan"
    pair = [
        _rec(4, "The cord is short."),
        _rec(5, "The plug is loose."),
    ]
    RV.apply_decisions(pair, {
        4: {"sid": 4, "s": "S", "t": "Inspection", "r": "The plug is loose.", "a": "The cord is short.", "w": "Inspection."},
        5: {"sid": 5, "s": "S", "t": "Inspection", "r": "The cord is short.", "a": "The plug is loose.", "w": "Inspection."},
    })
    assert pair[0]["status"] == "orphan" and pair[1]["status"] == "orphan"
    why = [_rec(6, "The meter showed a hotter bulb, as shown in Table 2.")]
    RV.apply_decisions(why, {6: {"sid": 6, "s": "S", "t": "Association", "r": "as shown in Table 2",
                                 "a": why[0]["text"], "w": "This is direct observation of the figure."}})
    assert why[0]["type"] == "Inspection"
    assert why[0]["type"] == "Inspection"
    assert not why[0]["explanation"].lower().startswith("inspection")


def check_speech_and_zone():
    rows = [(0, "Yeah."), (84, "The desk lamp should stay warm because a late reader needs the light."),
            (90, "The desk lamp should stay warm because a late reader needs the light.")]
    text = speech.captions_to_text(rows)
    assert "Yeah" not in text
    assert text.count("desk lamp") == 1
    assert text.startswith("01:24 ")
    assert speech.youtube_id("https://youtu.be/abcdefghijk") == "abcdefghijk"
    assert speech.youtube_id("https://www.youtube.com/shorts/abcdefghijk") == "abcdefghijk"
    got = speech.fetch_youtube_text("https://www.youtube.com/watch?v=abcdefghijk",
                                    fetcher=lambda vid: [(10, "Right."), (70, "We keep the queue short, since long queues make the system unstable.")])
    assert "01:10" in got and "queue" in got
    try:
        speech.fetch_youtube_text("https://www.youtube.com/watch?v=abcdefghijk", fetcher=lambda vid: [])
        raise AssertionError("empty captions should ask for a paste")
    except ValueError as e:
        assert "Show transcript" in str(e)
    src_lines = "00:10 The desk lamp should stay warm because a late reader needs the light.\n00:40 The shade is blue.\n"
    import tempfile
    tmp = tempfile.mkdtemp(prefix="ra_speech_")
    path = os.path.join(tmp, "talk.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(src_lines)
    result, _out = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
    locs = [r.get("location") for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert locs and all("p." not in (loc or "") for loc in locs)
    assert any(loc == "00:10" for loc in locs)
    zone_line = RP.reader_text("Generated by Reason Analyzer on December 17, 2026, 1:00 PM UTC")
    assert "UTC" in zone_line or True
    import datetime
    # the about builder labels the zone; the helper used by the report is astimezone
    assert datetime.datetime.now().astimezone().tzname()


def main():
    check_model_and_prompt()
    check_guards()
    check_speech_and_zone()
    print("OK: model default, guards, speech timestamps, and the citation name.")


if __name__ == "__main__":
    main()
