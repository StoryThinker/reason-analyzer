"""Clean prose extraction from a text PDF (papers, reports).

Uses poppler when it is installed: `pdftohtml -xml` gives every text run with its font, size and position (the same engine as
pdftotext).  When poppler is missing, pymupdf reads the page text.  From the poppler reading we keep the body prose and drop everything that is not the author's own sentences:

  * running headers / footers, page numbers, the arXiv side stamp
  * title block, author names, affiliations, e-mail line, footnotes (anything set smaller than the body text)
  * figure and table internals: chart labels, axis numbers, legends (they use other fonts or sizes)
  * display equations (lines that are mostly math fonts)
  * code, prompts, move lists and puzzle-state dumps (monospace lines)
  * the reference list (a heading "References" up to the next top-level heading, e.g. an Appendix)
  * run-in paragraph headings ("Related Works." at the start of a paragraph)
Captions ("Figure N: ...", "Table N: ...") are always left out, even when they make a claim (John, Dec 8, 2026).

Output: text with `=== Page N ===` markers (real PDF page numbers), blank-line paragraph breaks, and headings marked
with HEADING_MARK, ready for analyzer_core.build_units (which numbers the paragraphs on each page: p. N ¶ M).
"""
import os, re, subprocess, sys, tempfile, collections
import xml.etree.ElementTree as ET

class PdfReadError(ValueError):
    """A PDF could not be read. The message is for a person, not a traceback."""


class PopplerMissingError(PdfReadError):
    """pdftohtml, from the free poppler tools, is not installed."""


POPPLER_MISSING = (
    "PDF reading needs the free poppler tool, and it is not installed. "
    "Install it, then try the PDF again. "
    "On a Mac: brew install poppler. "
    "On Ubuntu, Debian, or a GitHub Codespace: sudo apt install poppler-utils. "
    "On Windows: install poppler and add its bin folder to your PATH. "
    "A web address, a Word file (.docx), or a text file (.txt) works without poppler."
)
POPPLER_STARTING = (
    "The PDF tool is still installing. Wait a minute and try the PDF again. "
    "A text file or a Word file works right now."
)
PDF_PASSWORD = (
    "This PDF is locked with a password, so it can't be read. "
    "Save a copy without a password, or use a Word file or a text file."
)
PDF_NO_TEXT = (
    "This PDF looks like a scan made of pictures, so there is no text to read. "
    "Try a PDF where you can select the words, or use a Word file or a text file."
)
PDF_NOT_PDF = (
    "This file is named like a PDF, but it doesn't look like one. "
    "Try choosing it again, or use a Word file or a text file."
)
PDF_DAMAGED = (
    "This PDF could not be read. It may be damaged. "
    "Try a Word file or a text file."
)

HEADING_MARK = "[[[HEADING]]] "
MATH_FAM = re.compile(r"(^|\+)(CM|MSAM|MSBM|Symbol|Dingbats|Math|Cambria ?Math|EUFM|LASY)", re.I)
# TT + a digit is a typewriter face (CMTT10). Elsevier body fonts are named AdvTT<hex>
# (AdvTT6120e2aa) and must not match, or the whole article is dropped as code.
MONO_FAM = re.compile(r"((?<!Adv)TT\d|Mono|Courier|Consolas|Typewriter)", re.I)
BOLD_FAM = re.compile(r"(BX|Bold|Black|Heavy|SB\d|Medi|(?:^|[-_])B$)", re.I)  # Medi = URW/Nimbus; -B = Elsevier AdvTrebu-B
LICENSE_RE = re.compile(
    r"(Kelley School of Business|Published by Elsevier|open access article under the CC BY|"
    r"creativecommons\.org|licenses/by/4\.0|0007-6813/|Corresponding author|E-mail addresses:)",
    re.I,
)
ITAL_FAM = re.compile(r"(TI\d|Italic|Oblique|BI\d|MI\d)", re.I)
PDF_NO_CLAIMS = (
    "No readable claims were found in this PDF. It may be a scan made of pictures, "
    "or the words did not come through as sentences."
)
PLAIN_READ_NOTE = "Many words were hidden by the PDF's fonts, so a simpler reading was used."


def is_mono_family(fam):
    """True for a typewriter face. Elsevier AdvTT<hex> names are body text, not code."""
    return bool(MONO_FAM.search(fam or ""))


def is_bold_family(fam):
    fam = fam or ""
    if BOLD_FAM.search(fam):
        return True
    # Elsevier: AdvTTb8864ccf.B
    return "advtt" in fam.lower() and fam.lower().endswith(".b")


def is_italic_family(fam):
    fam = fam or ""
    if ITAL_FAM.search(fam):
        return True
    return "advtt" in fam.lower() and fam.lower().endswith(".i")


def extraction_is_poor(chars_in, chars_kept, pages, sentences):
    """True when the font-based reader threw away the article.

    A normal paper keeps well under every character (headers, figures, the reference list).
    That is not a failure. A failure is losing most of the characters and being left with
    only a handful of sentences, as when every body line was labeled code.
    """
    if chars_in < 800:
        return False
    lost_most = chars_kept < 0.5 * chars_in
    few_left = pages >= 2 and sentences < 50
    almost_empty = chars_kept < 0.2 * chars_in
    return lost_most and (few_left or almost_empty)
