"""Judged review: write batches of sentences in context for the reviewer (a person or the AI judging step), then merge
the reviewer's decisions back and recount everything.  See REVIEW_GUIDE.md."""
import json, os, glob, re, datetime
import analyzer_core as A
import reason_types as RT

JUDGEABLE = ("argument", "orphan", "reason")

def context_tag(r):
    """Only skipped sentences carry a tag (why the free pass skipped them). The free pass's guess for a sentence that must be
    judged (supported, orphan, reason, type, bridge) is NEVER written into the batch, so the reviewer reads every sentence fresh."""
    return f'skipped ({r.get("skipReason", "")})'

def _neighbor(recs, sid, delta):
    """The sentence just before or after this one, even across a paragraph break."""
    for i, r in enumerate(recs):
        if r["sid"] != sid:
            continue
        j = i + delta
        if j < 0 or j >= len(recs):
            return None
        other = recs[j]
        if not (other.get("text") or "").strip():
            return None
        return other
    return None


def write_batches(result, outdir, stem, size=110):
    recs = result["records"]; meta = result["meta"]
    bdir = os.path.join(outdir, "review"); os.makedirs(os.path.join(bdir, "decisions"), exist_ok=True)
    for old in glob.glob(os.path.join(bdir, "batch_*.md")): os.remove(old)
    units = []
    for r in recs:
        if not units or units[-1][0] != r["unitId"]: units.append((r["unitId"], []))
        units[-1][1].append(r)
    batches, cur, n = [], [], 0
    size = max(1, int(size or 1))
    for uid, rs in units:
        k = sum(1 for r in rs if r["status"] in JUDGEABLE)
        drop = ("heading or caption", "heading or label", "broken text", "broken text (figure or table)", "abstract",
                "notation or hyperparameter", "step sequence")
        if not k and all(r["skipReason"] in drop for r in rs) and not cur:
            continue
        # A pasted page can be one giant paragraph. Split it so a batch stays near the usual size.
        pieces = [rs]
        if k > size:
            pieces, chunk, seen = [], [], 0
            for r in rs:
                chunk.append(r)
                if r["status"] in JUDGEABLE:
                    seen += 1
                if seen >= size:
                    pieces.append(chunk); chunk, seen = [], 0
            if chunk:
                pieces.append(chunk)
        for piece in pieces:
            pk = sum(1 for r in piece if r["status"] in JUDGEABLE)
            if cur and n + pk > size:
                batches.append(cur); cur, n = [], 0
            cur.append((uid, piece)); n += pk
            if n >= size:
                batches.append(cur); cur, n = [], 0
    if cur: batches.append(cur)
    total = len(batches); paths = []
    for i, b in enumerate(batches, 1):
        sids = [r["sid"] for _, rs in b for r in rs if r["status"] in JUDGEABLE]
        L = [f"# Review batch {i:02d} of {total:02d} - {meta.get('fileName', stem)}",
             f"Judge every numbered line that is not indented ({len(sids)} sentences, sid {min(sids) if sids else '-'}-{max(sids) if sids else '-'}).",
             "Indented before and after lines are the adjacent sentences, even across a paragraph break. They are context for the nearby rule, not extra claims.",
             f"Guide: REVIEW_GUIDE.md   Write: review/decisions/batch_{i:02d}.json", ""]
        for uid, rs in b:
            first = rs[0]
            who = f"{first['speaker']} - " if meta["isTranscript"] else ""
            if not any(r["status"] in JUDGEABLE for r in rs): continue
            sec = (first.get("section") or "").strip()
            L.append(f"## {who}{first['location']}" + (f"  ·  section: {sec}" if sec else ""))
            for r in rs:
                if r["status"] in JUDGEABLE:
                    tag = f"[{(r.get('section') or '').strip()}] " if (r.get("section") or "").strip() else ""
                    L.append(f"[{r['sid']}] {tag}{r['text']}")
                    prev, nxt = _neighbor(recs, r["sid"], -1), _neighbor(recs, r["sid"], 1)
                    if prev:
                        L.append(f"   before [{prev['sid']}]: {prev['text']}")
                    if nxt:
                        L.append(f"   after [{nxt['sid']}]: {nxt['text']}")
                elif r["skipReason"] in ("question", "filler", "heading") and len(r["text"]) > 3:
                    L.append(f"   [{r['sid']}] ({context_tag(r)}) {r['text'][:200]}")
            L.append("")
        p = os.path.join(bdir, f"batch_{i:02d}.md")
        with open(p, "w", encoding="utf-8") as f: f.write("\n".join(L))
        paths.append(p)
    return {"dir": bdir, "batches": paths, "judgeable": sum(1 for r in recs if r["status"] in JUDGEABLE)}

def load_decisions(paths):
    files = []
    for p in paths:
        files += sorted(glob.glob(os.path.join(p, "*.json"))) if os.path.isdir(p) else [p]
    dec = {}
    for f in files:
        with open(f, encoding="utf-8") as fh: data = json.load(fh)
        if isinstance(data, dict): data = data.get("decisions") or data.get("items") or []
        for d in data:
            sid = int(d["sid"])
            prev = dec.get(sid)
            new_s = str(d.get("s", d.get("status", ""))).upper()[:1]
            old_s = str((prev or {}).get("s", (prev or {}).get("status", ""))).upper()[:1]
            # A rescue (S) must not be overwritten by a later O for the same sentence.
            if prev is not None and old_s == "S" and new_s != "S":
                continue
            dec[sid] = d
    return dec, files

_TYPE_ONLY = re.compile(
    r"^(?:the reason is\s+)?(?:a |an )?(?:reaction|citation|association|definition|deduction|abduction|"
    r"succession|inspection|induction|motivation|narration|undetermined)(?:\s+reason)?\.?$",
    re.I,
)
_PLACEHOLDER_R = re.compile(
    r"^(?:given in the assertion itself|next stage|the next stage|a later step|the following step|"
    r"\(the sentence before\)|the sentence before|the previous sentence|formula definition|"
    r"(?:reaction|citation|association|definition|deduction|abduction|succession|inspection|induction|motivation|narration)"
    r"(?:\s*\(p\.\s*\d+\s*¶\s*\d+\))?)\.?$",
    re.I,
)
_LOC_POINTER = re.compile(
    r"^(?:p\.\s*\d+\s*¶\s*\d+)(?:\s*,\s*p\.\s*\d+\s*¶\s*\d+)*"
    r"(?:\s+[A-Za-z][A-Za-z\-]{0,24})?$",
    re.I,
)
_LOC_IN_REASON = re.compile(r"\bp\.\s*(\d+)\s*¶\s*(\d+)\b", re.I)
_RESTATE = re.compile(r"^(?:in other words|that is)\b", re.I)


