"""Designed PDF report for the Reason Analyzer (layout follows the JSX 'Layout A', portrait)."""
import io, math, datetime, re, os
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit
import reason_types as RT
from analyzer_core import UNCLASSIFIED, glance_rows, content_line, group_speakers
import analyzer_core as AC
import source_meta as SM
from reasoning_profile import AREA_OF as PF_AREA

SITE_URL = "https://storythinking.org"
SITE_LABEL = "storythinking.org"
BRAND = "Center for Story Thinking"
W, H = 612, 792
M = 54
CW = W - 2 * M
C = {k: HexColor(v) for k, v in dict(navy="#1e1b4b", indigo="#6366f1", indigoLine="#a5b4fc", ink="#111827", text="#374151",
     muted="#6b7280", faint="#9ca3af", rule="#e5e7eb", track="#eef0f4", green="#059669", red="#dc2626", greenBg="#ecfdf5",
     greenBd="#a7f3d0", redBg="#fef2f2", redBd="#fecaca", grayBg="#fafafa", grayBd="#e5e7eb", glanceBg="#f5f7fb",
     blue="#1d4ed8", blueBg="#eff6ff", blueBd="#bfdbfe", amber="#D07006", amberBg="#D07006", amberBd="#A85405", zebra="#f6f7fb",
     orphanText="#991b1b").items()}

SUBS = {"\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2192": "->", "\u2190": "<-", "\u2264": "<=", "\u2265": ">=", "\u00a0": " ",
        "\u2009": " ", "\u202f": " ", "\ufb01": "fi", "\ufb02": "fl", "\u2032": "'", "\u2033": '"'}
