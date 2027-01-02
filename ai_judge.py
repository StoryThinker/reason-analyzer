"""AI judging for the Reason Analyzer.

Sends each review batch (review/batch_NN.md), together with the judging rules in REVIEW_GUIDE.md, to the xAI Grok API
(OpenAI-compatible chat completions endpoint) and asks for the decisions in the exact JSON format of REVIEW_GUIDE.md,
section 5. Each answer is checked; when it is not valid JSON or breaks the format, the batch is asked once more with the
problems listed. A last, smaller call writes the Report summary signals (review/profile.json).

The API key is passed in by the caller (the browser page or the XAI_API_KEY environment variable). It is only put in
the Authorization header of the request. It is never printed, logged or written to disk.
"""
import json, os, re, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
import reason_types as RT

HERE = os.path.dirname(os.path.abspath(__file__))
API_BASE = os.environ.get("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/")
# grok-4.7 gives the best quality, but one paper takes about 6 minutes or more.
# grok-4.3 at low effort is the fast default. To switch this fallback, change the string below to "grok-4.7".
DEFAULT_MODEL = os.environ.get("XAI_MODEL", "grok-4.3")
# Second look at orphans. If the main model is already grok-4.7, that model is used again.
RECHECK_MODEL = os.environ.get("XAI_RECHECK_MODEL", "grok-4.7")
# grok-4.7 thinks at "high" effort unless told otherwise (docs.x.ai reasoning guide, Dec 10, 2026).
# "low" is the fastest effort that model accepts. "none" is only allowed on grok-4.3.
REASONING_EFFORT = os.environ.get("XAI_REASONING_EFFORT", "low")
BUSY_NOTICE = "Grok's servers are busy right now — retrying automatically, so this run may take a few extra minutes."
_busy_hook = None


def set_busy_hook(fn):
    """The page progress callback. A 429 retry tells the browser, not only the terminal."""
    global _busy_hook
    _busy_hook = fn
# Per read. Streaming resets the wait whenever tokens arrive, so a quiet gap of this long is a timeout.
REQUEST_TIMEOUT = int(os.environ.get("XAI_TIMEOUT", "150"))
TIMEOUT = REQUEST_TIMEOUT