def _norm_sentence(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _prev_sentence(recs, r):
    seen = False
    prev = None
    for row in recs:
        if row is r or row.get("sid") == r.get("sid"):
            return prev
        if (row.get("text") or "").strip():
            prev = row
    return None


_DEFAULT_KEYWORD = {
    "Reaction": "emotion", "Citation": "reference", "Association": "analogy", "Definition": "meaning",
    "Deduction": "premises", "Abduction": "rationalization", "Succession": "sequence",
    "Inspection": "direct observation", "Induction": "patterns", "Motivation": "goal", "Narration": "story",
}


def _allowed_keyword(type_name, keyword):
    allowed = RT.chip_labels(type_name)
    raw = (keyword or "").strip().lower()
    return raw if raw and raw in allowed else ""


def _keyword_for(type_name, keyword, reason="", why=""):
    allowed = set(RT.chip_labels(type_name))
    kept = _allowed_keyword(type_name, keyword)
    if kept:
        return kept
    cues = RT.CUES.get(type_name) or {}
    blob = f"{keyword or ''} {reason or ''} {why or ''}".lower()
    for label, pats in cues.items():
        if label.lower() not in allowed:
            continue
        for pat in pats:
            stem = pat[:-1] if pat.endswith("*") else pat
            if stem and stem.lower() in blob:
                return label
    fallback = _DEFAULT_KEYWORD.get(type_name, "")
    return fallback if fallback in allowed else ""


_FILLER_WHY = (
    "the reason is the support given for this claim",
    "the nearby sentence gives the reason",
    "the reason is the previous step",
    "the reason is the support given",
    "judged as",
)

_WHY_FRAME = {
    "Association": "Compares this claim with",
    "Citation": "Names the source",
    "Definition": "Uses a built-in property",
    "Deduction": "Draws the claim from",
    "Abduction": "Works back from the stated view to",
    "Succession": "Takes the next step from",
    "Inspection": "Points to what was observed",
    "Induction": "Draws a pattern from",
    "Motivation": "Gives the goal or duty",
    "Narration": "Places the claim in the stated effort",
    "Reaction": "Treats the response as",
    "Undetermined": "Uses the stated support",
}

def strip_why_locations(why):
    """Remove full or partial page, paragraph, and timestamp locations from a WHY line."""
    text = why or ""
    text = re.sub(r"\(?\s*p\.\s*\d+\s*(?:¶|para\.?|paragraph)?\s*\d*\s*\)?", "", text, flags=re.I)
    text = re.sub(r"¶\s*\d*", "", text)
    text = re.sub(r"\(?\b\d{1,2}:\d{2}(?::\d{2})?\b\)?", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = text.strip(" ,;:.")
    if text and not text.endswith("."):
        text += "."
    return text

def why_is_filler(why, reason, claim):
    low = re.sub(r"\s+", " ", (why or "").strip().lower())
    if not low:
        return True
    if any(phrase in low for phrase in _FILLER_WHY):
        return True
    why_words = _content_words(low)
    source = _content_words(reason) | _content_words(claim)
    return bool(why_words) and not (why_words & source)

_WHY_SENTENCE = {
    "Reaction": "The reason is a feeling or a habit behind the claim.",
    "Citation": "The reason names a source for the claim.",
    "Association": "The reason compares the claim with something similar.",
    "Definition": "The reason names a property the claim follows from.",
    "Deduction": "The reason is a premise the claim follows from.",
    "Abduction": "The reason is evidence picked to support a view already held.",
    "Succession": "The reason is the step that comes before this one.",
    "Inspection": "The reason points to something that was observed.",
    "Induction": "The reason draws a pattern from several cases.",
    "Motivation": "The reason gives a goal or duty that motivates the claim.",
    "Narration": "The reason places the claim in a stated effort.",
    "Undetermined": "The reason supports the claim, but its type is not settled.",
}

def specific_why(type_name, reason=None, claim=None):
    """A grammatical WHY for a free report. It names no extracted keywords."""
    return _WHY_SENTENCE.get(type_name or "", "The reason supports the claim.")

def _align_why(why, type_name):
    why = re.sub(r"\s+", " ", (why or "").strip())
    for name in list(RT.TYPE_NAMES) + [A.UNCLASSIFIED]:
        why = re.sub(r"^" + re.escape(name) + r"\s*[.:—-]\s*", "", why, flags=re.I)
    if not why:
        return "The reason is the support given for this claim."
    return why[:1].upper() + why[1:]


def plain_why(why):
    """WHY text for readers: no leading type name."""
    return _align_why(why, "")


def placeholder_reason(reason):
    raw = re.sub(r"\s+", " ", (reason or "").strip()).strip(" .")
    if not raw:
        return True
    if _TYPE_ONLY.match(raw) or _PLACEHOLDER_R.match(raw) or _LOC_POINTER.match(raw):
        return True
    if _LABEL_REASON.match(raw) or _FRAGMENT_REASON.match(raw):
        return True
    if re.fullmatch(r"i hope\.?", raw, re.I):
        return True
    if re.fullmatch(r"(?:reported in cited work\s+[\d,]+|\[\d+(?:\s*,\s*\d+)*\]|\d+)", raw, re.I):
        return False
    return False


def resolve_placeholder(reason, recs, r):
    """Turn a pointer-only reason into the sentence it points at. None when it cannot be resolved."""
    raw = re.sub(r"\s+", " ", (reason or "").strip())
    if not placeholder_reason(raw):
        return raw
    loc = _LOC_IN_REASON.search(raw) or _LOC_IN_REASON.search(r.get("location") or "")
    if loc:
        want = f"p. {loc.group(1)} ¶ {loc.group(2)}"
        for row in recs:
            if want in (row.get("location") or "") and row.get("sid") != r.get("sid") and (row.get("text") or "").strip():
                return row["text"]
    prev = _prev_sentence(recs, r)
    if prev and (prev.get("text") or "").strip() and re.search(r"sentence before|previous|p\.\s*\d+", raw, re.I):
        return prev["text"]
    bridge_hit = A.in_sentence_bridge(r.get("text") or "")
    if bridge_hit and bridge_hit.get("where") == "before":
        prev = _prev_sentence(recs, r)
        if prev and (prev.get("text") or "").strip():
            return prev["text"]
    if bridge_hit and len((bridge_hit.get("reason") or "").split()) >= 2:
        return bridge_hit["reason"]
    return None


def _same_clause(a, b):
    aw = set(re.findall(r"[a-z0-9']+", (a or "").lower())) - set("a an the and or of to in on for with by is are was were".split())
    bw = set(re.findall(r"[a-z0-9']+", (b or "").lower())) - set("a an the and or of to in on for with by is are was were".split())
    if not aw or not bw:
        return False
    return (sum(1 for w in aw if w in bw) >= 0.8 * len(aw)
            and sum(1 for w in bw if w in aw) >= 0.8 * len(bw))


def _citation_numbers(reason, sentence):
    raw = re.sub(r"\s+", " ", (reason or "").strip())
    if (RT.bare_reference_marker(raw) or re.fullmatch(r"reported in cited work\s+[\d,\s]+", raw, re.I)
            or re.fullmatch(r"\d+", raw) or re.fullmatch(r"\[\d+(?:\s*,\s*\d+)*\]", raw)):
        return re.findall(r"\d+", raw)
    found = A.citation_numbers(sentence or "")
    if found and (not raw or RT.bare_reference_marker(raw) or re.search(r"cited work|\[\d+\]", raw, re.I) or A.citation_numbers(raw)):
        return found
    if A.citation_numbers(raw):
        return A.citation_numbers(raw)
    return []


def first_source_phrase(text):
    """The whole first source in a citation, with no trailing comma."""
    raw = text or ""
    paren = re.search(r"\(([^)]*\d{4}[^)]*)\)", raw)
    if paren:
        parts = [p.strip(" ,;") for p in re.split(r"\s*;\s*", paren.group(1)) if p.strip(" ,;")]
        if parts and re.search(r"[A-Za-z]", parts[0]):
            extra = len(parts) - 1
            return parts[0] + (f" + {extra} more" if extra else "")
        before = raw[:paren.start()].strip(" ,;.")
        name = re.search(r"([A-Z][A-Za-z.'\-]+(?:,\s*[A-Z]\.?)?(?:\s+and\s+[A-Z][A-Za-z.'\-]+)?)\s*$", before)
        if name and parts:
            return f"{name.group(1)}, {parts[0]}".strip(" ,;")
    m = re.search(
        r"\b([A-Z][A-Za-z.'\-]+(?:\s+and\s+[A-Z][A-Za-z.'\-]+|\s*&\s*[A-Z][A-Za-z.'\-]+|\s+et al\.?)?)"
        r"\s*[\(,]\s*((?:19|20)\d{2}[a-z]?)",
        raw)
    if not m:
        return ""
    return f"{m.group(1)}, {m.group(2)}".strip(" ,;")


def _author_year(text):
    return first_source_phrase(text)


def _match_author_year(cite, references):
    """Return the reference title only when both the author and the year match one entry."""
    m = re.search(r"([A-Za-z.'\-]+).*?((?:19|20)\d{2})", cite or "")
    if not m:
        return ""
    author, year = m.group(1).lower(), m.group(2)
    hits = []
    for val in (references or {}).values():
        blob = str(val)
        key_hit = any(str(k).lower().startswith(author) and year in str(k) for k in (references or {}))
        if (author in blob.lower() and year in blob and "checklist" not in blob.lower()) or key_hit:
            hits.append(blob)
    return hits[0] if len(hits) == 1 else ""


def named_citation(reason, sentence, references):
    """Replace a bare number with the reference-list name when one is known."""
    raw = re.sub(r"\s+", " ", (reason or "").strip())
    nums = _citation_numbers(raw, sentence)
    if not nums:
        ay = _author_year(sentence or "") or _author_year(raw)
        if ay:
            matched = _match_author_year(ay, references)
            return matched or ay
        return raw
    refs = {str(k).lstrip("0") or "0": v for k, v in (references or {}).items()}
    names = []
    for n in nums:
        key = str(int(n)) if n.isdigit() else n
        if refs.get(key) or refs.get(n):
            names.append(refs.get(key) or refs.get(n))
    if names:
        return "; ".join(names)
    ay = _author_year(sentence or "")
    if ay:
        matched = _match_author_year(ay, references)
        return matched or ay
    # A year is not a reference number.
    if nums and all(len(n) == 4 and n.startswith(("19", "20")) for n in nums):
        return ay or raw
    written = first_source_phrase(sentence or "") or first_source_phrase(raw)
    if written:
        return written
    return raw or ("[" + ",".join(nums) + "]")


def _real_reason(reason, sentence, bridge_hit):
    raw = re.sub(r"\s+", " ", (reason or "").strip())
    if raw and not placeholder_reason(raw) and not RT.bare_reference_marker(raw):
        return raw
    if bridge_hit and bridge_hit.get("reason") and len(bridge_hit["reason"].split()) >= 2:
        return bridge_hit["reason"]
    if RT.bare_reference_marker(raw):
        return RT.cited_work_phrase(raw)
    return raw


def _store_support(r, t, keyword, bridge, reason, assertion, why):
    keyword = _keyword_for(t, keyword, reason, why)
    if RT.bare_reference_marker(bridge or ""):
        bridge = "citation"
    reason = _real_reason(reason, r.get("text") or "", A.in_sentence_bridge(r.get("text") or ""))
    if RT.bare_reference_marker(reason or "") or re.search(r"cited work", reason or "", re.I):
        reason = first_source_phrase(r.get("text") or "") or reason
    why = _align_why(why, t if t in RT.TYPE_NAMES else A.UNCLASSIFIED)
    r.update({"status": "argument", "type": t, "keyword": keyword, "bridge": bridge or "implied",
              "explicit": (bridge or "").lower() not in ("", "implied", "citation"),
              "assertion": A.trim_clause(assertion or r.get("text") or ""),
              "reason": A.trim_clause(reason or ""),
              "confidence": "judged", "explanation": why, "check": False})
    r["label"] = f"{t} ({keyword})" if keyword else t
    r.pop("claimKind", None)
    r.pop("note", None)
    r.pop("tieBreak", None)
    r.pop("tieAlt", None)


def _promote_bridge(r, recs):
    """An in-sentence bridge is support. The description test must not have already rejected it."""
    hit = A.in_sentence_bridge(r.get("text") or "")
    if not hit:
        return False
    reason = hit["reason"]
    if hit["where"] == "before" or (hit["bridge"].lower() == "consequently" and len((reason or "").split()) < 2):
        prev = _prev_sentence(recs, r)
        reason = (prev or {}).get("text") or ""
        if not reason:
            return False
    if len((reason or "").split()) < 2 or _PLACEHOLDER_R.match(reason.strip()):
        return False
    kind = A.classify_reason(reason, hit["claim"], hit["bridge"].lower())
    t = kind.get("type") if kind.get("type") in RT.TYPE_NAMES else "Deduction"
    if hit["bridge"].lower() == "making it" and t not in RT.TYPE_NAMES:
        t = "Definition"
        kind = {"keyword": "properties"}
    _store_support(r, t, kind.get("keyword") or "", hit["bridge"], reason, hit["claim"],
                   f"{t}. The reason is the support given for this claim.")
    return True


_ABS_WORD = re.compile(r"\b(always|never|everyone|everybody|nobody|no one)\b", re.I)
_HAS_DATA = re.compile(
    r"\b(\d+|percent|data|survey|study|studies|instance|instances|cases?|observed|measured|sample|samples)\b",
    re.I,
)
_STEP_CUE = re.compile(r"^(?:then|next|after that|afterwards|finally)\b", re.I)
_NUMBERED_POINT = re.compile(r"^(?:second|third|fourth|fifth)\b", re.I)
_GOAL_CUE = re.compile(
    r"\b(designed to|aims to|goal is|we propose|in order to|to keep|modeled on|the model|workstreams?|named elements?|"
    r"several named|three elements|four elements|the elements)\b",
    re.I,
)
_LIST_ITEM = re.compile(
    r"^(?:it has|they have|the (?:first|second|third|next)|one |another |workstream|\d+[.)]|"
    r"the [A-Z]?[a-z]+ element|element )\b",
    re.I,
)
_LABEL_REASON = re.compile(
    r"^(?:model component needed|human body analogy|context function|quoted wish|the analogy|the comparison)$",
    re.I,
)
_FRAGMENT_REASON = re.compile(r"^(?:of|for|to|in|on|with|by)\s+(?:the|a|an)\s+\w+\.?$", re.I)


def _repeats_opening(reason, claim):
    """True when the reason only repeats the opening words of its own claim."""
    rw = re.findall(r"[a-z0-9']+", (reason or "").lower())
    cw = re.findall(r"[a-z0-9']+", (claim or "").lower())
    if len(rw) < 4 or len(cw) < len(rw):
        return False
    return cw[:len(rw)] == rw


def _if_then_analogy(sentence):
    return bool(re.search(r"\b(analogy|relate this to|compare this to|like)\b", sentence or "", re.I) and re.search(r"\bthen\b", sentence or "", re.I))


def _quoted_said(sentence):
    m = re.search(r"\b((?:Dr|Prof|Mr|Ms|Mrs)\.?\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b.{0,40}\b(?:said|saying)\b", sentence or "")
    if not m:
        return ""
    return ((m.group(1) or "") + m.group(2)).strip()


def _named_author_subject(sentence):
    m = re.match(r"^([A-Z][A-Za-z.'\-]+(?:\s+et al\.?)?)\s*\(((?:19|20)\d{2})\)", sentence or "")
    return f"{m.group(1)} ({m.group(2)})" if m else ""


def _internal_pointer(sentence):
    m = re.search(r"\b((?:Appendix(?:\s+Table)?|Section|Table)\s+[A-Z]?\d+(?:\.\d+)?)\b", sentence or "", re.I)
    return m.group(1) if m else ""


def _goal_want(sentence):
    m = re.search(r"\b(?:I|we) want (?:you )?to\s+(\w+[^.]{0,60})", sentence or "", re.I)
    return m.group(1).strip(" .") if m else ""


def _named_study(sentence):
    """A specific external study, benchmark, or report named inside the sentence."""
    m = re.search(r"\b((?:the\s+)?(?:\d{4}\s+)?[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,6}\s+(?:Study|Benchmark|Report|Survey))\b", sentence or "")
    if m and re.search(r"\b(reported|found|lines up|according|study|benchmark)\b", sentence or "", re.I):
        return m.group(1)
    return ""


def _informal_source(sentence):
    """A person or everyday outlet cited as the source, such as a neighbor or a TV report."""
    text = sentence or ""
    m = re.search(
        r"\b((?:my |our )?(?:neighbor|neighbour|cousin|friend|colleague)|(?:a |the )?researcher|TV|television|radio)\b",
        text, re.I)
    if not m:
        m = re.search(r"\b((?:my |our )?uncle|news|researcher)\b", text, re.I)
    if not m:
        return ""
    if not re.search(r"\b(heard|told|said|says|agrees|according|reported|saw)\b", text, re.I):
        return ""
    lead = re.search(
        r"((?:my |our )?(?:uncle|neighbor|neighbour|cousin|friend|colleague)[^.]{0,80}?(?:told me|said|says|agrees)|"
        r"(?:I |we )?(?:saw|heard) on (?:the )?news[^.]{0,40}?(?:scientist|researcher)[^.]{0,20}?said|"
        r"(?:the )?news[^.]{0,40}?(?:scientist|researcher)[^.]{0,20}?said|"
        r"(?:I |we )?(?:saw|heard) on (?:the )?(?:news|TV|television|radio)(?: last \w+)?)",
        text, re.I)
    if lead:
        return lead.group(1).strip(" ,")
    # Keep the descriptors that give the source its weight, up to the reporting verb.
    tail = re.search(re.escape(m.group(1)) + r"[^.]{0,70}?\b(?:told me|said|says|agrees|reported)\b", text, re.I)
    return tail.group(0).strip(" ,") if tail else m.group(1)


def claim_without_source(sentence, source):
    """Strip a reporting frame only when the rest is a complete claim."""
    text = (sentence or "").strip()
    if re.search(r"\bagrees with me\b", text, re.I):
        return text
    changed = text
    for _ in range(3):
        frame = None
        for hit in re.finditer(
                r"\b(?:said|says|told me|reported|research suggests|studies show|evidence indicates|finds|people say|someone said)\b(?:\s+(?:\w+\s+){0,3}that\s+|\s+)",
                changed, re.I):
            frame = hit
        if not frame:
            break
        rest = changed[frame.end():].strip(" .")
        if len(rest.split()) >= 3 and re.search(r"\b(is|are|was|were|can|will|would|could|should|stays?|has|have|aren't|isn't|don't|doesn't|it's|that's)\b", rest, re.I):
            changed = rest[:1].lower() + rest[1:]
        else:
            break
    return changed


def _goal_phrase(sentence):
    """A built-in goal or purpose inside one sentence."""
    m = re.search(r"\b((?:seeking|dedicated to|in response to)\b[^.]{0,80})", sentence or "", re.I)
    return m.group(1).strip(" ,;") if m else ""


def _bare_absolute(sentence, reason):
    """A bare always/never/everyone claim with no instances or data is not Induction."""
    blob = f"{sentence or ''} {reason or ''}"
    if not _ABS_WORD.search(sentence or ""):
        return False
    return not _HAS_DATA.search(blob)


def _nearby_explains(claim, prior):
    """True when 'Claim, because Prior' can explain why the claim holds."""
    if not (claim or "").strip() or not (prior or "").strip():
        return False
    if re.search(r"\b(because|since|therefore|thus|hence|so that|due to|makes|make|means|causes?)\b", prior, re.I):
        return True
    stop = {"this", "that", "with", "from", "have", "been", "were", "they", "them", "then", "than",
            "when", "what", "will", "would", "could", "should", "their", "there", "about"}
    cw = set(re.findall(r"[a-z]{4,}", (claim or "").lower())) - stop
    pw = set(re.findall(r"[a-z]{4,}", (prior or "").lower())) - stop
    return bool(cw & pw)


def _prev_claim(recs, r):
    prev = None
    for row in recs:
        if row is r or row.get("sid") == r.get("sid"):
            return prev
        if row.get("status") in ("argument", "orphan", "reason") and (row.get("text") or "").strip():
            prev = row
    return None


_STEP_LINE = re.compile(
    r"^(?:first|then|next|after that|afterwards|finally|at each cycle|at each step|in the next step)\b",
    re.I,
)


def _link_sequence_lead_in(recs):
    """A sentence that introduces a sequence is Succession, not a pattern from instances."""
    for i, r in enumerate(recs):
        text = (r.get("text") or "").strip()
        if not re.search(r"\b(sequence|steps I propose|here is the sequence)\b", text, re.I):
            continue
        nxt = next((recs[j] for j in range(i + 1, len(recs)) if (recs[j].get("text") or "").strip()), None)
        if not nxt or not re.match(r"^(?:first|1[.)])\b", (nxt.get("text") or "").strip(), re.I):
            continue
        if r.get("status") in ("orphan", "argument", "skipped"):
            _store_support(r, "Succession", "sequence", "implied", nxt.get("text") or "", text,
                           "Succession. This sentence introduces the sequence that follows.")


def _link_mechanism_steps(recs):
    """A step in a mechanism links to the step before it, instead of repeating itself."""
    for i, r in enumerate(recs):
        text = (r.get("text") or "").strip()
        if r.get("status") not in ("orphan", "argument"):
            continue
        if not _STEP_LINE.match(text):
            continue
        prev = None
        for row in reversed(recs[:i]):
            if (row.get("text") or "").strip() and row.get("status") != "skipped":
                prev = row
                break
        if not prev:
            if r.get("status") == "argument" and _same_clause(r.get("reason"), text):
                r["reason"] = "the start of the sequence"
            continue
        reason = r.get("reason") or ""
        if r.get("status") == "argument" and r.get("type") == "Succession" and not _same_clause(reason, text):
            continue
        _store_support(r, "Succession", "sequence", "implied", prev.get("text") or "", text,
                       "Succession. The reason is the previous step.")
        r["reasonSid"] = prev.get("sid")


def _recover_succession(recs):
    """A procedure step links to the real prior step when one is present."""
    for r in recs:
        text = r.get("text") or ""
        note = f"{r.get('note') or ''} {r.get('explanation') or ''} {r.get('reason') or ''}"
        stepish = bool(_STEP_CUE.match(text.strip()) or re.search(r"procedure step|prior step|next step", note, re.I))
        same_goal = r.get("status") == "argument" and r.get("type") == "Motivation"
        if r.get("status") not in ("orphan", "argument"):
            continue
        if not stepish and not (same_goal and _STEP_CUE.match(text.strip())):
            # A chain of steps that all cite one earlier goal: relink to the previous step.
            if not (same_goal and r.get("reason")):
                continue
            prev = _prev_claim(recs, r)
            if not prev or not _STEP_CUE.match((prev.get("text") or "").strip()):
                if not (prev and _STEP_CUE.match(text.strip())):
                    continue
        prev = _prev_claim(recs, r)
        if not prev or not (prev.get("text") or "").strip():
            continue
        if _same_clause(r.get("reason"), prev.get("text")) and r.get("type") == "Succession":
            continue
        # Do not pull a step back onto a distant goal when the previous sentence is the prior step.
        if r.get("status") == "argument" and r.get("type") == "Succession" and _same_clause(r.get("reason"), prev.get("text")):
            continue
        if stepish or _STEP_CUE.match(text.strip()) or (
                same_goal and prev.get("type") in ("Motivation", "Succession") and _STEP_CUE.match(text.strip())):
            _store_support(r, "Succession", "sequence", "implied", prev.get("text") or "", text,
                           "Succession. The reason is the previous step.")


def _explains(reason, claim):
    """True when the neighbor sentence can stand as the reason for the claim."""
    if _same_clause(reason, claim):
        return False
    if not re.search(r"\b(because|since|therefore|due to|makes|make|causes?)\b", reason or "", re.I):
        return False
    stop = {"this", "that", "with", "from", "have", "been", "were", "they", "them", "then", "than",
            "when", "what", "will", "would", "could", "should", "their", "there", "about", "makes"}
    cw = set(re.findall(r"[a-z]{4,}", (claim or "").lower())) - stop
    rw = set(re.findall(r"[a-z]{4,}", (reason or "").lower())) - stop
    return bool(cw & rw)


def _pair_neighbors(recs):
    """Pair a claim with the sentence just before or after it. An in-sentence reason wins first."""
    for i, r in enumerate(recs):
        if r.get("status") != "orphan":
            continue
        text = (r.get("text") or "").strip()
        if not text or _NUMBERED_POINT.match(text) or _RESTATE.match(text):
            continue
        hit = A.in_sentence_bridge(text)
        if hit and len((hit.get("reason") or "").split()) >= 2 and not _same_clause(hit.get("reason"), hit.get("claim")):
            kind = A.classify_reason(hit["reason"], hit["claim"], hit["bridge"].lower())
            t = kind.get("type") if kind.get("type") in RT.TYPE_NAMES else "Deduction"
            _store_support(r, t, kind.get("keyword") or "", hit["bridge"], hit["reason"], hit["claim"],
                           f"{t}. The sentence gives its own reason.")
            continue
        for j in (i - 1, i + 1):
            if j < 0 or j >= len(recs):
                continue
            other = recs[j]
            other_text = (other.get("text") or "").strip()
            if not other_text or other.get("status") == "skipped":
                continue
            # A different speaker may finish the thought when that turn genuinely explains the claim.
            if r.get("speaker") and other.get("speaker") and r.get("speaker") != other.get("speaker"):
                if re.search(r"\b(not the same|is not|isn't|however|disagree|wrong|hate|love|i feel|i hate)\b", other_text, re.I):
                    continue
                if not re.search(r"\b(because|since|so that|which means)\b", other_text, re.I) and not other_text[:1].islower():
                    continue
            contrast = bool(re.search(r"\b(is not the same as|is more than|is less than|differs from)\b", text, re.I))
            detail = j == i + 1 and contrast and len(other_text.split()) >= 6 and not _same_clause(other_text, text)
            same_para = (r.get("unitId") and r.get("unitId") == other.get("unitId"))
            opposed = bool(re.search(r"\b(but|however|although|also be questioned|on the other hand)\b", other_text, re.I)
                           or re.match(r"^(?:and|but)\b", other_text, re.I))
            explains_why = bool(re.search(r"\b(because|since|save|saves|makes|helps|means|so that)\b", other_text, re.I))
            implied = (j == i + 1 and same_para and not opposed and explains_why
                       and not A.in_sentence_bridge(text) and not A.in_sentence_bridge(other_text)
                       and 3 <= len(text.split()) <= 14 and 3 <= len(other_text.split()) <= 16
                       and not other_text.endswith("?") and not _same_clause(other_text, text))
            if re.match(r"^(?:let'?s|we will|we'll)\b", other_text, re.I) and not _explains(other_text, text):
                continue
            if not detail and not implied and not _explains(other_text, text):
                continue
            if re.search(r"\bthat\b", other_text, re.I) and not _explains(other_text, text) and not implied:
                continue
            kind = A.classify_reason(other_text, text, None)
            t = kind.get("type") if kind.get("type") in RT.TYPE_NAMES else "Inspection"
            if t == "Induction" and not re.search(r"\b(four|several|each|every|clinics|cases|studies|percent|\d+)\b", other_text, re.I):
                t = "Inspection"
            support = other_text
            hit_other = A.in_sentence_bridge(other_text)
            if hit_other and hit_other.get("reason") and text.lower().rstrip(".") in other_text.lower():
                support = hit_other["reason"]
            _store_support(r, t, kind.get("keyword") or "", "implied", support, text,
                           f"{t}. The nearby sentence gives the reason.")
            if other.get("speaker") and r.get("speaker") and other.get("speaker") != r.get("speaker"):
                r["reasonSpeaker"] = other.get("speaker")
            r["reasonSid"] = other.get("sid")
            # Keep the reason sentence out of the orphan list. A sentence that is already supported stays supported.
            if other.get("status") == "orphan":
                for k in ("note", "claimKind", "type", "keyword", "label"):
                    other.pop(k, None)
                other.update({"status": "reason", "reasonOf": r["sid"]})
            break


def _list_item_text(text):
    """A bullet, a numbered item, or a short structured entry. Ordinary prose is not a list item."""
    t = (text or "").strip()
    if re.match(r"^(?:[-*•–]|\d+[.)])\s+\S", t):
        return True
    words = t.split()
    if 1 <= len(words) <= 12 and not re.search(r"[.!?]$", t):
        return True
    return False


def _link_lead_in_lists(recs):
    """A lead-in that introduces a list keeps those items with the lead-in."""
    lead = None
    for r in recs:
        text = (r.get("text") or "").strip()
        introduces = bool(re.search(r":\s*$", text))
        if introduces and r.get("status") in ("argument", "orphan", "skipped", ""):
            lead = r
            continue
        if not lead:
            continue
        if lead.get("unitId") and r.get("unitId") and lead.get("unitId") != r.get("unitId") and not _list_item_text(text):
            lead = None
            continue
        if not _list_item_text(text):
            lead = None
            continue
        if r.get("status") not in ("orphan", "argument"):
            continue
        low = (lead.get("text") or "").lower()
        if re.search(r"\breasons?\b", low):
            if lead.get("status") != "argument":
                _store_support(lead, "Deduction", "specific conclusion", "implied", text, lead.get("text") or "",
                               "Deduction. The list gives the reasons for this claim.")
            if r.get("status") == "orphan":
                for k in ("note", "claimKind"):
                    r.pop(k, None)
                r.update({"status": "reason", "reasonOf": lead["sid"]})
            continue
        if re.search(r"\b(to reach|steps to follow|we will)\b", low):
            kind = "Succession" if re.search(r"\bsteps?\b", low) else "Motivation"
            _store_support(r, kind, "sequence" if kind == "Succession" else "goal", "implied", lead.get("text") or "", text,
                           f"{kind}. This item carries out the lead-in.")
            continue
        kind = "Definition" if re.search(r"\b(acronym|means|stands for)\b", low) else "Association"
        _store_support(r, kind, "meaning" if kind == "Definition" else "part of", "implied", lead.get("text") or "", text,
                       f"{kind}. This item belongs with the lead-in.")
    return


def _link_goal_list(recs):
    """Named parts that carry out a stated goal link back to that goal."""
    goal = None
    for r in recs:
        text = (r.get("text") or "").strip()
        if r.get("status") not in ("argument", "orphan"):
            if _GOAL_CUE.search(text):
                goal = r
            continue
        if _GOAL_CUE.search(text) and r.get("status") in ("argument", "orphan"):
            goal = r
            continue
        if not goal:
            continue
        if r.get("section") and goal.get("section") and r.get("section") != goal.get("section"):
            goal = None
            continue
        item = bool(_LIST_ITEM.match(text) or re.search(r"\b(workstream|element|component)\b", text, re.I))
        if not item:
            continue
        if r.get("status") == "argument" and r.get("type") not in ("Motivation", A.UNCLASSIFIED, None, ""):
            if r.get("explicit"):
                continue
        _store_support(r, "Motivation", "goal", "implied", goal.get("text") or "", text,
                       "Motivation. This part carries out the goal stated for the list.")


def _content_words(text):
    stop = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was", "were", "be", "this", "that", "it", "as", "by", "with", "from", "because", "since"}
    return {w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if len(w) > 2 and w not in stop}

def _restates_claim(reason, claim):
    rw, cw = _content_words(reason), _content_words(claim)
    if not rw or not cw:
        return False
    shared = len(rw & cw)
    return shared / len(rw) >= 0.7 and shared / len(cw) >= 0.7

def _self_note(sentence, reason=None):
    if re.search(r"\b(will|should|propose|plan to)\b", sentence or "", re.I):
        return "No separate reason was stated for this proposal."
    claim = sentence or ""
    if " because " in claim.lower():
        claim = claim.split(" because ", 1)[0]
    if reason and (_restates_claim(reason, claim) or _restates_claim(reason, sentence)):
        return "The claim is repeated as its own reason. A separate reason is needed."
    kind = A.claim_kind(sentence or "")
    if re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|hundred|thousand)\b", sentence or "", re.I) and re.search(
            r"\b(count|number|total|launched|built|opened|sold|made|recorded)\b", sentence or "", re.I):
        return "A factual count. A source or record would support it."
    return f"{kind}. {A.ORPHAN_HELP[kind]}"


