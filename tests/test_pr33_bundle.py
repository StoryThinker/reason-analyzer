"""Final post-check path, splits, arrows, and held-belief anecdotes. No network.

    python3 tests/test_pr33_bundle.py
"""
import io, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import pipeline as PL
import reason_analyzer as RA
import reason_types as RT
import report_pdf as RP
import review as RV


def _rec(sid, text, status="orphan", speaker="Desk"):
    return {"sid": sid, "status": status, "text": text, "speaker": speaker,
            "location": f"p. 1 ¶ {sid}", "unitId": 1}


def check_keywords_and_reasons():
    bad = [
        ("Definition", "description", "The shade is wide because the frame is stiff."),
        ("Definition", "context", "The room stays bright because the bulb is new."),
        ("Association", "link", "The desk lamp works like a kettle."),
    ]
    for i, (kind, word, text) in enumerate(bad, 1):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": kind, "k": word, "r": text.split("because")[-1].strip() if "because" in text else "like a kettle",
                                     "a": text, "w": kind + "."}})
        if row[0].get("status") == "argument":
            assert (row[0].get("keyword") or "") != word
            assert word not in RT.chip_labels(kind)
            assert RV._allowed_keyword(kind, word) == ""
    summaries = [
        ("Static likeness to past case.", "The desk lamp works like a kettle that holds heat."),
        ("States instructional purpose.", "We want a warmer lamp for late readers."),
        ("(the sentence before)", "The room stays bright because the bulb is new."),
    ]
    for i, (reason, text) in enumerate(summaries, 10):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Association", "r": reason, "a": text, "w": reason}})
        assert row[0]["status"] == "orphan" or reason.lower() not in (row[0].get("reason") or "").lower()
    rebuts = [
        ("The warm lamp helps a late reader.", "Though that is not quite the same."),
        ("The shade stays wide.", "However, the cord is short."),
        ("The room stays bright.", "That's not what the meter showed."),
    ]
    for i, (claim, reply) in enumerate(rebuts, 20):
        rows = [_rec(i, claim, speaker="Alex Kim"), _rec(i + 1, reply, speaker="Blair Chen")]
        RV.apply_decisions(rows, {
            i: {"sid": i, "s": "S", "t": "Inspection", "r": reply, "a": claim, "w": "Inspection.", "rs": [i + 1]},
            i + 1: {"sid": i + 1, "s": "O", "n": "No."},
        })
        assert rows[0]["status"] == "orphan"
    leads = [
        "Here is the sequence I propose for a pilot.",
        "Here are the steps for the evening lamp.",
        "Here is the list of parts we will use.",
    ]
    for i, text in enumerate(leads, 30):
        row = [_rec(i, text, status="argument")]
        row[0].update({"type": "Succession", "reason": text, "assertion": text, "keyword": "sequence"})
        RV.enforce_after_judging(row)
        assert row[0]["status"] == "skipped"
    shared = "The first step is to warm the lamp."
    rows = [_rec(40, "Here is the sequence for the pilot."), _rec(41, "Next we widen the shade."), _rec(42, "Then we check the cord.")]
    for r in rows:
        r.update({"status": "argument", "type": "Succession", "reason": shared, "assertion": r["text"], "keyword": "sequence"})
    RV.enforce_after_judging(rows)
    kept = [r for r in rows if r.get("status") == "argument" and r.get("reason") == shared]
    assert len(kept) <= 1