STATUSES = ("S", "O", "R", "X")
# Short type codes so a decision stays compact. Full names still work.
TYPE_CODES = {
    "re": "Reaction", "ci": "Citation", "as": "Association", "df": "Definition", "dd": "Deduction",
    "ab": "Abduction", "su": "Succession", "is": "Inspection", "id": "Induction", "mo": "Motivation", "na": "Narration",
}
NEARBY_RULES = (
    "NEARBY SUPPORT. Nearby means the same paragraph, or the sentence immediately before or after, even across a paragraph break. "
    "Support farther away counts only when the text explicitly points to it (for example \"see Section 4\", \"as shown in Table 2\" or \"Fig. 3\", "
    "\"in our experiments\", \"below\", \"as discussed earlier\"). When you use that pointer, the WHY (w) must say where, as p. N ¶ N. "
    "Claims in the Introduction, and claims in the Conclusion or Discussion summary, may be supported by results or evidence elsewhere in the document. "
    "Say where in w, as p. N ¶ N. "
    "A claim in the body with no nearby reason and no pointer stays O, even if the outline shows related evidence elsewhere, "
    "unless it is a feature, component, or step that carries out a goal stated once for that list (see GOAL-SCOPED SUPPORT). "
    "Each line's section is shown so that exception can be applied. "
    "A prior sentence counts as support only when \"Claim, because Prior Sentence\" genuinely explains why the claim holds. "
    "A poetic or narrative line that merely continues the scene is not a Definition reason for the line before it. "
    "Sentence 2 does support sentence 1 when sentence 2 directly explains why sentence 1 holds."
)
# A goal stated once can support the list that carries it out, even a few sentences later (John, Dec 16, 2026).
GOAL_SCOPE = (
    "GOAL-SCOPED SUPPORT. When a passage states a goal, purpose, or requirement once "
    "(for example \"X is designed to achieve Y\", \"to do Y we need\", or \"we propose X to\") "
    "and then gives a list or run of features, components, or steps that carry that goal out, "
    "each of those items is supported by that goal. The type is Motivation (goal). "
    "The same holds when a section states a model or goal and then names N elements or workstreams: "
    "each named element or workstream links back to that goal, and is not left as an orphan. "
    "The goal need not be repeated in the item, and it may be more than one sentence away. "
    "The items must clearly belong to that goal: the same section or subsection, or a list or paragraph run "
    "introduced by the goal, with no new topic in between. "
    "In r, quote the goal words. In w or loc, point to where the goal was stated, as p. N ¶ N. "
    "An item that does not plausibly serve that goal stays O. "
    "Use this only when a stated goal is followed by its list of parts or steps in the same section. "
    "Made-up: \"The reading lamp is designed to keep a late reader awake.\" Then \"It has a warm bulb.\" "
    "\"It has a dimmer.\" \"It has a clip for the page.\" Those three are Motivation (goal), pointing back to that sentence. "
    "\"The shade is blue.\" does not serve that goal, so it stays an orphan."
)
# Worked examples in check order: bridge, nearby, goal, and only then a description with no reason (Dec 16, 2026).
WORKED_EXAMPLES = (
    "WORKED EXAMPLES (made up). Check in this order: in-sentence bridge, then nearby, then goal scope. "
    "The description-only test is last.\n"
    "- \"We keep the queue short, since long queues make the system unstable.\" → S. The reason is the clause after \"since\", "
    "even mid-sentence or after a dash.\n"
    "- \"The cache uses fixed memory, making it scalable.\" → S, Definition. The words after \"making it\" are the reason.\n"
    "- \"The shade is wide, which offers room for a book.\" → S. The reason follows \"which offers\".\n"
    "- \"The vent stays open, allowing the heat to leave.\" → S. The reason follows \"allowing\".\n"
    "- \"A dimmer sits on the cord, enabling a late reader to lower the light.\" → S. The reason follows \"enabling\".\n"
    "- Previous: \"The bulb runs hot.\" Then: \"Consequently, the old values are dropped.\" Use the previous step as r, "
    "never the placeholder \"next stage\". Type Succession when it is the next step of a procedure.\n"
    "- Previous: \"The bulb runs hot.\" Claim: \"The shade sits higher.\" → S, Inspection. "
    "Quote the previous sentence in r and point to it as p. N ¶ N.\n"
    "- \"The queue is short.\" Next: \"Long queues make the system unstable.\" → the first sentence is S. The next sentence is its reason.\n"
    "- \"The room stays bright, as shown in Table 2.\" → S, Inspection. r is \"as shown in Table 2\", not a bare number.\n"
    "- \"See Figure 3 for the warmer bulb.\" → S, Inspection.\n"
    "- \"To keep a late reader awake, we want a warm bulb.\" → S, Motivation (goal).\n"
    "- A stated goal followed by its list in the same section supports those parts. "
    "\"The reading lamp is designed to keep a late reader awake.\" Then \"It has a warm bulb.\" is Motivation (goal). "
    "\"The shade is blue.\" does not serve that goal, so it stays O.\n"
    "- \"The desk lamp is Northstar, modeled on an old library lamp.\" → S, Association, even if the sentence also proposes the design. "
    "r is \"modeled on an old library lamp.\" The same for inspired by, based on, mimics, and analogous to.\n"
    "- \"We propose a shade inspired by an old library lamp.\" → S, Motivation. Inspired by is a design choice, not static likeness.\n"
    "- \"The room is brighter, as Lee, 2020, reported.\" → S, Citation. r names the source, \"Lee, 2020\", never a bare reference marker such as [12]. "
    "If the source cannot be named, r is the citation text as written in the sentence, never a bare invented label.\n"
    "Always fill k with one keyword from that type's keyword list.\n"
    "WHY must not start by repeating the type name.\n"
    "A claim can never be its own reason. Quote the built-in reason, or mark the sentence O.\n"
    "A reason must explain why the claim is true. A later plan, a rebuttal, or a feeling is not a reason.\n"
    "- \"The room is brighter because the bulb is warm [12].\" → S, and the because-clause wins over the citation.\n"
    "- \"In other words, the shade sits higher.\" → S, with the same reason as the claim it restates.\n"
    "- \"Oak's dense grain makes it popular for floors.\" → S, Definition. The built-in property is the reason. "
    "A claim copied back as its own reason is not a reason. "
    "\"The night lamp, as its name suggests, is for reading after dark.\" → Definition (meaning). "
    "Phrases such as \"describes how it works\" are not reasons.\n"
    "- \"Right, I agree.\" in a meeting → not an assertion. The same for scheduling talk and a fragment that trails off.\n"
    "- \"The samples were stored at room temperature.\" with no stated purpose → O. "
    "\"Future work will try a larger lamp.\" → O.\n"
    "- \"Rain is common in April.\" with no nearby reason → O.\n"
    "- Only after the checks above: \"The lamp has a round base\" does not support \"The switch is white.\" "
    "A description alone is not a reason when no bridge, nearby sentence, or goal list carries the claim.\n"
    "- One local story used to dismiss a broad trend is Abduction, not Inspection. Inspection needs direct observation at the scale of the claim. "
    "A single local or anecdotal observation offered to dismiss a broad trend, in order to defend a view already held, is Abduction.\n"
    "- A held belief such as \"I still think the plan is bound to fail\" or \"the claim is obviously a hoax\", backed by one personal or local story (\"because my brother's shop tried it once\"), is Abduction, never Reaction (emotion).\n"
    "- \"If the lamp stays on for three hours, then the battery lasts the evening.\" → S, Deduction. The then-clause is the claim and the if-clause is the reason. An if-then calculation from stated premises is Deduction, not an orphan.\n"
    "- \"If you compare this to a car engine, then the battery becomes the fuel tank.\" → S, Association, not Deduction. A comparison is not a calculation. The same for analogy, relate this to, and like.\n"
    "- For a real if-then calculation, the bridge is \"If ... then\", not the whole if-clause.\n"
    "- \"I want you to build a warmer lamp.\" and \"We want to design a quiet shade.\" → S, Motivation. A goal or request is Motivation, not Reaction.\n"
    "- \"I'll click on continue.\" and \"On the left side you have workspaces.\" in a video transcript → not an assertion.\n"
    "- \"Dr. Carter cited prior work, saying the lamp stays warm.\" → S, Citation, unless the sentence gives a deeper explicit reason.\n"
    "- \"Lee et al. (2019) pioneer the idea of a warm lamp.\" → S, Citation. \"Appendix Table 2 shows the warmer bulb.\" → S, Inspection, not Citation.\n"
    "- Never put a citation, an author-year name, or the cited source in the bridge field. Use implied.\n"
    "- Never write a bare type and location, such as Motivation (p. 2 ¶ 4), as the reason. Quote the actual reason words.\n"
    "- \"Here is the sequence I propose for a pilot.\" followed by \"First, seat the bulb.\" is Succession, or a sequence lead-in. Never Induction.\n"
    "- \"That lines up with the 2025 Desk Lamp Benchmark Study, which reported a warmer bulb.\" → S, Citation. Name the study. Do not drop it as self-support.\n"
    "- In a multi-speaker transcript, a different speaker's adjacent turn may support a claim when that turn genuinely explains it. Name that speaker on the reason.\n"
    "- Do not use a demo click, a numbered heading, or a sentence that only repeats the claim as the reason. Quote the built-in reason when the sentence contains one.\n"
    "- One reason sentence may support at most three claims, and only when it genuinely explains each one. A list lead-in does not automatically support every list item.\n"
    "- Induction needs several instances or data. A single because-clause is not Induction.\n"
    "- Pair an adjacent sentence only when it genuinely explains why the claim holds. "
    "\"Experts should be trusted.\" followed by \"And experts should also be questioned.\" is not support.\n"
    "- \"The bulb always fails\" with no instances is not Induction. \"Imagine if the lamp could fly\" is Association, not Induction.\n"
    "- A bare always, never, or everyone, with no cited instances or data, is not Induction.\n"
    "- \"Then raise the shade.\" after \"Seat the bulb in the socket.\" is Succession, and r is that previous step.\n"
    "- A list of real lamps that failed is Induction. Comparing the lamp to a familiar kettle is Association, not Definition.\n"
    "- \"You always leave the lamp on\" aimed at the person is Reaction, not Inspection. A remark meant to wound is Reaction (emotion).\n"
    "- When a speaker uses profanity, swearing, or a coarse expletive to vent, dismiss something, or back up a claim emotionally, the type is Reaction. "
    "If the same sentence also gives a genuine explicit reason, such as data or evidence after because, that explicit reason wins.\n"
    "- \"A warm lamp is not the same as a bright lamp.\" Next: \"The warm lamp helps a late reader, while the bright lamp only lights the desk.\" "
    "The next sentence is the reason for the short contrast claim. Keep both out of the orphan list.\n"
    "- \"The team is seeking a quieter room for the late shift.\" → S, Motivation. A built-in goal phrase such as seeking X for Y, in response to Y, or dedicated to Y is the reason.\n"
    "- \"My neighbor told me the lamp stays warm.\" → S, Citation. r names the neighbor. The same for a cousin, a TV report, or \"I heard on TV that a researcher said\".\n"
    "- \"First, the sensor reads the signal.\" Then \"At each cycle, the controller updates its state using the previous output.\" "
    "Link each step as Succession to the step before it. Do not repeat the step as its own reason.\n"
    "- \"Simple routines are not always bad.\" Next, in the same paragraph: \"Habits save mental energy.\" "
    "If inserting because between the two sentences makes natural sense, pair the second sentence as the implied reason and keep both out of the orphan list.\n"
    "- A claim cannot support itself, and two sentences cannot simply point at each other.\n"
    "- \"The bulb runs hot.\" Then \"The shade sits higher.\" is supported by that prior sentence (Inspection), not left as an orphan.\n"
)
STR_FIELDS = ("k", "b", "r", "a", "w", "n", "alt", "loc")
LINE_RE = re.compile(r"^\[(\d+)\] ")              # a sentence that needs a decision: a numbered line that is not indented
CONTEXT_RE = re.compile(r"^\s+\[(\d+)\] ")          # an indented context line (may be judged, optional)


