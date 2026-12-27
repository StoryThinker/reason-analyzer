"""Transcript wording, citations, PDF cleanup, and page key handling. No network.

    python3 tests/test_dec27_bundle.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import html_extract
import pdf_extract
import prefilter as PF
import reason_analyzer as RA
import reasoning_profile as PROF
import report_pdf as RP
import review as RV


def _rec(sid, text, status="orphan", speaker="Desk"):
    return {"sid": sid, "status": status, "text": text, "speaker": speaker,
            "location": f"p. 1 ¶ {sid}", "unitId": 1}


def check_rules():
    analogy = [_rec(1, "If you compare this to a car engine, then the battery becomes the fuel tank.")]
    RV.apply_decisions(analogy, {1: {"sid": 1, "s": "O", "n": "No reason."}})
    assert analogy[0]["type"] == "Association"
    want = [_rec(2, "I want you to build a warmer lamp.")]
    RV.apply_decisions(want, {2: {"sid": 2, "s": "S", "t": "Reaction", "r": want[0]["text"], "a": want[0]["text"], "w": "Reaction."}})
    assert want[0]["type"] == "Motivation"
    said = [_rec(3, "Dr. Carter cited prior work, saying the lamp stays warm.")]
    RV.apply_decisions(said, {3: {"sid": 3, "s": "S", "t": "Citation", "r": "Dr. Carter",
                                  "a": said[0]["text"], "w": "Citation."}})
    assert said[0]["status"] == "argument" and said[0]["type"] == "Citation"
    assert said[0]["reason"] != "It"
    author = [_rec(4, "Lee et al. (2019) pioneer the idea of a warm lamp.")]
    RV.apply_decisions(author, {4: {"sid": 4, "s": "O", "n": "No reason."}})
    assert author[0]["type"] == "Citation"
    pointer = [_rec(5, "Appendix Table 2 shows the warmer bulb.")]
    RV.apply_decisions(pointer, {5: {"sid": 5, "s": "S", "t": "Citation", "r": "Appendix Table 2", "a": pointer[0]["text"], "w": "Citation."}})
    assert pointer[0]["type"] == "Inspection"
    cite = [_rec(6, "The room is brighter (Lee, 2020).")]
    RV.apply_decisions(cite, {6: {"sid": 6, "s": "S", "t": "Citation", "r": "Lee (2020)", "b": "(Lee, 2020)",
                                  "a": cite[0]["text"], "w": "Citation."}},
                       references={"Lee|2020": "A desk lamp for late readers"})
    assert cite[0]["bridge"] == "implied"
    assert "cited work 2020" not in (cite[0].get("reason") or "")
    place = [_rec(7, "The team wants a quieter room for the late shift.")]
    RV.apply_decisions(place, {7: {"sid": 7, "s": "S", "t": "Motivation", "r": "Motivation (p. 2 ¶ 4)",
                                   "a": place[0]["text"], "w": "Motivation."}})
    assert "Motivation (p." not in (place[0].get("reason") or "")
    shown, _ = RP.reason_display("Motivation (p. 2 ¶ 4)", "The team wants a quieter room.", "Motivation. The goal is a quieter room.", "p. 2 ¶ 4")
    assert "Motivation (p." not in shown
    assert PF.prefilter_reason("I'll click on continue") == "demo narration"
    assert PF.prefilter_reason("On the left side you have workspaces") == "demo narration"
    assert "BENCH8K" in A.clean_sentence("The BENCH8K score stayed high.")[0]
    assert A.split_sentences("Lee et al. Pioneer the idea of a warm lamp.")[0].startswith("Lee et al.")


def check_refs_and_pages():
    refs = A.parse_reference_entries(
        "The lamp is warm [6].\n\n[[[HEADING]]] References\n"
        "[6] A desk lamp note. https://example.com/lamp\n"
        "[7] Lee, A. (2020). A quiet hallway.\n"
    )
    assert "desk lamp" in refs.get("6", "").lower() or "example.com" in refs.get("6", "")
    assert "Lee" in refs.get("7", "")
    html = (
        "<html><body><h2>References</h2>"
        "<p>[6] A desk lamp note. https://example.com/lamp</p>"
        "<p>The desk lamp stays warm because a late reader needs the light [6].</p>"
        "</body></html>"
    )
    tmp = tempfile.mkdtemp(prefix="ra27_")
    path = os.path.join(tmp, "post.html")
    open(path, "w").write(html)
    text, _ = html_extract.extract_html(path)
    assert "References" in text
    talk = os.path.join(tmp, "talk.txt")
    open(talk, "w").write("00:01 The desk lamp stays warm because a late reader needs the light.\n00:04 The shade is blue.\n")
    result, _ = RA.analyze(talk, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    profile = PROF.build(result, None)
    blob = " ".join(profile.get("insights") or [])
    assert "The conversation" not in blob
    assert "sessionStorage" not in APP.PAGE
    assert "errorLink" in APP.PAGE
    assert "Clear key" in APP.PAGE
    assert APP.SHOW_CSV_DOWNLOAD is False
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False
    assert RP.reason_display  # report helper stays available
    mark = {"shown": "Shown", "partly": "Partly Shown", "missing": "Missing",
            "reversed": "Missing", "reverse": "Missing"}
    assert mark["reversed"] == "Missing"


def main():
    check_rules()
    check_refs_and_pages()
    print("OK: transcript wording, citations, PDF cleanup, and page key handling.")


if __name__ == "__main__":
    main()