def check_splits_arrows_and_belief():
    frames = [
        "I saw on the news that some scientist said the lamp stays warm.",
        "My uncle, who knows lamps, told me the cycle is natural.",
        "Lee reported that the shade stays wide.",
    ]
    for i, text in enumerate(frames, 50):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Citation", "k": "reference", "r": text, "a": text, "w": "Citation."}})
        if row[0].get("status") == "argument":
            assert row[0].get("assertion") != text
            assert row[0].get("type") == "Citation"
    whole = [
        "My neighbor agrees with me, and he reads a lot about lamps.",
        "My cousin agrees with me, and she reads a lot about shades.",
        "A friend agrees with me, and they read a lot about cords.",
    ]
    for i, text in enumerate(whole, 60):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Citation", "k": "reference", "r": "My neighbor agrees", "a": text, "w": "Citation."}})
        assert row[0]["status"] == "orphan" or row[0].get("keyword") != "reference"
    splits = [
        "Looking across all 4 clinics we visited, every clinic that kept a warm lamp saw glare fall.",
        "Looking across all 6 sites we visited, every site that widened the shade saw fewer errors.",
        "Over the last 3 months we checked, every desk that used a wide shade stayed readable.",
    ]
    for i, text in enumerate(splits, 70):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Induction", "r": text, "a": text, "w": "Induction."}})
        assert row[0]["status"] == "argument"
        assert row[0]["reason"] != row[0]["assertion"]
        assert row[0].get("bridgeArrow") == "↑"
    becauses = [
        "Because the bulb is new.",
        "Because the shade is wide.",
        "Because the cord is short.",
    ]
    for text in becauses:
        units = [
            {"id": 1, "speaker": "", "text": "The room stayed bright.", "label": "p. 1", "turn": 1, "section": None, "cues": []},
            {"id": 1, "speaker": "", "text": text, "label": "p. 1", "turn": 1, "section": None, "cues": []},
        ]
        recs = A.analyze_units(units, is_transcript=False)
        hit = next(r for r in recs if r["text"] == text)
        if hit.get("status") == "argument":
            assert (hit.get("reason") or "").strip().lower() != (hit.get("assertion") or "").strip().lower()
    dups = [
        ("The lamp stays warm because the bulb is new.", "The shade stays wide because the frame is stiff."),
        ("The room stays bright because the bulb is new.", "The page stays readable because the shade is wide."),
        ("The cord stays short because the desk is low.", "The hall stays dim because the door is shut."),
    ]
    for i, (a, b) in enumerate(dups, 80):
        rows = [_rec(i, a), _rec(i + 10, b)]
        rows[0]["quote"] = "Earlier context. " + a
        RV.apply_decisions(rows, {
            i: {"sid": i, "s": "S", "t": "Inspection", "r": b.split("because")[-1].strip(), "a": b, "w": "Inspection."},
            i + 10: {"sid": i + 10, "s": "S", "t": "Inspection", "r": b.split("because")[-1].strip(), "a": b, "w": "Inspection."},
        })
        assert rows[0].get("assertion") != rows[1].get("assertion") or rows[0]["status"] != "argument"
    priors = [
        ("The bulb is warm.", "The room stays bright."),
        ("The shade is wide.", "The page stays readable."),
        ("The cord is short.", "The desk stays clear."),
    ]
    for i, (reason, claim) in enumerate(priors, 90):
        rows = [_rec(i, reason), _rec(i + 1, claim)]
        rows[1].update({"status": "argument", "assertion": claim, "reason": reason, "type": "Inspection"})
        assert RV.bridge_arrow(rows[1], rows) == "↑"
        rows[0].update({"status": "argument", "assertion": reason, "reason": claim, "type": "Inspection"})
        assert RV.bridge_arrow(rows[0], rows) == "↓"
    beliefs = [
        "I still think the new lamp is bound to fail because my brother's shop tried it once and the bulb died.",
        "The claim is obviously a hoax because my cousin's desk lamp flickered once last winter.",
        "I still believe the shade plan will fail because our neighbor tried it once and the glare stayed.",
    ]
    for i, text in enumerate(beliefs, 100):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Reaction", "k": "emotion",
                                     "r": text.split("because", 1)[-1].strip(), "a": text.split("because", 1)[0].strip(),
                                     "w": "Reaction."}})
        assert row[0].get("type") == "Abduction"
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_pipeline():
    tmp = tempfile.mkdtemp(prefix="ra_pr33_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(
            "The desk lamp works like a kettle that holds heat.\n\n"
            "I still think the new lamp is bound to fail because my brother's shop tried it once and the bulb died.\n\n"
            "Looking across all 4 clinics we visited, every clinic that kept a warm lamp saw glare fall.\n\n"
            "The bulb is warm.\n\n"
            "The room stays bright.\n"
        )
    analysis = os.path.join(tmp, "out", "note_analysis.json")

    def send(payload):
        user = payload["messages"][-1]["content"]
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "A short note about a desk lamp."})}}]}
        if "Recheck these orphaned assertions." in user:
            sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
            dec = [{"sid": s, "s": "S", "t": "Inspection", "k": "description", "r": "Static likeness to past case.",
                    "a": "The room stays bright.", "w": "Static likeness to past case.", "rs": [s - 1]} for s in sids]
            return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}
        if "Assertions in order" in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        with open(analysis, encoding="utf-8") as fh:
            by = {r["sid"]: r for r in json.load(fh)["records"]}
        sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
        dec = []
        for s in sids:
            text = (by.get(s) or {}).get("text") or ""
            if "like a kettle" in text:
                dec.append({"sid": s, "s": "S", "t": "Definition", "k": "description", "r": "Static likeness to past case.",
                            "a": text, "w": "Static likeness to past case."})
            elif "bound to fail" in text:
                dec.append({"sid": s, "s": "S", "t": "Reaction", "k": "emotion", "r": text.split("because", 1)[-1].strip(),
                            "a": text.split("because", 1)[0].strip(), "w": "Reaction."})
            elif "Looking across" in text:
                dec.append({"sid": s, "s": "S", "t": "Induction", "k": "patterns", "r": text, "a": text, "w": "Induction."})
            elif text.startswith("The room stays bright"):
                dec.append({"sid": s, "s": "S", "t": "Inspection", "k": "context", "r": "The bulb is warm.",
                            "a": text, "w": "Inspection.", "rs": [s - 1]})
            else:
                dec.append({"sid": s, "s": "O", "n": "No reason."})
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}

    buf = io.StringIO()
    old = sys.stderr
    sys.stderr = buf
    try:
        res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", model="grok-4.3",
                     progress=lambda m: None, transport=send, recheck=True)
    finally:
        sys.stderr = old
    assert res["judged"] is True
    judged = os.path.join(tmp, "out", "note_judged_analysis.json")
    if not os.path.isfile(judged):
        judged = analysis
    with open(judged, encoding="utf-8") as fh:
        recs = json.load(fh)["records"]
    text = re.sub(r"\s+", " ", subprocess.check_output(["pdftotext", "-layout", res["pdf"], "-"], text=True))
    assert "DEFINITION (DESCRIPTION)" not in text
    assert "DEFINITION (CONTEXT)" not in text
    assert "Static likeness to past case" not in text
    for r in recs:
        if r.get("status") == "argument":
            assert (r.get("keyword") or "") not in ("description", "context", "link")
            assert "Static likeness" not in (r.get("reason") or "")
            if "bound to fail" in (r.get("text") or ""):
                assert r.get("type") == "Abduction"
            if "Looking across" in (r.get("text") or ""):
                assert r.get("reason") != r.get("assertion")
            if (r.get("text") or "").startswith("The room stays bright"):
                assert r.get("bridgeArrow") == "↑"
    # merge path also runs the final pass
    assert hasattr(RA, "merge")