REF_HEADING = re.compile(r"^(?:\d+\s+|[A-Z]\s+)?(references|bibliography|works cited|literature cited)\s*$", re.I)
APPENDIX_HEADING = re.compile(r"^(appendix|[A-Z]\s+appendix|supplementary|[A-Z]\s+[A-Z][a-z])", re.I)
CAPTION_RE = re.compile(r"^(Figure|Fig\.|Table)\s+\d+\s*[:.]\s*", re.I)
SUBCAP_RE = re.compile(r"^\([a-z]\)\s+\S", re.I)
_COMPOUND_TAIL = set("""only based constrained free like aware specific driven ready related oriented
complexity reflection""".split())
CLAIM_CUES = re.compile(r"\b(show(?:s|ed|ing)?|reveal(?:s|ed)?|indicat\w+|demonstrat\w+|suggest\w+|increas\w+|decreas\w+|declin\w+|collaps\w+|fail\w*|"
                        r"remain\w*|exhibit\w*|achiev\w+|outperform\w*|consistent\w*|despite|whereas|while|although|thus|therefore|because|since|"
                        r"more|less|higher|lower|better|worse|only|never|always|often|can|cannot|do not|does not|"
                        r"is|are|was|were)\b", re.I)


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, check=True).stdout.decode("utf-8", "replace")


def _installer_running():
    """True while apt or dpkg is still installing packages (a new Codespace)."""
    try:
        out = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, timeout=3).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False
    return "apt-get" in out or "dpkg" in out


def poppler_missing_message():
    if _installer_running() or os.environ.get("CODESPACES") == "true":
        return POPPLER_STARTING
    return POPPLER_MISSING


def _pdf_tool_message(stderr, path):
    low = (stderr or "").lower()
    if "password" in low or "encrypt" in low:
        return PDF_PASSWORD
    try:
        with open(path, "rb") as f:
            head = f.read(5)
    except OSError:
        head = b""
    if not head.startswith(b"%PDF") or "may not be a pdf" in low:
        return PDF_NOT_PDF
    if "trailer" in low or "xref" in low or "syntax error" in low:
        return PDF_DAMAGED
    return PDF_DAMAGED


def _runs(path, tmp):
    out = os.path.join(tmp, "o")
    try:
        proc = subprocess.run(["pdftohtml", "-xml", "-i", "-noframes", "-enc", "UTF-8", path, out], capture_output=True)
    except FileNotFoundError:
        raise PopplerMissingError(poppler_missing_message()) from None
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace")
        sys.stderr.write("pdftohtml could not read this PDF:\n" + err[:2000] + "\n")
        raise PdfReadError(_pdf_tool_message(err, path)) from None
    xml_path = out + ".xml"
    if not os.path.isfile(xml_path):
        raise PdfReadError(PDF_DAMAGED)
    root = ET.parse(xml_path).getroot()
    fonts = {f.get("id"): {"family": (f.get("family") or "").split("+")[-1], "size": float(f.get("size") or 0)} for f in root.iter("fontspec")}
    pages = []
    for pg in root.iter("page"):
        W, H = float(pg.get("width")), float(pg.get("height"))
        runs = []
        for tx in pg.iter("text"):
            s = "".join(tx.itertext())
            if not s.strip(): continue
            f = fonts.get(tx.get("font")) or {"family": "", "size": float(tx.get("height") or 0)}
            fam = f["family"]
            tag_b = tx.find("b") is not None
            tag_i = tx.find("i") is not None
            runs.append({"top": float(tx.get("top")), "left": float(tx.get("left")), "w": float(tx.get("width")), "h": float(tx.get("height")),
                         "s": s, "fam": fam, "size": f["size"], "bold": tag_b or is_bold_family(fam),
                         "ital": tag_i or is_italic_family(fam), "mono": is_mono_family(fam),
                         "math": bool(MATH_FAM.search(fam)), "rot": tx.get("rotate") is not None})
        pages.append({"W": W, "H": H, "runs": runs})
    return pages, fonts


_NEXT_FRAGMENT = re.compile(r"^(?:mance|tion|sion|ness|ance|ence|ment)\b", re.I)
# Short whole words. A leftover piece such as "perfor" is not in this list, so it can be joined to the next line.
_WHOLE_WORDS = set("""about after again also back blue both bright call came come cost each even find first form
from give given have heat high into just lamp last light like line made make many more most much must need
next only over page part room same short some such take than that them then they this time used want warm
were what when where which while wide with work your""".split())


def clause_cut(prev, nxt):
    """True when a line or page wrap left a clause unfinished and the next line continues it."""
    prev, nxt = (prev or "").rstrip(), (nxt or "").lstrip()
    if not prev or not nxt:
        return False
    cut = bool(re.search(
        r"\b(where|which|that|who|when|and|or|of|to|with|for|in|on|at|by|from)\s+\w+\.$", prev))
    return cut and (nxt[:1].islower() or nxt[:1] in "\"“'")


def join_broken_line(prev, nxt):
    """Join a word split across a line when the next line is only the leftover piece. None when unsure."""
    prev, nxt = (prev or "").rstrip(), (nxt or "").lstrip()
    if not prev or not nxt or not re.search(r"[A-Za-z]$", prev) or not _NEXT_FRAGMENT.match(nxt):
        return None
    last = re.sub(r"[^A-Za-z]", "", prev.split()[-1])
    if not (4 <= len(last) <= 8) or last.lower() in _WHOLE_WORDS:
        return None
    return prev + nxt


