"""One run of the Reason Analyzer, used by the browser page (app.py) and the command line.

run(): file or web address -> first-guess report -> (with an API key) AI judging -> judged report.
"""
import http.client, ipaddress, json, os, re, ssl, sys, glob, socket, time, threading, urllib.request, urllib.parse, urllib.error, datetime
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import reason_analyzer as RA
import ai_judge as AJ
import review as RV
from report_pdf import QUICK_LOOK_NOTE

ALLOWED_EXT = (".pdf", ".docx", ".txt", ".md", ".vtt", ".srt", ".html", ".htm")
# About 18 sentences a call. Several calls at once. A ~230-claim paper is roughly 14 batches.
JUDGE_BATCH = 18
# First pass and the orphan recheck use separate slots. The recheck used to share the first-pass
# slots, so a long second look held up the last first-pass batches (John, Dec 16, 2026).
JUDGE_WORKERS = 8
RECHECK_WORKERS = 4


def _capped_count(env_name, default, cap):
    raw = (os.environ.get(env_name) or "").strip()
    if not raw:
        return default
    try:
        n = int(raw)
    except ValueError:
        return default
    return max(1, min(n, cap))


def worker_count():
    """How many first-pass batches run at once. JUDGE_WORKERS overrides the default of 8, up to 16."""
    return _capped_count("JUDGE_WORKERS", JUDGE_WORKERS, 16)


def recheck_worker_count():
    """How many orphan rechecks run at once, on their own slots. RECHECK_WORKERS overrides the default of 4."""
    return _capped_count("RECHECK_WORKERS", RECHECK_WORKERS, 8)


class Pace:
    """How many calls may be in flight. A busy API shrinks the number and the call is tried again."""

    def __init__(self, n, label):
        self.limit = max(1, int(n))
        self.label = label
        self.held = 0
        self.cv = threading.Condition()

    def acquire(self):
        with self.cv:
            while self.held >= self.limit:
                self.cv.wait()
            self.held += 1

    def release(self):
        with self.cv:
            self.held = max(0, self.held - 1)
            self.cv.notify_all()

    def shrink(self):
        with self.cv:
            nxt = max(1, self.limit // 2)
            if nxt < self.limit:
                self.limit = nxt
                sys.stderr.write(f"The API was busy. {self.label} will run {self.limit} at a time.\n")
                sys.stderr.flush()
            self.cv.notify_all()
MAX_DOWNLOAD = 40 * 1024 * 1024


def safe_stem(name):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(os.path.basename(name))[0]).strip("._") or "document"
    return s[:60]


_BLOCKED_HOSTS = {"localhost", "metadata", "metadata.google.internal", "instance-data"}


def _public_ip(host, port):
    """Resolve host and return one public address. Every resolved address must be public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ValueError("The page could not be downloaded. Copy the page text and paste it into Or paste text or a transcript.") from None
    if not infos:
        raise ValueError("That web address cannot be opened from here.")
    chosen = None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
                or ip.is_unspecified or ip in ipaddress.ip_network("100.64.0.0/10")):
            raise ValueError("That web address cannot be opened from here.")
        if chosen is None:
            chosen = info[4][0]
    return chosen


def require_public_url(url):
    """Allow only http(s) addresses whose host resolves to a public internet address."""
    raw = (url or "").strip()
    u = urllib.parse.urlparse(raw)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Please paste a full web address that starts with http:// or https://")
    host = u.hostname.strip(".").lower()
    if (host in _BLOCKED_HOSTS or host.endswith(".localhost") or host.endswith(".local")
            or host.endswith(".internal") or host.endswith(".lan")):
        raise ValueError("That web address cannot be opened from here.")
    _public_ip(host, u.port or (443 if u.scheme == "https" else 80))
    return raw


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """Connect to the address that was checked, and keep the original host name."""
    def __init__(self, host, pinned_ip, **kwargs):
        super().__init__(host, **kwargs)
        self._pinned_ip = pinned_ip

    def connect(self):
        self.sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to the checked address, and check the certificate for the original host name."""
    def __init__(self, host, pinned_ip, **kwargs):
        super().__init__(host, **kwargs)
        self._pinned_ip = pinned_ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        context = self._context or ssl.create_default_context()
        hostname = self.host.split(":")[0]
        self.sock = context.wrap_socket(sock, server_hostname=hostname)