def _orphanize(r, note=None):
    kind = A.claim_kind(r["text"])
    r.pop("tieBreak", None); r.pop("tieAlt", None)
    for k in ("reasonOf", "reasonSid", "type", "keyword", "label", "bridge", "explicit", "confidence", "check", "review", "explanation", "quote"): r.pop(k, None)
    r.update({"status": "orphan", "assertion": A.trim_clause(r["text"]), "claimKind": kind, "note": note or f"{kind}. {A.ORPHAN_HELP[kind]}"})

def apply_decisions(recs, dec, references=None):
    by = {r["sid"]: r for r in recs}
    for r in recs:   # undo the display-only direct-quotation wording of the first pass
        if "firstReason" in r: r["reason"] = r.pop("firstReason")
        if "firstAssertion" in r: r["assertion"] = r.pop("firstAssertion")
        r.pop("directQuote", None)
    judgeable_before = {r["sid"] for r in recs if r["status"] in JUDGEABLE}
    problems = []
    # pass 1: clear links of everything that has a decision
    for sid, d in dec.items():
        r = by.get(sid)
        if not r: problems.append(f"sid {sid} not found"); continue
        for k in ("reasonOf", "reasonSid", "review", "check"): r.pop(k, None)
    # pass 2: apply
    for sid, d in sorted(dec.items()):
        r = by.get(sid)
        if not r: continue
        s = str(d.get("s", d.get("status", ""))).upper()[:1]
        if s == "X" or d.get("status") == "not_assertion":
            for k in ("note", "claimKind", "type", "keyword", "label", "bridge", "explicit", "confidence"): r.pop(k, None)
            r.update({"status": "skipped", "skipReason": "not an assertion (review)"})
            r.pop("tieBreak", None); r.pop("tieAlt", None)
        elif s == "O":
            if _promote_bridge(r, recs):
                continue
            named_study = _named_study(r.get("text") or "")
            if named_study:
                _store_support(r, "Citation", "reference", "implied", named_study, r.get("text") or "",
                               "Citation. The claim leans on the named study or report.")
                continue
            if re.match(r"^If\b.+\bthen\b", r.get("text") or "", re.I) and not _if_then_analogy(r.get("text") or ""):
                hit = re.split(r"\bthen\b", r.get("text") or "", maxsplit=1, flags=re.I)
                _store_support(r, "Deduction", "specific conclusion", "If ... then", hit[0].strip(), hit[-1].strip(),
                               "Deduction. The consequence follows from the stated conditions.")
                continue
            if _if_then_analogy(r.get("text") or ""):
                span = RT.analogy_span(r.get("text") or "") or (r.get("text") or "")
                _store_support(r, "Association", "analogy", "implied", span, r.get("text") or "",
                               "Association. The sentence compares one thing with another.")
                continue
            author = _named_author_subject(r.get("text") or "")
            if author:
                _store_support(r, "Citation", "reference", "implied", author, r.get("text") or "",
                               "Citation. The claim names the author as its source.")
                continue
            pointer = _internal_pointer(r.get("text") or "")
            if pointer:
                _store_support(r, "Inspection", "analysis", "implied", pointer, r.get("text") or "",
                               "Inspection. The claim points to an appendix, section, or table.")
                continue
            want = _goal_want(r.get("text") or "")
            if want:
                _store_support(r, "Motivation", "goal", "implied", want, r.get("text") or "",
                               "Motivation. The sentence states a goal or request.")
                continue
            informal = _informal_source(r.get("text") or "")
            if informal:
                _store_support(r, "Citation", "authority", "implied", informal, r.get("text") or "",
                               "Citation. The claim leans on the named person or outlet.")
                continue
            goal = _goal_phrase(r.get("text") or "")
            if goal:
                _store_support(r, "Motivation", "goal", "implied", goal, r.get("text") or "",
                               "Motivation. The sentence states the goal or purpose.")
                continue
            if _bare_absolute(r.get("text") or "", "") and re.search(r"\b(so|therefore|nothing new)\b", r.get("text") or "", re.I):
                _store_support(r, "Abduction", "belief", "implied", r.get("text") or "", r.get("text") or "",
                               "Abduction. A vague generalization is offered to defend a view already held.")
                continue
            if re.search(r"\bagrees with me\b", r.get("text") or "", re.I):
                _orphanize(r, "Agreement alone is not a separate reason.")
                continue
            if re.search(r"\breads a lot about\b", r.get("text") or "", re.I):
                source = _informal_source(r.get("text") or "") or (r.get("text") or "")
                _store_support(r, "Citation", "hearsay", "implied", source, r.get("text") or "",
                               "The claim leans on another person's reading.")
                continue
            if A.has_citation_marker(r.get("text") or "") and not re.search(r"\b(because|since)\b", r.get("text") or "", re.I):
                nums = A.citation_numbers(r.get("text") or "")
                source = first_source_phrase(r.get("text") or "") or (("[" + ", ".join(nums) + "]") if nums else (r.get("text") or ""))
                _store_support(r, "Citation", "reference", "citation",
                               source,
                               A.strip_citation_markers(r.get("text") or ""),
                               "The claim carries a citation marker.")
                continue
            fig = A.figure_pointer(r.get("text") or "")
            if fig and not A.in_sentence_bridge(r.get("text") or ""):
                _store_support(r, "Inspection", "analysis", "implied", fig, r.get("text") or "",
                               "Inspection. The claim points at a figure or a table.")
                continue
            note = (d.get("n") or "").strip()
            if not note or note == "A description by itself is not a reason.":
                note = A.description_note(r.get("text") or "") if note else None
            _orphanize(r, note)
        elif s == "R":
            of = int(d.get("of", 0))
            r.update({"status": "reason", "reasonOf": of})
            for k in ("note", "claimKind", "type", "keyword", "label"): r.pop(k, None)
        elif s == "S":
            t = d.get("t") or d.get("type") or A.UNCLASSIFIED
            if t not in RT.TYPE_NAMES: problems.append(f"sid {sid}: unknown type {t}"); t = A.UNCLASSIFIED
            sentence = r.get("text") or ""
            bridge_hit = A.in_sentence_bridge(sentence)
            # A bridge or a nearby reason is checked before a description is rejected.
            if (t == "Definition" and not bridge_hit
                    and RT.weak_definition_support(d.get("r") or "", d.get("w") or "", d.get("a") or sentence)):
                _orphanize(r, A.description_note(sentence or d.get("a") or ""))
                continue
            named = RT.name_suggests_phrase(sentence) or RT.name_suggests_phrase(d.get("a") or "") or RT.name_suggests_phrase(d.get("r") or "")
            analogy = RT.analogy_span(sentence) or RT.analogy_span(d.get("a") or "")
            inspired = re.search(r"\binspired by\b", sentence, re.I)
            if inspired and not re.search(r"\b(because|since)\b", sentence, re.I):
                goalish = re.search(r"\b(propose|goal|purpose|in order to|so that|to keep)\b", sentence, re.I)
                t = "Motivation" if goalish else "Induction"
                span = re.search(r"\binspired by\b[^.,]{0,80}", sentence, re.I)
                claim = sentence.split(",", 1)[1].strip() if "," in sentence else sentence
                d = dict(d, r=(span.group(0) if span else sentence), a=claim, k=("goal" if t == "Motivation" else "pattern"))
                analogy = ""
            elif analogy:
                t = "Association"
                d = dict(d, r=analogy, k="analogy")
                at = sentence.lower().find(analogy[:12].lower())
                if at > 0:
                    claim_before = sentence[:at].strip(" ,;:.")
                    # "It's" is not a readable claim. Keep the full sentence in that case.
                    if len(claim_before.split()) >= 3:
                        d = dict(d, a=claim_before)
                    else:
                        d = dict(d, a=sentence.rstrip())
                elif re.match(r"^(?:like|inspired by)\b", sentence, re.I) and "," in sentence:
                    d = dict(d, a=sentence.split(",", 1)[1].strip())
            elif named:
                t = "Definition"
                d = dict(d, r=named, k="meaning")
            elif bridge_hit and len((bridge_hit.get("reason") or "").split()) >= 2 and re.search(
                    r"\b(because|since|so that|making it|makes it|which offers|which means|allowing|enabling)\b", bridge_hit["bridge"], re.I):
                d = dict(d, r=bridge_hit["reason"], b=bridge_hit["bridge"])
            elif (not re.search(r"\b(because|since)\b", sentence, re.I)
                    and (RT.bare_reference_marker(d.get("r") or "") or RT.bare_reference_marker(d.get("b") or "")
                    or A.has_citation_marker(sentence)
                    or re.search(r"\[\d+|(\([A-Z][A-Za-z.'\-]+,?\s+\d{4})", sentence))):
                t = "Citation"
                source = ""
                m = re.search(r"\(([A-Z][A-Za-z.'\-]+(?:,\s*|\s+)\d{4}[a-z]?)\)", sentence)
                if m:
                    source = m.group(1)
                nums = A.citation_numbers(sentence)
                d = dict(d, r=source or first_source_phrase(sentence) or (d.get("r") or sentence), b="citation",
                         a=A.strip_citation_markers(d.get("a") or sentence))
            else:
                fig = A.figure_pointer(sentence)
                if fig:
                    t = "Inspection"
                    d = dict(d, r=fig, k="analysis", b="implied")
            rs = [int(x) for x in (d.get("rs") or [])] if isinstance(d.get("rs"), list) else ([int(d["rs"])] if d.get("rs") else [])
            br = d.get("b")
            if not br:
                hit = A.detect_bridge(r["text"])
                br = hit["asWritten"] if hit else "implied"
            explicit = br.lower() not in ("implied", "citation")
            reason = d.get("r") or (" ".join(by[x]["text"] for x in rs if x in by) if rs else r.get("reason")) or r["text"]
            assertion = d.get("a") or (r.get("assertion") if r["status"] == "argument" and not r.get("claimKind") else None) or r["text"]
            # Split an explicit bridge into claim Y and reason X before the self-support check.
            if bridge_hit and len((bridge_hit.get("reason") or "").split()) >= 2 and len((bridge_hit.get("claim") or "").split()) >= 2:
                if (not d.get("a")) or _same_clause(assertion, sentence) or re.search(
                        r"(?<!\w)" + re.escape(bridge_hit["bridge"]) + r"(?!\w)", assertion or "", re.I):
                    assertion = bridge_hit["claim"]
                if (not d.get("r")) or _same_clause(reason, sentence) or (
                        bridge_hit["reason"] and bridge_hit["reason"].rstrip(".") in (reason or "")):
                    reason = bridge_hit["reason"]
            elif explicit and not d.get("a"):
                # the ASSERTION holds only the claim: when the bridge word is still inside it, split it out
                m = re.search(r"(?<!\w)" + re.escape(br) + r"(?!\w)", r["text"], re.I)
                if m and re.search(r"(?<!\w)" + re.escape(br) + r"(?!\w)", assertion, re.I):
                    ca, cr = A.split_on_bridge(r["text"], {"bridge": br.lower(), "index": m.start(), "end": m.end()})
                    if ca and cr and ca != cr:
                        assertion = ca
                        if not d.get("r") and not rs: reason = cr
            resolved = resolve_placeholder(reason, recs, r)
            if placeholder_reason(reason) and not resolved:
                _orphanize(r, "The reason was only a pointer, not the words that support the claim.")
                continue
            if resolved:
                reason = resolved
            because_wins = bool(bridge_hit and re.search(r"\b(because|since)\b", bridge_hit["bridge"], re.I))
            if because_wins and t == "Citation":
                t = "Deduction"
                reason = bridge_hit.get("reason") or reason
                d = dict(d, w="Deduction. The because clause is the reason.")
            if (not because_wins) and (t == "Citation" or A.has_citation_marker(sentence) or RT.bare_reference_marker(reason or "") or re.fullmatch(r"\d+", (reason or "").strip()) or re.fullmatch(r"reported in cited work\s+[\d,\s\-–]+", (reason or "").strip(), re.I)):
                lookup = reason
                nums = A.citation_numbers(sentence) or A.citation_numbers(reason or "")
                if nums and (not lookup or RT.bare_reference_marker(lookup) or re.search(r"cited work", lookup or "", re.I)):
                    lookup = "[" + ",".join(nums) + "]"
                named_src = named_citation(lookup, sentence, references)
                if named_src and not RT.bare_reference_marker(named_src) and not re.fullmatch(r"\d+", named_src.strip()):
                    reason = named_src
                    if not analogy and not because_wins:
                        t = "Citation"
                assertion = A.strip_citation_markers(assertion or sentence) or assertion
            # A subordinate reason clause, an analogy, or an opening comparison is not the claim repeating itself.
            subordinate = bool(bridge_hit and bridge_hit.get("reason") and not _same_clause(bridge_hit.get("reason"), bridge_hit.get("claim")))
            comparison = bool(analogy) and not _same_clause(reason, assertion or sentence)
            # An analogy keeps its comparison words inside the sentence. That is not the claim repeating itself.
            if comparison and analogy and analogy.lower() not in (reason or "").lower() and not _same_clause(reason, analogy):
                comparison = False
            if t == "Inspection" and re.search(r"\b(broad trend|one (?:lamp|case|example)|my (?:street|town|office))\b", sentence, re.I):
                t = "Abduction"
                reason = reason if reason and not _same_clause(reason, sentence) else "one local observation"
                d = dict(d, w="Abduction. One local observation is used to dismiss a broader trend.")
            named_study = _named_study(sentence)
            if named_study:
                t = "Citation"
                reason = named_study
                d = dict(d, w="Citation. The claim leans on the named study or report.")
            if _if_then_analogy(sentence):
                t = "Association"
                span = RT.analogy_span(sentence)
                reason = span if span and not _same_clause(span, sentence) else (RT.analogy_span(sentence) or sentence)
                d = dict(d, w="Association. The sentence compares one thing with another.")
            elif re.match(r"^If\b", sentence, re.I) and t not in ("Citation",) and (
                    re.search(r"\bthen\b", sentence, re.I) or re.search(r",\s*we can\b", sentence, re.I)):
                t = "Deduction"
                if re.search(r"\band then\b", sentence, re.I) and "," in sentence:
                    left, right = sentence.split(",", 1)
                    reason, assertion = left.strip(), right.strip()
                else:
                    parts = re.split(r"\bthen\b", sentence, maxsplit=1, flags=re.I)
                    reason, assertion = parts[0].strip(), parts[-1].strip()
                d = dict(d, b="If ... then", w="Deduction. The consequence follows from the stated conditions.")
            author = _named_author_subject(sentence)
            if author and t != "Citation":
                t = "Citation"
                reason = author
                d = dict(d, w="Citation. The claim names the author as its source.")
            pointer = _internal_pointer(sentence)
            if pointer:
                t = "Inspection"
                reason = pointer
                d = dict(d, w="Inspection. The claim points to an appendix, section, or table.")
            want = _goal_want(sentence)
            if want:
                t = "Motivation"
                reason = want
                d = dict(d, w="Motivation. The sentence states a goal or request.")
            informal = _informal_source(sentence)
            if informal:
                t = "Citation"
                reason = informal
                assertion = claim_without_source(sentence, informal)
                d = dict(d, w="The claim leans on the named person or outlet.")
            goal = _goal_phrase(sentence)
            if goal and not re.search(r"\b(because|since)\b", sentence, re.I):
                t = "Motivation"
                reason = goal
                d = dict(d, w="Motivation. The sentence states the goal or purpose.")
            built = _built_in_reason(sentence)
            if built and (_same_clause(reason, sentence) or _same_clause(reason, assertion) or not reason):
                reason = built["reason"]
                assertion = built["claim"]
                t = built["type"]
            repeats_self = _same_clause(reason, assertion) or _same_clause(reason, sentence) or _repeats_opening(reason, assertion or sentence)
            vague_defense = _bare_absolute(sentence, reason) and re.search(r"\b(so|therefore|nothing new)\b", sentence, re.I)
            inspired_reason = bool(re.search(r"\binspired by\b", reason or "", re.I)) and not _same_clause(reason, sentence)
            local_trend = t == "Abduction" and re.search(r"\b(broad trend|one (?:lamp|case|example)|my (?:street|town|office))\b", sentence, re.I)
            citation_inside = t == "Citation" and bool(reason) and (
                reason.lower() in sentence.lower()
                or all(w.lower() in sentence.lower() for w in re.findall(r"[A-Za-z]{3,}", reason)[:2]))
            if repeats_self and not subordinate and not bool(analogy) and not vague_defense and not inspired_reason and not informal and not goal and not named_study and not local_trend and not want and not citation_inside and not re.match(r"^If\b", sentence, re.I):
                _orphanize(r, _self_note(r.get("text") or "", reason))
                continue
            local_trend = t == "Abduction" and re.search(r"\b(broad trend|one (?:lamp|case|example)|my (?:street|town|office))\b", sentence, re.I)
            if _if_then_analogy(sentence) or RT.analogy_span(sentence):
                span = RT.analogy_span(sentence)
                if span and len(span.split()) < len(sentence.split()):
                    reason = span
                    analogy = span
            if _repeats_opening(reason, assertion or sentence) and not analogy and not vague_defense and not informal and not goal and not local_trend and not want and not citation_inside and t != "Citation" and not _if_then_analogy(sentence):
                _orphanize(r, "The reason only repeats the opening of the claim. A separate reason is needed.")
                continue
            if t in ("Induction", "Inspection") and _bare_absolute(sentence, reason):
                if re.search(r"\b(because|since|therefore|so|defend\w*|already holds|proves?|nothing new)\b", f"{sentence} {d.get('w') or ''}", re.I):
                    t = "Abduction"
                    d = dict(d, w="Abduction. A vague generalization is offered to defend a view already held.")
                elif t == "Induction":
                    _orphanize(r, "A bare always or never, with no instances or data, is not Induction.")
                    continue
                else:
                    _orphanize(r, "A vague generalization with no observations or data is not Inspection.")
                    continue
            if t == "Definition" and re.match(r"^(?:why|how|what)\b", (reason or "").strip(), re.I) and len((reason or "").split()) <= 8:
                _orphanize(r, "A section heading is not a reason for the claim that follows.")
                continue
            if re.search(r"\b(agrees with|reads a lot|everyone knows)\b", sentence, re.I) and t not in RT.TYPE_NAMES:
                t = "Citation"
            if t == "Inspection" and re.search(r"\b(broad trend|in general|overall trend|my (?:street|town|office)|one (?:lamp|case|example))\b", sentence, re.I):
                t = "Abduction"
                d = dict(d, w="Abduction. One local observation is used to dismiss a broader trend.")
            if t == "Inspection" and re.search(r"\b(report|according to|named source|the study)\b", f"{sentence} {reason}", re.I):
                t = "Citation"
                d = dict(d, w="Citation. The support is a named report or source.")
            if t not in RT.TYPE_NAMES or t == A.UNCLASSIFIED:
                kind = A.classify_reason(reason, assertion or sentence, br)
                t = kind.get("type") if kind.get("type") in RT.TYPE_NAMES else (
                    "Deduction" if re.search(r"\b(because|since|therefore)\b", sentence, re.I) else "Inspection")
                d = dict(d, w=f"{t}. The reason is the support given for this claim.")
            if re.fullmatch(r"as well\.?", (assertion or "").strip(), re.I):
                assertion = sentence
            why_now = d.get("w") or ""
            if re.fullmatch(r"(?:the reason follows\b.*|judged as \w+.*)", why_now.strip(), re.I) or not why_now.strip():
                d = dict(d, w=f"{t}. The reason is the support given for this claim.")
            if t == "Definition" and (d.get("b") or "implied") in ("", "implied") and not bridge_hit:
                prev = _prev_sentence(recs, r)
                if prev and _same_clause(reason, prev.get("text")) and not _nearby_explains(sentence, prev.get("text")):
                    _orphanize(r, "The sentence before does not explain why this claim holds.")
                    continue
            why = d.get("w") or f"Judged as {t} from the type description."
            if t == "Association" and re.search(r"direct observation|figure|table", why, re.I):
                t = "Inspection"
            elif t == "Association" and re.search(r"next step|previous step|procedure", why, re.I):
                t = "Succession"
            _store_support(r, t, d.get("k", ""), br, reason, assertion, why)
            r["explicit"] = explicit
            r["quote"] = " ".join([r["text"]] + [by[x]["text"] for x in rs if x in by])
            # tie-broken by the speaker reasoning profile (John, Nov 30, 2026): "tb": true, "alt": "<other plausible type>"
            if d.get("tb"):
                r["tieBreak"] = True; r["tieAlt"] = d.get("alt") or ""
            else:
                r.pop("tieBreak", None); r.pop("tieAlt", None)
            for k in ("claimKind", "note"): r.pop(k, None)
            if rs: r["reasonSid"] = rs[0]
            for x in rs:
                if x in by and x not in dec:
                    by[x].update({"status": "reason", "reasonOf": sid})
                    for k in ("note", "claimKind", "type", "keyword", "label"): by[x].pop(k, None)
                elif x in dec and str(dec[x].get("s", "")).upper()[:1] in ("S", "O"):
                    pass   # the reason sentence is also judged as its own claim; keep both
        else:
            problems.append(f"sid {sid}: unknown decision {d}")
    # A sentence judged as the reason for a claim is not a second orphan when that claim stays unsupported.
    # Counting it again made the report higher than first-pass orphans minus the ones the second look rescued.
    for r in recs:
        if r["status"] == "reason":
            p = by.get(r.get("reasonOf"))
            if p and p["status"] == "argument":
                continue
            for k in ("note", "claimKind", "type", "keyword", "label", "reasonOf"):
                r.pop(k, None)
            r.update({"status": "skipped", "skipReason": "reason for an unsupported claim"})
    for i, r in enumerate(recs):
        if not _RESTATE.match((r.get("text") or "").strip()):
            continue
        prev = None
        for row in reversed(recs[:i]):
            if (row.get("text") or "").strip():
                prev = row
                break
        if not prev or prev.get("status") != "argument":
            continue
        kind = prev.get("type") if prev.get("type") in RT.TYPE_NAMES else "Deduction"
        _store_support(r, kind, prev.get("keyword") or "", "in other words",
                       prev.get("reason") or prev.get("text") or "", r.get("text") or "",
                       f"{kind}. Restates the claim just before it.")
    _recover_succession(recs)
    _link_mechanism_steps(recs)
    _link_sequence_lead_in(recs)
    _link_goal_list(recs)
    _pair_neighbors(recs)
    _link_lead_in_lists(recs)
    supported_text = set()
    seen_supported = set()
    for r in recs:
        if r.get("status") == "argument":
            key = _norm_sentence(r.get("text"))
            near = any(key and prev and (key in prev or prev in key) and min(len(key), len(prev)) >= 24 for prev in seen_supported)
            if key and (key in seen_supported or near):
                for k in ("note", "claimKind", "type", "keyword", "label", "reason", "assertion", "bridge", "explanation"):
                    r.pop(k, None)
                r.update({"status": "skipped", "skipReason": "already supported"})
                continue
            if key:
                seen_supported.add(key)
            supported_text.add(key)
            supported_text.add(_norm_sentence(r.get("assertion")))
    supported_text.discard("")
    for r in recs:
        if r.get("status") != "orphan":
            continue
        reason_texts = {_norm_sentence(a.get("reason")) for a in recs if a.get("status") == "argument"}
        if (_norm_sentence(r.get("text")) in supported_text or _norm_sentence(r.get("assertion")) in supported_text
                or _norm_sentence(r.get("text")) in reason_texts):
            for k in ("note", "claimKind", "type", "keyword", "label"):
                r.pop(k, None)
            r.update({"status": "skipped", "skipReason": "already supported"})
    args = [r for r in recs if r.get("status") == "argument"]
    for i, a in enumerate(args):
        for b in args[i + 1:i + 3]:
            if a.get("type") == "Succession" or b.get("type") == "Succession":
                continue
            if _same_clause(a.get("reason"), b.get("text")) and _same_clause(b.get("reason"), a.get("text")):
                _orphanize(a, "These two sentences only point at each other.")
                _orphanize(b, "These two sentences only point at each other.")
    for r in recs:
        if r.get("status") == "argument" and (r.get("type") not in RT.TYPE_NAMES or r.get("type") == A.UNCLASSIFIED
                                              or "words after" in (r.get("explanation") or "").lower()):
            kind = A.classify_reason(r.get("reason") or "", r.get("assertion") or r.get("text") or "", r.get("bridge"))
            t = kind.get("type") if kind.get("type") in RT.TYPE_NAMES else (
                "Deduction" if re.search(r"\b(because|since|therefore)\b", r.get("text") or "", re.I) else "Inspection")
            r["type"] = t
            r["label"] = t
            if "words after" in (r.get("explanation") or "").lower() or not (r.get("explanation") or "").strip():
                r["explanation"] = f"{t}. The reason is the support given for this claim."
    for r in recs:
        if r.get("status") != "argument":
            continue
        bridge = r.get("bridge") or ""
        if r.get("type") == "Citation" or A.CITE_RE.search(bridge) or re.search(r"\bet al\.|\((?:19|20)\d{2}\)", bridge):
            r["bridge"] = "implied"
            r["explicit"] = False
        if placeholder_reason(r.get("reason") or ""):
            filled = resolve_placeholder(r.get("reason") or "", recs, r)
            if filled and not placeholder_reason(filled):
                r["reason"] = filled
            elif (r.get("text") or "").strip():
                r["reason"] = r.get("assertion") or r.get("text")
        if r.get("type") == "Citation" or re.search(r"cited work", r.get("reason") or "", re.I):
            named = named_citation(r.get("reason") or "", r.get("text") or "", references)
            if named and "cited work" not in named.lower():
                r["reason"] = named
            elif re.search(r"cited work", r.get("reason") or "", re.I):
                ay = _author_year(r.get("text") or "")
                nums = A.citation_numbers(r.get("text") or "") or re.findall(r"\d+", r.get("reason") or "")
                r["reason"] = ay or (("[" + ", ".join(nums) + "]") if nums else "a named source")
        if A.has_citation_marker(r.get("assertion") or ""):
            r["assertion"] = A.strip_citation_markers(r.get("assertion") or "")
        _repair_reason(r, recs)
    _limit_reason_reuse(recs)
    _break_circles(recs)
    enforce_after_judging(recs)
    missing = sorted(x for x in judgeable_before if x not in dec)
    for x in missing: by[x]["unreviewed"] = True
    return {"decided": len([s for s in dec if s in by]), "judgeable": len(judgeable_before), "missing": missing, "problems": problems}


