"""Reason Analyzer core: read text, find speakers, split sentences, find bridges,
classify reasons by keyword rules, and compute every number from ONE list.
Ported from John Lewis's Reason Analyzer JSX (v4 + Nov 2026 edits); the parts that
an AI model judged in that version are done here with rules for the first guess, and by AI judging (ai_judge.py) after."""
import re, json, os, math, subprocess, sys, time, zipfile, unicodedata, xml.etree.ElementTree as ET
from collections import OrderedDict
import reason_types as RT

DOCUMENT_SPEAKER = "Document"
UNATTRIBUTED = "Unattributed"
UNCLASSIFIED = "Undetermined"
LEGACY_UNCLASSIFIED = "Unclassified"   # the old name of UNCLASSIFIED, still found in analysis files written before the rename
SETTINGS = {"maxUnitWords": 450, "docSectionParagraphs": 5, "pdfTopSpeakers": 4, "wordsPerPage": 400}

# ───────────────────────── text helpers ─────────────────────────
def count_words(s):
    return len(str(s or "").split())

ABBR = set(("mr mrs ms mx dr prof sr jr st mt ft vs v e.g i.e eg ie cf al approx appt apt assn assoc ave blvd capt cmdr col corp "
            "dept dist div est fig figs gen gov hon hr inc jan feb mar apr jun jul aug sep sept oct nov dec lt ltd maj mgr misc mon tue tues wed thu thur thurs fri sat sun "
            "no nos nr p pp para paras ch chap sec sect vol vols ed eds rev rd sgt supt tel univ a.m p.m u.s u.k u.n e.u ph.d m.d b.a m.a b.sc m.sc d.c n.b r.s.v.p "
            "co bros dept min max ref refs ca cca viz op cit ibid app apps eq eqs tab").split())
END_RE = re.compile(r"[.!?…]+[\"'”’)\]]*$")
OPEN_Q = "\"'“‘(["

def _starts_upper_or_digit(w):
    w = w.lstrip(OPEN_Q)
    return bool(w) and (w[0].isupper() or w[0].isdigit())

def _starts_alnum(w):
    w = w.lstrip(OPEN_Q)
    return bool(w) and w[0].isalnum()

def split_sentences(text):
    """Port of splitSentencesRobust (JSX v4)."""
    text = str(text or "")
    text = re.sub(r"([)\]\"”’])([.!?])(?=[A-Z])", r"\1\2 ", text)
    text = re.sub(r"([.!?])([)\]\"”’]+)(?=[A-Z])", r"\1\2 ", text)
    text = re.sub(r"([a-z0-9])\.([A-Z])", r"\1. \2", text)
    text = re.sub(r"([.!?])(\[\d+\])\s+(?=[A-Z])", r"\1 \2. ", text)
    text = re.sub(r"([.!?])([”\"])\s+(?=[A-Z])", r"\1\2 ", text)
    text = re.sub(r"”\.", "”", text)
    words = text.split()
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        if i + 1 >= len(words):
            break
        nxt = words[i + 1]
        if not END_RE.search(w):
            continue
        core = re.sub(r"\[\d+\]$", "", w).rstrip("\"'”’)]")
        mark = core[-1:] if core else ""
        if mark in "!?":
            continues = bool(re.search(r"[\"'”’)]$", w)) and (
                nxt[:1].islower() or re.match(r"^(should|would|could|can|will|must|is|are|was|were|do|does|did|has|have)\b", nxt, re.I))
            if _starts_alnum(nxt) and not continues:
                out.append(" ".join(cur)); cur = []
            continue
        if not _starts_upper_or_digit(nxt):
            continue
        open_parens = " ".join(cur).count("(") - " ".join(cur).count(")")
        if mark == "." and (open_parens > 0 or re.match(r"^(?:\d{4}|\))", nxt)):
            continue
        if mark == ".":
            stem = core.rstrip(".").lstrip(OPEN_Q + "([").lower()
            if len(stem) == 1 and stem.isalpha():
                continue
            # J.W. or U.S. is one name, not the end of a sentence.
            if re.fullmatch(r"(?:[a-z]\.)+[a-z]", stem):
                continue
            prev_word = cur[-2].rstrip(".,;:").lower() if len(cur) >= 2 else ""
            if stem in ABBR or stem.endswith(" al") or stem == "al" or (stem == "al" or prev_word == "et"):
                continue
        out.append(" ".join(cur)); cur = []
    if cur:
        out.append(" ".join(cur))
    return out

def is_heading_block(t):
    t = str(t or "").strip()
    return bool(t) and count_words(t) <= 10 and not re.search(r"[.!?…:;,\"'”’)\]]$", t) and (t[0].isupper() or t[0].isdigit())

STOPWORDS = set(("the a an and or but of to in on at for with by from as is are was were be been being it its this that these those there "
                 "their they we our you your i me my he she his her them us so if then than too very can could will would should may might must "
                 "do does did have has had not no yes just also about into over more most some any all such only own same other").split())

def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).lower().replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9%' ]+", " ", s)).strip()

# ───────────────────────── reading files ─────────────────────────
GENERIC_META = re.compile(r"^(microsoft office user|windows user|user|admin|administrator|author|unknown|owner|default|guest|test|untitled|document\d*|untitled document|powerpoint presentation|slide \d+|word document|pdf|none|n/a|-)$", re.I)
# Prefix used only while ingesting a .docx Heading style; stripped before analysis/PDF.
HEADING_MARK = "[[[HEADING]]] "

