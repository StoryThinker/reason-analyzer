#!/usr/bin/env python3
"""Reason Analyzer - a simple page in your browser.

    python3 app.py            (opens http://127.0.0.1:8765 in your browser)
    python3 app.py --port 9000 --no-browser

The page runs only on your own computer (127.0.0.1). Your document is read here. It is sent to xAI only when you turn
on AI judging by giving a Grok API key. The key is kept in memory for that one run and is never saved or logged.
"""
import argparse, base64, binascii, json, os, re, sys, tempfile, threading, time, traceback, uuid, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pipeline as PL
import ai_judge as AJ

def writable_work_dir(preferred, name):
    """Use the app folder when it can be written, otherwise a temp folder."""
    for folder in (preferred, os.path.join(tempfile.gettempdir(), "reason-analyzer", name)):
        try:
            os.makedirs(folder, exist_ok=True)
            probe = os.path.join(folder, ".write_probe")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("ok")
            os.remove(probe)
            return folder
        except OSError:
            continue
    raise OSError("No writable folder is available for reports.")


OUT_ROOT = writable_work_dir(os.path.join(HERE, "outputs"), "outputs")
UPLOADS = writable_work_dir(os.path.join(HERE, "uploads"), "uploads")

# Spreadsheet (CSV) download on the page. Off for the first release (John, Dec 10, 2026).
# To offer it again later, set this to True: the page shows the CSV link and each run also writes the CSV.
SHOW_CSV_DOWNLOAD = False
# grok-4.7 gives the best quality, but one paper takes about 6 minutes or more.
# grok-4.3 with thinking effort low is the fast default filled in on the page.
# To switch the page default back to grok-4.7, change the next line to "grok-4.7".
PAGE_DEFAULT_MODEL = "grok-4.3"
MAX_UPLOAD = 40 * 1024 * 1024
MAX_RUNNING_JOBS = 3
MAX_JOBS_PER_VISITOR_HOUR = 8
JOB_TTL_SECONDS = 60 * 60
JOBS = {}
LOCK = threading.Lock()


def hosted_app():
    """The hosted page sets PORT. A local run does not."""
    return bool((os.environ.get("PORT") or "").strip())


def runtime_limits():
    """CPU and memory limits for the server log. Missing files are left out."""
    parts = [f"cpu_count={os.cpu_count()}"]
    try:
        parts.append("affinity=" + ",".join(str(n) for n in sorted(os.sched_getaffinity(0))))
    except (AttributeError, OSError):
        parts.append("affinity=unknown")
    for path in (
        "/sys/fs/cgroup/cpu.max",
        "/sys/fs/cgroup/cpu/cpu.cfs_quota_us",
        "/sys/fs/cgroup/cpu/cpu.cfs_period_us",
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    ):
        try:
            with open(path, encoding="utf-8") as f:
                parts.append(os.path.basename(path) + "=" + f.read().strip())
        except OSError:
            pass
    return " ".join(parts)


