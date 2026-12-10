"""Conservative rule-based pre-filter for obvious non-assertions.

Marks a sentence X (not an assertion) only when a rule is clearly safe, consistent
with REVIEW_GUIDE.md: headings, figure/table fragments, and pure procedural or
methods-narration talk with no claim.  Concluding statements (therefore, thus, so,
in conclusion) are never pre-filtered.  Figure and table captions are always X, even when
they state a finding (John, Dec 8, 2026).  When in doubt, leave the sentence for judging.
"""
import re

CONCLUDING = re.compile(
    r"\b(therefore|thus|hence|consequently|in conclusion|to conclude|so that)\b", re.I
)

# result / finding language: if present, do not treat a figure pointer or methods line as empty
FINDING = re.compile(
    r"\b(shows? that|reveals? that|find(?:s|ing)? that|outperform\w*|achiev\w+\s+\w|"
    r"accuracy|significantly|near[- ]perfect|state-of-the-art|surpass\w*|"
    r"increases?|decreases?|improves?|fails?|failed|higher than|lower than|"
    r"correlat\w+|ρ\s*=|p\s*=|%\b)\b",
    re.I,
)

CAPTION_START = re.compile(r"^(Figure|Fig\.|Table)\s+\d+[A-Za-z0-9\-,()]*\s*[:.]\s*", re.I)
PANEL_KEY = re.compile(
    r"^(Top|Middle|Bottom|Left|Right)\s*:\s*.*\b("
    r"indicate|represent|highlights?|shading indicates|color-coded|"
    r"provided example|predicted path|initial givens|intermediate steps"
    r")\b",
    re.I,
)
FIG_POINTER = re.compile(
    r"^(Figure|Fig\.|Table)\s+\d+[A-Za-z0-9\-,()]*\s+"
    r"(shows?|presents?|illustrates?|depicts?|visualizes?|displays?|plots?)\b",
    re.I,
)
# only bare result-pointers, not "these findings are shown in Figure N"
SHOWN_IN_FIG = re.compile(
    r"^(The\s+)?((resulting|final)\s+)?(performance|prediction|results?|output)\b.{0,60}\b"
    r"(is|are|was|were)\s+(then\s+)?(shown|visualized|presented|plotted|illustrated|depicted)"
    r"\s+in\s+(Figure|Fig\.|Table)\s+\d",
    re.I,
)

SIGNPOST = re.compile(
    r"^(This section|In this section|The (next|following|rest of this) section|"
    r"The remainder of (this|the) (section|paper)|We (now )?turn to|"
    r"Before (defining|describing|introducing|presenting)|"
    r"We can now (define|introduce|describe|present))\b",
    re.I,
)
# "as follows" / "as detailed next" only when the sentence is a setup, not a claim that
# happens to end with those words.
SETUP_AS_FOLLOWS = re.compile(
    r"^(The \S+ maps\b|At each\b.{0,80}\bwe apply\b|We (apply|define|map|describe|present|index)\b)"
    r".{0,120}\b(as follows|as detailed next|as described next)\s*:?\.?\s*$",
    re.I,
)
# "We present the X:" short list setup, no appositive clause
SHORT_PRESENT = re.compile(
    r"^We (now |can now |must first |first )?(define|introduce|present|describe|begin (by|our)|consider)"
    r" [^,:]{1,60}:\s*$",
    re.I,
)

LET_DENOTE = re.compile(
    r"^(Let|Where)\s+\S.*\b(denote|denotes|be the|be a|be an|is a fixed hyperparameter)\b", re.I
)
LET_EQ = re.compile(r"^Let\s+[A-Za-z][A-Za-z0-9∗⋆^_]*\s*=", re.I)
WE_INDEX = re.compile(r"^We index\b", re.I)
FORMULA_LINE = re.compile(
    r"^([A-Za-z][A-Za-z0-9]*\s*=\s*\S|\S+\s*=\s*(LOSS|BINARYCROSSENTROPY|softmax|sigmoid)\b)"
)

THANKS = re.compile(r"^We thank\b", re.I)

