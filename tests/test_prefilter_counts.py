"""Page 1 totals stay in step with the sentences after the pre-filter. No network.

    python3 tests/test_prefilter_counts.py
"""
import json, os, sys, tempfile, threading
from http.client import HTTPConnection
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import app
import reason_analyzer as RA
import report_pdf


TEXT = """The group should meet on Tuesday because the room is free then.
I'll open the file now.
We evaluated three cases.
Our contributions include:
Eight members asked for another visit because the last one was the best evening of the spring.
"""


def check_bad_request():
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def post(payload):
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            raw = json.dumps(payload).encode("utf-8")
            conn.request("POST", "/analyze", body=raw, headers={"Content-Type": "application/json", "Content-Length": str(len(raw))})
            res = conn.getresponse()
            body = json.loads(res.read().decode("utf-8"))
            return res.status, body
        status, body = post([])
        assert status == 400, (status, body)
        status, body = post({"filename": "notes.txt", "data": 12})
        assert status == 400, (status, body)
    finally:
        srv.shutdown()


def main():
    check_bad_request()
    tmp = tempfile.mkdtemp(prefix="ra_pref_")
    src = os.path.join(tmp, "notes.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write(TEXT)
    result, out = RA.analyze(src, os.path.join(tmp, "out"), prefilter=True, review=False, write_pdf=True, quiet=True)
    recs = result["records"]
    n_arg = sum(1 for r in recs if r.get("status") == "argument")
    n_orph = sum(1 for r in recs if r.get("status") == "orphan")
    removed = [r for r in recs if "pre-filter" in (r.get("skipReason") or "")]
    assert removed, "expected at least one pre-filtered sentence"
    stats = result["stats"]
    assert stats["supported"] == n_arg, (stats["supported"], n_arg)
    assert stats["orphaned"] == n_orph, (stats["orphaned"], n_orph)
    assert stats["totalAssertions"] == n_arg + n_orph
    report_pdf.build_pdf(result, "notes", os.path.join(tmp, "out", "check.pdf"))
    assert os.path.getsize(os.path.join(tmp, "out", "check.pdf")) > 1000
    print(f"OK: after pre-filter, {n_arg} supported and {n_orph} orphaned match the records; the PDF built.")


if __name__ == "__main__":
    main()
