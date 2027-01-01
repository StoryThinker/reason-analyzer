"""Source identification for Reason Analyzer reports.

A small sidecar next to an input file, named <stem>.source.json, holds the
title, authors, date or version, and a canonical link. Future analyze/merge
runs pick this up automatically. Schema (all fields optional except that a
sidecar should have at least a title or a url):

{
  "title": "Article or paper title, as shown on the source",
  "authors": "Names as they should appear, already punctuated",
  "date": "Visible date or a short venue/date line, e.g. 'September 16, 2026'",
  "version": "Exact version label if not already in date, e.g. 'arXiv:2506.06941v1'",
  "url": "https://...",
  "label": "Short CONTENT-line venue for documents, e.g. 'arXiv' or 'IJCAI-20'",
  "domain": "bcg.com"   // optional; derived from the URL when omitted
}
"""
from __future__ import annotations

import json, os, re
from urllib.parse import urlparse

INPUTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inputs")

FILENAME_RE = re.compile(r"\.(pdf|html?|docx?|txt|md|vtt|srt)$", re.I)


def looks_like_filename(s):
    t = (s or "").strip()
    if not t:
        return True
    if "/" in t or "\\" in t:
        return True
    return bool(FILENAME_RE.search(t))


def domain_from_url(url):
    if not url:
        return ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def version_line(src):
    """Date and/or exact version, as one short phrase for the About line."""
    date = (src.get("date") or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$", date)
    if m and 1 <= int(m.group(2)) <= 12:
        months = "January February March April May June July August September October November December".split()
        date = f"{months[int(m.group(2)) - 1]} {int(m.group(3))}, {m.group(1)}"
    ver = (src.get("version") or "").strip()
    if date and ver:
        if ver.lower() in date.lower() or date.lower() in ver.lower():
            return date if len(date) >= len(ver) else ver
        return f"{date}  ·  {ver}"
    return date or ver


def _read_sidecar(path):
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    src = {k: (data.get(k) or "").strip() if isinstance(data.get(k), str) else data.get(k)
           for k in ("title", "authors", "date", "version", "url", "label", "domain")}
    if not any(src.get(k) for k in ("title", "url", "authors", "version", "date")):
        return None
    src = {k: v for k, v in src.items() if v}
    if src.get("url") and not src.get("domain"):
        d = domain_from_url(src["url"])
        if d:
            src["domain"] = d
    src["sidecar"] = path
    return src


def sidecar_candidates(input_path=None, meta=None, extra_dirs=None):
    """Possible <stem>.source.json locations, first match wins."""
    names, dirs = [], []
    def add_dir(p):
        p = os.path.abspath(p) if p else ""
        if p and os.path.isdir(p) and p not in dirs:
            dirs.append(p)

    if input_path:
        path = os.path.abspath(input_path)
        if os.path.isfile(path):
            add_dir(os.path.dirname(path))
            # parent of a one-file folder (inputs/bcg_harness/article.html)
            parent = os.path.dirname(os.path.dirname(path))
            add_dir(parent)
            stem = os.path.splitext(os.path.basename(path))[0]
            names.append(stem)
            folder = os.path.basename(os.path.dirname(path))
            if folder and folder not in names:
                names.append(folder)
            # inputs/bcg_harness.source.json
            yield os.path.splitext(path)[0] + ".source.json"
            yield os.path.join(os.path.dirname(path) + ".source.json") if False else os.path.join(
                os.path.dirname(os.path.dirname(path)), os.path.basename(os.path.dirname(path)) + ".source.json"
            )
        elif os.path.isdir(path):
            add_dir(path)
            names.append(os.path.basename(path.rstrip(os.sep)))

    if meta:
        fn = meta.get("fileName") or ""
        if fn:
            names.append(os.path.splitext(os.path.basename(fn))[0])
        # known folder for the first web input
        if (meta.get("format") == "webpage") or (fn.endswith(".html") or fn.endswith(".htm")):
            names.append("bcg_harness")
            names.append("article")

    add_dir(INPUTS_DIR)
    for d in extra_dirs or []:
        add_dir(d)
        # also one level down (inputs/bcg_harness/)
        try:
            for name in os.listdir(d):
                p = os.path.join(d, name)
                if os.path.isdir(p):
                    add_dir(p)
        except OSError:
            pass

    seen = set()
    # unique names, preserve order
    stems = []
    for n in names:
        n = (n or "").strip()
        if n and n not in stems and n not in (".", ".."):
            stems.append(n)

    # direct paths already yielded; now search dirs
    for d in dirs:
        for stem in stems:
            yield os.path.join(d, stem + ".source.json")
        # a sidecar sitting next to a folder of the same name
        for stem in stems:
            yield os.path.join(d, stem, "article.source.json")
            yield os.path.join(d, stem, stem + ".source.json")


def load_source(input_path=None, meta=None, extra_dirs=None):
    """Load the first matching sidecar; fall back to fields already on meta."""
    seen = set()
    src = None
    for path in sidecar_candidates(input_path, meta, extra_dirs):
        path = os.path.abspath(path)
        if path in seen:
            continue
        seen.add(path)
        src = _read_sidecar(path)
        if src:
            break
    if not src:
        src = {}
    # fill gaps from meta captured at extract time
    if meta:
        mapping = {
            "title": meta.get("docTitle"),
            "authors": meta.get("docAuthor"),
            "date": meta.get("docDate"),
            "url": meta.get("docUrl"),
        }
        for k, v in mapping.items():
            if not src.get(k) and v and not (k == "title" and looks_like_filename(v)):
                src[k] = str(v).strip()
        if src.get("url") and not src.get("domain"):
            d = domain_from_url(src["url"])
            if d:
                src["domain"] = d
    return src or None


def attach_source(meta, input_path=None, extra_dirs=None):
    """Set meta['source'] from a sidecar and/or existing meta fields. Returns the dict or None."""
    src = load_source(input_path, meta, extra_dirs)
    if not src:
        return None
    # drop internal-only empty bits
    clean = {k: v for k, v in src.items() if v}
    if not any(clean.get(k) for k in ("title", "url", "authors", "date", "version")):
        return None
    meta["source"] = clean
    # keep the usual doc* fields in sync when they were empty
    if clean.get("title") and not (meta.get("docTitle") or "").strip():
        meta["docTitle"] = clean["title"]
    if clean.get("authors") and not (meta.get("docAuthor") or "").strip():
        meta["docAuthor"] = clean["authors"]
    if clean.get("date") and not (meta.get("docDate") or "").strip():
        meta["docDate"] = clean["date"]
    if clean.get("url") and not (meta.get("docUrl") or "").strip():
        meta["docUrl"] = clean["url"]
    return clean


def display_title(meta, fallback=""):
    """Running-header / cover title: the source title, else the current filename fallback."""
    src = (meta or {}).get("source") or {}
    for cand in (src.get("title"), (meta or {}).get("docTitle")):
        if cand and not looks_like_filename(cand):
            return cand.strip()
    cleaned = re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(fallback or ""))[0]).strip()
    return cleaned


def short_content_label(meta):
    """Optional short venue or domain used on the page-1 CONTENT line."""
    src = (meta or {}).get("source") or {}
    if (meta or {}).get("format") == "webpage" or src.get("domain"):
        return None  # web uses domain, not this
    return (src.get("label") or "").strip() or None