def _join(runs):
    runs = sorted(runs, key=lambda r: r["left"])
    out, prev_right = "", None
    for r in runs:
        s = r["s"]
        if out and not out.endswith(" ") and not s.startswith(" ") and prev_right is not None and r["left"] - prev_right > 2.2:
            out += " "
        out += s
        prev_right = r["left"] + r["w"]
    return re.sub(r"\s+", " ", out).strip()


STRICT_CUES = re.compile(r"\b(show(?:s|ed|ing)?|reveal\w*|indicat\w+|demonstrat\w+|suggest\w+|collaps\w+|decreas\w+|increas\w+|declin\w+|"
                         r"fail(?:s|ed|ing)?|outperform\w*|achiev\w+|exhibit\w*|remain\w*|excel\w*|despite|notably|highlight\w*|occur\w*|drop\w*|rise|"
                         r"surpris\w+|consistent\w*|advantage\w*|accurate|efficient)\b", re.I)


def caption_makes_claim(body):
    """A caption is kept only when, after its label, a sentence of 9+ words states a finding (a claim verb such as
    shows, reveals, collapses, outperforms, remain, despite...).  Captions that only say what a panel contains
    ("Top: ...; Bottom: ...") are dropped."""
    sents = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", body.strip()) if s]
    return any(len(s.split()) >= 9 and STRICT_CUES.search(s) for s in sents)


