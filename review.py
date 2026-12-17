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
    for uid, rs in units:
        k = sum(1 for r in rs if r["status"] in JUDGEABLE)
        drop = ("heading or caption", "heading or label", "broken text", "broken text (figure or table)", "abstract",
                "notation or hyperparameter", "step sequence")
        if not k and all(r["skipReason"] in drop for r in rs) and not cur:
            continue
        cur.append((uid, rs)); n += k
        if n >= size: batches.append(cur); cur, n = [], 0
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
    r"\(the sentence before\)|the sentence before|the previous sentence|"
    r"(?:reaction|citation|association|definition|deduction|abduction|succession|inspection|induction|motivation|narration)"
    r"(?:\s*\(p\.\s*\d+\s*¶\s*\d+\))?)\.?$",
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


def _keyword_for(type_name, keyword):
    if keyword and keyword in (RT.CUES.get(type_name) or {}):
        return keyword
    return ""


def _align_why(why, type_name):
    why = re.sub(r"\s+", " ", (why or "").strip())
    for name in RT.TYPE_NAMES:
        if name != type_name and re.search(r"\b" + re.escape(name) + r"\b", why):
            why = re.sub(r"\b" + re.escape(name) + r"\b", type_name, why)
    if not why:
        return f"Judged as {type_name}."
    if type_name.lower() not in why.lower():
        return f"{type_name}. {why}".strip()
    return why


def placeholder_reason(reason):
    raw = re.sub(r"\s+", " ", (reason or "").strip()).strip(" .")
    if not raw:
        return True
    if _TYPE_ONLY.match(raw) or _PLACEHOLDER_R.match(raw):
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


def named_citation(reason, sentence, references):
    """Replace a bare number with the reference-list name when one is known."""
    raw = re.sub(r"\s+", " ", (reason or "").strip())
    nums = re.findall(r"\d+", raw) if (RT.bare_reference_marker(raw) or re.fullmatch(r"reported in cited work\s+[\d,\s]+", raw, re.I) or re.fullmatch(r"\d+", raw)) else []
    if not nums:
        m = re.search(r"\(([A-Z][A-Za-z.'\-]+(?:,\s*|\s+)\d{4}[a-z]?)\)", sentence or "")
        return m.group(1) if m else raw
    refs = {str(k): v for k, v in (references or {}).items()}
    names = [refs.get(n) for n in nums if refs.get(n)]
    if names:
        return "; ".join(names)
    m = re.search(r"\(([A-Z][A-Za-z.'\-]+(?:,\s*|\s+)\d{4}[a-z]?)\)", sentence or "")
    if m:
        return m.group(1)
    return RT.cited_work_phrase(raw)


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
    keyword = _keyword_for(t, keyword)
    if RT.bare_reference_marker(bridge or ""):
        bridge = "citation"
    reason = _real_reason(reason, r.get("text") or "", A.in_sentence_bridge(r.get("text") or ""))
    if RT.bare_reference_marker(reason or ""):
        reason = RT.cited_work_phrase(reason)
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
    t = kind.get("type") if kind.get("type") in RT.TYPE_NAMES else A.UNCLASSIFIED
    if hit["bridge"].lower() == "making it" and t == A.UNCLASSIFIED:
        t = "Definition"
        kind = {"keyword": "properties"}
    _store_support(r, t, kind.get("keyword") or "", hit["bridge"], reason, hit["claim"],
                   f"{t}. The reason follows \"{hit['bridge']}\".")
    return True


def _orphanize(r, note=None):
    kind = A.claim_kind(r["text"])
    r.pop("tieBreak", None); r.pop("tieAlt", None)
    for k in ("reasonOf", "reasonSid", "type", "keyword", "label", "bridge", "explicit", "confidence", "check", "review", "explanation", "quote"): r.pop(k, None)
    r.update({"status": "orphan", "assertion": A.trim_clause(r["text"], 40), "claimKind": kind, "note": note or f"{kind}. {A.ORPHAN_HELP[kind]}"})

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
            if analogy:
                t = "Association"
                d = dict(d, r=analogy, k=("inspiration" if re.search(r"inspir", analogy, re.I) else "analogy"))
            elif named:
                t = "Definition"
                d = dict(d, r=named, k="meaning")
            elif bridge_hit and len((bridge_hit.get("reason") or "").split()) >= 2 and re.search(
                    r"\b(because|since|so that|making it|makes it|which offers|allowing|enabling)\b", bridge_hit["bridge"], re.I):
                d = dict(d, r=bridge_hit["reason"], b=bridge_hit["bridge"])
            elif (RT.bare_reference_marker(d.get("r") or "") or RT.bare_reference_marker(d.get("b") or "")
                    or re.search(r"\[\d+|(\([A-Z][A-Za-z.'\-]+,?\s+\d{4})", sentence)):
                t = "Citation"
                source = ""
                m = re.search(r"\(([A-Z][A-Za-z.'\-]+(?:,\s*|\s+)\d{4}[a-z]?)\)", sentence)
                if m:
                    source = m.group(1)
                d = dict(d, r=source or RT.cited_work_phrase(d.get("r") or sentence), b="citation")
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
            if explicit and not d.get("a"):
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
            if t == "Citation" or RT.bare_reference_marker(reason or "") or re.fullmatch(r"reported in cited work\s+[\d,\s]+", (reason or "").strip(), re.I):
                named_src = named_citation(reason, sentence, references)
                if named_src and not RT.bare_reference_marker(named_src):
                    reason = named_src
                    if not analogy and not (bridge_hit and re.search(r"\b(because|since)\b", bridge_hit["bridge"], re.I)):
                        t = "Citation"
            if _same_clause(reason, assertion) or _same_clause(reason, sentence):
                _orphanize(r, "The claim is repeated as its own reason. A separate reason is needed.")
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
            if row.get("status") == "argument":
                prev = row
                break
        if not prev:
            continue
        _store_support(r, prev.get("type") or A.UNCLASSIFIED, prev.get("keyword") or "", "in other words",
                       prev.get("reason") or prev.get("text") or "", r.get("text") or "",
                       f"{prev.get('type') or 'Supported'}. Restates the claim just before it.")
    supported_text = set()
    for r in recs:
        if r.get("status") == "argument":
            supported_text.add(_norm_sentence(r.get("text")))
            supported_text.add(_norm_sentence(r.get("assertion")))
    supported_text.discard("")
    for r in recs:
        if r.get("status") != "orphan":
            continue
        if _norm_sentence(r.get("text")) in supported_text or _norm_sentence(r.get("assertion")) in supported_text:
            for k in ("note", "claimKind", "type", "keyword", "label"):
                r.pop(k, None)
            r.update({"status": "skipped", "skipReason": "already supported"})
    args = [r for r in recs if r.get("status") == "argument"]
    for i, a in enumerate(args):
        for b in args[i + 1:i + 3]:
            if _same_clause(a.get("reason"), b.get("text")) and _same_clause(b.get("reason"), a.get("text")):
                _orphanize(a, "These two sentences only point at each other.")
                _orphanize(b, "These two sentences only point at each other.")
    missing = sorted(x for x in judgeable_before if x not in dec)
    for x in missing: by[x]["unreviewed"] = True
    return {"decided": len([s for s in dec if s in by]), "judgeable": len(judgeable_before), "missing": missing, "problems": problems}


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
