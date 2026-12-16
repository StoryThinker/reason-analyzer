"""In-sentence reasons, citation wording, orphan notes, and the second-look count. No network.

    python3 tests/test_orphan_count.py
"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import reason_types as RT
import report_pdf as RP
import review as RV
import app as APP


def _rec(sid, text, status="orphan"):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk", "location": f"p. 1 ¶ {sid}"}


def check_prompt_and_wording():
    text = AJ.system_prompt()
    for phrase in (
        "We keep the queue short, since long queues make the system unstable.",
        "The cache uses fixed memory, making it scalable.",
        "Consequently, the old values are dropped.",
        "as its name suggests",
        "reported in cited work 1,2",
    ):
        assert phrase in text, phrase
    assert RT.bare_reference_marker("CITATION 1,2")
    assert RT.bare_reference_marker("[1, 2]")
    assert not RT.bare_reference_marker("reported in cited work 1,2")
    assert RT.cited_work_phrase("CITATION 1,2") == "reported in cited work 1,2"
    shown, _ = RP.reason_display("CITATION 1,2", "The room is brighter.", "", "")
    assert shown == "reported in cited work 1,2"
    assert "CITATION" not in shown
    note = A.description_note("The cache uses fixed memory, making it scalable.")
    assert "Motivation" in note and "Inspection" in note
    assert "by itself is not a reason" not in note
    assert APP.recheck_requested({}) is False
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert 'id="effort"' in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_name_and_citation():
    recs = [
        _rec(1, "The night lamp, as its name suggests, is for reading after dark."),
        _rec(2, "The room is brighter than the hall."),
    ]
    dec = {
        1: {"sid": 1, "s": "S", "t": "Citation", "r": "as its name suggests", "a": recs[0]["text"], "w": "the name"},
        2: {"sid": 2, "s": "S", "t": "Citation", "r": "CITATION 1,2", "a": recs[1]["text"], "w": "leans on the source"},
    }
    RV.apply_decisions(recs, dec)
    assert recs[0]["type"] == "Definition"
    assert "name suggests" in recs[0]["reason"]
    assert recs[1]["type"] == "Citation"
    assert recs[1]["reason"] == "reported in cited work 1,2"
    weak = [
        _rec(3, "The cache uses fixed memory, making it scalable."),
    ]
    RV.apply_decisions(weak, {3: {"sid": 3, "s": "S", "t": "Definition", "r": "describes how it works",
                                  "w": "nearby sentence describes structure", "a": weak[0]["text"]}})
    assert weak[0]["status"] == "orphan"
    assert "Motivation" in weak[0]["note"]
    assert "by itself is not a reason" not in weak[0]["note"]


def check_rescue_count():
    """A reason sentence must not be counted again when its claim stays an orphan."""
    recs = [
        _rec(1, "The queue is short."),
        _rec(2, "Long queues make the system unstable.", status="reason"),
        _rec(3, "The cache is small."),
        _rec(4, "Rain is common in April."),
    ]
    # First pass: three orphans. The second look rescues only the cache sentence.
    first_orphans = 3
    rescued = 1
    tmp = tempfile.mkdtemp(prefix="ra_count_")
    folder = os.path.join(tmp, "decisions")
    os.makedirs(folder)
    with open(os.path.join(folder, "batch_01.json"), "w", encoding="utf-8") as f:
        json.dump([
            {"sid": 1, "s": "O", "n": "No nearby reason."},
            {"sid": 2, "s": "R", "of": 1},
            {"sid": 3, "s": "O", "n": "No nearby reason."},
            {"sid": 4, "s": "O", "n": "No nearby reason."},
        ], f)
    with open(os.path.join(folder, "recheck.json"), "w", encoding="utf-8") as f:
        json.dump([
            {"sid": 3, "s": "S", "t": "Definition", "r": "it uses fixed memory", "k": "properties",
             "a": "The cache is small.", "w": "the property carries the claim"},
            {"sid": 3, "s": "O", "n": "No."},
        ], f)
    loaded, _files = RV.load_decisions([folder])
    assert loaded[3]["s"] == "S"
    RV.apply_decisions(recs, loaded)
    stats = A.compute_stats(recs, ["Desk"])
    assert stats["orphaned"] == first_orphans - rescued, stats["orphaned"]
    assert recs[2]["status"] == "argument"
    assert recs[1]["status"] != "orphan"


def main():
    check_prompt_and_wording()
    check_name_and_citation()
    check_rescue_count()
    print("OK: in-sentence reasons, citation wording, notes, and the orphan count.")


if __name__ == "__main__":
    main()
