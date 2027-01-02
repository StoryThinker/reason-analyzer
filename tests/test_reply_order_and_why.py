"""Reply claims, WHY locations, example order, and steady judging settings.
Made-up sentences only.

    python3 tests/test_reply_order_and_why.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import reason_analyzer as RA
import review as RV
import report_pdf as RP
import app as APP
import ai_judge as AJ


def _analyze(text):
    tmp = tempfile.mkdtemp(prefix="ra_reply_")
    src = os.path.join(tmp, "notes.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(text)
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    return result["records"]


def check_reply_claims():
    assert not A.assertion_has_content('He said, ".')
    assert not A.is_assertion('He said, ".')[0]
    assert A.reply_action("A clerk asked her why she wanted to cross the yard.") == "she wanted to cross the yard"
    assert A.reply_action("Why raise the mast?") == "raise the mast"

    rows = _analyze(
        "A clerk asked her why she wanted to cross the yard.\n\n"
        "She said, \"Because it is there.\"\n\n"
        "Why lock the gate?\n\n"
        "He said, \"Because we can.\"\n\n"
        "The lamp stays warm because the bulb is new.\n"
    )
    reply = next(r for r in rows if "Because it is there" in (r.get("text") or ""))
    assert reply["status"] == "argument", reply
    assert "wanted to cross the yard" in (reply.get("assertion") or "").lower(), reply
    assert "said" not in (reply.get("assertion") or "").lower(), reply
    assert (reply.get("explanation") or "").strip(), reply
    assert RV.bridge_arrow(reply, rows) == "↓", reply

    judged = [
        {"sid": 1, "text": "A clerk asked her why she wanted to cross the yard.", "status": "orphan",
         "assertion": "A clerk asked her why she wanted to cross the yard."},
        {"sid": 2, "text": "She said, \"Because it is there.\"", "status": "argument",
         "assertion": "She said, \".", "reason": "it is there", "type": "Motivation",
         "keyword": "autotelic", "explanation": ""},
    ]
    RV.enforce_after_judging(judged)
    assert "wanted to cross the yard" in (judged[1].get("assertion") or "").lower(), judged[1]
    assert (judged[1].get("explanation") or "").strip(), judged[1]
    assert "said" not in (judged[1].get("assertion") or "").lower(), judged[1]


def check_why_residue():
    samples = [
        "The reason names a source, p. 2 ¶ 4.",
        "The reason names a source, p. 2 ¶.",
        "The reason names a source, p. 2.",
        "The reason names a source, ¶ 3.",
        "The reason points to the later turn (12:34).",
        "The reason points to the later turn at 01:02:03.",
    ]
    for sample in samples:
        got = RV.strip_why_locations(sample)
        assert "p." not in got and "¶" not in got, (sample, got)
        assert "12:34" not in got and "01:02" not in got, (sample, got)
        assert got.endswith("."), got
        assert not got.endswith(" ."), got


def check_example_order():
    up = {"assertion": "we can start the test today", "reason": "We finished the setup early",
          "bridge": "so", "bridgeArrow": "↑", "text": "We finished the setup early, so we can start the test today."}
    down = {"assertion": "The desk stays clear", "reason": "the papers were filed",
            "bridge": "because", "bridgeArrow": "↓", "text": "The desk stays clear because the papers were filed."}
    implied = {"assertion": "The hall stayed open", "reason": "The posted hours cover the evening",
               "bridge": "implied", "bridgeArrow": "↓", "text": "The hall stayed open."}
    assert RP.example_in_source_order(up, []) == "We finished the setup early [so] we can start the test today"
    assert RP.example_in_source_order(down, []) == "The desk stays clear [because] the papers were filed"
    assert RP.example_in_source_order(implied, []) == "The hall stayed open — The posted hours cover the evening"
    assert "first supported assertion of that type" in open(os.path.join(os.path.dirname(HERE), "report_pdf.py"), encoding="utf-8").read()
    assert "first argument of that type" not in open(os.path.join(os.path.dirname(HERE), "report_pdf.py"), encoding="utf-8").read()
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def check_steady_settings():
    calls = []
    def transport(payload):
        calls.append(dict(payload))
        if payload.get("seed") == 7 and len(calls) == 1:
            raise AJ.JudgeError("bad request", code=400)
        return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}
    AJ._REJECTED_PARAMS.clear()
    AJ._LOGGED_PARAMS.clear()
    AJ.chat([{"role": "user", "content": "one"}], "xai-test", model="grok-test", transport=transport)
    AJ.chat([{"role": "user", "content": "two"}], "xai-test", model="grok-test", transport=transport)
    assert "seed" not in calls[-1]
    assert calls[-1].get("temperature") == 0
    assert sum(1 for c in calls if "seed" in c) == 1


def main():
    check_reply_claims()
    check_why_residue()
    check_example_order()
    check_steady_settings()
    print("OK: reply claims, WHY locations, example order, and steady judging settings.")


if __name__ == "__main__":
    main()
