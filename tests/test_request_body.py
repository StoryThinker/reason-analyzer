"""Analyze requests are read with Content-Length or chunked encoding. No network.

    python3 tests/test_request_body.py
"""
import base64, io, json, os, socket, sys, tempfile, threading, time
from http.server import ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import app


def _headers(**kwargs):
    return kwargs


def check_reader():
    body = b'{"transcript":"The lamp stays warm."}'
    got = app.read_request_body(io.BytesIO(body), _headers(**{"Content-Length": str(len(body))}), 1000)
    assert got == body
    chunked = f"{len(body):x}\r\n".encode() + body + b"\r\n0\r\n\r\n"
    got = app.read_request_body(io.BytesIO(chunked), _headers(**{"Transfer-Encoding": "chunked"}), 1000)
    assert got == body
    try:
        app.read_request_body(io.BytesIO(b""), _headers(), 1000)
        raise AssertionError("missing length should fail")
    except ValueError:
        pass
    try:
        app.read_request_body(io.BytesIO(body), _headers(**{"Content-Length": str(len(body))}), 4)
        raise AssertionError("oversize should fail")
    except OverflowError:
        pass


def _post_chunked(port, payload):
    raw = json.dumps(payload).encode()
    chunk = f"{len(raw):x}\r\n".encode() + raw + b"\r\n0\r\n\r\n"
    req = (
        b"POST /analyze HTTP/1.1\r\n"
        b"Host: 127.0.0.1\r\n"
        b"Content-Type: application/json\r\n"
        b"Transfer-Encoding: chunked\r\n"
        b"Connection: close\r\n\r\n" + chunk
    )
    sock = socket.create_connection(("127.0.0.1", port), 8)
    sock.sendall(req)
    data = b""
    while True:
        bit = sock.recv(4096)
        if not bit:
            break
        data += bit
    head, _, rest = data.partition(b"\r\n\r\n")
    return head.decode(), json.loads(rest.decode())


def check_server_paths():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        head, body = _post_chunked(port, {"transcript": "The desk lamp should stay warm because a late reader needs the light."})
        assert "200" in head.split("\r\n", 1)[0] and body.get("job"), (head, body)
        pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
        head, body = _post_chunked(port, {"filename": "note.pdf", "data": base64.b64encode(pdf).decode()})
        assert "200" in head.split("\r\n", 1)[0] and body.get("job"), (head, body)
        head, body = _post_chunked(port, {"filename": "note.txt", "data": base64.b64encode(b"The shade is blue.").decode()})
        assert body.get("job"), body
        head, body = _post_chunked(port, ["not", "an", "object"])
        assert "400" in head.split("\r\n", 1)[0]
    finally:
        srv.shutdown()


def check_writable_fallback():
    blocked = tempfile.mkdtemp(prefix="ra_blocked_")
    os.chmod(blocked, 0o500)
    try:
        chosen = app.writable_work_dir(os.path.join(blocked, "uploads"), "uploads-test")
        assert chosen != os.path.join(blocked, "uploads")
        assert os.access(chosen, os.W_OK)
        probe = os.path.join(chosen, "probe.txt")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
    finally:
        os.chmod(blocked, 0o700)


def check_hosted_key_and_limits():
    old = os.environ.get("PORT")
    os.environ["PORT"] = "8799"
    os.environ["XAI_API_KEY"] = "xai-test-server-key"
    try:
        assert app.hosted_app() is True
        assert app.server_api_key() == ""
    finally:
        if old is None:
            os.environ.pop("PORT", None)
        else:
            os.environ["PORT"] = old
        os.environ.pop("XAI_API_KEY", None)
    assert app.MAX_JOBS_PER_VISITOR_HOUR >= 1
    assert app.JOB_TTL_SECONDS >= 60


def check_port_bind():
    env = os.environ.copy()
    env["PORT"] = "0"
    # Binding behavior is chosen in main(); confirm the hosted branch reads PORT and 0.0.0.0.
    src = open(os.path.join(os.path.dirname(HERE), "app.py"), encoding="utf-8").read()
    assert 'host = "0.0.0.0" if hosted else "127.0.0.1"' in src
    assert 'os.environ.get("PORT")' in src


def main():
    check_reader()
    check_server_paths()
    check_writable_fallback()
    check_hosted_key_and_limits()
    check_port_bind()
    print("OK: request bodies, chunked uploads, and hosted port binding.")


if __name__ == "__main__":
    main()
