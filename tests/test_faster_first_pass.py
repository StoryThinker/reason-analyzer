"""Neighbors in the first pass, pipelined recheck, notation filter, full context. No network.

    python3 tests/test_faster_first_pass.py
"""
import json, os, re, shutil, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import ai_judge as AJ
import pipeline as PL
import prefilter as PF
import reason_analyzer as RA
import report_pdf as RP
import app as APP


def check_notation():
    assert PF.notation_reason("Let z = the hidden state at this step.") == "notation or hyperparameter"
    assert PF.notation_reason("start → encode → decode → stop") == "step sequence"
    assert PF.notation_reason("The lamp stays on the desk because the cord is short.") is None
    assert PF.notation_reason("We let the idea stand because the evidence was thin.") is None
    tmp = tempfile.mkdtemp(prefix="ra_note_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("Let z = the hidden state at this step.\n\n"
                "start → encode → decode → stop.\n\n"
                "The lamp stays on the desk because the cord is short.\n")
    result, _out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=False, quiet=True)
    claims = [r["text"] for r in result["records"] if r["status"] in ("argument", "orphan")]
    assert any("cord is short" in t for t in claims)
    assert not any("hidden state" in t or "encode" in t for t in claims)
    assert any(r.get("skipReason") in ("notation or hyperparameter", "step sequence") for r in result["records"])
    assert any("notation or a step sequence" in n for n in result["notes"])


def check_neighbors():
    tmp = tempfile.mkdtemp(prefix="ra_nb_")
    src = os.path.join(tmp, "note.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("The lamp is blue.\n\nThe cord is short.\n\nThe desk is wooden because the old one broke.\n")
    _result, out = RA.analyze(src, os.path.join(tmp, "out"), review=True, write_pdf=False, quiet=True)
    blob = "\n".join(open(p, encoding="utf-8").read() for p in out["review"]["batches"])
    assert "before [" in blob and "after [" in blob
    assert "adjacent sentences" in blob
    # the middle sentence sits between the other two
    assert "The cord is short." in blob
    cord = blob[blob.find("The cord is short."):]
    window = cord[:500]
    assert "The lamp is blue." in window or "before [" in window
    assert "The desk is wooden" in window


def check_pipeline():
    os.environ["JUDGE_WORKERS"] = "2"
    tmp = tempfile.mkdtemp(prefix="ra_pipe_")
    src = os.path.join(tmp, "sample_meeting.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)
    marks = []

    def send(payload):
        user = payload["messages"][-1]["content"]
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "Topics only."})}}]}
        if "Recheck these orphaned assertions." in user:
            marks.append(("recheck-start", time.time()))
            time.sleep(0.05)
            marks.append(("recheck-end", time.time()))
            sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
            dec = [{"sid": s, "s": "O", "n": "No."} for s in sids]
            return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}
        if "Assertions in order" in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
        slow = "Review batch 02" in user or len(sids) > 4
        marks.append(("batch-start", time.time(), slow))
        time.sleep(0.35 if slow else 0.05)
        marks.append(("batch-end", time.time(), slow))
        dec = [{"sid": s, "s": "O", "n": "No."} for s in sids]
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}

    try:
        res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", model="grok-4.3",
                     batch_size=3, progress=lambda m: None, transport=send)
    finally:
        os.environ.pop("JUDGE_WORKERS", None)
    assert res["judged"] is True
    re_starts = [t for kind, t, *rest in marks if kind == "recheck-start"]
    batch_ends = [t for kind, t, *rest in marks if kind == "batch-end"]
    assert re_starts and batch_ends
    assert min(re_starts) < max(batch_ends), "recheck should start before the last first-pass batch finishes"
    assert RP.context_lines(["one", "two", "three", "four"]) == ["one", "two", "three", "four"]
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def main():
    check_notation()
    check_neighbors()
    check_pipeline()
    print("OK: neighbors sit beside each claim, recheck starts early, and notation lines are left out.")


if __name__ == "__main__":
    main()