def _repair_reason(r, recs):
    """Keep the reason whole, separate from the claim, and never a demo line or a heading."""
    import prefilter as PF
    sentence = r.get("text") or ""
    reason = r.get("reason") or ""
    if PF.prefilter_reason(reason) == "demo narration" or re.match(r"^\d+(?:\.\d+)+\s+[A-Z]", reason or ""):
        _orphanize(r, "A demo step or a section heading is not a reason.")
        return
    hit = A.in_sentence_bridge(sentence)
    if hit and hit.get("reason") and (reason.rstrip(".") in sentence and (r.get("assertion") or "")[:20] in reason):
        r["reason"] = hit["reason"]
        r["assertion"] = hit["claim"]
        reason = r["reason"]
    if re.match(r"^If\b", sentence, re.I):
        if re.search(r"\band then\b", sentence, re.I) and "," in sentence:
            r["reason"] = sentence.split(",", 1)[0].strip()
            r["assertion"] = sentence.split(",", 1)[1].strip()
        elif re.search(r"\bthen\b", sentence, re.I) and not _if_then_analogy(sentence):
            parts = re.split(r"\bthen\b", sentence, maxsplit=1, flags=re.I)
            r["reason"], r["assertion"] = parts[0].strip(), parts[-1].strip()
    # Finish a reason that was cut in the middle of a word, including words with an apostrophe.
    r["reason"] = _finish_cut_word(r.get("reason") or "", sentence)
    if r.get("type") == "Citation":
        source = _informal_source(sentence) or first_source_phrase(sentence)
        if source:
            r["reason"] = source
            r["assertion"] = claim_without_source(sentence, source) if _informal_source(sentence) else (A.strip_citation_markers(sentence) or sentence)
    reason_now = (r.get("reason") or "").strip()
    if (reason_now and reason_now.lower().rstrip(".") != sentence.lower().rstrip(".")
            and reason_now.lower() in sentence.lower() and len(reason_now.split()) < len(sentence.split())):
        pass
    elif _same_clause(r.get("reason"), sentence) and r.get("type") != "Citation":
        built = _built_in_reason(sentence)
        span = RT.analogy_span(sentence) or _goal_want(sentence) or _goal_phrase(sentence) or _named_author_subject(sentence) or _informal_source(sentence)
        if built:
            r["reason"] = built["reason"]
            r["assertion"] = built["claim"]
            r["type"] = built["type"]
            r["label"] = built["type"]
        elif span and span.strip().lower() != sentence.strip().lower() and len(span.split()) < len(sentence.split()):
            r["reason"] = span
            if r.get("type") == "Association" or RT.analogy_span(sentence):
                r["type"] = r.get("type") or "Association"
        elif re.search(r"\b(percent|clinics|saw|reported)\b", sentence, re.I) and r.get("type") not in ("Induction", "Inspection"):
            _orphanize(r, "Data reported with no stated reason.")
            return
        else:
            _orphanize(r, _self_note(sentence, r.get("reason") or ""))
            return
    frame_claim = claim_without_source(sentence, "")
    if (r.get("type") == "Citation" and frame_claim != sentence and len(frame_claim.split()) >= 3
            and not _explicit_reason_bridge(sentence)
            and not re.search(r"\b(?:I|we)\s+(?:saw|noticed|observed|watched|heard)\b", sentence, re.I)):
        at = sentence.lower().find(frame_claim.lower())
        r["assertion"] = frame_claim
        r["reason"] = sentence[:at].strip(" .,") if at > 0 else (r.get("reason") or sentence)
    reason = r.get("reason") or ""
    assertion = r.get("assertion") or ""
    if (r.get("reasonSid") in (None, r.get("sid")) and assertion
            and assertion.lower().rstrip(".") in reason.lower() and len(assertion.split()) >= 4):
        built = _built_in_reason(sentence)
        if built and not _same_clause(built["reason"], assertion):
            r["reason"] = built["reason"]
            r["assertion"] = built["claim"]
        else:
            _orphanize(r, _self_note(sentence, reason))
            return
    bridge = (r.get("bridge") or "")
    cleaned = reason
    if re.search(r"\bof$", bridge, re.I) or re.match(r"^of\b", cleaned, re.I):
        cleaned = re.sub(r"^of\s+", "", cleaned, flags=re.I)
    r["reason"] = cleaned
    if not _reason_from_source(r.get("reason") or "", recs, r):
        replacement = ""
        if r.get("reasonSid"):
            for row in recs:
                if row.get("sid") == r.get("reasonSid"):
                    replacement = row.get("text") or ""
        hit = A.in_sentence_bridge(sentence)
        if not replacement and hit:
            replacement = hit.get("reason") or ""
        if replacement and _reason_from_source(replacement, recs, r):
            r["reason"] = replacement
        else:
            named = first_source_phrase(sentence) or _informal_source(sentence)
            if named:
                r["reason"] = named
            elif r.get("type") == "Citation" and (r.get("reason") or ""):
                pass
            else:
                _orphanize(r, "The reason was not the source's own words.")
                return
    why = r.get("explanation") or ""
    if re.search(r"\b(purpose|goal)\b", why, re.I) and r.get("type") != "Motivation":
        r["type"] = "Motivation"
    elif re.search(r"\b(likeness|analogy|comparison)\b", why, re.I) and r.get("type") != "Association":
        r["type"] = "Association"
    r["keyword"] = _keyword_for(r.get("type") or "", r.get("keyword") or "", r.get("reason") or "", why)
    r["label"] = f"{r['type']} ({r['keyword']})" if r.get("keyword") else r.get("type")
    r["explanation"] = _align_why(why, r.get("type") or "")