def _free(text):
    units = [{"id": 1, "speaker": "", "text": text, "label": "p. 1", "turn": 1, "section": None, "cues": []}]
    return A.analyze_units(units, is_transcript=False)[0]


def check_regressions():
    kept = [
        ("Over the weekend, the roads were closed because heavy snow buried the town.", "heavy snow"),
        ("Over the hill, the lamps stayed warm because the shed blocked the wind.", "shed blocked"),
        ("Across the street, the shop closed because the owner retired.", "owner retired"),
    ]
    for i, (text, bit) in enumerate(kept, 200):
        row = [_rec(i, text)]
        reason = text.split("because", 1)[-1].strip()
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Inspection", "r": reason, "a": text.split("because", 1)[0], "w": "Inspection."}})
        assert row[0]["status"] == "argument"
        assert bit in (row[0].get("reason") or "").lower()
        assert not (row[0].get("reason") or "").lower().startswith(("over the weekend", "over the hill", "across the street"))
        free = _free(text)
        if free.get("status") == "argument":
            assert bit in (free.get("reason") or "").lower()
    scopes = [
        "Looking across all four clinics, every clinic that shortened its form saw fewer dropouts.",
        "Across our last 6 weeks, evening visits averaged 40%.",
        "Over the last 4 months, every desk that used a wide shade stayed readable.",
    ]
    for i, text in enumerate(scopes, 210):
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Induction", "r": text, "a": text, "w": "Induction."}})
        assert row[0]["status"] == "argument"
        assert row[0]["reason"] != row[0]["assertion"]
        assert row[0]["reason"].lower().split()[0] in ("looking", "across", "over")
    observations = [
        "I saw water entering the basement, so the pump is broken.",
        "We noticed the cord smoking, so the lamp was switched off.",
        "I observed the shade slipping, therefore the page went dark.",
    ]
    for i, text in enumerate(observations, 220):
        assert RV.claim_without_source(text, "") == text
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Inspection", "r": text.split(",", 1)[0], "a": text, "w": "Inspection."}})
        assert row[0].get("type") != "Citation"
        assert (row[0].get("reason") or "").strip().lower() not in ("i saw", "we noticed", "i observed")
        free = _free(text)
        assert free.get("type") != "Citation"
    frames = [
        "The vendor said the update would be free.",
        "People say the bridge is unsafe.",
        "Someone said the hall stays open.",
    ]
    for i, text in enumerate(frames, 230):
        claim = RV.claim_without_source(text, "")
        assert claim != text and len(claim.split()) >= 3
        row = [_rec(i, text)]
        RV.apply_decisions(row, {i: {"sid": i, "s": "S", "t": "Citation", "k": "hearsay", "r": text, "a": text, "w": "Citation."}})
        assert row[0]["status"] == "argument" and row[0].get("type") == "Citation"
    arrows = [
        ("On Mondays the machines are shut down.", "The factory output drops sharply on Mondays."),
        ("At dusk the hallway lights are dimmed.", "The evening shift slows at dusk."),
        ("After lunch the front desk is empty.", "Visitor waits grow after lunch."),
    ]
    for i, (reason, claim) in enumerate(arrows, 240):
        rows = [_rec(i, reason), _rec(i + 1, claim)]
        rows[1].update({"status": "argument", "assertion": claim, "reason": reason, "type": "Inspection", "reasonSid": i})
        assert RV.bridge_arrow(rows[1], rows) == "↑"
        rows[1].pop("reasonSid", None)
        assert RV.bridge_arrow(rows[1], rows) == "↑"
        later = [_rec(i + 5, claim), _rec(i + 6, reason)]
        later[0].update({"status": "argument", "assertion": claim, "reason": reason, "type": "Inspection", "reasonSid": i + 6})
        assert RV.bridge_arrow(later[0], later) == "↓"
    same = [
        ("The room stays bright because the bulb is new.", "the bulb is new", "The room stays bright"),
        ("The page stays readable because the shade is wide.", "the shade is wide", "The page stays readable"),
        ("Because the cord is short, the desk stays clear.", "Because the cord is short", "the desk stays clear"),
    ]
    for text, reason, assertion in same:
        rec = {"sid": 3, "text": text, "assertion": assertion, "reason": reason}
        arrow = RV.bridge_arrow(rec, [rec])
        assert arrow in ("↑", "↓")
        if text.lower().startswith("because"):
            assert arrow == "↑"


def main():
    check_keywords_and_reasons()
    check_splits_arrows_and_belief()
    check_regressions()
    check_pipeline()
    print("OK: final post-checks, splits, arrows, and held-belief anecdotes.")


if __name__ == "__main__":
    main()
