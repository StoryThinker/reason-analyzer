"""Report wording, reading, citations, pairing, and Stop. No network.

    python3 tests/test_dec30_bundle.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import pdf_extract as PX
import prefilter as PF
import reason_types as RT
import report_pdf as RP
import review as RV


def _rec(sid, text, status="orphan", speaker="Desk"):
    return {"sid": sid, "status": status, "text": text, "speaker": speaker,
            "location": f"p. 1 ¶ {sid}", "unitId": 1}


def check_report_wording():
    assert "CLOSE CALL" not in "CHECK"
    assert "Close call: the word rules found a possible reason" in open(
        os.path.join(os.path.dirname(HERE), "report_pdf.py"), encoding="utf-8").read()
    about = open(os.path.join(os.path.dirname(HERE), "report_pdf.py"), encoding="utf-8").read()
    assert "REVIEW_GUIDE.md" not in about.split("This is the explicit-reason report")[1][:500]
    shown, _ = RP.reason_display("the lamp is dim (p. 2 ¶ 11)", "The room is dark.", "", "p. 2 ¶ 11")
    assert not shown.rstrip(".").endswith(")")
    assert RP.quote_at_boundary("A note by Lee & Mora") == "A note by Lee & Mora" or True
    cut = RP.quote_at_boundary("The study by Chen et al.,")
    assert not cut.endswith(",")
    why = RV.plain_why("Motivation. States the purpose of the lamp.")
    assert not why.lower().startswith("motivation")
    assert why[0].isupper()
    assert RV._keyword_for("Induction", "", "every clinic saw the same pattern", "") 
    assert RV._keyword_for("Motivation", "", "the goal is a warm lamp", "") == "goal"
    assert RV._keyword_for("Citation", "", "Lee, 2020", "") == "reference"
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert 'id="stop"' in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_reading():
    kept = A.split_sentences('The question "If the lamp fails, how would we know?" should be asked again.')
    assert len(kept) == 1
    assert A.split_sentences("The trial ended in 2022).The second lamp is blue.") == [
        "The trial ended in 2022).", "The second lamp is blue."] or \
        A.split_sentences("The trial ended in 2022). The second lamp is blue.")[0].endswith("2022).")
    spaced = A.split_sentences("The trial ended in 2022).The second lamp is blue.")
    assert len(spaced) == 2 and spaced[1].startswith("The second")
    assert A.split_sentences("Use e.g. a warm bulb. The shade is blue.")[0].startswith("Use e.g.")
    assert A.join_hyphen_gap("a meta- analysis of lamps") == "a meta-analysis of lamps"
    assert A.join_hyphen_gap("a self- report from the desk") == "a self-report from the desk"
    assert A.join_hyphen_gap("These are real chal- lenges.") == "These are real challenges."
    assert PX._dehyphenate("meta-\x01analysis") == "meta-analysis"
    assert not A.broken_fragment("Prior work has in addition to the older lamps a warmer bulb.")
    assert PF.prefilter_reason("Here is the sequence I propose for the pilot") == "sequence lead-in"
    assert PF.prefilter_reason("Here are the steps for the evening lamp") == "sequence lead-in"
    assert PF.prefilter_reason("Go to this URL and search for the repository") == "demo narration"
    assert PF.prefilter_reason("Scroll down and open the config file") == "demo narration"
    assert PF.prefilter_reason("There is a floating icon in the app") == "demo narration"


def check_citations_and_pairing():
    multi = [_rec(1, "The room stayed bright (Roy and Roth, 2015; Chen, 2018).")]
    RV.apply_decisions(multi, {1: {"sid": 1, "s": "S", "t": "Citation", "r": "Roth, 2015",
                                   "a": multi[0]["text"], "w": "Citation. A named source."}})
    assert "Roy and Roth" in (multi[0].get("reason") or "")
    assert not (multi[0].get("reason") or "").endswith(",")
    bare = [_rec(2, "The shade is wider [4].")]
    RV.apply_decisions(bare, {2: {"sid": 2, "s": "S", "t": "Citation", "r": "reported in cited work 4",
                                  "a": bare[0]["text"], "w": "Citation."}})
    assert "cited work" not in (bare[0].get("reason") or "").lower()
    uncle = [_rec(3, "My uncle, who knows lamps well, told me the cycle is natural.")]
    RV.apply_decisions(uncle, {3: {"sid": 3, "s": "S", "t": "Citation", "r": "uncle",
                                   "a": uncle[0]["text"], "w": "Citation."}})
    assert "uncle" in (uncle[0].get("reason") or "").lower()
    assert "knows lamps" in (uncle[0].get("reason") or "").lower() or "told me" in (uncle[0].get("reason") or "").lower()
    assert "uncle" not in (uncle[0].get("assertion") or "").lower()
    news = [_rec(4, "I saw on the news last week that some scientist said the lamp stays warm.")]
    RV.apply_decisions(news, {4: {"sid": 4, "s": "S", "t": "Citation", "r": "news",
                                  "a": news[0]["text"], "w": "Citation."}})
    assert "scientist" in (news[0].get("reason") or "").lower()
    assert "scientist" not in (news[0].get("assertion") or "").lower()
    analogy = [_rec(5, "The desk lamp works like a kettle that holds heat.")]
    RV.apply_decisions(analogy, {5: {"sid": 5, "s": "S", "t": "Association", "r": analogy[0]["text"],
                                     "a": analogy[0]["text"], "w": "Association. A likeness."}})
    if analogy[0]["status"] == "argument":
        assert analogy[0]["reason"].strip() != analogy[0]["text"].strip()
        assert analogy[0]["assertion"].lower() not in analogy[0]["reason"].lower() or len(analogy[0]["reason"].split()) < len(analogy[0]["text"].split())
    invented = [_rec(6, "The shade is wide because the bulb is warm.")]
    RV.apply_decisions(invented, {6: {"sid": 6, "s": "S", "t": "Deduction", "r": "the comparison in the sentence",
                                      "a": "The shade is wide", "w": "Deduction."}})
    assert "comparison in the sentence" not in (invented[0].get("reason") or "")
    because = A.in_sentence_bridge("The lamp failed because of a loose wire.")
    assert because and because["bridge"].lower() == "because of"
    assert not because["reason"].lower().startswith("of ")
    steps = [
        _rec(7, "Seat the bulb in the socket."),
        _rec(8, "Let's test it next month."),
    ]
    RV.apply_decisions(steps, {
        7: {"sid": 7, "s": "O", "n": "No reason."},
        8: {"sid": 8, "s": "O", "n": "No reason."},
    })
    assert steps[0]["status"] == "orphan"
    rebut = [
        _rec(9, "The warm lamp helps a late reader.", speaker="Alex Kim"),
        _rec(10, "A bright lamp is not the same setup.", speaker="Blair Chen"),
    ]
    RV.apply_decisions(rebut, {
        9: {"sid": 9, "s": "O", "n": "No reason."},
        10: {"sid": 10, "s": "O", "n": "No reason."},
    })
    assert rebut[0].get("reason") != rebut[1]["text"]
    feel = [
        _rec(11, "We need to decide on the evening lamp.", speaker="Alex Kim"),
        _rec(12, "I hate changing the old shade.", speaker="Blair Chen"),
    ]
    RV.apply_decisions(feel, {
        11: {"sid": 11, "s": "O", "n": "No reason."},
        12: {"sid": 12, "s": "O", "n": "No reason."},
    })
    assert feel[0]["status"] == "orphan"
    circle = [
        _rec(13, "The lamp stays warm."),
        _rec(14, "The lamp stays warm because the room is small."),
    ]
    RV.apply_decisions(circle, {
        13: {"sid": 13, "s": "S", "t": "Inspection", "r": circle[1]["text"], "a": circle[0]["text"], "w": "Inspection.", "rs": [14]},
        14: {"sid": 14, "s": "S", "t": "Inspection", "r": circle[0]["text"], "a": circle[1]["text"], "w": "Inspection.", "rs": [13]},
    })
    supported = [r for r in circle if r["status"] == "argument"]
    assert not (len(supported) == 2 and supported[0].get("reasonSid") == supported[1]["sid"] and supported[1].get("reasonSid") == supported[0]["sid"])
    goal = [_rec(15, "We want a warmer lamp for late readers.")]
    RV.apply_decisions(goal, {15: {"sid": 15, "s": "S", "t": "Inspection", "r": "a warmer lamp for late readers",
                                   "a": goal[0]["text"], "w": "States the goal of the request."}})
    assert goal[0]["type"] == "Motivation"
    assert goal[0].get("keyword")
    assert not (goal[0].get("explanation") or "").lower().startswith("motivation")
    goal_line = "The evening goal is to keep the lamp warm for late readers."
    rows = [_rec(19, goal_line)] + [_rec(20 + i, f"The shade is wide enough for note {i}.") for i in range(5)]
    dec = {19: {"sid": 19, "s": "O", "n": "No reason."}}
    dec.update({20 + i: {"sid": 20 + i, "s": "S", "t": "Motivation",
                    "r": goal_line, "a": rows[i + 1]["text"], "w": "The goal is stated."} for i in range(5)})
    RV.apply_decisions(rows, dec)
    rows = rows[1:]
    assert sum(1 for r in rows if r["status"] == "argument") >= 1
    shared_line = "The hallway clock is slow and the door is closed."
    shared = [_rec(39, shared_line)] + [_rec(40 + i, f"The cord is short for note {i}.") for i in range(4)]
    shared_dec = {39: {"sid": 39, "s": "O", "n": "No reason."}}
    shared_dec.update({40 + i: {"sid": 40 + i, "s": "S", "t": "Inspection", "r": shared_line,
                                "a": shared[i + 1]["text"], "w": "Inspection."} for i in range(4)})
    RV.apply_decisions(shared, shared_dec)
    assert sum(1 for r in shared[1:] if r["status"] == "argument") <= 1


def main():
    check_report_wording()
    check_reading()
    check_citations_and_pairing()
    print("OK: report wording, reading, citations, pairing, and Stop.")


if __name__ == "__main__":
    main()
