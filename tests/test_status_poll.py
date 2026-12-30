"""Status polling keeps progress through a bad reply, and a finished job can be restored. No network.

    python3 tests/test_status_poll.py
"""
import json, os, subprocess, sys, tempfile, threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import app


POLL_SCRIPT = r"""
const fs = require('fs');
const page = fs.readFileSync(process.argv[2], 'utf8');
const start = page.indexOf('function poll(job)');
const end = page.indexOf('</script>', start);
const src = page.slice(start, end);
const nodes = {};
function node(id){
  if (!nodes[id]) nodes[id] = {innerHTML:'', hidden:false, disabled:false, textContent:'', src:'', value:''};
  return nodes[id];
}
global.document = {getElementById: node};
global.$ = id => node(id);
global.esc = s => String(s == null ? '' : s);
global.errorLink = () => '';
global.blockedUrl = '';
let timer = null;
let pollFails = 0;
let pending = null;
const waits = [];
const realTimeout = setTimeout;
global.setTimeout = (fn, ms) => { waits.push(ms); pending = fn; return 1; };
global.clearTimeout = () => {};
eval(src);
const replies = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
let i = 0;
global.fetch = async () => {
  const reply = replies[Math.min(i, replies.length - 1)];
  i += 1;
  return {
    ok: reply.ok,
    json: async () => {
      if (reply.badJson) throw new Error('bad json');
      return reply.body;
    }
  };
};
(async () => {
  node('status').innerHTML = '<div class="now">AI judging: 1 of 3 batches done...</div>';
  node('stop').hidden = false;
  node('done').hidden = true;
  poll('abc');
  for (let n = 0; n < 40 && waits.length === 0 && node('done').hidden && node('status').innerHTML.indexOf('without a PDF') < 0; n++) {
    await new Promise(r => realTimeout(r, 10));
  }
  const afterBad = {status: node('status').innerHTML, stopHidden: node('stop').hidden, waits: waits.slice()};
  if (typeof pending === 'function') pending();
  for (let n = 0; n < 30; n++) {
    await new Promise(r => realTimeout(r, 10));
    if (node('status').innerHTML.indexOf('AI judging: 2 of 3') >= 0 || node('status').innerHTML.indexOf('without a PDF') >= 0 || node('view').src) break;
  }
  const afterGood = {status: node('status').innerHTML, stopHidden: node('stop').hidden, doneHidden: node('done').hidden, view: node('view').src};
  process.stdout.write(JSON.stringify({afterBad, afterGood}));
})().catch(err => { console.error(err); process.exit(1); });
"""


def _run_poll(replies):
    tmp = tempfile.mkdtemp(prefix="ra_poll_")
    page = os.path.join(tmp, "page.html")
    spec = os.path.join(tmp, "replies.json")
    script = os.path.join(tmp, "poll.js")
    with open(page, "w", encoding="utf-8") as f:
        f.write(app.PAGE)
    with open(spec, "w", encoding="utf-8") as f:
        json.dump(replies, f)
    with open(script, "w", encoding="utf-8") as f:
        f.write(POLL_SCRIPT)
    out = subprocess.check_output(["node", script, page, spec], text=True)
    return json.loads(out)


def check_poll():
    kept = _run_poll([
        {"ok": False, "body": {"error": "Unknown job."}},
        {"ok": True, "body": {"state": "running", "steps": ["AI judging: 2 of 3 batches done..."]}},
    ])
    assert "AI judging: 1 of 3 batches done" in kept["afterBad"]["status"], kept
    assert kept["afterBad"]["stopHidden"] is False, kept
    assert kept["afterBad"]["waits"], kept
    assert "AI judging: 2 of 3 batches done" in kept["afterGood"]["status"], kept
    assert kept["afterGood"]["stopHidden"] is False, kept

    broken = _run_poll([
        {"ok": True, "badJson": True, "body": None},
        {"ok": True, "body": {"state": "done", "steps": ["Done."], "pdf": "/files/abc/pdf",
                              "stats": {"assertions": 2, "supported": 1, "supportedPct": 50,
                                        "orphaned": 1, "orphanedPct": 50, "totalsOk": True},
                              "judged": True, "notes": []}},
    ])
    assert "AI judging: 1 of 3 batches done" in broken["afterBad"]["status"], broken
    assert broken["afterBad"]["stopHidden"] is False, broken
    assert broken["afterGood"]["doneHidden"] is False, broken
    assert broken["afterGood"]["view"] == "/files/abc/pdf", broken

    incomplete = _run_poll([
        {"ok": True, "body": {"state": "done", "steps": ["Done."]}},
    ])
    assert "without a PDF" in incomplete["afterGood"]["status"], incomplete
    assert incomplete["afterGood"]["doneHidden"] is not False or incomplete["afterGood"]["view"] == "", incomplete


def check_restore():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    owner = "b" * 32
    job_id = "restorejob01"
    pdf = os.path.join(app.OUT_ROOT, job_id, "report.pdf")
    try:
        os.makedirs(os.path.dirname(pdf), exist_ok=True)
        with open(pdf, "wb") as f:
            f.write(b"%PDF-1.4\n")
        app.JOBS[job_id] = {
            "state": "done", "steps": ["Done."], "owner": owner, "started": 1,
            "judged": True, "partial": False, "notes": [],
            "stats": {"assertions": 1, "supported": 1, "supportedPct": 100, "orphaned": 0, "orphanedPct": 0, "totalsOk": True},
            "files": {"pdf": pdf},
        }
        app._save_job(job_id)
        app.JOBS.pop(job_id, None)
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/status/" + job_id, headers={"Cookie": "ra_vid=" + owner})
        res = conn.getresponse()
        body = json.loads(res.read().decode())
        assert res.status == 200, body
        assert body["state"] == "done" and body["pdf"].endswith("/pdf"), body
        conn.request("GET", body["pdf"], headers={"Cookie": "ra_vid=" + owner})
        pdf_res = conn.getresponse()
        data = pdf_res.read()
        assert pdf_res.status == 200 and data.startswith(b"%PDF"), pdf_res.status
    finally:
        srv.shutdown()
        app.JOBS.pop(job_id, None)


def main():
    check_poll()
    check_restore()
    print("OK: a bad status reply keeps the progress, and a finished report can be restored.")


if __name__ == "__main__":
    main()