_SCOPE_UNITS = (
    r"clinics|sites|weeks|months|years|cases|patients|trials|samples|studies|shops|teams|"
    r"schools|offices|stores|plants|wards|visits|sessions|quarters|desks|factories|"
    r"mondays|tuesdays|wednesdays|thursdays|fridays|saturdays|sundays|"
    r"days|hours|seasons|semesters|shifts|runs|batches"
)
_SCOPE_CLAIM = re.compile(
    r"\b(every|all|averaged|average|percent|%|saw|fewer|more|dropouts|errors|readable|fell|rose|stayed)\b",
    re.I,
)


def _vague_source(text):
    return bool(re.search(
        r"\b(some scientist|some expert|some doctor|someone said|people say|they say|a guy on tv|unnamed)\b",
        text or "", re.I))


def _explicit_reason_bridge(sentence):
    """True when the sentence already states its own because/since/so-style reason."""
    return bool(A.in_sentence_bridge(sentence or ""))


def data_scope_split(sentence):
    """Split an opening data-scope phrase from an observational claim. None when it is only a time or place."""
    text = sentence or ""
    if _explicit_reason_bridge(text):
        return None
    data = re.search(r"^((?:Across|Looking across|Over)\s+[^,]{0,80})\s*,\s*(.+)$", text, re.I)
    if not data or len(data.group(2).split()) < 3:
        return None
    lead = data.group(1)
    counted = re.search(r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|all|several|many|last)\b", lead, re.I)
    units = re.search(r"\b(?:" + _SCOPE_UNITS + r")\b", lead, re.I)
    if not units or not (counted or re.search(r"\b(?:" + _SCOPE_UNITS + r")\b", lead, re.I)):
        return None
    if not _SCOPE_CLAIM.search(data.group(2)):
        return None
    kind = "Induction" if re.search(r"\b(every|all)\b", text, re.I) else "Inspection"
    return {"reason": lead.strip(" ,"), "claim": data.group(2).strip(" ."), "type": kind}


