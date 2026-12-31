"""A long free report stays quick, and Stop can end the word-rule pass. No network.

    python3 tests/test_free_pass_speed.py
"""
import os, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import reason_analyzer as RA


def _worst_text(n=420):
    parts = []
    for i in range(n):
        kind = i % 7
        if kind == 0:
            parts.append(f"The hiring score on desk {i} stays high because the interview notes are complete.")
        elif kind == 1:
            parts.append("x = " + " + ".join(f"w{k}*h{k}" for k in range(80))
                         + f" and the loss stays small because the sample {i} is balanced.")
        elif kind == 2:
            parts.append(" | ".join(f"col{k} {i * k}" for k in range(40))
                         + f" The table row {i} is complete because the counts match.")
        elif kind == 3:
            parts.append(("yes, " * 80) + f"the review {i} is finished because the notes are signed.")
        elif kind == 4:
            parts.append(("alpha beta " * 120) + f"and the run {i} stops because the limit is reached.")
        elif kind == 5:
            parts.append(("same " * 200) + f"because the repeat {i} is intentional.")
        else:
            parts.append(f"Because the notes for case {i} are signed, the hiring score stays high........")
        parts.append("")
    return "\n".join(parts)


def main():
    tmp = tempfile.mkdtemp(prefix="ra_speed_")
    path = os.path.join(tmp, "worst.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(_worst_text())
    started = time.time()
    result, out = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True, prefilter=True)
    elapsed = time.time() - started
    assert result["stats"]["totalAssertions"] >= 200, result["stats"]
    assert os.path.isfile(out["pdf"])
    assert elapsed < 6, elapsed
    print(f"OK: 420-sentence worst-case free report finished in {elapsed:.2f}s.")

    AJ.set_stop_check(lambda: True)
    try:
        try:
            A.analyze_file(path)
            raise AssertionError("Stop should end the word-rule pass")
        except AJ.JudgeError as e:
            assert "stopped" in str(e).lower()
    finally:
        AJ.set_stop_check(None)
    print("OK: Stop ends the free word-rule pass.")

    # A dense PDF, read without the usual PDF tool, still finishes the first step quickly.
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import letter
    import subprocess
    pdf = os.path.join(tmp, "dense.pdf")
    c = canvas.Canvas(pdf, pagesize=letter)
    drawn = 0
    for _page in range(24):
        c.setFont("Times-Roman", 9)
        y = 750
        while y > 48 and drawn < 360:
            c.drawString(48, y, f"The hiring score on desk {drawn} stays high because the interview notes are complete.")
            y -= 12
            drawn += 1
        c.showPage()
    c.save()
    real = subprocess.run

    def hide(cmd, *args, **kwargs):
        name = cmd[0] if isinstance(cmd, (list, tuple)) and cmd else cmd
        if name in ("pdftotext", "pdftohtml", "pdfinfo"):
            raise FileNotFoundError(name)
        return real(cmd, *args, **kwargs)

    subprocess.run = hide
    try:
        started = time.time()
        pdf_result, pdf_out = RA.analyze(pdf, os.path.join(tmp, "pdfout"), review=False, write_pdf=True, quiet=True, prefilter=True)
        pdf_elapsed = time.time() - started
    finally:
        subprocess.run = real
    assert pdf_result["stats"]["totalAssertions"] >= 200, pdf_result["stats"]
    assert os.path.isfile(pdf_out["pdf"])
    assert pdf_elapsed < 8, pdf_elapsed
    print(f"OK: dense PDF first step finished in {pdf_elapsed:.2f}s with the usual PDF tool hidden.")


if __name__ == "__main__":
    main()
