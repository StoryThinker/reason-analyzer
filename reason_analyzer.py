#!/usr/bin/env python3
"""Reason Analyzer (Center for Story Thinking - storythinking.org)

Command line use (the browser page in app.py does the same steps for you):

  python3 reason_analyzer.py FILE_OR_URL [--judge]
      Reads .pdf .docx .txt .md .vtt .srt .html, or a web page address, finds the sentences and makes a
      an explicit-reason label for each (bridge words + keyword hints). Writes, in reports/<name>/:
        <name>_explicit_reason_report.pdf / _analysis.json   (explicit-reason report, no AI)
        <name>_sentences.csv only with --csv (a sentence-by-sentence spreadsheet)
        review/batch_XX.md   the sentences in context, ready for judging
      With --judge (needs a Grok API key in XAI_API_KEY) the AI judging step reads every batch against
      REVIEW_GUIDE.md and writes <name>_ai_judged_report.pdf etc.

  python3 reason_analyzer.py judge reports/<name>/<name>_analysis.json
      Runs AI judging on an earlier first-guess run.

  python3 reason_analyzer.py merge reports/<name>/<name>_analysis.json reports/<name>/review/decisions
      Applies decisions written by hand (REVIEW_GUIDE.md, section 5), recounts everything and writes the
      judged report.
"""
import argparse, csv, json, os, sys, time, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyzer_core as A
from report_pdf import build_pdf
import review as R
import reasoning_profile as PF

DEFAULT_REPORTS = os.path.join(HERE, "reports")

def stem_of(path):
    return os.path.splitext(os.path.basename(path))[0]

def write_outputs(result, src_name, outdir, stem, review=False, batch_size=110, write_pdf=True, write_csv=False):
    os.makedirs(outdir, exist_ok=True)
    pdf_stem = stem[:-len("_judged")] if stem.endswith("_judged") else stem
    pdf_name = f"{pdf_stem}_ai_judged_report.pdf" if stem.endswith("_judged") else f"{pdf_stem}_explicit_reason_report.pdf"
    pdf = os.path.join(outdir, pdf_name)
    csvp = os.path.join(outdir, f"{stem}_sentences.csv")
    js = os.path.join(outdir, f"{stem}_analysis.json")
    pages = build_pdf(result, src_name, pdf) if write_pdf else 0
    if write_csv:
        with open(csvp, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["sid", "speaker", "location", "status", "type", "keyword", "label", "bridge", "explicit", "confidence",
                        "check", "assertion", "reason", "why", "context", "note_or_skip", "sentence", "tie_broken", "alt_type"])
            for r in result["records"]:
                w.writerow([r["sid"], r["speaker"], r["location"], r["status"], r.get("type", ""), r.get("keyword", ""), r.get("label", ""),
                            r.get("bridge", ""), {True: "yes", False: "no"}.get(r.get("explicit"), ""), r.get("confidence", ""),
                            r.get("review", ""), r.get("assertion", ""), r.get("reason", ""), r.get("explanation", ""), r.get("context", ""),
                            r.get("note") or r.get("skipReason") or (f"reason for #{r['reasonOf']}" if r.get("reasonOf") else ""), r["text"],
                            "yes" if r.get("tieBreak") else "", r.get("tieAlt", "")])
    slim = {k: v for k, v in result.items() if k != "stats"}
    slim["stats"] = {k: v for k, v in result["stats"].items() if k != "byType"}
    slim["stats"]["byType"] = [{k: v for k, v in t.items() if k != "items"} for t in result["stats"]["byType"]]
    slim["sourceName"] = src_name
    with open(js, "w", encoding="utf-8") as f: json.dump(slim, f, ensure_ascii=False, indent=1)
    out = {"pdf": pdf if write_pdf else None, "csv": csvp if write_csv else None, "json": js, "pages": pages}
    if review:
        out["review"] = R.write_batches(result, outdir, stem, batch_size)
    return out

def _step(progress, label, started=None):
    if not progress:
        return
    if started is None:
        progress(label)
    else:
        progress(f"{label} ({time.time() - started:.1f}s)")