def _built_in_reason(sentence):
    text = sentence or ""
    data = data_scope_split(text)
    if data:
        return data
    fact = re.search(r"\b((?:when|because)\s+(?:our |the )?real bottleneck is [^.]{3,60})", text, re.I)
    if fact:
        return {"reason": fact.group(1).strip(), "claim": text, "type": "Inspection"}
    m = re.search(r"\b(game theory|prior work)\b", text, re.I)
    if m:
        return {"reason": m.group(1), "claim": text, "type": "Citation"}
    m = re.search(r"\b(for [\w\s]{8,60}who [^.]{4,40})", text, re.I)
    if m and re.search(r"\b(goal|available|so that)\b", text, re.I):
        return {"reason": m.group(1).strip(), "claim": text, "type": "Motivation"}
    m = re.search(r"\b((?:looking across|every \w+ that)[^.]{0,80})", text, re.I)
    if m and re.search(r"\b(every|all four|clinics)\b", text, re.I):
        return {"reason": m.group(1).strip(), "claim": text, "type": "Induction"}
    m = re.search(r"\b(so (?:we|I) can [^.]{4,40})", text, re.I)
    if m:
        return {"reason": m.group(1).strip(), "claim": text.split(" so ")[0], "type": "Motivation"}
    m = re.search(r"^(.+?),\s*so\s+(.+)$", text, re.I)
    if m and len(m.group(1).split()) >= 3 and len(m.group(2).split()) >= 3:
        kind = "Abduction" if re.search(r"\b(always|nothing new|history)\b", text, re.I) else "Deduction"
        return {"reason": m.group(1).strip(), "claim": m.group(2).strip(" ."), "type": kind}
    m = re.search(r"\bso\b(.+)$", text, re.I)
    if m and re.match(r"^First,", text):
        before = text.split(",", 1)[-1]
        bits = re.split(r"\bso\b", before, maxsplit=1, flags=re.I)
        if len(bits) == 2:
            return {"reason": bits[0].strip(" ,"), "claim": bits[1].strip(" ."), "type": "Deduction"}
    span = RT.analogy_span(text)
    if span and not _same_clause(span, text):
        claim = text.replace(span, "").strip(" ,.")
        if len(claim.split()) >= 3:
            return {"reason": span, "claim": claim, "type": "Association"}
    return None


def _reason_from_source(reason, recs, r):
    raw = (reason or "").strip()
    if not raw:
        return False
    if re.search(r"\b(p\.\s*\d+|¶\s*\d+|\d{1,2}:\d{2})\b", raw):
        return True
    blob = " ".join((row.get("text") or "") for row in recs).lower()
    words = re.findall(r"[a-z0-9']+", raw.lower())
    if not words:
        return False
    hit = sum(1 for w in words if len(w) < 3 or w in blob)
    return hit >= max(1, int(0.7 * len(words)))


def _break_circles(recs):
    by = {r["sid"]: r for r in recs}
    for r in recs:
        if r.get("status") != "argument" or not r.get("reasonSid"):
            continue
        other = by.get(r.get("reasonSid"))
        if other and other.get("status") == "argument" and other.get("reasonSid") == r["sid"]:
            if reason_in_words(r.get("reason") or "", r.get("text") or "") and reason_in_words(other.get("reason") or "", other.get("text") or ""):
                r.pop("reasonSid", None)
                other.pop("reasonSid", None)
                continue
            _orphanize(other, "Two claims cannot support each other.")


def _finish_cut_word(reason, sentence):
    """Restore a reason word that was cut before the end of the source word."""
    parts = (reason or "").split()
    if not parts:
        return reason or ""
    last = re.sub(r"[^\w']+$", "", parts[-1])
    tokens = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", sentence or "")
    whole = {t.lower() for t in tokens}
    if not last or last.lower() in whole:
        return reason
    for tok in tokens:
        if tok.lower().startswith(last.lower()) and len(tok) > len(last):
            parts[-1] = parts[-1].replace(last, tok, 1)
            return " ".join(parts)
    return reason


def _limit_reason_reuse(recs):
    """One reason sentence may support at most one claim, unless it is a goal followed by its parts."""
    used = {}
    for r in recs:
        if r.get("status") != "argument":
            continue
        key = re.sub(r"\s+", " ", (r.get("reason") or "").strip().lower()).strip(" .,;:!?")
        if not key or len(key.split()) < 3:
            continue
        used[key] = used.get(key, 0) + 1
        goal_list = bool(re.search(r"\b(goal|purpose|designed to|include|includes|so that|in order to)\b", key))
        if used[key] > 1 and not goal_list:
            built = _built_in_reason(r.get("text") or "")
            if built and not _same_clause(built["reason"], r.get("assertion") or r.get("text")):
                r["reason"] = built["reason"]
                r["assertion"] = built["claim"]
                r["type"] = built["type"]
            else:
                kind = A.claim_kind(r.get("text") or "")
                _orphanize(r, f"{kind}. {A.ORPHAN_HELP[kind]} The nearby sentence supports a different claim, so this one is left without its own reason.")


_NORM_REASON_CACHE = {}


def _norm_reason(text):
    raw = text or ""
    cached = _NORM_REASON_CACHE.get(raw)
    if cached is not None:
        return cached
    t = raw.lower().replace("’", "'").replace("“", '"').replace("”", '"')
    out = re.sub(r"\s+", " ", t).strip(" .,;:\"'")
    if len(_NORM_REASON_CACHE) > 8000:
        _NORM_REASON_CACHE.clear()
    _NORM_REASON_CACHE[raw] = out
    return out


