"""Negated reasons, own because-clauses, arrows, orphan notes, and PDF apostrophes.
Made-up sentences only. No source documents. No network.

    python3 tests/test_negated_reasons_arrows.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import reason_analyzer as RA
import review as RV
import report_pdf as RP
import app as APP


def _analyze(text):
    tmp = tempfile.mkdtemp(prefix="ra_neg_")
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


def check_negated_reasons():
    sentences = [
        "We take the longer path not because it is short, but because the bridge is closed.",
        "The shop stays open not since the rent is low, but since the neighbors asked for evening hours.",
        "They kept the old lamp not for its low price, but for the light it gives a late reader.",
        "She agreed not out of habit, but out of the need to finish the night shift.",
        "The class met, rather than because the room was free, because the teacher asked for one more hour.",
        "It isn't that the bulb is cheap. The lamp stays on because the reader needs the light.",
    ]
    for text in sentences[:5]:
        hit = A.contrast_reason(text)
        assert hit, text
        assert "short" not in hit["reason"].lower() or "bridge" in hit["reason"].lower() or "neighbors" in hit["reason"].lower() or "light" in hit["reason"].lower() or "finish" in hit["reason"].lower() or "teacher" in hit["reason"].lower(), hit
        assert not A.reason_in_negated_clause(hit["reason"], text), hit
    rows = _analyze("\n".join(sentences[:5]))
    for bit, banned, kept in (
        ("longer path", "short", "bridge"),
        ("shop stays open", "rent is low", "neighbors"),
        ("old lamp", "low price", "light"),
        ("She agreed", "habit", "finish"),
        ("class met", "room was free", "teacher"),
    ):
        row = _find(rows, bit)
        assert row["status"] == "argument", row
        assert banned not in (row.get("reason") or "").lower(), row
        assert kept in (row.get("reason") or "").lower(), row

    judged = [{
        "sid": 1, "text": sentences[0], "status": "argument",
        "assertion": "We take the longer path", "reason": "it is short",
        "type": "Inspection", "keyword": "direct observation",
    }]
    RV.enforce_after_judging(judged)
    assert "bridge" in judged[0]["reason"].lower(), judged[0]
    assert "short" not in judged[0]["reason"].lower(), judged[0]


def check_own_because_stays_supported():
    text = (
        "The night crew will stay.\n\n"
        "We keep the late desk not because the pay is high, but because the ward needs cover, "
        "because the day crew is short, because the patients asked for a lamp.\n\n"
        "The morning list can wait."
    )
    rows = _analyze(text)
    own = _find(rows, "late desk")
    assert own["status"] == "argument", own
    assert "ward needs cover" in (own.get("reason") or "").lower() or "because" in (own.get("text") or "").lower(), own
    assert "pay is high" not in (own.get("reason") or "").lower(), own

    judged = [
        {"sid": 1, "text": "The night crew will stay.", "status": "argument",
         "assertion": "The night crew will stay.", "reason": own["text"], "reasonSid": 2,
         "type": "Inspection", "keyword": "direct observation"},
        {"sid": 2, "text": own["text"], "status": "reason", "reasonOf": 1},
        {"sid": 3, "text": "The morning list can wait.", "status": "orphan",
         "assertion": "The morning list can wait.", "note": "No reason."},
    ]
    RV.enforce_after_judging(judged)
    assert judged[1]["status"] == "argument", judged[1]
    assert judged[1].get("reason"), judged[1]
    assert "pay is high" not in judged[1]["reason"].lower(), judged[1]


def check_arrows_follow_positions():
    cases = [
        ("Respect for the team requires that we explain our choice.", "↑"),
        ("Care for the night shift demands that we leave the lamp on.", "↑"),
        ("The posted rule obliges the clerk to stamp every form.", "↑"),
        ("The safety order compels the crew to close the gate.", "↑"),
        ("When costs keep rising, it is our duty to cut back.", "↑"),
        ("Whenever the hall is full, the late class moves upstairs.", "↑"),
        ("Once the ink is dry, the clerk files the signed page.", "↑"),
        ("The desk stays clear because the papers were filed.", "↓"),
    ]
    rows = _analyze("\n\n".join(text for text, _arrow in cases))
    for text, arrow in cases:
        row = _find(rows, text[:24])
        assert row["status"] == "argument", row
        got = RV.bridge_arrow(row, rows)
        assert got == arrow, (text, got, row.get("assertion"), row.get("reason"))

    # The judged path recomputes the arrow from the words, even if a down arrow was stored.
    rec = {
        "sid": 1,
        "text": "Respect for the team requires that we explain our choice.",
        "status": "argument",
        "assertion": "we explain our choice",
        "reason": "Respect for the team",
        "bridgeArrow": "↓",
        "type": "Motivation",
        "keyword": "goal",
    }
    RV.enforce_after_judging([rec])
    assert rec.get("bridgeArrow") == "↑", rec


def check_orphan_note_and_glyphs():
    rows = [
        {"sid": 1, "text": "The hall stays open.", "status": "argument",
         "assertion": "The hall stays open.", "reason": "the posted hours cover the evening",
         "type": "Inspection", "keyword": "direct observation"},
        {"sid": 2, "text": "The side door should stay unlocked.", "status": "argument",
         "assertion": "The side door should stay unlocked.", "reason": "the posted hours cover the evening",
         "type": "Inspection", "keyword": "direct observation"},
    ]
    RV._limit_reason_reuse(rows)
    note = rows[1].get("note") or ""
    assert rows[1]["status"] == "orphan", rows[1]
    assert "already used for another claim" not in note, note
    assert "supports a different claim" in note, note
    assert "reason" in note.lower(), note

    assert A.normalize_pdf_glyphs("the clerk\u00b9s stamp") == "the clerk's stamp"
    assert A.normalize_pdf_glyphs("don\u00b9t close the gate") == "don't close the gate"
    assert A.normalize_pdf_glyphs("the reader\u2019s lamp") == "the reader's lamp"
    assert A.normalize_pdf_glyphs("see the note\u00b9.") == "see the note\u00b9."
    assert A.normalize_pdf_glyphs("the page ends.\u00b9") == "the page ends.\u00b9"
    cleaned, _ctx = A.clean_sentence("A clerk\u00b9s lamp stays warm because the bulb is new.")
    assert "clerk's" in cleaned, cleaned
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def main():
    check_negated_reasons()
    check_own_because_stays_supported()
    check_arrows_follow_positions()
    check_orphan_note_and_glyphs()
    print("OK: negated reasons, own because-clauses, arrows, orphan notes, and PDF apostrophes.")


if __name__ == "__main__":
    main()