def _pin_connect_host(host):
    """host is the connection host, sometimes with a port."""
    parsed = urllib.parse.urlsplit("//" + host)
    name = (parsed.hostname or host).strip(".").lower()
    port = parsed.port or 443
    return _public_ip(name, port)


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        def connect(host, timeout=60):
            return _PinnedHTTPConnection(host, _pin_connect_host(host), timeout=timeout)
        return self.do_open(connect, req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        def connect(host, timeout=60):
            return _PinnedHTTPSConnection(host, _pin_connect_host(host), timeout=timeout)
        return self.do_open(connect, req)


class _PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(url, dest_dir):
    """Download a web page (or a PDF link) into dest_dir and write a small source sidecar with its address.
    Returns the saved file path."""
    url = require_public_url(url)
    u = urllib.parse.urlparse(url)
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; ReasonAnalyzer/1.0; +https://storythinking.org)",
        "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8,*/*;q=0.5"})
    opener = urllib.request.build_opener(_PublicRedirect, _PinnedHTTPHandler, _PinnedHTTPSHandler)
    try:
        with opener.open(req, timeout=60) as resp:
            require_public_url(resp.geturl())
            ctype = (resp.headers.get("Content-Type") or "").lower()
            data = resp.read(MAX_DOWNLOAD + 1)
            final = resp.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429) or e.code >= 500:
            raise ValueError('The site blocked the download. Open the page, copy its text, and paste it into the "Or paste text or a transcript" box above.') from None
        raise ValueError("The page could not be downloaded. Copy the page text and paste it into Or paste text or a transcript.") from None
    except urllib.error.URLError:
        raise ValueError("The page could not be downloaded. Copy the page text and paste it into Or paste text or a transcript.") from None
    if len(data) > MAX_DOWNLOAD:
        raise ValueError("That page is too large to analyze (over 40 MB).")
    path_part = urllib.parse.urlparse(final).path
    base = safe_stem(path_part.rstrip("/").split("/")[-1] or u.netloc)
    if "pdf" in ctype or data[:5] == b"%PDF-":
        ext = ".pdf"
    elif "text/plain" in ctype:
        ext = ".txt"
    else:
        ext = ".html"
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, base + ext)
    with open(path, "wb") as f:
        f.write(data)
    with open(os.path.join(dest_dir, base + ".source.json"), "w", encoding="utf-8") as f:
        json.dump({"url": final}, f)
    return path


def _report_paths(outdir, stem, judged):
    sfx = "_judged" if judged else ""
    pdf_name = f"{stem}_ai_judged_report.pdf" if judged else f"{stem}_explicit_reason_report.pdf"
    return {"pdf": os.path.join(outdir, pdf_name),
            "csv": os.path.join(outdir, f"{stem}{sfx}_sentences.csv"),
            "json": os.path.join(outdir, f"{stem}{sfx}_analysis.json")}


def _recognize_on(flag):
    """Default off. A caller can turn it on, or set RA_RECOGNIZE=1 for a later real-time use."""
    if flag is not None:
        return bool(flag)
    return os.environ.get("RA_RECOGNIZE", "").strip().lower() in ("1", "true", "yes", "on")


