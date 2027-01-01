"""Page titles, document titles, WHY lines, notes, fragments, and reporting frames.
Made-up pages and sentences only.

    python3 tests/test_titles_why_frames.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from bs4 import BeautifulSoup
import html_extract as H
import analyzer_core as A
import reason_analyzer as RA
import review as RV
import report_pdf as RP
import app as APP


def _page(html):
    return H.page_title(BeautifulSoup(html, "lxml"))


def check_page_titles():
    pages = [
        ("<html><head><title>Night desk lamps | Shop</title></head><body>"
         "<nav><h1>Products</h1></nav><main><h1>Night desk lamps</h1></main></body></html>",
         "Night desk lamps"),
        ("<html><head><meta property='og:title' content='Warm bulbs for late readers'>"
         "<title>Warm bulbs for late readers - Shop</title></head><body>"
         "<header><h1>Menu</h1></header><article><h1>Warm bulbs for late readers</h1></article></body></html>",
         "Warm bulbs for late readers"),
        ("<html><head><title>Hall schedule | Town</title></head><body>"
         "<div class='megamenu'><h1>Open menu</h1></div><div role='navigation'><h1>Sections</h1></div>"
         "<main><h1>Hall schedule</h1></main></body></html>",
         "Hall schedule"),
        ("<html><head><title>Quiet rooms - Library</title></head><body>"
         "<div hidden><h1>Hidden label</h1></div><p>No heading here.</p></body></html>",
         "Quiet rooms"),
        ("<html><head><title>Desk notes | Archive</title></head><body><p>Only a paragraph.</p></body></html>",
         "Desk notes"),
    ]
    for html, want in pages:
        got = _page(html)
        assert got == want, (got, want)


def check_document_titles():
    assert A.document_title("Desk lamp notes", "Other line\n", "raw_file.pdf") == "Desk lamp notes"
    assert A.document_title("untitled", "Warm bulbs for the hall\n\nThe lamp stays on.", "raw_file.pdf") == "Warm bulbs for the hall"
    assert A.document_title("Microsoft Word - draft", "", "night_desk-lamps.pdf") == "night desk lamps"
    assert A.document_title("raw_file.pdf", "", "raw_file.pdf") == "raw file"
    assert A.document_title("", "A short heading\nThe room stays bright.", "x.pdf") == "A short heading"


def check_why_and_notes():
    why = RV.specific_why("Motivation")
    assert why == "The reason gives a goal or duty that motivates the claim."
    assert " a Inspection" not in RV.specific_why("Inspection")
    assert RV.specific_why("Inspection").startswith("The reason ")
    note = RV._self_note("The shop opened four rooms this spring.", "a nearby remark")
    assert "repeated as its own reason" not in note, note
    same = RV._self_note("The shade is blue.", "The shade is blue.")
    assert "repeated as its own reason" in same
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_fragments_and_frames():
    assert not A.complete_clause("It is")
    assert not A.complete_clause("Whether it will become a")
    assert not A.complete_clause("Make this effort, to solve the late rush")
    assert A.complete_clause("The lamp stays warm because the bulb is new.")
    assert A.reporting_frame_only("He said")
    assert A.reporting_frame_only("She asked")
    assert A.reporting_frame_only("They replied")
    assert A.reporting_frame_only("As the clerk put it")
    assert not A.is_assertion("He said")[0]

    tmp = tempfile.mkdtemp(prefix="ra_frame_")
    src = os.path.join(tmp, "notes.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("He said, \"The night lamp stays warm.\"\n\nThe clerk closed the hall.\n")
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    texts = " ".join((r.get("assertion") or "") for r in result["records"])
    assert "He said" not in texts or any("night lamp" in (r.get("assertion") or "") for r in result["records"])
    for r in result["records"]:
        if r.get("status") == "argument":
            assert (r.get("reason") or "").strip() not in ("It is", "it is there")
            assert A.complete_clause(r.get("assertion") or r.get("text") or "")


def main():
    check_page_titles()
    check_document_titles()
    check_why_and_notes()
    check_fragments_and_frames()
    print("OK: titles, WHY lines, notes, fragments, and reporting frames.")


if __name__ == "__main__":
    main()
