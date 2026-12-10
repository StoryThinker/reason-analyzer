"""Plain messages when a PDF cannot be read. No network.

    python3 tests/test_pdf_read_errors.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
import pdf_extract as P


def _page(path, draw):
    c = canvas.Canvas(path, pagesize=letter)
    draw(c)
    c.save()


def main():
    tmp = tempfile.mkdtemp(prefix="ra_pdf_")
    ordinary = os.path.join(tmp, "ordinary.pdf")
    _page(ordinary, lambda c: (
        c.setFont("Times-Roman", 12),
        c.drawString(72, 720, "The group should meet on Tuesday because the room is free."),
    ))
    text, _ = P.extract_pdf(ordinary)
    assert "Tuesday" in text, text

    courier = os.path.join(tmp, "courier.pdf")
    _page(courier, lambda c: (
        c.setFont("Courier", 12),
        c.drawString(72, 720, "The club should meet on Tuesday because the room is free then."),
    ))
    text, _ = P.extract_pdf(courier)
    assert "Tuesday" in text, text

    scanned = os.path.join(tmp, "scanned.pdf")
    _page(scanned, lambda c: c.rect(72, 400, 400, 200, fill=1, stroke=0))
    try:
        P.extract_pdf(scanned)
        raise SystemExit("a picture-only PDF should not be read as text")
    except P.PdfReadError as e:
        assert "scan" in str(e).lower() or "pictures" in str(e).lower(), e

    secret = os.path.join(tmp, "secret.pdf")
    def lock(c):
        c.setEncrypt("secret")
        c.setFont("Times-Roman", 12)
        c.drawString(72, 720, "Locked because the notes are private.")
    _page(secret, lock)
    try:
        P.extract_pdf(secret)
        raise SystemExit("a password PDF should be refused")
    except P.PdfReadError as e:
        assert "password" in str(e).lower(), e

    broken = os.path.join(tmp, "broken.pdf")
    with open(ordinary, "rb") as f:
        raw = f.read()
    with open(broken, "wb") as f:
        f.write(raw[:80])
    try:
        P.extract_pdf(broken)
        raise SystemExit("a damaged PDF should be refused")
    except P.PdfReadError as e:
        assert "damaged" in str(e).lower() or "doesn't look like" in str(e).lower(), e

    print("OK: PDF read errors are plain, and a text PDF still reads.")


if __name__ == "__main__":
    main()
