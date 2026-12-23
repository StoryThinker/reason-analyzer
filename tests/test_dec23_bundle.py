"""List limits, batch caps, citations, judging rules, and page wording. No network.

    python3 tests/test_dec23_bundle.py
"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import prefilter as PF
import reason_analyzer as RA
import report_pdf as RP
import review as RV


def _rec(sid, text, status="orphan", unit=1):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk",
            "location": f"p. 1 ¶ {sid}", "unitId": unit, "idxInUnit": sid}


def check_lists_and_batches():
    rows = [
        _rec(1, "Key parts include:", status="skipped"),
        _rec(2, "- Warm bulb"),
        _rec(3, "- Short cord"),
        _rec(4, "The room stays quiet after the list ends, and a late reader can still finish the page."),
        _rec(5, "A second paragraph talks about the hallway clock and the closed door."),
    ]
    rows[0]["skipReason"] = "not an assertion (pre-filter: list lead-in)"
    RV.apply_decisions(rows, {
        2: {"sid": 2, "s": "O", "n": "No reason."},
        3: {"sid": 3, "s": "O", "n": "No reason."},
        4: {"sid": 4, "s": "O", "n": "No reason."},
        5: {"sid": 5, "s": "O", "n": "No reason."},
    })
    assert rows[1]["status"] != "orphan"
    assert rows[2]["status"] != "orphan"
    assert rows[3]["status"] == "orphan"
    assert rows[4]["status"] == "orphan"
    giant = " ".join(f"The desk lamp stays warm for reader {i}." for i in range(1, 61))
    tmp = tempfile.mkdtemp(prefix="ra23_")
    path = os.path.join(tmp, "page.txt")
    open(path, "w").write(giant)
    result, out = RA.analyze(path, os.path.join(tmp, "out"), review=True, batch_size=18, write_pdf=False, quiet=True)
    sizes = []
    for bp in out["review"]["batches"]:
        text = open(bp, encoding="utf-8").read()
        sizes.append(sum(1 for ln in text.splitlines() if ln.startswith("[") and "] " in ln[:8]))
    assert sizes and max(sizes) <= 18, sizes
    assert len(sizes) >= 3


def check_citations_and_judging():
    body = (
        "1. The lamp stays warm for a late reader.\n"
        "2. The shade is wide enough for a book.\n\n"
        "References\n"
        "1. Lee, A. (2020). A desk lamp for late readers.\n"
        "2. Chen, B. (2019). A short queue at the desk.\n"
    )
    refs = A.parse_reference_entries(body)
    assert refs.get("1", "").startswith("Lee")
    assert "lamp stays" not in refs.get("1", "")
    assert A.parse_reference_entries("1. The lamp stays warm.\n2. The shade is wide.\n") == {}
    row = [_rec(6, "The reading model11 is ready [1].")]
    RV.apply_decisions(row, {6: {"sid": 6, "s": "O", "n": "No reason."}}, references=refs)
    assert row[0]["type"] == "Citation"
    assert "Lee" in row[0]["reason"]
    assert "cited work" not in row[0]["reason"]
    assert "11" not in row[0]["assertion"]
    glued = A.clean_sentence("The reading model11Shows a warm pool.")[0]
    assert "model11Shows" not in glued
    assert "i.e." in A.clean_sentence("The lamp dims (I.e., every few steps).")[0]
    informal = [_rec(7, "My neighbor told me the lamp stays warm.")]
    RV.apply_decisions(informal, {7: {"sid": 7, "s": "S", "t": "Citation", "r": informal[0]["text"],
                                      "a": informal[0]["text"], "w": "Citation."}})
    assert informal[0]["status"] == "argument" and informal[0]["type"] == "Citation"
    assert "neighbor" in informal[0]["reason"].lower()
    cousin = [_rec(8, "My cousin agrees with me that the shade is wide.")]
    RV.apply_decisions(cousin, {8: {"sid": 8, "s": "O", "n": "No reason."}})
    assert cousin[0]["status"] == "argument" and cousin[0]["type"] == "Citation"
    pair = [
        _rec(9, "A warm lamp is not the same as a bright lamp."),
        _rec(10, "The warm lamp helps a late reader, while the bright lamp only lights the desk."),
    ]
    RV.apply_decisions(pair, {
        9: {"sid": 9, "s": "O", "n": "No reason."},
        10: {"sid": 10, "s": "O", "n": "No reason."},
    })
    assert pair[0]["status"] == "argument"
    assert pair[1]["status"] != "orphan"
    goal = [_rec(11, "The team is seeking a quieter room for the late shift.")]
    RV.apply_decisions(goal, {11: {"sid": 11, "s": "O", "n": "No reason."}})
    assert goal[0]["status"] == "argument" and goal[0]["type"] == "Motivation"
    und = [_rec(12, "The room is dark because the lamp is dim.")]
    und[0].update({"status": "argument", "type": "Undetermined", "reason": "the lamp is dim",
                   "assertion": "The room is dark", "bridge": "because",
                   "explanation": 'Undetermined. The words after "because" are the reason for the claim.'})
    RV.apply_decisions(und, {})
    assert und[0]["type"] != "Undetermined"
    assert "words after" not in (und[0].get("explanation") or "").lower()
    lead = "By the end of the pilot, both teams should deliver:"
    assert PF.prefilter_reason(lead) == "list lead-in" or PF.LIST_LEAD_IN.match(lead)


def check_page_and_report():
    assert "Recognize when you are defending existing beliefs (abduction) versus building understanding from evidence (induction)." in RP.WHY
    assert "Learn to recognize the difference" not in " ".join(RP.WHY)
    assert "A file, a web address, or pasted text." in APP.PAGE
    assert "Clear the paste box to use the web page" not in APP.PAGE
    assert APP.SHOW_CSV_DOWNLOAD is False
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False
    tmp = tempfile.mkdtemp(prefix="ra23src_")
    path = os.path.join(tmp, "pasted_transcript.txt")
    open(path, "w").write("The desk lamp stays warm because a late reader needs the light.\n")
    with open(os.path.join(tmp, "pasted_transcript.source.json"), "w", encoding="utf-8") as f:
        json.dump({"url": "https://example.com/desk-lamp", "title": "example.com"}, f)
    result, _ = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    assert result["meta"]["format"] == "webpage"
    assert A.content_line(result["meta"]).startswith("Web page")
    talk = os.path.join(tmp, "talk.txt")
    open(talk, "w").write(
        "Speaker A: The desk lamp stays warm because a late reader needs the light.\n"
        "Speaker B: The shade is blue and the cord is short.\n"
    )
    judged, out = RA.analyze(talk, os.path.join(tmp, "talkout"), review=False, write_pdf=True, quiet=True)
    import subprocess
    text = subprocess.check_output(["pdftotext", out["pdf"], "-"], text=True)
    assert "Average words per sentence" not in text
    prompt = __import__("ai_judge").system_prompt().lower()
    assert "profanity" in prompt and "reaction" in prompt
    assert "not the same as" in prompt
    assert "seeking" in prompt


def main():
    check_lists_and_batches()
    check_citations_and_judging()
    check_page_and_report()
    print("OK: list limits, batch caps, citations, judging rules, and page wording.")


if __name__ == "__main__":
    main()
