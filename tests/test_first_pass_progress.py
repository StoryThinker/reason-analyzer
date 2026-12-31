"""First-pass progress lines, a drawing-heavy PDF, and the sentence-before reason. No network.

    python3 tests/test_first_pass_progress.py
"""
import os, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
import pipeline as PL
import report_pdf as RP


def _stress_pdf(path):
    c = canvas.Canvas(path, pagesize=letter)
    for page in range(8):
        # Thousands of vector strokes, like a scientific plot.
        c.setStrokeColorRGB(0.2, 0.2, 0.6)
        for i in range(900):
            x = 40 + (i % 80) * 6
            y = 80 + (i % 50) * 8
            c.line(x, y, x + 18, y + 10)
            c.rect(x, 40 + (i % 30), 4, 4, stroke=1, fill=0)
        c.setFont("Times-Roman", 9)
        y = 740
        for row in range(6):
            c.drawString(48, y, f"Page {page + 1} row {row} stays stable because the sample of 128 reviews is balanced.")
            y -= 12
        c.drawString(48, y, "The estimate uses alpha = 0.05 and n = 128, with loss L = sum of squared errors.")
        # A small table of numbers.
        for r in range(4):
            c.drawString(48, 60 + r * 10, f"{r}   {r * 3}   {r * 7}   {r * 11}")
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
    shown, fallback = RP.reason_display("(the sentence before)", "The room stays bright.",
                                        "The reason is the sentence before.", "p. 1 ¶ 2")
    assert "sentence before" not in shown.lower(), shown
    assert fallback is True

    tmp = tempfile.mkdtemp(prefix="ra_draw_")
    pdf = os.path.join(tmp, "plots.pdf")
    _stress_pdf(pdf)
    steps = []
    real = _hide_poppler()
    try:
        started = time.time()
        res = PL.run(pdf, outdir=os.path.join(tmp, "out"), progress=steps.append)
        elapsed = time.time() - started
    finally:
        subprocess.run = real
    assert elapsed < 8, elapsed
    assert res.get("pdf") and os.path.isfile(res["pdf"])
    joined = "\n".join(steps)
    assert "Reading the file..." in joined, steps
    assert "Splitting sentences..." in joined, steps
    assert "Checking word rules..." in joined, steps
    assert "Writing the report..." in joined, steps
    assert any(s.startswith("Reading the file... (") and s.endswith("s)") for s in steps), steps
    assert any(s.startswith("Checking word rules... (") and s.endswith("s)") for s in steps), steps
    print(f"OK: drawing-heavy PDF first pass finished in {elapsed:.2f}s, with timed progress lines.")


if __name__ == "__main__":
    main()
