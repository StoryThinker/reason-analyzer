"""Speaker reasoning profile (John, Nov 30, 2026).

Lower half of the 11-reasons wheel = reasons 1-6 (Reaction, Citation, Association, Definition, Deduction, Abduction);
upper half = 7-11 (Succession, Inspection, Induction, Motivation, Narration).

The computed part (half shares, rolling window, tie-break count) comes from the judged records.
The six observable signals adapted from NCS-6 (Lins de Holanda Coelho, Hanel & Wolf, 2020; items 01, 02, 03R, 04R, 11, 15)
are judged by the reviewer and saved in reports/<name>/review/profile.json:

{"speakers": {"<speaker name>": {
    "signals": {"1": {"v": "present|absent|reverse", "ex": "short example (sid N)"}, ... "6": {...}},
    "shift": "optional note on a change over the window",
    "suggestion": "optional plain engagement suggestion (else a default from the most-used type)"}}}

The profile describes the reasons in the text, not the person. It weighs the kinds of reasons given; short replies or a
low support rate are not treated as low cognition.
"""
import json, os
import reason_types as RT

LOWER = RT.TYPE_NAMES[:6]
UPPER = RT.TYPE_NAMES[6:11]
MIN_ASSERTIONS = 6
WINDOW = 10

SIGNALS = [
    ("1", "01", "Weighs complexity",
     "weighs several factors or complexity", "\u201cobviously just X\u201d"),
    ("2", "02", "Does the thinking",
     "takes on the thinking themself", "hands the thinking to others (an uncle, a neighbor)"),
    ("3R", "03R", "Values analysis",
     "treats thinking and analysis as worth doing", "dismisses thinking or analysis"),
    ("4R", "04R", "Challenges thinking abilities",
     "questions their own view, tries a harder line of reasoning, or takes on a counterargument", "does not test or stretch their own thinking"),
    ("5", "11", "Proposes options",
     "proposes new options or solutions", "no new options offered against stated problems"),
    ("6", "15", "Stays with the hard question",
     "stays with the hard question, asks for evidence, or suggests a test", "drops the hard question for a quick answer"),
]

SUGGEST = {
    "Reaction": "Acknowledge the concern or feeling first, then offer one concrete observation to look at together.",
    "Citation": "Look at sources together: ask where each source got its information and what it was based on.",
    "Association": "Test the comparison together: ask where the analogy fits and where it breaks.",
    "Definition": "Agree on terms first, then ask for an example that shows the definition at work.",
    "Deduction": "Check the premises: ask which premise carries the conclusion and whether it holds.",
    "Abduction": "Invite the counter-case: ask what evidence would change the view, and look at more than one example.",
    "Succession": "Walk through the stages together and ask what has to be true before the next step.",
    "Inspection": "Build on the observations: offer a benchmark or a second case to compare against.",
    "Induction": "Propose a small test of the pattern or hypothesis, and agree on what result would count.",
    "Motivation": "Connect to the goal: ask which outcome matters most and which trade-offs are acceptable.",
    "Narration": "Ask for the turning point in the story and what it shows for the next step.",
}

def load_review(analysis_path):
    p = os.path.join(os.path.dirname(os.path.abspath(analysis_path)), "review", "profile.json")
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f), p
    return {}, None

def _window_series(types):
    """Upper-half share for each rolling window of WINDOW supported reasons (step 1)."""
    if len(types) < WINDOW:
        return []
    out = []
    for i in range(0, len(types) - WINDOW + 1):
        w = types[i:i + WINDOW]
        out.append(round(100 * sum(1 for t in w if t in UPPER) / WINDOW))
    return out

