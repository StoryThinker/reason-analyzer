"""Self-support, transcript times, page reading, and report wording. No network.

    python3 tests/test_dec20_bundle.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import app as APP
import html_extract
import pipeline as PL
import reason_analyzer as RA
import report_pdf as RP
import review as RV
import speech


def _rec(sid, text, status="orphan", location=None):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk",
            "location": location or f"p. 1 ¶ {sid}"}


def check_reasons():
    hit = A.in_sentence_bridge("Additionally, because the lamp is dim, the room is dark.")
    assert hit and hit["reason"] == "the lamp is dim" and "room is dark" in hit["claim"]
    rows = [_rec(1, "Additionally, because the lamp is dim, the room is dark.")]
    RV.apply_decisions(rows, {1: {"sid": 1, "s": "S", "t": "Deduction",
                                  "r": rows[0]["text"], "a": rows[0]["text"], "w": "Deduction."}})
    assert rows[0]["status"] == "argument", rows[0]
    like = [_rec(2, "It's like a bird finding its way home.")]
    RV.apply_decisions(like, {2: {"sid": 2, "s": "S", "t": "Association", "r": like[0]["text"],
                                  "a": like[0]["text"], "w": "Association."}})
    assert like[0]["status"] == "argument" and like[0]["type"] == "Association"
    inspired = [_rec(3, "Inspired by an old library lamp, the shade is wide.")]
    RV.apply_decisions(inspired, {3: {"sid": 3, "s": "S", "t": "Motivation", "r": inspired[0]["text"],
                                      "a": inspired[0]["text"], "w": "Motivation."}})
    assert inspired[0]["status"] == "argument" and inspired[0]["type"] in ("Motivation", "Induction")
    opening = [_rec(4, "The desk lamp stays warm for a late reader.")]
    RV.apply_decisions(opening, {4: {"sid": 4, "s": "S", "t": "Definition",
                                     "r": "The desk lamp stays warm", "a": opening[0]["text"], "w": "Definition."}})
    assert opening[0]["status"] == "orphan"
    means = [_rec(5, "The room is dark, which means the lamp is dim.")]
    RV.apply_decisions(means, {5: {"sid": 5, "s": "O", "n": "No reason."}})
    assert means[0]["status"] == "argument"
    assert "lamp is dim" in means[0]["reason"]
    vague = [_rec(6, "The lamp always fails, because that is how these lamps are.")]
    RV.apply_decisions(vague, {6: {"sid": 6, "s": "S", "t": "Inspection",
                                   "r": "that is how these lamps are", "a": vague[0]["text"],
                                   "w": "Inspection, offered because the view is already held."}})
    assert vague[0].get("type") != "Inspection"
    cited = [_rec(7, "The room is brighter, as the lighting report found.")]
    RV.apply_decisions(cited, {7: {"sid": 7, "s": "S", "t": "Inspection", "r": "the lighting report",
                                   "a": cited[0]["text"], "w": "Inspection."}})
    assert cited[0]["type"] == "Citation"
    assert A.in_sentence_bridge("The lamp has stayed warm since the initial assessment.") is None
    assert A.in_sentence_bridge("The shade sits higher since receiving treatment.") is None
    label = [_rec(8, "The shade is part of the reading lamp.")]
    RV.apply_decisions(label, {8: {"sid": 8, "s": "S", "t": "Definition", "r": "model component needed",
                                   "a": label[0]["text"], "w": "Definition."}})
    assert label[0]["status"] == "orphan"
    frag = [_rec(9, "The cord belongs with the lamp.")]
    RV.apply_decisions(frag, {9: {"sid": 9, "s": "S", "t": "Definition", "r": "of the harness.",
                                  "a": frag[0]["text"], "w": "Definition."}})
    assert frag[0]["status"] == "orphan"
    und = [_rec(10, "The room is dark because the lamp is dim.")]
    RV.apply_decisions(und, {10: {"sid": 10, "s": "S", "t": "Undetermined", "r": "the lamp is dim",
                                  "a": "The room is dark", "w": "The reason follows since."}})
    assert und[0]["status"] == "argument"
    assert und[0]["type"] in A.RT.TYPE_NAMES
    assert "follows since" not in (und[0].get("explanation") or "").lower()
    rest = [
        _rec(11, "The queue is short because the clerk is quick."),
        _rec(12, "The shade is blue."),
        _rec(13, "In other words, the line stays short."),
    ]
    RV.apply_decisions(rest, {
        11: {"sid": 11, "s": "S", "t": "Deduction", "r": "the clerk is quick", "a": rest[0]["text"], "w": "Deduction."},
        12: {"sid": 12, "s": "O", "n": "No reason."},
        13: {"sid": 13, "s": "O", "n": "No reason."},
    })
    assert rest[2]["status"] != "argument" or "clerk" not in (rest[2].get("reason") or "")
    before = [
        _rec(20, "The lamp stays warm because the bulb is new."),
        _rec(21, "The bulb keeps the lamp ready."),
    ]
    RV.apply_decisions(before, {
        20: {"sid": 20, "s": "O", "n": "No reason."},
        21: {"sid": 21, "s": "O", "n": "No reason."},
    })
    assert before[1]["status"] == "argument"
    assert "bulb" in before[1]["reason"]
    assert before[0]["status"] != "orphan"
    after = [
        _rec(22, "The line at the desk is short."),
        _rec(23, "The line is short because the clerk is quick."),
    ]
    RV.apply_decisions(after, {
        22: {"sid": 22, "s": "O", "n": "No reason."},
        23: {"sid": 23, "s": "O", "n": "No reason."},
    })
    assert after[0]["status"] == "argument"
    assert "clerk" in after[0]["reason"] or "line is short" in after[0]["reason"]
    assert after[1]["status"] != "orphan"
    own = [
        _rec(24, "The room is dark because the lamp is dim."),
        _rec(25, "The shade is blue."),
    ]
    RV.apply_decisions(own, {
        24: {"sid": 24, "s": "O", "n": "No reason."},
        25: {"sid": 25, "s": "O", "n": "No reason."},
    })
    assert own[0]["status"] == "argument"
    assert "lamp is dim" in own[0]["reason"]
    assert "shade is blue" not in own[0]["reason"]
    numbered = [
        _rec(14, "First, the lamp is placed on the desk."),
        _rec(15, "Second, the reader opens the book."),
    ]
    RV.apply_decisions(numbered, {
        14: {"sid": 14, "s": "O", "n": "No reason."},
        15: {"sid": 15, "s": "O", "n": "No reason."},
    })
    assert numbered[1].get("type") != "Succession"
    used = [
        _rec(16, "The queue is short."),
        _rec(17, "Long queues make the system unstable."),
    ]
    RV.apply_decisions(used, {
        16: {"sid": 16, "s": "S", "t": "Inspection", "r": "Long queues make the system unstable.",
             "a": used[0]["text"], "w": "Inspection."},
        17: {"sid": 17, "s": "O", "n": "No reason."},
    })
    assert used[1]["status"] != "orphan"
    path = [_rec(18, "The spiritual path is like a river.")]
    RV.apply_decisions(path, {18: {"sid": 18, "s": "S", "t": "Association", "r": "like a river",
                                   "a": "The spiritual path is .", "b": "like", "w": "Association."}})
    assert path[0]["status"] == "argument" and path[0]["type"] == "Association"
    assert "is ." not in (path[0].get("assertion") or "")
    assert (path[0].get("assertion") or "").strip() not in ("", ".")


def check_transcript_and_pages():
    raw = "00:01 [music] The desk lamp stays\n00:04 warm. The shade is\n00:08 blue.\n00:12 [applause]\n"
    clean = speech.clean_pasted_transcript(raw)
    assert "[music]" not in clean and "applause" not in clean
    assert "00:01 The desk lamp stays warm." in clean
    assert "00:04 The shade is blue." in clean
    tmp = tempfile.mkdtemp(prefix="ra20_")
    talk = os.path.join(tmp, "talk.txt")
    open(talk, "w").write(clean)
    result, _ = RA.analyze(talk, os.path.join(tmp, "talkout"), review=False, write_pdf=False, quiet=True)
    locs = [r["location"] for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert "00:01" in locs and "00:04" in locs
    assert len(set(locs)) >= 2
    html = """<html><head><title>A desk lamp note</title></head><body>
    <form><div class="page_content"><div class="column">
    <p>The desk lamp stays warm because a late reader needs the light.</p>
    <p>The shade is wide enough for an open book.</p>
    <ul><li>Warm bulb</li><li>Short cord</li></ul>
    </div></div></form></body></html>"""
    page = os.path.join(tmp, "lamp.html")
    open(page, "w").write(html)
    text, info = html_extract.extract_html(page)
    assert "desk lamp stays warm" in text
    assert "Warm bulb." in text
    assert info.get("title")
    one = {"meta": {"isTranscript": True, "format": "speech", "speakers": ["Speaker"]},
           "stats": {"totalAssertions": 1, "supported": 1, "orphaned": 0, "orphanedPct": 0, "supportedPct": 100,
                     "byType": [], "speakers": [{"speaker": "Speaker"}]},
           "records": []}
    prompt = AJ.summary_user_prompt({
        "meta": one["meta"], "stats": {"totalAssertions": 1, "supported": 1, "orphaned": 0, "byType": []},
        "records": []}).lower()
    assert "call it a transcript" in prompt
    assert "call it a conversation" not in prompt
    assert "Keep the web address as the source" in APP.PAGE
    assert AJ.DEFAULT_MODEL == "grok-4.3" or os.environ.get("XAI_MODEL")
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False
    import reasoning_profile as PF
    assert PF.TRAITS[-1][1] == "Chooses the hard task"
    assert "important" in PF.TRAITS[-1][2]
    assert "i.e." in A.clean_sentence("The lamp, I.e. the brass one, is warm.")[0]
    long_claim = "The reading lamp could offer a warmer light for a late reader who stays up and still wants to finish the page."
    orphan = [_rec(19, long_claim)]
    RV.apply_decisions(orphan, {19: {"sid": 19, "s": "O", "n": "No reason."}})
    assert "could offer" in orphan[0]["assertion"]
    assert not orphan[0]["assertion"].rstrip().endswith("could offer")
    try:
        PL.fetch_url("https://example.invalid/", tmp)
    except ValueError as e:
        assert "HTTP Error" not in str(e)


def main():
    check_reasons()
    check_transcript_and_pages()
    print("OK: reason guards, transcript times, page reading, and report wording.")


if __name__ == "__main__":
    main()