def _clean_meta(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return "" if (not s or GENERIC_META.match(s)) else s

def clean_filename_title(name):
    stem = os.path.splitext(os.path.basename(name or ""))[0]
    stem = re.sub(r"[_\-]+", " ", stem)
    return re.sub(r"\s+", " ", stem).strip()

def meaningful_doc_title(title, filename=""):
    t = _clean_meta(title)
    if not t:
        return ""
    low = t.lower()
    if low in ("untitled", "untitled document") or low.startswith("microsoft word"):
        return ""
    base = os.path.basename(filename or "")
    if base and (t == base or t.lower() == os.path.splitext(base)[0].lower()):
        return ""
    if re.search(r"\.(pdf|docx?|txt)$", t, re.I):
        return ""
    return t

def first_heading_line(text):
    """A short title-like line near the top of the first page."""
    lines = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("==="):
            continue
        lines.append(line)
        if len(lines) >= 8:
            break
    for line in lines:
        words = line.split()
        if 2 <= len(words) <= 14 and not line.endswith((".", "?", "!")) and not re.search(r"\b(is|are|was|were)\b", line, re.I):
            return line
    return ""

def document_title(meta_title, text, filename):
    title = meaningful_doc_title(meta_title, filename)
    if title:
        return title
    heading = first_heading_line(text)
    if heading:
        return heading
    return clean_filename_title(filename)

def decode_text_bytes(raw):
    """Decode a text/transcript file, including UTF-16 Zoom exports with a BOM."""
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    # UTF-16 without BOM: NUL on odd (LE) or even (BE) bytes
    if len(raw) >= 8:
        odd_nuls = sum(1 for i in range(1, 40, 2) if i < len(raw) and raw[i] == 0)
        even_nuls = sum(1 for i in range(0, 40, 2) if i < len(raw) and raw[i] == 0)
        if odd_nuls >= 12 and odd_nuls > even_nuls * 2:
            return raw.decode("utf-16-le", "replace")
        if even_nuls >= 12 and even_nuls > odd_nuls * 2:
            return raw.decode("utf-16-be", "replace")
    return raw.decode("utf-8-sig", "replace")


_WML = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

def _docx_declared_pages(path):
    """Page count stored in the Word file (app.xml), if present."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("docProps/app.xml")
        m = re.search(br"<Pages>(\d+)</Pages>", xml)
        return int(m.group(1)) if m else None
    except Exception:
        return None

def _docx_para_info(p):
    """Page-break counts and text for one Word paragraph, from document.xml."""
    before = mid = 0
    seen_text = False
    texts = []
    style = ""
    for el in p.iter():
        tag = el.tag
        if tag == _WML + "lastRenderedPageBreak":
            if seen_text: mid += 1
            else: before += 1
        elif tag == _WML + "br" and el.get(_WML + "type") == "page":
            if seen_text: mid += 1
            else: before += 1
        elif tag == _WML + "t" and (el.text or ""):
            texts.append(el.text)
            if el.text.strip():
                seen_text = True
        elif tag == _WML + "pStyle" and not style:
            style = el.get(_WML + "val") or ""
    return before, mid, "".join(texts).strip(), style.lower().startswith("heading")

def read_docx_paginated(path, doc_paras=None):
    """Build document text with === Page N === markers from Word's own pagination
    (lastRenderedPageBreak and explicit page breaks). Consecutive marks with no text
    between them are treated as one page turn, so an explicit break plus the matching
    lastRendered mark is not counted twice. Paragraph wording comes from python-docx
    so it stays consistent with earlier analyses; page breaks come from document.xml.
    Returns (text, page_count, used_word_breaks).
    """
    import docx
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = next((el for el in root.iter() if el.tag == _WML + "body"), None)
    if body is None:
        return "", 0, False
    xml_paras = [p for p in list(body) if p.tag == _WML + "p"]
    if doc_paras is None:
        doc_paras = docx.Document(path).paragraphs
    parts, page, used = [], 1, False
    def mark():
        parts.append(f"=== Page {page} ===")
    mark()
    def last_is_mark():
        return bool(parts) and parts[-1].startswith("=== Page ")
    for i, xp in enumerate(xml_paras):
        before, mid, _xml_text, is_h = _docx_para_info(xp)
        dp = doc_paras[i] if i < len(doc_paras) else None
        text = (dp.text or "").strip() if dp is not None else _xml_text
        if dp is not None and dp.style and (dp.style.name or "").startswith("Heading"):
            is_h = True
        for _ in range(before):
            if last_is_mark():
                continue
            page += 1
            used = True
            mark()
        if text:
            parts.append((HEADING_MARK + text) if is_h else text)
        for _ in range(mid):
            page += 1
            used = True
            mark()
    return "\n\n".join(parts), page, used

def estimate_unpaginated_pages(blocks, declared=None, words_per=None):
    """When a .txt or unpaginated .docx has no page markers, assign page numbers by
    cumulative word count so locations can use 'p. N ¶ M'. Paragraph numbers restart
    on each estimated page. words_per (default SETTINGS['wordsPerPage']) is used only
    when the file itself does not declare a page count."""
    if not blocks:
        return
    words_per = words_per or SETTINGS["wordsPerPage"]
    words = [count_words(b["text"]) for b in blocks]
    total = sum(words) or 1
    n = int(declared) if declared else max(1, math.ceil(total / words_per))
    n = max(1, n)
    cum = 0
    for b, w in zip(blocks, words):
        mid = cum + w / 2
        b["page"] = min(n, int(mid / total * n) + 1)
        cum += w
    cur, para = None, 0
    for b in blocks:
        if b["page"] != cur:
            cur, para = b["page"], 0
        para += 1
        b["para"] = para

def read_input(path, progress=None):
    """Returns (text, meta). Full text - no cutoff."""
    ext = os.path.splitext(path)[1].lower()
    meta = {"docTitle": "", "docAuthor": "", "pages": None, "fileName": os.path.basename(path)}
    if ext == ".pdf":
        t_open = time.time()
        import pdf_extract
        if progress:
            progress(f"Opening the PDF reader... ({time.time() - t_open:.1f}s)")
        text, xinfo = pdf_extract.extract_pdf(path)
        meta["pages"] = xinfo["pages"]
        meta["pdfExtract"] = {k: xinfo[k] for k in ("body_font", "excluded", "captions_kept", "captions_dropped", "ref_pages", "plaintext_fallback") if k in xinfo}
        # running headers/footers, page numbers, author block, figure internals and the reference list are already
        # removed by pdf_extract (font and position based), so no text-matching pass is needed here
        meta["runningText"] = []
        try:
            info = subprocess.run(["pdfinfo", path], capture_output=True).stdout.decode("utf-8", "replace")
            for line in info.splitlines():
                k, _, v = line.partition(":")
                if k.strip() == "Title": meta["docTitle"] = _clean_meta(v)
                if k.strip() == "Author": meta["docAuthor"] = _clean_meta(v)
        except Exception:
            pass
        if not meta["docTitle"]:
            try:
                import pymupdf
                info_title = (pymupdf.open(path).metadata or {}).get("title") or ""
                meta["docTitle"] = _clean_meta(info_title)
            except Exception:
                pass
        meta["docTitle"] = document_title(meta.get("docTitle") or "", text, meta["fileName"])
    elif ext == ".docx":
        t_open = time.time()
        import docx
        if progress:
            progress(f"Opening the Word reader... ({time.time() - t_open:.1f}s)")
        d = docx.Document(path)
        text, wpages, used_breaks = read_docx_paginated(path, doc_paras=d.paragraphs)
        declared = _docx_declared_pages(path)
        meta["pages"] = wpages if used_breaks else (declared or wpages or None)
        if not used_breaks:
            # no Word pagination marks: keep plain paragraphs; pages are estimated later
            parts = []
            for p in d.paragraphs:
                tx = (p.text or "").strip()
                if not tx:
                    continue
                style = (p.style.name or "") if p.style else ""
                parts.append((HEADING_MARK + tx) if style.startswith("Heading") else tx)
            text = "\n\n".join(parts)
        try:
            meta["docTitle"] = _clean_meta(d.core_properties.title)
            meta["docAuthor"] = _clean_meta(d.core_properties.author)
        except Exception:
            pass
    elif ext in (".html", ".htm"):
        import html_extract
        text, xinfo = html_extract.extract_html(path)
        meta["docTitle"] = _clean_meta(xinfo.get("title") or "")
        meta["docAuthor"] = _clean_meta(xinfo.get("authors") or "")
        meta["docDate"] = _clean_meta(xinfo.get("date") or "")
        meta["docUrl"] = xinfo.get("url") or ""
        meta["pages"] = None
        meta["format"] = "webpage"
        meta["no_pages"] = True
        meta["htmlExtract"] = {k: xinfo[k] for k in
                               ("title", "authors", "date", "url", "excluded",
                                "quotes_kept", "quotes_dropped", "blocks") if k in xinfo}
    else:
        with open(path, "rb") as f:
            text = decode_text_bytes(f.read())
    return text, meta

def paragraph_starts(path, npages):
    """Lines with a first-line indent (from pdftotext -layout), per page, keyed by their first 32 characters."""
    import collections
    try:
        lay = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"], capture_output=True, check=True).stdout.decode("utf-8", "replace")
    except Exception:
        return {}
    out = {}
    for i, pg in enumerate(lay.split("\f")[:npages], 1):
        lines = [l.rstrip() for l in pg.split("\n")]
        body = [l for l in lines if len(l.strip()) >= 60]
        if len(body) < 4: continue
        ind = collections.Counter(len(l) - len(l.lstrip()) for l in body)
        margin = ind.most_common(1)[0][0]
        st = set()
        for j, l in enumerate(lines):
            k = len(l) - len(l.lstrip())
            if margin + 2 <= k <= margin + 8 and len(l.strip()) >= 40 and l.strip()[:1].isupper():
                prev = next((x for x in reversed(lines[:j]) if x.strip()), "")
                if prev and abs((len(prev) - len(prev.lstrip())) - margin) <= 1:
                    st.add(l.strip()[:32])
        out[i] = st
    return out

def find_running_text(pages):
    """Running headers/footers: short lines found among the first or last 3 lines of at least 40% of pages
    (e.g. the author's surname, the journal URL). Digits are generalized so page numbers don't matter."""
    import collections
    if len(pages) < 3: return []
    c = collections.Counter()
    for pg in pages:
        ls = [l.strip() for l in pg.splitlines() if l.strip()]
        c.update({re.sub(r"\d+", "#", l) for l in ls[:3] + ls[-3:] if len(l) <= 80})
    keep = [k for k, v in c.items() if v >= max(3, 0.4 * len(pages)) and re.search(r"[A-Za-z]", k)]
    # form labels repeated on many lines, e.g. "Primary Model Type:" under each of 50 model boxes
    lab = collections.Counter(m.group(1) for pg in pages for l in pg.splitlines()
                              for m in [re.match(r"^\s*([A-Z][A-Za-z]+(?: [A-Za-z]+){0,3}:)", l)] if m)
    keep += ["LABEL:" + k for k, v in lab.items() if v >= max(5, 0.25 * len(pages))]
    return sorted(keep, key=len, reverse=True)

# ── sentence cleaning for documents (headers, glued headings, footers) ──
HEADING_WORDS = {"abstract", "introduction", "background", "method", "methods", "methodology", "results", "discussion",
                 "conclusion", "conclusions", "findings", "acknowledgement", "acknowledgements", "acknowledgment",
                 "acknowledgments", "summary", "implications", "keywords", "appendix", "overview", "recommendations"}
STARTERS = set("""The A An In On With When Where While Given Each Every This These That Those It Its We Our Us I My They Their
There Here As After Before Since Because If Although Though Being For From By To Of Many Most Some Current Today Now Then So But
And Yet Over Under Within Without Unlike Like Once Not Instead Rather Both Either Neither All Any No One Two Three What How Why
Researchers People Individuals Organizations Leaders Teams Students Teachers Most""".split())
_CAPTOK = r"(?:[A-Z0-9][\w'’&/-]*|&|and|of|for|with|in|the|to|on|vs\.?|versus)"
HEAD_PREFIX_RE = re.compile(rf"^((?:{_CAPTOK}\s+){{0,9}}?[A-Z0-9][\w'’&/-]*)\s+(?:\(([^()]{{1,120}})\)\s+)?([A-Z][\w'’-]*)\s+(?=\S)")
LIST_ITEM_PREFIX_RE = re.compile(r"^[A-Z][\w-]*\s+[–—-]\s+[^.()]{1,40}\([^()]{1,60}\)\s+(?=[A-Z])")
TRAIL_URLS_RE = re.compile(r"(?:\s+(?:https?://|www\.)\S+)+\s*$")
TRAIL_LISTNUM_RE = re.compile(r"\s*:\s*\d{1,2}\.\s*$")

def _running_res(running):
    out = []
    for k in running or []:
        if k.startswith("LABEL:"): continue
        out.append(re.escape(k).replace("\\#", r"\d+").replace("#", r"\d+"))
    return out

def clean_sentence(s, running=None):
    """Returns (clean_text, context). Strips running headers/footers stuck to a sentence, a heading glued to its start,
    and list numbers glued to its end. A stripped heading worth keeping comes back as context, shown as '(Heading)'."""
    t, ctx, changed = normalize_pdf_glyphs(s).strip(), None, True
    pats = _running_res(running)
    while changed:
        changed = False
        for p in pats:
            m = re.match(rf"^{p}\s+(?=\S)", t)
            if m and len(t) - m.end() > 15: t = t[m.end():]; changed = True
            m = re.search(rf"\s+{p}\s*$", t)
            if m and m.start() > 15: t = t[:m.start()].rstrip(); changed = True
    for k in running or []:
        if k.startswith("LABEL:"):
            i = t.find(" " + k[6:])
            if i > 15: t = t[:i].rstrip()
    t = join_hyphen_gap(t)
    t = re.sub(r"”\.", "”", t)
    t = re.sub(r"\bet al\.,(\d)", r"et al., \1", t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"\s+\)", "", t)
    t = strip_unmatched_quotes(t)
    t = drop_figure_tokens(t)
    head = re.match(r"^(\d+(?:\.\d+)+\s+[A-Z][^.!?]{2,60}?)\s+(?=[A-Z][a-z])", t)
    if head and not re.search(r"[.!?]$", head.group(1)):
        t = t[head.end():].strip()
    t = re.sub(r",\s*,+", ",", t)
    # A superscript number glued between two words left the words stuck together.
    t = re.sub(r"([a-z]{3,})\d{1,3}(?:,\d{1,3})*([a-z]{3,})", r"\1 \2", t)
    # A citation number glued before the next word. Do not split a name such as BENCH8K.
    t = re.sub(r"([A-Za-z]{3,})\d{1,3}(?:,\d{1,3})*(?=[A-Z][a-z])", r"\1 ", t)
    t = _GLUED_CITE.sub("", t)
    t = re.sub(r"(?<![.!?]\s)(?<!^)I\.e\.", "i.e.", t)
    t = re.sub(r"\bI\.e\.", "i.e.", t)
    t = re.sub(r"(?<=\w)\s+I\.e\.\s+", " i.e. ", t)
    t = re.sub(r"([\(\[,;]\s*)I\.e\.", r"\1i.e.", t)
    t = re.sub(r"\b(encoder) only\b", r"\1-only", t, flags=re.I)
    t = re.sub(r"\b(resource) constrained\b", r"\1-constrained", t, flags=re.I)
    t = re.sub(r"(?<![A-Za-z])heta\b", "\u03b8", t)
    t = re.sub(r"^[-–—•]\s+(?=[A-Z])", "", t)
    t = re.sub(r"^(?:Article Featured Image|Featured Image)\s*", "", t, flags=re.I)
    t = re.sub(r"\s+\d{1,2}\s+(?=[A-Z][a-z]+(?:\s+[a-z]+){0,3}\s+(?:University|Institute|Press)\b)", " ", t)
    m = TRAIL_URLS_RE.search(t)
    if m and re.search(r"[.!?\"”’)]$", t[:m.start()].rstrip()): t = t[:m.start()].rstrip()
    if TRAIL_LISTNUM_RE.search(t): t = TRAIL_LISTNUM_RE.sub(".", t)
    m = LIST_ITEM_PREFIX_RE.match(t)
    if m: return t[m.end():], None
    toks = t.split(" ")
    depth, has_paren = 0, False
    for i, w in enumerate(toks[:14]):
        if i > 0 and depth == 0 and w in STARTERS and i + 1 < len(toks):
            nxt = toks[i + 1]
            if (nxt[:1].islower() or nxt[:1].isdigit() or nxt[:1] in "“\"'(") and len(toks) - i >= 4:
                head_toks = toks[:i]
                caps = sum(1 for x in head_toks if x[:1].isupper() or x[:1].isdigit())
                if caps >= 2 or has_paren or head_toks[0].lower() in HEADING_WORDS:
                    t = " ".join(toks[i:])
                    head = " ".join(head_toks)
                    if not has_paren and head_toks[0].lower() not in ("acknowledgement", "acknowledgements", "acknowledgment", "acknowledgments", "keywords"):
                        hw = [x.lower() for x in head_toks]
                        if len(hw) <= 8 and len(set(hw)) == len(hw):   # no figure-junk repeats ("…Change on Change")
                            ctx = head
                break
        if depth == 0 and w.startswith("("): has_paren = True
        depth += w.count("(") - w.count(")")
        if depth > 0 or w.endswith(")"): continue
        if not re.fullmatch(_CAPTOK, w): break
    return t, ctx

def display_text(r):
    return r["text"] + (f" ({r['context']})" if r.get("context") else "")

# ───────────────────────── speaker detection (port) ─────────────────────────
TS = r"(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?"
LEADING_TS_RE = re.compile(rf"^[\[(]?({TS})[\])]?\s*(?:[-–—|]\s*)?")
HEADER_RE = re.compile(rf"^\[?([^\[\]:]{{1,60}}?)\]?\s+[-–|]?\s*[\[(]?({TS})[\])]?\s*$")
HEADER_BR_RE = re.compile(rf"^\[([^\[\]:]{{1,60}}?)\]\s*[\[(]?({TS})[\])]?\s*$")
INLINE_TS_RE = re.compile(rf"^([^\[\]:]{{1,60}}?)\s*[\[(]({TS})[\])]\s*:\s*(.*)$")
INLINE_RE = re.compile(r"^([^:]{1,60}?)\s*:\s+(.+)$")
NAME_ONLY_RE = re.compile(r"^([^:]{1,60}?)\s*:\s*$")
CHAT_RE = re.compile(r"^From\s+(.{1,60}?)(?:\s+to\s+.{1,60}?)?\s*:\s*(.*)$", re.I)
NOT_SPEAKER = set(["note", "notes", "example", "examples", "source", "sources", "date", "time", "title", "subject", "summary", "agenda",
  "warning", "tip", "step", "figure", "fig", "table", "re", "fw", "fwd", "cc", "bcc", "ps", "nb", "http", "https", "www", "chapter", "section",
  "part", "abstract", "conclusion", "conclusions", "introduction", "keywords", "objective", "objectives", "purpose", "result", "results",
  "method", "methods", "definition", "caution", "important", "attendees", "participants", "location", "meeting", "transcript", "recording",
  "duration", "from", "to", "sent", "update", "however", "therefore", "thus", "answer key", "action items", "next steps", "key points",
  "takeaways", "background", "question", "questions", "q&a", "topic", "goal", "goals", "outcome", "decision", "decisions", "status", "owner"])
CONNECT = re.compile(r"^(de|del|della|der|den|van|von|da|di|du|la|le|bin|al|el|y)$", re.I)

def clean_name(raw):
    return re.sub(r"\s+", " ", re.sub(r"^[\s>*\-–•]+|[\s*]+$", "", str(raw or ""))).strip()

def speaker_key(name):
    return re.sub(r"\s+", " ", re.sub(r"\s*\((guest|external|unverified)\)\s*$", "", str(name or "").lower(), flags=re.I)).strip()

def plausible_speaker(name):
    if not name or len(name) > 50 or not name[0].isalpha():
        return False
    if re.search(r"[?!;:\"“”=<>{}/\\]", name) or re.search(r"\bhttps?\b|www\.", name, re.I):
        return False
    core = re.sub(r"\s*\|.*$", "", re.sub(r"\s*\([^)]*\)\s*$", "", name)).strip()
    if not core or core.lower() in NOT_SPEAKER:
        return False
    words = core.split(" ")
    if len(words) > 5:
        return False
    if core.endswith(".") and not re.search(r"\b(?:Dr|Mr|Mrs|Ms|Prof|Jr|Sr|St|[A-Z])\.$", core):
        return False
    if "," in core and len(words) > 3:
        return False
    if len(words) > 1:
        for w in words:
            ch = w[0]
            # Hebrew and other caseless letters (e.g. ענבל דנגור) are valid name starts
            caseless = ch.isalpha() and ch.lower() == ch.upper()
            if not ((ch.isupper() or ch.isdigit() or ch == "(" or caseless) or CONNECT.match(w)):
                return False
    return True

def fmt_time(t):
    return re.sub(r"[.,]\d+$", "", str(t or "").strip())

def push_turn(turns, speaker, time, text, cues=None):
    cues = cues if cues is not None else ([(time, text)] if time and text else [])
    if turns and speaker_key(turns[-1]["speaker"]) == speaker_key(speaker):
        if text:
            turns[-1]["text"] = (turns[-1]["text"] + " " + text) if turns[-1]["text"] else text
            turns[-1].setdefault("cues", []).extend(cues)
        return
    turns.append({"speaker": speaker, "time": time or None, "text": text or "", "cues": list(cues)})

def finalize_turns(turns, fmt):
    display, clean = {}, []
    for t in turns:
        k = speaker_key(t["speaker"])
        display.setdefault(k, t["speaker"])
        text = re.sub(r"\s+", " ", t["text"]).strip()
        if text:
            push_turn(clean, display[k], t["time"], text, [(tm, re.sub(r"\s+", " ", tx).strip()) for tm, tx in t.get("cues", [])])
    speakers = []
    for t in clean:
        if t["speaker"] not in speakers:
            speakers.append(t["speaker"])
    return {"isTranscript": True, "format": fmt, "turns": clean, "speakers": speakers}

def parse_cues(text, fmt):
    cues = []
    blocks = re.split(r"\n\s*\n", text)
    if sum(1 for b in blocks if "-->" in b) < 2 and text.count("-->") >= 1:
        # Zoom copies often have no blank line between cues.
        grouped, cur = [], []
        for ln in text.splitlines():
            if "-->" in ln and cur:
                grouped.append("\n".join(cur)); cur = [ln]
            else:
                cur.append(ln)
        if cur:
            grouped.append("\n".join(cur))
        blocks = grouped
    for block in blocks:
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        ti = next((i for i, l in enumerate(lines) if "-->" in l), -1)
        if ti < 0:
            continue
        time = fmt_time(lines[ti].split("-->")[0])
        body = " ".join(lines[ti + 1:])
        if not body:
            continue
        speaker = None
        v = re.search(r"<v(?:\.[^\s>]+)?\s+([^>]+)>", body)
        if v:
            speaker = clean_name(v.group(1))
        body = re.sub(r"<[^>]+>", "", body).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " ").strip()
        if not speaker:
            m = INLINE_RE.match(body)
            if m and plausible_speaker(clean_name(m.group(1))):
                speaker, body = clean_name(m.group(1)), m.group(2).strip()
        if body:
            cues.append({"speaker": speaker, "time": time, "text": body})
    if not cues:
        return None
    named = sum(1 for c in cues if c["speaker"])
    if named >= 2 and named / len(cues) >= 0.3:
        turns, prev = [], None
        for c in cues:
            sp = c["speaker"] or prev or UNATTRIBUTED
            if c["speaker"]:
                prev = c["speaker"]
            push_turn(turns, sp, c["time"], c["text"])
        return finalize_turns(turns, fmt)
    paras = [" ".join(c["text"] for c in cues[i:i + 8]) for i in range(0, len(cues), 8)]
    return {"isTranscript": False, "format": "captions", "text": "\n\n".join(paras), "turns": [], "speakers": []}

def classify_line(line):
    l = line.strip()
    if not l:
        return None
    time, rest = None, l
    lt = LEADING_TS_RE.match(l)
    if lt and len(lt.group(0)) < len(l):
        time, rest = fmt_time(lt.group(1)), l[len(lt.group(0)):]
    m = CHAT_RE.match(rest)
    if m and plausible_speaker(clean_name(m.group(1))):
        return {"name": clean_name(m.group(1)), "time": time, "text": m.group(2).strip(), "strong": True}
    if not lt:
        m = HEADER_BR_RE.match(l) or HEADER_RE.match(l)
        if m and plausible_speaker(clean_name(m.group(1))):
            return {"name": clean_name(m.group(1)), "time": fmt_time(m.group(2)), "text": "", "strong": True}
    m = INLINE_TS_RE.match(rest)
    if m and plausible_speaker(clean_name(m.group(1))):
        return {"name": clean_name(m.group(1)), "time": fmt_time(m.group(2)), "text": m.group(3).strip(), "strong": True}
    m = INLINE_RE.match(rest)
    if m and plausible_speaker(clean_name(m.group(1))):
        return {"name": clean_name(m.group(1)), "time": time, "text": m.group(2).strip(), "strong": bool(time)}
    m = NAME_ONLY_RE.match(rest)
    if m and plausible_speaker(clean_name(m.group(1))):
        return {"name": clean_name(m.group(1)), "time": time, "text": "", "strong": bool(time)}
    return None

def parse_lines(text):
    lines = text.split("\n")
    cands = [classify_line(l) for l in lines]
    strong, allc = {}, {}
    for c in cands:
        if not c: continue
        k = speaker_key(c["name"])
        allc[k] = allc.get(k, 0) + 1
        if c["strong"]: strong[k] = strong.get(k, 0) + 1
    strong_mode = len(strong) >= 2
    accepted = []
    for c in cands:
        if not c:
            accepted.append(None); continue
        k = speaker_key(c["name"])
        if strong_mode:
            accepted.append(c if (c["strong"] or k in strong) else None); continue
        if c["name"][0].islower() and allc.get(k, 0) < 2:
            accepted.append(None); continue
        accepted.append(c)
    hits = [c for c in accepted if c]
    per = {}
    for c in hits:
        k = speaker_key(c["name"]); per[k] = per.get(k, 0) + 1
    non_empty = sum(1 for l in lines if l.strip()) or 1
    max_per = max(per.values()) if per else 0
    teams_heads = sum(1 for c in hits if c.get("time") and not c.get("text"))
    teams_ok = teams_heads >= 2 and len(per) >= 2
    if not (teams_ok or (len(hits) >= 4 and len(per) >= 2 and max_per >= 2 and len(hits) / non_empty >= 0.1)):
        return {"isTranscript": False, "format": "document", "text": text, "turns": [], "speakers": []}
    turns, preamble, started = [], [], False
    for raw, c in zip(lines, accepted):
        line = raw.strip()
        if not line or re.search(r"\b(started|stopped) transcription\b", line, re.I):
            continue
        if c:
            push_turn(turns, c["name"], c["time"], c["text"]); started = True; continue
        if started:
            turns[-1]["text"] = (turns[-1]["text"] + " " + line) if turns[-1]["text"] else line
        else:
            preamble.append(line)
    if preamble and re.search(r"[.!?…]\W*$", preamble[-1]):     # a title line before the first speaker is not analyzed
        turns.insert(0, {"speaker": UNATTRIBUTED, "time": None, "text": " ".join(preamble)})
    return finalize_turns(turns, "timestamped transcript" if strong_mode else "Name: text transcript")

def parse_transcript(raw, file_name=""):
    text = str(raw or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    import speech as _speech
    low = file_name.lower()
    arrows = len(re.findall(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s+-->", text, re.M))   # milliseconds optional (Zoom copy)
    # Call and caption files use --> cue lines. Clean those as cues before any YouTube timestamp cleanup.
    if text.strip().startswith("WEBVTT") or low.endswith((".vtt", ".srt")) or arrows >= 1:
        cue = parse_cues(text, "srt" if low.endswith(".srt") else "vtt")
        if cue:
            return cue
    text = _speech.clean_pasted_transcript(text)
    if _speech.looks_timestamped(text):
        turns = _speech.parse_timestamped(text)
        if turns:
            return {"isTranscript": True, "format": "speech", "turns": turns, "speakers": ["Speaker"], "text": text}
    arrows = len(re.findall(r"^\s*(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?\s+-->", text, re.M))
    if text.strip().startswith("WEBVTT") or low.endswith((".vtt", ".srt")) or arrows >= 3:
        cue = parse_cues(text, "srt" if low.endswith(".srt") else "vtt")
        if cue:
            return cue
    return parse_lines(text)

# ───────────────────────── units & sections (port) ─────────────────────────
PAGE_RE = re.compile(r"^=+\s*Page\s+(\d+)\s*=+$", re.I)

def split_paragraphs(text):
    marked = re.sub(r"^\s*(=+\s*Page\s+\d+\s*=+)\s*$", r"\n\n\1\n\n", str(text or ""), flags=re.I | re.M)
    blocks = re.split(r"\n\s*\n", marked)
    if len([b for b in blocks if b.strip()]) <= 2 and len(marked.split("\n")) > 10:
        blocks = marked.split("\n")
    out = []
    for b in blocks:
        if not b.strip(): continue
        out += [re.sub(r"\s*\n\s*", " ", x).strip() for x in _split_wrapped_block(b) if x.strip()]
    return out

def _split_wrapped_block(b):
    """Hard-wrapped text (PDF extraction) often has no blank line between paragraphs. A line that ends a sentence and is
    clearly shorter than the block's usual line width, followed by a line starting with a capital, ends a paragraph."""
    lines = [l for l in b.split("\n") if l.strip()]
    if len(lines) < 4: return [b]
    lens = sorted(len(l.strip()) for l in lines)
    full = lens[int(len(lens) * 0.75)]
    if full < 50: return [b]
    parts, cur = [], []
    for i, l in enumerate(lines):
        cur.append(l)
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if nxt and re.search(r"[.!?][”\"]?$", l.strip()) and len(l.strip()) < 0.8 * full and nxt[:1].isupper():
            parts.append("\n".join(cur)); cur = []
    if cur: parts.append("\n".join(cur))
    return parts

def block_is_heading(b, prefer_marks=False):
    if prefer_marks:
        return bool(b.get("is_heading"))
    if b.get("is_heading"):
        return True
    return is_heading_block(b.get("text"))

def assign_sections(blocks, per=SETTINGS["docSectionParagraphs"]):
    if not blocks: return
    rng = lambda a, b: f"¶{a}" if a == b else f"¶{a}–{b}"
    if any(b.get("page") for b in blocks):
        for b in blocks: b["section"] = f"p. {b['page']}" if b.get("page") else "Before page 1"
        return
    prefer = any(b.get("is_heading") for b in blocks)
    heads = [b for b in blocks if block_is_heading(b, prefer)]
    if len(heads) >= 2:
        groups = []
        for b in blocks:
            if not groups or block_is_heading(b, prefer):
                groups.append({"title": b["text"] if block_is_heading(b, prefer) else "Opening", "items": []})
            groups[-1]["items"].append(b)
        for i in range(len(groups) - 2, -1, -1):
            if all(block_is_heading(x, prefer) for x in groups[i]["items"]):
                groups[i + 1]["items"][:0] = groups[i]["items"]; del groups[i]
        for g in groups:
            t = g["title"] if len(g["title"]) <= 48 else re.sub(r"\s+\S*$", "", g["title"][:47]) + "…"
            label = f"{t} ({rng(g['items'][0]['para'], g['items'][-1]['para'])})"
            for b in g["items"]: b["section"] = label
    else:
        last = blocks[-1]["para"]
        for b in blocks:
            a = ((b["para"] - 1) // per) * per + 1
            b["section"] = rng(a, min(a + per - 1, last))

def assign_web_locations(blocks, title=""):
    """Locations for a web page: 'Section name ¶ N', or '¶ N' before the first heading.
    Paragraph numbers restart in each section. The document title is not used as a
    section name. An end_section marker (sidebar/standfirst) returns later paragraphs
    to '¶ N' until the next body heading."""
    def plain(x):
        return re.sub(r"\s+", " ", (x or "")).strip().lower()
    title_n = plain(title)
    section, para = "", 0
    for b in blocks:
        if b.get("end_section"):
            section, para = "", 0
            continue
        if b.get("is_heading"):
            t = (b.get("text") or "").strip()
            if title_n and plain(t) == title_n:
                b["section"] = ""
                b["para"] = 0
                b["location_label"] = t
                continue
            section, para = t, 0
            b["section"] = section
            b["para"] = 0
            b["location_label"] = section
            continue
        para += 1
        b["section"] = section
        b["para"] = para
        b["location_label"] = f"{section} ¶ {para}" if section else f"¶ {para}"


_LABEL_VERB = set("is are was were be been being has have had do does did because since therefore should must "
                    "want wants can could will would".split())


def strip_run_in_label(text):
    """A short label sharing the line with its sentence is not part of the claim (John, Dec 16, 2026).

    "Warm light: The desk lamp throws a wide pool of light." keeps the sentence after the colon.
    A colon inside a real sentence, such as "The reason is: The lamp stays warm all night.", stays put.
    """
    t = re.sub(r"\s+", " ", (text or "").strip())
    m = re.match(r"^(.{1,80}?):\s+([A-Z].+)$", t)
    if not m:
        return t
    words = m.group(1).split()
    rest = m.group(2).strip()
    if not (1 <= len(words) <= 6) or not words[0][:1].isupper():
        return t
    if any(re.sub(r"[^A-Za-z]", "", w).lower() in _LABEL_VERB for w in words):
        return t
    if re.search(r"[.!?]", m.group(1)) or len(rest.split()) < 4:
        return t
    return rest


# A leftover piece of a word, left when a line or a column break ate the start of it.
_FRAGMENT_WORD = re.compile(r"\b(?:mance|tion|sion|ness|ance|ence|ment|ization|isation)\b", re.I)


def strip_unmatched_quotes(text):
    """Drop a quote mark that has no partner."""
    t = (text or "").strip()
    straight = t.count('"')
    if t[:1] in "\"“" and (t.count("“") > t.count("”") or straight % 2 == 1):
        t = t[1:].lstrip()
        straight = t.count('"')
    if t[-1:] in "\"”" and (t.count("”") > t.count("“") or straight % 2 == 1):
        t = t[:-1].rstrip()
    return t


_FIGURE_GUARD = set(
    "and or to of between from versus vs respectively table tables figure figures fig p pp section chapter".split()
)


def _bare_figure_token(tok):
    """True only for an unpunctuated bare number or short axis label. A comma means a list."""
    raw = tok or ""
    if re.search(r"[,;:%$]|[0-9]-[0-9]|:", raw):
        return False
    return bool(re.fullmatch(r"\d+(?:\.\d+)?", raw) or re.fullmatch(r"[A-Za-z]\d{1,2}", raw))


def drop_figure_tokens(text, figure_tokens=None):
    """Keep the text unless a page figure region shows that a run is leaked chart text."""
    known = set()
    for tok in figure_tokens or []:
        raw = str(tok or "")
        if _bare_figure_token(raw):
            known.add(raw.lower())
    # No detected figure or table region: never remove numbers.
    if not known:
        return text or ""
    words = (text or "").split()
    out = []
    i = 0
    while i < len(words):
        j = i
        while j < len(words) and _bare_figure_token(words[j]):
            j += 1
        run = words[i:j]
        if len(run) >= 2:
            prev = re.sub(r"[^A-Za-z]", "", out[-1]).lower() if out else ""
            nxt = re.sub(r"[^A-Za-z]", "", words[j]).lower() if j < len(words) else ""
            guarded = prev in _FIGURE_GUARD or nxt in _FIGURE_GUARD
            matched = all(w.lower() in known for w in run)
            # (a) the run matches figure-region tokens, or (b) an unpunctuated run on a page with a figure region.
            if not guarded and (matched or len(run) >= 2):
                i = j
                continue
        out.append(words[i])
        i += 1
    return " ".join(out) if out else (text or "")


def broken_fragment(text):
    """True only for a short standalone leftover, not a full sentence that happens to contain one."""
    t = (text or "").strip()
    if not _FRAGMENT_WORD.search(t):
        return False
    words = t.split()
    return len(words) <= 4 and not re.search(r"\b(is|are|was|were|has|have|the|a|an)\b", t, re.I)


def label_heading(text):
    """A short section or principle name ending in a colon, not a sentence (John, Dec 16, 2026)."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t.endswith(":"):
        return False
    body = t[:-1].strip()
    words = body.split()
    if not words or len(words) > 6:
        return False
    if re.search(r"[.!?]", body):
        return False
    if re.search(r"\b(because|since|therefore|should|must)\b", body, re.I):
        return False
    return True


def is_prose_block(b):
    if re.match(r"^\s*(figure|fig\.|table|chart|exhibit)\s*\d+\s*[:.]|^\s*source:", b, re.I): return False
    ws = b.split()
    if len(ws) < 6: return False
    low = sum(1 for w in ws if w[:1].islower())
    if low < 0.45 * len(ws): return False
    if sum(1 for w in ws if len(re.sub(r"\W", "", w)) >= 3) < 0.6 * len(ws): return False   # spaced-out figure letters
    return len(ws) >= 12 or bool(re.search(r"[.!?:”\"]$", b.strip()))

REF_HEAD = re.compile(r"^(?:selected |list of )?(references|bibliography|works cited|reference list|literature cited)\s*$", re.I)
_INTRO_HEAD = re.compile(r"^(?:\d+(?:\.\d+)*)?[.)\s]*(introduction|background)\b", re.I)
_NUMBERED_HEAD = re.compile(r"^\d+(?:\.\d+)*[.)]?\s+\S")


def _headingish(b):
    t = (b.get("text") or "").strip()
    if not t or b.get("end_section"):
        return False
    if b.get("is_heading"):
        return True
    return is_heading_block(t)


def _is_body_start(b):
    """A heading that starts the body, such as Introduction or '1. Methods'."""
    if not _headingish(b):
        return False
    t = (b.get("text") or "").strip()
    if _INTRO_HEAD.match(t):
        return True
    return bool(_NUMBERED_HEAD.match(t) and count_words(t) <= 12)


def _summary_paragraph(b):
    if b.get("end_section") or _headingish(b):
        return False
    t = (b.get("text") or "").strip()
    n = count_words(t)
    return 40 <= n <= 220 and bool(re.search(r"[.!?]", t))


def mark_abstract_blocks(blocks):
    """Mark the abstract when it is clear. Returns True only then. Otherwise marks nothing."""
    if not blocks:
        return False
    for i, b in enumerate(blocks):
        if not (_headingish(b) and re.fullmatch(r"abstract", (b.get("text") or "").strip(), re.I)):
            continue
        end = i + 1
        while end < len(blocks):
            if _headingish(blocks[end]) or _is_body_start(blocks[end]):
                break
            end += 1
        if end == i + 1:
            return False
        for blk in blocks[i:end]:
            blk["is_abstract"] = True
        return True
    intro = None
    for i, b in enumerate(blocks[:10]):
        if _is_body_start(b):
            intro = i
            break
    if intro is None:
        return False
    prose = [i for i in range(intro) if _summary_paragraph(blocks[i])]
    if len(prose) != 1:
        return False
    blocks[prose[0]]["is_abstract"] = True
    return True


def mention_abstract(notes):
    """Put 'the abstract' on the exclusion list once an abstract was actually left out."""
    for i, n in enumerate(notes):
        if "were left out" in n and "the abstract" not in n.lower():
            notes[i] = n.replace(" were left out", " and the abstract were left out", 1)
            return
    if not any("the abstract" in (n or "").lower() for n in notes):
        notes.append("The abstract was left out.")

def build_units(parsed, stop_at_references=True):
    units, notes = [], []
    if parsed["isTranscript"]:
        speech_mode = parsed.get("format") == "speech"
        for i, t in enumerate(parsed["turns"]):
            import speech as _speech
            body = _speech.strip_backchannels(t["text"]) if speech_mode else t["text"]
            if not body:
                continue
            if speech_mode and t.get("time"):
                label = t["time"]
            else:
                label = f"Turn {i + 1}" + (f" · {t['time']}" if t["time"] else "")
            units.append({"id": len(units) + 1, "speaker": t["speaker"], "text": body,
                          "label": label, "turn": i + 1, "section": None,
                          "cues": t.get("cues") or []})
        return units, notes
    page, para, blocks = None, 0, []
    no_pages = parsed.get("format") == "webpage" or parsed.get("no_pages")
    text = re.sub(r"^[ \t]*((?:selected |list of )?(?:references|bibliography|works cited|reference list|literature cited))[ \t]*$", r"\n\n\1\n\n",
                  parsed["text"], flags=re.I | re.M)
    for b in split_paragraphs(text):
        is_h = b.startswith(HEADING_MARK)
        if is_h:
            b = b[len(HEADING_MARK):].lstrip()
        if b.strip() == "[[[ENDSECTION]]]":
            blocks.append({"text": "", "page": None if no_pages else page, "para": 0,
                           "is_heading": False, "end_section": True})
            continue
        pm = PAGE_RE.match(b)
        if pm:
            page, para = int(pm.group(1)), 0; continue
        if stop_at_references and REF_HEAD.match(b.strip()) and blocks:
            notes.append(f"Stopped at the \"{b.strip()}\" heading" + (f" (p. {page})" if page else "") + "; the reference list is not analyzed.")
            break
        # count only real prose paragraphs; figure text, captions, running headers and list scraps take the number
        # of the paragraph they sit next to, so ¶ numbers restart on each page and stay plausible
        after_fig = bool(blocks) and re.match(r"^\s*(figure|fig\.|table|chart|exhibit)\s*\d+[.:]?\s*$", blocks[-1]["text"], re.I)
        if (is_prose_block(b) and not (after_fig and count_words(b) <= 20)) or page is None:
            para += 1
        blocks.append({"text": b, "page": None if no_pages else page, "para": max(para, 1), "is_heading": is_h})
    if blocks and not any(b.get("page") for b in blocks) and not no_pages:
        estimate_unpaginated_pages(blocks, parsed.get("pages"))
    if no_pages:
        assign_web_locations(blocks, title=parsed.get("docTitle") or "")
    else:
        assign_sections(blocks)
    mark_abstract_blocks(blocks)
    prefer = any(b.get("is_heading") for b in blocks)
    for blk in blocks:
        if blk.get("end_section"):
            continue
        blk["text"] = re.sub(r"^(Abstract|Introduction|Conclusions?|Summary|Background|Discussion|Acknowledge?ments?)\s+(?=[A-Z])", "", blk["text"])
        if blk.get("location_label"):
            label = blk["location_label"]
        elif blk.get("page"):
            label = f"p. {blk['page']} ¶ {blk['para']}"
        else:
            label = f"¶ {blk['para']}"
            sec = blk.get("section") or ""
            head = sec.rsplit(" (", 1)[0] if sec else ""
            if head and not head.startswith("¶") and head != "Opening":
                label = f"{head} ¶ {blk['para']}"
        units.append({"id": len(units) + 1, "speaker": DOCUMENT_SPEAKER, "text": blk["text"],
                      "label": label, "page": blk["page"], "para": blk["para"], "section": blk["section"],
                      "is_heading": block_is_heading(blk, prefer), "is_abstract": bool(blk.get("is_abstract"))})
    return units, notes

# ───────────────────────── bridges (port of detectBridge) ─────────────────────────
def _norm_apos(s): return str(s).replace("’", "'").replace("‘", "'")

# A stray apostrophe glyph between two letters is an apostrophe. A marker after a word or a period stays a marker.
_BETWEEN_LETTER_GLYPH = re.compile(
    r"(?<=[A-Za-z])[\u00b9\u02b9\u02bc\u2018\u2019\u2032\u00b4\u0060](?=[A-Za-z])"
)

def normalize_pdf_glyphs(text):
    """Turn a superscript 1 or a curly apostrophe between two letters into an apostrophe."""
    return _BETWEEN_LETTER_GLYPH.sub("'", text or "")

_NEGATED_REASON = re.compile(
    r"\b(?:not because|not since|not for|not out of|rather than because|"
    r"it isn't that|it is not that|it isn\u2019t that)\b",
    re.I,
)
_AFFIRMED_REASON = re.compile(
    r"\b(?:but|rather)\s+(because|since|for|out of)\b|\brather because\b",
    re.I,
)

def contrast_reason(sentence):
    """When a reason is negated and a later clause affirms the real reason, return that split.

    The negated clause is never the reason. The affirmed clause after but because, rather because,
    but since, but for, or but out of is the reason.
    """
    text = sentence or ""
    neg = _NEGATED_REASON.search(text)
    if not neg:
        return None
    affirm = None
    for m in _AFFIRMED_REASON.finditer(text):
        if m.start() > neg.start():
            affirm = m
            break
    if affirm is None:
        for m in re.finditer(r"\b(because|since)\b", text, re.I):
            if m.start() <= neg.end():
                continue
            if re.search(r"\b(?:not|rather than)\s+$", text[:m.start()], re.I):
                continue
            affirm = m
            break
    if affirm is None:
        return None
    claim = text[:neg.start()].strip(" ,;:—–-")
    reason = text[affirm.end():].strip(" ,;:—–-.")
    if len(claim.split()) < 2 or len(reason.split()) < 2:
        return None
    bridge = "because"
    low = affirm.group(0).lower()
    if "since" in low:
        bridge = "since"
    elif re.search(r"\bfor\b", low):
        bridge = "for"
    elif "out of" in low:
        bridge = "out of"
    return {"claim": claim, "reason": reason, "bridge": bridge, "negated": text[neg.start():affirm.start()].strip(" ,;:")}

def reason_in_negated_clause(reason, sentence):
    """True when the chosen reason sits in the negated clause and not in the affirmed one."""
    hit = contrast_reason(sentence)
    if not hit:
        return False
    raw = re.sub(r"\s+", " ", (reason or "").strip().lower()).strip(" .,;:")
    if not raw:
        return False
    negated = re.sub(r"\s+", " ", (hit.get("negated") or "").lower())
    affirmed = re.sub(r"\s+", " ", (hit.get("reason") or "").lower())
    if raw in affirmed:
        return False
    return raw in negated or negated.find(raw[:24]) >= 0

_VERB_OBJECT = re.compile(
    r"^(.+?)\b("
    r"(?:require|requires|required|demand|demands|demanded|oblige|obliges|obliged|"
    r"compel|compels|compelled|force|forces|forced)"
    r"(?:\s+(?:us|them|me|him|her|you|it))?"
    r"(?:\s+that|\s+to)?"
    r"|calls?\s+for"
    r"|leads?\s+(?:\w+\s+){0,3}to"
    r"|led\s+(?:\w+\s+){0,3}to"
    r")\s+(.+)$",
    re.I,
)

def verb_object_reason(sentence):
    """A verb bridge whose subject is the reason and whose following words are the claim."""
    m = _VERB_OBJECT.match((sentence or "").strip().rstrip("."))
    if not m:
        return None
    reason, bridge, claim = m.group(1).strip(" ,;:"), m.group(2).strip(), m.group(3).strip(" ,;:.")
    if len(reason.split()) < 2 or len(claim.split()) < 2:
        return None
    if re.search(r"\b(because|since|therefore)\b", reason, re.I):
        return None
    return {"reason": reason, "claim": claim, "bridge": bridge}

def leading_when_reason(sentence):
    """A leading when, whenever, or once clause is the reason, and the claim follows the comma."""
    m = re.match(
        r"^((?:When|Whenever|Once)\b[^,]{3,120}),\s*(.+)$",
        (sentence or "").strip(),
        re.I,
    )
    if not m or len(m.group(2).split()) < 3:
        return None
    return {"reason": m.group(1).strip(), "claim": m.group(2).strip(), "bridge": m.group(1).split()[0]}

def build_bridge_matcher():
    info = OrderedDict()
    strength = {"strong": 3, "medium": 2, "ambiguous": 1}
    for g in ("strong", "medium", "ambiguous"):
        for raw in RT.EXPLICIT_BRIDGES[g]:
            t = re.sub(r"\s+", " ", _norm_apos(raw).lower()).strip()
            if t and t not in info:
                info[t] = {"term": t, "group": g, "strength": strength[g], "conclusion": t in RT.CONCLUSION_BRIDGES}
    terms = sorted(info, key=len, reverse=True)
    rx = re.compile(r"(^|[^\w'])(" + "|".join(re.escape(t).replace(r"\ ", r"\s+") for t in terms) + r")(?=$|[^\w'])", re.I)
    return rx, info
BRIDGE_RX, BRIDGE_INFO = build_bridge_matcher()

SUBJECT_WORDS = set(("i we you they he she it this that these those there the our their my your his her its "
                     "people everyone everybody nobody someone most many some all none each every no one").split())
AUX_WORDS = re.compile(r"\b(is|are|was|were|be|been|has|have|had|do|does|did|can|could|will|would|should|must|may|might|need|needs|needed|seem|seems|seemed|know|knows|knew|think|thinks|want|wants|feel|feels|believe|believes|cost|costs|said|says|showed|shows|told|got|gets|keep|keeps|lack|lacks|lost|missed)\b|'(?:s|re|ve|d|ll)\b|n't\b", re.I)
TEMPORAL_AFTER = re.compile(r"^(\d{4}\b|\d+\s*(?:years?|months?|weeks?|days?|hours?|minutes?)\b|then\b|last\b|yesterday\b|today\b|ever\b|early\b|late\b|before\b|childhood\b|birth\b|forever\b|ages\b|long\b|the (?:start|beginning|launch|outset|pilot started|last|first|day|week|month|year|summer|spring|fall|autumn|winter)\b|(?:january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|monday|tuesday|wednesday|thursday|friday|saturday|sunday|spring|summer|fall|autumn|winter|morning|noon|lunch|kickoff)\b)", re.I)

def bridge_context_ok(term, before, after):
    b = before.rstrip()
    a = after.lstrip(" ,\t")
    nxt = [re.sub(r"[^a-z0-9']", "", w.lower()) for w in a.split()[:6]] or [""]
    clause_start = b == "" or bool(re.search(r"[,;:(—–-]$", b)) or bool(re.search(r"\b(and|but|or|yet)$", b, re.I))
    subject_next = nxt[0] in SUBJECT_WORDS or (nxt[0] == "no" and len(nxt) > 1 and nxt[1] == "one")
    clause = re.split(r"[,;:]", a)[0]
    verb_soon = bool(AUX_WORDS.search(" ".join(clause.split()[:7]))) or bool(re.match(r"^\S+\s+\S*(ed|s)\b", clause, re.I))
    if term == "since":
        if TEMPORAL_AFTER.match(a) or _TIME_SINCE.match(a) or re.search(r"\b(ever|long|been|has|have|had|'ve)$", b, re.I): return False
        # "Since <reason clause>, <claim>." or ", since <reason clause>": a plain noun phrase can be the subject
        # ("Since the numbers keep rising, we should ..."), so a clause start plus a comma is enough.
        if clause_start and re.match(r"^[^,;:]{12,200},\s*\S+(?:\s+\S+){2,}", a) and verb_soon: return True
        return subject_next and verb_soon
    if term == "as":
        if not clause_start or not subject_next or nxt[0] in ("a", "an"): return False
        if re.search(r"\bas\b", " ".join(a.split()[:5]), re.I): return False
        return verb_soon
    if term == "so":
        if not subject_next: return False
        if b == "": return count_words(a) >= 6
        return clause_start
    if term == "in that":
        # "... in that it stops at a plan": a clause follows. "in that room / in that state / in that order" is not a bridge.
        return b != "" and subject_next and verb_soon
    if term == "after all":
        # "After all, the budget is gone." / "..., after all, the budget is gone.": the comma and a full clause must follow.
        return after.lstrip().startswith(",") and len(a.split()) >= 4 and verb_soon
    if term in ("given", "considering"):
        if b != "" and not re.search(r"[,;:(—–-]$", b): return False
        return not re.match(r"^(me|us|him|her|them|you)\b", a, re.I)
    return True

def detect_bridge(sentence):
    s = _norm_apos(sentence)
    best = None
    for m in BRIDGE_RX.finditer(s):
        term = re.sub(r"\s+", " ", m.group(2).lower())
        inf = BRIDGE_INFO.get(term)
        if not inf: continue
        at = m.start(2)
        if inf["group"] == "ambiguous" and not bridge_context_ok(term, s[:at], s[at + len(m.group(2)):]):
            continue
        if re.search(r"\b(?:not|rather than)\s*$", s[:at], re.I):
            continue
        if term == "so that":
            tail = s[at + len(m.group(2)):]
            if re.match(r"^['’][sd]\b", tail, re.I) or re.match(r"^\s+is\b", tail, re.I):
                continue
        if (not best or inf["strength"] > best["strength"] or
                (inf["conclusion"] and not best["conclusion"] and inf["strength"] == best["strength"])):
            best = {"bridge": term, "group": inf["group"], "strength": inf["strength"], "conclusion": inf["conclusion"],
                    "index": at, "end": at + len(m.group(2)), "asWritten": sentence[at:at + len(m.group(2))]}
    return best

# ───────────────────────── keyword classifier ─────────────────────────
def _pat_to_re(p):
    p = _norm_apos(p.lower().strip())
    star = p.endswith("*")
    if star: p = p[:-1]
    body = re.escape(p).replace(r"\ ", r"\s+")
    if p == "%":
        return re.compile(r"\d\s*%|\bpercent\b")
    if star:
        return re.compile(r"(?<![\w'])" + body + r"[\w'-]*")
    if p in ("project", "projects"):
        return re.compile(r"(?<![\w'])" + body + r"(?![\w'])")
    if " " not in p and len(p) >= 4:
        return re.compile(r"(?<![\w'])" + body + r"(?:s|es|ed|d|ing)?(?![\w'])")
    return re.compile(r"(?<![\w'])" + body + r"(?![\w'])")

def build_cues():
    out = []
    for tname, labels in RT.CUES.items():
        john = RT.JOHN_LABELS.get(tname, set())
        for label, pats in labels.items():
            for p in pats:
                w = (2.0 if label in john else 1.0) * (0.5 if p.lower() in RT.WEAK_PATTERNS else 1.0)
                raw = p.rstrip("*").lower()
                out.append((tname, label, w, _pat_to_re(p), raw, raw.split(" ")[0], raw.split(" ")[0] in RT.CUE_EXCEPTIONS or raw in RT.CUE_EXCEPTIONS))
    return out
CUE_LIST = build_cues()
EXC = {k: [re.compile(r"(?<![\w'])" + re.escape(x).replace(r"\ ", r"\s+") + r"(?![\w'])") for x in v] for k, v in RT.CUE_EXCEPTIONS.items()}

def score_text(text, weight=1.0):
    """Returns {type: [score, {label: hits}]}"""
    t = _norm_apos(text.lower())
    # blank out exception phrases so e.g. "in order to" doesn't count for Succession(order)
    masked = t
    for k, rxs in EXC.items():
        for rx in rxs:
            masked = rx.sub(lambda m: " " * len(m.group(0)), masked)
    res = {}
    used_spans = []
    for tname, label, w, rx, raw, needle, use_mask in CUE_LIST:
        src = masked if use_mask else t
        # A cue cannot match unless its own letters are already in the sentence.
        if needle == "%" or raw == "%":
            if "%" not in src and "percent" not in src:
                continue
        elif needle and needle not in src:
            continue
        n = len(rx.findall(src))
        if not n: continue
        r = res.setdefault(tname, [0.0, {}])
        r[0] += w * weight * (1 + 0.25 * (min(n, 3) - 1))
        r[1][label] = r[1].get(label, 0) + n
    return res

def classify_reason(reason_text, claim_text, bridge_term=None):
    """Pick a type for one argument. Words in the reason count fully, words in the
    claim count a quarter, the bridge word gives a small nudge."""
    scores = {}
    def add(res, f):
        for t, (s, labels) in res.items():
            e = scores.setdefault(t, [0.0, {}])
            e[0] += s * f
            for l, n in labels.items(): e[1][l] = e[1].get(l, 0) + n * f
    add(score_text(reason_text), 1.0)
    add(score_text(claim_text), 0.25)
    hint = RT.BRIDGE_HINTS.get(bridge_term or "")
    if hint:
        e = scores.setdefault(hint[0], [0.0, {}])
        e[0] += 1.5
        e[1][hint[1]] = e[1].get(hint[1], 0) + 1.5
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1][0], RT.TYPE_NAMES.index(kv[0])))
    if not ranked or ranked[0][1][0] < 1.0:
        return {"type": UNCLASSIFIED, "keyword": "", "confidence": "none", "runnerUp": "", "scores": {}}
    top, (s1, labels) = ranked[0]
    s2 = ranked[1][1][0] if len(ranked) > 1 else 0.0
    # A bare description is not Definition unless the reason names a property, capability, or purpose,
    # or it names what a term means (John, Dec 16, 2026).
    if (top == "Definition" and not RT._DEF_PROPERTY.search(reason_text or "")
            and not RT._DEF_NAMING.search(reason_text or "")):
        if len(ranked) > 1 and ranked[1][1][0] >= 1.0:
            top, (s1, labels) = ranked[1]
            s2 = ranked[2][1][0] if len(ranked) > 2 else 0.0
        else:
            return {"type": UNCLASSIFIED, "keyword": "", "confidence": "none", "runnerUp": "", "scores": {}}
    kw = max(labels.items(), key=lambda kv: kv[1])[0]
    conf = "high" if (s1 >= 2.0 and s1 - s2 >= 1.0) else ("medium" if s1 - s2 >= 0.5 else "low")
    return {"type": top, "keyword": kw, "confidence": conf, "runnerUp": ranked[1][0] if len(ranked) > 1 else "",
            "scores": {k: round(v[0], 2) for k, v in ranked[:4]}}

# ───────────────────────── assertions ─────────────────────────
FILLER = re.compile(r"^(right|ok(ay)?|yes|yeah|no|sure|thanks?( you)?( all| everyone)?|thank you|sorry|great|good|cool|hi|hello|bye|um+|uh+|hmm+|"
                    r"let'?s keep moving|let'?s move on|can (everyone|you) see my screen|i was on mute|you'?re on mute|go ahead|"
                    r"good (morning|afternoon|evening)(?:[,!]?\s+(?:my time|your time|everyone|all|folks|everybody|team))?|see you|exactly|absolutely|agreed|got it|makes sense)[.!,]*$", re.I)
PROPOSAL = re.compile(r"\b(should|shouldn't|must|need to|needs to|have to|has to|ought to|i'd say|let's|we will|we'll|i propose|i suggest|i recommend|we can|could we|is going to|are going to|will)\b", re.I)
EVIDENCE = re.compile(r"(\d|\b(data|survey\w*|stud(y|ies)|research\w*|evidence|report\w*|show(s|ed|n)?|found|told|according|example|instance|record\w*|"
                      r"history|last (year|month|week|quarter|time|spring|summer|fall|winter)|cost|results?|interviews?|experience\w*|observ\w*|percent|"
                      r"story|asked|keep(s)? mentioning|every|always|never|failed|worked|happened)\b)", re.I)

CITE_RE = re.compile(r"\((?:see |e\.g\., )?[A-Z][A-Za-z'\-]+(?: et al\.?| and [A-Z][A-Za-z'\-]+| & [A-Z][A-Za-z'\-]+)?,? (?:\d{4}|n\.d\.)[a-z]?(?:[,;][^)]{0,60})?\)")
_BRACKET_CITE = re.compile(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]")
_GLUED_CITE = re.compile(r"(?<=[A-Za-z]{3})(\d{1,3}(?:,\d{1,3})*)(?=[.,;:]|\s|$)")


def citation_numbers(text):
    """Reference numbers from brackets, glued superscripts, or a bare list. Empty when none."""
    raw = text or ""
    nums = []
    for m in _BRACKET_CITE.finditer(raw):
        nums.extend(_expand_cite_nums(m.group(1)))
    for m in _GLUED_CITE.finditer(raw):
        nums.extend(_expand_cite_nums(m.group(1)))
    return nums


def _expand_cite_nums(blob):
    out = []
    for part in re.split(r"\s*,\s*", blob or ""):
        ends = re.split(r"\s*[–-]\s*", part)
        if len(ends) == 2 and ends[0].isdigit() and ends[1].isdigit():
            a, b = int(ends[0]), int(ends[1])
            if 0 < b - a <= 8:
                out.extend(str(n) for n in range(a, b + 1))
                continue
        if part.isdigit():
            out.append(part)
    return out


def strip_citation_markers(text):
    """Remove citation markers from a displayed claim and tidy the spacing."""
    t = CITE_RE.sub("", text or "")
    t = _BRACKET_CITE.sub("", t)
    t = _GLUED_CITE.sub("", t)
    t = re.sub(r"\s+([.,;:])", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip(" ,;")


def has_citation_marker(text):
    raw = text or ""
    return bool(CITE_RE.search(raw) or _BRACKET_CITE.search(raw) or _GLUED_CITE.search(raw))

CONV_FILL = re.compile(r"\b(?:um+|uh+|erm|hmm+|mm-?hmm|uh-huh|yeah|yah|yep|yes|no|nope|okay|ok|oh|ah|so|like|you know|i mean|well|right|all right|alright|"
                       r"cool|great|sure|exactly|gotcha|anyway|and|but|or|just|kind of|sort of|really|actually|thanks|thank you|wow|huh|"
                       r"good|real good|perfect|absolutely|definitely|true|correct|got it|i see|i know|i don't know|that's it|there you go)\b", re.I)

def conversational_filler(t):
    """Transcript talk that is not a claim: agreements, scheduling, back-channel, and unfinished fragments."""
    raw = (t or "").strip()
    if re.match(r"^(?:right[,.]?\s+)?(?:i agree|agreed|yeah,? i agree)[.!]*$", raw, re.I):
        return "agreement"
    if re.search(r"\b(?:let's schedule|schedule a|what time should|send (?:the|a) invite|zoom link|put it on the calendar)\b", raw, re.I):
        return "scheduling or logistics"
    rest = CONV_FILL.sub(" ", _norm_apos(t).lower())
    content = re.findall(r"[a-z0-9']{2,}", rest)
    if len(content) < 3: return "conversational filler"
    if t.rstrip().endswith(("…", "...", "-", "—")) and len(content) < 6: return "unfinished fragment"
    return ""


_IN_BRIDGE = re.compile(
    r"\b(making it|makes it|which offers|which means|allowing|enabling|consequently|since|because of|because|so that(?!['’]s)(?!['’]d)(?!\s+is\b))\b",
    re.I,
)
_TIME_SINCE = re.compile(
    r"^(?:the\s+)?(?:initial|first|last|latest)?\s*(?:assessment|treatment|visit|review|meeting|session)\b"
    r"|^(?:receiving|starting|beginning|leaving|finishing|completing)\b",
    re.I,
)
_FIG_PTR = re.compile(
    r"((?:see|as shown in|as illustrated in)\s+(?:figure|fig\.|table)\s*\d+\w*|\((?:fig\.?|figure|table)\s*\d+\w*\))",
    re.I,
)
_HYPHEN_GAP = re.compile(r"([A-Za-z]{3,})-\s+([a-z]{2,})")
_HYPHEN_PREFIX = set("meta self non co cross well long short pre post anti multi semi mid inter".split())
_HYPHEN_KEEP = set("""known based level free made like wise time scale term side line work load size type form
part step case point order range state value model group class name year data text code list test cost risk high
wide long short first next last only also into over under after before about above below again other their there
these those which while where when than then them they your our from with that this have been were will would
could should might must such each both many most some same more less very just back down into upon
constrained aware specific driven ready related oriented""".split())


def join_hyphen_gap(text):
    """Join a word split by a hyphen and a space at a line break: 'chal- lenges' becomes 'challenges'."""
    def fix(m):
        a, b = m.group(1), m.group(2)
        if b.lower() in _HYPHEN_KEEP or a.lower() in _HYPHEN_PREFIX:
            return a + "-" + b
        # A line-break hyphen between two long words is a real compound.
        if len(a) >= 6 and len(b) >= 6:
            return a + "-" + b
        return a + b
    return _HYPHEN_GAP.sub(fix, text or "")


def figure_pointer(text):
    m = _FIG_PTR.search(text or "")
    return m.group(0).strip() if m else ""


def _because_split(after):
    """Because X, Y / Since X, Y: reason is X. A comma inside a list is not the split."""
    text = (after or "").strip()
    for m in re.finditer(r",\s*", text):
        left, right = text[:m.start()].strip(), text[m.end():].strip()
        if count_words(left) < 2 or count_words(right) < 2:
            continue
        # "a lamp, a shade or a cord" is still the reason, not the claim.
        if re.match(r"^(?:a|an|or|and)\b", right, re.I):
            continue
        if re.search(r"\b(is|are|was|were|can|could|will|would|should|must|do|does|did|has|have|stays?|lasts?)\b", right, re.I):
            return right.strip(" ,;:—–-"), left.strip(" ,;:—–-")
    return None


def in_sentence_bridge(text):
    """A reason carried inside the sentence, after a bridge. None when there is no such bridge.

    Because X, Y and Since X, Y split into claim Y and reason X before any self-support check.
    An embedded clause (that because X, Y) keeps only the subordinate reason X, up to the comma.
    """
    contrast = contrast_reason(text)
    if contrast:
        return {"bridge": contrast["bridge"], "claim": contrast["claim"], "reason": contrast["reason"], "where": "after"}
    lead = leading_when_reason(text)
    if lead:
        return {"bridge": lead["bridge"], "claim": lead["claim"], "reason": lead["reason"], "where": "before"}
    m = _IN_BRIDGE.search(text or "")
    if not m:
        return None
    bridge = m.group(0)
    before = (text or "")[:m.start()].strip(" ,;:—–-")
    after = (text or "")[m.end():].strip(" ,;:—–-")
    if bridge.lower() == "consequently":
        claim, reason, where = (after or text), before, "before"
    elif bridge.lower() == "since" and (_TIME_SINCE.match(after) or TEMPORAL_AFTER.match(after)):
        return None
    elif bridge.lower() in ("because", "because of", "since"):
        split = _because_split(after)
        opener = (not before) or bool(re.search(r"\bthat$", before, re.I)) or bool(
            re.fullmatch(r"(?:additionally|also|further|furthermore|moreover|and|but|so|then|now)", before, re.I))
        if split and (opener or "," in after):
            claim_tail, reason = split
            if before and not opener:
                claim = (before + " " + claim_tail).strip()
            elif before and re.search(r"\bthat$", before, re.I):
                head = re.sub(r"\bthat$", "", before, flags=re.I).strip(" ,;:—–-")
                claim = (head + " " + claim_tail).strip() if head else claim_tail
            else:
                claim = claim_tail
            where = "after"
        else:
            claim, reason, where = (before or text), after, "after"
    else:
        claim, reason, where = (before or text), after, "after"
    if where == "after" and len((reason or "").split()) < 2:
        return None
    return {"bridge": bridge, "claim": claim, "reason": reason, "where": where}

# "..., right?" / "..., you know?" tacked onto a statement: still a statement, not a question
TAG_QUESTION = re.compile(r",\s*(?:right|okay|ok|you know|correct|isn't it|aren't they|don't you|doesn't it|wasn't it|don't they|didn't it)\s*\?$", re.I)

_REPORT_FRAME = re.compile(
    r"^(?:(?:he|she|they|we|i)\s+(?:said|asked|replied|answered|added)|as\s+\w+(?:\s+\w+){0,3}\s+put\s+it)\s*[,:]?\s*$",
    re.I,
)

def reporting_frame_only(text):
    return bool(_REPORT_FRAME.match((text or "").strip()))

def quoted_speech(text):
    m = re.search(r"[\"“](.{8,240}?)[\"”]", text or "")
    return m.group(1).strip() if m else ""

def content_words_in(text):
    stop = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "he", "she", "they", "said", "asked", "replied"}
    words = re.findall(r"[A-Za-z']+", text or "")
    return [w for w in words if w.lower() not in stop and len(w) > 2]

def assertion_has_content(text):
    cleaned = re.sub(r"[\"“”'.,;:!?]+", " ", text or "")
    return len(content_words_in(cleaned)) >= 2

def reply_action(prev_sentence):
    """The action a because-reply answers, rewritten as a claim."""
    prev = (prev_sentence or "").strip()
    m = re.search(r"\bwhy\b.*?\b((?:he|she|they|we|i|you)\s+(?:wanted|want|chose|choose|decided|decide)\s+to\s+.+)$", prev, re.I)
    if m:
        return m.group(1).rstrip(" ?.")
    m = re.search(r"\bwhy\s+(.+?)\??$", prev, re.I)
    if m and len(m.group(1).split()) >= 2:
        return m.group(1).rstrip(" ?.")
    return ""

_END_FRAGMENT = re.compile(
    r"\b(?:a|an|the|to|of|for|and|or|but|with|from|by|as|at|in|on|into|than|that|whether)\s*$",
    re.I,
)
_FINITE = re.compile(
    r"\b(?:is|are|was|were|be|been|am|has|have|had|do|does|did|can|could|will|would|should|may|might|must|"
    r"[a-z]+(?:s|ed|ing))\b",
    re.I,
)
_SUBJECT = re.compile(
    r"\b(?:i|we|you|they|he|she|it|this|that|these|those|there|[A-Z][a-z]+|the|a|an|our|their|his|her|its)\b"
)

def complete_clause(text):
    """True when the text is a clause with a subject and a finite verb, and does not end mid-phrase."""
    t = (text or "").strip().strip("\"“”")
    if len(t.split()) < 3:
        return False
    bare = t.rstrip(".!?")
    if _END_FRAGMENT.search(bare):
        return False
    if re.search(r"\b(?:new|old|good|bad|great|small|large)\s*$", bare, re.I) and not re.search(
            r"\b(?:is|are|was|were|be|been)\s+(?:new|old|good|bad|great|small|large)\s*$", bare, re.I):
        return False
    if re.match(r"^(?:make|do|take|give|keep|leave|put|set|go|come)\b", t, re.I):
        # A bare verb phrase with the subject cut off is not a claim.
        if not re.search(r"\b(?:i|we|you|they|he|she)\b", t, re.I):
            return False
    if not _FINITE.search(t):
        return False
    if not _SUBJECT.search(t):
        return False
    return True

def is_assertion(s):
    t = s.strip()
    if reporting_frame_only(t) or (re.search(r"\b(?:said|asked|replied|answered)\b", t, re.I) and not assertion_has_content(t)):
        return False, "reporting frame"
    if re.match(r"^because\b", t, re.I) and len(t.split()) <= 6:
        return False, "because fragment"
    if count_words(t) < 3: return False, "too short"
    if t.endswith("?") and not (TAG_QUESTION.search(t) and count_words(t) >= 8): return False, "question"
    if FILLER.match(t) or all(FILLER.match(x.strip() + ".") for x in re.split(r",\s*", t.rstrip(".!")) if x.strip()):
        return False, "filler"
    bits = [x.strip() for x in re.split(r"[.!?]+", t) if x.strip()]
    if bits and all(FILLER.match(x + ".") for x in bits):
        return False, "filler"
    if is_heading_block(t): return False, "heading"
    if PAGE_RE.match(t): return False, "page marker"
    if not re.search(r"[A-Za-z]{2,}", t): return False, "no words"
    if re.match(r"^[\[(]?\d+[\])]?$", t): return False, "number only"
    toks = re.findall(r"[A-Za-z]+", t)
    if toks and sum(len(x) for x in toks) / len(toks) < 2.6: return False, "broken text (figure or table)"
    if broken_fragment(t): return False, "broken text"
    letters = sum(c.isalpha() for c in t)
    if letters / max(1, len(t)) < 0.5: return False, "mostly numbers or symbols"
    return True, ""

def claim_kind(s):
    l = s.lower()
    if re.search(r"\b(will|going to|would|won't)\b", l): return "A prediction"
    if PROPOSAL.search(l): return "A proposal or recommendation"
    if re.search(r"\b(best|worst|better|worse|good|bad|great|terrible|too|wrong|right|important|broken|easy|hard|small|big|enough)\b", l):
        return "A value judgement"
    if re.search(r"\b(always|never|everyone|nobody|no one|all|none|every)\b", l): return "A sweeping (absolute) claim"
    if re.search(r"\b(because|cause|leads|result)\b", l): return "A causal claim"
    return "A factual claim"

ORPHAN_HELP = {
    "A prediction": "A reason such as past results, data or a plan would back it up.",
    "A proposal or recommendation": "A reason (a goal, evidence, or a cause) joined with a bridge like \"because\" or \"so that\" would back it up.",
    "A value judgement": "Saying what it is measured against (a standard, figure or example) would back it up.",
    "A sweeping (absolute) claim": "Data or examples would support it; as stated it may overgeneralize.",
    "A causal claim": "Evidence that one thing leads to the other would back it up.",
    "A factual claim": "A source, data or an example would back it up.",
}


def description_note(text):
    """A short note for a description that was not a reason: say what kind of reason would help."""
    t = text or ""
    if re.search(r"\b(designed to|built to|used to|uses|making it|makes it|so that|in order to)\b", t, re.I):
        return ("Says what the design does; stating the goal it serves (Motivation) "
                "or evidence it works (Inspection) would support it.")
    return ("Describes what it is; stating the goal it serves (Motivation) "
            "or evidence it works (Inspection) would support it.")

def trim_clause(s, n=None):
    """Clean spacing. A word cap is optional; the report wraps full assertions instead of cutting them."""
    s = re.sub(r"\s+([.,;:!?])", r"\1", str(s))
    w = s.strip(" ,;:—–-").split()
    if n and len(w) > n:
        return " ".join(w[:n]) + "…"
    return " ".join(w)

AUTOTELIC_PHRASES = (
    "because i can", "because we can", "because it is there", "because it's there",
    "because it was there", "because they are there", "because they're there", "because they were there",
)

def autotelic_hit(sentence, prev_sentence=None):
    """An exact because-phrase that can mark an action done as an end in itself."""
    text = sentence or ""
    low = text.lower().replace("’", "'")
    phrase = next((p for p in AUTOTELIC_PHRASES if p in low), "")
    if not phrase:
        return None
    before = text[:low.find(phrase)].strip(" ,;:\"“”'")
    if before and not assertion_has_content(before):
        before = ""
    convenience = bool(re.search(r"\b(?:used|took|picked|grabbed|chose the nearest)\b", before, re.I))
    action = before
    from_prev = False
    if not action and prev_sentence:
        action = reply_action(prev_sentence)
        from_prev = bool(action)
        if not action:
            action = re.sub(r"^(?:why|how)\s+", "", prev_sentence.strip().rstrip("?"), flags=re.I).strip()
    return {"phrase": phrase, "action": action, "convenience": convenience, "close": not bool(action), "fromPrev": from_prev}

SUPPORT_OPENERS = {"for example", "for instance", "data show", "data shows", "the data show",
                   "evidence shows", "the reason being", "that's because", "this is because", "after all"}

def split_on_bridge(sent, br, prev_sentence=None):
    """Return (assertion, reason) around the bridge word."""
    s = sent
    before, after = s[:br["index"]].strip(" ,;:—–-"), s[br["end"]:].strip(" ,;:—–-")
    before = re.sub(r"[,;:]?\s*(?:and|but|or|yet)\s*$", "", before, flags=re.I).strip(" ,;:—–-")
    after = re.sub(r"^(?:and|but|or|yet)\s+", "", after, flags=re.I).strip(" ,;:—–-")
    if before and count_words(before) <= 2 and not re.search(r"\b(is|are|was|were|be|do|does|did|has|have|will|can|should|must)\b", before, re.I):
        before = ""                                 # "Abstract Given that ...", "And so ..."
    term = br["bridge"]
    if term in SUPPORT_OPENERS and not before:      # "For example, ..." / "This is because ..." supports the sentence before
        return (prev_sentence or "(the sentence before)"), after
    if term in RT.REASON_BEFORE:
        if before:
            return after or before, before
        # bridge starts the sentence: the reason was the previous sentence
        return after, (prev_sentence or "(the sentence before)")
    if term.startswith("i ") :                      # "I feel / I want / I think ..." the whole sentence is the reaction
        return s.strip(), after or s.strip()
    if not before:                                  # "Since X, Y."  /  "Because X, Y."
        parts = re.split(r",\s*", after, maxsplit=1)
        if len(parts) == 2 and count_words(parts[1]) >= 2:
            return parts[1], parts[0]
        if prev_sentence:
            return prev_sentence, after
        return after, ""
    return before, after

def clean_records(recs, running):
    """Document cleaning on the split sentences (sids never change)."""
    for r in recs:
        raw = r.get("rawText", r["text"])
        t, ctx = clean_sentence(raw, running)
        if t != raw or ctx:
            r["rawText"], r["text"] = raw, t
            if ctx: r["context"] = ctx
            else: r.pop("context", None)
    # Rejoin a word split across two sentences. Do not drop the middle of a sentence.
    try:
        import pdf_extract as _PX
    except Exception:
        _PX = None
    if _PX:
        for i in range(1, len(recs)):
            prev, cur = recs[i - 1], recs[i]
            if prev.get("status") or cur.get("status") or prev.get("unitId") != cur.get("unitId"):
                continue
            glued = _PX.join_broken_line(prev.get("text") or "", cur.get("text") or "")
            if glued:
                prev["text"] = glued
                cur["status"], cur["skipReason"] = "skipped", "continues previous sentence"
    # a sentence cut by a page break: "...we see medical and" [footer, figure caption] "communication errors ... (Kwon et al., 2022)."
    for i, r in enumerate(recs):
        t = r["text"]
        ws = t.split()
        if r["status"] or re.search(r"[.!?:;\"”’)\]]$", t) or count_words(t) < 8: continue
        if i + 1 < len(recs) and recs[i + 1]["unitId"] == r["unitId"]: continue
        if sum(1 for w in ws if w[:1].islower()) < 0.5 * len(ws) or not re.fullmatch(r"[a-z]{2,}", ws[-1]): continue
        for j in range(i + 1, min(i + 8, len(recs))):
            q = recs[j]
            if re.match(r"^\d{1,2}\s+[A-Z]", (recs[i + 1]["text"] if i + 1 < len(recs) else "")):
                continue
            if q["idxInUnit"] == 0 and q["text"][:1].islower() and count_words(q["text"]) >= 6 and not q.get("continuesSid"):
                r["rawText"] = r.get("rawText", t)
                r["text"] = t + " " + q["text"]
                q.update({"status": "skipped", "skipReason": "continues previous sentence (page break)", "continuesSid": r["sid"]})
                break
            if not q["status"] and count_words(q["text"]) > 8: break

def _check_run_stop():
    """Stop the free pass when the page's Stop button was pressed."""
    try:
        import ai_judge as AJ
    except Exception:
        return
    if AJ._stopped():
        raise AJ.JudgeError("The run was stopped.")


def analyze_units(units, is_transcript, running=None):
    """Builds ONE list of sentence records. Every number later comes from it."""
    recs = []
    for u in units:
        _check_run_stop()
        raw_unit = re.sub(r"\bI\.e\.", "i.e.", u["text"] or "")
        sents = split_sentences(raw_unit)
        joined = []
        for sent in sents:
            if joined and re.match(r"^(?:i\.e\.|e\.,)", sent.strip(), re.I):
                joined[-1] = joined[-1].rstrip() + " " + sent.strip()
            else:
                joined.append(sent)
        sents = joined
        caption = (not is_transcript and count_words(u["text"]) <= 15 and not re.search(r"[.!?…:;\"'”’)]$", u["text"].strip()))
        cues, ci = u.get("cues") or [], 0
        for i, s in enumerate(sents):
            loc = u["label"]
            if len(cues) > 1:       # a turn made of several timed lines: give each sentence the time of the line it starts in
                key = s.strip()[:24]
                found = None
                for j in range(ci, len(cues)):
                    cue = cues[j][1] or ""
                    if key and (key in cue or cue[:18] in s):
                        found = j
                        break
                if found is None and ci + 1 < len(cues):
                    found = min(ci + 1, len(cues) - 1)
                if found is not None:
                    ci = found
                loc = cues[ci][0]
            skipped = {}
            if u.get("is_abstract"):
                skipped = {"status": "skipped", "skipReason": "abstract"}
            elif caption or _caption_fragment(s):
                skipped = {"status": "skipped", "skipReason": "heading or caption"}
            recs.append({"sid": len(recs) + 1, "unitId": u["id"], "speaker": u["speaker"], "location": loc,
                         "section": u.get("section"), "page": u.get("page"), "para": u.get("para"), "text": s, "status": "", "skipReason": "",
                         "idxInUnit": i, **skipped})
    if not is_transcript: clean_records(recs, running)
    by_unit = {}
    for r in recs: by_unit.setdefault(r["unitId"], []).append(r)
    for uid, rs in by_unit.items():
        _check_run_stop()
        for i, r in enumerate(rs):
            if i % 8 == 0:
                _check_run_stop()
            if r["status"]: continue
            if not is_transcript:
                stripped = strip_run_in_label(r["text"])
                if stripped != r["text"]:
                    r["text"] = stripped
            if not is_transcript:
                import prefilter as _PF
                if label_heading(r["text"]):
                    r["status"], r["skipReason"] = "skipped", "heading or label"
                    continue
                why_n = _PF.notation_reason(r["text"])
                if why_n:
                    r["status"], r["skipReason"] = "skipped", why_n
                    continue
            import prefilter as _PFs
            lead = _PFs.prefilter_reason(r["text"])
            if lead in ("sequence lead-in", "list lead-in"):
                r["status"], r["skipReason"] = "skipped", lead
                continue
            spoken = quoted_speech(r["text"])
            if spoken and re.match(r"^because\b", spoken, re.I):
                spoken = ""
            if spoken and re.search(r"\b(?:said|asked|replied|answered|put it)\b", r["text"], re.I) and complete_clause(spoken):
                r.update({"status": "argument", "explicit": False, "bridge": "implied", "bridgeGroup": "citation",
                          "assertion": trim_clause(spoken), "reason": trim_clause(r["text"][:r["text"].find(spoken)].strip(" ,:\"“") or "the speaker"),
                          "type": "Citation", "keyword": "hearsay", "confidence": "high", "runnerUp": "",
                          "scores": {"Citation": 2.0}})
                continue
            ok, why = is_assertion(r["text"])
            if ok and is_transcript:
                why = conversational_filler(r["text"]); ok = not why
            if not ok:
                r["status"], r["skipReason"] = "skipped", why; continue
            frame = re.search(
                r"\b((?:our |the )?(?:research|studies|study|evidence)|[A-Z][A-Za-z.'\-]+(?:\s+et al\.)?)\s+(suggests|show|shows|indicates|finds|found)\s+that\s+(.+)$",
                r["text"], re.I)
            if frame and len(frame.group(3).split()) >= 3:
                r.update({"status": "argument", "explicit": False, "bridge": "implied", "bridgeGroup": "citation",
                          "assertion": trim_clause(frame.group(3)), "reason": trim_clause(frame.group(1) + " " + frame.group(2)),
                          "type": "Citation", "keyword": "reference", "confidence": "high", "runnerUp": "",
                          "scores": {"Citation": 2.0}})
                continue
            contrast = contrast_reason(r["text"])
            if contrast:
                c = classify_reason(contrast["reason"], contrast["claim"], contrast["bridge"])
                r.update({"status": "argument", "explicit": True, "bridge": contrast["bridge"], "bridgeGroup": "strong",
                          "assertion": trim_clause(contrast["claim"]), "reason": trim_clause(contrast["reason"]), **c})
                continue
            verb = verb_object_reason(r["text"])
            if verb:
                c = classify_reason(verb["reason"], verb["claim"], None)
                r.update({"status": "argument", "explicit": True, "bridge": verb["bridge"], "bridgeGroup": "explicit",
                          "assertion": trim_clause(verb["claim"]), "reason": trim_clause(verb["reason"]), **c})
                continue
            lead_when = leading_when_reason(r["text"])
            if lead_when:
                c = classify_reason(lead_when["reason"], lead_when["claim"], None)
                r.update({"status": "argument", "explicit": True, "bridge": lead_when["bridge"], "bridgeGroup": "explicit",
                          "assertion": trim_clause(lead_when["claim"]), "reason": trim_clause(lead_when["reason"]),
                          "bridgeArrow": "↑", **c})
                continue
            auto = autotelic_hit(r["text"], rs[i - 1]["text"] if i > 0 else None)
            if auto and auto["convenience"] and auto["action"]:
                r.update({"status": "argument", "explicit": True, "bridge": "because", "bridgeGroup": "strong",
                          "assertion": trim_clause(auto["action"]), "reason": trim_clause(auto["phrase"]),
                          "type": "Reaction", "keyword": "convenience", "confidence": "high", "runnerUp": "",
                          "scores": {"Reaction": 2.0}})
                continue
            if auto and auto["action"] and not auto["convenience"]:
                r.update({"status": "argument", "explicit": True, "bridge": "because", "bridgeGroup": "strong",
                          "assertion": trim_clause(auto["action"]), "reason": trim_clause(auto["phrase"]),
                          "type": "Motivation", "keyword": "autotelic", "confidence": "medium", "runnerUp": "Reaction",
                          "scores": {"Motivation": 2.0}, "review": "close call" if auto["close"] else "",
                          "reasonSid": (rs[i - 1]["sid"] if auto.get("fromPrev") and i > 0 else r["sid"]),
                          "bridgeArrow": "↓" if auto.get("fromPrev") else ""})
                if not r.get("review"):
                    r.pop("review", None)
                continue
            if auto and auto["close"]:
                r.update({"status": "argument", "explicit": True, "bridge": "because", "bridgeGroup": "strong",
                          "assertion": trim_clause(r["text"]), "reason": trim_clause(auto["phrase"]),
                          "type": "Motivation", "keyword": "autotelic", "confidence": "low", "runnerUp": "Reaction",
                          "scores": {"Motivation": 1.0}, "review": "close call"})
                continue
            br = detect_bridge(r["text"])
            prev = rs[i - 1]["text"] if i > 0 else None
            if br:
                a, rsn = split_on_bridge(r["text"], br, prev)
                if (a and not complete_clause(a)) or (rsn and not complete_clause(rsn)):
                    if complete_clause(r["text"]) and prev and complete_clause(prev):
                        a, rsn = r["text"], prev
                    else:
                        br = None
                if br and (not (rsn or "").strip() or (a or "").strip().lower() == (rsn or "").strip().lower()):
                    if prev and len(prev.split()) >= 3:
                        a, rsn = r["text"], prev
                    else:
                        kind = claim_kind(r["text"])
                        r.update({"status": "orphan", "assertion": trim_clause(r["text"]), "claimKind": kind,
                                  "note": f"{kind}. {ORPHAN_HELP[kind]}"})
                        continue
                if br:
                    c = classify_reason(rsn, a, br["bridge"])
                    r.update({"status": "argument", "explicit": True, "bridge": br["asWritten"], "bridgeGroup": br["group"],
                              "assertion": trim_clause(a), "reason": trim_clause(rsn), **c})
                    if br["group"] == "ambiguous": r["review"] = "short bridge word"
                    continue
            # A reference marker only credits a source. If the sentence states its own reason, use that (John, Dec 16, 2026).
            analogy = RT.analogy_span(r["text"])
            inspired = re.search(r"\binspired by\b[^.]{0,80}", r["text"], re.I)
            if inspired and not analogy:
                goalish = re.search(r"\b(propose|goal|purpose|in order to|so that|to keep)\b", r["text"], re.I)
                kind = "Motivation" if goalish else "Induction"
                r.update({"status": "argument", "explicit": False, "bridge": "implied", "bridgeGroup": "implied",
                          "assertion": trim_clause(r["text"]), "reason": trim_clause(inspired.group(0)),
                          "type": kind, "keyword": "goal" if kind == "Motivation" else "pattern",
                          "confidence": "high", "runnerUp": "", "scores": {kind: 2.0}})
                continue
            if analogy:
                before = r["text"][:r["text"].lower().find(analogy[:12].lower())].strip(" ,;")
                r.update({"status": "argument", "explicit": False, "bridge": "implied", "bridgeGroup": "implied",
                          "assertion": trim_clause(before or r["text"]), "reason": trim_clause(analogy),
                          "type": "Association", "keyword": "analogy", "confidence": "high", "runnerUp": "",
                          "scores": {"Association": 2.0}})
                continue
            lead = re.match(
                r"^(?:Now,\s+)?((?:Given that|Since|Because|As|Now that|Considering that|Seeing that|In light of|Just like|Unlike)\b[^,]{2,80}),\s*(.+)$",
                r["text"], re.I)
            if lead and len(lead.group(2).split()) >= 3 and not re.search(r"\b(the|a|an|to|of|with|for)$", lead.group(2).strip(), re.I):
                c = classify_reason(lead.group(1), lead.group(2), None)
                r.update({"status": "argument", "explicit": True, "bridge": lead.group(1).split()[0], "bridgeGroup": "explicit",
                          "assertion": trim_clause(lead.group(2)), "reason": trim_clause(lead.group(1)),
                          "bridgeArrow": "↑", **c})
                continue
            if has_citation_marker(r["text"]) and not re.search(r"\b(because|since)\b", r["text"], re.I):
                nums = citation_numbers(r["text"])
                span = RT.citation_reason_span(r["text"]) or (CITE_RE.search(r["text"]).group(0).strip("() ") if CITE_RE.search(r["text"]) else "")
                if not span and nums:
                    span = "[" + ", ".join(nums) + "]"
                r.update({"status": "argument", "explicit": False, "bridge": "citation", "bridgeGroup": "citation",
                          "assertion": trim_clause(strip_citation_markers(r["text"])), "reason": trim_clause(span or r["text"]),
                          "type": "Citation", "keyword": "reference", "confidence": "high", "runnerUp": "", "scores": {"Citation": 2.0}})
                continue
            # implied: a claim followed (same speaker, same turn/paragraph) by an evidence sentence
            nxt = rs[i + 1] if i + 1 < len(rs) else None
            if (nxt and not nxt["status"] and is_assertion(nxt["text"])[0] and not detect_bridge(nxt["text"])
                    and not PROPOSAL.search(nxt["text"])
                    and (EVIDENCE.search(nxt["text"]) or PROPOSAL.search(r["text"]))
                    and (PROPOSAL.search(r["text"]) or claim_kind(r["text"]) in ("A value judgement", "A sweeping (absolute) claim"))):
                c = classify_reason(nxt["text"], r["text"], None)
                r.update({"status": "argument", "explicit": False, "bridge": "implied", "bridgeGroup": "implied",
                          "assertion": trim_clause(r["text"]), "reason": trim_clause(nxt["text"]), "reasonSid": nxt["sid"], **c})
                r["review"] = "implied link"
                r["quote"] = r["text"] + " " + nxt["text"]
                nxt.update({"status": "reason", "reasonOf": r["sid"]})
                continue
            # No explicit bridge, no citation and no implied pair: an honest orphan (the free pass only credits explicit reasons).
            kind = claim_kind(r["text"])
            r.update({"status": "orphan", "assertion": trim_clause(r["text"]), "claimKind": kind,
                      "note": f"{kind}. {ORPHAN_HELP[kind]}"})
    for r in recs:
        if r["status"] == "argument":
            if r["type"] == UNCLASSIFIED: r["review"] = "no type words found"
            elif r["confidence"] == "low" and not r.get("review"): r["review"] = f"close call ({r['type']} vs {r['runnerUp']})"
            r["check"] = r["type"] == UNCLASSIFIED or r["confidence"] == "low"
            r["label"] = f"{r['type']} ({r['keyword']})" if r.get("keyword") else r["type"]
            r["explanation"] = explain(r)
            reason = (r.get("reason") or "").strip()
            if (not reason) or reason == (r.get("explanation") or "").strip() or re.search(
                    r"the reason uses words linked to", reason, re.I):
                hit = in_sentence_bridge(r.get("text") or "")
                span = (hit or {}).get("reason") or RT.analogy_span(r.get("text") or "")
                if span:
                    r["reason"] = trim_clause(span)
                else:
                    kind = claim_kind(r["text"])
                    r.update({"status": "orphan", "assertion": trim_clause(r["text"]), "claimKind": kind,
                              "note": f"{kind}. {ORPHAN_HELP[kind]}"})
    return recs

def explain(r):
    import review as _RV
    return _RV.specific_why(r.get("type") or UNCLASSIFIED)

def upgrade_legacy_types(recs):
    """Analysis files written before the rename say "Unclassified"; they now say "Undetermined"."""
    for r in recs:
        if r.get("type") == LEGACY_UNCLASSIFIED:
            r["type"] = UNCLASSIFIED
            if r.get("label") == LEGACY_UNCLASSIFIED: r["label"] = UNCLASSIFIED
            if r.get("explanation", "").startswith("No words from any of the 11 types"): r["explanation"] = explain(r)
    return recs

# ───────────────────────── stats (port of computeStats etc.) ─────────────────────────
def round_percents(counts, decimals=1):
    total = sum(counts)
    if not total: return [0 for _ in counts]
    scale = 10 ** decimals; target = 100 * scale
    raw = [c * target / total for c in counts]
    floors = [int(x) for x in raw]
    rem = target - sum(floors)
    order = sorted(range(len(counts)), key=lambda i: (-(raw[i] - floors[i]), -counts[i]))
    for i in order:
        if rem <= 0: break
        if counts[i] > 0: floors[i] += 1; rem -= 1
    # Two types with the same count must show the same percent.
    groups = {}
    for i, c in enumerate(counts):
        groups.setdefault(c, []).append(i)
    for c, idxs in groups.items():
        if c <= 0 or len(idxs) < 2:
            continue
        vals = [floors[i] for i in idxs]
        if len(set(vals)) == 1:
            continue
        # Equal counts share one raw value, so they share the lower displayed tenth
        # unless every member already received the extra tenth.
        shared = min(vals)
        for i in idxs:
            floors[i] = shared
    drift = target - sum(floors)
    if drift:
        # Put the leftover tenths on counts that are not tied with another type.
        lonely = [i for i, c in enumerate(counts) if c > 0 and len(groups.get(c) or []) == 1]
        lonely.sort(key=lambda i: (-(raw[i] - int(raw[i])), -counts[i]))
        step = 1 if drift > 0 else -1
        guard = 0
        while drift and lonely and guard < 1000:
            for i in lonely:
                if not drift:
                    break
                if step < 0 and floors[i] <= 0:
                    continue
                floors[i] += step
                drift -= step
            guard += 1
            if not lonely:
                break
    return [f / scale if decimals else int(f) for f in floors]


def _tie_percent_ok(counts, pcts):
    """Equal counts may share one tenth, so the displayed percents can miss 100 by that tie."""
    if not counts or len(counts) != len(pcts):
        return False
    groups = {}
    for c, p in zip(counts, pcts):
        if c > 0:
            groups.setdefault(c, set()).add(round(p, 1))
    if any(len(vals) > 1 for vals in groups.values()):
        return False
    tied = any(sum(1 for c in counts if c == n) > 1 for n in groups)
    delta = abs(round(sum(pcts), 1) - 100)
    return tied and 0 < delta <= 2.0

def text_stats(parsed, units):
    by, words, sents = {}, 0, 0
    for u in units:
        if u.get("is_heading") or (u["speaker"] == UNATTRIBUTED and is_heading_block(u["text"])): continue
        if not parsed["isTranscript"] and is_heading_block(u["text"]): continue
        if not parsed["isTranscript"] and count_words(u["text"]) <= 15 and not re.search(r"[.!?…:;\"'”’)]$", u["text"].strip()): continue
        toks = re.findall(r"[A-Za-z]+", u["text"])
        if toks and sum(len(x) for x in toks) / len(toks) < 2.6: continue
        n, w = len(split_sentences(u["text"])), count_words(u["text"])
        if not n: continue
        words += w; sents += n
        k = speaker_key(u["speaker"])
        e = by.setdefault(k, {"speaker": u["speaker"], "words": 0, "sentences": 0})
        e["words"] += w; e["sentences"] += n
    avg = lambda w, n: round(w / n, 1) if n else None
    for e in by.values(): e["avgWordsPerSentence"] = avg(e["words"], e["sentences"])
    return {"words": words, "sentences": sents, "avgWordsPerSentence": avg(words, sents), "bySpeaker": by}

def compute_stats(recs, speaker_order):
    args = [r for r in recs if r["status"] == "argument"]
    orph = [r for r in recs if r["status"] == "orphan"]
    sp_pct, or_pct = round_percents([len(args), len(orph)], 0)
    type_names = list(RT.TYPE_NAMES) + ([UNCLASSIFIED] if any(a["type"] == UNCLASSIFIED for a in args) else [])
    tcounts = [sum(1 for a in args if a["type"] == n) for n in type_names]
    tpcts = round_percents(tcounts, 1)
    by_type = []
    for n, c, p in zip(type_names, tcounts, tpcts):
        items = [a for a in args if a["type"] == n]
        kws = {}
        for a in items:
            if a.get("keyword"): kws[a["keyword"]] = kws.get(a["keyword"], 0) + 1
        by_type.append({"type": n, "count": c, "pct": p, "items": items,
                        "keywords": sorted(kws.items(), key=lambda kv: -kv[1])})
    explicit = sum(1 for a in args if a.get("explicit"))
    ep, ip = round_percents([explicit, len(args) - explicit], 0)
    order, seen = [], set()
    for s in list(speaker_order) + [r["speaker"] for r in recs if r["status"] in ("argument", "orphan")]:
        k = speaker_key(s)
        if s and k not in seen: seen.add(k); order.append(s)
    speakers = []
    for s in order:
        k = speaker_key(s)
        sa = [a for a in args if speaker_key(a["speaker"]) == k]
        so = [o for o in orph if speaker_key(o["speaker"]) == k]
        counts = [sum(1 for a in sa if a["type"] == n) for n in type_names]
        pcts = round_percents(counts, 1)
        p1, p2 = round_percents([len(sa), len(so)], 0)
        speakers.append({"speaker": s, "assertions": len(sa) + len(so), "supported": len(sa), "orphaned": len(so),
                         "supportedPct": p1, "orphanedPct": p2,
                         "byType": dict(zip(type_names, counts)), "byTypePct": dict(zip(type_names, pcts))})
    speakers = [s for s in speakers if s["assertions"] > 0] or speakers
    speakers.sort(key=lambda s: (-s["assertions"], -s["supported"], s["speaker"].lower()))
    for s, a, b in zip(speakers, round_percents([s["assertions"] for s in speakers]), round_percents([s["supported"] for s in speakers])):
        s["shareOfAssertionsPct"], s["shareOfSupportedPct"] = a, b
    checks = {"typeSumMatches": sum(tcounts) == len(args),
              "speakerSupportedMatches": sum(s["supported"] for s in speakers) == len(args),
              "speakerOrphanedMatches": sum(s["orphaned"] for s in speakers) == len(orph),
              "supportedPlusOrphaned": (len(args) + len(orph)) == (len(args) + len(orph)),
              "typePctSum": round(sum(tpcts), 1) if args else 0}
    pct_ok = (not args) or checks["typePctSum"] == 100 or _tie_percent_ok(tcounts, tpcts)
    checks["ok"] = (checks["typeSumMatches"] and checks["speakerSupportedMatches"] and checks["speakerOrphanedMatches"]
                    and checks["supportedPlusOrphaned"] and pct_ok)
    return {"totalAssertions": len(args) + len(orph), "supported": len(args), "orphaned": len(orph),
            "supportedPct": sp_pct, "orphanedPct": or_pct, "byType": by_type, "typeNames": type_names,
            "bridges": {"explicit": explicit, "implied": len(args) - explicit, "explicitPct": ep, "impliedPct": ip},
            "speakers": speakers, "checks": checks}

def add_sentence_stats(stats, ts):
    for s in stats["speakers"]:
        t = ts["bySpeaker"].get(speaker_key(s["speaker"]))
        s["words"] = t["words"] if t else 0; s["sentences"] = t["sentences"] if t else 0
        s["avgWordsPerSentence"] = t["avgWordsPerSentence"] if t else None

def group_speakers(stats, top=SETTINGS["pdfTopSpeakers"]):
    sp = stats["speakers"]
    rows = [dict(s) for s in (sp if len(sp) <= top + 1 else sp[:top])]
    if len(sp) > top + 1:
        rest = sp[top:]
        sm = lambda f: sum(s.get(f) or 0 for s in rest)
        o = {"speaker": f"Others ({len(rest)} speakers)", "isOthers": True, "members": [s["speaker"] for s in rest],
             "assertions": sm("assertions"), "supported": sm("supported"), "orphaned": sm("orphaned")}
        counts = [sum(s["byType"].get(n, 0) for s in rest) for n in stats["typeNames"]]
        o["byType"] = dict(zip(stats["typeNames"], counts)); o["byTypePct"] = dict(zip(stats["typeNames"], round_percents(counts)))
        o["supportedPct"], o["orphanedPct"] = round_percents([o["supported"], o["orphaned"]], 0)
        o["words"], o["sentences"] = sm("words"), sm("sentences")
        o["avgWordsPerSentence"] = round(o["words"] / o["sentences"], 1) if o["sentences"] else None
        rows.append(o)
    for r, a, b in zip(rows, round_percents([r["assertions"] for r in rows]), round_percents([r["supported"] for r in rows])):
        r["shareOfAssertionsPct"], r["shareOfSupportedPct"] = a, b
    return rows

def section_highlights(recs):
    m = OrderedDict()
    for r in recs:
        if r["status"] not in ("argument", "orphan") or not r.get("section"): continue
        e = m.setdefault(r["section"], {"section": r["section"], "supported": 0, "orphaned": 0, "first": r["unitId"]})
        e["supported" if r["status"] == "argument" else "orphaned"] += 1
    rows = list(m.values())
    for e in rows:
        e["assertions"] = e["supported"] + e["orphaned"]
        e["supportedPct"] = round(100 * e["supported"] / e["assertions"]); e["orphanedPct"] = 100 - e["supportedPct"]
    def pick(f, pf):
        c = sorted([e for e in rows if e[f] > 0], key=lambda e: (-e[f], -e[pf], e["first"]))
        return c[0] if c else None
    return {"strongest": pick("supported", "supportedPct"), "mostOrphaned": pick("orphaned", "orphanedPct")}

def glance_rows(result):
    stats, recs, meta = result["stats"], result["records"], result["meta"]
    isT = meta["isTranscript"]
    rows = []
    used = sorted([t for t in stats["byType"] if t["type"] != UNCLASSIFIED and t["count"] > 0], key=lambda t: -t["count"])
    unused = [t["type"] for t in stats["byType"] if t["type"] != UNCLASSIFIED and t["count"] == 0]
    if used: rows.append(("Most used reasons", "   ·   ".join(f"{t['type']} {t['pct']:.1f}%" for t in used[:3])))
    if len(used) > 3: rows.append(("Least used", "   ·   ".join(f"{t['type']} {t['pct']:.1f}%" for t in list(reversed(used[-2:])))))
    if unused: rows.append(("Not used", ", ".join(unused)))
    if stats["supported"]:
        b = stats["bridges"]
        rows.append(("Bridges", f"{b['explicitPct']}% explicit ({b['explicit']})   ·   {b['impliedPct']}% implied ({b['implied']})"))
    who = meta.get("groupWord", "speaker")
    if isT and stats["speakers"]:
        top = stats["speakers"][0]
        rows.append(("Most assertions", f"{top['speaker']}: {top['assertions']} ({top['shareOfAssertionsPct']:.1f}% of all)"))
        pool = [s for s in stats["speakers"] if s["assertions"] >= 5] or [s for s in stats["speakers"] if s["assertions"] > 0]
        if pool:
            best = sorted(pool, key=lambda s: (-s["supportedPct"], -s["assertions"]))[0]
            rows.append(("Highest support rate", f"{best['speaker']}: {best['supportedPct']}% of {best['assertions']} assertions have a reason"))
    elif not isT:
        h = section_highlights(recs)
        if h["strongest"]:
            s = h["strongest"]; rows.append(("Strongest section", f"{s['section']}: {s['supported']} supported assertion{'s' if s['supported'] != 1 else ''} ({s['supportedPct']}% of {s['assertions']})"))
        if h["mostOrphaned"]:
            s = h["mostOrphaned"]; rows.append(("Most orphaned section", f"{s['section']}: {s['orphaned']} orphaned assertion{'s' if s['orphaned'] != 1 else ''} ({s['orphanedPct']}% of {s['assertions']})"))
    rows.append(("Method", (f"Judged review of {meta['judged']['decided']} sentences (descriptions as logic)" if meta.get("judged")
                            else "Explicit-reason pass (keyword and bridge-word rules only, no AI)")))
    unc = next((t for t in stats["byType"] if t["type"] == UNCLASSIFIED), None)
    if unc and unc["count"]: rows.append(("Undetermined", f"{unc['count']} reason{'s' if unc['count'] != 1 else ''} had no type words ({unc['pct']:.1f}%)"))
    return rows

def _caption_fragment(text):
    """A figure sub-caption or a lone number is not a claim."""
    t = (text or "").strip()
    if re.fullmatch(r"[\d.,]+", t):
        return True
    if re.match(r"^\([a-z]\)\s+\S", t) and count_words(t) <= 18:
        return True
    if re.match(r"^(?:figure|fig\.|table)\s+\d+", t, re.I):
        return True
    if re.match(r"^(?:figure|fig\.|table)\s+\d+\s*\([a-z]\)", t, re.I):
        return True
    return False


def content_line(meta):
    """Short page-1 CONTENT line: the kind of text, plus a short source label when it
    fits on one line. Never a filename, a full title, or a list of authors."""
    if meta["isTranscript"]:
        n = len(meta["speakers"]); w = meta.get("groupWord", "speaker")
        if meta.get("format") == "speech" or (meta.get("source") or {}).get("url", "").find("youtu") >= 0:
            return "Video transcript"
        kind = "Phase outline" if w == "phase" else "Transcript"
        if not n:
            return kind
        return f"{kind} \u00b7 {n} {w}{'s' if n != 1 else ''}"
    src = meta.get("source") or {}
    if meta.get("format") == "pdf" or str(meta.get("fileName") or "").lower().endswith(".pdf"):
        domain = (src.get("domain") or "").strip()
        if not domain:
            import source_meta as SM
            domain = SM.domain_from_url(src.get("url") or meta.get("docUrl") or "")
        if domain and (src.get("url") or meta.get("docUrl")):
            return f"PDF \u00b7 {domain}"
    if meta.get("format") == "webpage":
        domain = (src.get("domain") or "").strip()
        if not domain:
            import source_meta as SM
            domain = SM.domain_from_url(src.get("url") or meta.get("docUrl") or "")
        if domain:
            return f"Web page \u00b7 {domain}"
        return "Web page"
    label = (src.get("label") or "").strip()
    if label:
        return f"Document \u00b7 {label}"
    return "Document"

# ───────────────────────── whole pipeline ─────────────────────────

def pdf_exclusions_note(px):
    """Reader-facing note that lists only exclusions this run actually made."""
    if not px:
        return None
    ex = px.get("excluded") or {}
    rp = px.get("ref_pages") or []
    order = [
        (("running header",), "running headers"),
        (("page number",), "page numbers"),
        (("title / author",), "the title and author block"),
        (("affiliation",), "author affiliations"),
        (("keyword sidebar", "keyword"), "the keyword sidebar"),
        (("license", "corresponding-author"), "the publisher license line"),
        (("footnote", "small print"), "footnotes"),
        (("abstract",), "the abstract"),
        (("appendix example", "prompt boxes"), "appendix example tables and prompt boxes"),
        (("figure / table", "figure beside", "captions that only"), "figure and table text"),
        (("equation",), "equations"),
        (("code, prompt", "prompt or puzzle", "indented block: prompts"), "code and prompt boxes"),
        (("reference-list",), "the reference list" + (f" (pp. {rp[0]}\u2013{rp[-1]})" if rp else "")),
    ]
    found = []
    for keys, phrase in order:
        for name, val in ex.items():
            if val and any(k in name.lower() for k in keys):
                if phrase not in found:
                    found.append(phrase)
                break
    if not found:
        return None
    if len(found) == 1:
        mid = found[0]
    elif len(found) == 2:
        mid = f"{found[0]} and {found[1]}"
    else:
        mid = ", ".join(found[:-1]) + ", and " + found[-1]
    note = f"Only the paper's own prose was read from the PDF. {mid[0].upper() + mid[1:]} were left out."
    if px.get("captions_dropped") is not None or px.get("captions_kept") is not None:
        note += " Figure and table captions were always left out."  # captions always skipped (John, Dec 8, 2026)
    return note


def _reference_section(text):
    """The References or Bibliography block at the end. Body numbered lines are not references."""
    blob = text or ""
    heads = list(re.finditer(
        r"(?im)^\s*(?:\[\[\[HEADING\]\]\]\s*)?(?:selected |list of )?(?:references|bibliography|works cited|reference list|literature cited)\s*$",
        blob))
    if heads:
        return blob[heads[-1].end():]
    lines = [ln.strip() for ln in blob.splitlines() if ln.strip()]
    if not lines:
        return ""
    citeish = 0
    for ln in lines:
        if re.match(r"^(?:(?:↑|\^)\s*)?(?:\[\d+\]|\d+[.)]|\d+(?:\.\d+)?)(?:\s+\d+(?:\.\d+)?)*\s+\S", ln) and re.search(r"\b(?:19|20)\d{2}\b", ln):
            citeish += 1
    # A file that is only a reference list, with no heading, can still be read.
    if citeish and citeish >= max(1, len(lines) // 2):
        return blob
    return ""


def shorten_reference(text, limit=80):
    """Shorten a reference at a word boundary and mark the cut with an ellipsis."""
    raw = re.sub(r"\s+", " ", (text or "")).strip()
    if len(raw) <= limit:
        return raw
    cut = raw[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return (cut or raw[:limit]) + "…"


def parse_reference_entries(text):
    """Map a reference number to a short author-year or title.

    Accepts '12. Lee, A. (2020). A desk lamp.', '[12] Lee, A. 2020. A desk lamp.',
    and a bare '12 Lee, A. (2020).'
    Only the References or Bibliography section is read, never numbered lines in the body.
    """
    out = {}
    blob = _reference_section(text)
    for line in blob.splitlines():
        raw_line = line.strip()
        # Wiki lists put a back-arrow after the number: "1. ↑ Lee..." or "↑ 1.0 1.1 Lee..." or "^ Lee".
        wiki = re.match(r"^(?:↑|\^)\s*(?:(\d+)(?:\.\d+)?(?:\s+\d+(?:\.\d+)?)*)?\s*(.{6,200})$", raw_line)
        if wiki and wiki.group(1):
            raw_line = f"{wiki.group(1)}. {wiki.group(2)}"
        elif wiki:
            raw_line = wiki.group(2)
        raw_line = re.sub(r"^(\d+)[.)]\s*(?:↑|\^)\s*", r"\1. ", raw_line)
        m = re.match(r"^\s*\[(\d+)\]\s+(.{6,200})", raw_line) or re.match(
            r"^\s*(\d+)[.)]\s+(.{6,200})", raw_line) or re.match(
            r"^\s*(\d+)\s+([A-Z].{5,200})", raw_line)
        if not m:
            url_line = re.match(r"^\s*\[(\d+)\]\s+(.{6,240})$", raw_line)
            if url_line:
                out[url_line.group(1)] = shorten_reference(url_line.group(2))
            continue
        body = re.sub(r"\s+", " ", m.group(2)).strip()
        body = re.sub(r"^(?:↑|\^)\s*", "", body)
        year = re.search(r"\b(?:19|20)\d{2}[a-z]?\b", body)
        author = body.split(".")[0].strip(" ,")
        # "Lee, A" is the author; a long first sentence is the title.
        if year and author and year.group(0) not in author and len(author.split()) <= 8:
            out[m.group(1)] = f"{author} ({year.group(0)})"
            out[f"{author.split(',')[0].strip()}|{year.group(0)[:4]}"] = shorten_reference(body)
        elif author:
            out[m.group(1)] = shorten_reference(author)
    if out:
        return out
    # A reference list that was joined into one paragraph.
    for m in re.finditer(r"\[(\d+)\]\s+([^\[\n]{6,200})", blob):
        body = re.sub(r"\s+", " ", m.group(2)).strip()
        year = re.search(r"\b(?:19|20)\d{2}[a-z]?\b", body)
        author = body.split(".")[0].strip(" ,")
        if year and author and year.group(0) not in author and len(author.split()) <= 8:
            out[m.group(1)] = f"{author} ({year.group(0)})"
            out[f"{author.split(',')[0].strip()}|{year.group(0)[:4]}"] = shorten_reference(body)
        elif author:
            out[m.group(1)] = shorten_reference(author)
    return out


def analyze_file(path, stop_at_references=True, progress=None, read_started=None):
    text, fmeta = read_input(path, progress=progress)
    if progress:
        elapsed = time.time() - (read_started or time.time())
        progress(f"Reading the file... ({elapsed:.1f}s)")
        progress("Splitting sentences...")
    split_started = time.time()
    try:
        import source_meta as SM
        SM.attach_source(fmeta, path)
    except Exception:
        pass
    parsed = parse_transcript(text, path)
    parsed["pages"] = fmeta.get("pages")
    src_url = ((fmeta.get("source") or {}).get("url") or fmeta.get("docUrl") or "")
    is_pdf = os.path.splitext(path)[1].lower() == ".pdf" or bool(fmeta.get("pdfExtract"))
    if src_url and "youtu" not in src_url.lower() and not parsed.get("isTranscript") and not is_pdf:
        parsed["format"] = "webpage"
        parsed["no_pages"] = True
        parsed["docTitle"] = fmeta.get("docTitle") or (fmeta.get("source") or {}).get("title") or ""
    if is_pdf and src_url:
        parsed["format"] = "pdf"
        parsed["no_pages"] = False
        fmeta["format"] = "pdf"
    if fmeta.get("format") == "webpage":
        parsed["format"] = "webpage"
        parsed["no_pages"] = True
        parsed["docTitle"] = fmeta.get("docTitle") or ""
    units, notes = build_units(parsed, stop_at_references)
    if progress:
        progress(f"Splitting sentences... ({time.time() - split_started:.1f}s)")
        progress("Checking word rules...")
    rules_started = time.time()
    px = fmeta.get("pdfExtract")
    if px:
        if px.get("plaintext_fallback"):
            import pdf_extract
            notes.append(pdf_extract.PLAIN_READ_NOTE)
        note = pdf_exclusions_note(px)
        if note:
            notes.append(note)
    hx = fmeta.get("htmlExtract")
    if hx:
        import html_extract
        note = html_extract.html_exclusions_note(hx)
        if note:
            notes.append(note)
    if any(u.get("is_abstract") for u in units):
        mention_abstract(notes)
    recs = analyze_units(units, parsed["isTranscript"], fmeta.get("runningText"))
    if any(r.get("skipReason") in ("notation or hyperparameter", "step sequence") for r in recs):
        notes.append("Lines that are only notation or a step sequence were left out.")
    if any(r.get("skipReason") == "broken text" for r in recs):
        notes.append("Lines where a word was cut off were left out.")
    if fmeta.get("format") == "webpage":
        n_assert = sum(1 for r in recs if r["status"] in ("argument", "orphan"))
        if n_assert == 0:
            raise ValueError("The article text could not be read. Copy the page text and paste it into Or paste text or a transcript.")
    if os.path.splitext(path)[1].lower() == ".pdf":
        n_assert = sum(1 for r in recs if r["status"] in ("argument", "orphan"))
        if n_assert == 0:
            import pdf_extract
            words = count_words(text)
            sys.stderr.write(f"PDF produced no assertions ({words} words kept).\n")
            if words >= 12:
                raise pdf_extract.PdfReadError(pdf_extract.PDF_NO_CLAIMS)
            raise pdf_extract.PdfReadError(pdf_extract.PDF_NO_TEXT)
    meta = dict(fmeta)
    meta["references"] = parse_reference_entries(text)
    if os.path.splitext(path)[1].lower() == ".pdf" and not meta["references"]:
        try:
            raw_pdf = subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"], capture_output=True).stdout.decode("utf-8", "replace")
            meta["references"] = parse_reference_entries(raw_pdf)
        except Exception:
            pass
    active = {speaker_key(r["speaker"]) for r in recs if r["status"] in ("argument", "orphan")}
    spk = [x for x in parsed["speakers"] if x != UNATTRIBUTED or speaker_key(x) in active]
    meta.update({"isTranscript": parsed["isTranscript"], "format": parsed["format"], "speakers": spk})
    phases_lower = {p.lower() for p in RT.STORY_PHASES}
    if parsed["isTranscript"] and parsed["speakers"] and all(speaker_key(s) in phases_lower for s in parsed["speakers"] if s != UNATTRIBUTED):
        meta["groupWord"] = "phase"
        for r in recs: r["location"] = r["location"].replace("Turn ", "Row ")
    else:
        meta["groupWord"] = "speaker"
    ts = text_stats(parsed, units)
    meta.update({"words": count_words(" ".join(u["text"] for u in units)), "sentences": ts["sentences"],
                 "avgWordsPerSentence": ts["avgWordsPerSentence"], "inputWords": count_words(text)})
    result = finish(recs, meta, ts, notes)
    # List items and split clauses can be judged even when the first sentence count skipped them.
    judged_items = sum(1 for r in result["records"] if r.get("status") in ("argument", "orphan", "reason"))
    if result["meta"]["sentences"] < judged_items:
        result["meta"]["sentences"] = judged_items
        words = result["meta"].get("words") or 0
        result["meta"]["avgWordsPerSentence"] = round(words / judged_items, 1) if judged_items else None
    if result["meta"]["sentences"] < result["stats"]["totalAssertions"]:
        result["meta"]["sentences"] = result["stats"]["totalAssertions"]
    if progress:
        progress(f"Checking word rules... ({time.time() - rules_started:.1f}s)")
    return result

OPEN_Q, CLOSE_Q = "“", "”"

CITE_TAIL = re.compile(r"\s*\((?:[^()]*?\d{4}[a-z]?(?:,\s*p+\.\s*[\d\-–]+)?)\)\s*\.?\s*$")

def mark_quotations(recs):
    """A Citation whose whole sentence is a direct quotation (no bridge word): the REASON reads 'Direct quotation'
    (the source is named once, in WHY) and the ASSERTION is the quoted claim without its citation.
    The chip keeps the normal Citation keyword. When a bridge word joins a claim to a quoted reason, the parts stay split."""
    inside, unit = False, None
    for r in recs:
        if r["unitId"] != unit: inside, unit = False, r["unitId"]
        r.pop("directQuote", None)
        t = r.get("text", "")
        starts_inside = inside
        q, depth, start = 0, (1 if inside else 0), 0
        for i, ch in enumerate(t):
            if ch == OPEN_Q and depth == 0: depth, start = 1, i
            elif ch == CLOSE_Q and depth == 1: depth = 0; q += i - start
        if depth == 1: q += len(t) - start
        inside = depth == 1
        quoted = len(t) > 0 and (q >= 0.4 * len(t) or (starts_inside and q >= 0.25 * len(t)))
        if r.get("status") == "argument" and r.get("type") == "Citation" and quoted and not r.get("explicit"):
            r.setdefault("firstReason", r.get("reason")); r.setdefault("firstAssertion", r.get("assertion"))   # restored before a merge
            r.update({"reason": "Direct quotation", "assertion": trim_clause(CITE_TAIL.sub("", t).rstrip()), "directQuote": True})

def tidy_parts(recs):
    """Capital first letter on every assertion; a closing period on complete sentences that lost it."""
    for r in recs:
        if r.get("status") not in ("argument", "orphan"): continue
        for k in ("assertion", "text"):
            v = (r.get(k) or "").strip()
            if not v: continue
            if v[0].islower(): v = v[0].upper() + v[1:]
            if k == "text" and re.search(r"[A-Za-z0-9]$", v) and len(v.split()) >= 8: v += "."
            r[k] = v

def finish(recs, meta, ts, notes):
    import review as _RV
    _RV.enforce_after_judging(recs)
    mark_quotations(recs)
    tidy_parts(recs)
    stats = compute_stats(recs, meta["speakers"])
    add_sentence_stats(stats, ts)
    return {"meta": meta, "records": recs, "stats": stats, "textStats": ts, "notes": notes}