def build(result, review=None):
    review = review or {}
    rv_sp = review.get("speakers", {})
    recs = result["records"]
    meta = result["meta"]
    isT = meta.get("isTranscript")
    speakers = []
    order = []
    for r in recs:
        if r["status"] in ("argument", "orphan") and r["speaker"] not in order:
            order.append(r["speaker"])
    for sp in order:
        args = sorted([r for r in recs if r["speaker"] == sp and r["status"] == "argument"], key=lambda r: r["sid"])
        n_orph = sum(1 for r in recs if r["speaker"] == sp and r["status"] == "orphan")
        n_assert = len(args) + n_orph
        types = [r["type"] for r in args if r.get("type") in RT.TYPE_NAMES]
        lo = sum(1 for t in types if t in LOWER); up = sum(1 for t in types if t in UPPER)
        tot = lo + up
        counts = {t: types.count(t) for t in RT.TYPE_NAMES if types.count(t)}
        top = sorted(counts.items(), key=lambda kv: (-kv[1], RT.TYPE_NAMES.index(kv[0])))
        series = _window_series(types)
        auto_shift = ""
        if series:
            first, last = series[0], series[-1]
            if abs(last - first) >= 30:
                auto_shift = (f"Upper-half share moves from {first}% in the first {WINDOW} reasons to {last}% in the last {WINDOW}"
                              f" ({'toward' if last > first else 'away from'} the upper half).")
            else:
                if min(series) == max(series):
                    auto_shift = f"No shift: upper-half share stays at {first}% across rolling windows of {WINDOW} reasons."
                else:
                    auto_shift = (f"No lasting shift: first {WINDOW} reasons {first}% upper half, last {WINDOW} {last}%; "
                                  f"local swings between {min(series)}% and {max(series)}% along the way.")
        elif len(types) >= 4:
            half = len(types) // 2
            a = round(100 * sum(1 for t in types[:half] if t in UPPER) / max(1, half))
            b = round(100 * sum(1 for t in types[half:] if t in UPPER) / max(1, len(types) - half))
            auto_shift = (f"Fewer than {WINDOW} reasons, so the window is the whole text; first half {a}% upper, second half {b}% upper.")
        rv = rv_sp.get(sp, {})
        sig = []
        for key, item, name, pos, rev in SIGNALS:
            s = (rv.get("signals") or {}).get(key) or {}
            sig.append({"key": key, "item": item, "name": name, "pos": pos, "rev": rev,
                        "v": s.get("v", "not reviewed" if not rv else "absent"), "ex": s.get("ex", "")})
        tb = [r for r in args if r.get("tieBreak")]
        speakers.append({
            "speaker": sp, "assertions": n_assert, "supported": len(args),
            "enough": n_assert >= MIN_ASSERTIONS,
            "lower": lo, "upper": up,
            "lowerPct": round(100 * lo / tot, 1) if tot else 0.0, "upperPct": round(100 * up / tot, 1) if tot else 0.0,
            "lean": ("upper half" if up > lo else "lower half" if lo > up else "even") if tot else "no supported reasons",
            "top": top[:3], "series": series, "autoShift": auto_shift, "shift": rv.get("shift", ""),
            "signals": sig, "reviewed": bool(rv),
            "present": sum(1 for s in sig if s["v"] == "present"), "reverse": sum(1 for s in sig if s["v"] == "reverse"),
            "tieBroken": [{"sid": r["sid"], "type": r["type"], "alt": r.get("tieAlt", ""), "location": r.get("location", "")} for r in tb],
            "suggestion": rv.get("suggestion") or (SUGGEST.get(top[0][0], "") if top else
                                                   "Ask for the reason behind one key claim, without pressing for more."),
        })
    return {"window": WINDOW, "minAssertions": MIN_ASSERTIONS, "speakers": speakers, "isTranscript": bool(isT),
            "source": "NCS-6: Lins de Holanda Coelho, Hanel & Wolf (2020), Assessment 27(8), items 01, 02, 03R, 04R, 11, 15"}


# ════════ Overall reading for the Report summary (John, Nov 30, 2026) ════════
# The summary speaks about the overall results only; it never names or targets a speaker.
import re as _re

# Story Thinking cycle (ADIIEA) areas on John's 11-reasons wheel, and where each reason sits.
AREAS = ["Automation", "Disruption", "Investigation", "Ideation", "Expectation", "Affirmation"]
AREA_OF = {"Reaction": "Disruption", "Citation": "Affirmation", "Association": "Affirmation", "Definition": "Affirmation",
           "Deduction": "Affirmation", "Abduction": "Affirmation", "Succession": "Expectation", "Inspection": "Investigation",
           "Induction": "Investigation", "Motivation": "Ideation", "Narration": "Automation"}
