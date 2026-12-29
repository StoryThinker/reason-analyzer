"""Judging runs in small concurrent batches and survives a slow or timed-out call. No network.

    python3 tests/test_judge_speed.py
"""
import json, os, re, shutil, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pipeline as PL
import ai_judge as AJ


def _decisions(user):
    sids = [int(x) for x in re.findall(r"^\[(\d+)\] ", user, re.M)]
    return {"choices": [{"message": {"content": json.dumps({"decisions": [{"sid": s, "s": "O", "n": "Test."} for s in sids]})}}]}


def check_stream():
    class Stream:
        headers = {"Content-Type": "text/event-stream"}
        def __iter__(self):
            yield b'data: {"choices":[{"delta":{"content":"hello"}}]}\n'
            yield b'data: {"choices":[{"delta":{"content":" world"}}]}\n'
            yield b'data: [DONE]\n'
    assert AJ._read_stream(Stream())["choices"][0]["message"]["content"] == "hello world"
    class Whole:
        headers = {"Content-Type": "application/json"}
        def read(self):
            return b'{"choices":[{"message":{"content":"hi"}}]}'
    assert AJ._read_stream(Whole())["choices"][0]["message"]["content"] == "hi"


def check_parallel():
    tmp = tempfile.mkdtemp(prefix="ra_speed_")
    src = os.path.join(tmp, "sample_meeting.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)
    calls = {"n": 0}
    saw_low = {"ok": False}
    def send(payload):
        if payload.get("reasoning_effort") == "low":
            saw_low["ok"] = True
        user = payload["messages"][-1]["content"]
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "A short outline of the topics."})}}]}
        if "Recheck these orphaned assertions." in user or "Assertions in order" in user:
            if "Assertions in order" in user:
                return {"choices": [{"message": {"content": "{}"}}]}
            return _decisions(user)
        calls["n"] += 1
        time.sleep(0.25)
        return _decisions(user)
    steps = []
    t0 = time.time()
    res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", batch_size=2,
                 progress=steps.append, transport=send)
    elapsed = time.time() - t0
    assert saw_low["ok"], "judging should ask for low reasoning effort"
    assert calls["n"] >= 4, calls
    # four at a time: wall clock stays well under one-after-another
    # Batches run together. The limit leaves room for reading the file and writing the report.
    assert elapsed < calls["n"] * 0.25 * 0.75 + 0.8, elapsed
    assert any(re.search(r"AI judging: \d+ of \d+ batches done", s) for s in steps), steps
    assert res["stats"]["assertions"] > 0
    assert res["judged"] is True


def check_timeout_splits():
    tmp = tempfile.mkdtemp(prefix="ra_split_")
    src = os.path.join(tmp, "sample_meeting.txt")
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)
    state = {"big": True}
    def send(payload):
        user = payload["messages"][-1]["content"]
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "A short outline of the topics."})}}]}
        if "Recheck these orphaned assertions." in user:
            return _decisions(user)
        n = len(re.findall(r"^\[(\d+)\] ", user, re.M))
        if state["big"] and n >= 6:
            state["big"] = False
            raise AJ.JudgeError("Grok took too long. Wait a moment and try again.", code="timeout")
        return _decisions(user)
    res = PL.run(src, outdir=os.path.join(tmp, "out"), api_key="xai-test", progress=lambda m: None, transport=send)
    assert state["big"] is False, "the full batch should have timed out once"
    assert res["judged"] is True
    assert res["stats"]["assertions"] > 0


def main():
    check_stream()
    check_parallel()
    check_timeout_splits()
    print("OK: batches run together, a timeout is retried in two halves, and progress counts finished batches.")


if __name__ == "__main__":
    main()
