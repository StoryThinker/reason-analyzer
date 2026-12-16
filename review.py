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

def _orphanize(r, note=None):
    kind = A.claim_kind(r["text"])
    r.pop("tieBreak", None); r.pop("tieAlt", None)
    for k in ("reasonOf", "reasonSid", "type", "keyword", "label", "bridge", "explicit", "confidence", "check", "review", "explanation", "quote"): r.pop(k, None)
    r.update({"status": "orphan", "assertion": A.trim_clause(r["text"], 40), "claimKind": kind, "note": note or f"{kind}. {A.ORPHAN_HELP[kind]}"})

def apply_decisions(recs, dec):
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
            if t == "Definition" and RT.weak_definition_support(d.get("r") or "", d.get("w") or "", d.get("a") or r.get("text") or ""):
                _orphanize(r, A.description_note(r.get("text") or d.get("a") or ""))
                continue
            named = RT.name_suggests_phrase(r.get("text") or "") or RT.name_suggests_phrase(d.get("a") or "") or RT.name_suggests_phrase(d.get("r") or "")
            if named:
                t = "Definition"
                d = dict(d, r=named, k="meaning")
            elif t == "Citation" and RT.bare_reference_marker(d.get("r") or ""):
                d = dict(d, r=RT.cited_work_phrase(d.get("r")))
            analogy = RT.analogy_span(r.get("text") or "") or RT.analogy_span(d.get("a") or "")
            if t == "Citation" and analogy:
                t = "Association"
                d = dict(d, r=analogy, k=("inspiration" if re.search(r"inspir", analogy, re.I) else "analogy"))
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
            r.update({"status": "argument", "type": t, "keyword": d.get("k", ""), "bridge": br, "explicit": explicit,
                      "assertion": A.trim_clause(assertion), "reason": A.trim_clause(reason), "confidence": "judged",
                      "explanation": d.get("w") or f"Judged as {t} from the type description.", "check": False})
            r["quote"] = " ".join([r["text"]] + [by[x]["text"] for x in rs if x in by])
            r["label"] = f"{t} ({r['keyword']})" if r["keyword"] else t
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