def run(source, outdir=None, api_key=None, model=None, batch_size=None, keep_references=False, progress=None,
        transport=None, download_dir=None, write_csv=False, recheck_model=None, recognize=None, recheck=True,
        effort=None, should_stop=None):
    """source: a file path or an http(s) address. Returns a dict with pdf, csv, judged, notes."""
    say = progress or (lambda m: None)
    if source.lower().startswith(("http://", "https://")):
        say("Reading the web page...")
        ddir = download_dir or os.path.join(RA.HERE, "uploads", "web_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        path = fetch_url(source, ddir)
    else:
        path = source
        if os.path.splitext(path)[1].lower() not in ALLOWED_EXT:
            raise ValueError("Please choose a .pdf, .docx, .txt, .md, .vtt or .srt file.")
    stem = safe_stem(path)
    try:
        import source_meta as SM
        side_meta = {}
        SM.attach_source(side_meta, path)
        title = SM.display_title(side_meta, "")
        if title:
            stem = safe_stem(title)
    except Exception:
        pass
    outdir = outdir or os.path.join(RA.DEFAULT_REPORTS, stem)
    judging = bool(api_key)
    AJ.set_stop_check(should_stop)
    if should_stop and should_stop():
        raise AJ.JudgeError("The run was stopped.")
    say("Finding the sentences and the explicit reasons (word rules only)...")
    result, out = RA.analyze(path, outdir, review=True, batch_size=batch_size or (JUDGE_BATCH if judging else 110),
                             keep_references=keep_references, prefilter=True, write_pdf=not judging, stem=stem, quiet=True,
                             write_csv=write_csv, progress=say)
    s = result["stats"]
    say(f"Explicit-reason pass done: {s['totalAssertions']} assertions, {s['supported']} supported.")
    if not judging:
        return {"pdf": out["pdf"], "csv": out.get("csv"), "judged": False, "stats": _stats(result),
                "notes": [QUICK_LOOK_NOTE]}
    return _judge(out["json"], api_key, model, say, transport, write_csv=write_csv,
                  recheck_model=recheck_model, recognize=recognize, recheck=recheck, effort=effort,
                  should_stop=should_stop)


def judge_existing(analysis, api_key, model=None, progress=None, transport=None, write_csv=False,
                   recheck_model=None, recognize=None, recheck=True, effort=None):
    return _judge(analysis, api_key, model, progress or (lambda m: None), transport, write_csv=write_csv,
                  recheck_model=recheck_model, recognize=recognize, recheck=recheck, effort=effort)


def _first_guess_pdf(analysis):
    if analysis.endswith("_analysis.json"):
        return analysis[:-len("_analysis.json")] + "_explicit_reason_report.pdf"
    return os.path.splitext(analysis)[0] + "_explicit_reason_report.pdf"


def _keep_first_guess(analysis, prior, note):
    """Judging did not produce a usable report. Return the first-guess files, not a judged one."""
    sys.stderr.write(note + "\n")
    sys.stderr.flush()
    pdf = _first_guess_pdf(analysis)
    if not os.path.isfile(pdf):
        from report_pdf import build_pdf
        build_pdf(prior, prior.get("sourceName") or os.path.basename(analysis), pdf)
    s = prior["stats"]
    return {"pdf": pdf, "csv": None, "judged": False, "stats": _stats({"stats": s}),
            "notes": [note], "missing": 0, "totalsOk": s.get("checks", {}).get("ok", True)}


def _timed(label, seconds, note=""):
    extra = f" ({note})" if note else ""
    sys.stderr.write(f"{label}: {seconds:.1f}s{extra}\n")
    sys.stderr.flush()


def _store_map(analysis, text, kind, profile_lean="neutral"):
    with open(analysis, encoding="utf-8") as f:
        st = json.load(f)
    st.setdefault("meta", {})["paperMap"] = {"text": text, "kind": kind, "profileLean": profile_lean}
    with open(analysis, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def _load_map(prior):
    saved = (prior.get("meta") or {}).get("paperMap") or {}
    if not isinstance(saved, dict):
        return "", "neutral"
    text = (saved.get("text") or "").strip()
    lean = saved.get("profileLean") if saved.get("profileLean") in ("lower", "upper", "neutral") else "neutral"
    return text, lean


def _normalize_effort(effort):
    raw = (effort if effort is not None else AJ.REASONING_EFFORT or "low")
    raw = str(raw).strip().lower()
    return raw if raw in ("low", "medium", "high") else "low"


def _judge(analysis, api_key, model, say, transport, write_csv=False, recheck_model=None, recognize=None, recheck=True, effort=None, should_stop=None):
    AJ.set_stop_check(should_stop)
    t_all = time.time()
    workers = worker_count()
    recheck_workers = recheck_worker_count()
    effort = _normalize_effort(effort)
    effort_note = {"used": effort}
    AJ.set_busy_hook(say)
    outdir = os.path.dirname(os.path.abspath(analysis))
    rdir = os.path.join(outdir, "review")
    ddir = os.path.join(rdir, "decisions")
    os.makedirs(ddir, exist_ok=True)
    for old in glob.glob(os.path.join(ddir, "batch_*.json")): os.remove(old)
    for name in ("recheck.json", "recognize.json"):
        old = os.path.join(ddir, name)
        if os.path.isfile(old): os.remove(old)
    with open(analysis, encoding="utf-8") as f:
        prior = json.load(f)
    prior_n = prior["stats"]["totalAssertions"]
    known = {r["sid"] for r in prior["records"]}
    batches = sorted(glob.glob(os.path.join(rdir, "batch_*.md")))
    notes = []
    got_decision = False
    n = len(batches)
    recognize_on = _recognize_on(recognize)
    skip, kept = set(), []
    if recognize_on:
        for r in prior["records"]:
            if RV.keeps_keyword_result(r):
                skip.add(r["sid"])
                kept.append(RV.keyword_decision(r))
    if should_stop and should_stop():
        raise AJ.JudgeError("The run was stopped.")
    say("Making a short outline of the document...")
    t_map = time.time()
    paper_map, profile_lean = _load_map(prior)
    kind = "conversation" if (prior.get("meta") or {}).get("isTranscript") else "document"
    if paper_map:
        _timed("Outline", time.time() - t_map, "reused a saved outline")
    else:
        try:
            paper_map, kind, profile_lean = AJ.make_outline(prior, api_key, model, transport, effort=effort, pace=None, effort_note=effort_note)
        except AJ.JudgeError as e:
            if AJ.is_fatal_error(e) or getattr(e, "code", None) == 402 or "out of credit" in str(e).lower():
                raise
            sys.stderr.write("Outline step failed: " + str(e) + "\n")
            sys.stderr.flush()
            paper_map = ""
        _timed("Outline", time.time() - t_map, "" if paper_map else "could not be made")
        if paper_map:
            _store_map(analysis, paper_map, kind, profile_lean)
        else:
            notes.append("A short outline of the document could not be made, so judging used nearby sentences only.")
    judged_extra = {}
    if paper_map:
        judged_extra["mapped"] = True
    elif notes and notes[-1].startswith("A short outline"):
        judged_extra["mapFailed"] = True
    used_model = (model or AJ.DEFAULT_MODEL or "").strip() or AJ.DEFAULT_MODEL
    # The page checkbox defaults to on. Off means one model only, with no second look (John, Dec 16, 2026).
    recheck_on = bool(recheck)
    recheck_name = AJ.choose_recheck_model(used_model, recheck_model) if recheck_on else ""
    sys.stderr.write(f"Judging {n} batches, {workers} at a time, timeout {AJ.REQUEST_TIMEOUT}s, reasoning effort {effort}.\n")
    sys.stderr.write("The page keeps asking for progress, so a long wait here is the Grok call, not the browser.\n")
    if recheck_on:
        slot_word = "slot" if recheck_workers == 1 else "slots"
        sys.stderr.write(f"Orphans are rechecked on their own {recheck_workers} {slot_word} after the code checks.\n")
    else:
        sys.stderr.write("Orphan recheck is off for this run.\n")
    sys.stderr.flush()
    say(f"AI judging: 0 of {n} batches done...")

    def _judge_md(md):
        md = AJ.without_sids(md, skip)
        req, _ctx = AJ.batch_sids(md)
        if not req:
            return [], []
        try:
            return AJ.judge_batch(md, api_key, model, transport, known_sids=known, paper_map=paper_map or None,
                                  effort=effort, pace=first_pace, effort_note=effort_note, profile_lean=profile_lean)
        except AJ.JudgeError as e:
            if not AJ.is_timeout_error(e):
                raise
            sys.stderr.write("A batch took too long. Retrying it as two smaller batches.\n")
            sys.stderr.flush()
            left_md, right_md = AJ.split_batch_md(md)
            if not left_md or not right_md:
                return [], ["timed out"]
            found, problems = [], []
            for part in (left_md, right_md):
                try:
                    dec, left = AJ.judge_batch(part, api_key, model, transport, known_sids=known, paper_map=paper_map or None,
                                          effort=effort, pace=first_pace, effort_note=effort_note, profile_lean=profile_lean)
                    found.extend(dec)
                    problems.extend(left)
                except AJ.JudgeError as e2:
                    if not AJ.is_timeout_error(e2):
                        raise
                    sys.stderr.write("A smaller batch also took too long. Those sentences keep the first guess.\n")
                    sys.stderr.flush()
                    problems.append("timed out")
            return found, problems

    def _one(i, bp):
        t0 = time.time()
        with open(bp, encoding="utf-8") as f:
            md = f.read()
        try:
            dec, left = _judge_md(md)
        except AJ.JudgeError as e:
            if AJ.is_fatal_error(e):
                raise
            sys.stderr.write(f"Batch {i} of {n} failed: {e}\n")
            sys.stderr.flush()
            dec, left = [], [str(e)]
        dt = time.time() - t0
        sys.stderr.write(f"Batch {i} of {n} finished in {dt:.1f}s, {len(dec)} decisions.\n")
        sys.stderr.flush()
        return i, dec, left

    done = 0
    t_pass = time.time()
    first_batch_at = None
    last_batch_at = None
    recheck_accepted = []
    recheck_orphans = 0
    recheck_failed = False
    recheck_started = None
    try:
        first_pace = Pace(workers, "First pass")
        recheck_pace = Pace(recheck_workers, "Orphan recheck")
        with ThreadPoolExecutor(max_workers=workers) as pool, ThreadPoolExecutor(max_workers=recheck_workers if recheck_on else 1) as recheck_pool:
            waiting = iter(enumerate(batches, 1))
            inflight = {}

            def _submit_batch():
                try:
                    i, bp = next(waiting)
                except StopIteration:
                    return False
                inflight[pool.submit(_one, i, bp)] = ("first", i)
                return True

            for _ in range(workers):
                if not _submit_batch():
                    break
            while inflight:
                if should_stop and should_stop():
                    raise AJ.JudgeError("The run was stopped.")
                finished, _pending = wait(set(inflight), return_when=FIRST_COMPLETED)
                for fut in finished:
                    kind, idx = inflight.pop(fut)
                    if kind == "first":
                        i, dec, left = fut.result()
                        now = time.time()
                        if first_batch_at is None:
                            first_batch_at = now
                        last_batch_at = now
                        done += 1
                        say(f"AI judging: {done} of {n} batches done...")
                        if dec:
                            got_decision = True
                        if left:
                            notes.append(f"Batch {i} was only partly read. Sentences without an answer kept the explicit-reason report.")
                        with open(os.path.join(ddir, f"batch_{i:02d}.json"), "w", encoding="utf-8") as f:
                            json.dump(dec, f, ensure_ascii=False, indent=1)
                        orphans = {d["sid"]: d for d in dec if isinstance(d, dict) and (d.get("s") == "O" or str(d.get("c") or "").lower() == "low")}
                        # Recheck waits until the post-judging checks have finished.
                        if False and recheck_on and any(d.get("s") == "O" for d in orphans.values()):
                            if recheck_started is None:
                                recheck_started = now
                                say("Rechecking orphans for nearby support or a pointer in the text...")
                            groups, count = AJ.recheck_groups(prior["records"], orphans)
                            recheck_orphans += count
                            for group in groups:
                                inflight[recheck_pool.submit(AJ._recheck_group, group, paper_map, api_key, recheck_name, transport, known, orphans, effort, recheck_pace, effort_note)] = ("recheck", i)
                        _submit_batch()
                    else:
                        try:
                            recheck_accepted.extend(fut.result())
                        except AJ.JudgeError as e:
                            if AJ.is_fatal_error(e):
                                raise
                            recheck_failed = True
                            sys.stderr.write("Orphan recheck failed: " + str(e) + "\n")
                            sys.stderr.flush()
    except AJ.JudgeError:
        raise
    if first_batch_at:
        _timed("First batch done", first_batch_at - t_pass)
    if last_batch_at:
        _timed("Last first-pass batch done", last_batch_at - t_pass, f"{workers} at a time")
    if kept:
        got_decision = True
        judged_extra["recognizeKept"] = len(kept)
        with open(os.path.join(ddir, "recognize.json"), "w", encoding="utf-8") as f:
            json.dump(kept, f, ensure_ascii=False, indent=1)
    if prior_n > 0 and not got_decision:
        _timed("Recheck done", 0, "not run")
        _timed("Total", time.time() - t_all)
        return _keep_first_guess(analysis, prior, "Grok's answer could not be read, so this is the free explicit-reason report.")
    if not recheck_on:
        judged_extra["recheckSkipped"] = True
        _timed("Recheck done", time.time() - t_pass, "skipped")
    elif recheck_orphans:
        resolved = sum(1 for d in recheck_accepted if d.get("s") == "S")
        if recheck_accepted:
            with open(os.path.join(ddir, "recheck.json"), "w", encoding="utf-8") as f:
                json.dump(recheck_accepted, f, ensure_ascii=False, indent=1)
        if recheck_failed and not recheck_accepted:
            judged_extra["recheckFailed"] = True
            judged_extra["recheckModel"] = recheck_name
            judged_extra["recheckSent"] = recheck_orphans
            notes.append("Orphan recheck did not finish, so the first-pass orphans were kept.")
            _timed("Recheck done", time.time() - t_pass, f"did not finish, {recheck_workers} at a time")
        else:
            if recheck_failed:
                notes.append("Some orphan rechecks did not finish, so those sentences kept the first pass.")
            judged_extra["recheckModel"] = recheck_name
            judged_extra["recheckSent"] = recheck_orphans
            judged_extra["recheckResolved"] = resolved
            _timed("Recheck done", time.time() - t_pass, f"{resolved} of {recheck_orphans} found support, {recheck_workers} at a time")
    else:
        _timed("Recheck done", time.time() - t_pass, f"not needed, {recheck_workers} at a time")
    _timed("Total", time.time() - t_all)
    judged_extra["effort"] = effort_note["used"]
    say("Recounting everything and building the judged report...")
    ppath = os.path.join(rdir, "profile.json")
    if os.path.isfile(ppath): os.remove(ppath)
    result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv,
                                  model=used_model, judged_extra=judged_extra)
    if prior_n > 0 and result["stats"]["totalAssertions"] == 0:
        return _keep_first_guess(analysis, prior, "Grok's answer removed every claim, so this is the free explicit-reason report instead.")
    if recheck_on:
        orphans = {r["sid"]: {"sid": r["sid"], "s": "O"} for r in result["records"] if r.get("status") == "orphan"}
        recheck_orphans = len(orphans)
        if orphans:
            say("Rechecking orphans for nearby support or a pointer in the text...")
            try:
                recheck_accepted, _n = AJ.recheck_orphans(result["records"], orphans, paper_map, api_key, recheck_name, transport, known, recheck_workers)
            except AJ.JudgeError:
                recheck_failed = True
                recheck_accepted = []
                judged_extra["recheckFailed"] = True
                notes.append("Orphan recheck did not finish, so the first-pass orphans were kept.")
            if recheck_accepted:
                with open(os.path.join(ddir, "recheck.json"), "w", encoding="utf-8") as f:
                    json.dump(recheck_accepted, f, ensure_ascii=False, indent=1)
            judged_extra["recheckModel"] = recheck_name
            judged_extra["recheckSent"] = recheck_orphans
            judged_extra["recheckSids"] = list(orphans)
            result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv,
                                          model=used_model, judged_extra=judged_extra)
    say("Writing the report summary...")
    try:
        prof = AJ.judge_summary(result, api_key, model, transport, effort=effort_note["used"], pace=first_pace, effort_note=effort_note)
    except AJ.JudgeError as e:
        prof = None
        sys.stderr.write("Grok summary step failed: " + str(e) + "\n")
        sys.stderr.flush()
        notes.append("The summary step did not finish, so the report uses the standard summary.")
    if prof:
        with open(ppath, "w", encoding="utf-8") as f: json.dump(prof, f, ensure_ascii=False, indent=1)
        judged_extra["effort"] = effort_note["used"]
        result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv,
                                      model=used_model, judged_extra=judged_extra)
        if prior_n > 0 and result["stats"]["totalAssertions"] == 0:
            return _keep_first_guess(analysis, prior, "Grok's answer removed every claim, so this is the free explicit-reason report instead.")
    if judged_extra.get("recheckSent"):
        result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv,
                                      model=used_model, judged_extra=judged_extra)
        rescued = 0
        sent = {r["sid"] for r in result["records"] if r.get("status") == "orphan"}
        # Count from the rechecked set stored before the second merge.
        sent = set(judged_extra.get("recheckSids") or sent)
        for row in result["records"]:
            if row.get("sid") in sent and row.get("status") == "argument":
                rescued += 1
        judged_extra["recheckResolved"] = rescued
        result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv,
                                      model=used_model, judged_extra=judged_extra)
    partial = bool(info["missing"])
    if partial:
        notes.append(f"{info['decided']} of {info['judgeable']} sentences were judged. {len(info['missing'])} kept the explicit-reason report.")
    try:
        if transport is None:
            AJ.fill_missing_whys(result["records"], api_key, used_model, transport)
        if out.get("pdf"):
            from report_pdf import build_pdf
            build_pdf(result, result.get("meta", {}).get("docTitle") or "", out["pdf"])
    except Exception:
        pass
    ok = result["stats"]["checks"]["ok"]
    say("Done." + ("" if ok else " Warning: the totals did not add up."))
    return {"pdf": out["pdf"], "csv": out.get("csv"), "judged": True, "partial": partial, "stats": _stats(result),
            "notes": notes, "missing": len(info["missing"]), "totalsOk": ok}


def _stats(result):
    s = result["stats"]
    return {"assertions": s["totalAssertions"], "supported": s["supported"], "supportedPct": s["supportedPct"],
            "orphaned": s["orphaned"], "orphanedPct": s["orphanedPct"], "totalsOk": s["checks"]["ok"],
            "types": [{"type": t["type"], "count": t["count"]} for t in s["byType"]]}