def server_api_key():
    """A saved server key is for a local run only. The hosted page uses the visitor's own key."""
    if hosted_app():
        return ""
    return (os.environ.get("XAI_API_KEY") or "").strip()

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reason Analyzer · Center for Story Thinking</title>
<style>
 :root{--navy:#1e1b4b;--indigo:#4f46e5;--ink:#1f2937;--muted:#6b7280;--line:#e5e7eb;--bg:#f8fafc;--green:#059669;--red:#dc2626}
 *{box-sizing:border-box} body{margin:0;font-family:Georgia,"Times New Roman",serif;color:var(--ink);background:var(--bg)}
 header{background:var(--navy);color:#fff;padding:26px 32px 22px;border-bottom:5px solid var(--indigo)}
 header .kicker{font:600 12px/1.2 system-ui,sans-serif;letter-spacing:.14em;color:#a5b4fc;text-transform:uppercase}
 header h1{margin:6px 0 4px;font-size:30px} header p{margin:0;color:#c7d2fe;font-size:16px}
 main{max-width:820px;margin:28px auto;padding:0 20px}
 .card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:22px 24px;margin-bottom:18px}
 h2{font-size:19px;margin:0 0 12px} label{display:block;font:600 14px system-ui,sans-serif;margin:14px 0 6px}
 .hint{font:13px/1.45 system-ui,sans-serif;color:var(--muted);margin:4px 0 0}
 input[type=text],input[type=url],input[type=password],textarea{width:100%;padding:10px 12px;border:1px solid #cbd5e1;border-radius:8px;font:15px system-ui,sans-serif}
 textarea{min-height:110px}
 input[type=file]{font:14px system-ui,sans-serif}
 .or{font:600 13px system-ui,sans-serif;color:var(--muted);margin:14px 0 2px}
 button{background:var(--indigo);color:#fff;border:0;border-radius:10px;padding:12px 26px;font:600 16px system-ui,sans-serif;cursor:pointer}
 button:disabled{background:#a5b4fc;cursor:default}
 .go-row{margin:0 0 18px}
 .filerow{display:flex;align-items:center;flex-wrap:wrap;gap:10px}
 #filecard.drag{outline:2px dashed var(--indigo);outline-offset:-6px}
 button.quiet{background:#fff;color:var(--indigo);border:1px solid #c7d2fe;border-radius:8px;padding:6px 12px;font:600 13px system-ui,sans-serif;margin:0}
 button.quiet[hidden]{display:none}
 #status{font:15px/1.5 system-ui,sans-serif} #status .step{color:var(--muted)} #status .now{color:var(--ink);font-weight:600}
 .err{color:var(--red);font-weight:600} .ok{color:var(--green);font-weight:600}
 .stats{display:flex;gap:12px;margin:12px 0} .stat{flex:1;border:1px solid var(--line);border-radius:10px;padding:10px 14px;font:14px system-ui,sans-serif}
 .stat b{display:block;font:700 24px Georgia,serif}
 .links a{display:inline-block;margin:6px 14px 6px 0;font:600 15px system-ui,sans-serif;color:var(--indigo)}
 iframe{width:100%;height:760px;border:1px solid var(--line);border-radius:10px;margin-top:10px;background:#fff}
 details{font:14px system-ui,sans-serif;margin-top:12px}
 label.check{display:flex;align-items:flex-start;gap:8px;font-weight:600;margin-top:14px}
 label.check .plain{font-weight:400}
 .prompt{margin:12px 0 0;background:#f8fafc;border:1px solid var(--line);border-radius:10px;padding:12px}
 .prompt button{margin:8px 8px 0 0;padding:8px 14px;font-size:14px}
 .prompt button.quiet{background:#fff;color:var(--indigo);border:1px solid #c7d2fe}
 label.check input{margin:2px 0 0;width:auto}
 select{padding:8px 10px;border:1px solid #cbd5e1;border-radius:8px;font:15px system-ui,sans-serif;background:#fff}
 .choice-row{display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px;margin-top:12px}
 .choice-row label.check{margin:0}
 details.keyhelp{background:#f8fafc;border:1px solid var(--line);border-radius:10px;padding:8px 12px 10px}
 details.keyhelp summary{cursor:pointer;font-weight:600;color:var(--navy)}
 details.keyhelp p,details.keyhelp li{margin:6px 0;line-height:1.45}
 details.keyhelp ol{margin:4px 0 4px 18px;padding:0}
 details.keyhelp a{color:var(--indigo)}
 .note{margin:12px 0 4px;background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:10px 12px;font:14.5px/1.45 system-ui,sans-serif;color:var(--ink)}
 footer{text-align:center;font:13px system-ui,sans-serif;color:var(--muted);margin:28px 0}
 footer a{color:var(--indigo)}
</style></head><body>
<header><div class="kicker">Center for Story Thinking</div><h1>Reason Analyzer</h1>
<p>See which claims have reasons, which do not, and what kind of reason each one uses.</p></header>
<main>
<div class="card" id="filecard">
 <h2>1. Choose what to analyze</h2>
 <label for="file">A file from your computer</label>
 <div class="filerow">
  <input id="file" type="file" accept=".pdf,.docx,.txt,.md,.vtt,.srt">
  <span id="filename" class="hint"></span>
  <button type="button" id="clearfile" class="quiet" hidden>Remove file</button>
 </div>
 <p class="hint">PDF, Word (.docx), plain text (.txt, .md) or a meeting transcript (.vtt, .srt). You can also drop a file here.</p>
 <div class="or">— or —</div>
 <label for="url">A web page or YouTube address</label>
 <input id="url" type="url" placeholder="https://example.com/article or a YouTube link">
 <p class="hint">A file, a web address, or pasted text. A blocked page can be pasted while its address stays as the source.</p>
 <label for="paste">Or paste text or a transcript</label>
 <textarea id="paste" rows="5" placeholder="If YouTube will not share a transcript, click Show transcript on the video, copy it, and paste it here."></textarea>
 <div class="filerow" style="margin-top:8px">
  <button type="button" id="clearpaste" class="quiet">Clear</button>
 </div>
</div>
<div class="card">
 <h2>2. AI judging (optional)</h2>
 <label for="key">Your Grok API key</label>
 <input id="key" type="password" autocomplete="off" placeholder="__KEY_PLACEHOLDER__">
 <div class="filerow" style="margin-top:8px"><button type="button" id="clearkey" class="quiet">Clear key</button></div>
 <details class="keyhelp">
  <summary>What's a key? How do I get one?</summary>
  <p>A key is like a password that lets this program use Grok. Charges go to whoever owns the key. A short article usually costs well under a dollar.</p>
  <p>Keep it private. Never share it, and never put it in a file you upload. The key stays in this page while you run more than one report. It clears when you refresh the page, close the tab, or click Clear key. It is never saved to disk or logged.</p>
  <p>To get one:</p>
  <ol>
   <li>Go to <a href="https://console.x.ai" target="_blank" rel="noopener">console.x.ai</a> and sign in.</li>
   <li>Add credit to start (even $5 is plenty for testing—a typical 10–15 page article usually costs well under a dollar).</li>
   <li>Open the API Keys page and create a key.</li>
   <li>Copy the key and paste it into the box above.</li>
  </ol>
  <p>Without a key, the analyzer still works. You get a free explicit-reason report (no AI).</p>
 </details>
 <p class="hint"><b>Without a key</b> you get a fast, free <b>explicit-reason report</b>: keyword and bridge-word rules only, no AI,
 and nothing leaves your computer. It surfaces the explicit reasons that readers can readily spot, but it misses implied reasons, leading to lower accuracy and a higher rate of orphans than an AI-judged report.<br>
 <b>With a key</b>, Grok goes beyond explicit keywords to read each assertion in context against the judging rules, uncover implied reasons,
 and deliver the full <b>AI-judged report</b>. You pay xAI for your own use. A short article usually costs well under a dollar; check your usage at <a href="https://console.x.ai" target="_blank" rel="noopener">console.x.ai</a>.
 Get a key at <a href="https://console.x.ai" target="_blank" rel="noopener">console.x.ai</a>. The key stays in this page while you run more than one report. It clears when you refresh the page, close the tab, or click Clear key. It is never saved to disk or logged.</p>
 <details><summary>Model</summary><label for="model">Grok model name</label>
 <input id="model" type="text" value="__MODEL__"><p class="hint">grok-4.3 at low effort is the fast default. grok-4.7 gives the best quality and takes longer.</p></details>
 <label for="effort">Thinking effort</label>
 <select id="effort">
  <option value="low" selected>low</option>
  <option value="medium">medium</option>
  <option value="high">high</option>
 </select>
 <p class="hint">Low is the usual setting and the fastest. Medium and high take longer. If the model refuses a higher setting, the run uses low.</p>
 <label class="check" for="recheck"><input id="recheck" type="checkbox"> <span><b>Second look at orphans</b> <span class="plain">(rechecks unsupported claims — higher accuracy, slower, higher cost)</span></span></label>
 <p class="hint">Unchecked for the usual single-model report. Check it for a second look at orphans with grok-4.7.</p>
</div>
<div class="go-row"><button id="go">Analyze</button> <button id="stop" type="button" hidden>Stop</button></div>
<div class="prompt" id="sourceprompt" hidden>
 <div>Use the web address as the source for the pasted text, or analyze only the pasted text?</div>
 <button type="button" id="useLink">Use link as source</button>
 <button type="button" id="pasteOnly">Pasted text only</button>
 <button type="button" id="promptCancel" class="quiet">Cancel</button>
</div>
<div class="card" id="result" hidden>
 <h2>3. Your report</h2>
 <div id="status"></div>
 <div id="done" hidden>
  <div class="stats" id="stats"></div>
  <div id="quicknote" class="note" hidden></div>
  <div class="links" id="links"></div>
  <iframe id="view" title="Report"></iframe>
 </div>
</div>
<footer>Reason Analyzer · <a href="https://storythinking.org" target="_blank" rel="noopener">storythinking.org</a> ·
Based on the book <a href="https://www.amazon.com/dp/1088545858/" target="_blank" rel="noopener"><i>Story Thinking</i></a> (2019) by John Lewis, Ed.D.</footer>
</main>
<script>
const $ = id => document.getElementById(id);
let timer = null, pick = '', blockedUrl = '', pollFails = 0;
$('clearkey').addEventListener('click', () => { $('key').value = ''; });
function errorLink(message){
  const openUrl = blockedUrl || $('url').value.trim();
  if (/blocked the download|could not be downloaded/i.test(message || '') && /^https?:\/\//i.test(openUrl)) {
    return ' <a href="' + esc(openUrl) + '" target="_blank" rel="noopener noreferrer">Open page in new tab</a>';
  }
  if (/did not share a transcript/i.test(message || '') && /^https?:\/\//i.test(openUrl)) {
    return ' <a href="' + esc(openUrl) + '" target="_blank" rel="noopener noreferrer">Open video in new tab</a>';
  }
  return '';
}
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function chosenFile(){ return $('file').files && $('file').files[0]; }
function syncFileButton(){
  const f = chosenFile();
  $('clearfile').hidden = !f;
  $('filename').textContent = f ? f.name : '';
}
function takeFile(f){
  if (!f) return;
  const dt = new DataTransfer();
  dt.items.add(f);
  $('file').files = dt.files;
  pick = 'file';
  $('url').value = '';
  $('paste').value = '';
  blockedUrl = '';
  syncFileButton();
}
async function readFile(f){
  const bytes = new Uint8Array(await f.arrayBuffer());
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(bin);
}
$('file').addEventListener('change', () => {
  if (chosenFile()) { pick = 'file'; $('url').value = ''; $('paste').value = ''; blockedUrl = ''; }
  syncFileButton();
});
const filecard = $('filecard');
filecard.addEventListener('dragover', ev => { ev.preventDefault(); filecard.classList.add('drag'); });
filecard.addEventListener('dragleave', () => filecard.classList.remove('drag'));
filecard.addEventListener('drop', ev => {
  ev.preventDefault();
  filecard.classList.remove('drag');
  const files = ev.dataTransfer && ev.dataTransfer.files;
  if (files && files.length) takeFile(files[0]);
});
$('clearfile').addEventListener('click', () => {
  $('file').value = '';
  if (pick === 'file') pick = '';
  syncFileButton();
});
function onUrl(){
  const url = $('url').value.trim();
  if (!url) return;
  pick = 'url';
  $('file').value = '';
  syncFileButton();
  if (blockedUrl && url !== blockedUrl) { $('paste').value = ''; blockedUrl = ''; }
  else if (!blockedUrl) { $('paste').value = ''; }
}
$('url').addEventListener('input', onUrl);
$('url').addEventListener('change', onUrl);
$('clearpaste').addEventListener('click', () => {
  $('paste').value = '';
  $('url').value = '';
  $('file').value = '';
  pick = '';
  blockedUrl = '';
  syncFileButton();
});
async function postAnalyze(body) {
  const r = await fetch('/analyze', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const txt = await r.text();
  let j = null;
  try { j = txt ? JSON.parse(txt) : null; } catch (_) {}
  return {r, j};
}
function askSource(){
  return new Promise(resolve => {
    const box = $('sourceprompt');
    box.hidden = false;
    const done = choice => {
      box.hidden = true;
      $('useLink').onclick = $('pasteOnly').onclick = $('promptCancel').onclick = null;
      resolve(choice);
    };
    $('useLink').onclick = () => done('link');
    $('pasteOnly').onclick = () => done('paste');
    $('promptCancel').onclick = () => done('cancel');
  });
}
$('go').onclick = async () => {
  const f = chosenFile(), url = $('url').value.trim();
  const pasted = ($('paste') && $('paste').value || '').trim();
  if (!f && !url && !pasted) { alert('Please choose a file, paste a web or YouTube address, or paste a transcript.'); return; }
  const youtube = /(?:youtube\.com\/|youtu\.be\/)/i.test(url);
  let keepUrl = false;
  if (pasted && url && blockedUrl && url === blockedUrl) {
    keepUrl = true;
  } else if (pasted && url && !youtube) {
    const choice = await askSource();
    if (choice === 'cancel') return;
    keepUrl = choice === 'link';
    if (!keepUrl) { $('url').value = ''; }
  } else if (pasted && url && youtube) {
    keepUrl = true;
  }
  const useUrl = !!url && !pasted && (!f || pick === 'url');
  $('go').disabled = true; $('stop').hidden = false; $('result').hidden = false; $('done').hidden = true; $('quicknote').hidden = true;
  window.currentJob = null;
  $('status').innerHTML = '<div class="now">Starting...</div>';
  const body = {key: $('key').value.trim(), model: $('model').value.trim(), recheck: $('recheck').checked,
    effort: $('effort').value};
  if (pasted) body.transcript = pasted;
  if (pasted && url && keepUrl) { body.url = url; body.keepUrl = true; }
  try {
    if (pasted) { /* pasted text is the content; a YouTube address is kept as the source */ }
    else if (!useUrl) { body.filename = f.name; body.data = await readFile(f); } else { body.url = url; }
    let answered = await postAnalyze(body);
    if (!answered.j) {
      await new Promise(res => setTimeout(res, 2000));
      answered = await postAnalyze(body);
    }
    const r = answered.r, j = answered.j;
    if (!j) throw new Error('The analyzer did not answer (error ' + r.status + '). If this page is in a Codespace, it may have paused or restarted—reload the page and click Analyze again.');
    if (!r.ok) throw new Error(j.error || 'Something went wrong.');
    window.currentJob = j.job;
    poll(j.job);
  } catch (e) {
    $('stop').hidden = true;
    if (/blocked the download|could not be downloaded|did not share a transcript/i.test(e.message || '')) blockedUrl = $('url').value.trim();
    $('status').innerHTML = '<div class="err">' + esc(e.message) + errorLink(e.message) + '</div>';
    $('go').disabled = false;
  }
};
$('stop').onclick = async () => {
  if (!window.currentJob) return;
  $('stop').disabled = true;
  $('stop').textContent = 'Stopping…';
  try { await fetch('/stop/' + window.currentJob, {method: 'POST'}); } catch (e) {}
};
function poll(job){
  clearTimeout(timer);
  fetch('/status/' + job).then(r => r.json().then(j => ({ok: r.ok, j: j})).catch(() => ({ok: false, j: null}))).then(got => {
    const j = got.j;
    const known = j && (j.state === 'running' || j.state === 'done' || j.state === 'error' || j.state === 'stopped');
    if (!got.ok || !known) throw new Error('status');
    pollFails = 0;
    const steps = j.steps || [];
    if (steps.length) {
      $('status').innerHTML = steps.map((s,i)=>'<div class="'+(i==steps.length-1 && j.state=='running'?'now':'step')+'">'+esc(s)+'</div>').join('');
    }
    if (j.state === 'running') { timer = setTimeout(()=>poll(job), 1500); return; }
    $('go').disabled = false; $('stop').hidden = true; $('stop').disabled = false; $('stop').textContent = 'Stop';
    if (j.state === 'stopped') {
      $('status').innerHTML += '<div class="err">The run was stopped. You can change the settings and click Analyze again.</div>';
      return;
    }
    if (j.state === 'error') {
      if (/blocked the download|could not be downloaded|did not share a transcript/i.test(j.error || '')) blockedUrl = $('url').value.trim();
      $('status').innerHTML += '<div class="err">' + esc(j.error || 'Something went wrong.') + errorLink(j.error) + '</div>';
      return;
    }
    const s = j.stats;
    if (!j.pdf || !s) {
      $('status').innerHTML += '<div class="err">The report finished without a PDF. Click Analyze again.</div>';
      return;
    }
    $('stats').innerHTML = '<div class="stat"><b>'+s.assertions+'</b>assertions</div><div class="stat"><b style="color:#059669">'+s.supported+'</b>supported ('+s.supportedPct+'%)</div><div class="stat"><b style="color:#dc2626">'+s.orphaned+'</b>orphaned, no reason ('+s.orphanedPct+'%)</div>';
    const kind = j.partial ? '<span>Partly judged</span>' : (j.judged ? '<span class="ok">Judged report</span>' : '<span>Explicit-reason report (word rules only, no AI)</span>');
    let extra = '';
    if (j.judged || j.partial) {
      extra = (j.notes||[]).map(n=>'<div class="hint">'+esc(n)+'</div>').join('');
      $('quicknote').hidden = true;
    } else {
      $('quicknote').textContent = (j.notes && j.notes.length) ? j.notes.join(' ') : 'This free report is a fast look at explicit reasons—the ones signaled by clear bridge and reason words that readers can readily spot. No AI was used. Because it relies on keyword and bridge-word rules only, it misses implied reasons, leading to lower accuracy and a higher rate of orphans (claims where no supporting reason was found) than an AI-judged report. Adding a Grok key runs the full AI review, which goes beyond explicit keywords to read each assertion in context and uncover implied reasons.';
      $('quicknote').hidden = false;
    }
    $('status').innerHTML += '<div>' + kind + (s.totalsOk ? ' · totals add up' : '') + '</div>' + extra;
    $('links').innerHTML = '<a href="'+j.pdf+'?download=1" download>Download the PDF report</a>'
      + (j.csv ? '<a href="'+j.csv+'?download=1" download>Download the sentences (CSV)</a>' : '')
      + '<a href="'+j.pdf+'" target="_blank" rel="noopener">Open in a new tab</a>';
    $('view').src = j.pdf; $('done').hidden = false;
  }).catch(()=>{
    pollFails += 1;
    if (pollFails >= 20) {
      $('go').disabled = false;
      $('stop').hidden = true;
      $('status').innerHTML += '<div class="err">The page lost contact with this report. Reload the page and click Analyze again.</div>';
      return;
    }
    timer = setTimeout(()=>poll(job), Math.min(8000, 1500 + pollFails * 500));
  });
}
</script></body></html>"""


def _job_file(job_id):
    return os.path.join(OUT_ROOT, job_id, "job_status.json")


def _save_job(job_id):
    """Keep the latest job status on disk so a status check can recover it."""
    job = JOBS.get(job_id)
    if not job:
        return
    folder = os.path.join(OUT_ROOT, job_id)
    try:
        os.makedirs(folder, exist_ok=True)
        data = {k: job.get(k) for k in ("state", "steps", "error", "judged", "partial", "stats", "notes", "owner", "started", "files")}
        tmp = _job_file(job_id) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, _job_file(job_id))
    except OSError:
        pass


_JOB_ID = re.compile(r"^[a-f0-9]{12}$")


def _job_id_ok(job_id):
    return bool(job_id and _JOB_ID.fullmatch(job_id))


def _load_job(job_id):
    """Return the in-memory job, or restore it from the saved status file."""
    if not _job_id_ok(job_id):
        return None
    job = JOBS.get(job_id)
    if job:
        return job
    path = _job_file(job_id)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("owner"):
        return None
    # A running job lives in memory. After a restart only a finished status can be restored.
    if data.get("state") not in ("done", "error", "stopped"):
        return None
    JOBS[job_id] = data
    return data


def _prune_jobs():
    """Drop finished reports after an hour so hosted storage does not grow without a bound."""
    now = time.time()
    stale = [jid for jid, job in JOBS.items()
             if job.get("state") != "running" and now - job.get("started", now) > JOB_TTL_SECONDS]
    for jid in stale:
        JOBS.pop(jid, None)
        for root in (UPLOADS, OUT_ROOT):
            folder = os.path.join(root, jid)
            if os.path.isdir(folder):
                for dirpath, dirnames, filenames in os.walk(folder, topdown=False):
                    for name in filenames:
                        try:
                            os.remove(os.path.join(dirpath, name))
                        except OSError:
                            pass
                    for name in dirnames:
                        try:
                            os.rmdir(os.path.join(dirpath, name))
                        except OSError:
                            pass
                try:
                    os.rmdir(folder)
                except OSError:
                    pass


def read_request_body(rfile, headers, limit):
    """Read a JSON body sent with Content-Length or chunked transfer encoding."""
    encoding = (headers.get("Transfer-Encoding") or "").lower()
    if "chunked" in encoding:
        data = bytearray()
        while True:
            line = rfile.readline()
            if not line:
                raise ValueError("incomplete chunk")
            size_text = line.split(b";", 1)[0].strip()
            size = int(size_text, 16)
            if size < 0:
                raise ValueError("bad chunk")
            if size == 0:
                while True:
                    trailer = rfile.readline()
                    if trailer in (b"\r\n", b"\n", b""):
                        break
                break
            if len(data) + size > limit:
                raise OverflowError("too large")
            chunk = rfile.read(size)
            if len(chunk) != size:
                raise ValueError("short chunk")
            data.extend(chunk)
            ending = rfile.read(2)
            if ending not in (b"\r\n", b"\n"):
                raise ValueError("bad chunk ending")
        return bytes(data)
    raw_len = headers.get("Content-Length")
    if raw_len is None or str(raw_len).strip() == "":
        raise ValueError("missing length")
    n = int(raw_len)
    if n < 0:
        raise ValueError("bad length")
    if n > limit:
        raise OverflowError("too large")
    data = rfile.read(n)
    if len(data) != n:
        raise ValueError("short body")
    return data


def effort_requested(body):
    """The thinking-effort list. Anything unexpected stays on low."""
    raw = (body.get("effort") if isinstance(body, dict) else None) or "low"
    raw = str(raw).strip().lower()
    return raw if raw in ("low", "medium", "high") else "low"


def recheck_requested(body):
    """The page checkbox. It starts unchecked, so a missing switch means no second look."""
    if not isinstance(body, dict) or "recheck" not in body:
        return False
    flag = body.get("recheck")
    if isinstance(flag, str):
        return flag.strip().lower() not in ("0", "false", "no", "off")
    return bool(flag)


def run_job(job_id, source, key, model, recheck=True, recheck_model=None, effort=None):
    job = JOBS[job_id]
    def say(msg):
        with LOCK: job["steps"].append(msg)
        _save_job(job_id)
    try:
        outdir = os.path.join(OUT_ROOT, job_id)
        stop = job.get("stop")
        res = PL.run(source, outdir=outdir, api_key=key or None, model=model or None, progress=say,
                     download_dir=os.path.join(UPLOADS, job_id), write_csv=SHOW_CSV_DOWNLOAD, recheck=recheck,
                     recheck_model=recheck_model if recheck else None, effort=effort,
                     should_stop=(lambda: bool(stop and stop.is_set())))
        files = {"pdf": res["pdf"]}
        if SHOW_CSV_DOWNLOAD and res.get("csv"): files["csv"] = res["csv"]
        with LOCK:
            job.update(state="done", judged=res["judged"], partial=bool(res.get("partial")), stats=res["stats"], notes=res.get("notes", []), files=files)
        _save_job(job_id)
    except Exception as e:  # show a plain message; never include the key
        if "stopped" in str(e).lower():
            with LOCK: job.update(state="stopped", error="The run was stopped.")
            _save_job(job_id)
            return
        msg = str(e) if isinstance(e, (ValueError, AJ.JudgeError, OSError)) else "Something went wrong while reading this document."
        tb = traceback.format_exc()
        if key:
            msg = msg.replace(key, "[key]")
            tb = tb.replace(key, "[key]")
        # The real exception goes to the terminal (and the Codespace log), even when the page shows a short note.
        sys.stderr.write("Job failed (" + type(e).__name__ + "): " + msg + "\n" + tb)
        sys.stderr.flush()
        with LOCK: job.update(state="error", error=msg)
        _save_job(job_id)
    finally:
        key = None


class Handler(BaseHTTPRequestHandler):
    server_version = "ReasonAnalyzer/1.0"

    def log_message(self, fmt, *args):   # quiet: only the path, never request bodies
        pass

    def _visitor(self):
        if getattr(self, "_vid", None):
            return self._vid, self._vid_fresh
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            bit = part.strip()
            if bit.startswith("ra_vid="):
                val = bit.split("=", 1)[1].strip()
                if re.fullmatch(r"[a-f0-9]{32}", val):
                    self._vid, self._vid_fresh = val, False
                    return self._vid, False
        self._vid, self._vid_fresh = uuid.uuid4().hex, True
        return self._vid, True

    def _owns(self, job):
        visitor, _new = self._visitor()
        return bool(job) and job.get("owner") == visitor

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else (json.dumps(body) if not isinstance(body, str) else body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        visitor, fresh = self._visitor()
        if fresh:
            self.send_header("Set-Cookie", f"ra_vid={visitor}; Path=/; HttpOnly; SameSite=Lax")
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(data)

    def _server_error(self, key=""):
        tb = traceback.format_exc()
        for secret in (key, os.environ.get("XAI_API_KEY") or ""):
            if secret:
                tb = tb.replace(secret, "[key]")
        sys.stderr.write(tb)
        sys.stderr.flush()
        message = "Something went wrong while starting the analysis. Please try again."
        if "PermissionError" in tb or "Read-only file system" in tb or "No writable folder" in tb:
            message = "The report could not be saved on this server. Please try again."
        try:
            self._send(500, {"error": message})
        except Exception:
            pass

    def do_GET(self):
        try:
            self._do_GET()
        except Exception:
            self._server_error()

    def _do_GET(self):
        raw = self.path or ""
        p = raw.split("?", 1)[0]
        query = raw.split("?", 1)[1] if "?" in raw else ""
        download = any(
            (part.split("=", 1)[0] == "download" and part.split("=", 1)[-1] in ("1", "true"))
            for part in query.split("&") if part)
        if p == "/":
            env_key = bool(server_api_key())
            html = PAGE.replace("__MODEL__", PAGE_DEFAULT_MODEL).replace(
                "__KEY_PLACEHOLDER__", "Using XAI_API_KEY from your settings (leave blank)" if env_key else "xai-... (leave blank for the free explicit-reason report)")
            return self._send(200, html, "text/html; charset=utf-8")
        if p.startswith("/status/"):
            job_id = p.split("/")[2] if p.count("/") >= 2 else ""
            job = _load_job(job_id)
            if not self._owns(job): return self._send(404, {"error": "Unknown job."})
            with LOCK:
                out = {k: job.get(k) for k in ("state", "steps", "error", "judged", "partial", "stats", "notes")}
            if job.get("state") == "done":
                jid = p.split("/")[2]
                out["pdf"] = f"/files/{jid}/pdf"
                if "csv" in (job.get("files") or {}): out["csv"] = f"/files/{jid}/csv"
            return self._send(200, out)
        if p.startswith("/files/"):
            parts = p.split("/")
            job = _load_job(parts[2]) if len(parts) == 4 and parts[3] in ("pdf", "csv") else None
            if not self._owns(job): return self._send(404, {"error": "Not found."})
            path = (job or {}).get("files", {}).get(parts[3]) if job else None
            if not path or not os.path.isfile(path): return self._send(404, {"error": "Not found."})
            with open(path, "rb") as f: data = f.read()
            ctype = "application/pdf" if parts[3] == "pdf" else "text/csv; charset=utf-8"
            disp = "attachment" if download else "inline"
            return self._send(200, data, ctype, {"Content-Disposition": f'{disp}; filename="{os.path.basename(path)}"'})
        return self._send(404, {"error": "Not found."})

    def do_POST(self):
        self._req_key = ""
        try:
            self._do_POST()
        except Exception:
            self._server_error(getattr(self, "_req_key", ""))

    def _do_POST(self):
        path = self.path.split("?", 1)[0]
        if path.startswith("/stop/"):
            job_id = path.split("/")[2] if path.count("/") >= 2 else ""
            job = JOBS.get(job_id) if _job_id_ok(job_id) else None
            if not self._owns(job): return self._send(404, {"error": "Unknown job."})
            stop = job.get("stop")
            if stop: stop.set()
            return self._send(200, {"ok": True})
        if path != "/analyze": return self._send(404, {"error": "Not found."})
        try:
            raw = read_request_body(self.rfile, self.headers, int(MAX_UPLOAD * 1.4))
        except OverflowError:
            return self._send(413, {"error": "That file is too large (over 40 MB)."})
        except (ValueError, OSError):
            return self._send(400, {"error": "Could not read the request."})
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._send(400, {"error": "Could not read the request."})
        if not isinstance(body, dict):
            return self._send(400, {"error": "Could not read the request."})
        if body.get("data") is not None and not isinstance(body.get("data"), str):
            return self._send(400, {"error": "Could not read that file."})
        key = (body.get("key") or "").strip() or server_api_key()
        self._req_key = key
        model = (body.get("model") or "").strip()
        recheck = recheck_requested(body)
        effort = effort_requested(body)
        job_id = uuid.uuid4().hex[:12]
        if (body.get("transcript") or "").strip():
            import speech as _speech
            d = os.path.join(UPLOADS, job_id); os.makedirs(d, exist_ok=True)
            source = os.path.join(d, "pasted_transcript.txt")
            pasted = _speech.clean_pasted_transcript(body["transcript"].strip())
            with open(source, "w", encoding="utf-8") as f:
                f.write(pasted)
            yt = (body.get("url") or "").strip()
            keep_url = bool(body.get("keepUrl"))
            if yt and not _speech.youtube_id(yt) and not keep_url:
                return self._send(400, {"error": "The paste box still has text, and the address is a web page. Choose whether to keep the address as the source."})
            if yt and (_speech.youtube_id(yt) or keep_url):
                title = _speech.fetch_youtube_title(yt) if _speech.youtube_id(yt) else ""
                if not title:
                    try:
                        import source_meta as SM
                        title = SM.domain_from_url(yt)
                    except Exception:
                        title = ""
                side = {"url": yt}
                if title:
                    side["title"] = title
                with open(os.path.join(d, "pasted_transcript.source.json"), "w", encoding="utf-8") as f:
                    json.dump(side, f)
        elif body.get("url"):
            source = body["url"].strip()
            if not source.lower().startswith(("http://", "https://")):
                return self._send(400, {"error": "Please paste a full web address that starts with http:// or https://"})
            import speech as _speech
            if _speech.youtube_id(source):
                try:
                    text = _speech.fetch_youtube_text(source)
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                d = os.path.join(UPLOADS, job_id); os.makedirs(d, exist_ok=True)
                source = os.path.join(d, "youtube_transcript.txt")
                with open(source, "w", encoding="utf-8") as f:
                    f.write(text)
                yt = body["url"].strip()
                title = _speech.fetch_youtube_title(yt)
                side = {"url": yt}
                if title:
                    side["title"] = title
                with open(os.path.join(d, "youtube_transcript.source.json"), "w", encoding="utf-8") as f:
                    json.dump(side, f)
        elif body.get("data") and body.get("filename"):
            name = os.path.basename(body["filename"])
            ext = os.path.splitext(name)[1].lower()
            if ext not in (".pdf", ".docx", ".txt", ".md", ".vtt", ".srt"):
                return self._send(400, {"error": "Please choose a .pdf, .docx, .txt, .md, .vtt or .srt file."})
            try:
                data = base64.b64decode(body["data"], validate=True)
            except (binascii.Error, ValueError):
                return self._send(400, {"error": "Could not read that file."})
            if not data:
                return self._send(400, {"error": "That file looks empty. Try choosing it again."})
            if ext == ".pdf" and not data.startswith(b"%PDF"):
                import pdf_extract
                return self._send(400, {"error": pdf_extract.PDF_NOT_PDF})
            d = os.path.join(UPLOADS, job_id); os.makedirs(d, exist_ok=True)
            source = os.path.join(d, PL.safe_stem(name) + ext)
            with open(source, "wb") as f: f.write(data)
        else:
            return self._send(400, {"error": "Please choose a file or paste a web page address."})
        steps = ["Starting AI judging run." if key else "Starting a first-guess run (no API key, nothing is sent to AI)."]
        visitor, _fresh = self._visitor()
        with LOCK:
            _prune_jobs()
            running = sum(1 for job in JOBS.values() if job.get("state") == "running")
            if running >= MAX_RUNNING_JOBS:
                return self._send(429, {"error": "Several reports are already running. Try again in a moment."})
            mine = [job for job in JOBS.values() if job.get("owner") == visitor]
            if any(job.get("state") == "running" for job in mine):
                return self._send(429, {"error": "Your previous report is still running. Wait for it to finish."})
            recent = [job for job in mine if time.time() - job.get("started", 0) < 3600]
            if len(recent) >= MAX_JOBS_PER_VISITOR_HOUR:
                return self._send(429, {"error": "This page has made several reports in the last hour. Try again later."})
            JOBS[job_id] = {"state": "running", "steps": steps, "stop": threading.Event(), "owner": visitor, "started": time.time()}
        _save_job(job_id)
        threading.Thread(target=run_job, args=(job_id, source, key, model, recheck, None, effort), daemon=True).start()
        return self._send(200, {"job": job_id})


def warm_readers():
    """Import the file readers once, off the first request."""
    for name in ("docx", "pymupdf", "bs4", "reportlab"):
        try:
            __import__(name)
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="Reason Analyzer in your browser")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    a = ap.parse_args()
    hosted = bool((os.environ.get("PORT") or "").strip())
    port = a.port or int(os.environ.get("PORT") or 8765)
    host = "0.0.0.0" if hosted else "127.0.0.1"
    os.makedirs(OUT_ROOT, exist_ok=True)
    os.makedirs(UPLOADS, exist_ok=True)
    srv = ThreadingHTTPServer((host, port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"Reason Analyzer is running at {url}  (press Ctrl+C to stop)", flush=True)
    print("Runtime limits: " + runtime_limits(), flush=True)
    threading.Thread(target=warm_readers, daemon=True).start()
    if os.environ.get("CODESPACES") == "true":
        print("If the page doesn't open by itself, click the Ports tab at the bottom, then the globe icon next to port 8765.", flush=True)
    print("AI judging: " + ("on (XAI_API_KEY is set)" if server_api_key() else "add a Grok API key on the page for a judged report"), flush=True)
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