class JudgeError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def plain_api_error(code, body):
    """A short message for the page. The raw reply is logged, not shown."""
    low = (body or "").lower()
    if code == 402 or any(w in low for w in ("credit", "balance", "insufficient", "billing", "quota")):
        return "Your xAI account is out of credit. Add credit at console.x.ai and try again."
    if code in (401, 403) or "api key" in low or "unauthorized" in low or "incorrect api key" in low:
        return "Grok didn't accept the key. Check that you copied the whole key, and that the account has a little credit."
    if code == 404 or ("model" in low and any(w in low for w in ("not found", "does not exist", "unknown", "invalid model"))):
        return "Grok model not found. Try grok-4.7, or type another name under Model."
    if code == 429 or "rate limit" in low or "too many" in low:
        return "Grok was busy. Wait a moment and try again."
    if code in (408, 504) or "timeout" in low:
        return "Grok took too long. Wait a moment and try again."
    return "Grok couldn't finish this run. Wait a moment and try again."


# ───────────────────────── prompts ─────────────────────────

def _guide_text():
    with open(os.path.join(HERE, "REVIEW_GUIDE.md"), encoding="utf-8") as f:
        g = f.read()
    # The workflow section is about running the scripts; the judge does not need it.
    # Stop at the next heading so the checklist and the outline/tier rules stay in the prompt.
    g = re.sub(r"\n## 1\. Workflow.*?(?=\n## )", "\n", g, flags=re.S)
    return g


def system_prompt():
    return (
        "You are the reviewer for the Reason Analyzer (Center for Story Thinking). You judge every sentence in a batch: "
        "is it an assertion, is it supported by a reason, and which of the 11 types of reason is that reason. "
        "Follow the judging rules below exactly. The type DESCRIPTIONS are the logic; keywords are only examples. "
        "Judge each sentence in its context (the paragraph or nearby turns). Stay neutral: never judge whether a claim is "
        "true, only how it is supported.\n\n"
        "Answer with one JSON object and nothing else: {\"decisions\": [ ... ]}, one decision object per sentence, "
        "in the format of section 5 of the rules.\n\n"
        "HIGH-PRIORITY CHECKLIST (apply these before the longer rules):\n"
        "1. Order of checks. Before marking any sentence O (orphan), look in this order and stop at the first reason you find: "
        "(a) an in-sentence bridge, including \"making it\", \"makes it\", \"which offers\", \"allowing\", \"enabling\", "
        "\"consequently\", \"since\", \"because\", \"so that\", \"due to\", \"for\", \"to\", and \"in other words\"; "
        "(b) a nearby reason in the same paragraph or the sentence just before or after; "
        "(c) a stated goal followed by its list of parts or steps in the same section. "
        "A figure or table pointer (\"see Figure 3\", \"as shown in Table 2\", \"as illustrated in Fig. 2\", \"(Fig. 3)\") "
        "is Inspection. A step in a procedure is Succession, and r names the actual previous step, never \"next stage\" "
        "and never an earlier goal that the whole procedure serves. Each later step cites the step just before it. "
        "The description-only test comes LAST, only when none of these found a reason.\n"
        "A negated or contrasted reason is never the reason. \"Not because\", \"not since\", \"not for\", \"not out of\", "
        "\"rather than because\", and \"it isn't that\" set a clause aside. Use the affirmed clause after "
        "\"but because\", \"rather because\", \"but since\", \"but for\", or \"but out of\". "
        "Made-up: \"We take the longer path not because it is short, but because the bridge is closed.\" "
        "The reason is \"the bridge is closed\", never \"it is short\".\n"
        "A sentence that states its own because, since, so that, or therefore reason stays supported, "
        "even when another claim also uses that sentence.\n"
        "WHY must name this claim and this reason in a few words. Do not write a generic line such as \"the reason is the support given for this claim\", \"the nearby sentence gives the reason\", or \"the reason is the previous step\". Do not put a page, paragraph, or timestamp in WHY.\n"
        "A claim is never its own reason. A bare \"Because ...\" line is not the assertion. "
        "\"We climb it because it is there\" is Motivation (autotelic). "
        "\"I used the pen because it was there\" is Reaction (convenience). "
        "\"We chose the simpler tool because it's easier to support\" is Motivation (tradeoff).\n"
        "The arrow follows the words: if the reason starts before the claim, the arrow points up; if the reason follows the claim, it points down. "
        "A verb bridge such as require, demand, oblige, compel, force, call for, or lead to keeps the subject as the reason, including forms with an object such as \"us to\". "
        "This includes a leading when, whenever, or once clause, and a reason that comes before \"requires that\", \"demands that\", \"obliges\", or \"compels\".\n"
        + NEARBY_RULES + "\n"
        "2. No lazy reason placeholders. NEVER write \"given in the assertion itself\" (or similar filler) in the r (reason) field, "
        "and never leave r empty. r must be the actual reason words, a cited reference, or the evidence location "
        "(for example the result at p. N ¶ N from the document outline).\n"
        "3. No truncation or mid-phrase splits. Quote the complete assertion (a) and the complete reason (r). "
        "The report wraps long lines. Do NOT truncate them with \"…\" or \"...\", and do NOT split in the middle of a phrase.\n"
        "4. Drop leaked figure or table captions. If a line is a figure or table caption fragment, or garbled caption text, "
        "mark it X (not an assertion) rather than O (orphan). A short heading or label that ends in a colon "
        "(a section name or a principle name) is also X, not an assertion.\n"
        "5. " + GOAL_SCOPE + "\n"
        "6. Citation. Any citation or named source in the sentence, or given for it, makes the reason Citation. "
        "r names the source (author and year, or the reference title), never a bare reference marker such as [12]. "
        "Like, part of, and belongs to stay Association. Inspired by is not Association: use Induction when a pattern from prior work or nature becomes a new design, or Motivation when the sentence is framed around a goal. "
        "and if the sentence also gives its own explicit reason with because, since, or so that, that reason wins.\n"
        "7. Meetings and transcripts. Pure agreements (\"Right, I agree\"), scheduling or logistics talk, and fragments that trail off "
        "are not assertions. Mark them X.\n"
        "8. A sentence starting \"In other words\" or \"That is,\" inherits the reason of the claim it restates. Do not mark it O.\n"
        "9. Definition, checked last. A built-in property in the same sentence can be the Definition reason "
        "(\"Oak's dense grain makes it popular for floors\"). A claim restated as its own reason is not a reason. "
        "A sentence that only describes what something is stays an orphan only when no bridge, nearby reason, or goal list supports it. "
        "Method, setup, or task-rule sentences with no stated purpose, and future-work statements, stay honest orphans.\n"
        + WORKED_EXAMPLES + "\n"
        "===== JUDGING RULES (REVIEW_GUIDE.md) =====\n" + _guide_text())