METHODS_WE = re.compile(
    r"^((For\s+\S.{0,40},\s+)?We |"
    r"The (dataset|training|test|input|output|models?)\s+|"
    r"The .{0,60}(grids?|models?|inputs?|outputs?)\s+|"
    r"Each (task example|sample|input)\s+|"
    r"At test time,|"
    r"Both tasks\s+|"
    r"For all (benchmarks|tasks|experiments),|"
    r"For [A-Z][A-Za-z0-9\- ]{1,40},)",
    re.I,
)
METHODS_VERB = re.compile(
    r"\b(were initialized|was initialized|were flattened|were padded|"
    r"is prepended|are prepended|is augmented|was augmented|are augmented|"
    r"we (start with|proceed as follows|augment|apply|employ|use|conducted|"
    r"trained|train|initialized|evaluated|measured|begin our investigation|"
    r"begin by analyzing|perform a preliminary)|"
    r"undergo only|are taken from the official|obtained by evaluating through|"
    r"both include \d+ (training )?examples|"
    r"computation used the)\b",
    re.I,
)
# if a methods-looking sentence also defines, proposes, claims, or gives a purpose, leave it
METHODS_CLAIM = re.compile(
    r"\b(we (propose|introduce|present|show|find|argue|conclude|emphasize|demonstrate)|"
    r"which (focuses|ensures|guarantees|allows|enables|improves|yields)|"
    r"\bto (improve|guarantee|control|encourage|ensure|reduce|increase)\b|"
    r"more challenging|we adopt.{0,40}but introduce|"
    r"inspired by|in order to|so that)\b",
    re.I,
)


def prefilter_reason(text):
    """Return a short rule name if this sentence is an obvious non-assertion, else None."""
    t = (text or "").strip()
    if not t or len(t) < 8:
        return None
    if CAPTION_START.match(t):   # captions are always skipped, even with a conclusion word (John, Dec 8, 2026)
        return "figure/table caption"
    # REVIEW_GUIDE: concluding statements are usually the main point; never auto-skip them.
    if CONCLUDING.search(t) and not FORMULA_LINE.match(t) and not LET_DENOTE.match(t):
        return None

    if THANKS.match(t):
        return "acknowledgement"
    if PANEL_KEY.match(t):
        return "figure/table panel key"
    if CAPTION_START.match(t):   # captions are always skipped, even when they state a finding (John, Dec 8, 2026)
        return "figure/table caption"
    if FIG_POINTER.match(t) and not FINDING.search(t):
        return "figure/table pointer"
    if SHOWN_IN_FIG.search(t) and not FINDING.search(t):
        return "figure/table pointer"
    if SIGNPOST.match(t) and not FINDING.search(t):
        return "section signposting"
    if (LET_DENOTE.match(t) or LET_EQ.match(t) or WE_INDEX.match(t) or FORMULA_LINE.match(t)):
        return "notation or hyperparameter"
    if (SETUP_AS_FOLLOWS.match(t) or SHORT_PRESENT.match(t)) and not FINDING.search(t):
        return "section signposting"
    if (METHODS_WE.match(t) and METHODS_VERB.search(t)
            and not FINDING.search(t) and not METHODS_CLAIM.search(t)):
        return "methods narration"
    return None


def apply_prefilter(result):
    """Mark obvious non-assertions as skipped on the first-pass records.

    Returns a list of {sid, rule, text} for the sentences removed from judging.
    Does not change already-skipped records (headings, questions, filler).
    """
    removed = []
    for r in result["records"]:
        if r.get("status") == "skipped" and r.get("skipReason"):
            continue
        rule = prefilter_reason(r.get("text") or "")
        if not rule:
            continue
        for k in ("note", "claimKind", "type", "keyword", "label", "bridge",
                  "explicit", "confidence", "reasonOf", "reasonSid", "check",
                  "review", "explanation", "quote"):
            r.pop(k, None)
        r.update({"status": "skipped", "skipReason": f"not an assertion (pre-filter: {rule})"})
        r.pop("tieBreak", None)
        r.pop("tieAlt", None)
        removed.append({"sid": r["sid"], "rule": rule, "text": r["text"]})
    result.setdefault("meta", {})["prefilter"] = {
        "removed": len(removed),
        "rules": sorted({x["rule"] for x in removed}),
    }
    return removed