# Feeling Stuck (Lingering) wheel, confirmed by John on Dec 1, 2026.
# Each name is lingering too long in one phase of the cycle. Wording describes where the energy sits, never a diagnosis.
STUCK = {"Disruption": ("Blustering", "reacting to the disruption again and again without moving on to look into it"),
         "Investigation": ("Analysis Paralysis", "gathering and examining without moving on to ideas"),
         "Ideation": ("Dithering", "circling among ideas without choosing one to try"),
         "Expectation": ("Languishing", "holding to the plan and waiting on it without moving on to see what does work"),
         "Affirmation": ("Perfectionism", "confirming and evaluating again and again, never feeling it is good enough to share"),
         "Automation": ("Unchallenged", "the routine goes on unquestioned")}
# Emotion words located on the cycle (after the Kubler-Ross mapping in Story Thinking: denial/anger -> Disruption,
# frustration -> Disruption/Investigation, exploration -> Investigation, decision -> Ideation, hope -> Expectation,
# confidence -> Affirmation, integration/routine -> Automation).
EMOTIONS = {
    "Disruption": r"angry|anger|angered|mad|furious|outraged|afraid|fear|fears|scared|scary|panic|panicked|panicking|upset|annoyed|annoying|frustrat\w*|shock\w*|alarmed|threatened|hate",
    "Investigation": r"curious|curiosity|wonder|wondering|puzzled|intrigued|interested|interesting|confused|doubt\w*|discouraged|unsure",
    "Ideation": r"excited|exciting|excitement|inspired|inspiring|fascinat\w*|amazing|cool|imagine",
    "Expectation": r"hope|hopeful|hoping|eager|optimistic|determined|looking forward|anxious",
    "Affirmation": r"confident|confidence|proud|relieved|satisfied|convinced|obviously|certainly|glad",
    "Automation": r"comfortable|bored|boring|routine|calm|used to",
}
_EMO_RE = {a: _re.compile(r"\b(" + p + r")\b", _re.I) for a, p in EMOTIONS.items()}
TRAITS = [  # NCS-6 items phrased positively (no reverse scoring shown)
    ("1", "Prefers complex problems", "Takes on the complex version of a question rather than the simple one; weighs several factors."),
    ("2", "Takes on thinking-heavy work", "Handles situations that need a lot of thinking, rather than handing the thinking to others."),
    ("3R", "Enjoys thinking", "Treats thinking and analysis as worth doing, even enjoyable."),
    ("4R", "Challenges thinking abilities", "Tests or stretches their own thinking: questions their own view, tries a harder line of reasoning, or takes on a counterargument."),
    ("5", "Enjoys new solutions", "Comes up with new options or solutions to problems."),
    ("6", "Chooses the hard task", "Stays with the difficult, important question, asks for evidence, or suggests a test."),
]
AREA_PHRASE = {"Disruption": "reaction", "Investigation": "investigation", "Ideation": "ideas", "Expectation": "planning and testing",
               "Affirmation": "confirming what is held", "Automation": "routine and story"}

def _join(xs):
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]