def reason_grounded(reason, rec, recs):
    """True when the reason shares real words with this sentence or its paired neighbor."""
    raw = _norm_reason(reason)
    if not raw:
        return False
    if re.search(r"sentence before|previous sentence|supporting words are in the source", raw):
        return False
    why = _norm_reason(rec.get("explanation") or "")
    if why and raw == why:
        return False
    if re.search(r"\b(static likeness|states instructional|states purpose|analogy to|implied model|compares to|past failed)\b", raw):
        return False
    if re.search(r"the reason uses words linked to", raw):
        return False
    blobs = [rec.get("text") or ""]
    sid = rec.get("reasonSid")
    reason_norm = _norm_reason(reason)
    for row in recs:
        if row.get("sid") == rec.get("sid"):
            continue
        other = row.get("text") or ""
        if sid and row.get("sid") == sid:
            blobs.append(other)
            continue
        other_norm = _norm_reason(other)
        if reason_norm and (reason_norm in other_norm or other_norm in reason_norm) and _token_overlap(reason, other) >= 0.7:
            blobs.append(other)
            if not rec.get("reasonSid"):
                rec["reasonSid"] = row.get("sid")
    source = " ".join(blobs)
    if reason_in_words(reason, source):
        return True
    if rec.get("type") == "Citation" and re.search(r"\d{4}|\[\s*\d|\bCITATION\b", reason or ""):
        return True
    return False


_WORD_RE = re.compile(r"[a-z0-9']+")
_TOKEN_CACHE = {}


def _tokens(text):
    raw = text or ""
    cached = _TOKEN_CACHE.get(raw)
    if cached is not None:
        return cached
    words = _WORD_RE.findall(_norm_span(raw))
    if len(_TOKEN_CACHE) > 8000:
        _TOKEN_CACHE.clear()
    _TOKEN_CACHE[raw] = words
    return words


def reason_in_words(reason, source):
    """True when the reason words appear in the source, ignoring spacing and quotes."""
    raw, blob = _norm_reason(reason), _norm_reason(source)
    if not raw or not blob:
        return False
    if raw in blob:
        return True
    words = [w for w in _WORD_RE.findall(raw) if len(w) > 2]
    if not words:
        return False
    return sum(1 for w in words if w in blob) >= max(1, int(0.75 * len(words)))


_NORM_SPAN_CACHE = {}


def _norm_span(text):
    raw = text or ""
    cached = _NORM_SPAN_CACHE.get(raw)
    if cached is not None:
        return cached
    out = re.sub(r"\s+", " ", raw.lower()).strip(" .,;:\"'")
    if len(_NORM_SPAN_CACHE) > 8000:
        _NORM_SPAN_CACHE.clear()
    _NORM_SPAN_CACHE[raw] = out
    return out


def _token_overlap(a, b):
    aw = [w for w in _tokens(a) if len(w) > 2]
    bw = set(_tokens(b))
    if not aw:
        return 0.0
    return sum(1 for w in aw if w in bw) / len(aw)


def _reason_appears(reason, sentence):
    """True when the reason itself is in the sentence, not just a short shared phrase."""
    rn, sn = _norm_span(reason), _norm_span(sentence)
    if not rn or not sn:
        return False
    if rn in sn:
        return True
    words = rn.split()
    return len(words) >= 4 and " ".join(words[:5]) in sn


def bridge_arrow(rec, recs):
    """Down when the assertion came before the reason, up when the reason came first."""
    sentence = rec.get("text") or ""
    sid = rec.get("reasonSid")
    if sid and rec.get("sid") and sid != rec.get("sid") and not _reason_appears(rec.get("reason") or "", sentence):
        return "↑" if sid < rec.get("sid") else "↓"
    assertion = (rec.get("assertion") or sentence).strip()
    reason = (rec.get("reason") or "").strip()
    low = _norm_span(sentence)

    def _pos(bit, blob):
        bit = _norm_span(bit)
        if not bit or not blob:
            return -1
        return blob.find(bit[:48] if len(bit) > 48 else bit)

    if _reason_appears(reason, sentence) or _reason_appears(assertion, sentence):
        ai, ri = _pos(assertion, low), _pos(reason, low)
        claim_only = assertion
        if reason and _norm_span(reason) and _norm_span(reason) in _norm_span(assertion):
            claim_only = re.sub(re.escape(reason), " ", assertion, count=1, flags=re.I).strip(" ,;:.")
            if claim_only:
                ai = _pos(claim_only, low)
        if ai >= 0 and ri >= 0 and ai != ri:
            return "↑" if ri < ai else "↓"
        # Positions decide the arrow even when the stored claim was trimmed.
        if reason and sentence:
            ri2 = low.find(_norm_span(reason)[:32])
            ai2 = low.find(_norm_span(assertion)[:32])
            if ri2 >= 0 and ai2 >= 0 and ri2 != ai2:
                return "↑" if ri2 < ai2 else "↓"
        if re.match(r"^(?:now,\s+)?(?:given that|since|because|as|now that|considering that|seeing that|in light of|just like|unlike|looking across|across)\b", sentence, re.I):
            return "↑"
    if reason and recs:
        earlier = later = None
        own = _reason_appears(reason, sentence)
        for row in recs:
            if row.get("sid") == rec.get("sid"):
                continue
            other = row.get("text") or ""
            neighbor = _reason_appears(reason, other) or (
                _token_overlap(reason, other) >= 0.7 and not own
            )
            if not neighbor:
                continue
            if own and _token_overlap(reason, sentence) >= _token_overlap(reason, other):
                continue
            if row.get("sid", 0) < rec.get("sid", 0):
                earlier = row.get("sid")
            elif later is None:
                later = row.get("sid")
        if earlier and not own:
            rec["reasonSid"] = earlier
            return "↑"
        if later and not own:
            rec["reasonSid"] = later
            return "↓"
    if re.match(r"^(?:now,\s+)?(?:given that|since|because|as|now that|considering that|seeing that|in light of|just like|unlike|looking across|across|when|whenever|once)\b", sentence, re.I):
        return "↑"
    return "↓"


def _non_reason(text):
    t = (text or "").strip()
    if not t:
        return True
    if t.endswith("?"):
        return True
    if re.match(r"^(?:let'?s understand|here (?:is|are) the)\b", t, re.I):
        return True
    import prefilter as PF
    if PF.prefilter_reason(t) in ("demo narration", "sequence lead-in", "list lead-in"):
        return True
    words = re.findall(r"[A-Za-z0-9']+", t)
    if len(words) <= 2 and not re.search(r"\d", t) and not re.search(
            r"\b(is|are|was|were|because|said|table|figure)\b", t, re.I):
        return True
    return False


def _check_run_stop():
    """Stop the free pass when the page's Stop button was pressed."""
    try:
        import ai_judge as AJ
    except Exception:
        return
    if AJ._stopped():
        raise AJ.JudgeError("The run was stopped.")


def _own_affirmed_reason(sentence):
    """The sentence's own affirmed reason, if it states one."""
    contrast = A.contrast_reason(sentence)
    if contrast:
        return contrast
    lead = A.leading_when_reason(sentence)
    if lead:
        return lead
    verb = A.verb_object_reason(sentence)
    if verb:
        return verb
    hit = A.in_sentence_bridge(sentence)
    if hit and len((hit.get("reason") or "").split()) >= 2 and len((hit.get("claim") or "").split()) >= 2:
        return hit
    br = A.detect_bridge(sentence)
    if br and br["bridge"] in ("requires that", "demands that", "obliges", "compels", "leads to"):
        claim, reason = A.split_on_bridge(sentence, br)
        if claim and reason and len(reason.split()) >= 2 and len(claim.split()) >= 2:
            return {"claim": claim, "reason": reason, "bridge": br["bridge"]}
    return None


def _restore_own_reasons(recs):
    """A sentence with its own affirmed reason stays supported, even if another claim also uses it."""
    for r in recs:
        if r.get("status") not in ("argument", "orphan", "reason"):
            continue
        sentence = r.get("text") or ""
        own = _own_affirmed_reason(sentence)
        if not own:
            continue
        if _same_clause(own.get("reason"), own.get("claim")) or _same_clause(own.get("reason"), sentence):
            continue
        if r.get("status") == "argument" and not A.reason_in_negated_clause(r.get("reason") or "", sentence):
            if r.get("status") == "argument" and (r.get("reason") or "").strip():
                continue
        kind = A.classify_reason(own["reason"], own["claim"], own.get("bridge"))
        r.update({
            "status": "argument",
            "explicit": True,
            "bridge": own.get("bridge") or r.get("bridge") or "because",
            "assertion": A.trim_clause(own["claim"]),
            "reason": A.trim_clause(own["reason"]),
            "type": kind.get("type") if kind.get("type") in RT.TYPE_NAMES else (r.get("type") or "Deduction"),
            "keyword": kind.get("keyword") or r.get("keyword") or "",
        })
        r.pop("note", None)
        r.pop("claimKind", None)
        r.pop("skipReason", None)
        r.pop("reasonOf", None)


