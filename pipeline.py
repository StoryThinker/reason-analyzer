"""One run of the Reason Analyzer, used by the browser page (app.py) and the command line.

run(): file or web address -> first-guess report -> (with an API key) AI judging -> judged report.
"""
import json, os, re, sys, glob, time, urllib.request, urllib.parse, datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import reason_analyzer as RA
import ai_judge as AJ
from report_pdf import QUICK_LOOK_NOTE

ALLOWED_EXT = (".pdf", ".docx", ".txt", ".md", ".vtt", ".srt", ".html", ".htm")
# About 18 sentences a call, four calls at once. A ~230-claim paper is roughly 14 batches.
JUDGE_BATCH = 18
JUDGE_WORKERS = 4
MAX_DOWNLOAD = 40 * 1024 * 1024


def safe_stem(name):
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(os.path.basename(name))[0]).strip("._") or "document"
    return s[:60]


def fetch_url(url, dest_dir):
    """Download a web page (or a PDF link) into dest_dir and write a small source sidecar with its address.
    Returns the saved file path."""
    u = urllib.parse.urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.netloc:
        raise ValueError("Please paste a full web address that starts with http:// or https://")
    req = urllib.request.Request(url.strip(), headers={
        "User-Agent": "Mozilla/5.0 (compatible; ReasonAnalyzer/1.0; +https://storythinking.org)",
        "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8,*/*;q=0.5"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        data = resp.read(MAX_DOWNLOAD + 1)
        final = resp.geturl()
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


def run(source, outdir=None, api_key=None, model=None, batch_size=None, keep_references=False, progress=None,
        transport=None, download_dir=None, write_csv=False):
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
    outdir = outdir or os.path.join(RA.DEFAULT_REPORTS, stem)
    judging = bool(api_key)
    say("Finding the sentences and the explicit reasons (word rules only)...")
    result, out = RA.analyze(path, outdir, review=True, batch_size=batch_size or (JUDGE_BATCH if judging else 110),
                             keep_references=keep_references, prefilter=True, write_pdf=True, stem=stem, quiet=True,
                             write_csv=write_csv)
    s = result["stats"]
    say(f"Explicit-reason pass done: {s['totalAssertions']} assertions, {s['supported']} supported.")
    if not judging:
        return {"pdf": out["pdf"], "csv": out.get("csv"), "judged": False, "stats": _stats(result),
                "notes": [QUICK_LOOK_NOTE]}
    return _judge(out["json"], api_key, model, say, transport, write_csv=write_csv)


def judge_existing(analysis, api_key, model=None, progress=None, transport=None, write_csv=False):
    return _judge(analysis, api_key, model, progress or (lambda m: None), transport, write_csv=write_csv)


def _first_guess_pdf(analysis):
    if analysis.endswith("_analysis.json"):
        return analysis[:-len("_analysis.json")] + "_explicit_reason_report.pdf"
    return os.path.splitext(analysis)[0] + "_explicit_reason_report.pdf"


def _keep_first_guess(analysis, prior, note):
    """Judging did not produce a usable report. Return the first-guess files, not a judged one."""
    sys.stderr.write(note + "\n")
    sys.stderr.flush()
    s = prior["stats"]
    return {"pdf": _first_guess_pdf(analysis), "csv": None, "judged": False, "stats": _stats({"stats": s}),
            "notes": [note], "missing": 0, "totalsOk": s.get("checks", {}).get("ok", True)}


def _judge(analysis, api_key, model, say, transport, write_csv=False):
    outdir = os.path.dirname(os.path.abspath(analysis))
    rdir = os.path.join(outdir, "review")
    ddir = os.path.join(rdir, "decisions")
    os.makedirs(ddir, exist_ok=True)
    for old in glob.glob(os.path.join(ddir, "batch_*.json")): os.remove(old)
    with open(analysis, encoding="utf-8") as f:
        prior = json.load(f)
    prior_n = prior["stats"]["totalAssertions"]
    known = {r["sid"] for r in prior["records"]}
    batches = sorted(glob.glob(os.path.join(rdir, "batch_*.md")))
    notes = []
    got_decision = False
    n = len(batches)
    sys.stderr.write(f"Judging {n} batches, {JUDGE_WORKERS} at a time, timeout {AJ.REQUEST_TIMEOUT}s, reasoning effort {AJ.REASONING_EFFORT}.\n")
    sys.stderr.write("The page keeps asking for progress, so a long wait here is the Grok call, not the browser.\n")
    sys.stderr.flush()
    say(f"AI judging: 0 of {n} batches done...")

    def _judge_md(md):
        try:
            return AJ.judge_batch(md, api_key, model, transport, known_sids=known)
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
                    dec, left = AJ.judge_batch(part, api_key, model, transport, known_sids=known)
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
    try:
        with ThreadPoolExecutor(max_workers=JUDGE_WORKERS) as pool:
            futs = [pool.submit(_one, i, bp) for i, bp in enumerate(batches, 1)]
            for fut in as_completed(futs):
                i, dec, left = fut.result()
                done += 1
                say(f"AI judging: {done} of {n} batches done...")
                if dec:
                    got_decision = True
                if left:
                    notes.append(f"Batch {i} was only partly read. Sentences without an answer kept the explicit-reason report.")
                with open(os.path.join(ddir, f"batch_{i:02d}.json"), "w", encoding="utf-8") as f:
                    json.dump(dec, f, ensure_ascii=False, indent=1)
    except AJ.JudgeError:
        raise
    if prior_n > 0 and not got_decision:
        return _keep_first_guess(analysis, prior, "Grok's answer could not be read, so this is the free explicit-reason report.")
    say("Recounting everything and building the judged report...")
    ppath = os.path.join(rdir, "profile.json")
    if os.path.isfile(ppath): os.remove(ppath)
    used_model = (model or AJ.DEFAULT_MODEL or "").strip() or AJ.DEFAULT_MODEL
    result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv, model=used_model)
    if prior_n > 0 and result["stats"]["totalAssertions"] == 0:
        return _keep_first_guess(analysis, prior, "Grok's answer removed every claim, so this is the free explicit-reason report instead.")
    say("Writing the report summary...")
    try:
        prof = AJ.judge_summary(result, api_key, model, transport)
    except AJ.JudgeError as e:
        prof = None
        sys.stderr.write("Grok summary step failed: " + str(e) + "\n")
        sys.stderr.flush()
        notes.append("The summary step did not finish, so the report uses the standard summary.")
    if prof:
        with open(ppath, "w", encoding="utf-8") as f: json.dump(prof, f, ensure_ascii=False, indent=1)
        result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv, model=used_model)
        if prior_n > 0 and result["stats"]["totalAssertions"] == 0:
            return _keep_first_guess(analysis, prior, "Grok's answer removed every claim, so this is the free explicit-reason report instead.")
    partial = bool(info["missing"])
    if partial:
        notes.append(f"{info['decided']} of {info['judgeable']} sentences were judged. {len(info['missing'])} kept the explicit-reason report.")
    ok = result["stats"]["checks"]["ok"]
    say("Done." + ("" if ok else " Warning: the totals did not add up."))
    return {"pdf": out["pdf"], "csv": out.get("csv"), "judged": True, "partial": partial, "stats": _stats(result),
            "notes": notes, "missing": len(info["missing"]), "totalsOk": ok}


def _stats(result):
    s = result["stats"]
    return {"assertions": s["totalAssertions"], "supported": s["supported"], "supportedPct": s["supportedPct"],
            "orphaned": s["orphaned"], "orphanedPct": s["orphanedPct"], "totalsOk": s["checks"]["ok"],
            "types": [{"type": t["type"], "count": t["count"]} for t in s["byType"]]}