def build_overall(result, review=None):
    review = review or {}
    ov = review.get("overall", {}) or {}
    recs = result["records"]; isT = bool(result["meta"].get("isTranscript"))
    args = sorted([r for r in recs if r["status"] == "argument"], key=lambda r: r["sid"])
    n_orph = sum(1 for r in recs if r["status"] == "orphan")
    n_assert = len(args) + n_orph
    types = [r["type"] for r in args if r.get("type") in RT.TYPE_NAMES]
    n = len(types)
    lo = sum(1 for t in types if t in LOWER); up = n - lo
    counts = {t: types.count(t) for t in RT.TYPE_NAMES}
    top = sorted([(t, c) for t, c in counts.items() if c], key=lambda kv: (-kv[1], RT.TYPE_NAMES.index(kv[0])))
    areas = [AREA_OF[t] for t in types]
    area_counts = {a: areas.count(a) for a in AREAS}
    speakers = [s for s in ((result.get("meta") or {}).get("speakers") or []) if s and s != "Speaker"]
    unit = "conversation" if isT and len(speakers) != 1 and len((result.get("meta") or {}).get("speakers") or []) != 1 else ("transcript" if isT else "text")
    insights = []
    # Key insights omit the lower/upper wheel share (John, Dec 4, 2026: the wheel is too deep for this report).
    if n:
        tt = [f"{t} ({c})" for t, c in top[:3]]
        insights.append(f"The most used types are {_join(tt)}; {len(top)} of the 11 types appear." if len(tt) > 1
                        else f"The only type used is {tt[0]}.")
    else:
        insights.append("No assertion in the text is supported by a reason, so no reason types appear.")
    if n_assert:
        pct = ((result.get("stats") or {}).get("orphanedPct"))
        if pct is None:
            pct = round(100 * n_orph / n_assert)
        insights.append(f"{n_orph} of {n_assert} assertions ({pct}%) are orphaned: they are stated without a reason.")
    # shift over the rolling window, phrased for the whole text
    series = _window_series(types)
    shift = ""
    if n >= 6:
        k = max(3, n // 3)
        first, last = types[:k], types[-k:]
        def dom(ts):
            c = {}
            for t in ts: c[AREA_OF[t]] = c.get(AREA_OF[t], 0) + 1
            a = max(c, key=lambda x: (c[x], -AREAS.index(x)))
            return a, c[a]
        (fa, fc), (la, lc) = dom(first), dom(last)
        up_f = round(100 * sum(1 for t in first if t in UPPER) / len(first)); up_l = round(100 * sum(1 for t in last if t in UPPER) / len(last))
        effort = "reasons that take more cognitive effort (the right side of the chart)"
        if fa != la and fc / len(first) >= 0.4 and lc / len(last) >= 0.4:
            # locate the turn: first window position where the later area overtakes the earlier one
            turn = None
            for i in range(0, max(1, n - WINDOW + 1)):
                w = [AREA_OF[t] for t in types[i:i + WINDOW]]
                if w.count(la) > w.count(fa): turn = i + WINDOW // 2; break
            where = ""
            if turn is not None:
                fr = turn / n
                where = (" early on" if fr < 0.34 else " around the halfway point" if fr < 0.67 else " late in the " + unit)
            shift = (f"The {unit} moved from {AREA_PHRASE[fa]} toward {AREA_PHRASE[la]}{where}. "
                     f"{effort[0].upper() + effort[1:]} go from {up_f}% in the first {len(first)} reasons to {up_l}% in the last {len(last)}.")
        elif abs(up_l - up_f) >= 30:
            shift = (f"{effort[0].upper() + effort[1:]} moved from {up_f}% in the first {len(first)} reasons to {up_l}% in the last {len(last)}.")
        elif series and max(series) - min(series) >= 50:
            shift = (f"No lasting shift: {effort} start at {up_f}% and end at {up_l}%, with local swings between "
                     f"{min(series)}% and {max(series)}% over rolling windows of {WINDOW} reasons.")
        else:
            if up_f == 0 and up_l == 0:
                shift = f"No shift over the {unit}: the kinds of reason stay on the left side of the chart from start to end."
            else:
                shift = f"No shift over the {unit}: {effort} are {up_f}% at the start and {up_l}% at the end."
        insights.append(shift)
    # stuck pattern: one area holds >= 70% of every window over a long stretch
    stuck = ""
    if n >= 6:
        win = min(WINDOW, n)
        best = (0, None, 0)
        for a in AREAS:
            run = 0
            for i in range(0, n - win + 1):
                w = areas[i:i + win]
                if w.count(a) / win >= 0.7:
                    run += 1
                    span = run + win - 1
                    if span > best[0]: best = (span, a, i)
                else:
                    run = 0
        span, a, _ = best
        if a and span >= max(WINDOW if n >= WINDOW else n, 0.4 * n):
            name, desc = STUCK[a]
            in_a = {}
            for t in types:
                if AREA_OF[t] == a: in_a[t] = in_a.get(t, 0) + 1
            via = sorted(in_a, key=lambda t: (-in_a[t], RT.TYPE_NAMES.index(t)))[:3]
            stretch = "across the whole text" if span >= n else f"over a stretch of {span} reasons in a row"
            stuck = (f"Much of the energy sits in {a} ({area_counts[a]} of {n} reasons, {stretch}), mostly through {_join(via)}. "
                     f"On the Feeling Stuck (Lingering) wheel, lingering in {a} is called {name}: {desc}. "
                     f"This describes where the energy sits in the {unit}, not a diagnosis.")
    stuck = ov.get("stuck", stuck)
    # emotion emphasis: emotion words in all assertions, located on the cycle
    emo = {a: {} for a in AREAS}
    for r in recs:
        if r["status"] not in ("argument", "orphan", "reason"): continue
        for a, rx in _EMO_RE.items():
            for m in rx.finditer(r.get("text", "")):
                w = m.group(1).lower(); emo[a][w] = emo[a].get(w, 0) + 1
    emo_tot = {a: sum(v.values()) for a, v in emo.items()}
    emotions = ""
    tot_e = sum(emo_tot.values())
    if tot_e:
        order = sorted([a for a in AREAS if emo_tot[a]], key=lambda a: -emo_tot[a])
        parts = [f"{a} ({_join(sorted(emo[a], key=lambda w: -emo[a][w])[:4])})" for a in order[:3]]
        emotions = (f"Emotion words sit mostly in {parts[0]}" + (f", then {_join(parts[1:])}" if len(parts) > 1 else "") +
                    ". This shows where the feeling energy sits on the cycle, not how anyone should feel.")
    emotions = ov.get("emotions", emotions)
    rv_sig = ov.get("signals") or {}
    traits = [{"key": k, "name": nm, "desc": ds, "v": (rv_sig.get(k) or {}).get("v", ""), "ex": (rv_sig.get(k) or {}).get("ex", "")}
              for k, nm, ds in TRAITS]
    # defaults when the reviewer has not written them
    strength = ov.get("strength") or (
        f"Reasons are given for {len(args)} of {n_assert} assertions, and {len(top)} different types of reason are used." if n else
        "The assertions are stated plainly, which makes it easy to see where reasons could be added.")
    sugg = list(ov.get("suggestions") or [])
    if not sugg:
        if n_orph: sugg.append(f"Add a reason to the {n_orph} orphaned assertion{'s' if n_orph != 1 else ''} so others can weigh {'them' if n_orph != 1 else 'it'}.")
        if counts.get("Citation"): sugg.append("For each cited source, ask where that source got its information.")
        if top: sugg.append(SUGGEST.get(top[0][0], ""))
    if not (result.get("meta") or {}).get("judged"):
        # Step 3 on an explicit-reason report points to the AI-judged report. Judged reports keep their own steps.
        ai_step = ("Run an AI-judged report: add a Grok API key so AI reads each assertion in context and uncovers implied reasons.")
        sugg = [s for s in sugg if s][:2] + [ai_step]
    qs = list(ov.get("questions") or []) or ["What would change your mind?", "What have we observed directly, and how often?",
                                               "What small test could show whether this holds?"]
    return {"assertions": n_assert, "supported": len(args), "orphaned": n_orph, "lower": lo, "upper": up,
            "lowerPct": round(100 * lo / n) if n else 0, "upperPct": round(100 * up / n) if n else 0,
            "counts": counts, "top": top[:3], "typesUsed": len(top), "areaCounts": area_counts, "series": series,
            "insights": ov.get("insights") or insights, "shift": shift, "stuck": stuck, "emotions": emotions,
            "emotionWords": emo, "traits": traits, "assessment": ov.get("assessment", ""), "strength": strength,
            "suggestions": [s for s in sugg if s][:3], "questions": qs[:3], "window": WINDOW}
