"""One run of the Reason Analyzer, used by the browser page (app.py) and the command line.

run(): file or web address -> first-guess report -> (with an API key) AI judging -> judged report.
"""
import json, os, re, glob, urllib.request, urllib.parse, datetime
import reason_analyzer as RA
import ai_judge as AJ

ALLOWED_EXT = (".pdf", ".docx", ".txt", ".md", ".vtt", ".srt", ".html", ".htm")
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
    return {"pdf": os.path.join(outdir, f"{stem}{sfx}_reason_report.pdf"),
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
    say("Finding the sentences and making a first guess...")
    result, out = RA.analyze(path, outdir, review=True, batch_size=batch_size or (60 if judging else 110),
                             keep_references=keep_references, prefilter=True, write_pdf=True, stem=stem, quiet=True,
                             write_csv=write_csv)
    s = result["stats"]
    say(f"First guess done: {s['totalAssertions']} assertions, {s['supported']} supported.")
    if not judging:
        return {"pdf": out["pdf"], "csv": out.get("csv"), "judged": False, "stats": _stats(result),
                "notes": ["This is a free quick look. It uses word rules only, so the Orphaned and Unclassified numbers run high. Adding a Grok key lets AI judge each sentence and usually lowers them a lot."]}
    return _judge(out["json"], api_key, model, say, transport, write_csv=write_csv)


def judge_existing(analysis, api_key, model=None, progress=None, transport=None, write_csv=False):
    return _judge(analysis, api_key, model, progress or (lambda m: None), transport, write_csv=write_csv)


def _judge(analysis, api_key, model, say, transport, write_csv=False):
    outdir = os.path.dirname(os.path.abspath(analysis))
    rdir = os.path.join(outdir, "review")
    ddir = os.path.join(rdir, "decisions")
    os.makedirs(ddir, exist_ok=True)
    for old in glob.glob(os.path.join(ddir, "batch_*.json")): os.remove(old)
    with open(analysis, encoding="utf-8") as f:
        known = {r["sid"] for r in json.load(f)["records"]}
    batches = sorted(glob.glob(os.path.join(rdir, "batch_*.md")))
    notes = []
    for i, bp in enumerate(batches, 1):
        say(f"AI judging: batch {i} of {len(batches)} (this can take a few minutes)...")
        with open(bp, encoding="utf-8") as f: md = f.read()
        dec, left = AJ.judge_batch(md, api_key, model, transport, known_sids=known)
        if left:
            notes.append(f"Batch {i}: {len(left)} problem(s) were left after one retry; sentences without a valid decision keep the first guess.")
        with open(os.path.join(ddir, os.path.basename(bp).replace(".md", ".json")), "w", encoding="utf-8") as f:
            json.dump(dec, f, ensure_ascii=False, indent=1)
    say("Recounting everything and building the judged report...")
    ppath = os.path.join(rdir, "profile.json")
    if os.path.isfile(ppath): os.remove(ppath)
    result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv)
    say("Writing the report summary...")
    try:
        prof = AJ.judge_summary(result, api_key, model, transport)
    except AJ.JudgeError as e:
        prof = None; notes.append(f"The summary step did not finish ({e}); the report uses the standard summary.")
    if prof:
        with open(ppath, "w", encoding="utf-8") as f: json.dump(prof, f, ensure_ascii=False, indent=1)
        result, out, info = RA.merge(analysis, [ddir], reviewer="AI judging", quiet=True, write_csv=write_csv)
    if info["missing"]:
        notes.append(f"{len(info['missing'])} of {info['judgeable']} sentences had no AI decision and kept the first guess.")
    ok = result["stats"]["checks"]["ok"]
    say("Done." + ("" if ok else " Warning: the totals did not add up."))
    return {"pdf": out["pdf"], "csv": out.get("csv"), "judged": True, "stats": _stats(result), "notes": notes,
            "missing": len(info["missing"]), "totalsOk": ok}


def _stats(result):
    s = result["stats"]
    return {"assertions": s["totalAssertions"], "supported": s["supported"], "supportedPct": s["supportedPct"],
            "orphaned": s["orphaned"], "orphanedPct": s["orphanedPct"], "totalsOk": s["checks"]["ok"],
            "types": [{"type": t["type"], "count": t["count"]} for t in s["byType"]]}
