"""YouTube times, PDF labels, citations, and orphan wording. No network.

    python3 tests/test_dec28_bundle.py
"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import reason_analyzer as RA
import report_pdf as RP
import review as RV
import speech


def _rec(sid, text, status="orphan"):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk",
            "location": f"p. 1 ¶ {sid}", "unitId": 1}


def check_youtube_and_labels():
    raw = (
        "0:000 secondsThe desk lamp stays warm.\n"
        "0:1010 secondsThe shade is blue.\n"
        "1:051 minute, 5 secondsA late reader can lower the light.\n"
        "1:02:031 hour, 2 minutes, 3 secondsThe plug sits beside the book.\n"
    )
    clean = speech.clean_pasted_transcript(raw)
    assert "00:00 The desk lamp stays warm." in clean
    assert "00:10 The shade is blue." in clean
    assert "01:05 A late reader can lower the light." in clean
    assert "1:02:03 The plug sits beside the book." in clean
    assert "seconds" not in clean
    tmp = tempfile.mkdtemp(prefix="ra28_")
    path = os.path.join(tmp, "talk.txt")
    open(path, "w").write(clean)
    result, _ = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    locs = [r["location"] for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert "00:00" in locs and "00:10" in locs
    assert all(loc != "Speaker" for loc in locs)
    assert A.content_line({"format": "pdf", "isTranscript": False, "fileName": "lamp.pdf",
                           "source": {"url": "https://example.com/lamp.pdf", "domain": "example.com"}}) == "PDF · example.com"


def check_rules_and_refs():
    analogy = [_rec(1, "If you relate this to a car engine, then the battery becomes the fuel tank.")]
    RV.apply_decisions(analogy, {1: {"sid": 1, "s": "S", "t": "Deduction", "r": analogy[0]["text"],
                                     "a": analogy[0]["text"], "w": "Deduction."}})
    assert analogy[0]["type"] == "Association"
    calc = [_rec(2, "If the lamp stays on for three hours, then the battery lasts the evening.")]
    RV.apply_decisions(calc, {2: {"sid": 2, "s": "O", "n": "No reason."}})
    assert calc[0]["type"] == "Deduction"
    assert calc[0]["bridge"] == "If ... then"
    author = [_rec(3, "Lee et al. (2019) pioneer the idea of a warm lamp.")]
    RV.apply_decisions(author, {3: {"sid": 3, "s": "S", "t": "Citation", "r": "Lee et al. (2019)",
                                    "a": author[0]["text"], "w": "Citation."}})
    assert author[0]["status"] == "argument" and author[0]["type"] == "Citation"
    news = [_rec(4, "I saw on the news that some researcher said the lamp stays warm.")]
    RV.apply_decisions(news, {4: {"sid": 4, "s": "S", "t": "Citation", "r": "researcher",
                                  "a": news[0]["text"], "w": "Citation."}})
    assert news[0]["status"] == "argument"
    uncle = [_rec(5, "My uncle told me the shade is wide.")]
    RV.apply_decisions(uncle, {5: {"sid": 5, "s": "S", "t": "Citation", "r": "uncle",
                                   "a": uncle[0]["text"], "w": "Citation."}})
    assert uncle[0]["status"] == "argument"
    like = [_rec(6, "It's like when they said the lamp would stay warm.")]
    RV.apply_decisions(like, {6: {"sid": 6, "s": "S", "t": "Association", "r": "like when they said the lamp would stay warm",
                                  "a": like[0]["text"], "w": "Association."}})
    assert like[0].get("reason") != "It"
    assert like[0].get("type") != "Citation" or like[0]["status"] != "argument" or "like" in (like[0].get("reason") or "").lower()
    missing = [_rec(7, "The room is brighter [6].")]
    RV.apply_decisions(missing, {7: {"sid": 7, "s": "S", "t": "Citation", "r": "reported in cited work 6",
                                     "a": missing[0]["text"], "w": "Citation."}}, references={})
    assert "cited work" not in (missing[0].get("reason") or "").lower()
    long_title = "A very long desk lamp reference title that should stop on a word boundary"
    short = A.shorten_reference(long_title, 40)
    assert short.endswith("…") and " " in short and not short[:-1].endswith("boundar")
    assert A.split_sentences("Lee et al. Pioneer the warm lamp. The shade is blue.")[0].startswith("Lee et al.")
    note = RP.page1_orphan_line(False)
    assert "nearby supporting reason" in note
    intro = RP.orphan_intro(False, "document", 1, 10)
    assert "nearby supporting reason" in intro
    assert APP_FLAGS()


def APP_FLAGS():
    import app as APP
    return APP.SHOW_CSV_DOWNLOAD is False and RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False


def check_pdf_sections():
    from reportlab.pdfgen import canvas
    tmp = tempfile.mkdtemp(prefix="ra28pdf_")
    path = os.path.join(tmp, "lamp.pdf")
    c = canvas.Canvas(path)
    c.setFont("Times-Roman", 12)
    y = 750
    for line in (
        "Abstract",
        "This note describes a desk lamp for late readers.",
        "A second abstract paragraph stays with the abstract.",
        "Introduction",
        "The desk lamp stays warm because a late reader needs the light.",
        "References",
        "1. Lee, A. (2020). A desk lamp for late readers.",
        "Appendix",
        "Q: How many hours does the lamp stay warm?",
        "A: The lamp stays warm for three hours.",
    ):
        c.drawString(72, y, line)
        y -= 18
    c.save()
    text, meta = A.read_input(path)
    assert "second abstract paragraph" not in text
    assert "late reader needs the light" in text
    assert "How many hours" not in text
    result, out = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
    assert any("abstract" in (n or "").lower() for n in result.get("notes") or [])
    side = os.path.join(tmp, "lamp.source.json")
    with open(side, "w", encoding="utf-8") as f:
        json.dump({"url": "https://example.com/lamp.pdf"}, f)
    labeled, _ = RA.analyze(path, os.path.join(tmp, "urlout"), review=False, write_pdf=False, quiet=True)
    assert labeled["meta"].get("format") == "pdf"
    assert A.content_line(labeled["meta"]).startswith("PDF")
    locs = [r["location"] for r in labeled["records"] if r["status"] in ("argument", "orphan")]
    assert locs and all(loc.startswith("p. ") for loc in locs)


def main():
    check_youtube_and_labels()
    check_rules_and_refs()
    check_pdf_sections()
    print("OK: YouTube times, PDF labels, citations, and orphan wording.")


if __name__ == "__main__":
    main()