def batch_prompt(batch_md, sids, paper_map=None, profile_lean=None):
    lean = profile_lean if profile_lean in ("lower", "upper", "neutral") else "neutral"
    outline = (
        f"PROFILE LEAN: {lean}. On a close tie between two types, prefer the side this lean names "
        "(lower: reaction and defense; upper: observation, comparison, and test). Do not mention the lean in r or w.\n")
    if paper_map:
        outline += (
            "DOCUMENT OUTLINE. Use it to see which section a claim sits in and where the results are. "
            + NEARBY_RULES + "\n\n" + paper_map.strip() + "\n\n")
    else:
        outline += NEARBY_RULES + "\n\n"
    return (
        (outline or (NEARBY_RULES + "\n\n"))
        + "Judge this batch. Give exactly one decision for EVERY one of these sentence ids: "
        + ", ".join(str(s) for s in sids) + ".\n"
        "Indented 'skipped' lines are context only; add a decision for one only if it is really a claim.\n"
        "The heading of each group names the section. Apply the Introduction and Conclusion exception only in those sections.\n"
        "Allowed types for \"t\": a short code (" + ", ".join(f"{c}={n}" for c, n in TYPE_CODES.items()) + ") or the full type name.\n"
        "Keep each decision compact. Fields only: sid, s (S|O|R|X), and for S: t, b (bridge words), "
        "r (the complete reason span, not a summary), a (the complete assertion span), loc (p. N ¶ N when the support is not in the same sentence), "
        "w (at most 12 words). For R: of. For O: n (at most 12 words). Do not write paragraphs.\n"
        "For S, r must be the actual reason words, a cited reference, or an evidence location such as p. N ¶ N. "
        "Never write \"given in the assertion itself\" and never leave r empty. "
        "a and r must be the complete wording. Do not end them with … or ....\n"
        "Optional c: \"low\" when the call is close, otherwise omit it.\n"
        "Return only {\"decisions\": [...]}.\n\n" + batch_md)


SUMMARY_KEYS = ("1", "2", "3R", "4R", "5", "6")


def summary_system_prompt():
    g = _guide_text()
    keep = []
    for title in ("## Neutrality", "## Report summary", "## Speaker reasoning profile"):
        m = re.search(re.escape(title) + r".*?(?=\n## |\Z)", g, flags=re.S)
        if m: keep.append(m.group(0))
    return (
        "You write the Report summary for a Reason Analyzer report. You describe how the claims in the text are supported, "
        "never whether they are true, and you never name or target an individual speaker. Suggestions are collaborative "
        "questions, never corrections of the view. When you point at a claim, write sid N, using the sid from the list. "
        "The report turns that into the visible entry number. Do not write entry numbers yourself. "
        "When you mention counts, write the placeholders {supported}, {assertions}, {supportedPct}, {orphaned}, {orphanedPct} "
        "instead of numbers, and write a percent sign after {supportedPct} and {orphanedPct}, so the text always matches the totals.\n\n"
        "Answer with one JSON object and nothing else:\n"
        "{\"overall\": {\"signals\": {\"1\": {\"v\": \"shown|partly|missing\", \"ex\": \"example (sid N)\"}, \"2\": {...}, "
        "\"3R\": {...}, \"4R\": {...}, \"5\": {...}, \"6\": {...}}, \"assessment\": \"...\", \"strength\": \"...\", "
        "\"suggestions\": [\"2-3 concrete steps\"], \"questions\": [\"2-3 questions that invite more cognitive effort\"]}}\n\n"
        "The six signals: 1 Prefers complex problems (weighs several factors); 2 Takes on thinking-heavy work; "
        "3R Enjoys thinking (treats analysis as worth doing); 4R Challenges thinking abilities (questions its own view, tries "
        "a harder line of reasoning, or takes on a counterargument); 5 Enjoys new solutions (proposes new options); "
        "6 Chooses the hard, important task (stays with the hard question, asks for evidence, suggests a test). "
        "On a short or reactive text, every signal may be missing. Use only shown, partly, or missing. Still return all six. "
        "Do not leave the summary blank.\n\n"
        "===== RULES =====\n" + "\n\n".join(keep))


def summary_user_prompt(result):
    recs = [r for r in result["records"] if r["status"] in ("argument", "orphan")]
    s = result["stats"]
    meta = result.get("meta") or {}
    is_talk = bool(meta.get("isTranscript"))
    speakers = [s for s in (meta.get("speakers") or []) if s]
    if is_talk and len(speakers) < 2:
        kind = "This input is a transcript with one speaker. In the assessment, call it a transcript, not a conversation or a meeting."
    elif is_talk:
        kind = "This input is a conversation. In the assessment, call it a conversation."
    else:
        kind = "This input is a document. In the assessment, call it the text or the document, not a conversation."
    lines = [kind,
             f"Totals: {s['totalAssertions']} assertions, {s['supported']} supported, {s['orphaned']} orphaned.",
             "Types: " + ", ".join(f"{t['type']} {t['count']}" for t in s["byType"]), "", "Assertions in order:"]
    for r in recs:
        if r["status"] == "argument":
            lines.append(f"sid {r['sid']} [{r.get('label', r.get('type', ''))}] {r.get('assertion', r['text'])} || reason: {r.get('reason', '')}")
        else:
            lines.append(f"sid {r['sid']} [orphan] {r['text']}")
    return "\n".join(lines)


# ───────────────────────── API call ─────────────────────────

def _http_post(payload, api_key):
    req = urllib.request.Request(API_BASE + "/chat/completions", data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key,
                                          "User-Agent": "reason-analyzer"})
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            return _read_stream(resp)
    except urllib.error.HTTPError as e:
        body = ""
        try: body = e.read().decode("utf-8", "replace")[:400]
        except Exception: pass
        sys.stderr.write(f"Grok API HTTP {e.code}: {_scrub(body, api_key)}\n")
        sys.stderr.flush()
        raise JudgeError(plain_api_error(e.code, body), code=e.code) from None
    except TimeoutError:
        sys.stderr.write("Grok API timed out.\n")
        sys.stderr.flush()
        raise JudgeError("Grok took too long. Wait a moment and try again.", code="timeout") from None
    except urllib.error.URLError as e:
        sys.stderr.write(f"Grok API could not be reached: {e.reason}\n")
        sys.stderr.flush()
        reason = str(e.reason or "").lower()
        if "timed out" in reason or "timeout" in reason:
            raise JudgeError("Grok took too long. Wait a moment and try again.", code="timeout") from None
        raise JudgeError("Grok couldn't be reached. Check your connection and try again.") from None


def _scrub(text, api_key):
    t = str(text or "")
    if api_key: t = t.replace(api_key, "[key]")
    return re.sub(r"xai-[A-Za-z0-9]{8,}", "[key]", t)


def _read_stream(resp):
    """Turn a chat-completions event stream into one message. Tokens keep the socket alive."""
    ctype = ""
    headers = getattr(resp, "headers", None)
    if headers is not None:
        ctype = headers.get("Content-Type") or headers.get("content-type") or ""
    if "event-stream" not in ctype.lower() and not hasattr(resp, "__iter__"):
        return json.loads(resp.read().decode("utf-8"))
    parts = []
    raw_lines = resp if hasattr(resp, "__iter__") else []
    # A non-stream error body is one JSON document, not SSE.
    if "event-stream" not in ctype.lower():
        blob = resp.read().decode("utf-8", "replace") if hasattr(resp, "read") else ""
        if blob.strip().startswith("{"):
            return json.loads(blob)
        raw_lines = blob.splitlines()
    for raw in raw_lines:
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        line = line.strip()
        if not line:
            continue
        if line.startswith("data:"):
            data = line[5:].strip()
        elif line.startswith("{") and not parts:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("choices") and "delta" not in json.dumps(obj.get("choices")):
                return obj
            data = line
        else:
            continue
        if data == "[DONE]":
            break
        try:
            obj = json.loads(data)
        except json.JSONDecodeError:
            continue
        for ch in obj.get("choices") or []:
            delta = ch.get("delta") or {}
            piece = delta.get("content") or ""
            if piece:
                parts.append(piece)
            msg = ch.get("message") or {}
            if msg.get("content"):
                parts.append(msg["content"])
    return {"choices": [{"message": {"content": "".join(parts)}}]}


