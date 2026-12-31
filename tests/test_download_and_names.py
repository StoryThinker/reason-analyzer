"""Download header, report filenames, and the out-of-credit message. No network.

    python3 tests/test_download_and_names.py
"""
import os, sys, tempfile, threading
from http.client import HTTPConnection
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import app
import ai_judge as AJ
import reason_analyzer as RA
import pipeline as PL


def check_credit():
    msg = "Your xAI account is out of credit. Add credit at console.x.ai and try again."
    assert AJ.plain_api_error(402, "") == msg
    assert AJ.plain_api_error(400, "insufficient credit balance") == msg
    assert AJ.plain_api_error(400, "billing quota exceeded") == msg
    assert "didn't accept the key" in AJ.plain_api_error(401, "Incorrect API key provided")


def check_names():
    assert PL._report_paths("/tmp/out", "notes", False)["pdf"].endswith("notes_explicit_reason_report.pdf")
    assert PL._report_paths("/tmp/out", "notes", True)["pdf"].endswith("notes_ai_judged_report.pdf")
    assert PL._first_guess_pdf("/tmp/out/notes_analysis.json").endswith("notes_explicit_reason_report.pdf")


def check_download_header():
    tmp = tempfile.mkdtemp(prefix="ra_dl_")
    pdf = os.path.join(tmp, "notes_explicit_reason_report.pdf")
    csvp = os.path.join(tmp, "notes_sentences.csv")
    with open(pdf, "wb") as f:
        f.write(b"%PDF-1.4\n")
    with open(csvp, "w", encoding="utf-8") as f:
        f.write("sid\n")
    jid = "d1e570000001"
    owner = "b" * 32
    app.JOBS[jid] = {"state": "done", "files": {"pdf": pdf, "csv": csvp}, "owner": owner}
    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", f"/files/{jid}/pdf", headers={"Cookie": "ra_vid=" + owner})
        inline = conn.getresponse()
        inline.read()
        disp = inline.getheader("Content-Disposition")
        assert disp.startswith("inline;"), disp
        assert 'filename="notes_explicit_reason_report.pdf"' in disp
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", f"/files/{jid}/pdf?download=1", headers={"Cookie": "ra_vid=" + owner})
        attached = conn.getresponse()
        attached.read()
        disp = attached.getheader("Content-Disposition")
        assert disp.startswith("attachment;"), disp
        assert 'filename="notes_explicit_reason_report.pdf"' in disp
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", f"/files/{jid}/csv?download=1", headers={"Cookie": "ra_vid=" + owner})
        csv_res = conn.getresponse()
        csv_res.read()
        assert csv_res.getheader("Content-Disposition").startswith("attachment;")
    finally:
        srv.shutdown()


def check_explicit_step_three():
    tmp = tempfile.mkdtemp(prefix="ra_step_")
    src = os.path.join(tmp, "sample_meeting.txt")
    import shutil
    shutil.copy(os.path.join(HERE, "sample_meeting.txt"), src)
    result, out = RA.analyze(src, os.path.join(tmp, "out"), review=False, write_pdf=True, quiet=True)
    steps = result["summary"]["suggestions"]
    assert len(steps) >= 1
    assert "AI-judged report" in steps[-1]
    assert "each assertion in context" in steps[-1]
    assert out["pdf"].endswith("_explicit_reason_report.pdf")
    assert result["meta"].get("judged") in (None, False)


def main():
    check_credit()
    check_names()
    check_download_header()
    check_explicit_step_three()
    print("OK: download header, report names, out-of-credit message, and explicit-reason step 3.")


if __name__ == "__main__":
    main()
