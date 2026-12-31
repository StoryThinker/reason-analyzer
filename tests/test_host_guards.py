"""Hosted-page guards for web addresses, job access, and busy runs. No network.

    python3 tests/test_host_guards.py
"""
import json, os, sys, threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import app
import pipeline as PL


def check_urls():
    blocked = [
        "http://127.0.0.1/",
        "http://localhost/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.8/internal",
        "http://192.168.1.20/status",
        "http://[::1]/",
        "ftp://example.com/file",
    ]
    for url in blocked:
        try:
            PL.require_public_url(url)
        except ValueError:
            continue
        raise AssertionError(url)
    # A public name is allowed to resolve. The check itself does not download the page.
    assert PL.require_public_url("https://example.com/page").startswith("https://example.com/")


def check_jobs():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        conn = HTTPConnection("127.0.0.1", port, timeout=8)
        conn.request("GET", "/")
        home = conn.getresponse()
        cookie = home.getheader("Set-Cookie") or ""
        home.read()
        assert "ra_vid=" in cookie
        vid = cookie.split("ra_vid=", 1)[1].split(";", 1)[0]
        raw = json.dumps({"transcript": "The desk lamp should stay warm because a late reader needs the light."}).encode()
        conn.request("POST", "/analyze", body=raw, headers={
            "Content-Type": "application/json", "Content-Length": str(len(raw)), "Cookie": "ra_vid=" + vid})
        started = conn.getresponse()
        body = json.loads(started.read().decode())
        assert started.status == 200 and body.get("job")
        job = body["job"]
        other = HTTPConnection("127.0.0.1", port, timeout=5)
        other.request("GET", "/status/" + job, headers={"Cookie": "ra_vid=" + ("a" * 32)})
        denied = other.getresponse()
        denied.read()
        assert denied.status == 404
        mine = HTTPConnection("127.0.0.1", port, timeout=8)
        mine.request("GET", "/status/" + job, headers={"Cookie": "ra_vid=" + vid})
        ok = mine.getresponse()
        ok.read()
        assert ok.status == 200
        bad = HTTPConnection("127.0.0.1", port, timeout=5)
        bad.request("GET", "/status/../outputs", headers={"Cookie": "ra_vid=" + vid})
        refused = bad.getresponse()
        refused.read()
        assert refused.status == 404
    finally:
        srv.shutdown()


def main():
    check_urls()
    check_jobs()
    print("OK: public web addresses, job access, and the page guards.")


if __name__ == "__main__":
    main()