# Tinos is a Times-compatible TTF (embedded so the PDF is self-contained for Acrobat). It also covers Hebrew glyphs.
def _find_tinos_dir():
    """Find the Tinos fonts (optional). Looks in REASON_ANALYZER_FONT_DIR, ./fonts next to this file, then common
    system font folders. Without Tinos the report uses the built-in Times font, which covers ordinary text."""
    import glob as _glob
    cands = [os.environ.get("REASON_ANALYZER_FONT_DIR", ""), os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")]
    for root in ("/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
                 os.path.expanduser("~/.local/share/fonts"), "/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
                 "C:\\Windows\\Fonts"):
        hits = _glob.glob(os.path.join(root, "**", "Tinos-Regular.ttf"), recursive=True) if os.path.isdir(root) else []
        cands += [os.path.dirname(h) for h in hits]
    for d in cands:
        if d and os.path.isfile(os.path.join(d, "Tinos-Regular.ttf")):
            return d
    return ""
_TINOS_DIR = _find_tinos_dir()
_TINOS_FILES = {
    "Tinos": "Tinos-Regular.ttf",
    "Tinos-Bold": "Tinos-Bold.ttf",
    "Tinos-Italic": "Tinos-Italic.ttf",
    "Tinos-BoldItalic": "Tinos-BoldItalic.ttf",
}
TINOS_MAP = {"Times-Roman": "Tinos", "Times-Bold": "Tinos-Bold",
             "Times-Italic": "Tinos-Italic", "Times-BoldItalic": "Tinos-BoldItalic"}
_TINOS_STATE = None
HEBREW_RE = re.compile(r"[\u0590-\u05FF]")

def _register_tinos():
    global _TINOS_STATE
    if _TINOS_STATE is not None:
        return _TINOS_STATE == "ok"
    try:
        for name, fn in _TINOS_FILES.items():
            path = os.path.join(_TINOS_DIR, fn)
            if not os.path.isfile(path):
                raise FileNotFoundError(path)
            pdfmetrics.registerFont(TTFont(name, path))
        _TINOS_STATE = "ok"
    except Exception:
        _TINOS_STATE = "fail"
    return _TINOS_STATE == "ok"

def bidi_display(s):
    """Reorder Hebrew runs for LTR PDF drawing. Uses python-bidi when installed."""
    try:
        from bidi.algorithm import get_display
        return get_display(s)
    except ImportError:
        pass
    out, i, n = [], 0, len(s)
    while i < n:
        if "\u0590" <= s[i] <= "\u05FF":
            j, k = i + 1, i + 1
            while j < n:
                if "\u0590" <= s[j] <= "\u05FF":
                    k = j + 1; j += 1
                elif s[j] in " \t-'\"“”‘’.,;:" and j + 1 < n and "\u0590" <= s[j + 1] <= "\u05FF":
                    j += 1
                else:
                    break
            out.append(s[i:k][::-1]); i = k
        else:
            out.append(s[i]); i += 1
    return "".join(out)

def clean(s):
    """Normalize punctuation; keep Unicode (Hebrew names must not be stripped to '?')."""
    s = "".join(SUBS.get(ch, ch) for ch in str(s if s is not None else ""))
    return "".join(ch if (ch >= " " or ch in "\n\t") else " " for ch in s)

# Up and down arrows are not in the built-in Times font. ReportLab's Symbol font draws them
# on every PDF viewer, even when no system TTF font is installed.
ARROWS = "\u2191\u2193"


def _needs_unicode_font(s):
    try:
        s.encode("cp1252")
        return False
    except UnicodeEncodeError:
        return True


def _cp1252_keep_arrows(s):
    """Replace glyphs the built-in font cannot draw, and keep the arrows Symbol can draw."""
    out = []
    for ch in s:
        if ch in ARROWS:
            out.append(ch)
            continue
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append("?")
    return "".join(out)

_DEJAVU = None
_MATH_ASCII = {
    "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma", "\u03b4": "delta", "\u03b5": "epsilon",
    "\u03b8": "theta", "\u03bb": "lambda", "\u03bc": "mu", "\u03c0": "pi", "\u03c3": "sigma",
    "\u03c6": "phi", "\u03c9": "omega", "\u0394": "Delta", "\u03a3": "Sigma", "\u03a9": "Omega",
    "\u00d7": "x", "\u00f7": "/", "\u00b1": "+/-", "\u221a": "sqrt", "\u221e": "infinity",
    "\u2248": "~", "\u2260": "!=", "\u2208": "in", "\u2282": "subset", "\u2211": "sum",
    "\u220f": "product", "\u222b": "integral", "\u2202": "d", "\u00b2": "^2", "\u00b3": "^3",
}


def _register_dejavu():
    """A font that can draw Greek and math glyphs when the body font cannot."""
    global _DEJAVU
    if _DEJAVU is not None:
        return _DEJAVU
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    try:
        if os.path.isfile(path):
            pdfmetrics.registerFont(TTFont("DejaVu", path))
            _DEJAVU = True
        else:
            _DEJAVU = False
    except Exception:
        _DEJAVU = False
    return _DEJAVU


def _math_fallback(s):
    return "".join(_MATH_ASCII.get(ch, ch) for ch in s)


def prep_text(s, font="Times-Roman", reorder=True):
    s = clean(s)
    if _register_tinos():
        font = TINOS_MAP.get(font, font)
        if reorder and HEBREW_RE.search(s):
            s = bidi_display(s)
    if _needs_unicode_font(s) and not _register_dejavu():
        s = _math_fallback(s)
        if _needs_unicode_font(s):
            s = _cp1252_keep_arrows(s)
    return s, font


def _piece_font(ch, font):
    """Keep the paragraph font. Arrows use Symbol. Other missing glyphs use DejaVu when it is installed."""
    if ch in ARROWS:
        return "Symbol"
    try:
        ch.encode("cp1252")
        return font
    except UnicodeEncodeError:
        return "DejaVu" if _register_dejavu() else font


def mixed_runs(s, font):
    """Split a line so fallback glyphs can be drawn without changing the rest of the paragraph."""
    s = s or ""
    if not s:
        return [("", font)]
    runs, cur, cur_font = [], "", _piece_font(s[0], font)
    for ch in s:
        f = _piece_font(ch, font)
        if f != cur_font and cur:
            runs.append((cur, cur_font))
            cur, cur_font = ch, f
        else:
            cur += ch
            cur_font = f
    if cur:
        runs.append((cur, cur_font))
    return runs or [("", font)]


def text_w(s, font="Times-Roman", size=10, cs=0):
    s, font = prep_text(s, font)
    width = 0
    for piece, pf in mixed_runs(s, font):
        width += stringWidth(piece, pf, size)
    return width + cs * max(0, len(s) - 1)

def tcolor(t): return HexColor(RT.COLORS.get(t, "#9ca3af"))

def fit_text(s, font="Times-Roman", size=10, width=100, cs=0):
    """Single-line text that fits `width`, truncated with an ellipsis if needed."""
    s = clean("" if s is None else s)
    if text_w(s, font, size, cs) <= width:
        return s
    ell = "\u2026"
    lo, hi = 0, len(s)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        cand = s[:mid].rstrip() + ell
        if text_w(cand, font, size, cs) <= width:
            lo = mid
        else:
            hi = mid - 1
    return (s[:lo].rstrip() + ell) if lo else ell

# sid -> ("arg"|"orphan", entry_number). Set at the start of each render.
_ENTRY_MAP = {}

def set_entry_map(args, orph):
    global _ENTRY_MAP
    m = {}
    for i, a in enumerate(args, 1):
        m[a["sid"]] = ("arg", i)
    for i, o in enumerate(orph, 1):
        m[o["sid"]] = ("orphan", i)
    _ENTRY_MAP = m

def _num_span(nums, singular, plural):
    nums = sorted(set(nums))
    if not nums:
        return ""
    if len(nums) == 1:
        return f"{singular} {nums[0]}"
    # runs of three or more consecutive numbers read "a to b"; everything else is listed (Dec 8, 2026)
    parts, k = [], 0
    while k < len(nums):
        m = k
        while m + 1 < len(nums) and nums[m + 1] == nums[m] + 1:
            m += 1
        if m - k + 1 >= 3:
            parts.append(f"{nums[k]} to {nums[m]}")
        else:
            parts.extend(str(x) for x in nums[k:m + 1])
        k = m + 1
    if len(parts) == 1:
        return f"{plural} {parts[0]}"
    return f"{plural} {', '.join(parts[:-1])} and {parts[-1]}" if len(parts) > 2 else f"{plural} {parts[0]} and {parts[1]}"

def entry_phrase(ids):
    """Reader-facing wording for assertion references: argument map entries or orphans."""
    xs = [int(i) for i in (ids if isinstance(ids, (list, tuple)) else [ids])]
    args, orph, missing = [], [], []
    for i in xs:
        kind = _ENTRY_MAP.get(i)
        if not kind:
            missing.append(i)
        elif kind[0] == "arg":
            args.append(kind[1])
        else:
            orph.append(kind[1])
    parts = []
    if args:
        parts.append(_num_span(args, "argument map entry", "argument map entries"))
    if orph:
        parts.append(_num_span(orph, "orphan", "orphans"))
    if missing and not parts:
        return "a claim in the text"
    if len(parts) == 1:
        return parts[0]
    return parts[0] + " and " + parts[1] if parts else ""

_REF_WORDS = re.compile(
    r"\b(?:[Ss]ids?|[Ss]entences?)\s+(\d+(?:\s*(?:,|;|\u2013|-|to)\s*\d+)*(?:\s+and\s+\d+)?)",
    re.I,
)

def plain_sids(text):
    """Replace 'sid 12' / 'sentence 12' with argument-map or orphan entry wording."""
    def sub(m):
        nums = []
        for a, b in re.findall(r"(\d+)(?:\s*(?:[\u2013\-]|to)\s*(\d+))?", m.group(1)):
            a = int(a)
            nums.extend(range(a, int(b) + 1) if b else [a])
        phrase = entry_phrase(nums)
        if m.group(0)[:1].isupper() and phrase:
            phrase = phrase[0].upper() + phrase[1:]
        return phrase
    return _REF_WORDS.sub(sub, str(text if text is not None else ""))

_TIE_MENTION = re.compile(r"(?:(?<=^)|(?<=[.?!;])\s*)[^.?!]*\btie[\s\-]*broken\b[^.?!]*[.?!]?", re.I)

def fill_counts(text, sm):
    """Fill count placeholders from the current totals, and put the percent sign on percentage numbers.
    Longer names are filled first so {supported} cannot eat {supportedPct}."""
    t = str(text if text is not None else "")
    a = sm.get("assertions") or 0
    pct = lambda n: round(100 * n / a) if a else 0
    vals = {"assertions": a, "supported": sm.get("supported", 0), "supportedPct": pct(sm.get("supported", 0)),
            "orphaned": sm.get("orphaned", 0), "orphanedPct": pct(sm.get("orphaned", 0))}
    if "{" in t:
        for k in ("supportedPct", "orphanedPct", "assertions", "supported", "orphaned"):
            val = str(vals[k])
            if k.endswith("Pct"):
                t = re.sub(r"\{" + k + r"\}\s*%?", val + "%", t)
            else:
                t = t.replace("{" + k + "}", val)
    if a:
        for n in {vals["supportedPct"], vals["orphanedPct"]}:
            t = re.sub(rf"\({n}\)(?!%)", f"({n}%)", t)
    return t

def _swap_internal_id(m):
    word = "argument map entries" if m.group(0).lower() == "sids" else "argument map entry"
    if m.group(0)[:1].isupper():
        word = word[:1].upper() + word[1:]
    return word

def reader_text(text):
    """Sid/sentence wording for readers; drop tie-break mentions when SHOW_TIE_BREAK is off."""
    s = plain_sids(text)
    s = re.sub(r"\bsids\b", _swap_internal_id, s, flags=re.I)
    s = re.sub(r"\bsid\b", _swap_internal_id, s, flags=re.I)
    s = remap_entry_cites(s)
    s = re.sub(r"\bentry entries\b", "entries", s, flags=re.I)
    if not SHOW_TIE_BREAK:
        s = _TIE_MENTION.sub("", s)
        s = re.sub(r"\s{2,}", " ", s).strip(" ;")
    return s


def document_unit_wording(text):
    """A document is the text, not a conversation. Transcripts keep their own wording."""
    t = str(text or "")
    t = re.sub(r"\bThis conversation\b", "This document", t)
    t = re.sub(r"\bthis conversation\b", "this document", t)
    t = re.sub(r"\bThe conversation\b", "The text", t)
    t = re.sub(r"\bthe conversation\b", "the text", t)
    return t


def _for_reader(text, sm, is_transcript):
    t = reader_text(fill_counts(text, sm))
    if not is_transcript:
        t = document_unit_wording(t)
    return t


_ENTRY_CITE = re.compile(
    r"\b(?P<label>argument map entries|argument map entry|orphans|orphan)\s+"
    r"(?P<nums>\d+(?:\s*(?:,|;|\u2013|-|to|and)\s*\d+)*)",
    re.I,
)


def remap_entry_cites(text):
    """Turn an out-of-range entry citation into the visible map number, or drop it.
    Numbers that already fit the map are left as written. A sid that plain_sids already
    converted is in range, so it is not converted a second time."""
    if not _ENTRY_MAP:
        return text
    arg_n = sum(1 for v in _ENTRY_MAP.values() if v[0] == "arg")
    orph_n = sum(1 for v in _ENTRY_MAP.values() if v[0] == "orphan")

    def resolve(n, kind):
        limit = arg_n if kind == "arg" else orph_n
        if limit and 1 <= n <= limit:
            return kind, n
        info = _ENTRY_MAP.get(n)
        if not info:
            return None
        return info

    def sub(m):
        kind = "orphan" if m.group("label").lower().startswith("orphan") else "arg"
        args, orphs = [], []
        for n in (int(x) for x in re.findall(r"\d+", m.group("nums"))):
            got = resolve(n, kind)
            if not got:
                continue
            (orphs if got[0] == "orphan" else args).append(got[1])
        parts = []
        if args:
            parts.append(_num_span(args, "argument map entry", "argument map entries"))
        if orphs:
            parts.append(_num_span(orphs, "orphan", "orphans"))
        if not parts:
            return ""
        phrase = parts[0] if len(parts) == 1 else parts[0] + " and " + parts[1]
        if m.group("label")[:1].isupper() and phrase:
            phrase = phrase[:1].upper() + phrase[1:]
        return phrase

    t = _ENTRY_CITE.sub(sub, str(text or ""))
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    return t.strip()


def complete_assertion(shown, full):
    """If a stored assertion was cut off with an ellipsis, show the full sentence. Otherwise leave it."""
    shown = re.sub(r"\s+", " ", (shown or "")).strip()
    full = re.sub(r"\s+", " ", (full or "")).strip()
    if not re.search(r"(?:…|\.\.\.)\s*$", shown):
        return shown or full
    stem = re.sub(r"(?:…|\.\.\.)\s*$", "", shown).strip()
    if not full:
        return stem
    def norm(s):
        return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    head = " ".join(norm(stem).split()[:4])
    if head and head in norm(full):
        return full
    return stem


_PLACEHOLDER_REASON = re.compile(r"given in the assertion itself", re.I)
_GENERIC_WHY = re.compile(r"^judged as .+ from the type description\.?$", re.I)
_REASON_STOP = set("a an the and or of to in on for with by as at is are was were be it its this that these those from we our they their "
                   "i you he she his her not but so if then than which who what when where how there here into also just".split())


def _reason_words(t):
    return [w for w in re.findall(r"[a-z0-9']+", str(t or "").lower().replace("\u2019", "'")) if w not in _REASON_STOP]


def _nearly_same(a, b):
    aw, bw = _reason_words(a), _reason_words(b)
    if not aw or not bw:
        return False
    aset, bset = set(aw), set(bw)
    return (sum(1 for w in bw if w in aset) >= 0.8 * len(bw)
            and sum(1 for w in aw if w in bset) >= 0.8 * max(1, len(aw)))


def _first_sentence(text):
    text = re.sub(r"\s+", " ", text).strip()
    m = re.match(r"^(.+?[.!?])(?:\s|$)", text)
    return (m.group(1) if m else text).strip()


def reason_display(rtext, assertion, explanation, location):
    """Reason line for one argument-map entry. Returns (text, fallback).
    A real reason span or citation is kept. A placeholder, an empty reason, or a reason that
    only repeats the assertion is replaced from the WHY note and the location."""
    raw = re.sub(r"\s+", " ", (rtext or "")).strip()
    if RT.bare_reference_marker(raw):
        inspired = re.search(r"\binspired by\b[^.,]{0,80}", assertion or "", re.I)
        span = (inspired.group(0) if inspired else "") or RT.analogy_span(assertion) or RT.analogy_span(explanation) or RT.citation_reason_span(assertion)
        raw = span or RT.cited_work_phrase(raw)
    placeholder = bool(_PLACEHOLDER_REASON.search(raw)) or bool(re.fullmatch(
        r"\(?\s*(?:the sentence before|the previous sentence)\s*\)?\.?", raw, re.I)) or bool(re.fullmatch(
        r"(?:Reaction|Citation|Association|Definition|Deduction|Abduction|Succession|Inspection|Induction|Motivation|Narration)\s*\(p\.\s*\d+\s*¶\s*\d+\)\.?",
        raw, re.I))
    same = _nearly_same(raw, assertion) if raw and not placeholder else False
    raw = re.sub(r"\s*\((?:p\.\s*\d+\s*¶\s*\d+|[^)]*¶\s*\d+)\)\s*$", "", raw).strip()
    if re.search(r"cited work", raw, re.I):
        raw = RT.cited_work_phrase(raw)
    if raw and not placeholder and not same and not re.search(r"type is undetermined|could not determine which", raw, re.I):
        return raw, False
    why = re.sub(r"\s+", " ", (explanation or "")).strip()
    if re.search(r"type is undetermined|could not determine which", why, re.I):
        why = ""
    why = _PLACEHOLDER_REASON.sub("", why).strip(" .;")
    why = re.sub(r"^(?:Reaction|Citation|Association|Definition|Deduction|Abduction|Succession|Inspection|Induction|Motivation|Narration)\s*[.:]\s*", "", why, flags=re.I)
    source = (assertion or "").strip()
    if source and not re.search(r"the reason uses words linked to", source, re.I):
        return source if re.search(r"[.!?]$", source) else source + ".", True
    return raw or "The reason is in the sentence.", True


def _dest_name(title):
    """Internal PDF destination for a contents entry. Stable and free of spaces."""
    return "sec_" + re.sub(r"[^A-Za-z0-9]+", "_", title or "section").strip("_")


def page1_orphan_line(is_transcript, one_speaker=False):
    if is_transcript and one_speaker:
        return ("Orphaned assertions were stated without a nearby supporting reason. "
                "In a transcript, people in the same field often leave shared assumptions unstated.")
    if is_transcript:
        return ("Orphaned assertions were stated without a nearby supporting reason. "
                "In a conversation, people in the same field often leave shared assumptions unstated.")
    return ("Orphaned assertions were stated without a nearby supporting reason. "
            "Whether that matters depends on the audience.")


def _pct_label(pct):
    if isinstance(pct, float) and pct == int(pct):
        pct = int(pct)
    return f"{pct}%"


def orphan_share_note(orphaned, pct, is_transcript, one_speaker=False):
    """The closing line of the orphan box: the real count and percent, and what to consider. Not a grade."""
    n = int(orphaned or 0)
    word = "orphan" if n == 1 else "orphans"
    what = "transcript" if is_transcript and one_speaker else ("conversation" if is_transcript else "text")
    lead = f"This {what} has {n} {word} ({_pct_label(pct)} of its assertions)."
    if pct < 10:
        who, newer = ("listeners", "listeners") if is_transcript else ("readers", "readers")
        rest = (f"For {who} who already know the field, that is usually fine; "
                f"for newer {newer}, the claims below are the ones most worth supporting.")
    elif pct <= 20:
        who = "Listeners" if is_transcript else "Readers"
        rest = (f"{who} who share the background may accept many of them, but check which claims below are new or disputed "
                "and add a reason for those.")
    else:
        who = "listeners" if is_transcript else "readers"
        rest = (f"That is a lot to take on trust unless {who} already share the background, "
                "so consider adding reasons to the most important claims below.")
    return lead + " " + rest


def orphan_intro(is_transcript, fmt, orphaned, pct, one_speaker=False):
    if is_transcript:
        where = " (the video time)" if fmt == "speech" else " (speaker, turn and time)"
        talk = "transcript" if one_speaker or fmt == "speech" else "conversation"
        body = ("These claims were stated without a nearby supporting reason in the " + talk + ". "
                "Whether that matters depends on the audience. People working in the same field often leave shared assumptions unstated, "
                "so a higher share of orphans can be normal in a " + talk + ". The useful question is which unstated claims the listeners may not actually share. "
                "Adding a bridge word (because, since, therefore...) and a reason would help when the listeners may not share the assumption. "
                "The number at the left is the entry number; where the claim appears is shown under it" + where + ". "
                "The note under each claim says what kind of claim it is and what kind of reason would support it.")
    else:
        where = " (section heading and paragraph)" if fmt == "webpage" else " (page and paragraph)"
        body = ("These claims were stated without a nearby supporting reason in the text. "
                "Whether that matters depends on the audience. Readers who already share the background may accept some foundational claims without support, "
                "so a small share of orphans can be reasonable in writing for specialists. "
                "For a wider or newer audience, or for claims that are new or disputed, adding a bridge word (because, since, therefore...) and a reason would make the argument more persuasive. "
                "The number at the left is the entry number; where the claim appears is shown under it" + where + ". "
                "The note under each claim says what kind of claim it is and what kind of reason would support it.")
    if orphaned:
        body += " " + orphan_share_note(orphaned, pct, is_transcript, one_speaker)
    return body


class Doc:
    def __init__(self, buf, title, source):
        self.c = canvas.Canvas(buf, pagesize=(W, H))
        self.c.setTitle(clean(title)); self.c.setAuthor(BRAND); self.c.setCreator("Reason Analyzer"); self.c.setProducer("Reason Analyzer")
        self.source = source; self.page = 0; self.y = 0; self.sections = {}; self.pw, self.ph = W, H
        self.deferred_contents = []; self.deferred_footers = []

    # ---- primitives (y measured from the TOP, like the JSX writer) ----
    def text(self, x, y, s, font="Times-Roman", size=10, color=None, align="left", cs=0):
        c = self.c; s, font = prep_text(s, font)
        c.setFillColor(color or C["ink"])
        runs = mixed_runs(s, font)
        w = sum(stringWidth(piece, pf, size) for piece, pf in runs) + cs * max(0, len(s) - 1)
        if align == "right": x -= w
        elif align == "center": x -= w / 2
        t = c.beginText(x, self.ph - y); t.setCharSpace(cs)
        for piece, pf in runs:
            t.setFont(pf, size); t.textOut(piece)
        c.drawText(t)
        return w
    def rect(self, x, y, w, h, fill=None, stroke=None, r=0, lw=0.8):
        c = self.c
        if fill is not None: c.setFillColor(fill)
        if stroke is not None: c.setStrokeColor(stroke); c.setLineWidth(lw)
        if r: c.roundRect(x, self.ph - y - h, w, h, r, fill=fill is not None, stroke=stroke is not None)
        else: c.rect(x, self.ph - y - h, w, h, fill=fill is not None, stroke=stroke is not None)
    def line(self, x1, y1, x2, y2, color=None, lw=0.6, dash=None):
        c = self.c; c.setStrokeColor(color or C["rule"]); c.setLineWidth(lw)
        c.setDash(*dash) if dash else c.setDash()
        c.line(x1, self.ph - y1, x2, self.ph - y2); c.setDash()
    def wrap(self, s, font, size, width):
        s, font = prep_text(s, font, reorder=False)
        # Measure with the paragraph font, and with DejaVu only for glyphs that need it.
        if not _needs_unicode_font(s):
            return simpleSplit(s, font, size, width) or [""]
        lines, cur = [], ""
        for word in s.split():
            trial = (cur + " " + word).strip()
            if text_w(trial, font, size) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines or [""]
    def para(self, x, y, s, width, font="Times-Roman", size=9, color=None, lead=None):
        lead = lead or size * 1.4
        for i, ln in enumerate(self.wrap(s, font, size, width)):
            self.text(x, y + i * lead, ln, font, size, color)
        return len(self.wrap(s, font, size, width)) * lead
    def para_h(self, s, width, font="Times-Roman", size=9, lead=None):
        return len(self.wrap(s, font, size, width)) * (lead or size * 1.4)
    def link(self, x, y, w, h, url): self.c.linkURL(url, (x, self.ph - y - h, x + w, self.ph - y), relative=0)
    def dest_link(self, x, y, w, h, name):
        if w <= 0 or h <= 0 or not name: return
        self.c.linkAbsolute("", name, (x, self.ph - y - h, x + w, self.ph - y), thickness=0)

    # ---- pages ----
    def new_page(self, header=True, landscape=False):
        if self.page: self.c.showPage()
        self.page += 1
        self.pw, self.ph = (H, W) if landscape else (W, H)
        self.c.setPageSize((self.pw, self.ph))
        if header:
            self.rect(0, 0, self.pw, 4, fill=C["indigo"])
            title_w = self.text(M, 34, "REASON ANALYZER", "Times-Bold", 7.5, C["indigo"], cs=1.6)
            self.dest_link(M, 34 - 8, title_w, 12, "page_1")
            src_w = self.pw - 2 * M - title_w - 16
            src = fit_text(self.source, "Times-Roman", 8, src_w)
            self.text(self.pw - M, 34, src, "Times-Roman", 8, PRINT_DARK, align="right")
            self.line(M, 44, self.pw - M, 44)
            self.y = 70
        else:
            self.y = 0
    def ensure(self, h):
        if self.y + h > H - 62: self.new_page(); return True
        return False
    def section(self, num, title, intro=None, key=None, landscape=False):
        self.new_page(landscape=landscape)
        self.sections[key or title] = self.page
        self.c.bookmarkPage(_dest_name(key or title))
        self.text(M, self.y + 14, f"SECTION {num}", "Times-Bold", 7.5, C["indigo"], cs=1.8)
        self.text(M, self.y + 42, title, "Times-Bold", 23, C["ink"])
        self.y += 54
        if intro: self.y += self.para(M, self.y + 4, intro, self.pw - 2 * M, size=9, color=C["muted"]) + 2
        self.rect(M, self.y + 4, 40, 2, fill=C["indigo"]); self.y += 22
    def footers(self, n):
        pass

def _footer(d, n, defer=False):
    PW, PH = d.pw, d.ph
    fy = PH - 30
    d.line(M, fy - 14, PW - M, fy - 14)
    d.text(M, fy, "Reason Analyzer  ·  " + BRAND, "Times-Roman", 7.2, PRINT_DARK)
    w = d.text(PW / 2, fy, SITE_LABEL, "Times-Bold", 7.6, C["indigo"], align="center")
    d.link(PW / 2 - w / 2, fy - 8, w, 11, SITE_URL)
    if defer:
        d.deferred_footers.append((d.page, PW, PH))
    else:
        d.text(PW - M, fy, f"Page {d.page} of {n}", "Times-Roman", 7.2, PRINT_DARK, align="right")


# ════════ Report summary helpers (John, Nov 30, 2026) ════════
WHEEL_AREAS = {  # clockwise degrees from the top, read from John's 11-reasons wheel
    "Investigation": (270, 336, "#E6C8F5", "#7e22ce"), "Ideation": (336, 387, "#FFF68A", "#a16207"),
    "Expectation": (27, 90, "#FFB77A", "#c2410c"), "Affirmation": (90, 142, "#A6D0FF", "#1d4ed8"),
    "Automation": (142, 216, "#D6FA9A", "#4d7c0f"), "Disruption": (216, 270, "#FFA8A8", "#b91c1c")}
WHEEL_NUM = {8: (301, .70), 9: (310, .78), 10: (0, .87), 7: (59, .69), 6: (104.5, .61), 5: (113.7, .89), 4: (122.6, .88),
             3: (131.8, .89), 2: (142.6, .74), 11: (180, .91), 1: (243, .76)}
WHY = ["Understanding how someone reasons is often more important than what they conclude.",
       "See beyond surface assertions to the underlying reasoning patterns.",
       "Recognize when defending existing beliefs (abduction) versus building understanding from evidence (induction).",
       "Discover blind spots in how you make decisions.",
       "Strengthen your argumentation by diversifying your reasoning types.",
       "Help people find truth and collaborate on that journey."]
LOOK_FOR = [("Heavy Reaction & Citation?", "The reasoning may be based more on emotion and authority than analysis."),
            ("High Abduction?", "The author may be defending pre-existing beliefs rather than exploring evidence."),
            ("Strong Inspection & Induction?", "Indicates systematic, evidence-based reasoning."),
            ("Diverse reasoning types?", "Suggests more sophisticated, multi-dimensional thinking."),
            ("Many orphans?", "Claims need reasons before others can weigh them."),
            ("Narration?", "Shows thinking that ties the whole story together.")]
NCS_REF = ("Lins de Holanda Coelho, G., Hanel, P. H. P., & Wolf, L. J. (2020). The very efficient assessment of need for cognition: "
           "Developing a six-item version. Assessment, 27(8), 1870\u20131885. https://doi.org/10.1177/1073191118793208")
NCS_USE = "It is widely used and helps in selection and formative assessments of students entering fields that require deep thinking."

# John, Dec 4, 2026: the wheel graphic and its notes are kept in code but not printed (too much new information).
SHOW_THINKING_SITS = False
# John, Dec 4, 2026: tie-break chips and legend are for development and testing; hide them in reader reports.
SHOW_TIE_BREAK = False
# Thin colored mark for a 0% bar, bar-width, sitting on the axis; sized to stay visible on a black laser print.
ZERO_BAR_H = 1.5
# Shown only on reports made without AI judging. Judged reports do not use these lines.
QUICK_LOOK_NOTE = (
    "This free report is a fast look at explicit reasons—the ones signaled by clear bridge and reason words that readers can readily spot. "
    "No AI was used. Because it relies on keyword and bridge-word rules only, it misses implied reasons, leading to lower accuracy and a higher rate of orphans (claims where no supporting reason was found) than an AI-judged report. "
    "Adding a Grok key runs the full AI review, which goes beyond explicit keywords to read each assertion in context and uncover implied reasons."
)
UNCLASSIFIED_PLAIN = (
    "Word rules found an explicit reason, but could not determine which of the 11 types it is. "
    "Adding a Grok key lets AI read each assertion in context and pick a type."
)
# Header filename and footer left/right: dark enough to print at small type on a black laser printer.
PRINT_DARK = HexColor("#374151")
EFFORT_INTRO = ("The 11 reason types are presented in the distribution chart based on the cognitive effort required. "
                "For example, it takes less cognitive effort to provide a reactive answer (on the left) than a narrative answer (on the right). "
                "In challenging yourself to reason with more cognitive effort, below are six traits to consider, based on the Need for Cognition scale (NCS-6).")

def type_pcts(stats):
    """Share of each of the 11 types, in wheel order, as used by the cover chart."""
    return [t["pct"] for t in stats["byType"] if t["type"] != UNCLASSIFIED] or [1] * 11

def draw_distribution_sparkline(d, bx, by, vals, scale=1, baseline=None):
    """The 11-bar distribution chart from the cover header. by is the top of the chart (y from the page top).
    Returns (width, height) of the drawn chart."""
    baseline = baseline or C["indigoLine"]
    bw, gap, min_h, var_h = 8 * scale, 11.6 * scale, 10 * scale, 58 * scale
    full_h = min_h + var_h
    mx = max(vals) or 1
    zero_h = ZERO_BAR_H * scale
    for i, (t, v) in enumerate(zip(RT.TYPE_NAMES, vals)):
        h = zero_h if v <= 0 else full_h * (v / mx)
        d.rect(bx + i * gap, by + full_h - h, bw, h, fill=tcolor(t))
    d.line(bx - 3 * scale, by + full_h + 1, bx + 11 * gap - scale, by + full_h + 1,
           baseline, max(0.6, 0.8 * scale))
    return 11 * gap, full_h + 1

def _mix(hex_a, hex_b, f):
    a = [int(hex_a[i:i + 2], 16) for i in (1, 3, 5)]; b = [int(hex_b[i:i + 2], 16) for i in (1, 3, 5)]
    return HexColor("#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(a, b)))

def draw_wheel(d, cx, cy, R, area_counts, type_counts):
    """John's 11-reasons wheel, drawn programmatically. cx, cy = center (top-based y)."""
    c = d.c; Y = d.ph - cy; r0 = 0.5 * R
    mx = max(area_counts.values()) or 1
    def pol(theta, rad):
        t = math.radians(theta); return cx + rad * math.sin(t), Y + rad * math.cos(t)
    for a, (t0, t1, base, _) in WHEEL_AREAS.items():
        n = area_counts.get(a, 0)
        f = (0.30 + 0.70 * n / mx) if n else 0.12
        c.setFillColor(_mix("#ffffff", base, f))
        p = c.beginPath()
        p.arc(cx - R, Y - R, cx + R, Y + R, startAng=90 - t0, extent=-(t1 - t0))
        p.arcTo(cx - r0, Y - r0, cx + r0, Y + r0, startAng=90 - t1, extent=(t1 - t0))
        p.close(); c.drawPath(p, fill=1, stroke=0)
    c.setStrokeColor(white); c.setLineWidth(3)
    for a, (t0, t1, _, _) in WHEEL_AREAS.items():
        x1, y1 = pol(t0, r0); x2, y2 = pol(t0, R); c.line(x1, y1, x2, y2)
    c.setStrokeColor(HexColor("#6b7280")); c.setLineWidth(1.6)
    c.line(cx - R, Y, cx - r0, Y); c.line(cx + r0, Y, cx + R, Y)
    c.circle(cx, Y, R, stroke=1, fill=0)
    c.setFillColor(white); c.circle(cx, Y, r0, stroke=1, fill=1)
    # center label
    lab = "11 Reasons"
    lw = stringWidth(lab, "Times-Bold", 12) + 12
    d.rect(cx - lw / 2, cy - 17, lw, 17, fill=HexColor("#d1d5db"), r=4)
    d.text(cx, cy - 4.5, lab, "Times-Bold", 12, C["ink"], align="center")
    d.text(cx, cy + 10, "Story Thinking Cycle", "Times-Roman", 7, C["text"], align="center")
    d.text(cx, cy + 19, "(ADIIEA)", "Times-Roman", 7, C["text"], align="center")
    # reason markers, shaded by count; counts just outside the ring
    tmax = max(type_counts.values()) or 1
    for num, (theta, fr) in WHEEL_NUM.items():
        t = RT.TYPE_NAMES[num - 1]; n = type_counts.get(t, 0)
        x, y = pol(theta, fr * R)
        g = (0.35 + 0.65 * n / tmax) if n else 0
        c.setFillColor(_mix("#ffffff", "#111827", g)); c.setStrokeColor(HexColor("#111827") if n else HexColor("#9ca3af")); c.setLineWidth(0.7)
        c.circle(x, y, 6.6, stroke=1, fill=1)
        fg = white if g > 0.5 else (C["ink"] if n else C["faint"])
        d.text(x, d.ph - y + 2.6, str(num), "Times-Bold", 7.4, fg, align="center")
        if n:
            ox, oy = pol(theta, R + 9)
            d.text(ox, d.ph - oy + 2.8, "\u00d7" + str(n), "Times-Bold", 8, C["ink"], align="center")

def draw_summary(d, sm, isT, start):
    speakers = [s for s in ((sm or {}).get("speakers") or []) if s]
    unit = "transcript" if isT and len(speakers) < 2 else ("conversation" if isT else "text")
    sm = dict(sm)
    sm["insights"] = [_for_reader(x, sm, isT) for x in (sm.get("insights") or [])]
    sm["strength"] = _for_reader(sm.get("strength", ""), sm, isT)
    sm["assessment"] = _for_reader(sm.get("assessment", ""), sm, isT)
    sm["suggestions"] = [_for_reader(x, sm, isT) for x in (sm.get("suggestions") or [])]
    sm["questions"] = [_for_reader(x, sm, isT) for x in (sm.get("questions") or [])]
    sm["traits"] = [dict(tr, ex=_for_reader(tr.get("ex", ""), sm, isT), desc=reader_text(tr.get("desc", ""))) for tr in (sm.get("traits") or [])]
    start("Report summary", f"What the results say about the {unit} as a whole. The summary describes the reasoning in the {unit}, "
          "never a person, and it does not take a side on the topic: it looks only at how the claims are supported.")
    def head(title, need=70):
        d.ensure(need)
        d.text(M, d.y + 4, title, "Times-Bold", 14, C["ink"])
        d.y += 10; d.line(M, d.y, W - M, d.y, C["rule"], 0.8); d.y += 16
    def bullets(items, size=9.4, font="Times-Roman", mark="\u2022", lead=13):
        for i, s in enumerate(items, 1):
            m = mark if mark != "#" else f"{i}."
            ls = d.wrap(s, font, size, CW - 18)
            d.ensure(len(ls) * lead + 4)
            d.text(M + 2, d.y, m, "Times-Bold", size, C["indigo"])
            for j, ln in enumerate(ls): d.text(M + 16, d.y + j * lead, ln, font, size, C["text"])
            d.y += len(ls) * lead + 4
    # Key insights (Why this report now lives on page 1; John, Dec 4, 2026)
    head("Key insights")
    bullets(sm["insights"], mark="#")
    d.y += 12
    # 3. Where the thinking sits (kept in code, not printed; John, Dec 4, 2026)
    R = 92
    if SHOW_THINKING_SITS:
        head("Where the thinking sits", need=2 * R + 70)
        y0 = d.y; cx = M + R + 14; cy = y0 + R + 12
        draw_wheel(d, cx, cy, R, sm["areaCounts"], sm["counts"])
        lx = M + 2 * R + 46; lw_ = W - M - lx
        yy = y0 + 4
        d.text(lx, yy, "AREA OF THE CYCLE", "Times-Bold", 6.6, C["muted"], cs=0.6)
        d.text(W - M, yy, "REASONS", "Times-Bold", 6.6, C["muted"], cs=0.6, align="right"); yy += 14
        tot = sum(sm["areaCounts"].values()) or 1
        for a in ["Disruption", "Investigation", "Ideation", "Expectation", "Affirmation", "Automation"]:
            t0, t1, base, dark = WHEEL_AREAS[a]; n = sm["areaCounts"].get(a, 0)
            nums = sorted(k for k, (th, _) in WHEEL_NUM.items() if PF_AREA.get(RT.TYPE_NAMES[k - 1]) == a)
            d.rect(lx, yy - 8, 10, 10, fill=HexColor(base), stroke=HexColor(dark), lw=0.6)
            d.text(lx + 16, yy, a, "Times-Bold", 9, C["ink"])
            d.text(lx + 92, yy, "reasons " + ", ".join(map(str, nums)), "Times-Roman", 8, C["muted"])
            d.text(W - M, yy, f"{n}  ({round(100 * n / tot)}%)" if n else "0", "Times-Bold" if n else "Times-Roman", 9, C["ink"] if n else C["faint"], align="right")
            yy += 14
        yy += 2
        yy += d.para(lx, yy, "Circles are the reason numbers at their places on the wheel, darker when used more; the \u00d7 figure outside "
                     "a circle is how many times that reason was used. Areas are shaded by their share.", lw_, size=7.6, color=C["muted"], lead=10)
        d.y = max(yy, cy + R + 22) + 6
        for lab, txt in (("Where the energy sits", sm["stuck"] or f"The reasons are spread across the cycle; no single area holds the {unit} for a long stretch."),
                         ("Emotion emphasis", sm["emotions"] or f"Few emotion words appear in the {unit}, so no emotion emphasis is shown.")):
            ls = d.wrap(txt, "Times-Roman", 9, CW - 130)
            d.ensure(len(ls) * 12.5 + 6)
            d.text(M, d.y, lab, "Times-Bold", 9, C["ink"])
            for j, ln in enumerate(ls): d.text(M + 130, d.y + j * 12.5, ln, "Times-Roman", 9, C["text"])
            d.y += len(ls) * 12.5 + 8
        d.y += 10
    # 4. Cognitive effort (John, Dec 4, 2026)
    head("Cognitive effort", need=160)
    c1, c2, c3 = M + 4, M + 124, M + 292
    w1, w2, w3 = 114, 160, W - M - c3 - 2
    scale = 1
    chart_w, chart_h = 11 * 11.6 * scale, 69 * scale
    # Description spans Trait + Description (columns 1-2); chart is centered in Example (column 3)
    left_w = c3 - M - 8
    ls = d.wrap(EFFORT_INTRO, "Times-Roman", 9.2, left_w)
    lead = 12.8
    text_h = len(ls) * lead
    block_h = max(text_h, chart_h)
    d.ensure(block_h + 12)
    for j, ln in enumerate(ls):
        d.text(M, d.y + j * lead, ln, "Times-Roman", 9.2, C["text"])
    col3_w = W - M - c3
    cx = c3 + max(0, (col3_w - chart_w) / 2)
    cy = d.y + max(0, (block_h - chart_h) / 2)
    draw_distribution_sparkline(d, cx, cy, sm["sparkVals"], scale=scale)
    d.y += block_h + 16
    def trait_heads():
        d.text(c1, d.y, "TRAIT", "Times-Bold", 6.6, C["muted"], cs=0.6); d.text(c2, d.y, "DESCRIPTION", "Times-Bold", 6.6, C["muted"], cs=0.6)
        d.text(c3, d.y, "EXAMPLE FROM THE TEXT", "Times-Bold", 6.6, C["muted"], cs=0.6)
        d.y += 5; d.line(M, d.y, W - M, d.y, C["rule"], 0.8); d.y += 13
    trait_heads()
    for k, tr in enumerate(sm["traits"]):
        mark = {"shown": "Shown", "partly": "Partly Shown", "missing": "Missing",
                "reversed": "Missing", "reverse": "Missing"}.get((tr.get("v") or "").lower(), "")
        l1 = d.wrap(tr["name"], "Times-Bold", 8.6, w1); l2 = d.wrap(tr["desc"], "Times-Roman", 8.2, w2)
        free = not sm.get("judged")
        blank = "Not reviewed in free report" if free else "Not reviewed."
        ex = tr["ex"] or (blank if not (tr.get("v") or "").strip() else "")
        l3 = d.wrap(ex, "Times-Roman" if tr["ex"] else "Times-Italic", 8.2, w3)
        rh = max(len(l1) + (1 if mark else 0), len(l2), len(l3)) * 10.8 + 8
        if d.ensure(rh + 22):
            trait_heads()
        if k % 2: d.rect(M, d.y - 10, CW, rh, fill=C["zebra"])
        for j, ln in enumerate(l1): d.text(c1, d.y + j * 10.8, ln, "Times-Bold", 8.6, C["ink"])
        if mark:
            d.text(c1, d.y + len(l1) * 10.8, mark, "Times-Bold", 7.2, C["indigo"])
        for j, ln in enumerate(l2): d.text(c2, d.y + j * 10.8, ln, "Times-Roman", 8.2, C["text"])
        for j, ln in enumerate(l3): d.text(c3, d.y + j * 10.8, ln, "Times-Roman" if tr["ex"] else "Times-Italic", 8.2, C["text"] if tr["ex"] else C["faint"])
        d.y += rh
    d.line(M, d.y - 8, W - M, d.y - 8, C["rule"], 0.8); d.y += 6
    if not sm.get("judged"):
        note = "AI judging is needed to score these six traits."
        d.ensure(16)
        d.text(M, d.y, note, "Times-Italic", 8.2, C["muted"])
        d.y += 14
    if sm.get("assessment"):
        ls = d.wrap(sm["assessment"], "Times-Roman", 9.2, CW - 110)
        d.ensure(len(ls) * 13 + 6)
        d.text(M, d.y, "Overall", "Times-Bold", 9.2, C["ink"])
        for j, ln in enumerate(ls): d.text(M + 110, d.y + j * 13, ln, "Times-Roman", 9.2, C["text"])
        d.y += len(ls) * 13 + 6
    # Reference sits just after the trait table (John, Dec 4, 2026)
    d.y += 10
    rl = d.wrap(NCS_REF, "Times-Roman", 7.8, CW); ul = d.wrap(NCS_USE, "Times-Italic", 7.8, CW)
    need = 22 + (len(rl) + len(ul)) * 10.5
    if d.y + need > H - 50:
        d.new_page()
    d.line(M, d.y, M + 120, d.y, C["faint"], 0.6); d.y += 12
    d.text(M, d.y, "REFERENCE", "Times-Bold", 6.8, C["muted"], cs=1.2); d.y += 12
    for ln in rl: d.text(M, d.y, ln, "Times-Roman", 7.8, C["text"]); d.y += 10.5
    for ln in ul: d.text(M, d.y, ln, "Times-Italic", 7.8, C["muted"]); d.y += 10.5
    d.y += 16
    # Strengths and next steps: Done well, Questions to ask, Next steps
    head("Strengths and next steps")
    def subhead(title):
        d.ensure(28)
        d.text(M, d.y, title, "Times-Bold", 9.4, C["ink"])
        d.y += 14
    body, lead = 9.4, 13
    subhead("Done well")
    ls = d.wrap(sm["strength"], "Times-Roman", body, CW)
    d.ensure(len(ls) * lead + 6)
    for j, ln in enumerate(ls): d.text(M, d.y + j * lead, ln, "Times-Roman", body, C["text"])
    d.y += len(ls) * lead + 10
    subhead("Questions to ask")
    bullets(sm["questions"], font="Times-Roman", size=body, mark="?", lead=lead)
    d.y += 8
    subhead("Next steps")
    bullets(sm["suggestions"], font="Times-Roman", size=body, mark="#", lead=lead)

def nice_max(v):
    if v <= 0: return 10
    for step in (5, 10, 20, 25, 50, 100):
        top = math.ceil(v / step) * step
        if top / step <= 6: return top
    return 100


def example_in_source_order(ex, recs):
    """Print an example in the order the words appear in the source."""
    import review as _RV
    assertion = (ex.get("assertion") or "").strip()
    reason = (ex.get("reason") or "").strip()
    bridge = (ex.get("bridge") or "implied").strip() or "implied"
    arrow = ex.get("bridgeArrow") or _RV.bridge_arrow(ex, recs)
    if bridge.lower() in ("implied", "citation", ""):
        if arrow == "↑":
            return f"{reason} — {assertion}"
        return f"{assertion} — {reason}"
    if arrow == "↑":
        return f"{reason} [{bridge}] {assertion}"
    return f"{assertion} [{bridge}] {reason}"

def source_display_title(meta, fallback=""):
    """Title for the running header, cover, chart, and PDF document title."""
    return SM.display_title(meta or {}, fallback) or fallback or ""


def content_line_fitted(meta, width):
    """CONTENT cell: keep the short source label only when the whole line fits."""
    line = content_line(meta)
    if text_w(line, "Times-Roman", 10) <= width:
        return line
    # drop the label, keep the kind
    if "\u00b7" in line:
        kind = line.split("\u00b7", 1)[0].strip()
        if text_w(kind, "Times-Roman", 10) <= width:
            return kind
    return fit_text(line, "Times-Roman", 10, width)


def source_about(meta):
    """Parts of the About SOURCE entry, or None when there is no source to show."""
    src = (meta or {}).get("source") or {}
    title = (src.get("title") or SM.display_title(meta, "") or "").strip()
    authors = (src.get("authors") or "").strip()
    authors = re.sub(r"^By\s+", "", authors, flags=re.I)
    if re.match(r"https?://", authors, re.I):
        authors = ""
    when = SM.version_line(src)
    url = (src.get("url") or "").strip()
    # A Source entry is for a cited work with a link (web URL, arXiv, DOI, proceedings).
    # A document title alone, with no canonical link, is not a Source entry.
    if not url:
        return None
    byline = ""
    if authors and when:
        byline = f"By {authors}  \u00b7  {when}"
    elif authors:
        byline = f"By {authors}"
    elif when:
        byline = when
    return {"title": title, "byline": byline, "url": url}


def _quick_look_note(d, y):
    """Cover note for a report made without AI judging. Returns the next y.

    The box is a little tighter than the cards above it, and the gap after it
    leaves room before CONTENTS."""
    size, lead = 8.6, 10.6
    lines = d.wrap(QUICK_LOOK_NOTE, "Times-Roman", size, CW - 28)
    nh = 10 + len(lines) * lead + 4
    d.rect(M, y, CW, nh, fill=HexColor("#fffbeb"), stroke=HexColor("#fde68a"), r=8)
    yy = y + 13
    for ln in lines:
        d.text(M + 14, yy, ln, "Times-Roman", size, C["text"])
        yy += lead
    return y + nh + 26


def quote_at_boundary(text):
    """End a context quote at a word or sentence boundary, never inside a citation."""
    t = re.sub(r"\s+", " ", (text or "")).strip()
    if t.count("(") > t.count(")"):
        t = t[:t.rfind("(")].rstrip(" ,;&")
    if re.search(r"(?:&|et al\.?,?)\s*$", t):
        cut = max(t.rfind("("), t.rfind(";"), t.rfind("."))
        if cut > 0:
            t = t[:cut].rstrip(" ,;&")
    if t and not re.search(r"[A-Za-z0-9.!?\"”’')\]]$", t):
        t = re.sub(r"\s+\S*$", "", t).rstrip(" ,;:-")
    return t


def context_lines(wrapped):
    """Every line of the context quote. The overview examples may still be shortened; these are not."""
    return list(wrapped or [])


def render(result, source_title, total_pages=None, section_pages=None, now=None, defer_numbers=False):
    now = now or datetime.datetime.now()
    stats, meta, recs = result["stats"], result["meta"], result["records"]
    isT = meta["isTranscript"]; who = meta.get("groupWord", "speaker"); Who = who.capitalize()
    args = [r for r in recs if r["status"] == "argument"]; orph = [r for r in recs if r["status"] == "orphan"]
    set_entry_map(args, orph)
    try:
        SM.attach_source(meta)
    except Exception:
        pass
    display = source_display_title(meta, source_title)
    buf = io.BytesIO()
    d = Doc(buf, "Critical Thinking Report - " + display, display)
    footer_pages = []

    # ════════ COVER ════════
    d.new_page(header=False)
    d.c.bookmarkPage("page_1")
    d.rect(0, 0, W, 196, fill=C["navy"]); d.rect(0, 196, W, 6, fill=C["indigo"])
    d.text(M, 56, "CENTER FOR STORY THINKING  ·  REASON ANALYZER", "Times-Bold", 7.5, C["indigoLine"], cs=1.8)
    title_w = d.text(M, 116, "Critical Thinking Report", "Times-Bold", 32, white)
    st = fit_text(display, "Times-Roman", 11, CW)
    d.text(M, 146, st, "Times-Roman", 11, HexColor("#e0e7ff"))
    jd = meta.get("judged")
    if jd and jd.get("missing"):
        mlab = "PARTLY AI-JUDGED REPORT  ·  some assertions kept the explicit-reason report"
    elif jd:
        mlab = "AI-JUDGED REPORT  ·  every assertion read in context and judged according to the 11 reason types"
    else:
        mlab = "EXPLICIT-REASON REPORT  ·  keyword and bridge-word rules only, no AI"
    mw = text_w(mlab, "Times-Bold", 6.8) + 16
    d.rect(M, 160, mw, 15, fill=HexColor("#312e81"), r=7)
    d.text(M + 8, 170.5, mlab, "Times-Bold", 6.8, HexColor("#c7d2fe") if jd else HexColor("#fde68a"))
    # little bar logo from the real percentages (same function as the Cognitive effort chart)
    vals = type_pcts(stats)
    bx, by = max(M + title_w + 18, W - M - 11 * 11.6), 54
    draw_distribution_sparkline(d, bx, by, vals, scale=1)
    y = 234
    cw3 = (CW - 24) / 3
    card_x = [M + i * (cw3 + 12) for i in range(3)]
    meta_cols = [("DATE", now.strftime("%B %-d, %Y")), ("CONTENT", content_line_fitted(meta, cw3)),
                 ("SENTENCES ANALYZED", f"{meta['sentences']:,}  ·  Average {meta['avgWordsPerSentence'] or 0:.1f} words")]
    for i, (k, v) in enumerate(meta_cols):
        x = card_x[i]
        d.text(x, y, k, "Times-Bold", 6.8, C["faint"], cs=1.6)
        d.text(x, y + 16, v if k == "CONTENT" else fit_text(v, "Times-Roman", 10, cw3), "Times-Roman", 10, C["ink"])
    y += 30
    cards = [(str(stats["totalAssertions"]), "Total assertions", C["ink"], C["grayBg"], C["grayBd"]),
             (str(stats["supported"]), f"Supported ({stats['supportedPct']}%)", C["green"], C["greenBg"], C["greenBd"]),
             (str(stats["orphaned"]), f"Orphaned, no reason ({stats['orphanedPct']}%)", C["red"], C["redBg"], C["redBd"])]
    for i, (num, lab, col, bg, bd) in enumerate(cards):
        x = card_x[i]
        d.rect(x, y, cw3, 60, fill=bg, stroke=bd, r=8)
        d.text(x + 18, y + 31, num, "Times-Bold", 24, col)
        d.text(x + 18, y + 50, lab, "Times-Roman", 10, C["muted"])
    y += 76
    tot = stats["totalAssertions"] or 1
    d.rect(M, y, CW, 8, fill=C["red"], r=4)
    sw = CW * stats["supported"] / tot
    if stats["supported"]: d.rect(M, y, max(8, sw), 8, fill=C["green"], r=4)
    d.text(M, y + 21, f"Supported {stats['supportedPct']}%", "Times-Bold", 7.8, C["green"])
    d.text(W - M, y + 21, f"Orphaned {stats['orphanedPct']}%", "Times-Bold", 7.8, C["red"], align="right")
    # Same idea as the orphaned-assertions box: whether a missing reason matters depends on the audience.
    one_speaker = isT and len([s for s in (meta.get("speakers") or []) if s]) < 2
    def_lines = d.wrap(page1_orphan_line(isT, one_speaker), "Times-Roman", 8.2, CW)
    for i, ln in enumerate(def_lines):
        d.text(M, y + 36 + i * 11, ln, "Times-Roman", 8.2, C["muted"])
    y += max(38 if not jd else 46, 36 + len(def_lines) * 11 + 8)
    if not jd:
        y = _quick_look_note(d, y)
    # Contents, then the Why this report box (John, Dec 4, 2026)
    many_speakers = isT and len([s for s in (meta.get("speakers") or []) if s]) >= 2
    secs = (["Reason overview", "Distribution chart"] + (["Distribution per speaker", "Stats per speaker"] if many_speakers else [])
            if isT else ["Reason overview", "Distribution chart"])
    secs += ["Argument map", "Orphaned assertions"] + (["Report summary"] if result.get("summary") else [])
    why_lead, why_size = 13, 9.4
    why_lines = [d.wrap(s, "Times-Roman", why_size, CW - 50) for s in WHY]
    gh = 36 + sum(len(ls) * why_lead + 4 for ls in why_lines)
    # The longer free-report note can push the Why box into the footer: tighten the Contents rows only as far as needed.
    row_step, row_gap = 15, 22
    avail = (H - 52) - gh - (y + 20)
    if len(secs) * row_step + row_gap > avail:
        row_step = max(12.5, min(15, (avail - 12) / len(secs)))
        row_gap = max(12, min(22, avail - len(secs) * row_step))
    d.text(M, y, "CONTENTS", "Times-Bold", 7.2, C["indigo"], cs=1.8)
    d.text(W - M, y, "PAGE", "Times-Bold", 7.2, C["indigo"], cs=1.8, align="right")
    y += 20
    for i, s in enumerate(secs):
        d.text(M, y, f"{i + 1}.", "Times-Bold", 10, C["indigo"])
        tw = d.text(M + 20, y, s, "Times-Roman", 10, C["ink"])
        pg = str((section_pages or {}).get(s, ""))
        pgw = stringWidth(pg, "Times-Bold", 10) if pg else 0
        if defer_numbers:
            d.deferred_contents.append((y, s))
        else:
            d.text(W - M, y, pg, "Times-Bold", 10, C["indigo"], align="right")
        dest = _dest_name(s)
        d.dest_link(M, y - 9, 20 + tw + 6, 13, dest)
        if pgw:
            d.dest_link(W - M - pgw - 3, y - 9, pgw + 6, 13, dest)
        d.line(M + 26 + tw, y, W - M - 18, y, C["faint"], 0.5, dash=(1, 2.5))
        y += row_step
    y += row_gap
    # Why this report (moved from the summary; John, Dec 4, 2026). Same box style as the old At a glance box.
    d.rect(M, y, CW, gh, fill=C["glanceBg"], stroke=C["grayBd"], r=8)
    d.text(M + 18, y + 22, "WHY THIS REPORT", "Times-Bold", 7.2, C["indigo"], cs=1.8)
    yy = y + 38
    for ls in why_lines:
        d.text(M + 18, yy, "\u2022", "Times-Bold", why_size, C["indigo"])
        for j, ln in enumerate(ls):
            d.text(M + 32, yy + j * why_lead, ln, "Times-Roman", why_size, C["text"])
        yy += len(ls) * why_lead + 4
    sec_no = 0
    def start(title, intro, landscape=False):
        nonlocal sec_no
        sec_no += 1
        d.section(sec_no, title, intro, key=title, landscape=landscape)

    def page_hook():
        _footer(d, total_pages or 0, defer=defer_numbers)
    # monkey-patch new_page so every page after the cover gets a footer
    orig_new = d.new_page
    def new_page_with_footer(header=True, landscape=False):
        if d.page: page_hook()
        orig_new(header, landscape)
    d.new_page = new_page_with_footer

    # ════════ 1. REASON OVERVIEW ════════
    start("Reason overview", f"How the {stats['supported']} supported reasons divide among the 11 types of reason. Bars are scaled to the "
          "most-used type; each example is the first supported assertion of that type.")
    mxc = max([t["count"] for t in stats["byType"]] + [1])
    for t in stats["byType"]:
        ex = next((x for x in (t.get("items") or []) if x.get("status") == "argument"), None)
        desc = UNCLASSIFIED_PLAIN if (not jd and t["type"] == UNCLASSIFIED) else RT.TYPE_DESCRIPTIONS.get(t["type"], "")
        desc_w = (W - M - 70) - (M + 120)
        dlines = d.wrap(desc, "Times-Roman", 8.4, desc_w)
        if len(dlines) > 2:
            dlines = dlines[:2]; dlines[-1] = dlines[-1].rstrip() + "…"
        extra = 10 if len(dlines) > 1 else 0
        h = 36 + extra + (12 if ex else 0)
        d.ensure(h)
        y = d.y
        col = tcolor(t["type"])
        d.rect(M, y - 8, 9, 9, fill=col, r=1.5)
        d.text(M + 16, y, t["type"], "Times-Bold", 11.5, C["ink"])
        for i, ln in enumerate(dlines):
            d.text(M + 120, y + i * 10, ln, "Times-Roman", 8.4, C["muted"])
        d.text(W - M - 52, y + 1, str(t["count"]), "Times-Bold", 13, col, align="right")
        d.text(W - M, y, f"{t['pct']:.1f}%", "Times-Roman", 9, C["muted"], align="right")
        bar_y = y + 9 + extra
        d.rect(M + 16, bar_y, CW - 16, 5, fill=C["track"], r=2.5)
        if t["count"]: d.rect(M + 16, bar_y, max(5, (CW - 16) * t["count"] / mxc), 5, fill=col, r=2.5)
        yy = bar_y + 14
        if ex:
            # Overview examples stay on one line (John, Dec 16, 2026). Context under each entry does not.
            generic = (ex.get("speaker") or "") == "Speaker" and len([s for s in (meta.get("speakers") or []) if s]) <= 1
            s = f"e.g. \u201c{(ex['speaker'] + ': ') if isT and not generic else ''}{example_in_source_order(ex, recs)}\u201d"
            ln = d.wrap(s, "Times-Italic", 8.6, CW - 16)[0]
            if len(d.wrap(s, "Times-Italic", 8.6, CW - 16)) > 1: ln = ln.rstrip() + "…\u201d"
            d.text(M + 16, yy, ln, "Times-Italic", 8.6, C["text"]); yy += 12
        d.y = yy + 9
    # Keep the Total row with the overview when a little room remains, without tightening the type rows.
    if d.y + 22 < d.ph - 52:
        pass
    else:
        d.ensure(22)
    d.line(M, d.y - 4, W - M, d.y - 4, C["rule"], 0.8)
    d.text(M + 16, d.y + 12, "Total", "Times-Bold", 11.5, C["ink"])
    d.text(W - M - 52, d.y + 13, str(stats["supported"]), "Times-Bold", 13, C["ink"], align="right")
    d.text(W - M, d.y + 12, "100%" if stats["supported"] else "0%", "Times-Roman", 9, C["ink"], align="right")
    d.y += 30

    # ════════ 2. DISTRIBUTION CHART ════════
    # Own landscape page. Section label is only "SECTION N"; the heading matches the contents name.
    # The framed box is the crop-ready chart (source line + bars); heading stays above it.
    start("Distribution chart",
          "Share of all supported reasons (%) for each type. Crop the framed box for a slide.",
          landscape=True)
    PW, PH = d.pw, d.ph
    bx, by, bw_, bh = M, d.y, PW - 2 * M, PH - 62 - d.y - 8
    d.rect(bx, by, bw_, bh, fill=white, stroke=C["rule"], lw=0.8)
    d.text(bx + bw_ / 2, by + 22, fit_text(f"Source: {display}", "Times-Roman", 11, bw_ - 48), "Times-Roman", 11, C["muted"], align="center")
    types = [t for t in stats["byType"] if t["type"] != UNCLASSIFIED or t["count"]]
    top = nice_max(max([t["pct"] for t in types] + [0]) * 1.12)
    step = top / 5 if top in (25, 50, 100) else top / 4
    nticks = int(round(top / step))
    left, right = bx + 78, bx + bw_ - 24
    ch_y, ch_h = by + 40, bh - 40 - 128
    for i in range(nticks + 1):
        v = step * i; yy = ch_y + ch_h - ch_h * v / top
        d.line(left, yy, right, yy, C["rule"] if i else C["text"], 0.6 if i else 1.2, dash=(3, 3) if i else None)
        d.text(left - 8, yy + 4, f"{v:g}%", "Times-Bold", 11, C["text"], align="right")
    c = d.c; c.saveState(); c.translate(bx + 22, PH - (ch_y + ch_h / 2)); c.rotate(90)
    lab, labfont = prep_text("Share of supported reasons (%)", "Times-Bold")
    c.setFillColor(C["text"]); c.setFont(labfont, 11)
    c.drawString(-stringWidth(lab, labfont, 11) / 2, 0, lab); c.restoreState()
    n = len(types); slot = (right - left) / n; bw = min(44, slot * 0.66)
    for i, t in enumerate(types):
        x = left + i * slot + (slot - bw) / 2
        h = ch_h * t["pct"] / top if t["count"] else ZERO_BAR_H
        d.rect(x, ch_y + ch_h - h, bw, h, fill=tcolor(t["type"]))
        d.text(x + bw / 2, ch_y + ch_h - h - 6, f"{t['pct']:.1f}%", "Times-Bold", 10.5, C["ink"], align="center")
        c.saveState(); c.translate(x + bw / 2 + 4, PH - (ch_y + ch_h + 10)); c.rotate(40)
        labt, labfont = prep_text(t["type"], "Times-Bold")
        c.setFillColor(C["ink"]); c.setFont(labfont, 12.5)
        c.drawString(-stringWidth(labt, labfont, 12.5), -9, labt); c.restoreState()
    d.line(bx + 24, by + bh - 30, bx + bw_ - 24, by + bh - 30, C["rule"], 0.6)
    fw = d.text(bx + bw_ / 2, by + bh - 13, "Story Thinking: 11 Types of Reason \u2014 storythinking.org", "Times-Bold", 10, C["indigo"], align="center")
    d.link(bx + bw_ / 2 - fw / 2, by + bh - 23, fw, 13, SITE_URL)
    d.y = PH
    if isT and many_speakers and stats["speakers"]:
        # Distribution per speaker: landscape page, same large labels as the distribution chart, no frame.
        grp = group_speakers(stats)
        start("Distribution per speaker",
              f"Source: {display}  \u00b7  % of each {who}'s supported reasons; each bar adds to 100%",
              landscape=True)
        PW, PH = d.pw, d.ph
        # Legend is static: all 11 types in canonical order, whether or not they appear.
        items, rows, cur, cw_ = [], [], [], 0
        legend_types = list(RT.TYPE_NAMES)
        if any(t.get("type") == UNCLASSIFIED and t.get("count") for t in stats.get("byType") or []):
            legend_types.append(UNCLASSIFIED)
        for t in legend_types:
            items.append((t, 18 + stringWidth(clean(t), "Times-Bold", 11) + 22))
        for t, w in items:
            if cur and cw_ + w > PW - 2 * M:
                rows.append((cur, cw_)); cur, cw_ = [], 0
            cur.append((t, w)); cw_ += w
        if cur:
            rows.append((cur, cw_))
        legend_h = 18 + len(rows) * 20 + 8
        names_w = max([text_w(g["speaker"][:28], "Times-Bold", 13) for g in grp] + [60])
        bx0 = M + names_w + 16
        bwid = PW - M - 70 - bx0
        top_y = d.y + 8
        avail = PH - 62 - legend_h - top_y - 30
        bar_h = max(22, min(56, avail / max(1, len(grp)) * 0.62))
        gap = min(avail / max(1, len(grp)) - bar_h, bar_h * 0.9)
        y = top_y + max(0, (avail - len(grp) * (bar_h + gap)) / 2)
        for g in grp:
            cy = y + bar_h / 2 + 4.5
            d.text(bx0 - 14, cy, g["speaker"][:28], "Times-Bold" if not g.get("isOthers") else "Times-Roman", 13,
                   C["ink"] if not g.get("isOthers") else C["muted"], align="right")
            x = bx0
            for tname in stats["typeNames"]:
                pct = g["byTypePct"].get(tname, 0)
                if not pct: continue
                w = bwid * pct / 100
                d.rect(x, y, w, bar_h, fill=tcolor(tname))
                lab = f"{pct:.0f}%"
                if w >= stringWidth(lab, "Times-Bold", 11) + 8:
                    d.text(x + w / 2, cy, lab, "Times-Bold", 11, white, align="center")
                x += w
            nlab = f"n={g['supported']}" + (" · no supported reasons" if not g["supported"] else "")
            d.text(bx0 + bwid + 10, cy, nlab, "Times-Bold", 11, C["text"])
            y += bar_h + gap
        # legend: all 11 types, large enough to read on a slide
        ly = PH - 62 - legend_h + 14
        for row, rw in rows:
            x = (PW - rw) / 2
            for t, w in row:
                d.rect(x, ly - 10, 12, 12, fill=tcolor(t), r=2); d.text(x + 18, ly, t, "Times-Bold", 11, C["text"]); x += w
            ly += 20
        fw = d.text(PW / 2, PH - 62 - 4, "Story Thinking: 11 Types of Reason \u2014 storythinking.org", "Times-Bold", 10, C["indigo"], align="center")
        d.link(PW / 2 - fw / 2, PH - 62 - 14, fw, 13, SITE_URL)
        d.y = PH

    # ════════ 4. STATS PER SPEAKER ════════
    if isT and many_speakers:
        grp = group_speakers(stats)
        others = next((g for g in grp if g.get("isOthers")), None)
        gtxt = (f" The {len(grp) - 1} {who}s with the most assertions are shown by name; the other {len(others['members'])} "
                f"({', '.join(others['members'][:6])}{'…' if len(others['members']) > 6 else ''}) are combined in \"Others\".") if others else ""
        start("Stats per speaker", f"{Who}s are sorted by number of assertions (most first; ties: more supported, then name).{gtxt} Every number "
              "comes from the same list of arguments and orphaned assertions, so the rows add up to the totals.")
        cols = [(Who.upper(), M, "left"), ("ASSERTIONS", M + 214, "right"), ("SHARE OF\nALL", M + 272, "right"),
                ("SUPPORTED", M + 334, "right"), ("ORPHANED", M + 392, "right"), ("SUPPORTED\n%", M + 446, "right"), ("AVG WORDS /\nSENTENCE", W - M, "right")]
        for lab, x, al in cols:
            parts = lab.split("\n")
            for k, ln in enumerate(parts):
                d.text(x, d.y - (len(parts) - 1 - k) * 9, ln, "Times-Bold", 6.6, C["muted"], align=al, cs=0.6)
        d.y += 8; d.line(M, d.y, W - M, d.y, C["rule"], 0.8); d.y += 4
        for i, g in enumerate(grp):
            if i % 2: d.rect(M, d.y, CW, 22, fill=C["zebra"])
            yy = d.y + 15
            d.text(M + 4, yy, g["speaker"][:34], "Times-Roman" if g.get("isOthers") else "Times-Bold", 9, C["muted"] if g.get("isOthers") else C["ink"])
            vals = [str(g["assertions"]), f"{g['shareOfAssertionsPct']:.1f}%", str(g["supported"]), str(g["orphaned"]), f"{g['supportedPct']}%",
                    f"{g['avgWordsPerSentence']:.1f}" if g.get("avgWordsPerSentence") is not None else "—"]
            colors = [C["text"], C["text"], C["green"], C["red"], C["text"], C["text"]]
            fonts = ["Times-Roman", "Times-Roman", "Times-Bold", "Times-Bold", "Times-Roman", "Times-Roman"]
            for (lab, x, al), v, colr, f in zip(cols[1:], vals, colors, fonts): d.text(x, yy, v, f, 9, colr, align=al)
            d.y += 22
        d.line(M, d.y, W - M, d.y, C["rule"], 0.8)
        yy = d.y + 15
        d.text(M + 4, yy, f"All {who}s", "Times-Bold", 9, C["ink"])
        avg = meta.get("avgWordsPerSentence")
        for (lab, x, al), v in zip(cols[1:], [str(stats["totalAssertions"]), "100%", str(stats["supported"]), str(stats["orphaned"]),
                                              f"{stats['supportedPct']}%", f"{avg:.1f}" if avg else "—"]):
            d.text(x, yy, v, "Times-Bold", 9, C["ink"], align=al)
        d.y += 44
        # counts by reason type
        tn = stats["typeNames"]
        d.ensure(60 + 24 * len(tn))
        d.text(M, d.y, "Counts by reason type", "Times-Bold", 14, C["ink"])
        d.text(M + stringWidth("Counts by reason type", "Times-Bold", 14) + 10, d.y, f"All {len(tn)} types; one column per {who} (% = share of that {who}'s supported reasons)", "Times-Roman", 7.4, C["muted"])
        d.y += 22
        ncol = len(grp) + 1; x0 = M + 120; colw = (CW - 120) / ncol
        heads = [g["speaker"] for g in grp] + [f"ALL {who.upper()}S"]
        for j, h in enumerate(heads):
            lines = d.wrap(h, "Times-Bold", 6.8, colw - 6)[:2]
            for k, ln in enumerate(lines):
                d.text(x0 + (j + 1) * colw - 4, d.y - (len(lines) - 1 - k) * 8, ln, "Times-Bold", 6.8, C["muted"], align="right")
        d.text(M, d.y, "REASON TYPE", "Times-Bold", 6.8, C["muted"], cs=0.6)
        d.y += 7; d.line(M, d.y, W - M, d.y, C["rule"], 0.8); d.y += 2
        for i, tname in enumerate(tn):
            if i % 2: d.rect(M, d.y, CW, 24, fill=C["zebra"])
            d.rect(M + 4, d.y + 8, 8, 8, fill=tcolor(tname), r=1.5)
            d.text(M + 17, d.y + 15, tname, "Times-Bold", 8.6, C["ink"])
            for j, g in enumerate(grp):
                v = g["byType"].get(tname, 0); xr = x0 + (j + 1) * colw - 4
                d.text(xr, d.y + 12, str(v), "Times-Roman", 8.6, C["ink"] if v else C["rule"], align="right")
                if v: d.text(xr, d.y + 21, f"{g['byTypePct'][tname]:.1f}%", "Times-Roman", 6.2, C["faint"], align="right")
            t = next(t for t in stats["byType"] if t["type"] == tname); xr = x0 + ncol * colw - 4
            d.text(xr, d.y + 12, str(t["count"]), "Times-Bold", 8.6, C["ink"], align="right")
            d.text(xr, d.y + 21, f"{t['pct']:.1f}%", "Times-Roman", 6.2, C["faint"], align="right")
            d.y += 24
        d.line(M, d.y, W - M, d.y, C["muted"], 0.8)
        d.text(M + 4, d.y + 15, "Total supported", "Times-Bold", 8.6, C["ink"])
        for j, g in enumerate(grp): d.text(x0 + (j + 1) * colw - 4, d.y + 15, str(g["supported"]), "Times-Bold", 8.6, C["ink"], align="right")
        d.text(x0 + ncol * colw - 4, d.y + 15, str(stats["supported"]), "Times-Bold", 8.6, C["ink"], align="right")
        d.y += 30

    # ════════ ARGUMENT MAP ════════
    judged = bool(meta.get("judged"))
    start("Argument map", f"Every supported assertion in {'the order it was said' if isT else 'document order'}.")
    video = isT and (meta.get("format") == "speech" or "youtu" in str((meta.get("source") or {}).get("url") or ""))
    if video:
        loc_ex = " (the video time, e.g. 01:24)."
    elif isT:
        loc_ex = " (speaker, turn and time)."
    elif meta.get("format") == "webpage":
        loc_ex = " (section heading and paragraph, e.g. Section name ¶ 2)."
    else:
        loc_ex = " (page and paragraph, e.g. p. 3 ¶ 2)."
    legend = [("ASSERTION", "the claim being made. The number at the left is the entry number. Where it appears is shown at the right" + loc_ex),
              ("BRIDGE", "the word that joins the claim to its reason (because, since, so that…). \u201cImplied\u201d means there is no bridge word; the link is understood. A down arrow (↓) means the assertion came before the reason, and an up arrow (↑) means the reason came before the assertion."),
              ("REASON", "the reason type and the support for the claim. The colored chip names the type of reason and its keyword, e.g. Definition (meaning). The words are the reason itself, a cited source, or where that support is in the "
               + ("video (a time such as 01:24)" if video else "document (p. N \u00b6 N)")
               + ". \u201cDirect quotation\u201d means the claim is a quotation from a cited source."),
              ("WHY", "why the reason type was chosen."),
              ("CONTEXT", "shown only when the surrounding sentence or paragraph adds something the lines above do not.")]
    if not judged:
        legend.append(("CLOSE CALL", "the word rules found a possible reason, but it may be wrong. Full AI judging reads it in context."))
    if judged:
        legend.append(("AI RUNS", "AI-judged results can vary by a few points between runs, because the AI reads each assertion in context."))
    if SHOW_TIE_BREAK:
        legend.insert(-1, ("TIE-BROKEN", "shown at the right of the bridge line when two types were honestly plausible and the overall reasoning pattern of the text broke the tie; the other type is named (alt.)."))
    LBW = 78
    lh = sum(d.para_h(t, CW - 32 - LBW, size=8.2, lead=11) + 3 for _, t in legend) + 30
    d.rect(M, d.y - 4, CW, lh, fill=C["glanceBg"], stroke=C["rule"], r=8)
    d.text(M + 16, d.y + 12, "HOW TO READ AN ENTRY", "Times-Bold", 7.2, C["indigo"], cs=1.6)
    yy = d.y + 28
    for k, t in legend:
        d.text(M + 16, yy, k, "Times-Bold", 7, C["muted"], cs=0.8)
        yy += d.para(M + 16 + LBW, yy, t, CW - 32 - LBW, size=8.2, color=C["text"], lead=11) + 3
    d.y += lh + 14
    b = stats["bridges"]
    if args:
        d.rect(M, d.y, CW, 6, fill=C["amber"], r=3)
        if b["explicit"]: d.rect(M, d.y, max(6, CW * b["explicit"] / len(args)), 6, fill=C["blue"], r=3)
        d.text(M, d.y + 19, f"Bridge word written {b['explicitPct']}% ({b['explicit']})", "Times-Bold", 7.6, C["blue"])
        d.text(W - M, d.y + 19, f"Implied, no bridge word {b['impliedPct']}% ({b['implied']})", "Times-Bold", 7.6, C["amber"], align="right")
        d.y += 40
    else:
        d.text(M, d.y, "No connected arguments found.", "Times-Roman", 10, C["muted"]); d.y += 20

    STOP = set("a an the and or of to in on for with by as at is are was were be it its this that these those from we our they their "
               "i you he she his her not but so if then than which who what when where how there here into also just".split())
    def words(t): return [w for w in re.findall(r"[a-z0-9']+", clean(t).lower().replace("\u2019", "'")) if w not in STOP]
    def wrap_first(text, font, size, w1, w):
        out, cur, width = [], "", w1
        text, font = prep_text(text, font, reorder=False)
        for wd in text.split():
            trial = (cur + " " + wd).strip()
            if text_w(trial, font, size) <= width or not cur: cur = trial
            else: out.append(cur); cur = wd; width = w
        if cur: out.append(cur)
        return out or [""]

    def loc_line(rec):
        if isT:
            rest = rec.get("location") or ""
            who = rec.get("speaker") or ""
            generic = who == "Speaker" and len([s for s in (meta.get("speakers") or []) if s]) <= 1
            if generic:
                loc = rest if rest and rest != "Speaker" else ""
            elif who and rest:
                loc = f"{who}  ·  {rest}"
            else:
                loc = who or rest
        else:
            page, para = rec.get("page"), rec.get("para")
            if page:
                loc = f"p. {page} ¶ {para}" if para else f"p. {page}"
            else:
                loc = rec.get("location") or ""
        return fit_text(loc, "Times-Bold", 8, cw2 * 0.48)

    NUM_W = 18                      # entry numbers 1, 2, 3...
    lx = M + 4 + NUM_W              # label column
    cx = lx + LBW                   # content column
    cw2 = W - M - cx
    for i, a in enumerate(args, 1):
        loc = loc_line(a)
        locw = text_w(loc, "Times-Bold", 8) + 12
        qt = quote_at_boundary(re.sub(r"\s+", " ", (a.get("quote") or a["text"]).strip()))
        full_src = re.sub(r"\s+", " ", (a.get("text") or a.get("quote") or "")).strip()
        rtext, atext0 = a["reason"], complete_assertion(a.get("assertion") or "", full_src)
        dq = bool(a.get("directQuote"))
        if not dq and a.get("explicit") and a.get("bridge") and len(rtext.split()) >= 3:
            # the reviewer kept the whole sentence as the assertion: take the bridge + reason out of it for display
            bq, rq = re.escape(clean(a["bridge"]).strip()), re.escape(rtext.strip().rstrip("."))
            for pat in (rf"^\s*{bq}\s+{rq}\s*[,;:]?\s*", rf"\s*[,;]?\s*{bq}\s+{rq}\s*", rf"^\s*{rq}\s*[,;]?\s*{bq}\s*[,]?\s*"):
                m = re.search(pat, atext0, re.I)
                if m:
                    rest = (atext0[:m.start()] + (" " if m.start() and m.end() < len(atext0) else "") + atext0[m.end():]).strip(" ,;")
                    if len(rest.split()) >= 3:
                        atext0 = rest[:1].upper() + rest[1:]
                        if not re.search(r"[.!?\u2026]$", atext0): atext0 += "."
                    break
        if not dq and a.get("explicit") and a.get("bridge"):
            # an explicit bridge inside one sentence: show the claim and the reason as separate parts
            rw0, aw0 = words(rtext), set(words(atext0))
            if rw0 and sum(1 for w in rw0 if w in aw0) >= 0.8 * len(rw0):
                br = AC.detect_bridge(a["text"])
                if br:
                    ca, cr = AC.split_on_bridge(a["text"], br)
                    if (ca and cr and ca.strip().lower() != cr.strip().lower() and len(ca.split()) >= 3 and len(cr.split()) >= 3
                            and "sentence before" not in cr.lower() and "previous sentence" not in cr.lower()):
                        atext0, rtext = ca.strip(), cr.strip()
        atext0 = re.sub(r"\s+\.", ".", atext0 or "")
        atext0 = re.sub(r"\s{2,}", " ", atext0).strip(" ,;")
        if atext0 and not re.search(r"[.!?]$", atext0) and len(atext0.split()) >= 3:
            atext0 += "."
        rtext = re.sub(r"\bi\b", "I", rtext)
        a = dict(a, assertion=atext0)
        if not dq:
            rtext, self_reason = reason_display(rtext, a["assertion"], a.get("explanation", ""), loc)
        else:
            self_reason = False
        known = set(words(a["assertion"]) + words(a["reason"]))
        qwords = words(re.sub(r"\([^)]*\d{4}[^)]*\)", "", qt))
        extra = [w for w in qwords if w not in known]
        swords = words(re.sub(r"\([^)]*\d{4}[^)]*\)", "", a["text"]))
        aset = set(words(a["assertion"]))
        was_split = sum(1 for w in swords if w not in aset) >= 2     # bridge and reason were taken out of the sentence
        show_ctx = was_split or (len(extra) >= 8 and len(extra) >= 0.3 * max(1, len(qwords)))
        atext = a["assertion"] + (f" ({a['context']})" if a.get("context") and not show_ctx else "")
        al = wrap_first(atext, "Times-Bold", 10, cw2 - locw, cw2)
        import review as _RV
        chip_kw = _RV._allowed_keyword(a.get("type") or "", a.get("keyword") or "")
        if not chip_kw:
            chip_kw = _RV._keyword_for(a.get("type") or "", "", a.get("reason") or "", a.get("explanation") or "")
        chip_kw = _RV._allowed_keyword(a.get("type") or "", chip_kw)
        chip = (a["type"] + (f" ({chip_kw})" if chip_kw else "")).upper()
        chipw = stringWidth(clean(chip), "Times-Bold", 6.6) + 12
        rfont = "Times-Italic" if self_reason else "Times-Roman"
        FS, LD, GAP = 8.6, 11.5, 4      # REASON and WHY share one size; GAP sits between labeled lines
        rl = wrap_first(rtext, rfont, FS, cw2 - chipw - 6, cw2)
        why_text = UNCLASSIFIED_PLAIN if (not judged and a.get("type") == UNCLASSIFIED) else a.get("explanation", "")
        why_text = re.sub(r"^(?:Reaction|Citation|Association|Definition|Deduction|Abduction|Succession|Inspection|Induction|Motivation|Narration|Undetermined)\s*[.:]\s*", "", why_text or "", flags=re.I)
        why_text = _RV.strip_why_locations(why_text) if why_text else why_text
        if why_text:
            why_text = why_text[:1].upper() + why_text[1:]
        wl = d.wrap(reader_text(why_text), "Times-Roman", FS, cw2)
        bridge_raw = a.get("bridge") or ""
        citation_bridge = bool(re.search(r"\bet al\.|\((?:19|20)\d{2}\)|citation", bridge_raw, re.I)) or a.get("type") == "Citation"
        btxt = f"\u201c{bridge_raw}\u201d" if a.get("explicit") and not citation_bridge else "implied"
        import review as _RV
        arrow = _RV.bridge_arrow(a, recs)
        if arrow in ("↓", "↑"):
            btxt = btxt + " " + arrow
        ql = []
        if show_ctx:
            qfull = d.wrap((qt if qt[:1] in "\u201c\"" else f"\u201c{qt}\u201d") + (f" ({a['context']})" if a.get("context") else ""),
                           "Times-Italic", 8.6, cw2)
            ql = context_lines(qfull)
        h = len(al) * 13 + GAP + 14 + GAP + len(rl) * LD + GAP + len(wl) * LD + (GAP + len(ql) * 11 if ql else 0) + 10
        d.ensure(h + 8)
        y0 = d.y
        d.rect(M + 2, y0 - 9, 3, h - 6, fill=tcolor(a["type"]), r=1.5)
        d.text(M + 2 + NUM_W, y0, str(i), "Times-Roman", 7.4, C["faint"], align="right")
        def label(y, k): d.text(lx + 8, y, k, "Times-Bold", 6.8, C["muted"], cs=0.8)
        yy = y0
        label(yy, "ASSERTION")
        d.text(W - M, yy + 0.5, loc, "Times-Bold", 8, C["indigo"], align="right")
        for ln in al: d.text(cx, yy, ln, "Times-Bold", 10, C["ink"]); yy += 13
        yy += GAP
        label(yy, "BRIDGE")
        bw = text_w(btxt, "Times-Bold", 7.4) + 12
        if a.get("explicit"):
            bg, bd, fg, lw = C["blueBg"], C["blueBd"], C["blue"], 0.8
        else:
            # outline, not a solid fill: #D07006 is close to Abduction #f97316
            bg, bd, fg, lw = white, C["amber"], C["amber"], 1.3
        d.rect(cx, yy - 8.5, bw, 12, fill=bg, stroke=bd, r=3, lw=lw); d.text(cx + 6, yy + 0.5, btxt, "Times-Bold", 7.4, fg)
        if SHOW_TIE_BREAK and a.get("tieBreak"):
            tbl = "TIE-BROKEN" + (f"  ·  ALT. {a['tieAlt'].upper()}" if a.get("tieAlt") else "")
            tbw = stringWidth(tbl, "Times-Bold", 6.4) + 10
            d.rect(W - M - tbw, yy - 8, tbw, 11, fill=white, stroke=C["ink"], r=3, lw=0.7); d.text(W - M - tbw + 5, yy, tbl, "Times-Bold", 6.4, C["ink"])
        if a.get("check") and not judged:
            cw3 = stringWidth("CLOSE CALL", "Times-Bold", 6.4) + 10
            d.rect(W - M - cw3, yy - 8, cw3, 11, fill=C["redBg"], stroke=C["redBd"], r=3); d.text(W - M - cw3 + 5, yy, "CLOSE CALL", "Times-Bold", 6.4, C["red"])
        yy += 14 + GAP
        reason_who = a.get("reasonSpeaker") or ""
        if reason_who and reason_who != a.get("speaker"):
            rtext = (rtext or "").rstrip() + " — " + reason_who
            rl = wrap_first(rtext, rfont, FS, cw2 - chipw - 6, cw2)
        label(yy, "REASON")
        d.rect(cx, yy - 8.5, chipw, 12, fill=tcolor(a["type"]), r=3); d.text(cx + 6, yy + 0.5, chip, "Times-Bold", 6.6, white)
        for k, ln in enumerate(rl):
            d.text(cx + (chipw + 6 if k == 0 else 0), yy, ln, rfont, FS, C["muted"] if self_reason else C["text"]); yy += LD
        yy += GAP
        label(yy, "WHY")
        for ln in wl: d.text(cx, yy, ln, "Times-Roman", FS, C["text"]); yy += LD
        if ql:
            yy += GAP
            label(yy, "CONTEXT")
            for ln in ql: d.text(cx, yy, ln, "Times-Italic", 8.6, C["muted"]); yy += 11
        d.line(lx, yy + 1, W - M, yy + 1, C["rule"], 0.5)
        d.y = yy + 17

    tx = M + 30; tw = CW - 30
    # ════════ ORPHANED ════════
    start("Orphaned assertions", None)
    intro = orphan_intro(isT, meta.get("format"), stats["orphaned"], stats["orphanedPct"], one_speaker)
    ih = d.para_h(intro, CW - 32, size=8.6, lead=12.5) + 22
    d.rect(M, d.y - 6, CW, ih, fill=C["redBg"], stroke=C["redBd"], r=8)
    d.para(M + 16, d.y + 10, intro, CW - 32, size=8.6, color=C["orphanText"], lead=12.5)
    d.y += ih + 16
    if not orph and not args:
        d.text(M, d.y, "No assertions were found in this text.", "Times-Roman", 10, C["muted"]); d.y += 20
    elif not orph:
        d.text(M, d.y, "No orphaned assertions found: every claim was supported with a reason.", "Times-Roman", 10, C["muted"]); d.y += 20
    for i, o in enumerate(orph, 1):
        ql = d.wrap(f"\u201c{o['assertion']}\u201d" + (f" ({o['context']})" if o.get("context") else ""), "Times-Italic", 11, tw)
        nl = d.wrap("Note: " + reader_text(o.get("note", "")), "Times-Roman", 7.8, tw)
        h = len(ql) * 14 + 12 + len(nl) * 10.5 + 16
        d.ensure(h)
        y0 = d.y
        d.rect(M + 2, y0 - 10, 3, h - 12, fill=C["red"], r=1.5)
        d.text(M + 26, y0, str(i), "Times-Roman", 7.6, C["faint"], align="right")
        yy = y0
        for ln in ql: d.text(tx, yy, ln, "Times-Italic", 11, C["ink"]); yy += 14
        d.text(tx, yy, loc_line(o), "Times-Roman", 7.6, C["muted"]); yy += 12
        for k, ln in enumerate(nl):
            if k == 0:
                d.text(tx, yy, "Note:", "Times-Bold", 7.8, C["red"])
                d.text(tx + stringWidth("Note: ", "Times-Bold", 7.8), yy, ln[6:], "Times-Roman", 7.8, C["text"])
            else: d.text(tx, yy, ln, "Times-Roman", 7.8, C["text"])
            yy += 10.5
        d.y = yy + 14

    # ════════ REPORT SUMMARY (John, Nov 30, 2026) ════════
    sm = result.get("summary")
    if sm:
        sm = dict(sm)
        sm["sparkVals"] = type_pcts(stats)
        sm["speakers"] = meta.get("speakers") or []
        sm["judged"] = bool(meta.get("judged"))
        draw_summary(d, sm, isT, start)

    # ════════ ABOUT ════════
    n_review = sum(1 for a in args if a.get("check"))
    jd = meta.get("judged")
    if jd:
        when = jd.get("date") or ""
        dated = f" ({when})" if when else ""
        kept = f"; {jd['missing']} sentences kept the explicit-reason report" if jd.get("missing") else ""
        if jd.get("recheckSkipped") and jd.get("model"):
            lead = f"Judged by Grok ({jd['model']}) only, with no second look at orphans{dated}"
        elif jd.get("model"):
            lead = f"Counts come from an AI-judged report using Grok ({jd['model']}){dated}"
        else:
            lead = f"Counts come from a judged review{dated}"
        if jd.get("recheckModel") and jd.get("recheckSent"):
            if jd.get("recheckFailed"):
                lead += (f". Orphan recheck with Grok ({jd['recheckModel']}) did not finish, "
                         "so the first-pass orphans were kept")
            else:
                resolved = jd.get("recheckResolved") or 0
                lead += (f". {jd['recheckSent']} orphans were rechecked by Grok ({jd['recheckModel']}); "
                         f"{resolved} of them now have a reason. "
                         f"The report shows {stats['orphaned']} orphans")
        extra = ""
        if jd.get("mapped"):
            extra += " A short outline of the document was made first so each claim could be read in its section."
        elif jd.get("mapFailed"):
            extra += " A short outline of the document could not be made, so judging used nearby sentences only."
        if jd.get("effort"):
            extra += f" Thinking effort was {jd['effort']}."
        if jd.get("recognizeKept"):
            nkeep = jd["recognizeKept"]
            extra += (f" {nkeep} assertion{'s' if nkeep != 1 else ''} with a clear bridge word or citation "
                      "kept the explicit-reason result.")
        bridge = ". The" if ("rechecked by" in lead or "did not finish" in lead) else ": the"
        method = (f"{lead}{bridge} script found the "
                  f"sentences, then every assertion was read in context ({jd['decided']} decisions"
                  + kept +
                  ") and a decision was made whether it was supported, counting implied support with no bridge word, and which of the 11 types "
                  "its reason fits, using the type descriptions, with keywords only as examples. A judged review can vary a little between runs."
                  + extra)
    else:
        method = ("This is the explicit-reason report: bridges and reason types were found by word rules only (bridge words and keyword "
                  f"hints), so implied reasons are not found and show as orphans. {n_review} argument{'s are' if n_review != 1 else ' is'} marked Close call. "
                  "Close call: the word rules found a possible reason, but it may be wrong. Full AI judging reads it in context. "
                  "For the full report, turn on AI judging (a Grok API key).")
    zone = now.astimezone().tzname() or "UTC"
    about = (f"Generated by Reason Analyzer on {now.strftime('%B %-d, %Y, %-I:%M %p')} {zone}. All counts, percentages and {who} rows come from "
             f"one list of arguments and orphaned assertions, so they always add up{' (totals cross-checked)' if stats['checks']['ok'] else ''}. "
             + method
             + (" " + " ".join(result.get("notes") or []) if result.get("notes") else "")
             )
    src_about = source_about(meta)
    inner_w = CW - 32
    src_h = 0
    title_lines = byline_lines = url_lines = []
    if src_about:
        if src_about["title"]:
            title_lines = d.wrap(src_about["title"], "Times-Bold", 8.6, inner_w)
        if src_about["byline"]:
            byline_lines = d.wrap(src_about["byline"], "Times-Roman", 8, inner_w)
        if src_about["url"]:
            url_lines = d.wrap(src_about["url"], "Times-Bold", 8, inner_w)
        src_h = 28 + len(title_lines) * 12 + len(byline_lines) * 11.5 + len(url_lines) * 11.5 + 6
    ah = d.para_h(about, inner_w, size=8, lead=11.5) + 60 + src_h
    d.ensure(ah + 10)
    d.y += 6
    d.rect(M, d.y, CW, ah, fill=C["glanceBg"], stroke=C["grayBd"], r=8)
    d.text(M + 16, d.y + 20, "ABOUT THIS REPORT", "Times-Bold", 7.2, C["indigo"], cs=1.8)
    hh2 = d.para(M + 16, d.y + 36, about, inner_w, size=8, color=C["text"], lead=11.5)
    yl = d.y + 36 + hh2 + 6
    if src_about:
        d.text(M + 16, yl + 6, "SOURCE", "Times-Bold", 7.2, C["indigo"], cs=1.8)
        yl += 20
        for ln in title_lines:
            d.text(M + 16, yl, ln, "Times-Bold", 8.6, C["ink"]); yl += 12
        for ln in byline_lines:
            d.text(M + 16, yl, ln, "Times-Roman", 8, C["text"]); yl += 11.5
        if url_lines and src_about["url"]:
            url_top = yl
            for ln in url_lines:
                w = d.text(M + 16, yl, ln, "Times-Bold", 8, C["indigo"]); yl += 11.5
            # one annotation covering the whole URL block, plus per-line hit areas
            block_h = 11.5 * len(url_lines)
            d.link(M + 16, url_top - 8, inner_w, block_h + 2, src_about["url"])
        yl += 6
    msg = "For more information about Story Thinking and the 11 Types of Reason, visit "
    w1 = d.text(M + 16, yl, msg, "Times-Roman", 8, C["text"])
    w2 = d.text(M + 16 + w1, yl, SITE_LABEL, "Times-Bold", 8, C["indigo"])
    d.link(M + 16 + w1, yl - 8, w2, 11, SITE_URL)
    d.y += ah

    _footer(d, total_pages or 0, defer=defer_numbers)
    d.c.save()
    return buf.getvalue(), d.page, d.sections, d.deferred_contents, d.deferred_footers

def _page_font(page, logical):
    """Resource name already used on this page for the report's Times font."""
    want = TINOS_MAP.get(logical, logical)
    for item in page.get_fonts():
        name = item[3] or ""
        if name == logical or name.endswith(want) or want in name:
            return item[4]
    return None

def _stamp_numbers(data, total, sections, contents, footers):
    """Add contents page numbers and Page N of M after the one layout pass."""
    import base64, zlib, pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf")
    extra = {}

    def face_for(logical):
        mapped = TINOS_MAP.get(logical, logical)
        if mapped in pdfmetrics.getRegisteredFontNames():
            return mapped
        return logical

    def add(page, logical, font_size, color, right, baseline, text):
        fname = _page_font(page, logical)
        if not fname or not text:
            return
        width = stringWidth(text, face_for(logical), font_size)
        x = right - width
        op = (f"BT /{fname} {font_size} Tf {color.red:.4f} {color.green:.4f} {color.blue:.4f} rg "
              f"{x:.2f} {baseline:.2f} Td ({text}) Tj ET\n").encode()
        extra.setdefault(page.get_contents()[0], []).append(op)

    if contents:
        page = doc[0]
        for y, name in contents:
            add(page, "Times-Bold", 10, C["indigo"], W - M, H - y, str(sections.get(name, "")))
    for page_no, pw, ph in footers:
        add(doc[page_no - 1], "Times-Roman", 7.2, PRINT_DARK, pw - M, 30, f"Page {page_no} of {total}")

    out = data
    for xref, ops in extra.items():
        m = re.search(rb"(%d 0 obj\n<<\n/Filter \[ /ASCII85Decode /FlateDecode \] /Length )(\d+)(\n>>\nstream\n)" % xref, out)
        if not m:
            continue
        start = m.end()
        length = int(m.group(2))
        raw = zlib.decompress(base64.a85decode(out[start:start + length], adobe=True))
        raw = raw + b"".join(ops)
        packed = base64.a85encode(zlib.compress(raw), adobe=True)
        if out[start:start + 2] != b"<~" and packed.startswith(b"<~"):
            packed = packed[2:]
        if out[start + length - 2:start + length] != b"~>" and packed.endswith(b"~>"):
            packed = packed[:-2]
        new_len = str(len(packed)).encode()
        out = out[:m.start(2)] + new_len + out[m.end(2):start] + packed + out[start + length:]
    # Stream lengths changed, so the old offsets no longer point at the objects.
    xref_at = out.rfind(b"\nxref\n")
    body = out[:xref_at + 1]
    offsets = {}
    for m in re.finditer(rb"(?m)^(\d+) 0 obj\n", body):
        offsets[int(m.group(1))] = m.start()
    max_obj = max(offsets)
    rebuilt = bytearray(body)
    new_xref = len(rebuilt)
    rebuilt.extend(f"xref\n0 {max_obj + 1}\n".encode())
    rebuilt.extend(b"0000000000 65535 f \n")
    for num in range(1, max_obj + 1):
        rebuilt.extend(f"{offsets.get(num, 0):010d} 00000 n \n".encode())
    root = re.search(rb"/Root (\d+) 0 R", data).group(1).decode()
    info = re.search(rb"/Info (\d+) 0 R", data)
    info_part = f"/Info {info.group(1).decode()} 0 R\n" if info else ""
    rebuilt.extend(
        f"trailer\n<< /Size {max_obj + 1}\n/Root {root} 0 R\n{info_part}>>\n"
        f"startxref\n{new_xref}\n%%EOF\n".encode())
    return bytes(rebuilt)

def build_pdf(result, source_title, out_path, now=None):
    now = now or datetime.datetime.now()
    data, n, secs, contents, footers = render(result, source_title, None, None, now, defer_numbers=True)
    data = _stamp_numbers(data, n, secs, contents, footers)
    with open(out_path, "wb") as f: f.write(data)
    return n
