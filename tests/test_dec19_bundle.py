"""YouTube paste cleanup, bridge splits, profile parsing, and report guards. No network.

    python3 tests/test_dec19_bundle.py
"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import analyzer_core as A
import app as APP
import pdf_extract
import reason_analyzer as RA
import report_pdf as RP
import review as RV
import speech


def _rec(sid, text, status="orphan", location=None, section=None):
    row = {"sid": sid, "status": status, "text": text, "speaker": "Desk",
           "location": location or f"p. 1 ¶ {sid}"}
    if section:
        row["section"] = section
    return row


def check_youtube_paste():
    raw = (
        "0:011 secondThe desk lamp stays warm\n"
        "0:088 secondsbecause a late reader needs the light.\n"
        "1:051 minute, 5 secondsThen the shade rises.\n"
        "1:02:051 hour, 2 minutes, 5 secondsThe room stays quiet.\n"
        "2:002 minutesThe cord is short.\n"
    )
    clean = speech.clean_pasted_transcript(raw)
    assert "second" not in clean.lower()
    assert "minute" not in clean.lower()
    assert "hour" not in clean.lower()
    assert "Text" not in clean
    assert "00:01 The desk lamp stays warm because a late reader needs the light." in clean
    assert speech.looks_timestamped(raw)
    assert "Or paste text or a transcript" in APP.PAGE
    assert 'id="clearpaste"' in APP.PAGE
    assert "body.url = url" in APP.PAGE
    title = speech.fetch_youtube_title(
        "https://www.youtube.com/watch?v=abcdefghijk",
        opener=lambda url: {"title": "A desk lamp for late readers"},
    )
    assert title == "A desk lamp for late readers"
    assert speech.fetch_youtube_title("https://www.youtube.com/watch?v=abcdefghijk", opener=lambda url: (_ for _ in ()).throw(OSError("blocked"))) == ""
    assert A.content_line({"isTranscript": True, "format": "speech", "speakers": ["Speaker"]}) == "Video transcript"
    tmp = tempfile.mkdtemp(prefix="ra_yt_")
    path = os.path.join(tmp, "talk.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(clean)
    with open(os.path.join(tmp, "talk.source.json"), "w", encoding="utf-8") as f:
        json.dump({"title": "A desk lamp for late readers", "url": "https://www.youtube.com/watch?v=abcdefghijk"}, f)
    result, out = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
    assert result["meta"]["format"] == "speech"
    assert A.content_line(result["meta"]) == "Video transcript"
    locs = [r.get("location") for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert locs and all("p." not in (loc or "") for loc in locs)
    assert out["pdf"] and os.path.getsize(out["pdf"]) > 1000


def check_bridge_split():
    hit = A.in_sentence_bridge("Because the lamp is dim, the room is dark.")
    assert hit["claim"].startswith("the room is dark")
    assert hit["reason"] == "the lamp is dim"
    hit = A.in_sentence_bridge("Since the queue is long, the wait is slow.")
    assert "wait is slow" in hit["claim"] and hit["reason"] == "the queue is long"
    hit = A.in_sentence_bridge("We found that because the lamp is dim, the room is dark.")
    assert hit["reason"] == "the lamp is dim"
    assert "room is dark" in hit["claim"]
    assert "lamp is dim" not in hit["claim"]
    rows = [_rec(1, "Because the lamp is dim, the room is dark.")]
    RV.apply_decisions(rows, {1: {"sid": 1, "s": "S", "t": "Deduction",
                                  "r": "Because the lamp is dim, the room is dark.",
                                  "a": "Because the lamp is dim, the room is dark.",
                                  "w": "Deduction."}})
    assert rows[0]["status"] == "argument", rows[0]
    assert "lamp is dim" in rows[0]["reason"]
    assert "room is dark" in rows[0]["assertion"]
    same = [_rec(2, "The shade is blue because the shade is blue.")]
    RV.apply_decisions(same, {2: {"sid": 2, "s": "S", "t": "Definition", "r": "the shade is blue",
                                  "a": "The shade is blue", "w": "Definition."}})
    assert same[0]["status"] == "orphan"


def check_succession_goal_nearby():
    steps = [
        _rec(1, "Seat the bulb in the socket."),
        _rec(2, "Then raise the shade."),
        _rec(3, "Then clip the cord."),
    ]
    RV.apply_decisions(steps, {
        1: {"sid": 1, "s": "O", "n": "Procedure step with no prior step named."},
        2: {"sid": 2, "s": "O", "n": "Procedure step with no prior step named."},
        3: {"sid": 3, "s": "S", "t": "Motivation", "r": "Seat the bulb in the socket.",
            "a": steps[2]["text"], "w": "Motivation, the earlier goal."},
    })
    assert steps[1]["status"] == "argument" and steps[1]["type"] == "Succession"
    assert "socket" in steps[1]["reason"]
    assert steps[2]["status"] == "argument" and steps[2]["type"] == "Succession"
    assert "shade" in steps[2]["reason"]
    goal = [
        _rec(4, "The reading lamp is designed to keep a late reader awake.", section="Lamp"),
        _rec(5, "It has a warm bulb.", section="Lamp"),
        _rec(6, "It has a dimmer.", section="Lamp"),
    ]
    RV.apply_decisions(goal, {
        4: {"sid": 4, "s": "S", "t": "Motivation", "r": "keep a late reader awake", "a": goal[0]["text"], "w": "Motivation."},
        5: {"sid": 5, "s": "O", "n": "No reason."},
        6: {"sid": 6, "s": "O", "n": "No reason."},
    })
    assert goal[1]["status"] == "argument" and goal[1]["type"] == "Motivation"
    assert "late reader" in goal[1]["reason"]
    assert goal[2]["status"] == "argument" and goal[2]["type"] == "Motivation"
    poem = [
        _rec(7, "The lamp remembers the evening."),
        _rec(8, "Gold sits on the sill."),
    ]
    RV.apply_decisions(poem, {
        7: {"sid": 7, "s": "O", "n": "No reason."},
        8: {"sid": 8, "s": "S", "t": "Definition", "r": "The lamp remembers the evening.",
            "a": poem[1]["text"], "b": "implied", "w": "Definition, the sentence before."},
    })
    assert poem[1]["status"] == "orphan"
    explain = [
        _rec(9, "The queue is short."),
        _rec(10, "Long queues make the system unstable."),
    ]
    RV.apply_decisions(explain, {
        9: {"sid": 9, "s": "S", "t": "Inspection", "r": "Long queues make the system unstable.",
            "a": explain[0]["text"], "b": "implied", "w": "Inspection, the next sentence explains it."},
        10: {"sid": 10, "s": "O", "n": "No reason."},
    })
    assert explain[0]["status"] == "argument"


def check_profile_rounding_induction():
    short = {
        "records": [
            {"sid": 1, "status": "orphan", "text": "Everyone always leaves the lamp on.", "speaker": "Desk",
             "assertion": "Everyone always leaves the lamp on.", "location": "p. 1 ¶ 1"},
        ],
        "stats": {"totalAssertions": 1, "supported": 0, "orphaned": 1, "byType": []},
        "meta": {"isTranscript": False},
    }
    calls = {"n": 0}

    def transport(payload):
        calls["n"] += 1
        assert payload.get("temperature") == 0
        if calls["n"] == 1:
            return {"choices": [{"message": {"content": "not json"}}]}
        sig = {k: {"v": "reversed" if k in ("3R", "4R") else "missing", "ex": "short reply (sid 1)"}
               for k in ("1", "2", "3R", "4R", "5", "6")}
        ans = {"overall": {"signals": sig, "assessment": "A short reactive note.",
                           "strength": "The note is brief.", "suggestions": ["Ask for one example."],
                           "questions": ["What happened once?"]}}
        return {"choices": [{"message": {"content": json.dumps(ans)}}]}

    got = AJ.judge_summary(short, "not-a-real-key", transport=transport)
    assert got and calls["n"] == 2
    assert got["overall"]["signals"]["1"]["v"] == "missing"
    assert got["overall"]["signals"]["3R"]["v"] == "reversed"
    assert A.round_percents([2, 2, 1, 1, 1], 1)[0] == A.round_percents([2, 2, 1, 1, 1], 1)[1]
    claim = [_rec(11, "The bulb always fails.")]
    RV.apply_decisions(claim, {11: {"sid": 11, "s": "S", "t": "Induction", "r": "The bulb always fails.",
                                    "a": claim[0]["text"], "w": "Induction."}})
    assert claim[0]["status"] == "orphan" or claim[0].get("type") != "Induction"


def check_report_cleanup():
    shown, font = RP.prep_text("The angle \u03b8 stays small.", "Times-Italic")
    assert "\u03b8" in shown or "theta" in shown
    assert "heta" not in shown.replace("theta", "")
    runs = RP.mixed_runs("warm \u03b8 lamp", "Tinos-Italic" if RP._register_tinos() else "Times-Italic")
    fonts = {f for _, f in runs}
    assert len(fonts) >= 1
    if RP._register_dejavu():
        assert any(f != "DejaVu" for f in fonts)
        assert "DejaVu" in fonts
    refs = A.parse_reference_entries("[12] Lee, A. (2020). A desk lamp for late readers.\n79 Chen, B. 2019. A short queue.\n")
    assert "Lee" in refs["12"] and "Chen" in refs["79"]
    cite = [_rec(12, "The room is brighter than the hall [12].")]
    RV.apply_decisions(cite, {12: {"sid": 12, "s": "S", "t": "Citation", "r": "[12]",
                                   "a": cite[0]["text"], "w": "Citation."}}, references=refs)
    assert "Lee" in cite[0]["reason"]
    assert RV.placeholder_reason("p. 14 ¶ 1 data")
    assert RV.placeholder_reason("p. 15 ¶ 4 comparison")
    assert RV.placeholder_reason("p. 3 ¶ 3, p. 11 ¶ 9")
    assert RV.placeholder_reason("formula definition")
    assert "\u03b8" in A.clean_sentence("The angle heta stays small.")[0]
    assert "i.e." in A.clean_sentence("The lamp, I.e. the brass one, is warm.")[0]
    kept = pdf_extract._dehyphenate("encoder-\x01only models stay resource-\x01constrained.")
    assert "encoder-only" in kept and "resource-constrained" in kept
    assert "encoderonly" not in kept
    rows = [
        _rec(13, "The shade sits higher because the bulb runs hot.", status="argument"),
        _rec(14, "The shade sits higher because the bulb runs hot."),
    ]
    rows[0].update(type="Inspection", reason="the bulb runs hot", assertion=rows[0]["text"], label="Inspection")
    RV.apply_decisions(rows, {
        13: {"sid": 13, "s": "S", "t": "Inspection", "r": "the bulb runs hot", "a": rows[0]["text"], "w": "Inspection."},
        14: {"sid": 14, "s": "S", "t": "Inspection", "r": "the bulb runs hot", "a": rows[1]["text"], "w": "Inspection."},
    })
    supported = [r for r in rows if r["status"] == "argument"]
    assert len(supported) == 1
    caps = A.analyze_units([{"id": 1, "speaker": A.DOCUMENT_SPEAKER, "label": "p. 1 ¶ 1", "section": None,
                             "page": 1, "para": 1, "turn": None, "text": "(b) The warmer bulb."}], False, None)
    assert caps[0]["status"] == "skipped"
    assert AJ.DEFAULT_MODEL == "grok-4.3" or os.environ.get("XAI_MODEL")
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False
    prompt = AJ.system_prompt()
    assert "previous step" in prompt and "workstreams" in prompt
    assert "because Prior Sentence" in prompt


def main():
    check_youtube_paste()
    check_bridge_split()
    check_succession_goal_nearby()
    check_profile_rounding_induction()
    check_report_cleanup()
    print("OK: transcript cleanup, bridge splits, profile parsing, and the report guards.")


if __name__ == "__main__":
    main()
