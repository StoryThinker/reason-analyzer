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
# a bare panel label of a figure ("Left: ...", "Bottom right & middle: ...") belongs to the caption, so it is skipped too
PANEL_LABEL = re.compile(
    r"^(Top|Middle|Bottom|Upper|Lower|Left|Right|Center|Centre)(\s+(left|right|middle|center|centre))?"
    r"(\s*(?:&|,|and)\s*\w+)?\s*:\s*\S",
    re.I,
)
# a list item cut at a semicolon ("A short phrase that ends in a semicolon;") is a fragment, not a claim
LIST_ITEM_SEMI = re.compile(r"^[^;]{3,}\S;\s*$")
# title-page, credit and contact lines
COVER_LINE = re.compile(
    r"^(Prepared (by|for)|Presented (by|to)|Submitted (by|to)|Contact( for|:)|Copyright\b|All rights reserved|"
    r"Corresponding author|Correspondence to)\b",
    re.I,
)
# "Consider ...", "Suppose ...", "Assume ...": a setup instruction for the reader, not a claim
SETUP_IMPERATIVE = re.compile(r"^(Consider|Suppose|Assume|Denote|Define)\s+\S", re.I)
# the paper announcing its own activity: "In this paper, we analyze ...", but never a stated finding
DOC_SIGNPOST = re.compile(
    r"^(In|Throughout|Within) (this|the present|our) (paper|work|study|survey|article|document|report|section|chapter|thesis),?\s+"
    r"we\s+(?!(?:show|find|found|argue|demonstrate|prove|conclude|observe|note|report that|discover)\b)",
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
# A chain of steps, not a sentence that happens to name one arrow (John, Dec 16, 2026).
ARROW_CHAIN = re.compile(r"(?:→|->|⇒|⟶).{0,40}(?:→|->|⇒|⟶)")

THANKS = re.compile(
    r"^((We|I|The authors?)\s+(would like to |wish to |gratefully |also )*(thank|acknowledge)\b|"
    r"This (work|research|study|project) (was|is|has been) (supported|funded|sponsored|partially))",
    re.I,
)
# a short sentence that only points to where code, data or a document can be found (a web address)
LINK_NOTE = re.compile(r"(https?://|www\.)\S+", re.I)
LINK_NOTE_WORDS = re.compile(r"\b(available|code|data|dataset|repository|appendix|supplement\w*|project page|website|online)\b", re.I)
# a short lead-in that only announces a list: "Our key contributions are:", "Key topics would include:"
LIST_LEAD_IN = re.compile(r"^(?:\S+\s+){0,18}\S+:\s*$")
LIST_LEAD_IN_WORDS = re.compile(r"\b(include|includes|including|following|follow|follows|are|were|contributions?|topics?|steps?|items?|goals?|objectives?|code|data|deliver|should)\b", re.I)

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


# the study describing what it did ("We evaluate three cases.", "For each case, we collect ten samples.").
# Any because / which / but / purpose word keeps the sentence for judging, since it then carries its own reason.
_ACT = (r"evaluate|evaluated|conduct|conducted|administer|administered|analy[sz]e|analy[sz]ed|examine|examined|probe|design|designed|"
        r"perform|performed|use|used|generate|generated|follow|adopt|adopted|train|trained|compare|compared|consider|considered|"
        r"study|studied|test|tested|run|ran|collect|collected|measure|measured|sample|sampled|extract|extracted|report|reported|"
        r"vary|varied|describe|described|apply|applied|implement|implemented|employ|employed|select|selected|allow|provide|provided|"
        r"include|included|explore|explored")
METHODS_ACTIVITY = re.compile(
    r"^((For|In|At|On|To|With|Within|Across|During|After|Before)\s[^,]{1,70},\s+)?(we|our (experiments|analysis|study|evaluation))\s+"
    r"(also |further |then |first |next |primarily |mainly |mostly |systematically |all )*(" + _ACT + r")\b",
    re.I,
)
METHODS_ACTIVITY_KEEP = re.compile(
    r"\b(because|which|unlike|but|however|so that|since|while|whereas|allow\w*|due to|in order to|to (retain|ensure|avoid|reduce|improve)|"
    r"not|only|exclusively|instead|rather|average|performance|results?|than|better|worse|reference)\b", re.I)


# REVIEW_GUIDE: narrating personal activity ("I'll open the file now", "give me a second", "I'll send it later") is not an assertion
_TASK_LEAD = r"^(?:(?:and|so|but|okay|ok|yeah|yes|well|um+|uh+|alright|all right|now|then|also)[,.]?\s+)*"
_TASK_VERB = (r"(?:open|share|send|put|look|check|find|grab|pull|try|write|add|do|take|get|make|update|show|come back|follow up|cc|"
              r"email|e-mail|screen|jot|note|type|read|copy|paste|upload|forward|schedule|set up|reach out|circle back|text|call|ping|"
              r"draft|edit|fix|tweak|run|start|go ahead|stop)")
PERSONAL_TASK = re.compile(
    _TASK_LEAD + r"(?:i'?ll|i will|i'?m going to|i am going to|i'?m gonna|let me|let'?s|give me|we'?ll|we will|i'?d like to|"
    r"i'?m just going to|i'?ll just|i'?ll also|i'?ll go ahead and)\s+(?:just |also |quickly |go ahead and |then )*" + _TASK_VERB + r"\b",
    re.I,
)
PERSONAL_TASK_KEEP = re.compile(r"\b(because|since|so that|which|due to|in order to|if|unless|but)\b", re.I)


def notation_reason(text):
    """A line that is clearly notation or a step sequence, not a prose claim. None when unsure."""
    t = (text or "").strip()
    if not t or len(t) < 8:
        return None
    if (LET_EQ.match(t) or LET_DENOTE.match(t) or WE_INDEX.match(t) or FORMULA_LINE.match(t)):
        return "notation or hyperparameter"
    long_words = re.findall(r"[A-Za-z]{4,}", t)
    if ARROW_CHAIN.search(t) and len(long_words) <= 8 and not re.search(r"\b(because|since|therefore|shows that)\b", t, re.I):
        return "step sequence"
    symbols = len(re.findall(r"[=+\-*/^_{}\\]|→|->|⇒", t))
    if symbols >= 6 and symbols > len(long_words) and not re.search(r"\b(because|since|therefore|shows that)\b", t, re.I):
        return "notation or hyperparameter"
    return None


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
    if LINK_NOTE.search(t) and LINK_NOTE_WORDS.search(t) and len(t.split()) <= 30 and not FINDING.search(t):
        return "link or availability note"
    if LIST_LEAD_IN.match(t) and (len(t.split()) <= 3 or LIST_LEAD_IN_WORDS.search(t)):
        return "list lead-in"
    if re.search(r"\bhere (?:is|are) the (?:sequence|steps|list)\b", t, re.I) and len(t.split()) <= 20:
        return "sequence lead-in"
    if re.search(r"\b(go to (?:this |the )?(?:url|page|site|link)|search for|scroll down|open the config|config file|floating icon|plugins)\b", t, re.I) and len(t.split()) <= 28:
        return "demo narration"
    if re.search(r"\b(on the left side you have|on the right side you have)\b", t, re.I) and len(t.split()) <= 16:
        return "demo narration"
    if re.search(r"\b(i(?:'ll| will| can)|go back to|open settings|enter my|click|select|apply)\b", t, re.I) and re.search(
            r"\b(click|select|go back to|settings|enter my|api key|apply|models?)\b", t, re.I) and len(t.split()) <= 28:
        return "demo narration"
    if PANEL_KEY.match(t):
        return "figure/table panel key"
    if CAPTION_START.match(t):   # captions are always skipped, even when they state a finding (John, Dec 8, 2026)
        return "figure/table caption"
    if PANEL_LABEL.match(t):
        return "figure/table panel key"
    if COVER_LINE.match(t):
        return "title page or contact line"
    if LIST_ITEM_SEMI.match(t) and len(t.split()) <= 30:
        return "list item fragment"
    if SETUP_IMPERATIVE.match(t) and not FINDING.search(t):
        return "section signposting"
    if DOC_SIGNPOST.match(t) and len(t.split()) <= 18 and not FINDING.search(t) and not re.search(r"\b(did not|do not|does not|cannot|not )", t, re.I):
        return "section signposting"
    if FIG_POINTER.match(t) and not FINDING.search(t):
        return "figure/table pointer"
    if SHOWN_IN_FIG.search(t) and not FINDING.search(t):
        return "figure/table pointer"
    if SIGNPOST.match(t) and not FINDING.search(t):
        return "section signposting"
    noted = notation_reason(t)
    if noted:
        return noted
    if (SETUP_AS_FOLLOWS.match(t) or SHORT_PRESENT.match(t)) and not FINDING.search(t):
        return "section signposting"
    if PERSONAL_TASK.match(t) and len(t.split()) <= 24 and not PERSONAL_TASK_KEEP.search(t):
        return "personal task narration"
    if (METHODS_ACTIVITY.match(t) and len(t.split()) <= 28 and not FINDING.search(t)
            and not METHODS_ACTIVITY_KEEP.search(t) and not METHODS_CLAIM.search(t)):
        return "methods narration"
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
    recs = result["records"]
    for i, r in enumerate(recs):
        if i % 8 == 0:
            try:
                import ai_judge as AJ
                if AJ._stopped():
                    raise AJ.JudgeError("The run was stopped.")
            except ImportError:
                pass
        if r.get("status") == "skipped" and r.get("skipReason"):
            continue
        rule = prefilter_reason(r.get("text") or "")
        text = (r.get("text") or "").strip()
        if not rule and text.endswith(":") and LIST_LEAD_IN.match(text):
            nxt = next((recs[j].get("text") or "" for j in range(i + 1, len(recs)) if (recs[j].get("text") or "").strip()), "")
            if re.match(r"^(?:[-*•–]|\d+[.)])\s+\S", nxt.strip()) or (nxt and len(nxt.split()) <= 12):
                rule = "list lead-in"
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