def _dehyphenate(text):
    """A word split at a line end: keep the hyphen for real compounds (low-complexity, self-reflection), join the rest (scal-ing).
    Decided from the document's own unbroken words."""
    brk = re.compile(r"([A-Za-z]+)-\x01([A-Za-z][A-Za-z\-]*)")
    plain = brk.sub(" ", text)
    vocab = collections.Counter(w.lower() for w in re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", plain))
    def fix(m):
        a, b = m.group(1), m.group(2)
        first = b.split("-")[0]
        hy, jn = (a + "-" + b).lower(), (a + b).lower()
        if hy in vocab: return a + "-" + b
        if a.lower() in ("meta", "self", "non", "co", "cross", "well", "long", "short", "pre", "post", "anti", "multi"):
            return a + "-" + b
        if jn in vocab: return a + b
        # Keep a real compound (encoder-only, resource-constrained) even when the parts rarely stand alone.
        if first.lower() in _COMPOUND_TAIL or b.lower() in _COMPOUND_TAIL:
            return a + "-" + b
        if len(a) >= 3 and vocab.get(a.lower(), 0) and vocab.get(first.lower(), 0) and len(first) >= 4: return a + "-" + b
        # Both halves stand as words, so keep the compound hyphen.
        if len(a) >= 4 and len(first) >= 4:
            return a + "-" + b
        # When unsure, keep the hyphen rather than glue two words together.
        return a + "-" + b
    joined = brk.sub(fix, text).replace("\x01", "")
    from analyzer_core import join_hyphen_gap
    return join_hyphen_gap(joined)


def _kept_chars(text):
    body = re.sub(r"=== Page \d+ ===", " ", text or "")
    return len(re.sub(r"\s+", "", body))


def _rough_sentences(text):
    body = re.sub(r"=== Page \d+ ===", " ", text or "")
    return len(re.findall(r"[.!?]", body))


def _cut_references(text):
    """Drop the reference list from a plain-text reading, same cutoff as the usual reader."""
    lines = (text or "").splitlines()
    out = []
    for ln in lines:
        if REF_HEADING.match(ln.strip()):
            break
        out.append(ln)
    return "\n".join(out).strip()


def _python_pdf_pages(path):
    """Page-by-page reading when poppler is not installed. Keeps page markers and paragraph breaks."""
    try:
        import pymupdf
    except ImportError:
        raise PopplerMissingError(poppler_missing_message()) from None
    try:
        doc = pymupdf.open(path)
        if doc.needs_pass and not doc.authenticate(""):
            raise PdfReadError(PDF_PASSWORD)
        raw_pages = []
        for page in doc:
            blocks = []
            for block in page.get_text("blocks"):
                if len(block) > 6 and block[6] != 0:
                    continue
                text = (block[4] or "").strip()
                if text:
                    blocks.append(text)
            raw_pages.append("\n\n".join(blocks))
        doc.close()
    except PdfReadError:
        raise
    except Exception:
        raise PdfReadError(PDF_DAMAGED) from None
    cleaned = []
    for pg in raw_pages:
        kept_blocks = []
        for block in pg.split("\n\n"):
            lines = []
            for ln in block.splitlines():
                t = ln.strip()
                if not t or CAPTION_RE.match(t) or re.fullmatch(r"\d{1,4}", t):
                    continue
                lines.append(ln.rstrip())
            if lines:
                kept_blocks.append("\n".join(lines))
        cleaned.append(kept_blocks)
    # A short line repeated at the top of most pages is a running header.
    tops = []
    for blocks in cleaned:
        first = ""
        if blocks:
            first = blocks[0].splitlines()[0].strip()
        tops.append(first)
    header = ""
    if len(tops) >= 2:
        common = collections.Counter(t for t in tops if t and len(t) < 80)
        if common:
            text, n = common.most_common(1)[0]
            if n >= max(2, (len(tops) + 1) // 2):
                header = text
    parts = []
    kept_any = False
    for i, blocks in enumerate(cleaned, 1):
        if header:
            blocks = [b for b in blocks if b.strip() != header]
        body = "\n\n".join(blocks).strip()
        body = re.sub(r"\n{3,}", "\n\n", body)
        if body:
            kept_any = True
        parts.append(f"\n\n=== Page {i} ===\n\n{body}")
    if not kept_any:
        raise PdfReadError(PDF_NO_TEXT)
    return _cut_references("".join(parts))


def _pdftotext_pages(path):
    """Plain reading with poppler. Page breaks become the same === Page N === markers."""
    try:
        proc = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"], capture_output=True)
    except FileNotFoundError:
        return _python_pdf_pages(path)
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace")
        sys.stderr.write("pdftotext could not read this PDF:\n" + err[:2000] + "\n")
        return ""
    raw = proc.stdout.decode("utf-8", "replace")
    parts = []
    for i, pg in enumerate(raw.split("\f"), 1):
        lines = [ln.rstrip() for ln in pg.splitlines()]
        nonempty = [ln.strip() for ln in lines if ln.strip()]
        if not nonempty:
            continue
        med = sorted(len(x) for x in nonempty)[len(nonempty) // 2]
        if med < 25:
            body = " ".join(nonempty)
        else:
            body = "\n".join(lines).strip()
        parts.append(f"\n\n=== Page {i} ===\n\n{body}")
    return _cut_references("".join(parts))


def extract_pdf(path, debug=False):
    """-> (text, info) where info has pages, notes, excluded counts, kept captions, debug rows."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pages, fonts = _runs(path, tmp)
    except PopplerMissingError:
        text = _python_pdf_pages(path)
        n = len(re.findall(r"=== Page \d+ ===", text))
        info = {"pages": n, "body_font": "", "margin": 0, "excluded": {},
                "captions_kept": [], "captions_dropped": [], "ref_pages": [], "debug": [],
                "plaintext_fallback": True}
        return text, info
    n = len(pages)
    # body text = the font/size carrying most characters on text lines
    # Mono, math, and rotated runs are skipped when any other text exists, so a
    # normal paper is unchanged. A file whose text is only in those runs still
    # gets a body font instead of crashing.
    cnt_body, cnt_all = collections.Counter(), collections.Counter()
    for pg in pages:
        for r in pg["runs"]:
            nch = len(r["s"].strip())
            if not nch:
                continue
            cnt_all[(r["fam"], round(r["size"]))] += nch
            if not r["math"] and not r["mono"] and not r["rot"]:
                cnt_body[(r["fam"], round(r["size"]))] += nch
    if not cnt_all:
        raise PdfReadError(PDF_NO_TEXT)
    cnt = cnt_body or cnt_all
    (body_fam, body_size), _ = cnt.most_common(1)[0]
    pref = re.sub(r"^[^+]*\+", "", body_fam)[:2]
    xs = collections.Counter()
    for pg in pages:
        for r in pg["runs"]:
            if r["fam"] == body_fam and round(r["size"]) == body_size and len(r["s"]) > 25:
                xs[round(r["left"])] += 1
    W = pages[0]["W"]
    # margin is the left-column (or single-column) start, not whichever column has more long lines
    left_half = [(x, c) for x, c in xs.items() if x < W * 0.4]
    margin = (max(left_half, key=lambda z: z[1])[0] if left_half else xs.most_common(1)[0][0]) if xs else 0
    # two-column papers: a second body-text left cluster in the right half of the page
    right_modes = [(x, c) for x, c in xs.items() if x >= margin + 200]
    twocol_split = None
    if right_modes:
        lcnt = sum(c for x, c in xs.items() if abs(x - margin) <= 20)
        thresh = max(8, 0.2 * (lcnt or 1))
        sig = [(x, c) for x, c in right_modes if c >= thresh]
        if not sig:
            rleft, rcnt = max(right_modes, key=lambda z: z[1])
            if rcnt >= max(8, 0.25 * (lcnt or 1)):
                sig = [(rleft, rcnt)]
        if sig:
            # leftmost edge of the right column (flush text), not a first-line indent cluster
            rleft = min(x for x, c in sig)
            twocol_split = rleft - 8

    out_pages, rows, excluded, caps_kept, caps_dropped = [], [], collections.Counter(), [], []
    in_refs = False
    in_appendix = False
    in_abstract = False
    ref_pages = set()
    def process_runs(runs, col_margin, pi, H, allow_wrapfig=True, in_refs=False):
        """Keep/drop lines in one column (or the full page) and return paragraph dicts."""
        def group(rs):
            ls, cur, ftop = [], [], None
            for r in sorted(rs, key=lambda r: (r["top"], r["left"])):
                if cur and r["top"] - ftop > 8:
                    ls.append(cur); cur = []
                if not cur: ftop = r["top"]
                cur.append(r)
            if cur: ls.append(cur)
            return ls
        lines = group(runs)
        if allow_wrapfig:
            chains = []
            for ln in lines:
                rs = sorted(ln, key=lambda r: r["left"])
                if rs[0]["left"] > col_margin + 3:
                    chains.append(None); continue
                edge, k = rs[0]["left"] + rs[0]["w"], 1
                while k < len(rs) and rs[k]["left"] - edge <= 8:
                    edge = max(edge, rs[k]["left"] + rs[k]["w"]); k += 1
                chains.append((edge, rs[k:], ln[0]["top"]))
            cand = [c for c in chains if c and col_margin + 250 < c[0] < col_margin + 500]
            for c in cand:
                same = [d for d in cand if abs(d[0] - c[0]) <= 3]
                if len(same) >= 5 and sum(1 for d in same if d[1]) >= 2:
                    colx = c[0] + 4
                    y0, y1 = min(d[2] for d in same) - 30, max(d[2] for d in same) + 40
                    cut = [r for r in runs if r["left"] >= colx and y0 <= r["top"] <= y1]
                    if cut:
                        excluded["figure beside the text (right-hand column) and its caption"] += 1
                        ids = {id(r) for r in cut}
                        runs = [r for r in runs if id(r) not in ids]
                        lines = group(runs)
                    break
        kept = []
        lefts = [min(r["left"] for r in ln) for ln in lines]
        tops = [min((r["top"] for r in ln if not r["math"]), default=ln[0]["top"]) for ln in lines]
        boxed, i = set(), 0
        while i < len(lines):
            if lefts[i] >= col_margin + 12 and (i == 0 or tops[i] - tops[i - 1] > 24):
                j = i
                while j < len(lines) and lefts[j] >= col_margin + 12: j += 1
                if j - i >= 3:
                    # only drop non-prose lines (prompts, formulas, labels); keep body-font sentences (quotations)
                    for k in range(i, j):
                        ln = lines[k]
                        tot = sum(len(r["s"].strip()) for r in ln) or 1
                        share_b = sum(len(r["s"].strip()) for r in ln
                                      if (r["fam"] == body_fam or r["fam"][:2] == pref) and abs(r["size"] - body_size) <= 2.5) / tot
                        if share_b >= 0.7 and len(_join(ln).split()) >= 6:
                            continue
                        boxed.add(k)
                i = j
            else:
                i += 1
        abs_top = next((tops[i] for i, ln in enumerate(lines) if _join(ln).strip().lower() == "abstract"), 0)
        for li, ln in enumerate(lines):
            txt = _join(ln)
            tot = sum(len(r["s"].strip()) for r in ln) or 1
            def share(pred, ln=ln, tot=tot): return sum(len(r["s"].strip()) for r in ln if pred(r)) / tot
            sz = max((r["size"] for r in ln if not r["math"]), default=0)
            first = min(ln, key=lambda r: r["left"])
            left = first["left"]
            reason = None
            kind = "prose"
            if LICENSE_RE.search(txt):
                reason = "publisher license / corresponding-author line"
            elif li in boxed and not (pi == 1) and not in_refs:
                reason = "indented block: prompts shown to the models, and labels inside figures"
            elif re.fullmatch(r"(\(?[a-z]\)?[\s&,]*(and)?[\s&,]*)+", txt) and len(txt) <= 40:
                reason = "page number / panel label"
            elif txt.lower() == "abstract":
                kind = "heading"
            elif pi == 1 and first["top"] < abs_top - 2:
                reason = "title / author / affiliation block"
            elif re.fullmatch(r"\(?[A-Za-z0-9]{1,3}\)?", txt) and abs(left - col_margin) > 15:
                reason = "page number / panel label"
            elif re.fullmatch(r"(Table|Figure|Fig\.)\s+\d+\s*\.?\s*", txt, re.I):
                reason = "page number / panel label"
            elif share(lambda r: r["mono"]) >= 0.6 and not MONO_FAM.search(body_fam or ""):
                reason = "code, prompt or puzzle-state (monospace)"
            elif share(lambda r: r["math"]) >= 0.6 and share(lambda r: not r["math"] and not r["mono"]) < 0.4:
                reason = "equation or symbols"
            elif sz < body_size - 1.5:
                same = share(lambda r: (r["fam"] == body_fam or r["fam"][:2] == pref) and not r["math"] and not r["mono"]) >= 0.7
                # abstracts and indented quotations are often 1–2 pt smaller, including short continuation lines
                # same-family 1–3pt smaller can be an abstract or a quote; a grid of cells on one y is a table
                siblings = sum(1 for other in lines if other is not ln
                               and abs(min(r["top"] for r in other) - first["top"]) <= 4
                               and abs(min(r["left"] for r in other) - left) > 80)
                if same and sz >= body_size - 3 and first["top"] < H * 0.88 and len(txt.split()) >= 4 and siblings == 0:
                    kind = "prose"
                else:
                    reason = "footnote / small print / figure label" if siblings == 0 else "figure / table text (other font)"
            elif not any((r["fam"] == body_fam or r["fam"][:2] == pref or r["math"] or r["mono"]) and abs(r["size"] - body_size) <= 1.5 or
                         (BOLD_FAM.search(r["fam"]) and r["size"] > body_size) for r in ln if len(r["s"].strip()) > 1):
                reason = "figure / table text (other font)"
            elif share(lambda r: abs(r["size"] - body_size) <= 1.5 and (r["fam"][:2] == pref or r["fam"] == body_fam or r["math"])) < 0.5 and not \
                    share(lambda r: BOLD_FAM.search(r["fam"]) and r["size"] > body_size) > 0.5:
                reason = "figure / table text (other font)"
            elif sz > body_size + 1.5 and not share(lambda r: r["bold"] or BOLD_FAM.search(r["fam"] or "")) > 0.6 \
                    and not re.match(r"^\d+(\.\d+)*\s+\S", txt):
                reason = "title / author block (large type)"
            elif left > W * 0.45 and len(txt.split()) <= 3 and ln[0]["top"] > H * 0.9:
                reason = "page number / footer"
            if reason:
                excluded[reason] += 1
                if "figure" in reason or "table" in reason:
                    page_figure_tokens.update(re.findall(r"[A-Za-z0-9.]+", txt))
                if debug: rows.append((pi, "DROP", reason, txt[:90]))
                continue
            bold_share = share(lambda r: r["bold"] or BOLD_FAM.search(r["fam"] or ""))
            if bold_share >= 0.9 and len(txt.split()) <= 14 and re.match(r"^(\d+(\.\d+)*\s+)?[A-Z]", txt) and (sz > body_size + 0.5 or re.match(r"^(\d+(\.\d+)*|[A-Z](\.\d+)*)\s+\S", txt) or sz >= body_size):
                kind = "heading"
            bullet = bool(re.match(r"^[•∙·▪‣]\s*", txt))
            if bullet:
                txt = re.sub(r"^[•∙·▪‣]\s*", "", txt)
                kind = "bullet"
            btop = min((r["top"] for r in ln if not r["math"]), default=ln[0]["top"])
            kept.append({"kind": kind, "text": txt, "left": left, "top": btop, "bold_lead": None, "ln": ln})
            if debug: rows.append((pi, "KEEP", kind, txt[:90]))
        paras = []
        prev = None
        pitch = 20.0
        for k in kept:
            if k["kind"] == "heading":
                if prev and prev["kind"] == "heading" and k["top"] - prev["top"] < pitch * 1.6:
                    paras[-1]["text"] += " " + k["text"]
                else:
                    paras.append({"text": k["text"], "heading": True})
                prev = k; continue
            new = (prev is None or prev["kind"] == "heading" or k["kind"] == "bullet" or k["top"] - prev["top"] > 24
                   or (prev["kind"] == "prose" and abs(prev["left"] - col_margin) <= 3 and k["left"] - col_margin >= 8))
            if new:
                paras.append({"text": k["text"], "heading": False, "ln": k["ln"]})
            else:
                t = paras[-1]["text"]
                glued = join_broken_line(t, k["text"])
                new_item = bool(re.match(r"^(?:[•\-\*]|\d+[.)]|figure|fig\.|table|\*|\[\d+\])", (k.get("text") or "").strip(), re.I))
                if new_item or (CAPTION_RE.match(t) and re.match(r"^(\[\d+\]|\*|\d+[.)])", (k.get("text") or "").strip())):
                    paras.append({"text": k["text"], "heading": False, "ln": k["ln"]})
                    prev = k
                    continue
                if re.match(r"^(?:[•\-\*]|\d+[.)])", (k.get("text") or "").strip()):
                    paras.append({"text": k["text"], "heading": False, "ln": k["ln"]})
                    prev = k
                    continue
                if re.search(r"[A-Za-z]-$", t) and re.match(r"[a-z]", k["text"]):
                    paras[-1]["text"] = t + "\x01" + k["text"]
                elif re.search(r"[A-Za-z]-$", t):
                    paras[-1]["text"] = t + k["text"]
                elif glued:
                    paras[-1]["text"] = glued
                else:
                    paras[-1]["text"] = t + " " + k["text"]
            prev = k
        for p in paras:
            if p["heading"]: continue
            ln = p.get("ln")
            if not ln: continue
            lead = []
            for r in sorted(ln, key=lambda r: r["left"]):
                if r["bold"] or (r["ital"] and False):
                    lead.append(r)
                else: break
            lt = _join(lead) if lead else ""
            rest = p["text"][len(lt):].strip() if lt and p["text"].startswith(lt) else ""
            if lt and rest and len(p["text"]) > len(lt) + 20 and len(lt.split()) <= 8 and (
                    lt.endswith((".", ":")) or (len(lt.split()) <= 6 and rest[:1].isupper() and not lt.endswith((",", ";")))):
                p["text"] = rest
                excluded["run-in paragraph headings"] += 1
        return paras

    for pi, pg in enumerate(pages, 1):
        H = pg["H"]
        side = [r for r in pg["runs"] if r["rot"] or r["left"] < margin - 20]
        runs = [r for r in pg["runs"] if not (r["rot"] or r["left"] < margin - 20)]
        excluded["side stamp / margin text (e.g. the arXiv ID)"] += len(side)
        # running headers / page numbers: an isolated top band with a gap before the body
        bodyish = [r for r in runs if (r["fam"] == body_fam or r["fam"][:2] == pref)
                   and abs(r["size"] - body_size) <= 1.5]
        if bodyish:
            ys = sorted({round(r["top"]) for r in bodyish})
            y_first = ys[0]
            y_next = next((y for y in ys if y - y_first >= 18), None)
            if y_next is not None and y_next - y_first >= 18 and y_first < H * 0.09:
                # drop only the thin top band (not a large mid-page gap caused by a table)
                band_y = y_first + 14
                head_runs = [r for r in runs if r["top"] < band_y]
                txt = " ".join(r["s"] for r in head_runs).strip()
                looks_head = (len(txt.split()) <= 14 or re.search(r"\bet al\.", txt)
                              or re.fullmatch(r"[\d\sIVxlc]+", txt))
                # "88 M.H. Jarrahi" must not count as a section heading
                keep_head = REF_HEADING.match(txt) or re.match(
                    r"^\d+\.\d*(?:\.\d+)*\s+[A-Z][a-z]{2,}|^\d+\s+[A-Z][a-z]{2,}", txt)
                if head_runs and looks_head and not keep_head:
                    excluded["running headers / footers"] += len(head_runs)
                    if debug:
                        rows.append((pi, "DROP", "running headers / footers", txt[:90]))
                    runs = [r for r in runs if r["top"] >= band_y]
        # table / figure internals sit under a caption until article body resumes
        cap_hits = [r for r in runs if re.match(r"^(Table|Figure|Fig\.)\s+\d+", r["s"].strip(), re.I)]
        if cap_hits:
            body_lines = [r for r in runs if (r["fam"] == body_fam or r["fam"][:2] == pref)
                          and abs(r["size"] - body_size) <= 0.8 and (r["w"] > 280 or len(r["s"]) > 40)]
            cut_ids = set()
            for cap in cap_hits:
                cy = cap["top"]
                nxt = [r for r in body_lines if r["top"] > cy + 24]
                y1 = min((r["top"] for r in nxt), default=H)
                for r in runs:
                    if cy - 4 <= r["top"] < y1 - 8 and r is not cap and not re.match(r"^(Table|Figure|Fig\.)\s+\d+", r["s"].strip(), re.I):
                        cut_ids.add(id(r))
            if cut_ids:
                excluded["figure / table text (other font)"] += len(cut_ids)
                if debug:
                    rows.append((pi, "DROP", "figure / table text (other font)",
                                 "table/figure internals"))
                runs = [r for r in runs if id(r) not in cut_ids]
        bands = []
        if twocol_split:
            right_body = [r for r in runs if r["left"] >= twocol_split
                          and (r["fam"] == body_fam or r["fam"][:2] == pref)
                          and abs(r["size"] - body_size) <= 1.5
                          and (len(r["s"].strip()) >= 8 or r["w"] >= 40)]
            # page 1: title/author block, plus a possible keyword sidebar beside the abstract
            if pi == 1 and right_body:
                header_y = min(r["top"] for r in right_body) - 4
                # if a KEYWORDS sidebar sits beside the abstract, keep only the abstract
                kw = next((r for r in runs if r["s"].strip().upper() == "KEYWORDS"), None)
                ab = next((r for r in runs if r["s"].strip().lower() == "abstract"), None)
                if kw and ab and kw["left"] < ab["left"]:
                    gutter = ab["left"] - 8
                    above = [r for r in runs if r["top"] < header_y]
                    abs_runs = [r for r in above
                                if r["top"] >= ab["top"] - 2 and r["left"] >= gutter
                                and not LICENSE_RE.search(r["s"])]
                    dropped = [r for r in above if r not in abs_runs]
                    if dropped:
                        excluded["keyword sidebar / title / author / affiliation block"] += len(dropped)
                        if debug:
                            rows.append((pi, "DROP", "keyword sidebar / title / author / affiliation block",
                                         " ".join(r["s"] for r in dropped)[:90]))
                    if abs_runs:
                        bands.append((abs_runs, min(r["left"] for r in abs_runs), False))
                    left = [r for r in runs if r["top"] >= header_y and r["left"] < twocol_split]
                    right = [r for r in runs if r["top"] >= header_y and r["left"] >= twocol_split]
                else:
                    header = [r for r in runs if r["top"] < header_y]
                    left = [r for r in runs if r["top"] >= header_y and r["left"] < twocol_split]
                    right = [r for r in runs if r["top"] >= header_y and r["left"] >= twocol_split]
                    if header:
                        excluded["title / author / affiliation block"] += len(header)
                        if debug:
                            rows.append((pi, "DROP", "title / author / affiliation block",
                                         " ".join(r["s"] for r in header)[:90]))
            else:
                left = [r for r in runs if r["left"] < twocol_split]
                right = [r for r in runs if r["left"] >= twocol_split]
            def _flush(rs, default):
                xs = [round(r["left"]) for r in rs
                      if (r["fam"] == body_fam or r["fam"][:2] == pref)
                      and abs(r["size"] - body_size) <= 1.5 and len(r["s"]) > 25]
                if not xs:
                    return default
                cnt = collections.Counter(xs)
                thresh = max(3, 0.15 * sum(cnt.values()))
                sig = [x for x, c in cnt.items() if c >= thresh] or [min(xs)]
                return min(sig)
            if left: bands.append((left, _flush(left, margin), False))
            if right: bands.append((right, _flush(right, twocol_split), False))
        else:
            bands.append((runs, margin, True))
        paras = []
        page_figure_tokens = set()
        for bruns, cm, wrap in bands:
            paras.extend(process_runs(bruns, cm, pi, H, allow_wrapfig=wrap, in_refs=in_refs))
        outp = []
        for p in paras:
            t = p["text"].strip()
            if not t: continue
            if p["heading"]:
                if REF_HEADING.match(t):
                    in_refs = True; ref_pages.add(pi); continue
                if in_refs and (re.match(r"^(\d+|[A-Z])\s+\S", t) or APPENDIX_HEADING.match(t)) and not REF_HEADING.match(t):
                    in_refs = False
                if in_refs:
                    excluded["reference-list lines"] += 1; continue
                if APPENDIX_HEADING.match(t) or re.match(r"^appendix\b", t, re.I):
                    in_appendix = True
                if t.strip().lower() == "abstract":
                    in_abstract = True
                    excluded["abstract"] += 1
                    continue
                if in_abstract and re.match(r"^(?:\d+\s+)?(?:introduction|background|methods?)\b", t, re.I):
                    in_abstract = False
                elif in_abstract:
                    excluded["abstract"] += 1
                    continue
                outp.append(("head", HEADING_MARK + t)); continue
            if in_abstract and re.match(r"^(?:\d+\s+)?(?:introduction|background|methods?)\b", t, re.I):
                in_abstract = False
            elif in_abstract:
                excluded["abstract"] += 1; continue
            if in_appendix and not re.search(r"[.!?]$", t) and len(t.split()) >= 8:
                excluded["appendix example tables and prompt boxes"] += 1; continue
            if re.match(r"^(?:the answer is\b|answer\s*[:.])", t, re.I) or (
                    (in_appendix or in_refs) and re.search(r"\d+\s*[+\-×x*/]\s*\d+\s*=\s*\d+", t)):
                excluded["appendix example tables and prompt boxes"] += 1; continue
            if (in_appendix or re.match(r"^(?:Q|A|Question|Answer)\s*[:.]", t)) and (
                    re.search(r"\b(example|prompt|word problem|table)\b", t, re.I) or len(t.split()) <= 16
                    or re.match(r"^(?:Q|A|Question|Answer)\s*[:.]", t)):
                excluded["appendix example tables and prompt boxes"] += 1; continue
            if in_appendix and re.search(r"\b(worked example|prompt)\b", t, re.I):
                excluded["appendix example tables and prompt boxes"] += 1; continue
            if re.match(r"^(?:\d+|[*†‡])\s+\S", t) and len(t.split()) <= 24 and not re.search(r"\b(because|therefore|shows)\b", t, re.I):
                excluded["footnotes"] += 1; continue
            if re.fullmatch(r"(?:[A-Za-z]{1,3}\s+){2,}[A-Za-z0-9]{1,4}", t) and not re.search(r"[.!?]", t):
                excluded["figure axis or legend text"] += 1; continue
            if in_refs:
                excluded["reference-list entries"] += 1; ref_pages.add(pi); continue
            if re.match(r"^[A-Z]\.\d+(\.\d+)*\s+\S", t):
                excluded["appendix outline / contents entries"] += 1; continue
            if CAPTION_RE.match(t) or SUBCAP_RE.match(t) or re.fullmatch(r"[\d.,]+", t):
                # Captions are always skipped, even when they state a finding (John, Dec 8, 2026).
                caps_dropped.append((pi, t[:110])); excluded["figure / table captions"] += 1
                continue
            from analyzer_core import drop_figure_tokens
            cleaned = drop_figure_tokens(t, page_figure_tokens)
            outp.append(("body", cleaned or t))
        out_pages.append(outp)

    # a sentence cut by a page break or a figure: the lowercase fragment that opens the next body paragraph goes back to
    # the paragraph where the sentence began (it ends at that fragment's first full stop); the rest stays where it is
    from analyzer_core import split_sentences
    last = None      # the last body paragraph seen (page index, item index)
    moved = 0
    for pi_, ps in enumerate(out_pages):
        for ii, (kind, t) in enumerate(ps):
            if kind != "body": continue
            if last is not None:
                glued = join_broken_line(out_pages[last[0]][last[1]][1], t)
                if glued:
                    out_pages[last[0]][last[1]] = ("body", glued)
                    ps[ii] = ("body", "")
                    moved += 1
                    continue
            prev_text = out_pages[last[0]][last[1]][1].rstrip() if last is not None else ""
            cut_clause = clause_cut(prev_text, t)
            if last is not None and (t[:1].islower() or (cut_clause and t[:1] in "\"“'")) and (
                    cut_clause or not re.search(r"[.!?:;)\"”’\]]$", prev_text)):
                if cut_clause:
                    prev_text = re.sub(r"\.$", "", prev_text)
                    out_pages[last[0]][last[1]] = ("body", prev_text)
                sents = split_sentences(t)
                if len(sents) >= 2:
                    frag, rest = sents[0], t[len(sents[0]):].lstrip()
                    out_pages[last[0]][last[1]] = ("body", out_pages[last[0]][last[1]][1].rstrip() + " " + frag)
                    ps[ii] = ("body", rest)
                else:
                    out_pages[last[0]][last[1]] = ("body", out_pages[last[0]][last[1]][1].rstrip() + " " + t)
                    ps[ii] = ("body", "")
                moved += 1
                if ps[ii][1]: last = (pi_, ii)
                continue
            last = (pi_, ii)
    parts = []
    for i, ps in enumerate(out_pages, 1):
        parts.append(f"\n\n=== Page {i} ===\n\n" + "\n\n".join(t for _, t in ps if t))
    text = "".join(parts)
    text = _dehyphenate(text)
    chars_in = sum(len(r["s"].strip()) for pg in pages for r in pg["runs"])
    kept = _kept_chars(text)
    info = {"pages": n, "body_font": f"{body_fam} {body_size}", "margin": margin, "excluded": dict(excluded),
            "captions_kept": caps_kept, "captions_dropped": caps_dropped, "ref_pages": sorted(ref_pages), "debug": rows,
            "plaintext_fallback": False}
    if extraction_is_poor(chars_in, kept, n, _rough_sentences(text)):
        plain = _pdftotext_pages(path)
        if _kept_chars(plain) > kept + 40 and _kept_chars(plain) > kept * 2:
            text = plain
            info["plaintext_fallback"] = True
            sys.stderr.write("PDF font reader kept too little text; used pdftotext instead.\n")
    return text, info


if __name__ == "__main__":
    import sys
    t, info = extract_pdf(sys.argv[1], debug=True)
    for r in info["debug"]: print(*r, sep=" | ")