def _is_rate_limit(e):
    code = getattr(e, "code", None)
    text = str(e).lower()
    return code == 429 or "rate" in text or "busy" in text or "too many" in text


_STOP_CHECK = None


def set_stop_check(fn):
    """The page sets this so a Stop click ends further API calls."""
    global _STOP_CHECK
    _STOP_CHECK = fn


def _stopped():
    return bool(_STOP_CHECK and _STOP_CHECK())


def fill_missing_whys(records, api_key, model=None, transport=None):
    """Ask for a short WHY only where the judged WHY was filler. Leave it out if that ask fails."""
    import review as RV
    missing = [r for r in records if r.get("status") == "argument" and not (r.get("explanation") or "").strip()]
    if not missing or not (api_key or transport):
        return
    lines = []
    for r in missing[:40]:
        lines.append(f"[{r['sid']}] claim: {r.get('assertion') or r.get('text')} | reason: {r.get('reason')} | type: {r.get('type')}")
    msgs = [
        {"role": "system", "content": "Write one short WHY for each row. Say why that reason fits that claim. Use a full sentence. Do not list keywords. Answer with JSON only: {\"whys\": [{\"sid\": 1, \"w\": \"...\"}]}"},
        {"role": "user", "content": "\n".join(lines)},
    ]
    try:
        reply = chat(msgs, api_key, model, transport, json_mode=True)
        data = parse_json(reply)
    except Exception:
        return
    by = {r["sid"]: r for r in missing}
    for item in (data.get("whys") or []):
        row = by.get(item.get("sid"))
        why = (item.get("w") or "").strip()
        if row and why and not RV.why_is_filler(why, row.get("reason") or "", row.get("assertion") or ""):
            row["explanation"] = why

_REJECTED_PARAMS = {}
_LOGGED_PARAMS = set()

def _remember_reject(model, name):
    _REJECTED_PARAMS.setdefault(model or "", set()).add(name)

def _log_params(model, payload):
    key = model or ""
    if key in _LOGGED_PARAMS:
        return
    _LOGGED_PARAMS.add(key)
    temp = "accepted" if "temperature" in payload else "not sent"
    seed = "accepted" if "seed" in payload else "not sent"
    sys.stderr.write(f"Judging settings for {key or 'the model'}: temperature {temp}, seed {seed}.\n")
    sys.stderr.flush()

def chat(messages, api_key, model=None, transport=None, json_mode=True, effort=None, pace=None, effort_note=None):
    """One chat completion; returns the reply text. `transport(payload)` can replace the HTTP call (used in tests)."""
    if _stopped():
        raise JudgeError("The run was stopped.")
    model_name = model or DEFAULT_MODEL
    payload = {"model": model_name, "messages": messages, "stream": True}
    rejected = _REJECTED_PARAMS.get(model_name, set())
    if "temperature" not in rejected:
        payload["temperature"] = 0
    if "seed" not in rejected:
        payload["seed"] = 7
    use_effort = REASONING_EFFORT if effort is None else effort
    if use_effort:
        payload["reasoning_effort"] = use_effort
    if json_mode: payload["response_format"] = {"type": "json_object"}
    send = transport or (lambda p: _http_post(p, api_key))
    rate_tries = 0
    rate_limit = 4 if pace is not None else 2
    softened = False
    effort_dropped = False
    while True:
        if pace is not None:
            pace.acquire()
        try:
            data = send(payload)
            if pace is not None:
                pace.release()
            _log_params(model_name, payload)
            break
        except JudgeError as e:
            if pace is not None:
                pace.release()
            # A busy account is asked again, with fewer calls at once. A bad key is not.
            if _is_rate_limit(e) and rate_tries < rate_limit:
                rate_tries += 1
                if pace is not None:
                    pace.shrink()
                if _busy_hook:
                    try:
                        _busy_hook(BUSY_NOTICE)
                    except Exception:
                        pass
                sys.stderr.write(BUSY_NOTICE + "\n")
                sys.stderr.flush()
                time.sleep(1.5 * rate_tries)
                continue
            low = str(e).lower()
            if (not effort_dropped and payload.get("reasoning_effort") not in (None, "", "low")
                    and getattr(e, "code", None) == 400 and ("reasoning" in low or "effort" in low)):
                payload["reasoning_effort"] = "low"
                effort_dropped = True
                if effort_note is not None:
                    effort_note["used"] = "low"
                sys.stderr.write("This model did not accept that thinking effort, so this run used low.\n")
                sys.stderr.flush()
                continue
            # A bad key or a missing model will not be fixed by dropping the JSON option.
            if (not softened and getattr(e, "code", None) == 400 and "didn't accept" not in str(e)
                    and "model not found" not in str(e)):
                softened = True
                # temperature=0 is sent for steadier judging. If the API rejects it, drop it and try again.
                if "seed" in payload:
                    payload.pop("seed", None)
                    _remember_reject(model_name, "seed")
                elif "temperature" in payload:
                    payload.pop("temperature", None)
                    _remember_reject(model_name, "temperature")
                else:
                    payload.pop("response_format", None); payload.pop("reasoning_effort", None)
                sys.stderr.write(f"Judging settings for {model_name}: a steady-setting was refused, so later calls leave it out.\n")
                sys.stderr.flush()
                continue
            raise
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise JudgeError("The Grok API answer had no message in it.")


# ───────────────────────── checking the answer ─────────────────────────

