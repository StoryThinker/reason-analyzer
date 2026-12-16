"""The page can turn the orphan recheck off. Default stays on. No network.

    python3 tests/test_recheck_switch.py
"""
import io, json, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pipeline as PL
import report_pdf as RP
import app as APP

NOTE = ("The desk lamp should stay warm because a late reader needs the light.\n\n"
        "The shade is blue.\n\n"
        "Rain is common in April.\n")


def check_page():
    assert 'id="recheck" type="checkbox"' in APP.PAGE
    assert 'id="recheck" type="checkbox" checked' not in APP.PAGE
    assert "Second look at orphans" in APP.PAGE
    assert 'id="recheckmodel"' not in APP.PAGE and 'id="effort"' in APP.PAGE
    assert "recheck: $('recheck').checked" in APP.PAGE
    assert APP.recheck_requested({}) is False
    assert APP.recheck_requested({"recheck": True}) is True
    assert APP.recheck_requested({"recheck": False}) is False
    assert APP.recheck_requested({"recheck": "off"}) is False
    assert RP.SHOW_TIE_BREAK is False and RP.SHOW_THINKING_SITS is False and APP.SHOW_CSV_DOWNLOAD is False


def _transport(analysis, rechecks, models):
    def send(payload):
        user = payload["messages"][-1]["content"]
        models.append(payload.get("model"))
        if "Write a short document outline." in user:
            return {"choices": [{"message": {"content": json.dumps({"outline": "A short note about a desk lamp."})}}]}
        if "Recheck these orphaned assertions." in user:
            rechecks.append(user)
            return {"choices": [{"message": {"content": json.dumps({"decisions": []})}}]}
        if "Assertions in order" in user:
            return {"choices": [{"message": {"content": "{}"}}]}
        with open(analysis, encoding="utf-8") as f:
            by = {r["sid"]: r for r in json.load(f)["records"]}
        sids = [int(s) for s in re.findall(r"^\[(\d+)\] ", user, re.M)]
        dec = []
        for s in sids:
            r = by.get(s) or {}
            if r.get("status") == "argument":
                dec.append({"sid": s, "s": "S", "t": "Motivation", "k": "goal", "w": "Test.",
                            "a": r.get("assertion") or r["text"], "r": r.get("reason") or "a late reader needs the light"})
            elif r.get("status") == "reason":
                dec.append({"sid": s, "s": "R", "of": r.get("reasonOf") or s})
            else:
                dec.append({"sid": s, "s": "O", "n": "No reason is attached."})
        return {"choices": [{"message": {"content": json.dumps({"decisions": dec})}}]}
    return send


def _run(tmp, name, recheck):
    src = os.path.join(tmp, name + ".txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(NOTE)
    outdir = os.path.join(tmp, name)
    analysis = os.path.join(outdir, name + "_analysis.json")
    rechecks, models = [], []
    buf = io.StringIO()
    old = sys.stderr
    sys.stderr = buf
    try:
        res = PL.run(src, outdir=outdir, api_key="xai-test", model="grok-4.3", progress=lambda m: None,
                     transport=_transport(analysis, rechecks, models), recheck=recheck)
    finally:
        sys.stderr = old
    log = buf.getvalue()
    text = re.sub(r"\s+", " ", subprocess.check_output(["pdftotext", "-layout", res["pdf"], "-"], text=True))
    return res, rechecks, models, log, text


def check_off_and_on():
    tmp = tempfile.mkdtemp(prefix="ra_recheck_")
    off, re_off, models_off, log_off, text_off = _run(tmp, "off", False)
    assert off["judged"] is True
    assert re_off == []
    assert "grok-4.7" not in models_off
    for line in ("Outline:", "First batch done:", "Last first-pass batch done:", "Recheck done:", "Total:"):
        assert line in log_off, line
    assert "skipped" in log_off
    assert "rechecked while the other batches" not in log_off
    assert "Judged by Grok (grok-4.3) only, with no second look at orphans" in text_off
    assert "rechecked by Grok" not in text_off

    on, re_on, models_on, log_on, text_on = _run(tmp, "on", True)
    assert on["judged"] is True
    assert re_on, "the second look did not run"
    assert "grok-4.7" in models_on
    assert "skipped" not in log_on
    assert "rechecked by Grok (grok-4.7)" in text_on


def main():
    check_page()
    check_off_and_on()
    print("OK: the second look is on unless the page checkbox is turned off.")


if __name__ == "__main__":
    main()
