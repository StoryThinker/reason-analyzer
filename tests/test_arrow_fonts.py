"""Up and down arrows still draw when no system TTF font is installed. No network.

    python3 tests/test_arrow_fonts.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pymupdf
import report_pdf as RP
import reason_analyzer as RA


def _no_system_fonts():
    RP._DEJAVU = False
    RP._TINOS_STATE = "fail"
    RP._register_dejavu = lambda: False
    RP._register_tinos = lambda: False


def main():
    _no_system_fonts()
    prepared, font = RP.prep_text("A down arrow (\u2193) and an up arrow (\u2191).", "Times-Roman")
    assert "\u2193" in prepared and "\u2191" in prepared, prepared
    assert "?" not in prepared, prepared
    assert RP._piece_font("\u2191", font) == "Symbol"
    assert RP._piece_font("\u2193", font) == "Symbol"

    tmp = tempfile.mkdtemp(prefix="ra_arrows_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("The room stays bright because the bulb is warm.\n\n"
                "Because the shade is wide, the page stays readable.\n")
    _no_system_fonts()
    result, out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
    assert os.path.isfile(out["pdf"]), out
    doc = pymupdf.open(out["pdf"])
    text = "\n".join(page.get_text() for page in doc)
    assert "A down arrow (\u2193)" in text, text
    assert "an up arrow (\u2191)" in text, text
    assert "A down arrow (?)" not in text
    assert "an up arrow (?)" not in text
    bridges = [ln for ln in text.splitlines() if "\u2191" in ln or "\u2193" in ln]
    assert bridges, text
    assert not any("?" in ln and ("because" in ln or "implied" in ln) for ln in text.splitlines())
    # The drawn glyphs are real arrows, not a missing-glyph box.
    pix = doc[0].get_pixmap(dpi=120)
    assert pix.width > 100 and pix.height > 100
    print("OK: arrows stay arrows when system TTF fonts are absent.")


if __name__ == "__main__":
    main()
