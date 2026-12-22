"""Call transcripts, citations, cycle rules, and list lead-ins. No network.

    python3 tests/test_dec22_bundle.py
"""
import os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A
import reason_analyzer as RA
import reason_types as RT
import report_pdf as RP
import review as RV
import speech


def _rec(sid, text, status="orphan"):
    return {"sid": sid, "status": status, "text": text, "speaker": "Desk", "location": f"p. 1 ¶ {sid}"}


def check_call_transcript():
    raw = (
        "12:00:30 --> 12:00:35\n"
        "Speaker A: The desk lamp stays warm because a late reader needs the light.\n"
        "12:00:36 --> 12:00:40\n"
        "Speaker B: The shade is blue and the cord is short.\n"
        "12:00:41 --> 12:00:46\n"
        "Speaker A: A second reader can lower the light.\n"
    )
    cleaned = speech.clean_pasted_transcript(raw)
    assert "-->" in cleaned
    parsed = A.parse_transcript(raw, "call.txt")
    assert parsed["isTranscript"] is True
    assert "Speaker A" in parsed["speakers"] and "Speaker B" in parsed["speakers"]
    assert len(parsed["turns"]) >= 2
    tmp = tempfile.mkdtemp(prefix="ra22_")
    path = os.path.join(tmp, "call.txt")
    open(path, "w").write(raw)
    result, _ = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    assert result["meta"]["isTranscript"] is True
    assert len(result["meta"]["speakers"]) >= 2
    texts = [r["text"] for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert any("desk lamp" in t for t in texts)
    assert any("shade is blue" in t for t in texts)
    assert all("-->" not in t for t in texts)


def check_citations_and_rules():
    assert A.citation_numbers("The reading model11 is ready.") == ["11"]
    assert A.citation_numbers("The reading process12,13 continues.") == ["12", "13"]
    assert A.citation_numbers("See the note [12–14].") == ["12", "13", "14"]
    assert A.citation_numbers("z0 and f1 and L2 and x1 stay as they are.") == []
    assert "model11" not in A.strip_citation_markers("The reading model11 is ready.")
    refs = {"11": "Lee, A (2020)", "12": "Chen, B (2019)", "13": "Ng, C (2021)"}
    row = [_rec(1, "The reading model11 is ready.")]
    RV.apply_decisions(row, {1: {"sid": 1, "s": "O", "n": "No reason."}}, references=refs)
    assert row[0]["status"] == "argument" and row[0]["type"] == "Citation"
    assert "Lee" in row[0]["reason"]
    assert "cited work" not in row[0]["reason"]
    assert "11" not in row[0]["assertion"]
    both = [_rec(2, "Additionally, because storing the full history is impractical, the system avoids method X19.")]
    RV.apply_decisions(both, {2: {"sid": 2, "s": "S", "t": "Citation", "r": "19", "a": both[0]["text"], "w": "Citation."}},
                       references={"19": "Patel, D (2022)"})
    assert both[0]["status"] == "argument"
    assert both[0]["type"] != "Citation"
    assert "impractical" in both[0]["reason"]
    like = [_rec(3, "It's like when they predicted a warmer lamp by 2000 - that never happened either.")]
    RV.apply_decisions(like, {3: {"sid": 3, "s": "S", "t": "Association", "r": like[0]["text"], "a": like[0]["text"], "w": "Association."}})
    assert like[0]["status"] == "argument" and like[0]["type"] == "Association"
    social = [_rec(4, "My neighbor agrees with me, and he reads a lot about this online.")]
    RV.apply_decisions(social, {4: {"sid": 4, "s": "O", "n": "No reason."}})
    assert social[0]["status"] == "argument"
    vague = [_rec(5, "The weather has always shifted throughout history, so this is nothing new.")]
    RV.apply_decisions(vague, {5: {"sid": 5, "s": "S", "t": "Induction", "r": vague[0]["text"], "a": vague[0]["text"], "w": "Induction."}})
    assert vague[0]["status"] == "argument" and vague[0]["type"] == "Abduction"
    inspired = [_rec(6, "We propose a shade inspired by an old library lamp.")]
    RV.apply_decisions(inspired, {6: {"sid": 6, "s": "S", "t": "Association", "r": "inspired by an old library lamp",
                                      "a": inspired[0]["text"], "w": "Association."}})
    assert inspired[0]["type"] in ("Motivation", "Induction")
    heading = [_rec(7, "The shade matters for late readers.")]
    RV.apply_decisions(heading, {7: {"sid": 7, "s": "S", "t": "Definition", "r": "Why the shade matters",
                                     "a": heading[0]["text"], "w": "Definition."}})
    assert heading[0]["status"] == "orphan"
    assert "i.e." in A.clean_sentence("(I.e., every few steps) the lamp dims.")[0]
    assert RT.TYPE_DESCRIPTIONS["Association"].lower().count("inspired by") == 1
    assert "not Association" in RT.TYPE_DESCRIPTIONS["Association"]


def check_lists_and_summary():
    rows = [
        _rec(8, "This matters for three reasons:"),
        _rec(9, "The bulb is warm."),
        _rec(10, "The shade is wide."),
    ]
    # Mark the lead-in skipped so the list rule can see it, then judge the bullets as orphans.
    rows[0]["status"] = "skipped"
    rows[0]["skipReason"] = "heading or label"
    RV.apply_decisions(rows, {
        9: {"sid": 9, "s": "O", "n": "No reason."},
        10: {"sid": 10, "s": "O", "n": "No reason."},
    })
    assert rows[1]["status"] != "orphan"
    assert rows[2]["status"] != "orphan"
    alone = [_rec(11, "The cord is short."), _rec(12, "The plug is loose.")]
    RV.apply_decisions(alone, {
        11: {"sid": 11, "s": "O", "n": "No reason."},
        12: {"sid": 12, "s": "O", "n": "No reason."},
    })
    assert alone[0]["status"] == "orphan" and alone[1]["status"] == "orphan"
    tmp = tempfile.mkdtemp(prefix="ra22sum_")
    path = os.path.join(tmp, "talk.txt")
    open(path, "w").write("00:01 The desk lamp stays warm because a late reader needs the light.\n00:04 The shade is blue.\n")
    result, _ = RA.analyze(path, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    result = dict(result)
    result["summary"] = {"insights": ["The talk stays on the lamp."], "strength": "The claims stay local.",
                         "assessment": "Support is thin.", "suggestions": ["Add a reason."],
                         "questions": ["What was measured?"], "traits": []}
    pdf = os.path.join(tmp, "talk.pdf")
    RP.build_pdf(result, "talk", pdf)
    text = subprocess.check_output(["pdftotext", pdf, "-"], text=True)
    assert "What the results say about the transcript as a whole" in text
    assert "What the results say about the conversation as a whole" not in text


def main():
    check_call_transcript()
    check_citations_and_rules()
    check_lists_and_summary()
    print("OK: call transcripts, citations, cycle rules, and list lead-ins.")


if __name__ == "__main__":
    main()