def enforce_after_judging(recs):
    """Code checks after judging. Re-pick a built-in reason, or leave an honest orphan."""
    _restore_own_reasons(recs)
    by = {r["sid"]: r for r in recs}
    for i, r in enumerate(recs):
        if i % 8 == 0:
            _check_run_stop()
        if r.get("status") != "argument":
            continue
        sentence = r.get("text") or ""
        reason = r.get("reason") or ""
        neighbor = ""
        if r.get("reasonSid") and r.get("reasonSid") in by:
            neighbor = by[r["reasonSid"]].get("text") or ""
        import prefilter as PF
        lead_rule = PF.prefilter_reason(sentence)
        if lead_rule in ("sequence lead-in", "list lead-in"):
            for k in ("type", "keyword", "label", "bridge", "explicit", "reason", "assertion", "explanation"):
                r.pop(k, None)
            r.update({"status": "skipped", "skipReason": f"not an assertion (pre-filter: {lead_rule})"})
            continue
        if re.search(r"\bagrees with me\b", sentence, re.I) and not A.in_sentence_bridge(sentence):
            _orphanize(r, "Agreement alone is not a separate reason.")
            continue
        frame_claim = claim_without_source(sentence, "")
        first_person = bool(re.search(r"\b(?:I|we)\s+(?:saw|noticed|observed|watched|heard)\b", sentence, re.I))
        third_party = bool(re.search(r"\b(?:said|says|told me|reported|people say|someone said|they say)\b", sentence, re.I))
        if first_person and _explicit_reason_bridge(sentence) and r.get("type") == "Citation":
            hit = A.in_sentence_bridge(sentence) or {}
            r["type"] = "Inspection"
            r["keyword"] = "direct observation"
            if hit.get("reason"):
                r["reason"] = hit["reason"]
            if hit.get("claim"):
                r["assertion"] = hit["claim"]
        if (frame_claim != sentence and len(frame_claim.split()) >= 3
                and not _explicit_reason_bridge(sentence) and (third_party or not first_person)):
            at = sentence.lower().find(frame_claim.lower())
            r["assertion"] = frame_claim
            r["reason"] = sentence[:at].strip(" .,") if at > 0 else sentence
            r["type"] = "Citation"
            r["keyword"] = "hearsay" if _vague_source(sentence) else "reference"
        source = " ".join((row.get("text") or "") for row in recs)
        frame_reason = r.get("type") == "Citation" and reason and reason.lower() in sentence.lower() and len(reason.split()) < len(sentence.split())
        if _non_reason(reason) and not frame_reason:
            built = _built_in_reason(sentence)
            if built:
                r["reason"], r["assertion"], r["type"] = built["reason"], built["claim"], built["type"]
            else:
                _orphanize(r, "A question, lead-in, demo step, or fragment is not a reason.")
                continue
        why_words = r.get("explanation") or ""
        own_summary = bool(re.search(r"\b(analogy to|states purpose|implied model|static likeness|compares to|past failed)\b", r.get("reason") or "", re.I))
        if _norm_reason(r.get("reason") or "") and _norm_reason(r.get("reason") or "") == _norm_reason(r.get("explanation") or ""):
            own_summary = True
        citationish = bool(re.search(r"\bCITATION\b|\d{4}|\[\s*\d", r.get("reason") or "")) or (
            r.get("type") == "Citation" and bool(re.fullmatch(r"[\[\]\d,\s]+", r.get("reason") or "")))
        if own_summary or placeholder_reason(r.get("reason") or "") or (
                not citationish and not reason_grounded(r.get("reason") or "", r, recs)):
            span = RT.analogy_span(sentence) or ""
            if not span:
                like = re.search(r"\b((?:like when|as if|as though)\b[^.]{3,120})", sentence, re.I)
                span = like.group(1).strip(" .,") if like else ""
            built = _built_in_reason(sentence) or (A.in_sentence_bridge(sentence) or {})
            picked = span or (built.get("reason") if isinstance(built, dict) else "")
            if picked and reason_in_words(picked, sentence):
                r["reason"] = picked
                if built.get("claim"):
                    r["assertion"] = built["claim"]
                if built.get("type"):
                    r["type"] = built["type"]
            else:
                _orphanize(r, "The reason was not the source's own words.")
                continue
        reason_short = len((r.get("reason") or "").split()) < len(sentence.split()) and reason_in_words(r.get("reason") or "", sentence)
        if r.get("type") != "Citation" and not reason_short and (
                _same_clause(r.get("reason"), r.get("assertion") or sentence) or _same_clause(r.get("reason"), sentence)):
            built = _built_in_reason(sentence)
            if built and not _same_clause(built["reason"], sentence):
                r["reason"], r["assertion"], r["type"] = built["reason"], built["claim"], built["type"]
            elif re.search(r"\b(will|should|propose|plan)\b", sentence, re.I):
                _orphanize(r, "No separate reason was stated for this proposal.")
                continue
            else:
                _orphanize(r, _self_note(r.get("text") or "", r.get("reason") or ""))
                continue
        # A neighbor with its own because-clause contributes only the supporting part.
        hit = A.in_sentence_bridge(neighbor) if neighbor else None
        if hit and hit.get("reason") and (r.get("assertion") or "")[:18].lower() in neighbor.lower():
            r["reason"] = hit["reason"]
        # Parallel neighbors are not reasons for each other.
        if neighbor and not A.in_sentence_bridge(sentence) and not A.in_sentence_bridge(neighbor):
            if re.match(r"^(it|they|we|this)\s+(can|needs?|must|will)\b", sentence, re.I) and re.match(
                    r"^(it|they|we|this)\s+(can|needs?|must|will)\b", neighbor, re.I):
                _orphanize(r, "A parallel statement is not a reason for the one beside it.")
                continue
            if False:
                pass
        # Cross-speaker rebuttal is not support.
        other = by.get(r.get("reasonSid")) if r.get("reasonSid") else None
        rebut = r"\b(though|not quite the same|not the same|however|but|disagree|that's not|is not|isn't|wrong)\b"
        if other and r.get("speaker") and other.get("speaker") and r.get("speaker") != other.get("speaker"):
            if re.search(rebut, other.get("text") or "", re.I) or re.search(rebut, sentence, re.I):
                _orphanize(r, "A rebuttal from another speaker is not a reason.")
                continue
        # Parenthetical aside is not a reason. Citation needs a real source.
        if re.fullmatch(r"\([^)]*\)", (r.get("reason") or "").strip()):
            _orphanize(r, "A parenthetical aside is not a reason.")
            continue
        if r.get("type") == "Citation" and not reason_in_words(r.get("reason") or "", sentence):
            src = first_source_phrase(sentence) or _informal_source(sentence) or first_source_phrase(r.get("reason") or "")
            if src:
                r["reason"] = src
            if re.search(r"\b(some scientist|people say|someone said|scientist on tv)\b", sentence, re.I):
                r["keyword"] = "hearsay"
        if re.match(r"^As\b", sentence) and re.search(r"\bto save\b", sentence, re.I):
            r["type"] = "Motivation" if re.search(r"\bto save\b", sentence, re.I) else "Inspection"
            r["bridge"] = "As"
            r["keyword"] = "goal"
        if re.search(r"\b(instead of|rather than|tradeoff|trade-off)\b", sentence, re.I) and re.search(
                r"\b(buy|cost|maintain|save|spend)\b", sentence, re.I):
            r["type"] = "Motivation"
            r["keyword"] = "tradeoff"
        if r.get("type") == "Reaction" and re.search(r"\b(my street|one case|last week I)\b", sentence, re.I) and re.search(
                r"\b(so|therefore|nothing new|proves)\b", sentence, re.I):
            if not re.search(r"\b(damn|hell|shit)\b", sentence, re.I):
                r["type"] = "Abduction"
        held = re.search(r"\b(i still think|obviously|bound to fail|hoax|i believe|i still believe)\b", sentence, re.I)
        anecdote = re.search(r"\b(my |our )?(brother|sister|cousin|friend|neighbor|shop|once)\b", sentence + " " + (r.get("reason") or ""), re.I)
        if held and anecdote and re.search(r"\bbecause\b", sentence, re.I):
            r["type"] = "Abduction"
            r["keyword"] = "defending belief"
        fact = re.search(r"\b((?:when|because)\s+(?:our |the )?real bottleneck is [^.]{3,60})", sentence, re.I)
        if fact:
            r["reason"] = fact.group(1).strip()
            r["type"] = "Inspection"
        if ":" in sentence and _same_clause(r.get("reason"), sentence.split(":", 1)[-1]):
            built = _built_in_reason(sentence)
            if not built:
                _orphanize(r, "The words after a colon are not automatically the reason.")
                continue
        r["keyword"] = _keyword_for(r.get("type") or "", r.get("keyword") or "", r.get("reason") or "", r.get("explanation") or "")
        r["keyword"] = _allowed_keyword(r.get("type") or "", r.get("keyword") or "")
        if r.get("type") == "Citation" and _vague_source(sentence + " " + (r.get("reason") or "")):
            r["keyword"] = "hearsay"
        r["assertion"] = A.strip_unmatched_quotes(r.get("assertion") or "")
        r["reason"] = _finish_cut_word(A.strip_unmatched_quotes(r.get("reason") or ""), sentence)
        if _norm_reason(r.get("reason") or "") == _norm_reason(r.get("explanation") or "") or re.search(
                r"the reason uses words linked to", r.get("reason") or "", re.I):
            span = RT.analogy_span(sentence) or ""
            hit = A.in_sentence_bridge(sentence) or {}
            picked = span or hit.get("reason") or ""
            if picked and reason_in_words(picked, sentence):
                r["reason"] = picked
            else:
                _orphanize(r, "The reason was not the source's own words.")
                continue
        why_now = r.get("explanation") or ""
        if re.search(r"\b(static likeness|states instructional|states purpose|analogy to|implied model)\b", why_now, re.I) or (
                _norm_reason(why_now) and _norm_reason(why_now) == _norm_reason(r.get("reason") or "") and not reason_in_words(why_now, sentence)):
            r["explanation"] = "The reason is the support given for this claim."
        elif r.get("type") and re.search(r"\b(analogy|association|citation|motivation|inspection|induction)\b", why_now, re.I):
            if r["type"].lower() not in why_now.lower():
                r["explanation"] = "The reason is the support given for this claim."
        data = data_scope_split(sentence)
        if data:
            r["reason"] = data["reason"]
            r["assertion"] = data["claim"]
            if r.get("type") not in ("Induction", "Inspection"):
                r["type"] = data["type"]
        lead = re.match(
            r"^(?:Now,\s+)?((?:Given that|Since|Because|As|Now that|Considering that|Seeing that|In light of|Just like|Unlike)\b[^,]{2,80}),\s*(.+)$",
            sentence, re.I)
        if lead and len(lead.group(2).split()) >= 3 and not re.search(r"\b(the|a|an|to|of|with|for)$", (r.get("assertion") or "").strip(), re.I):
            r["reason"] = lead.group(1).strip()
            r["assertion"] = lead.group(2).strip()
        if re.search(r"\b(the|a|an|to|of|with|for)$", (r.get("assertion") or "").strip(), re.I):
            r["assertion"] = sentence
        if A.reason_in_negated_clause(r.get("reason") or "", sentence):
            own = A.contrast_reason(sentence)
            if own:
                r["reason"] = own["reason"]
                r["assertion"] = own["claim"]
                r["bridge"] = own["bridge"]
        lead = A.leading_when_reason(sentence)
        if lead:
            r["reason"] = lead["reason"]
            r["assertion"] = lead["claim"]
            r["bridge"] = lead["bridge"]
        verb = A.verb_object_reason(sentence)
        if verb and not A.contrast_reason(sentence):
            r["reason"] = verb["reason"]
            r["assertion"] = verb["claim"]
            r["bridge"] = verb["bridge"]
        r["explanation"] = strip_why_locations(r.get("explanation") or "")
        reason_n = re.sub(r"\s+", " ", (r.get("reason") or "").strip().lower()).strip(" .")
        claim_n = re.sub(r"\s+", " ", (r.get("assertion") or sentence).strip().lower()).strip(" .")
        if re.match(r"^because\b", sentence or "", re.I) and reason_n and claim_n and (reason_n == claim_n or reason_n in claim_n):
            _orphanize(r, _self_note(sentence, r.get("reason") or ""))
            continue
        prev_text = ""
        if i > 0:
            prev_text = recs[i - 1].get("text") or ""
        auto = A.autotelic_hit(sentence, prev_text)
        if r.get("assertion") and not A.assertion_has_content(r.get("assertion")):
            claim = (auto or {}).get("action") or A.reply_action(prev_text) or A.quoted_speech(sentence)
            if claim and A.assertion_has_content(claim):
                r["assertion"] = claim
        if auto and auto.get("convenience") and auto.get("action"):
            r["type"], r["keyword"] = "Reaction", "convenience"
            r["assertion"], r["reason"] = auto["action"], auto["phrase"]
        elif auto and auto.get("action") and not auto.get("convenience"):
            r["type"], r["keyword"] = "Motivation", "autotelic"
            r["assertion"], r["reason"] = auto["action"], auto["phrase"]
            if auto.get("fromPrev") and i > 0:
                r["reasonSid"] = recs[i - 1]["sid"]
        if why_is_filler(r.get("explanation") or "", r.get("reason") or "", r.get("assertion") or sentence):
            # A judged WHY that is only filler is left out. The free report uses a full sentence.
            if (r.get("explanation") or "").startswith("The reason ") or "word rules" in (r.get("explanation") or "").lower():
                r["explanation"] = specific_why(r.get("type") or "")
            else:
                r["explanation"] = specific_why(r.get("type") or "")
        if not (r.get("explanation") or "").strip():
            r["explanation"] = specific_why(r.get("type") or "")
        if r.get("assertion") and not A.complete_clause(r.get("assertion")) and A.complete_clause(sentence):
            quoted = A.quoted_speech(sentence)
            if quoted and A.complete_clause(quoted):
                r["assertion"] = quoted
        if r.get("reason") and not A.complete_clause(r.get("reason")):
            hit = A.in_sentence_bridge(sentence) or {}
            longer = hit.get("reason") or ""
            if longer and A.complete_clause(longer):
                r["reason"] = longer
        r["bridgeArrow"] = bridge_arrow(r, recs)
        if r.get("keyword"):
            r["label"] = f"{r.get('type')} ({r['keyword']})"
    _break_circles(recs)
    _limit_reason_reuse(recs)
    args = [r for r in recs if r.get("status") == "argument"]
    for a, b in zip(args, args[1:]):
        same_pair = (a.get("assertion") == b.get("assertion") and a.get("reason") == b.get("reason")
                     and (a.get("text") or "") != (b.get("text") or ""))
        stolen = ((a.get("assertion") or "") and (a.get("assertion") or "").rstrip(".") in (b.get("text") or "")
                  and (a.get("assertion") or "").rstrip(".") not in (a.get("text") or ""))
        if same_pair or stolen:
            a["assertion"] = a.get("text") or a.get("assertion")
            hit = A.in_sentence_bridge(a.get("text") or "")
            if hit and hit.get("reason") and hit.get("claim"):
                a["reason"] = hit["reason"]
                a["assertion"] = hit["claim"]
            elif a.get("reason") and not reason_in_words(a.get("reason") or "", a.get("text") or ""):
                _orphanize(a, "This entry kept another sentence's claim.")
        if a.get("status") == "argument":
            auto = A.autotelic_hit(a.get("text") or "")
            if auto and auto.get("action") and not auto.get("convenience"):
                a["assertion"], a["reason"] = auto["action"], auto["phrase"]
                a["type"], a["keyword"] = "Motivation", "autotelic"
            a["keyword"] = _allowed_keyword(a.get("type") or "", a.get("keyword") or "")
            if why_is_filler(a.get("explanation") or "", a.get("reason") or "", a.get("assertion") or a.get("text") or "") or not (a.get("explanation") or "").strip():
                a["explanation"] = specific_why(a.get("type") or "")
            a["bridgeArrow"] = bridge_arrow(a, recs)
            a["label"] = f"{a.get('type')} ({a['keyword']})" if a.get("keyword") else a.get("type")
    for r in recs:
        if r.get("status") == "argument":
            r["bridgeArrow"] = bridge_arrow(r, recs)


def keeps_keyword_result(r):
    """Recognize tier: a clear explicit bridge or a citation can keep the keyword-rule result. Off unless asked."""
    if r.get("status") != "argument":
        return False
    if r.get("explicit"):
        return True
    if (r.get("bridge") or "") == "citation" or r.get("bridgeGroup") == "citation":
        return True
    return False


def keyword_decision(r):
    """The explicit-reason result, written as a decision so merge does not treat it as missing."""
    t = r.get("type") if r.get("type") in RT.TYPE_NAMES else A.UNCLASSIFIED
    d = {"sid": r["sid"], "s": "S", "t": t, "k": r.get("keyword") or "", "b": r.get("bridge") or "implied",
         "a": r.get("assertion") or r.get("text") or "", "r": r.get("reason") or "",
         "w": r.get("explanation") or "Kept the explicit-reason result."}
    if r.get("reasonSid"):
        d["rs"] = [r["reasonSid"]]
    return d


def parts_check(recs):
    """Supported entries whose ASSERTION still holds its bridge word (the reviewer should give "a" = the claim only)."""
    out = []
    for r in recs:
        if r.get("status") != "argument" or not r.get("explicit"): continue
        b = (r.get("bridge") or "").strip()
        if len(b) > 2 and b.lower() not in ("to",) and re.search(r"(?<!\w)" + re.escape(b) + r"(?!\w)", r.get("assertion", ""), re.I):
            out.append(r["sid"])
    return out
