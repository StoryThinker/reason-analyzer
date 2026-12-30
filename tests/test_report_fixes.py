"""Reason line, full assertions, document wording, and entry numbers. No network.

    python3 tests/test_report_fixes.py
"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import report_pdf as RP


def _cited(text):
    nums = []
    for m in re.finditer(r"\b(?:argument map entr(?:y|ies)|orphans?)\s+((?:\d+\s*(?:,|and|to|-|\u2013)?\s*)+)", text, re.I):
        nums.extend(int(x) for x in re.findall(r"\d+", m.group(1)))
    return nums


def check_reason_and_assertion():
    prompt = AJ.system_prompt()
    assert "given in the assertion itself" in prompt
    assert "evidence location" in prompt
    assert "p. N" in prompt
    guide = open(os.path.join(os.path.dirname(HERE), "REVIEW_GUIDE.md"), encoding="utf-8").read()
    assert "evidence location" in guide
    shown, fallback = RP.reason_display("given in the assertion itself", "The claim stands.",
                                        "The gain is reported in the results.", "p. 6 ¶ 1")
    assert fallback and "given in the assertion itself" not in shown.lower()
    assert "claim stands" in shown.lower()
    assert "gain is reported" not in shown.lower()
    assert not re.search(r"\(p\.\s*\d+", shown)
    empty, _ = RP.reason_display("", "The claim stands.", "", "p. 3 ¶ 2")
    assert not re.search(r"\(p\.\s*\d+", empty)
    same, _ = RP.reason_display("We meet on Tuesday", "We meet on Tuesday", "", "p. 1 ¶ 2")
    assert not re.search(r"\(p\.\s*\d+", same)
    kept, was_fallback = RP.reason_display("the room was free", "We should meet on Tuesday", "", "")
    assert kept == "the room was free" and not was_fallback
    full = ("Alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron "
            "pi rho sigma tau upsilon phi chi psi omega one two three four five six seven")
    cut = " ".join(full.split()[:25]) + "…"
    restored = RP.complete_assertion(cut, full)
    assert restored == full
    assert "…" not in restored and "..." not in restored
    assert RP.complete_assertion("A short claim.", full) == "A short claim."


def check_document_wording():
    assert RP.document_unit_wording("The conversation shows a steady pattern.") == "The text shows a steady pattern."
    assert RP.document_unit_wording("This conversation moved on.") == "This document moved on."
    doc = {"meta": {"isTranscript": False}, "stats": {"totalAssertions": 1, "supported": 1, "orphaned": 0, "byType": []},
           "records": [{"status": "argument", "sid": 1, "label": "Definition", "text": "A claim.", "assertion": "A claim.", "reason": "A reason."}]}
    talk = {"meta": {"isTranscript": True, "speakers": ["Alex", "Blair"]}, "stats": doc["stats"], "records": doc["records"]}
    assert "not a conversation" in AJ.summary_user_prompt(doc)
    assert "call it a conversation" in AJ.summary_user_prompt(talk).lower()
    sm = {"assertions": 4, "supported": 3, "orphaned": 1}
    out = RP._for_reader("The conversation shows care.", sm, False)
    assert out.startswith("The text shows")
    assert "conversation" not in out.lower()
    kept = RP._for_reader("The conversation shows care.", sm, True)
    assert "conversation" in kept.lower()


def check_entry_numbers():
    RP.set_entry_map([{"sid": 274}, {"sid": 276}, {"sid": 10}], [{"sid": 300}])
    text = RP.reader_text("See argument map entry 274, argument map entries 276 and 999, orphan 300, and argument map entry 3.")
    # 3 is inside the map (three argument entries), so it stays. 274 and 276 are sids. 999 is not an entry.
    assert "999" not in text
    nums = _cited(text)
    assert nums, text
    assert all(1 <= n <= 3 for n in nums), (nums, text)
    assert "argument map entry 1" in text
    assert "argument map entry 2" in text
    via_sid = RP.reader_text("See sid 274 and sid 276.")
    assert all(1 <= n <= 3 for n in _cited(via_sid)), via_sid
    RP.set_entry_map([], [])


def main():
    check_reason_and_assertion()
    check_document_wording()
    check_entry_numbers()
    print("OK: reasons avoid the placeholder, assertions stay whole, documents are not called a conversation, and entry numbers exist.")


if __name__ == "__main__":
    main()
