"""Reason polish: grounded reasons, reporting frames, scope, cuts, reuse, and free reports.

    python3 tests/test_pr34_bundle.py
"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import report_pdf as RP
import review as RV


def _rec(sid, text, status="orphan"):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk",
            "location": f"p. 1 ¶ {sid}", "unitId": 1}


def _free(text):
    units = [{"id": 1, "speaker": "", "text": text, "label": "p. 1", "turn": 1, "section": None, "cues": []}]
    recs = A.analyze_units(units, False)
    A.finish(recs, {"speakers": []}, {}, [])
    return recs[0]


def check_grounded_reasons():
    summaries = [
        ("It's like when they said the spare fuel would last until 2010 - that never happened either.",
         "Compares to past failed prediction."),
        ("The desk lamp works as if it were a small kettle.",
         "Compares to past failed prediction."),
        ("This shade is like when the old library lamp stayed cool.",
         "States purpose of the comparison."),
    ]
    for i, (text, summary) in enumerate(summaries, 1):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Association", "r": summary, "a": text, "w": summary}})
        assert row[0]["status"] == "orphan" or summary.lower() not in (row[0].get("reason") or "").lower()
        if row[0]["status"] == "argument":
            assert RV.reason_in_words(row[0]["reason"], text)
            assert (row[0].get("reason") or "").strip().lower() != (row[0].get("explanation") or "").strip().lower()
    kept = [
        "The room stays bright because the bulb is new.",
        "The page stays readable because the shade is wide.",
        "The desk stays clear because the cord is short.",
    ]
    for i, text in enumerate(kept, 10):
        reason = text.split("because", 1)[-1].strip()
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Inspection", "r": reason, "a": text.split("because", 1)[0], "w": "Inspection."}})
        assert row[0]["status"] == "argument"
        assert "bulb" in row[0]["reason"] or "shade" in row[0]["reason"] or "cord" in row[0]["reason"]


def check_frames_and_scope():
    frames = [
        "I saw on the news last week that some scientist said prices aren't actually rising that much.",
        "My uncle, who's really smart about these things, told me it's all just a natural cycle.",
        "People say the evening bus is often late.",
    ]
    for i, text in enumerate(frames, 20):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Citation", "k": "expert", "r": text, "a": text, "w": "Citation."}})
        assert row[0]["status"] == "argument" and row[0]["type"] == "Citation"
        assert row[0]["assertion"] != text
        assert row[0].get("bridgeArrow") == "↑"
        if re.search(r"\b(some scientist|people say|someone said)\b", text, re.I):
            assert row[0].get("keyword") == "hearsay"
    observations = [
        "I saw water entering the basement, so the pump is broken.",
        "We noticed the cord smoking, so the lamp was switched off.",
        "I observed the shade slipping, therefore the page went dark.",
    ]
    for text in observations:
        free = _free(text)
        assert free.get("type") != "Citation"
        row = [_rec(30, text)]
        RV.apply_decisions(row, {30: {"sid": 30, "s": "S", "t": "Inspection", "r": text.split(",", 1)[0], "a": text, "w": "Inspection."}})
        assert row[0].get("type") != "Citation"
    scopes = [
        "Across our last six Fridays, afternoon no-show rates averaged 31 percent.",
        "Over the last four Mondays, late starts averaged 12 percent.",
        "Across three evening shifts, every shift that added a lamp saw fewer errors.",
    ]
    for i, text in enumerate(scopes, 40):
        assert RV.data_scope_split(text)
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Inspection", "r": text, "a": text, "w": "Inspection."}})
        assert row[0]["status"] == "argument"
        assert row[0]["reason"] != row[0]["assertion"]
    negatives = [
        "Over the weekend, the roads were closed because heavy snow buried the town.",
        "Over the hill, the lamps stayed warm because the shed blocked the wind.",
        "Across the street, the shop closed because the owner retired.",
    ]
    for i, text in enumerate(negatives, 50):
        assert RV.data_scope_split(text) is None
        row = [_rec(i, text)]
        reason = text.split("because", 1)[-1].strip()
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Inspection", "r": reason, "a": text.split("because", 1)[0], "w": "Inspection."}})
        assert "because" not in (row[0].get("reason") or "").lower() or "snow" in (row[0].get("reason") or "").lower() or "shed" in (row[0].get("reason") or "").lower() or "owner" in (row[0].get("reason") or "").lower()
        assert not (row[0].get("reason") or "").lower().startswith(("over the weekend", "over the hill", "across the street"))


def check_cuts_reuse_and_free():
    cuts = [
        ("We should leave before five o'clock.", "before five o'cl"),
        ("The lamp doesn't stay warm after dusk.", "The lamp doesn"),
        ("It's the shade that keeps the page readable.", "It"),
    ]
    for sentence, cut in cuts:
        fixed = RV._finish_cut_word(cut, sentence)
        assert not fixed.endswith(("o'cl", "doesn"))
        if "o'clock" in sentence:
            assert "o'clock" in fixed
    rows = [
        _rec(60, "The first note repeats the lamp line."),
        _rec(61, "The second note repeats the lamp line."),
    ]
    rows[0].update({"status": "argument", "type": "Inspection", "reason": "The bulb is warm.", "assertion": rows[0]["text"]})
    rows[1].update({"status": "argument", "type": "Inspection", "reason": "The bulb is warm", "assertion": rows[1]["text"]})
    RV._limit_reason_reuse(rows)
    kept = [r for r in rows if r.get("status") == "argument"]
    assert len(kept) == 1
    free_cases = [
        "I want to be the first person in my family to finish the night course.",
        "We hope to keep the reading room open after dusk.",
        "The team wants a quieter lamp for late readers.",
    ]
    for text in free_cases:
        free = _free(text)
        reason = free.get("reason") or ""
        assert "the reason uses words linked to" not in reason.lower()
        shown, _ = RP.reason_display(reason, free.get("assertion") or text, free.get("explanation") or "", "")
        assert "the reason uses words linked to" not in shown.lower()
    arrows = [
        ("On Mondays the machines are shut down.", "The factory output drops sharply on Mondays."),
        ("At dusk the hallway lights are dimmed.", "The evening shift slows at dusk."),
        ("After lunch the front desk is empty.", "Visitor waits grow after lunch."),
    ]
    for i, (reason, claim) in enumerate(arrows, 70):
        rows = [_rec(i, reason), _rec(i + 1, claim)]
        rows[1].update({"status": "argument", "assertion": claim, "reason": reason, "type": "Inspection", "reasonSid": i})
        assert RV.bridge_arrow(rows[1], rows) == "↑"
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def main():
    check_grounded_reasons()
    check_frames_and_scope()
    check_cuts_reuse_and_free()
    print("OK: grounded reasons, reporting frames, scope, cuts, reuse, and free reports.")


if __name__ == "__main__":
    main()