def parse_json(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            return json.loads(t[a:b + 1])   # may raise; the caller treats that as invalid JSON
        raise


def _as_int(x):
    if isinstance(x, bool): raise ValueError
    if isinstance(x, (int, float)) and int(x) == x: return int(x)
    if isinstance(x, str) and x.strip().isdigit(): return int(x.strip())
    raise ValueError


def validate_decisions(data, required, allowed):
    """Returns (clean decisions, problems). `required`: sids that must have a decision; `allowed`: every known sid."""
    problems, clean = [], []
    if isinstance(data, dict):
        data = data.get("decisions", data.get("items"))
    if not isinstance(data, list):
        return [], ["The answer must be {\"decisions\": [ ... ]} with a list of decision objects."]
    seen = set()
    for d in data:
        if not isinstance(d, dict):
            problems.append(f"Not an object: {str(d)[:60]}"); continue
        try:
            sid = _as_int(d.get("sid"))
        except ValueError:
            problems.append(f"Missing or bad sid in {json.dumps(d)[:80]}"); continue
        if sid not in allowed:
            problems.append(f"sid {sid} is not in this batch"); continue
        if sid in seen:
            problems.append(f"sid {sid} has more than one decision"); continue
        s = str(d.get("s", "")).strip().upper()[:1]
        if s not in STATUSES:
            problems.append(f"sid {sid}: s must be S, O, R or X"); continue
        out = {"sid": sid, "s": s}
        if s == "S":
            t = str(d.get("t", "")).strip()
            t = TYPE_CODES.get(t.lower(), t)
            match = [n for n in RT.TYPE_NAMES if n.lower() == t.lower()]
            if not match:
                problems.append(f"sid {sid}: t must be one of the 11 types (got {t!r})"); continue
            out["t"] = match[0]
            rs = d.get("rs")
            if rs not in (None, "", []):
                try:
                    rs = [_as_int(x) for x in (rs if isinstance(rs, list) else [rs])]
                except ValueError:
                    problems.append(f"sid {sid}: rs must be a list of sentence ids"); continue
                bad = [x for x in rs if x not in allowed]
                if bad:
                    problems.append(f"sid {sid}: rs has unknown ids {bad}"); continue
                out["rs"] = rs
            if d.get("tb") is True: out["tb"] = True
        if s == "R":
            try:
                out["of"] = _as_int(d.get("of"))
            except ValueError:
                problems.append(f"sid {sid}: an R decision needs \"of\" = the id of the claim it supports"); continue
        for k in STR_FIELDS:
            v = d.get(k)
            if isinstance(v, str) and v.strip():
                text = v.strip()
                if k == "w" and len(text.split()) > 12:
                    text = " ".join(text.split()[:12])
                out[k] = text
        conf = str(d.get("c") or "").strip().lower()
        if conf in ("low", "ok"):
            out["c"] = conf
        seen.add(sid); clean.append(out)
    # every R must point to a sentence judged S in this answer (or to a known sid outside the list)
    by = {d["sid"]: d for d in clean}
    for d in clean:
        if d["s"] == "R" and d["of"] in by and by[d["of"]]["s"] != "S":
            problems.append(f"sid {d['sid']}: R points to sid {d['of']}, which is not judged S")
    missing = sorted(set(required) - seen)
    if missing:
        problems.append(f"No decision for sids {missing[:40]}")
    return clean, problems


def batch_sids(batch_md):
    req, ctx = [], []
    for line in batch_md.splitlines():
        m = LINE_RE.match(line)
        if m: req.append(int(m.group(1))); continue
        m = CONTEXT_RE.match(line)
        if m: ctx.append(int(m.group(1)))
    return req, ctx


def split_batch_md(md):
    """Split one review batch into two smaller ones. (None, None) when it cannot be split."""
    lines = (md or "").splitlines()
    body_at = None
    for i, ln in enumerate(lines):
        if ln.startswith("## ") or LINE_RE.match(ln):
            body_at = i
            break
    if body_at is None:
        return None, None
    head, body = lines[:body_at], lines[body_at:]
    sections, cur = [], []
    for ln in body:
        if ln.startswith("## ") and cur:
            sections.append(cur)
            cur = [ln]
        else:
            cur.append(ln)
    if cur:
        sections.append(cur)

    def joined(chunks):
        return "\n".join(head + [ln for ch in chunks for ln in ch]).strip() + "\n"

    if len(sections) >= 2:
        mid = len(sections) // 2
        return joined(sections[:mid]), joined(sections[mid:])
    sent_at = [i for i, ln in enumerate(body) if LINE_RE.match(ln)]
    if len(sent_at) < 2:
        return None, None
    mid = sent_at[len(sent_at) // 2]
    return "\n".join(head + body[:mid]).strip() + "\n", "\n".join(head + body[mid:]).strip() + "\n"


def is_timeout_error(e):
    return getattr(e, "code", None) in ("timeout", 408, 504) or "took too long" in str(e)


def is_fatal_error(e):
    """A bad key, a missing model, or no connection. Every batch would fail the same way."""
    if is_timeout_error(e):
        return False
    if getattr(e, "code", None) in (401, 403, 404):
        return True
    text = str(e).lower()
    return "didn't accept" in text or "model not found" in text or "couldn't be reached" in text


def without_sids(batch_md, skip):
    """Drop numbered lines whose ids are kept by the keyword rules (Recognize tier)."""
    if not skip:
        return batch_md
    out = []
    for line in (batch_md or "").splitlines():
        m = LINE_RE.match(line)
        if m and int(m.group(1)) in skip:
            continue
        out.append(line)
    text = "\n".join(out)
    return text + ("\n" if (batch_md or "").endswith("\n") else "")


def choose_recheck_model(main, override=None):
    """Model for the orphan recheck. An explicit override wins. grok-4.7 is used again when it already judged."""
    if override and str(override).strip():
        return str(override).strip()
    main = (main or DEFAULT_MODEL or "").strip() or DEFAULT_MODEL
    if main.lower() == "grok-4.7":
        return main
    env = (os.environ.get("XAI_RECHECK_MODEL") or "").strip()
    return env or "grok-4.7"


def judge_batch(batch_md, api_key, model=None, transport=None, known_sids=None, paper_map=None,
                effort=None, pace=None, effort_note=None, profile_lean=None):
    """Judge one batch. Returns (decisions, problems_left). Retries once when the answer is not valid."""
    req, ctx = batch_sids(batch_md)
    allowed = set(req) | set(ctx) | set(known_sids or [])
    msgs = [{"role": "system", "content": system_prompt()},
            {"role": "user", "content": batch_prompt(batch_md, req, paper_map, profile_lean=profile_lean)}]
    best, problems = [], ["no answer"]
    for attempt in (1, 2):
        reply = chat(msgs, api_key, model, transport, effort=effort, pace=pace, effort_note=effort_note)
        try:
            data = parse_json(reply)
        except (json.JSONDecodeError, ValueError):
            problems = ["The answer was not valid JSON."]
        else:
            clean, problems = validate_decisions(data, req, allowed)
            if len(clean) >= len(best): best = clean
            if not problems:
                return clean, []
        if attempt == 1:
            msgs += [{"role": "assistant", "content": reply[:20000]},
                     {"role": "user", "content": "That answer has problems:\n- " + "\n- ".join(problems[:30]) +
                      "\nSend the complete corrected answer for the whole batch, as {\"decisions\": [...]} only."}]
    # keep the valid decisions of the better answer; sentences without one keep the first guess (the merge reports them)
    if best:
        by = {d["sid"]: d for d in best}
        best = [d for d in best if d["s"] != "R" or (d["of"] in by and by[d["of"]]["s"] == "S") or d["of"] not in by]
    return best, problems


_SIGNAL_VALUE = {
    "shown": "shown", "present": "shown", "yes": "shown", "true": "shown",
    "partly": "partly", "partial": "partly", "partly shown": "partly",
    "missing": "missing", "absent": "missing", "no": "missing",
    "reversed": "missing", "reverse": "missing",
}
_SIGNAL_ALIAS = {"1": "1", "2": "2", "3": "3R", "3R": "3R", "4": "4R", "4R": "4R", "5": "5", "6": "6",
                 "01": "1", "02": "2", "03R": "3R", "04R": "4R", "11": "5", "15": "6"}


def _signal_map(sig):
    """Accept the six NCS-6 answers even when every item is missing or reversed."""
    if isinstance(sig, list):
        mapped = {}
        for i, item in enumerate(sig[:6]):
            mapped[SUMMARY_KEYS[i]] = item
        sig = mapped
    if not isinstance(sig, dict):
        raise ValueError("signals")
    clean = {}
    for raw_k, raw_v in sig.items():
        key = _SIGNAL_ALIAS.get(str(raw_k).strip())
        if not key:
            continue
        if isinstance(raw_v, str):
            vv, ex = raw_v, ""
        elif isinstance(raw_v, dict):
            vv, ex = raw_v.get("v", raw_v.get("value", "")), raw_v.get("ex", "")
        else:
            continue
        vv = _SIGNAL_VALUE.get(str(vv or "").strip().lower())
        if not vv:
            raise ValueError(key)
        clean[key] = {"v": vv, "ex": str(ex or "")[:600]}
    for k in SUMMARY_KEYS:
        if k not in clean:
            raise ValueError(k)
    return clean


def judge_summary(result, api_key, model=None, transport=None, effort=None, pace=None, effort_note=None):
    """Report summary signals for review/profile.json. Returns the dict or None when the answer is not usable."""
    msgs = [{"role": "system", "content": summary_system_prompt()}, {"role": "user", "content": summary_user_prompt(result)}]
    for attempt in (1, 2):
        reply = chat(msgs, api_key, model, transport, effort=effort, pace=pace, effort_note=effort_note)
        try:
            data = parse_json(reply)
            ov = data.get("overall", data) if isinstance(data, dict) else {}
            if not isinstance(ov, dict):
                raise ValueError("overall")
            clean = {"signals": _signal_map(ov.get("signals") or data.get("signals") or {})}
            for k in ("assessment", "strength"):
                if isinstance(ov.get(k), str) and ov[k].strip(): clean[k] = ov[k].strip()[:900]
            for k in ("suggestions", "questions"):
                xs = [str(x).strip()[:400] for x in (ov.get(k) or []) if str(x).strip()]
                if xs: clean[k] = xs[:3]
            return {"speakers": {}, "overall": clean}
        except (json.JSONDecodeError, ValueError, AttributeError, TypeError):
            if attempt == 1:
                msgs += [{"role": "assistant", "content": (reply or "")[:8000]},
                         {"role": "user", "content": "That was not in the required JSON format. Send only the {\"overall\": {...}} object. "
                          "Every signal may be missing or reversed."}]
    return None


# ───────────────────────── outline, then a second look at orphans ─────────────────────────

def _cap_words(text, n=600):
    words = (text or "").split()
    if len(words) <= n:
        return (text or "").strip()
    return " ".join(words[:n]).rstrip(".,;:") + "."


def document_skeleton(result, max_chars=7000):
    """A short, even sample of the document so one outline call can see later sections. Not shown to readers."""
    meta = result.get("meta") or {}
    is_talk = bool(meta.get("isTranscript"))
    rows = []
    for r in result.get("records") or []:
        loc = (r.get("location") or "").replace("\n", " ")
        raw = re.sub(r"\s+", " ", (r.get("text") or "")).strip()
        if not raw:
            continue
        reason = (r.get("skipReason") or "")
        if "heading" in reason:
            rows.append((True, f"{loc} | HEADING {raw[:120]}"))
            continue
        if r.get("status") not in ("argument", "orphan", "reason"):
            continue
        who = ""
        if is_talk and r.get("speaker"):
            who = r["speaker"] + ": "
        rows.append((False, f"{loc} | {who}{raw[:160]}"))
    heads = [line for keep, line in rows if keep]
    body = [line for keep, line in rows if not keep]
    text = "\n".join(heads + body)
    if len(text) <= max_chars:
        return text
    budget = max_chars - sum(len(h) + 1 for h in heads) - 40
    keep_n = max(8, budget // 90)
    if len(body) > keep_n:
        step = len(body) / keep_n
        body = [body[min(len(body) - 1, int(i * step))] for i in range(keep_n)]
    return "\n".join(heads + body)[:max_chars]


def outline_system(kind):
    if kind == "conversation":
        job = ("For a conversation, outline the topics and each speaker's main points. "
               "Use the locations given in the input.")
    else:
        job = ("For a document, give the main thesis, each section's main claims, and where the evidence or results "
               "for those claims are located. Write every location as p. N ¶ N, copying locations from the input.")
    return (
        "You make a short outline before anyone judges individual sentences. Stay neutral: do not say whether a claim is true. "
        "Return one JSON object and nothing else: {\"outline\": \"...\", \"profile_lean\": \"lower\"|\"upper\"|\"neutral\"}. "
        "profile_lean is lower when the text mostly reacts, defends, or uses absolutes without instances; "
        "upper when it observes, compares several cases, or tests; neutral when neither stands out. "
        "The outline must stay under 600 words. Do not quote long passages. Do not invent locations that are not in the input. "
        + job)


def make_outline(result, api_key, model=None, transport=None, effort=None, pace=None, effort_note=None):
    """One short planning call. Returns (outline text, kind). Raises JudgeError on a bad key or a lost connection.
    Returns ("", kind) when the answer cannot be read, so judging can continue without an outline."""
    kind = "conversation" if (result.get("meta") or {}).get("isTranscript") else "document"
    user = ("Write a short document outline.\n"
            "Keep it under 600 words. Name where later evidence supports an earlier claim, using the locations in the input.\n\n"
            + document_skeleton(result))
    msgs = [{"role": "system", "content": outline_system(kind)}, {"role": "user", "content": user}]
    for attempt in (1, 2):
        reply = chat(msgs, api_key, model, transport, effort=effort, pace=pace, effort_note=effort_note)
        try:
            data = parse_json(reply)
            text = data.get("outline") if isinstance(data, dict) else ""
            if isinstance(text, dict):
                text = json.dumps(text, ensure_ascii=False)
            text = _cap_words(str(text or "").strip(), 600)
            lean = str(data.get("profile_lean") or "neutral").strip().lower() if isinstance(data, dict) else "neutral"
            if lean not in ("lower", "upper", "neutral"):
                lean = "neutral"
            if text:
                return text, kind, lean
        except (json.JSONDecodeError, ValueError, AttributeError, TypeError):
            text = ""
        if attempt == 1:
            msgs += [{"role": "assistant", "content": (reply or "")[:8000]},
                     {"role": "user", "content": "That was not {\"outline\": \"...\"}. Send only that JSON object, under 600 words."}]
    return "", kind, "neutral"


def recheck_blocks(records, decisions):
    """Orphans, plus any low-confidence decisions, with a few nearby sentences. Returns (blocks, orphan_count)."""
    by_sid = {r["sid"]: i for i, r in enumerate(records)}
    wanted = []
    orphan_n = 0
    for sid, d in decisions.items():
        if sid not in by_sid or not isinstance(d, dict):
            continue
        low = str(d.get("c") or "").lower() == "low"
        if d.get("s") == "O":
            orphan_n += 1
            wanted.append(sid)
        elif low:
            wanted.append(sid)
    blocks = []
    for sid in wanted:
        i = by_sid[sid]
        r = records[i]
        unit = r.get("unitId")
        lo = hi = i
        while lo > 0 and i - lo < 3 and records[lo - 1].get("unitId") == unit:
            lo -= 1
        while hi + 1 < len(records) and hi + 1 - i < 3 and records[hi + 1].get("unitId") == unit:
            hi += 1
        if lo == i and lo > 0:
            lo -= 1
        if hi == i and hi + 1 < len(records):
            hi += 1
        lines = []
        for w in records[lo:hi + 1]:
            loc = w.get("location") or ""
            sec = (w.get("section") or "").strip()
            where = f"{loc} section: {sec}".strip() if sec else loc
            clip = re.sub(r"\s+", " ", w.get("text") or "")[:400]
            if w["sid"] == sid:
                lines.append(f"[{w['sid']}] {where} {clip}".rstrip())
            else:
                lines.append(f"   [{w['sid']}] {where} {clip}".rstrip())
        first = decisions.get(sid) or {}
        kind = "orphan" if first.get("s") == "O" else "low confidence"
        blocks.append({"sid": sid, "kind": kind, "text": "\n".join(lines)})
    return blocks, orphan_n


def recheck_prompt(blocks, paper_map):
    body = []
    for b in blocks:
        body.append(f"({b['kind']})\n{b['text']}")
    outline = (paper_map or "").strip() or "(No document outline was made.)"
    return (
        "Recheck these orphaned assertions.\n"
        + NEARBY_RULES + "\n"
        "Use the same rules as the first pass, including the Definition rule. "
        "Do not mark a body claim supported merely because related evidence appears somewhere in the outline. "
        "Do not turn an orphan into Definition because a nearby sentence only continues a description, "
        "or because the note says it describes how something works. "
        "Definition still requires a property, capability, or purpose the claim follows from.\n"
        + GOAL_SCOPE + "\n"
        "On recheck, a list item that carries out a goal stated once in the same section may become Motivation (goal). "
        "Point w or loc at that goal, as p. N ¶ N. Do not use Definition for that link. "
        "An item that does not serve the goal stays O.\n"
        "Check an in-sentence bridge, then a nearby reason, then a goal list, before calling a sentence a mere description. "
        "A bare reference marker is never the reason text. A named source is Citation unless the sentence gives its own because or since. "
        "Inspired by is Induction or Motivation, not Association.\n"
        "You may answer S (supported: t, the actual reason words in r, and where, as p. N ¶ N, in w of at most 12 words), "
        "O (still no nearby reason and no pointer), or X (not an assertion: a leaked caption or fragment only). "
        "Do not mark a real claim X just because it is hard. "
        "A low-confidence line that is not an orphan is context: leave it out of your answer.\n"
        "Return only {\"decisions\": [...]} for the orphan lines.\n\n"
        "DOCUMENT OUTLINE:\n" + outline + "\n\n"
        "ASSERTIONS:\n\n" + "\n\n".join(body))


def accept_recheck(first, new):
    """A recheck may turn an orphan into support, keep it an orphan, or mark a caption as not an assertion."""
    if not first or first.get("s") != "O":
        return None
    s = new.get("s")
    if s == "S":
        if (new.get("t") == "Definition" and RT.weak_definition_support(new.get("r"), new.get("w"), new.get("a"))):
            return None
        out = dict(new)
        named = RT.name_suggests_phrase(out.get("a") or "") or RT.name_suggests_phrase(out.get("r") or "")
        if named:
            out["t"] = "Definition"
            out["k"] = "meaning"
            out["r"] = named
        elif out.get("t") == "Citation" and RT.bare_reference_marker(out.get("r")):
            out["r"] = RT.cited_work_phrase(out.get("r"))
        analogy = RT.analogy_span(out.get("a") or "") or RT.analogy_span(out.get("r") or "")
        if out.get("t") == "Citation" and analogy and (RT.bare_reference_marker(out.get("r")) or not RT.citation_reason_span(out.get("a") or "")):
            out["t"] = "Association"
            out["k"] = "inspiration" if re.search(r"inspir", analogy, re.I) else "analogy"
            out["r"] = analogy
        loc = (out.pop("loc", None) or "").strip()
        why = (out.get("w") or "").strip()
        if loc and loc not in why:
            why = (why + " " + loc).strip()
        if not (out.get("r") or why):
            return None
        if why:
            out["w"] = why
        return out
    if s in ("O", "X"):
        return new
    return None


RECHECK_GROUP = 6


def _recheck_group(group, paper_map, api_key, model, transport, allowed, decisions, effort=None, pace=None, effort_note=None):
    msgs = [{"role": "system", "content": system_prompt()},
            {"role": "user", "content": recheck_prompt(group, paper_map)}]
    req = [b["sid"] for b in group]
    best, problems = [], ["no answer"]
    for attempt in (1, 2):
        reply = chat(msgs, api_key, model, transport, effort=effort, pace=pace, effort_note=effort_note)
        try:
            data = parse_json(reply)
        except (json.JSONDecodeError, ValueError):
            problems = ["The answer was not valid JSON."]
            clean = []
        else:
            clean, problems = validate_decisions(data, req, allowed)
        if len(clean) >= len(best):
            best = clean
        if not problems:
            break
        if attempt == 1:
            msgs += [{"role": "assistant", "content": (reply or "")[:12000]},
                     {"role": "user", "content": "That answer has problems:\n- " + "\n- ".join(problems[:20]) +
                      "\nSend only {\"decisions\": [...]} for the orphan lines."}]
    kept = []
    for d in best:
        one = accept_recheck(decisions.get(d["sid"]), d)
        if one:
            kept.append(one)
    return kept


def recheck_groups(records, decisions):
    """Small recheck calls for these decisions. Returns (groups, orphan count)."""
    blocks, orphan_n = recheck_blocks(records, decisions)
    orphans = [b for b in blocks if b["kind"] == "orphan"]
    if not orphans:
        return [], 0
    extra = [b for b in blocks if b["kind"] != "orphan"]
    groups = []
    for start in range(0, len(orphans), RECHECK_GROUP):
        group = orphans[start:start + RECHECK_GROUP]
        if start == 0 and extra:
            group = group + extra
        groups.append(group)
    return groups, orphan_n


def recheck_orphans(records, decisions, paper_map, api_key, model=None, transport=None, known_sids=None, workers=4):
    """Second look, several small batches at once. Returns (accepted decisions, orphan_count).
    Raises JudgeError when a call itself fails, so the first pass can be kept."""
    groups, orphan_n = recheck_groups(records, decisions)
    if not groups:
        return [], 0
    allowed = {b["sid"] for g in groups for b in g} | set(known_sids or []) | {r["sid"] for r in records}
    workers = max(1, int(workers or 1))
    accepted = []
    if len(groups) == 1 or workers == 1:
        for group in groups:
            accepted.extend(_recheck_group(group, paper_map, api_key, model, transport, allowed, decisions))
        return accepted, orphan_n
    with ThreadPoolExecutor(max_workers=min(workers, len(groups))) as pool:
        futs = [pool.submit(_recheck_group, group, paper_map, api_key, model, transport, allowed, decisions) for group in groups]
        for fut in as_completed(futs):
            accepted.extend(fut.result())
    return accepted, orphan_n
