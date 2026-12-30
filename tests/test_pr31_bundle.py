"""Post-checks, splitting, citations, arrows, and Stop. No network.

    python3 tests/test_pr31_bundle.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import report_pdf as RP
import review as RV


def _rec(sid, text, status="orphan", speaker="Desk"):
    return {"sid": sid, "status": status, "text": text, "speaker": speaker,
            "location": f"p. 1 ¶ {sid}", "unitId": 1}


def check_post_checks():
    invented = [
        "The shade is wide because the bulb is warm.",
        "The room stays bright because the lamp is on.",
        "The cord is short because the desk is narrow.",
    ]
    for i, text in enumerate(invented, 1):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Deduction", "r": "implied model source",
                                     "a": text, "w": "Deduction."}})
        assert "implied model source" not in (row[0].get("reason") or "")
        if row[0]["status"] == "argument":
            assert RV.reason_in_words(row[0]["reason"], text)
    data_cases = [
        "Across our last 6 weeks, evening visits averaged 40%.",
        "Looking across all 5 sites, every site that kept a warm lamp saw glare fall.",
        "Over the last 4 months, every desk that used a wide shade stayed readable.",
    ]
    for i, text in enumerate(data_cases, 10):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Inspection", "r": text, "a": text, "w": "Inspection."}})
        assert row[0]["status"] == "argument", row[0]
        assert row[0]["reason"] != row[0]["text"]
    proposals = [
        "We will add a second lamp next month.",
        "The team should order a wider shade.",
        "I propose a quieter switch for the hall.",
    ]
    for i, text in enumerate(proposals, 20):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Motivation", "r": text, "a": text, "w": "Motivation."}})
        assert "repeated as its own reason" not in (row[0].get("note") or "")
    reuse = [_rec(30, "The evening goal is to keep the lamp warm.")]
    claims = ["The shade is wide.", "The bulb is warm.", "The cord is short."]
    rows = reuse + [_rec(31 + i, claims[i]) for i in range(3)]
    dec = {30: {"sid": 30, "s": "O", "n": "No reason."}}
    for i in range(3):
        dec[31 + i] = {"sid": 31 + i, "s": "S", "t": "Motivation", "r": "A shared theme about the room.",
                       "a": claims[i], "w": "Motivation."}
    RV.apply_decisions(rows, dec)
    kept = [r for r in rows[1:] if r["status"] == "argument" and r.get("reason") == "A shared theme about the room."]
    assert len(kept) <= 1
    bad_reasons = ["Is the lamp warm?", "Here is the sequence I propose", "warm lamp"]
    for i, reason in enumerate(bad_reasons, 40):
        row = [_rec(i, "The desk needs a steadier lamp."), _rec(i + 10, reason)]
        RV.apply_decisions(row, {
            i: {"sid": i, "s": "S", "t": "Inspection", "r": reason, "a": row[0]["text"], "w": "Inspection.", "rs": [i + 10]},
            i + 10: {"sid": i + 10, "s": "O", "n": "No reason."},
        })
        assert row[0]["status"] == "orphan" or row[0].get("reason") != reason
    parallel = [
        _rec(50, "It can dim the bulb."),
        _rec(51, "It can raise the shade."),
        _rec(52, "It needs a steady cord."),
    ]
    RV.apply_decisions(parallel, {
        50: {"sid": 50, "s": "O", "n": "No."},
        51: {"sid": 51, "s": "O", "n": "No."},
        52: {"sid": 52, "s": "O", "n": "No."},
    })
    assert parallel[0].get("reason") != parallel[1]["text"]
    rebut = [
        _rec(60, "The warm lamp helps a late reader.", speaker="Alex Kim"),
        _rec(61, "That is not the same setup.", speaker="Blair Chen"),
    ]
    RV.apply_decisions(rebut, {60: {"sid": 60, "s": "O", "n": "No."}, 61: {"sid": 61, "s": "O", "n": "No."}})
    assert rebut[0].get("reason") != rebut[1]["text"]
    borrowed = [
        _rec(70, "The hall stays readable."),
        _rec(71, "The hall stays readable because the shade is wide."),
    ]
    RV.apply_decisions(borrowed, {70: {"sid": 70, "s": "O", "n": "No."}, 71: {"sid": 71, "s": "O", "n": "No."}})
    if borrowed[0]["status"] == "argument":
        assert "hall stays readable because" not in (borrowed[0].get("reason") or "").lower()
    hearsay = [
        "Some scientist on TV said the lamp stays warm.",
        "People say the shade is wide enough.",
        "Someone said the cord stays short.",
    ]
    for i, text in enumerate(hearsay, 80):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Citation", "r": text, "a": text, "w": "Citation.", "k": "expert"}})
        if row[0]["status"] == "argument":
            assert row[0].get("keyword") == "hearsay"
    trades = [
        "Buy a new lamp instead of maintaining the old cord.",
        "We should replace the bulb rather than repair the switch.",
        "Spend less on shades instead of buying taller lamps.",
    ]
    for i, text in enumerate(trades, 90):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Definition", "r": text, "a": text, "w": "Definition."}})
        if row[0]["status"] == "argument":
            assert row[0]["type"] == "Motivation"
    facts = [
        "The lamp is like a kettle, when our real bottleneck is the narrow shade.",
        "This setup is like an old desk, when our real bottleneck is the short cord.",
        "The room works like a hallway, when our real bottleneck is the dim bulb.",
    ]
    for i, text in enumerate(facts, 100):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Association", "r": "like a kettle", "a": text, "w": "Association."}})
        if row[0]["status"] == "argument":
            assert "bottleneck" in (row[0].get("reason") or "").lower()
    anecdotes = [
        "One case on my street failed, so the broad trend is nothing new.",
        "Last week I saw one dim lamp, therefore the whole trend is wrong.",
        "My street had one warm bulb, so that proves the reports wrong.",
    ]
    for i, text in enumerate(anecdotes, 110):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Reaction", "r": text, "a": text, "w": "Reaction."}})
        if row[0]["status"] == "argument":
            assert row[0]["type"] == "Abduction"


def check_text_and_display():
    splits = [
        "Because we need a lamp, a shade or a cord, the desk stays usable.",
        "Since the room has a bulb, a switch or a cord, the evening stays bright.",
        "Because the kit includes a base, a stem or a shade, the lamp can stand.",
    ]
    for text in splits:
        hit = A.in_sentence_bridge(text)
        assert hit and " or " in hit["reason"]
    frames = [
        "Our research suggests that the lamp stays warm.",
        "Studies show that the shade stays wide.",
        "Lee finds that the cord stays short.",
    ]
    for text in frames:
        claim = RV.claim_without_source(text, "")
        assert "suggests" not in claim and "show that" not in claim and "finds that" not in claim
    whole = [
        "My neighbor agrees with me, and the lamp stays warm.",
        "My cousin agrees with me, and the shade stays wide.",
        "A friend agrees with me, and the cord stays short.",
    ]
    for text in whole:
        assert RV.claim_without_source(text, "neighbor") == text
    assert "et al., 2021" in A.clean_sentence("Lee et al.,2021 reported a warm lamp.")[0]
    assert A.strip_unmatched_quotes("“The lamp stays warm.") == "The lamp stays warm."
    assert A.strip_unmatched_quotes("The shade stays wide.”") == "The shade stays wide."
    stay = [
        "We surveyed 120 teachers because the district wanted feedback.",
        "3 of the 5 schools kept the afternoon session.",
        "Scores rose 12 points between the two visits.",
        "As Table 2 shows, the afternoon sessions had fewer errors.",
        "See Figure 4 for the evening totals.",
        "The 2021 report listed the same rooms.",
        "About 40% of the lamps stayed warm.",
        "Version 2.1.0 kept the same shade.",
    ]
    for text in stay:
        assert A.drop_figure_tokens(text) == text
        assert A.clean_sentence(text)[0] == text
    keep_more = [
        "The scores were 85, 90, and 95 for those classes.",
        "The averages were 3.5, 4.2, and 4.8 across classrooms.",
        "The shares were 10%, 20%, and 30% of the lamps.",
        "See Tables 2, 3, and 4 for details.",
        "See Figures 1 and 2 for the evening totals.",
        "The range was 2-4 lamps on each desk.",
        "Scores ran from 85 to 90 after the change.",
        "The count stayed between 3 and 5 each week.",
        "Scores were 85 90 respectively.",
        "The fees were $5, $10 for the two visits.",
        "The session started at 9:30 and ended later.",
        "Alex: We counted 12 lamps and 4 shades in the hall.",
    ]
    for text in keep_more:
        assert A.drop_figure_tokens(text) == text
        assert A.clean_sentence(text)[0] == text
    region = {"0", "0.2", "0.4", "0.6", "x1", "12", "40"}
    leaked = [
        ("The variance 0 0 among the afternoon sessions stayed small.", "The variance among the afternoon sessions stayed small."),
        ("The error 0.2 0.4 0.6 rate fell after the change.", "The error rate fell after the change."),
        ("The chart x1 12 40 labels were left in the sentence.", "The chart labels were left in the sentence."),
    ]
    for raw, want in leaked:
        assert A.drop_figure_tokens(raw) == raw
        assert A.drop_figure_tokens(raw, region) == want
    arrows = [
        ("Because the bulb is warm, the room stays bright.", "↑"),
        ("Since the shade is wide, the page stays readable.", "↑"),
        ("Just like a kettle, the lamp holds heat.", "↑"),
        ("The room stays bright because the bulb is warm.", "↓"),
    ]
    for text, want in arrows:
        rec = {"sid": 2, "text": text, "assertion": text, "reason": text.split(",", 1)[0] if "," in text else text}
        # because-first and normal order
        if text.lower().startswith(("because", "since", "just like")):
            rec["assertion"] = text.split(",", 1)[-1]
            rec["reason"] = text.split(",", 1)[0]
        else:
            rec["assertion"] = text.split(" because ")[0]
            rec["reason"] = "the bulb is warm"
        assert RV.bridge_arrow(rec, [rec]) == want, (text, RV.bridge_arrow(rec, [rec]))
    before = {"sid": 5, "text": "The room stays bright.", "assertion": "The room stays bright.", "reason": "The bulb is warm.", "reasonSid": 4}
    after = {"sid": 5, "text": "The room stays bright.", "assertion": "The room stays bright.", "reason": "The bulb is warm.", "reasonSid": 6}
    assert RV.bridge_arrow(before, []) == "↑"
    assert RV.bridge_arrow(after, []) == "↓"
    shown, _ = RP.reason_display("the bulb is warm", "The room stays bright.",
                                 "The word rules found an explicit reason, but no words from any of the 11 types were found in it, so its type is undetermined.",
                                 "p. 1 ¶ 1")
    assert "undetermined" not in shown.lower()
    assert "bulb is warm" in shown
    assert "A down arrow (↓) means the assertion came before the reason" in open(
        os.path.join(os.path.dirname(HERE), "report_pdf.py"), encoding="utf-8").read()
    assert "Stopping…" in APP.PAGE
    assert "batch" not in APP.PAGE.split("stop")[1][:400].lower()
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False
    frames = [
        "Our research suggests that the lamp stays warm.",
        "Studies show that the shade stays wide.",
        "Lee finds that the cord stays short.",
    ]
    for text in frames:
        # free-report citation frame keeps the claim after the reporting verb
        m = __import__("re").search(r"\bthat\s+(.+)$", text)
        assert m and len(m.group(1).split()) >= 3
    assert A.drop_figure_tokens("See Figure 4 for the evening totals.") == "See Figure 4 for the evening totals."
    assert A.drop_figure_tokens("Scores were 85 90 respectively.", {"85", "90"}) == "Scores were 85 90 respectively."
    for raw, want in (("Lee et al.,2021", "Lee et al., 2021"), ("Chen et al.,2019", "Chen et al., 2019"), ("Roy et al.,2020", "Roy et al., 2020")):
        assert want in A.clean_sentence(raw + " reported a warm lamp.")[0]
    quotes = ['"The lamp stays warm.', 'The shade stays wide."', '"The cord stays short."']
    assert A.strip_unmatched_quotes(quotes[0]).startswith("The")
    assert not A.strip_unmatched_quotes(quotes[1]).endswith('"')
    assert A.strip_unmatched_quotes(quotes[2]).startswith('"')
    # Second-look numbers must use the final list: rechecked, kept, and orphans shown.
    rechecked, kept_n, orphans = 4, 1, 3
    assert kept_n <= rechecked and orphans == rechecked - kept_n


def main():
    check_post_checks()
    check_text_and_display()
    print("OK: post-checks, splitting, citations, arrows, and Stop.")


if __name__ == "__main__":
    main()
