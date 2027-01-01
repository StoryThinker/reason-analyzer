"""Verb-bridge arrows, specific WHY lines, and orphan notes. Made-up sentences only.

    python3 tests/test_arrows_why_notes.py
"""
import os, re, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import reason_analyzer as RA
import review as RV
import report_pdf as RP
import app as APP


def _analyze(text):
    tmp = tempfile.mkdtemp(prefix="ra_why_")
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


def check_verb_arrows():
    cases = [
        "Our goals and our duties all require us to finish the work.",
        "The night rules demand them to lock the side door.",
        "The posted notice obliges me to sign the sheet.",
        "The safety order compels the crew to close the gate.",
        "The late bell forces us to leave the hall.",
        "The new plan calls for a second lamp.",
        "A warm bulb leads the reader to stay at the desk.",
        "Respect for the team requires that we explain our choice.",
    ]
    rows = _analyze("\n\n".join(cases))
    for text in cases:
        row = _find(rows, text[:22])
        assert row["status"] == "argument", row
        assert RV.bridge_arrow(row, rows) == "↑", (text, row.get("assertion"), row.get("reason"), row.get("bridgeArrow"))
        row["bridgeArrow"] = "↓"
        row["assertion"] = text
        assert RV.bridge_arrow(row, rows) == "↑", (text, row.get("reason"))

    later = {
        "sid": 1,
        "text": "The desk stays clear because the papers were filed.",
        "status": "argument",
        "assertion": "The desk stays clear",
        "reason": "the papers were filed",
        "bridgeArrow": "↑",
    }
    RV.enforce_after_judging([later])
    assert later["bridgeArrow"] == "↓", later


def check_why_lines():
    rows = [
        {"sid": 1, "text": "The new effort is like an earlier trial.", "status": "argument",
         "assertion": "The new effort is like an earlier trial.", "reason": "an earlier trial",
         "type": "Association", "explanation": "The reason is the support given for this claim."},
        {"sid": 2, "text": "The hall stayed open because the posted hours cover the evening.", "status": "argument",
         "assertion": "The hall stayed open", "reason": "the posted hours cover the evening",
         "type": "Inspection", "explanation": "Inspection. The nearby sentence gives the reason."},
        {"sid": 3, "text": "The clerk stamps the page, then files the page.", "status": "argument",
         "assertion": "files the page", "reason": "The clerk stamps the page",
         "type": "Succession", "explanation": "The reason is the previous step."},
        {"sid": 4, "text": "The lamp stays warm because the bulb is new.", "status": "argument",
         "assertion": "The lamp stays warm", "reason": "the bulb is new",
         "type": "Inspection", "explanation": "The support is useful."},
    ]
    RV.enforce_after_judging(rows)
    for row in rows:
        why = row.get("explanation") or ""
        assert "support given for this claim" not in why.lower(), why
        assert "nearby sentence gives the reason" not in why.lower(), why
        assert "previous step" not in why.lower(), why
        if not why:
            continue
        assert why.endswith("."), why
        words = re.findall(r"[A-Za-z']+", why)
        run = 0
        for w in words:
            if w.lower() in {"the", "a", "an", "of", "to", "is", "or", "and", "for", "that"}:
                run = 0
            else:
                run += 1
                assert run < 5, why


def check_orphan_notes():
    plain = [
        "The shop launched twelve lamps in recent months.",
        "The hall holds forty chairs.",
        "Three clerks signed the evening sheet.",
        "The side door is blue.",
    ]
    for i, text in enumerate(plain, 1):
        row = [{"sid": i, "text": text, "status": "orphan", "assertion": text}]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Inspection", "r": "a short note", "a": text, "w": "Inspection."}})
        # If judging cannot keep a made-up reason, the note must not claim a repeat.
        if row[0]["status"] == "orphan":
            note = row[0].get("note") or ""
            assert "repeated as its own reason" not in note, (text, note)
            assert "reason" in note.lower() or "source" in note.lower() or "record" in note.lower(), note

    repeated = [{"sid": 9, "text": "The shade is blue because the shade is blue.", "status": "orphan",
                 "assertion": "The shade is blue because the shade is blue."}]
    RV.apply_decisions(repeated, {9: {"sid": 9, "s": "S", "t": "Definition", "r": "the shade is blue",
                                      "a": "The shade is blue", "w": "Definition."}})
    assert repeated[0]["status"] == "orphan"
    assert "repeated as its own reason" in (repeated[0].get("note") or "")

    note = RV._self_note("The shop launched twelve lamps in recent months.", "a nearby remark")
    assert "repeated as its own reason" not in note, note
    assert "factual count" in note.lower(), note
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def main():
    check_verb_arrows()
    check_why_lines()
    check_orphan_notes()
    print("OK: verb-bridge arrows, specific WHY lines, and orphan notes.")


if __name__ == "__main__":
    main()
