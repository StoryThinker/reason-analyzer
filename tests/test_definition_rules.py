"""Definition is a property the claim follows from, and colon labels are not assertions. No network.

    python3 tests/test_definition_rules.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import reason_analyzer as RA
import reason_types as RT
import report_pdf as RP
import app as APP


def check_prompts():
    text = AJ.system_prompt()
    for phrase in ("built to do", "because X is/has", "describes how it works", "not an assertion"):
        assert phrase in text, phrase
    rec = AJ.recheck_prompt([{"kind": "orphan", "text": "[1] p. 1 ¶ 1 A short claim."}], "Outline.")
    assert "Definition" in rec and "property, capability, or purpose" in rec
    for phrase in ("GOAL-SCOPED SUPPORT", "Motivation (goal)", "p. N", "The shade is blue"):
        assert phrase in text, phrase
        assert phrase in rec, phrase
    assert "property" in RT.TYPE_DESCRIPTIONS["Definition"].lower()
    guide = open(os.path.join(os.path.dirname(HERE), "REVIEW_GUIDE.md"), encoding="utf-8").read()
    assert "designed to keep a late reader awake" in guide
    assert "goal stated once" in guide.lower()
    assert "A description by itself is not this type" in guide or "description by itself is not Definition" in guide
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_labels_and_fallback():
    assert A.label_heading("Slow planner:")
    assert A.label_heading("Warm bulb:")
    assert not A.label_heading("The lamp stays on the desk because the cord is short.")
    assert not A.label_heading("The lamp stays on the desk because the cord is short:")
    tmp = tempfile.mkdtemp(prefix="ra_def_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("Slow planner:\n\nThe lamp stays on the desk because the cord is short.\n")
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    claims = [r["text"] for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert any("cord is short" in t for t in claims)
    assert not any(t.strip().lower().startswith("slow planner") for t in claims)
    assert any(r.get("skipReason") == "heading or label" for r in result["records"])
    assert RT.weak_definition_support("describes how it works", "nearby sentence describes structure", "The lamp is bright.")
    assert RT.weak_definition_support("The lamp is built to light a desk", "", "The lamp is built to light a desk")
    assert not RT.weak_definition_support(
        "it has two bulbs, one for the page and one for the room",
        "built-in capability",
        "The reading lamp is built to light a whole desk")
    kept = AJ.accept_recheck(
        {"s": "O", "sid": 1},
        {"sid": 1, "s": "S", "t": "Definition", "r": "it has two bulbs, one for the page and one for the room",
         "w": "the claim follows from that capability", "a": "The reading lamp is built to light a whole desk"})
    assert kept and kept["s"] == "S"
    dropped = AJ.accept_recheck(
        {"s": "O", "sid": 2},
        {"sid": 2, "s": "S", "t": "Definition", "r": "describes how it works", "w": "nearby sentence describes structure",
         "a": "The lamp is bright."})
    assert dropped is None


def check_citation_vs_analogy():
    text = AJ.system_prompt()
    rec = AJ.recheck_prompt([{"kind": "orphan", "text": "[1] p. 1 ¶ 1 A short claim."}], "Outline.")
    for phrase in ("inspired by", "bare reference marker"):
        assert phrase in text, phrase
    assert "inspired by" in rec.lower()
    assert "bare reference marker" in rec
    assert RT.bare_reference_marker("NX12")
    assert RT.bare_reference_marker("[12]")
    assert RT.bare_reference_marker("(Lee, 2020)")
    assert not RT.bare_reference_marker("inspired by an old library lamp")
    span = RT.analogy_span("The desk lamp is Northstar [12], which is inspired by an old library lamp.")
    assert not span.lower().startswith("inspired by")
    tmp = tempfile.mkdtemp(prefix="ra_cite_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("The desk lamp is Northstar [12], which is inspired by an old library lamp.\n\n"
                "The room is brighter, as shown by the lighting study (Lee, 2020).\n\n"
                "The shade is based on an old library lamp.\n")
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    by = {r["text"]: r for r in result["records"] if r["status"] == "argument"}
    inspired = next(r for t, r in by.items() if "inspired by" in t)
    assert inspired["type"] in ("Motivation", "Induction")
    assert "inspired by" in inspired["reason"].lower()
    assert "[12]" not in inspired["reason"]
    modeled = next(r for t, r in by.items() if t.startswith("The shade is based on"))
    assert modeled["type"] == "Association"
    cited = next(r for t, r in by.items() if "as shown by" in t)
    assert cited["type"] == "Citation"
    assert "lighting study" in cited["reason"].lower()
    assert cited["reason"].strip("() .") != "Lee, 2020"
    fixed, _ = RP.reason_display("NX12", "The desk lamp is Northstar, which is inspired by an old library lamp.", "", "")
    assert "inspired by" in fixed.lower() and "NX12" not in fixed
    retarget = AJ.accept_recheck(
        {"s": "O", "sid": 3},
        {"sid": 3, "s": "S", "t": "Citation", "r": "NX12", "w": "cites source",
         "a": "The desk lamp is Northstar [12], which is inspired by an old library lamp."})
    assert retarget["t"] in ("Citation", "Motivation", "Induction", "Association")


def main():
    check_prompts()
    check_labels_and_fallback()
    check_citation_vs_analogy()
    print("OK: Definition needs a property the claim follows from, and colon labels are not assertions.")


if __name__ == "__main__":
    main()
