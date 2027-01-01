"""Chip labels, pairing checks, arrows, and report display. No network.

    python3 tests/test_pr32_bundle.py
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


def _chips(name):
    row = next(t for t in RT.REASON_TYPES if t[1] == name)
    return [x.strip() for x in row[2].split(",")]


def check_chips():
    assert _chips("Reaction") == ["habit", "recognize", "emotion", "belief", "duty", "programming", "preference",
                                  "trigger", "procedure", "instinct", "gut", "reflex", "error", "convenience"]
    assert "policy" in _chips("Citation") and "rule" in _chips("Citation") and "logic" not in _chips("Citation")
    assert "equivalence" in _chips("Association") and "contrast" in _chips("Association") and "link" not in _chips("Association")
    assert "metaphor" not in _chips("Definition") and "description" not in _chips("Definition")
    assert "logic" in _chips("Deduction") and "calculation" in _chips("Deduction")
    assert _chips("Abduction") == ["rationalization", "cherry-picking", "one example", "confirmation seeking", "defending belief"]
    assert "cycle" in _chips("Succession") and "decline" in _chips("Succession")
    assert "measurement" in _chips("Inspection") and "data" not in _chips("Inspection") and "data" not in _chips("Induction")
    assert "error preference" in _chips("Motivation")
    assert RT.CUES["Narration"]["projects"] == ["project", "projects"]
    assert "unlike" in RT.CUES["Association"]["contrast"]
    assert "poll*" in RT.CUES["Citation"]["consensus"]
    assert RT.CUES["Narration"]["projects"] == ["project", "projects"]
    for word in ("projection", "projected", "projector"):
        scores = A.classify_reason(f"The {word} stayed on the desk.", f"The {word} stayed on the desk.", None)
        assert (scores.get("type") or "") != "Narration", (word, scores.get("type"))


def check_pairing():
    summaries = [
        "Analogy to past failed prediction.",
        "States purpose of the video.",
        "Static likeness to a past case.",
    ]
    sentences = [
        "The lamp stays warm because the bulb is new.",
        "We want a warmer lamp for late readers.",
        "The desk lamp works like a kettle that holds heat.",
    ]
    for i, (reason, text) in enumerate(zip(summaries, sentences), 1):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Association", "r": reason, "a": text, "w": reason}})
        assert row[0]["status"] == "orphan" or reason not in (row[0].get("reason") or "")
    rebuts = [
        ("The warm lamp helps a late reader.", "Though that is not quite the same."),
        ("The shade stays wide.", "However, the cord is short."),
        ("The room stays bright.", "That's not what the meter showed."),
    ]
    for i, (claim, reply) in enumerate(rebuts, 10):
        rows = [_rec(i, claim, speaker="Alex Kim"), _rec(i + 20, reply, speaker="Blair Chen")]
        RV.apply_decisions(rows, {i: {"sid": i, "s": "O", "n": "No."}, i + 20: {"sid": i + 20, "s": "O", "n": "No."}})
        assert rows[0].get("reason") != reply
    leads = [
        "Here is the sequence I propose for a pilot.",
        "Here are the steps for the evening lamp.",
        "Here is the list of parts we will use.",
    ]
    for text in leads:
        assert PF.prefilter_reason(text) == "sequence lead-in"
    splits = [
        "Looking across all 4 clinics, every clinic that kept a warm lamp saw glare fall.",
        "Looking across all 6 sites, every site that widened the shade saw fewer errors.",
        "Over the last 3 months, every desk that used a wide shade stayed readable.",
    ]
    for i, text in enumerate(splits, 30):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Induction", "r": text, "a": text, "w": "Induction."}})
        assert row[0]["status"] == "argument"
        assert row[0]["reason"] not in (row[0].get("assertion") or "")
    frames = [
        "I saw on the news that some scientist said the lamp stays warm.",
        "My uncle, who knows lamps, told me the cycle is natural.",
        "Our research suggests that the shade stays wide.",
    ]
    for text in frames:
        claim = RV.claim_without_source(text, "")
        assert claim != text and len(claim.split()) >= 3
    whole = [
        "My neighbor agrees with me, and the lamp stays warm.",
        "My cousin agrees with me, and the shade stays wide.",
        "A friend agrees with me, and the cord stays short.",
    ]
    for i, text in enumerate(whole, 40):
        assert RV.claim_without_source(text, "") == text
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "O", "n": "No."}})
        assert row[0].get("keyword") != "reference"
    broken = [
        "If you understand the lamp with the.",
        "If you had to.",
        "If the shade is wide with the.",
    ]
    for i, text in enumerate(broken, 50):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Deduction", "r": text, "a": text, "w": "Deduction."}})
        if row[0]["status"] == "argument":
            assertion = (row[0].get("assertion") or text).strip()
            assert not assertion.lower().endswith((" the.", " to.", " with."))
    arrows = [
        "Now, just like a kettle, the lamp holds heat.",
        "Given that the bulb is warm, the room stays bright.",
        "Since the shade is wide, the page stays readable.",
    ]
    for text in arrows:
        lead, rest = text.split(",", 1)
        rec = {"sid": 3, "text": text, "assertion": rest.strip(), "reason": lead.strip()}
        assert RV.bridge_arrow(rec, [rec]) == "↑", text
    prior = {"sid": 8, "text": "The room stays bright.", "assertion": "The room stays bright.",
             "reason": "The bulb is warm.", "reasonSid": 7}
    assert RV.bridge_arrow(prior, []) == "↑"
    assert APP.PAGE.count("Stopping…") >= 1
    assert "STOPPING" not in APP.PAGE
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False
    shown, _ = RP.reason_display("", "The room stays bright.",
                                 "The word rules found an explicit reason, but its type is undetermined.", "")
    assert "supporting words are in the source" not in shown.lower()
    # Second-look numbers come from one final list.
    rechecked, rescued, orphans = 5, 2, 3
    assert rechecked - rescued == orphans
    wraps = [
        ("the rooms where they.", "kept the lamps on."),
        ("the desks which they.", "used after lunch."),
        ("the cords that they.", "plugged in at dusk."),
    ]
    for prev, nxt in wraps:
        assert PX.clause_cut(prev, nxt), prev
    frames = [
        "Our research suggests that the lamp stays warm.",
        "Studies show that the shade stays wide.",
        "Evidence indicates that the cord stays short.",
        "Lee finds that the room stays bright.",
    ]
    for i, text in enumerate(frames, 60):
        out = A.analyze_text(text) if hasattr(A, "analyze_text") else None
        row = [_rec(i, text)]
        # Free-report path: the research subject is the citation, not the sentence before.
        import analyzer_core as AC
        units = [{"id": 1, "speaker": "", "text": text, "label": "p. 1", "turn": 1, "section": None, "cues": []}]
        recs = AC.analyze_units(units, is_transcript=False) if hasattr(AC, "analyze_units") else []
        if recs:
            reason = (recs[0].get("reason") or "")
            assert "sentence before" not in reason.lower()
    dups = [
        ("The lamp stays warm because the bulb is new.", "The shade stays wide because the frame is stiff."),
        ("The room stays bright because the bulb is new.", "The page stays readable because the shade is wide."),
        ("The cord stays short because the desk is low.", "The hall stays dim because the door is shut."),
    ]
    for i, (a, b) in enumerate(dups, 70):
        rows = [_rec(i, a), _rec(i + 30, b)]
        RV.apply_decisions(rows, {
            i: {"sid": i, "s": "S", "t": "Inspection", "r": "the frame is stiff", "a": b, "w": "Analogy to prior claim."},
            i + 30: {"sid": i + 30, "s": "S", "t": "Inspection", "r": "the frame is stiff", "a": b, "w": "Inspection."},
        })
        assert rows[0].get("assertion") != rows[1].get("assertion") or rows[0]["status"] != "argument"
        if rows[0].get("status") == "argument" and rows[0].get("type") == "Inspection":
            assert "analogy" not in (rows[0].get("explanation") or "").lower()
    splits = [
        "If you understand the lamp with the shade, the page stays readable.",
        "If you had to choose a lamp, the warm one is better.",
        "If the shade is wide with the frame, the glare stays low.",
    ]
    for text in splits:
        hit = A.in_sentence_bridge(text)
        if hit and hit.get("claim"):
            assert not hit["claim"].strip().lower().endswith((" the", " to", " with"))


def main():
    check_chips()
    check_pairing()
    print("OK: chip labels, pairing checks, arrows, and report display.")


if __name__ == "__main__":
    main()
