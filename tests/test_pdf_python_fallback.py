"""PDF reading still works when poppler is not installed. No network.

    python3 tests/test_pdf_python_fallback.py
"""
import os, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
import analyzer_core as A
import pdf_extract as P
import reason_analyzer as RA


def _pdf(path):
    c = canvas.Canvas(path, pagesize=letter)
    c.setFont("Times-Roman", 12)
    c.drawString(72, 740, "Lab notes")
    c.drawString(72, 700, "The desk lamp should stay warm because a late reader needs the light.")
    c.drawString(72, 660, "A second paragraph starts here because the first one ended.")
    c.showPage()
    c.setFont("Times-Roman", 12)
    c.drawString(72, 740, "Lab notes")
    c.drawString(72, 700, "On the next page the room stays bright because the bulb is new.")
    c.drawString(72, 660, "Figure 1: a chart of lamp heat.")
    c.save()


def _long_pdf(path, pages=24):
    c = canvas.Canvas(path, pagesize=letter)
    for p in range(pages):
        c.setFont("Times-Roman", 12)
        c.drawString(72, 740, "Lab notes")
        y = 700
        for para in range(3):
            c.drawString(72, y, f"Page {p + 1} paragraph {para + 1} starts because the lamp is on.")
            c.drawString(72, y - 16, "The next line stays in the same paragraph.")
            y -= 48
        c.showPage()
    c.save()


def _hide_poppler():
    real = subprocess.run

    def wrapped(cmd, *args, **kwargs):
        name = cmd[0] if isinstance(cmd, (list, tuple)) and cmd else cmd
        if name in ("pdftotext", "pdftohtml", "pdfinfo"):
            raise FileNotFoundError(name)
        return real(cmd, *args, **kwargs)

    subprocess.run = wrapped
    return real


def main():
    tmp = tempfile.mkdtemp(prefix="ra_py_pdf_")
    path = os.path.join(tmp, "note.pdf")
    _pdf(path)
    real = _hide_poppler()
    try:
        text, info = P.extract_pdf(path)
        assert "=== Page 1 ===" in text and "=== Page 2 ===" in text, text
        assert "late reader needs the light" in text
        assert "bulb is new" in text
        assert "Lab notes" not in text
        assert "Figure 1" not in text
        assert "\n\n" in text.split("=== Page 1 ===", 1)[1]
        assert info["pages"] == 2
        assert info.get("plaintext_fallback") is True
        result, out = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
        claims = [r for r in result["records"] if r["status"] in ("argument", "orphan")]
        assert claims, result["records"]
        assert any((r.get("location") or "").startswith("p. 1") for r in claims), [r.get("location") for r in claims]
        assert any((r.get("location") or "").startswith("p. 2") for r in claims), [r.get("location") for r in claims]
        assert os.path.isfile(out["pdf"])
        # A scan with no text still fails plainly.
        blank = os.path.join(tmp, "blank.pdf")
        c = canvas.Canvas(blank, pagesize=letter)
        c.rect(72, 400, 200, 100, fill=1, stroke=0)
        c.save()
        try:
            P.extract_pdf(blank)
            raise AssertionError("blank pdf should fail")
        except P.PdfReadError as e:
            assert "scan" in str(e).lower() or "text" in str(e).lower()
        long_path = os.path.join(tmp, "long.pdf")
        _long_pdf(long_path)
        started = time.time()
        long_text, long_info = P.extract_pdf(long_path)
        elapsed = time.time() - started
        assert elapsed < 8, elapsed
        assert long_info["pages"] == 24
        assert "=== Page 24 ===" in long_text
        assert "Page 1 paragraph 1 starts" in long_text
        assert "Page 1 paragraph 2 starts" in long_text
        page1 = long_text.split("=== Page 1 ===", 1)[1].split("=== Page 2 ===", 1)[0]
        assert "\n\n" in page1, page1
        assert "Lab notes" not in long_text
    finally:
        subprocess.run = real
    # With poppler present, the usual reader still runs.
    text, info = P.extract_pdf(path)
    assert "late reader" in text
    assert info.get("plaintext_fallback") is False
    print("OK: PDF reading works when poppler is missing, with page markers and a free report.")


if __name__ == "__main__":
    main()
