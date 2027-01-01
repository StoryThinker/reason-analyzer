"""Bridge-before-description order, citation names, and report text fixes. No network.

    python3 tests/test_fast_model_rules.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import report_pdf as RP
import review as RV
import app as APP


def _rec(sid, text, status="orphan"):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk", "location": f"p. 1 ¶ {sid}"}


def check_prompt_order():
    text = AJ.system_prompt()
    bridge = text.find("We keep the queue short, since long queues")
    described = text.find("The switch is white")
    assert bridge > 0 and described > bridge, "the description example must come after the bridge example"
    for phrase in (
        "making it", "which offers", "allowing", "enabling", "as shown in Table 2",
        "See Figure 3", "next stage", "Lee, 2020", "In other words",
        "Oak's dense grain", "Right, I agree", "Future work will try a larger lamp",
        "description-only test is last", "bare reference marker",
    ):
        assert phrase in text, phrase
    assert "The bulb runs hot." in text
    assert APP.PAGE_DEFAULT_MODEL == "grok-4.3"
    assert 'value="__MODEL__"' in APP.PAGE or "grok-4.3" in open(os.path.join(os.path.dirname(HERE), "app.py"), encoding="utf-8").read()
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_rules_and_fixes():
    assert A.join_hyphen_gap("These are real chal- lenges for the lamp.") == "These are real challenges for the lamp."
    assert A.conversational_filler("Right, I agree.") == "agreement"
    assert A.conversational_filler("Let's schedule a time on Thursday.") == "scheduling or logistics"
    shown, _ = RP.prep_text("The gain is \u03b1 + \u03b2.")
    assert "?" not in shown
    assert ("\u03b1" in shown) or ("alpha" in shown)
    oak = [_rec(1, "Oak's dense grain makes it popular for floors.")]
    RV.apply_decisions(oak, {1: {"sid": 1, "s": "O", "n": "It only describes what oak is."}})
    assert oak[0]["status"] == "argument"
    assert "popular for floors" in oak[0]["reason"]
    fig = [_rec(2, "The warmer bulb is easier to read, as shown in Table 2.")]
    RV.apply_decisions(fig, {2: {"sid": 2, "s": "O", "n": "No reason."}})
    assert fig[0]["status"] == "argument" and fig[0]["type"] == "Inspection"
    assert "Table 2" in fig[0]["reason"] and "[" not in fig[0]["reason"]
    cite = [_rec(3, "The room is brighter than the hall (Lee, 2020).")]
    RV.apply_decisions(cite, {3: {"sid": 3, "s": "S", "t": "Inspection", "r": "[12]", "b": "[12]",
                                  "a": cite[0]["text"], "w": "Citation from the marker."}})
    assert cite[0]["type"] == "Citation"
    assert cite[0]["reason"] == "Lee, 2020"
    assert "[12]" not in cite[0]["reason"] and "[12]" not in (cite[0].get("bridge") or "")
    assert cite[0]["explanation"] == "" or "source" in cite[0]["explanation"].lower() or "Citation" in cite[0]["explanation"]
    inspired = [_rec(4, "We propose a shade inspired by an old library lamp.")]
    RV.apply_decisions(inspired, {4: {"sid": 4, "s": "S", "t": "Motivation", "r": "we propose a design",
                                      "k": "goal", "a": inspired[0]["text"], "w": "Motivation, a proposal."}})
    assert inspired[0]["type"] in ("Motivation", "Induction")
    assert "inspired by" in inspired[0]["reason"]
    assert inspired[0]["type"] != "Association"
    steps = [
        _rec(5, "The bulb is seated in the socket."),
        _rec(6, "Consequently, the old values are dropped."),
    ]
    RV.apply_decisions(steps, {
        5: {"sid": 5, "s": "S", "t": "Succession", "r": "the bulb is seated in the socket", "a": steps[0]["text"], "w": "Succession."},
        6: {"sid": 6, "s": "S", "t": "Succession", "r": "next stage", "a": steps[1]["text"], "w": "Succession, the next stage."},
    })
    assert steps[1]["status"] == "argument"
    assert "socket" in steps[1]["reason"]
    assert "next stage" not in steps[1]["reason"].lower()
    dup = [
        _rec(7, "The shade sits higher because the bulb runs hot.", status="argument"),
        _rec(8, "The shade sits higher because the bulb runs hot."),
    ]
    dup[0].update(type="Inspection", keyword="", reason="the bulb runs hot", assertion=dup[0]["text"], label="Inspection")
    RV.apply_decisions(dup, {
        7: {"sid": 7, "s": "S", "t": "Inspection", "r": "the bulb runs hot", "a": dup[0]["text"], "w": "Inspection."},
        8: {"sid": 8, "s": "O", "n": "No reason."},
    })
    assert dup[0]["status"] == "argument" and dup[1]["status"] != "orphan"
    plain = [_rec(9, "The shade is blue.")]
    RV.apply_decisions(plain, {9: {"sid": 9, "s": "S", "t": "Definition", "r": "describes how it works",
                                   "w": "nearby sentence describes structure", "a": plain[0]["text"]}})
    assert plain[0]["status"] == "orphan"


def main():
    check_prompt_order()
    check_rules_and_fixes()
    print("OK: bridges come before a bare description, and the report fixes hold.")


if __name__ == "__main__":
    main()
