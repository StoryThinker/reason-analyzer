"""Rounding ties, judging rules, wiki references, and page notices. No network.

    python3 tests/test_dec26_bundle.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import html_extract
import reason_types as RT
import report_pdf as RP
import review as RV
import source_meta as SM
import speech


def _rec(sid, text, status="orphan", unit=1, speaker="Desk"):
    return {"sid": sid, "status": status, "text": text, "speaker": speaker,
            "location": f"p. 1 ¶ {sid}", "unitId": unit}


def check_rounding_and_split():
    counts = [2, 2, 1, 1, 1, 1, 1, 1, 1]
    pcts = A.round_percents(counts, 1)
    assert pcts[0] == pcts[1]
    assert len(set(pcts[2:])) == 1
    assert A._tie_percent_ok(counts, pcts) or round(sum(pcts), 1) == 100
    ones = [1] * 19
    one_pcts = A.round_percents(ones, 1)
    assert len(set(one_pcts)) == 1
    assert A._tie_percent_ok(ones, one_pcts)
    recs = []
    types = ["Reaction", "Citation", "Association"] + ["Definition"] * 16
    for i, t in enumerate(types, 1):
        recs.append({"sid": i, "status": "argument", "text": f"Claim {i} about the lamp.", "speaker": "Desk",
                     "type": t, "explicit": False})
    stats = A.compute_stats(recs, ["Desk"])
    assert stats["checks"]["ok"]
    assert stats["checks"]["supportedPlusOrphaned"]
    assert A.split_sentences("J.W. Marriott opened the hall. The lamp stayed warm.")[0].startswith("J.W. Marriott")
    assert A.split_sentences("The U.S. Senate met on Tuesday. The lamp stayed warm.")[0].startswith("The U.S. Senate")
    assert RT.TYPE_DESCRIPTIONS["Succession"] == "Progression of stages in sequence, process, or cycle"


def check_rules_and_refs():
    refs = A.parse_reference_entries(
        "The lamp is warm [1].\n\nReferences\n"
        "1. ↑ Lee, A. (2020). A desk lamp for late readers.\n"
        "↑ 2.0 2.1 Chen, B. (2019). A short queue at the desk.\n"
        "^ Ng, C. (2021). A quiet hallway.\n"
    )
    assert "Lee" in refs.get("1", "")
    assert "Chen" in refs.get("2", "")
    study = [_rec(1, "That lines up with the 2025 Desk Lamp Benchmark Study, which reported a warmer bulb.")]
    RV.apply_decisions(study, {1: {"sid": 1, "s": "S", "t": "Citation", "r": study[0]["text"],
                                   "a": study[0]["text"], "w": "Citation."}})
    assert study[0]["status"] == "argument" and study[0]["type"] == "Citation"
    assert "Benchmark Study" in study[0]["reason"]
    cond = [_rec(2, "If the lamp stays on for three hours, then the battery lasts the evening.")]
    RV.apply_decisions(cond, {2: {"sid": 2, "s": "O", "n": "No reason."}})
    assert cond[0]["status"] == "argument" and cond[0]["type"] == "Deduction"
    assert "battery lasts" in (cond[0].get("assertion") or "")
    assert "three hours" in (cond[0].get("reason") or "")
    pair = [
        _rec(3, "Experts should be trusted."),
        _rec(4, "And experts should also be questioned."),
    ]
    RV.apply_decisions(pair, {
        3: {"sid": 3, "s": "O", "n": "No reason."},
        4: {"sid": 4, "s": "O", "n": "No reason."},
    })
    assert pair[0]["status"] == "orphan"
    talk = [
        _rec(5, "The lamp stays warm.", speaker="Alex"),
        _rec(6, "The hallway clock is slow.", speaker="Blair"),
    ]
    RV.apply_decisions(talk, {
        5: {"sid": 5, "s": "O", "n": "No reason."},
        6: {"sid": 6, "s": "O", "n": "No reason."},
    })
    assert talk[0]["status"] == "orphan"
    local = [_rec(7, "One lamp on my street failed, so the broad trend is wrong.")]
    RV.apply_decisions(local, {7: {"sid": 7, "s": "S", "t": "Inspection", "r": "one lamp on my street",
                                   "a": local[0]["text"], "w": "Inspection."}})
    assert local[0]["type"] == "Abduction"
    lead = [
        _rec(8, "Here is the sequence I propose for a pilot."),
        _rec(9, "First, seat the bulb in the socket."),
    ]
    RV.apply_decisions(lead, {
        8: {"sid": 8, "s": "S", "t": "Induction", "r": lead[0]["text"], "a": lead[0]["text"], "w": "Induction."},
        9: {"sid": 9, "s": "O", "n": "No reason."},
    })
    assert lead[0]["type"] == "Succession"


def check_html_and_page():
    text = html_extract.blocks_to_text([
        ("p", "Key parts include:"),
        ("li", "Warm bulb"),
        ("li", "Short cord"),
    ])
    assert "- Warm bulb" in text and "- Short cord" in text
    assert html_extract.readable_date("2024-11-19T12:00:00-05:00") == "November 19, 2024"
    assert SM.version_line({"date": "2024-11-19T12:00:00-05:00"}) == "November 19, 2024"
    shown = RP.source_about({"source": {"title": "A desk lamp note", "authors": "https://example.com/author",
                                        "url": "https://example.com/lamp", "date": "2024-11-19T12:00:00-05:00"}})
    assert shown and "https://example.com/author" not in (shown.get("byline") or "")
    assert "November 19, 2024" in (shown.get("byline") or "")
    assert "box above" in speech.PASTE_HELP
    assert "Or paste text or a transcript" in speech.PASTE_HELP
    assert "Open video in new tab" in APP.PAGE
    assert "Open page in new tab" in APP.PAGE
    assert "Clear key" in APP.PAGE
    assert "sessionStorage" not in APP.PAGE
    assert "misses implied reasons, leading to lower accuracy and a higher rate of orphans" in APP.PAGE
    assert "misses implied reasons, leading to lower accuracy and a higher rate of orphans (claims where no supporting reason was found) than an AI-judged report." in RP.QUICK_LOOK_NOTE
    assert APP.SHOW_CSV_DOWNLOAD is False
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False
    tmp = tempfile.mkdtemp(prefix="ra26_")
    path = os.path.join(tmp, "lamp.html")
    open(path, "w").write(
        "<html><head><title>A desk lamp note</title>"
        "<meta name='author' content='https://example.com/author'>"
        "<meta name='date' content='2024-11-19T12:00:00-05:00'></head><body>"
        "<p>Key parts include:</p><ul><li>Warm bulb</li><li>Short cord</li></ul>"
        "<p>The desk lamp stays warm because a late reader needs the light.</p>"
        "</body></html>"
    )
    extracted, info = html_extract.extract_html(path)
    assert "- Warm bulb" in extracted
    assert not (info.get("authors") or "").startswith("http")
    assert info.get("date") == "November 19, 2024"


def main():
    check_rounding_and_split()
    check_rules_and_refs()
    check_html_and_page()
    print("OK: rounding ties, judging rules, wiki references, and page notices.")


if __name__ == "__main__":
    main()
