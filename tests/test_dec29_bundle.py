"""Reason splits, PDF cleanup, pairing, and demo lines. No network.

    python3 tests/test_dec29_bundle.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import app as APP
import pdf_extract
import prefilter as PF
import report_pdf as RP
import review as RV


def _rec(sid, text, status="orphan", speaker="Desk"):
    return {"sid": sid, "status": status, "text": text, "speaker": speaker,
            "location": f"p. 1 ¶ {sid}", "unitId": 1}


def check_text_cleanup():
    assert PF.prefilter_reason("I'll select one day for now and click on create key") == "demo narration"
    assert PF.prefilter_reason("Go back to settings and I'll see models") == "demo narration"
    assert PF.prefilter_reason("I can directly enter my API key and click on apply") == "demo narration"
    assert A.split_sentences("The model has 175B parameters.The second lamp is blue.") == [
        "The model has 175B parameters.", "The second lamp is blue."]
    assert A.split_sentences("(Brown et al. 2020), for which the lamp stayed warm.")[0].startswith("(Brown et al.")
    parts = A.split_sentences("Eden.[4] As I wrote, the lamp stayed warm.")
    assert len(parts) == 2 and parts[1].startswith("As I wrote")
    assert A.join_hyphen_gap("information- processing") == "information-processing"
    assert A.clean_sentence("6.4 Changing the payoff The present lamp stays warm.")[0].startswith("The present")
    assert A.clean_sentence('She said the lamp stayed warm.”.')[0].endswith("”")


def check_reasons():
    demo = [_rec(1, "The lamp stays warm."), _rec(2, "I'll click on apply.")]
    RV.apply_decisions(demo, {
        1: {"sid": 1, "s": "S", "t": "Inspection", "r": "I'll click on apply.", "a": demo[0]["text"], "w": "Inspection."},
        2: {"sid": 2, "s": "O", "n": "No reason."},
    })
    assert demo[0]["status"] == "orphan"
    cut = [_rec(3, "If the lamp stays on, then I can dim the shade.")]
    RV.apply_decisions(cut, {3: {"sid": 3, "s": "S", "t": "Deduction", "r": "If the lamp stays on, then I can di",
                                 "a": cut[0]["text"], "w": "Deduction."}})
    assert "di" != (cut[0].get("reason") or "")[-2:]
    assert (cut[0].get("reason") or "").lower().startswith("if the lamp")
    means = [_rec(4, "The room is dark, which means the lamp is dim.")]
    RV.apply_decisions(means, {4: {"sid": 4, "s": "S", "t": "Deduction", "r": means[0]["text"],
                                   "a": means[0]["text"], "w": "Deduction."}})
    assert "which means" not in (means[0].get("reason") or "").lower() or means[0]["status"] == "orphan"
    if means[0]["status"] == "argument":
        assert means[0]["reason"].strip() != means[0]["text"].strip()
    body = [_rec(5, "If you understand the lamp with the example of the human body, the shade is the skin.")]
    RV.apply_decisions(body, {5: {"sid": 5, "s": "S", "t": "Motivation", "r": body[0]["text"],
                                  "a": body[0]["text"], "w": "Motivation."}})
    assert body[0]["type"] == "Association"
    goal = [_rec(6, "Our main goal is to make evening appointments available for working parents who cannot leave before five.")]
    RV.apply_decisions(goal, {6: {"sid": 6, "s": "S", "t": "Motivation", "r": goal[0]["text"],
                                  "a": goal[0]["text"], "w": "Motivation."}})
    assert goal[0]["status"] == "argument"
    assert goal[0]["reason"] != goal[0]["text"]
    clinics = [_rec(7, "Looking across all four clinics we visited, every clinic that paired a warm lamp with a wide shade saw glare fall.")]
    RV.apply_decisions(clinics, {7: {"sid": 7, "s": "S", "t": "Induction", "r": clinics[0]["text"],
                                     "a": clinics[0]["text"], "w": "Induction."}})
    assert clinics[0]["status"] == "argument" and clinics[0]["type"] == "Induction"
    pilot = [_rec(8, "The evening slot is open, so I will back the pilot so we can see real numbers.")]
    RV.apply_decisions(pilot, {8: {"sid": 8, "s": "S", "t": "Motivation", "r": pilot[0]["text"],
                                   "a": pilot[0]["text"], "w": "Motivation."}})
    assert pilot[0]["status"] == "argument"
    first = [_rec(9, "First, she is smart, so it's good to listen to her.")]
    RV.apply_decisions(first, {9: {"sid": 9, "s": "S", "t": "Succession", "r": first[0]["text"],
                                   "a": first[0]["text"], "w": "Succession."}})
    assert first[0]["type"] != "Succession"
    assert "smart" in (first[0].get("reason") or "")
    long_if = [_rec(10, "If we keep a five-minute overview first and then switch to live questions, we can still reuse the core slides.")]
    RV.apply_decisions(long_if, {10: {"sid": 10, "s": "O", "n": "No reason."}})
    assert long_if[0]["status"] == "argument"
    assert "and then switch" in (long_if[0].get("reason") or "")
    news = [_rec(11, "I saw on the news last week that some scientist said the lamp stays warm.")]
    RV.apply_decisions(news, {11: {"sid": 11, "s": "S", "t": "Citation", "r": "news",
                                   "a": news[0]["text"], "w": "Citation."}})
    assert "scientist" in (news[0].get("reason") or "")
    talk = [
        _rec(12, "The lamp stays warm.", speaker="Alex Kim"),
        _rec(13, "The lamp stays warm because a late reader needs the light.", speaker="Hannah Brooks"),
    ]
    RV.apply_decisions(talk, {
        12: {"sid": 12, "s": "O", "n": "No reason."},
        13: {"sid": 13, "s": "O", "n": "No reason."},
    })
    assert talk[0]["status"] == "argument"
    assert talk[0].get("reasonSpeaker") == "Hannah Brooks"
    rows = [_rec(20 + i, f"The shade is wide enough for note {i}.") for i in range(5)]
    dec = {20 + i: {"sid": 20 + i, "s": "S", "t": "Motivation", "r": "The evening goal is to keep the lamp warm for late readers.",
                    "a": rows[i]["text"], "w": "Motivation."} for i in range(5)}
    RV.apply_decisions(rows, dec)
    kept = sum(1 for r in rows if r["status"] == "argument")
    assert kept <= 3
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def main():
    check_text_cleanup()
    check_reasons()
    print("OK: reason splits, PDF cleanup, pairing, and demo lines.")


if __name__ == "__main__":
    main()