def analyze(file, outdir=None, review=True, batch_size=110, keep_references=False, prefilter=False, write_pdf=True,
            src_name=None, stem=None, quiet=False, write_csv=False, progress=None):
    """First-guess pass. Returns (result, out)."""
    t0 = time.time()
    _step(progress, "Reading the file...")
    t_read = time.time()
    result = A.analyze_file(file, stop_at_references=not keep_references, progress=progress, read_started=t_read)
    stem = stem or stem_of(file)
    outdir = outdir or os.path.join(DEFAULT_REPORTS, stem)
    if prefilter:
        import prefilter as P
        removed = P.apply_prefilter(result)
        if removed:
            result["stats"] = A.finish(result["records"], result["meta"], result["textStats"], result.get("notes", []))["stats"]
        os.makedirs(os.path.join(outdir, "review"), exist_ok=True)
        with open(os.path.join(outdir, "review", "prefilter_audit.json"), "w", encoding="utf-8") as f:
            json.dump({"removed": len(removed), "items": removed}, f, ensure_ascii=False, indent=1)
        if removed:
            by_rule = {}
            for x in removed: by_rule[x["rule"]] = by_rule.get(x["rule"], 0) + 1
            note = ("A conservative pre-filter marked " + str(len(removed))
                    + " obvious non-assertions before judging ("
                    + ", ".join(f"{n} {k}" for k, n in sorted(by_rule.items()))
                    + ").")
            result.setdefault("notes", []).append(note)
            if not quiet: print(f"  Pre-filter: {len(removed)} sentences removed from judging: {by_rule}")
    result["profile"] = PF.build(result, None)
    result["summary"] = PF.build_overall(result, None)
    t1 = time.time()
    try:
        import ai_judge as AJ
        if AJ._stopped():
            raise AJ.JudgeError("The run was stopped.")
    except ImportError:
        pass
    _step(progress, "Writing the report...")
    t_write = time.time()
    out = write_outputs(result, src_name or os.path.basename(file), outdir, stem, review, batch_size, write_pdf=write_pdf,
                             write_csv=write_csv)
    _step(progress, "Writing the report...", t_write)
    t2 = time.time()
    if not quiet: summarize(result, out, t1 - t0, t2 - t1)
    return result, out

def merge(analysis, decisions, outdir=None, reviewer="the reviewer", quiet=False, write_csv=False, model=None, judged_extra=None):
    """Apply judged decisions to a first-pass analysis.json and write the judged report. Returns (result, out, info)."""
    with open(analysis, encoding="utf-8") as f: st = json.load(f)
    if st["meta"].get("judged"):
        raise SystemExit("This analysis file is already judged. Merge into the first-pass <name>_analysis.json instead.")
    dec, files = R.load_decisions(decisions)
    recs = A.upgrade_legacy_types(st["records"])
    info = R.apply_decisions(recs, dec, references=(st.get("meta") or {}).get("references"))
    meta = st["meta"]
    judged = {"decided": info["decided"], "judgeable": info["judgeable"], "missing": len(info["missing"]),
              "files": len(files), "date": datetime.datetime.now().strftime("%B %d, %Y"), "reviewer": reviewer}
    if model:
        judged["model"] = model
    for k, v in (judged_extra or {}).items():
        if v is not None and v != "":
            judged[k] = v
    meta["judged"] = judged
    result = A.finish(recs, meta, st["textStats"], st.get("notes", []))
    prev, ppath = PF.load_review(analysis)
    result["profile"] = PF.build(result, prev)
    result["summary"] = PF.build_overall(result, prev)
    base = os.path.basename(analysis).replace("_analysis.json", "")
    outdir = outdir or os.path.dirname(os.path.abspath(analysis))
    out = write_outputs(result, st.get("sourceName", base), outdir, base + "_judged", write_csv=write_csv)
    info["parts"] = R.parts_check(recs)
    if not quiet:
        if ppath: print(f"  Report summary signals from {ppath}")
        print(f"Merged {info['decided']} decisions from {len(files)} file(s); {len(info['missing'])} of {info['judgeable']} sentences had no decision (kept first guess).")
        if info["missing"]: print("  Missing sids:", info["missing"][:60], "..." if len(info["missing"]) > 60 else "")
        for p in info["problems"][:20]: print("  Problem:", p)
        if info["parts"]: print(f"  Parts check: {len(info['parts'])} ASSERTION(s) still hold their bridge word; give \"a\" = the claim only (REVIEW_GUIDE.md): sids {info['parts'][:30]}")
        summarize(result, out, 0, 0)
    return result, out, info

def summarize(result, out, t_an, t_pdf):
    s, m = result["stats"], result["meta"]
    print(f"Reason Analyzer - {m.get('fileName', '')}")
    print(f"  Content: {A.content_line(m)}" + (f" ({', '.join(m['speakers'])})" if m["isTranscript"] else ""))
    print(f"  Words analyzed: {m['words']:,}  Sentences: {m['sentences']:,}  Avg {m['avgWordsPerSentence'] or 0} words")
    print(f"  Assertions: {s['totalAssertions']}  Supported: {s['supported']} ({s['supportedPct']}%)  Orphaned: {s['orphaned']} ({s['orphanedPct']}%)")
    print("  Types: " + ", ".join(f"{t['type']} {t['count']}" for t in s["byType"]))
    if m["isTranscript"]:
        for sp in s["speakers"]:
            print(f"    {sp['speaker']}: {sp['assertions']} assertions, {sp['supported']} supported, {sp['orphaned']} orphaned")
    print(f"  Totals add up: {'yes' if s['checks']['ok'] else 'NO'}  {s['checks']}")
    for n in result.get("notes") or []: print("  Note:", n)
    if t_an or t_pdf: print(f"  Time: analysis {t_an:.2f}s, report {t_pdf:.2f}s")
    if out.get("pdf"): print(f"  PDF ({out['pages']} pages): {out['pdf']}")
    print((f"  CSV: {out['csv']}\n" if out.get("csv") else "") + f"  JSON: {out['json']}")
    if out.get("review"):
        rv = out["review"]
        print(f"  Review: {rv['judgeable']} sentences to judge in {len(rv['batches'])} batch(es): {rv['dir']}/batch_XX.md")

def main():
    argv = sys.argv[1:]
    if argv and argv[0] not in ("analyze", "merge", "judge", "-h", "--help"): argv = ["analyze"] + argv
    p = argparse.ArgumentParser(description="Reason Analyzer - Center for Story Thinking (storythinking.org)")
    sub = p.add_subparsers(dest="cmd", required=True)
    pa = sub.add_parser("analyze", help="first-guess pass (add --judge for AI judging)")
    pa.add_argument("file", help="a file (.pdf .docx .txt .md .vtt .srt .html) or a web page address (https://...)")
    pa.add_argument("-o", "--out", help="output folder (default: reports/<name> next to this script)")
    pa.add_argument("--judge", action="store_true", help="run AI judging with Grok (needs XAI_API_KEY)")
    pa.add_argument("--model", default=None, help="Grok model for judging (default: XAI_MODEL or grok-4.7)")
    pa.add_argument("--recheck-model", default=None, help="Grok model that rechecks orphans (default: grok-4.7)")
    pa.add_argument("--recognize", action="store_true", help="keep clear bridge-word and citation sentences on the explicit-reason result (off by default)")
    pa.add_argument("--no-review", action="store_true", help="first pass only; do not write review batches")
    pa.add_argument("--batch-size", type=int, default=None, help="about how many sentences per review batch (default 110, or 18 with --judge)")
    pa.add_argument("--keep-references", action="store_true", help="do not stop at a References heading")
    pa.add_argument("--prefilter", action="store_true", help="mark obvious non-assertions before judging (on by default with --judge)")
    pa.add_argument("--no-pdf", action="store_true", help="skip the first-pass PDF")
    pa.add_argument("--csv", action="store_true", help="also write a sentence-by-sentence spreadsheet (_sentences.csv)")
    pj = sub.add_parser("judge", help="AI judging for an earlier first-guess run")
    pj.add_argument("analysis", help="reports/<name>/<name>_analysis.json (the first-pass file)")
    pj.add_argument("--model", default=None)
    pj.add_argument("--recheck-model", default=None, help="Grok model that rechecks orphans (default: grok-4.7)")
    pj.add_argument("--recognize", action="store_true", help="keep clear bridge-word and citation sentences on the explicit-reason result (off by default)")
    pj.add_argument("--csv", action="store_true", help="also write a sentence-by-sentence spreadsheet (_judged_sentences.csv)")
    pm = sub.add_parser("merge", help="apply decision files written by hand")
    pm.add_argument("analysis"); pm.add_argument("decisions", nargs="+", help="decision .json files or a folder of them")
    pm.add_argument("-o", "--out"); pm.add_argument("--reviewer", default="the reviewer")
    pm.add_argument("--csv", action="store_true", help="also write a sentence-by-sentence spreadsheet (_judged_sentences.csv)")
    a = p.parse_args(argv)
    import pipeline as PL
    if a.cmd == "analyze":
        if a.judge and not os.environ.get("XAI_API_KEY"):
            sys.exit("AI judging needs a Grok API key. Set it first, for example:  export XAI_API_KEY=your-key")
        if a.file.lower().startswith(("http://", "https://")) or a.judge:
            res = PL.run(a.file, outdir=a.out, api_key=os.environ.get("XAI_API_KEY") if a.judge else None,
                         model=a.model, batch_size=a.batch_size, keep_references=a.keep_references,
                         progress=lambda msg: print("  " + msg), write_csv=a.csv,
                         recheck_model=a.recheck_model, recognize=True if a.recognize else None)
            print(f"Done. Report: {res['pdf']}" + (f"\n  CSV: {res['csv']}" if res.get("csv") else ""))
            return
        analyze(a.file, a.out, not a.no_review, a.batch_size or 110, a.keep_references, a.prefilter, not a.no_pdf,
                write_csv=a.csv)
    elif a.cmd == "judge":
        key = os.environ.get("XAI_API_KEY")
        if not key: sys.exit("AI judging needs a Grok API key. Set it first, for example:  export XAI_API_KEY=your-key")
        res = PL.judge_existing(a.analysis, api_key=key, model=a.model, progress=lambda msg: print("  " + msg), write_csv=a.csv,
                                recheck_model=a.recheck_model, recognize=True if a.recognize else None)
        print(f"Done. Report: {res['pdf']}" + (f"\n  CSV: {res['csv']}" if res.get("csv") else ""))
    else:
        merge(a.analysis, a.decisions, a.out, a.reviewer, write_csv=a.csv)

if __name__ == "__main__":
    try:
        main()
    except ValueError as e:
        import pdf_extract
        if isinstance(e, pdf_extract.PdfReadError):
            sys.exit(str(e))
        raise
