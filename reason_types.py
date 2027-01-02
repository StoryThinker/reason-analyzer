"""
Reason Analyzer - word lists.  John: safe to edit.

REASON_TYPES   : the 11 types, keywords and descriptions, based on John's
                 latest Reason Analyzer (JSX version, Nov 2026). Definition,
                 Inspection, and Motivation were tightened Nov 28, 2026 (see
                 comments); Succession wording is as John set it Nov 26.
CUES           : the words the script actually looks for.  Each type has
                 labels (shown in the report as "Reaction (habit)"), and each
                 label has the word patterns that count for it.
                 Labels in John's keyword list come first; labels marked
                 "# added" are extra everyday words added for the script.
                 A pattern ending in * matches any ending (analy* = analysis,
                 analyze, analytical).  Without *, plain plurals (-s/-es) and
                 -ed/-ing also match for words of 4+ letters.
BRIDGES        : the bridge words (from the JSX, plus John's original list).
"""
import re

# ---- From John's JSX (latest version), word for word ----------------------
REASON_TYPES = [
    (1, "Reaction", "habit, recognize, emotion, belief, duty, programming, preference, trigger, procedure, instinct, gut, reflex, error, convenience"),
    (2, "Citation", "authority, expert, ruler, origin, reference, domain, credibility, protocol, principle, law, policy, rule, consensus, hearsay"),
    (3, "Association", "network, taxonomy, hierarchy, inherit, predicate, relationship, case, analogy, equivalence, contrast, distinction, category, layer, equation, conflate"),
    (4, "Definition", "label, symbol, identity, meaning, inherent, entity, subject, concept, properties, state, axiom, mislabel, how it works, supposed to"),
    (5, "Deduction", "premises, arguments, specific conclusion, fallacy, logic, if-then, calculation"),
    (6, "Abduction", "rationalization, cherry-picking, one example, confirmation seeking, defending belief"),
    (7, "Succession", "progression, regression, decline, stage, phase, sequence, order, chain, process, cycle, prioritization, outcome"),
    (8, "Inspection", "analysis, direct observation, measurement, root cause, benchmarks, factors, chance, systems thinking, need vs actual"),
    (9, "Induction", "patterns, trends, hypothesis, testing, generalizing, scientific method, reframing, brainstorming, evaluation"),
    (10, "Motivation", "inspiration, desire, goal, volition, purpose, obligation, constraint, enabler, error preference, risk-reward, tradeoff, ethical reasons, values-based, autotelic"),
    (11, "Narration", "projects, agile, innovation, transformation, story"),
]
TYPE_NAMES = [t[1] for t in REASON_TYPES]


def chip_labels(type_name):
    """Short badge labels allowed for one reason type."""
    for _, name, kw in REASON_TYPES:
        if name == type_name:
            return [x.strip().lower() for x in kw.split(",") if x.strip()]
    return []

TYPE_DESCRIPTIONS = {
    "Reaction": "Instinctive, habitual, or emotional responses. A goal or request such as wanting someone to build or design something is Motivation, not Reaction.",
    "Citation": "Any citation or named source, including a named person who said or is saying the claim, and a named author used as the sentence subject. An explicit because or since wins when it gives another reason. An appendix, section, or table pointer is Inspection, not Citation.",
    "Association": "A likeness, contrast, or membership: like, unlike, part of, or belongs to. Inspired by is not Association.",
    # A description alone is not Definition. The reason must be a built-in property, capability, or purpose the claim follows from (John, Dec 16, 2026).
    "Definition": "A built-in property, capability, or purpose that the claim follows from: what the thing is, has, or is built to do",
    "Deduction": "Drawing specific conclusions from premises. If-then calculations count. A comparison that only uses if-then wording stays Association.",
    "Abduction": "Working backward from belief to find supporting evidence (retroduction: the belief comes first, evidence is picked to fit)",  # changed Nov 30, 2026
    "Succession": "Progression of stages in sequence, process, or cycle",  # changed by John Nov 26, 2026
    "Inspection": "Direct observation or data at a scale that fits the claim. One local story against a broad trend is not Inspection",  # Dec 17, 2026
    "Induction": "A pattern from several real instances or actual data. A vague always or never, or a made-up imagine-if, is not Induction",  # Dec 17, 2026
    "Motivation": "Goals, desires, and obligations of a person or an AI acting as an agent",  # changed Nov 28, 2026
    "Narration": "Story-driven, transformational, project-based thinking (planned initiatives or change efforts, not forecasts or projections)",
    "Undetermined": "Explicit reason found, but no type's words were found in it, so the type is undetermined (AI judging reads the sentence in context to pick one)",
}

PALETTE = ["#6366f1", "#f59e0b", "#10b981", "#ef4444", "#3b82f6",
           "#f97316", "#8b5cf6", "#14b8a6", "#ec4899", "#22c55e", "#0ea5e9"]
# Abduction (6) is bright orange #f97316 (restored Dec 4, 2026; John preferred this earlier chart color). It sits close to the #D07006 implied chip; the implied chip is drawn as an outline so the two stay distinct.
COLORS = {n: PALETTE[i] for i, n in enumerate(TYPE_NAMES)}
COLORS["Undetermined"] = "#9ca3af"

# ---- Cue words the script looks for ----------------------------------------
# label -> patterns.  Weight 2 for John's own keyword, 1 for "# added" labels
# is set automatically: a label that appears in John's keyword list counts 2.
CUES = {
    "Reaction": {
        "habit": ["habit*", "always done", "always do", "used to doing", "as usual", "routine*"],
        "recognize": ["recogni*", "familiar"],
        "convenience": ["because it was there", "because it is there", "at hand", "whatever was there"],
        "emotion": ["emotion*", "i feel", "we feel", "feel*", "felt", "afraid", "fear*", "worr*", "angry", "anger",
                    "annoy*", "upset", "excit*", "frustrat*", "happy", "sad", "scared", "nervous", "comfortable", "uncomfortable",
                    "love", "hate", "i love", "i hate", "enjoy*"],
        "belief": ["belief*", "i believe", "we believe", "believe"],
        "duty": ["duty", "duties"],
        "programming": ["programm*", "conditioned", "hardwired", "hard-wired"],
        # Keep preference here for gut liking/want (auto-score and first guess).
        # A deliberate preference made by weighing options is Motivation (tradeoff) when judged
        # (John, Dec 6, 2026); do not remove these patterns from Reaction.
        "preference": ["prefer*", "i want", "we want", "want", "wants", "i like", "we like", "people like", "likes"],
        "trigger": ["trigger*"],
        "procedure": ["procedure*", "the way we do"],
        "instinct": ["instinct*", "gut", "reflex*", "intuition", "intuitive*"],
        "error": ["error*", "mistake*"],
    },
    "Citation": {
        "authority": ["authorit*", "the board", "leadership said", "management said", "the boss"],
        "expert": ["expert*", "specialist*", "professor*", "scientist*", "doctor*"],
        "ruler": ["ruler*"],
        "origin": ["origin", "originat*", "originally"],
        "reference": ["according to", "referenc*", "cited", "cites", "source*", "research*", "study", "studies", "journal*",
                      "published", "literature", "author*", "et al", "said that", "says that", "wrote", "book",
                      # first-guess tuning (Dec 10, 2026): everyday ways of crediting other people's findings
                      "has been shown", "prior work", "previous work", "researchers", "reported by", "proposed by",
                      "introduced by", "as described in"],
        "domain": ["domain*", "field of"],
        "credibility": ["credib*", "reputable", "trusted source"],
        "protocol": ["protocol*", "standard*", "guideline*", "best practice*"],
        "principle": ["principle*"],
        "law": ["law", "laws", "legal*", "regulation*", "statute*", "required by", "requires", "compliance"],
        "policy": ["policy", "policies"],
        "rule": ["rule", "rules"],
        "consensus": ["consensus", "everyone agrees", "widely accepted", "most experts", "generally accepted", "common knowledge",
                      "poll*", "vote*", "majority", "most people", "survey*"],
        "hearsay": ["hearsay", "i heard", "they say", "people say", "rumor*", "told us", "told me"],
    },
    "Association": {
        "network": ["network*"],
        "taxonomy": ["taxonom*", "classif*"],
        "hierarchy": ["hierarch*"],
        "inherit": ["inherit*"],
        "predicate": ["predicat*"],
        "relationship": ["relationship*", "correlat*", "related to", "relates to", "tied to", "connect*", "link*"],
        "case": ["in the case of", "in this case", "case", "cases"],
        # Inspiration and analogy are Association even when a reference marker is also present (John, Dec 16, 2026).
        "analogy": ["analog*", "like a", "like an", "like the", "similar*", "just as", "same as", "compared to", "compared with",
                    "resembl*", "the way that", "comparison", "modeled on", "modelled on", "based on", "mimics",
                    "borrows from", "borrowed from", "metaphor*"],
        "equivalence": ["equivalen*"],
        "contrast": ["unlike", "not like", "differs from", "different from", "in contrast", "as opposed to", "not the same as"],
        "distinction": ["distinction", "distinguish*", "unlike", "not the same as"],
        "inspiration": ["inspired by", "inspiration"],
        "category": ["categor*", "kind of", "type of", "group of"],
        "layer": ["layer*"],
        "equation": ["equation*"],
        "conflate": ["conflat*"],
    },
    "Definition": {
        "label": ["label*", "is called", "are called", "known as", "named", "term", "terms"],
        "symbol": ["symbol*"],
        "identity": ["identit*", "who we are"],
        # first-guess tuning (Dec 10, 2026): REVIEW_GUIDE says the author's own descriptions and definitions in context
        # are Definition; these plain "X is a Y" / "X consists of Y" phrasings were missing and Definition was the most common
        # judged type that the first guess missed.
        "description": ["descri*", "is a", "is an", "are a", "is the", "consists of", "consist of", "comprises", "composed of",
                        "made up of", "contains", "involves", "includes", "represents", "denotes",
                        "in other words", "i.e.", "namely", "also known as", "aka"],
        "meaning": ["meaning*", "means", "by definition", "defin*", "refers to", "stands for", "that is to say"],
        "inherent": ["inherent*", "by nature", "intrinsic*", "essential*"],
        "entity": ["entit*"],
        "subject": ["subject"],
        "concept": ["concept*", "notion"],
        "context": ["context*"],
        "properties": ["propert*", "characteristic*", "attribute*", "feature*"],
        "state": ["state of", "the state", "a state"],
        "metaphor": ["metaphor*"],
        "axiom": ["axiom*", "self-evident"],
        "mislabel": ["mislabel*", "misnamed", "not really a"],
        "how it works": ["how it works", "how they work", "how it work*", "the way it works", "the way that it's"],  # changed Nov 28, 2026
        "supposed to": ["supposed to", "is supposed", "meant to", "is meant to"],  # changed Nov 28, 2026
    },
    "Deduction": {
        "premises": ["premise*", "if so", "it follows", "follows that", "must be", "must therefore", "necessarily",
                     "therefore", "thus", "hence", "ergo", "consequently"],
        "arguments": ["argument*"],   # "reasoning" dropped Dec 10, 2026: it is a topic word in many documents, not a sign of a deduction
        "specific conclusion": ["conclu*", "which means", "this means", "that means"],
        "fallacy": ["fallac*"],
        "logic": ["logic", "logical*"],
        "if-then": ["if we", "if you", "if they", "if it", "if the", "then we", "then it"],
        "calculation": ["calculat*", "if-then", "adds up", "equals"],
    },
    "Abduction": {
        "rationalization": ["rationaliz*", "justif*", "excuse*"],
        "confirmation seeking": ["proves", "proved", "proof that", "confirms", "confirmed", "as i said", "as i've said",
                                 "i always said", "i knew", "told you", "just shows", "of course", "obviously", "clearly"],
        "cherry-picking": ["cherry", "only the", "ignore*"],
        "one example": ["just look at", "that proves", "case in point", "obviously"],
        "defending belief": ["working backwards", "defending what", "already believe", "seeking justification"],
        "retroduction": ["retroduct*", "best explanation", "most likely explanation", "must have been", "must have"],
    },
    "Succession": {
        "progression": ["progress*", "evolv*", "over time"],
        "regression": ["regress*", "slid back", "went backward"],
        "decline": ["declin*", "aging", "erosion", "decay", "degrade", "wear down"],
        "cycle": ["cycle*", "repeats", "again each"],
        "stage": ["stage*", "step*", "milestone*"],
        "phase": ["phase*"],
        "sequence": ["sequen*", "first", "then", "next", "finally", "afterward*"],   # "before", "after", "later" dropped Dec 10, 2026: ordinary time words
        "order": ["order", "orders"],
        "chain": ["chain*"],
        "process": ["process*", "pipeline", "workflow*"],
        "prioritization": ["priorit*", "most important", "matters most"],
        "outcome": ["outcome*", "deliverable*"],   # "result(s)" moved to Inspection (direct observation) Dec 10, 2026: reported results are Inspection (REVIEW_GUIDE audit rule 1)
    },
    "Inspection": {
        # Results compared on a benchmark are Inspection (analysis) (John, Dec 6-8, 2026).
        "analysis": ["analy*", "assess*", "examin*", "investigat*", "review*", "audit*", "outperform*", "performance gap"],
        "measurement": ["measur*", "meter*", "counted", "weighed"],
        "direct observation": ["observ*", "we saw", "i saw", "noticed", "watched",
                               # first-guess tuning (Dec 10, 2026): reported results and measured numbers are what is actually observed
                               "result", "results", "%", "percent", "we measured", "in our experiments"],
        # "causality" dropped Nov 28, 2026: no bridge or cause word implies Inspection
        "root cause": ["root cause*", "underlying", "source of the problem"],
        # benchmarks = a standard or point of reference, NOT test results (John, Dec 6-8, 2026).
        # Reported results are Inspection (direct observation), or Induction (evaluation) when a testing
        # method is described; results compared on a benchmark are Inspection (analysis).
        "benchmarks": ["benchmark*", "metric*", "measur*", "baseline*", "kpi*", "cost*", "budget*",
                       "point of reference", "reference point", "yardstick"],
        "factors": ["factor*", "variable*", "driver*"],
        "chance": ["chance*", "probab*", "likel*", "odds", "risk of"],
        "systems thinking": ["system*", "feedback loop*"],
        # changed Nov 28, 2026: only when a need is compared to what is actually happening.
        # "Need" never goes in Reaction. A current need compared with what is happening ("does need") is
        # need vs actual; a future need shaping a planned choice ("will need") is Motivation (constraint) (John, Dec 6-8, 2026).
        "need vs actual": ["need", "needs", "needed", "require*", "lack*", "gap*", "shortage*"],
    },
    "Induction": {
        "trends": ["trend*", "increasing*", "decreasing*", "growing", "declin*", "keeps", "keep mentioning", "over the years"],
        "data": ["data", "evidence", "survey*", "statistic*", "figures", "sample*", "interviews", "accuracy"],   # "%" "percent" "numbers" moved to Inspection (direct observation) Dec 10, 2026: one reported number is an observation, not a pattern
        "patterns": ["pattern*", "every time", "each time", "again and again", "repeatedly", "usually", "typically",
                     "in general", "generally", "most of", "tends to", "often"],
        "scientific method": ["scientific*", "experiment*"],
        "systematic testing": ["test*", "trial*", "pilot*"],
        # changed Nov 30, 2026: location tags on the 11-reasons wheel (pattern = Investigation, hypothesis = Ideation, testing = Expectation)
        "pattern": ["pattern*", "every time", "each time", "again and again"],
        "testing": ["test it", "try it out", "we could test", "let's test", "run a test", "need more data"],
        "hypothesis": ["hypothes*", "theor*", "predict*"],
        # "for example" / "for instance" removed Dec 8, 2026 (John): an example has no default type. Judge by what it does:
        # put into practice = Succession (process); placed in a kind = Association (taxonomy); one instance as evidence =
        # Association (case); several instances pointing to a pattern = Induction (generalizing).
        "generalizing": ["generaliz*", "instances", "examples", "last time", "the last", "in the past",
                         "failed", "worked", "experience*", "happened before"],
        "reframing": ["refram*", "paradigm*", "rethink*", "new way"],
        "brainstorming": ["brainstorm*", "creativ*", "imagin*"],
        "ideation": ["ideation", "idea", "ideas"],
        "evaluation": ["evaluat*"],
    },
    "Motivation": {
        "inspiration": ["inspir*"],
        "desire": ["desir*", "wish*", "hope*", "aspir*"],
        "goal": ["goal*", "aim*", "target*", "objective*", "achieve*", "in order to", "so that", "to ensure", "ensure*",
                 "to make sure", "so we can",
                 "to achieve", "aims to", "aim to", "seeks to", "so as to", "to improve", "to reduce", "to support", "to enable",
                 "with the goal", "to allow", "to help", "cheaper", "faster", "safer", "save time", "save money", "privacy"],
        "volition": ["volition*", "choose", "choice*", "decide*", "willing*", "commit*"],
        # "designed to", "built to", "intended to" are Motivation (purpose) even when an object is the subject (John, Dec 8, 2026).
        # Definition (supposed to) stays for how an object works.
        "purpose": ["purpose*", "mission*", "vision", "meaningful", "designed to", "built to", "intended to"],
        "obligation": ["obligat*", "responsib*", "owe", "ought to",
                       # first-guess tuning (Dec 10, 2026): subject test in REVIEW_GUIDE, a person who should / has to is Motivation
                       "should", "must", "have to", "has to", "need to", "needs to"],
        # An agent choosing an option because it meets a requirement = constraint; tradeoff only when one benefit is
        # given up for another (John, Dec 6-8, 2026). Requirement cues added Dec 8; "capability" and "solution" are NOT cues.
        "constraint": ["constrain*", "limit*", "deadline*", "afford*", "requirement*", "required for", "prerequisite*",
                       "necessary for", "will need"],
        # NEW Dec 8, 2026 (John): an agent choosing an option for what it makes possible. Count only when an agent is
        # choosing; otherwise Definition (properties). constraint = must meet, enabler = makes possible, tradeoff = benefit given up.
        "enabler": ["enable*", "allows", "lets us", "makes it possible to"],
        "error preference": ["err on the side", "rather be safe", "to be safe", "to avoid", "avoid*", "to protect", "protect*",
                             "prevent*", "just in case"],
        "risk-reward": ["risk*", "reward*", "payoff", "pay off", "worth it", "worth the", "benefit*", "gain*",
                        "cheaper", "faster", "safer", "save time", "save money", "privacy"],
        # clear tradeoff signals (John, Dec 6, 2026). "in exchange for" was not requested.
        # "rather than" / "on the other hand" are hint-only (see TRADEOFF_HINTS); do not add them here.
        "tradeoff": ["tradeoff*", "trade-off*", "trade off", "on balance", "weigh*",
                     "at the cost of", "at the expense of", "comes at the expense of",
                     "requires sacrific*", "sacrific*", "balanced against"],
        "ethical reasons": ["ethic*", "moral*", "fair*", "right thing", "out of principle", "on principle", "for reasons of"],
        "values-based": ["value*", "values", "believe in", "care about", "respect*", "trust"],
        "autotelic": ["because i can", "because we can", "because it is there", "because it's there",
                      "because it was there", "because they are there", "because they're there", "because they were there"],
    },
    "Narration": {
        "projects": ["project", "projects"],
        "agile": ["agile", "sprint*", "iterat*"],
        "innovation": ["innovat*", "invent*", "breakthrough*"],
        "transformation": ["transform*", "change management", "turnaround", "journey"],
        "story": ["story", "stories", "narrative*", "storytell*", "history of", "what happened", "the time when"],
    },
}


# Definition is not "any description." The reason must name a property, capability, or purpose,
# and it must not merely restate the claim (John, Dec 16, 2026).
_DEF_SELF = re.compile(
    r"\b(describes how|defines the components|states a property|continues describ|"
    r"nearby sentence describes|only describes|describes the structure|describes its structure)\b",
    re.I,
)
_DEF_NEAR_DESCRIBE = re.compile(r"\b(nearby|adjacent|next sentence|preceding sentence)\b", re.I)
_DEF_PROPERTY = re.compile(
    r"\b(has|have|having|consists of|consist of|designed to|built to|built for|capable|capability|purpose|"
    r"in order to|so that|meant to|able to|can|supposed to)\b",
    re.I,
)
_DEF_NAMING = re.compile(
    r"\b(means|meant by|by definition|is called|are called|known as|refers to|as its name suggests|as the name suggests)\b",
    re.I,
)
_NAME_SUGGESTS = re.compile(r"\bas (?:its|the) name suggests\b", re.I)
_DEF_STOP = set("a an the and or of to in on for with by as at is are was were be it its this that these those from we our they their "
                "i you he she his her not but so if then than which who what when where how there here into also just".split())


def _def_words(text):
    return [w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if w not in _DEF_STOP]


_ANALOGY = re.compile(
    r"\b(modeled on|modelled on|based on|mimics|analogous to|borrows from|borrowed from|like a|like an|like the|like when|relate this to|compare this to|example of|compared with|compared to)\b",
    re.I,
)
_CITE_LEAN = re.compile(
    r"\b(as shown by|according to|prior work found|is well established|researchers found|previous work found)\b",
    re.I,
)


def bare_reference_marker(text):
    """A credit tag with no reason words, such as [12], (Lee, 2020), CITATION 1,2, or a short code."""
    t = re.sub(r"\s+", " ", (text or "")).strip().strip(".,;")
    if not t or len(t) > 48:
        return False
    if re.fullmatch(r"cites?(?:\s+\w+){0,8}", t, re.I):
        return True
    if re.fullmatch(r"citations?(?:\s+[\d,]+)+", t, re.I):
        return True
    if re.fullmatch(r"(?:\[\d+(?:\s*[,–-]\s*\d+)*\]|\(\d+(?:\s*,\s*\d+)*\)|\d+(?:\s*,\s*\d+)+|[A-Z]{2,}\d+)", t):
        return True
    if re.fullmatch(r"\([A-Z][A-Za-z.'\-]+(?:\s*(?:&|and)\s*[A-Z][A-Za-z.'\-]+|\s+et al\.?)?,?\s*\d{4}[a-z]?(?:,\s*p+\.\s*[\d\-–]+)?\)", t):
        return True
    return False


def cited_work_phrase(text):
    """A bare marker rewritten as the source's role, keeping its numbers."""
    raw = re.sub(r"\s+", " ", (text or "")).strip(" ,;")
    nums = re.findall(r"\d+", raw)
    if nums and re.search(r"citation|cited work|\[", raw, re.I):
        return "[" + ", ".join(nums) + "]"
    if raw and not nums:
        return raw
    if not nums:
        return "the cited source"
    return "[" + ", ".join(nums) + "]"


def name_suggests_phrase(text):
    m = _NAME_SUGGESTS.search(text or "")
    return m.group(0) if m else ""


def analogy_span(text):
    """The analogy phrase in a sentence, from 'inspired by' (and the other cues) through the clause."""
    m = _ANALOGY.search(text or "")
    if not m:
        return ""
    rest = (text or "")[m.start():]
    # An opening comparison stops at the comma: "Like a bird, the lamp finds the page."
    if m.start() <= 1 or re.match(r"^(?:it's|it is|this is|that is)\b", text or "", re.I):
        comma = rest.find(",")
        if 0 < comma < 48:
            return re.sub(r"\s+", " ", rest[:comma]).strip(" ,")
    cut = re.search(r"[.;]", rest)
    span = rest[:cut.start()] if cut and cut.start() >= len(m.group(0)) else rest
    comma = span.find(",")
    if 0 < comma < 60:
        span = span[:comma]
    return re.sub(r"\s+", " ", span).strip(" ,")


def citation_reason_span(text):
    """Words that show the claim leaning on a source, not the marker by itself."""
    m = _CITE_LEAN.search(text or "")
    if not m:
        return ""
    rest = (text or "")[m.start():]
    cut = re.search(r"[.;]", rest)
    span = rest[:cut.start()] if cut and cut.start() >= len(m.group(0)) else rest
    return re.sub(r"\s+", " ", span).strip(" ,")


def weak_definition_support(reason, why="", claim=""):
    """True when a Definition label is only a description, a restatement, or a note that a neighbor describes."""
    reason, why, claim = reason or "", why or "", claim or ""
    if _NAME_SUGGESTS.search(f"{reason} {claim}"):
        return False
    blob = f"{reason} {why}"
    if _DEF_SELF.search(blob):
        return True
    rw, cw = _def_words(reason), _def_words(claim)
    if rw and cw:
        rset, cset = set(rw), set(cw)
        if (sum(1 for w in rw if w in cset) >= 0.8 * len(rw)
                and sum(1 for w in cw if w in rset) >= 0.8 * len(cw)):
            return True
    if _DEF_NEAR_DESCRIBE.search(why) and re.search(r"\bdescrib", why, re.I) and not _DEF_PROPERTY.search(reason):
        return True
    return False

# Hint-only tradeoff phrases (John, Dec 6, 2026). These are NOT in CUES and MUST NOT
# be added to BRIDGE_HINTS: score_text and classify_reason never see them, so they
# never auto-assign Motivation. A judge may count them as Motivation (tradeoff) only
# when an agent (a person, an organization, or an AI acting as an agent) is choosing
# one option over another, never for plain contrast or description.
TRADEOFF_HINTS = ["rather than", "on the other hand",
                  # Dec 12, 2026: more tradeoff phrases from argument-mapping lists. They show contrast, not a reason, so they are
                  # neither bridges nor BRIDGE_HINTS; a judge decides.
                  "instead of", "as opposed to", "at the expense of", "in exchange for", "weighed against"]

# Labels that are John's own keywords (weight 2). Everything else is weight 1.
# A label counts as John's when it is one of his keywords or a word inside one
# (e.g. "data" is inside "starting with observations or data").
def _john_labels():
    import re as _re
    out = {}
    for _, name, kw in REASON_TYPES:
        items = [k.strip().lower() for k in kw.split(",")]
        labels = set()
        for label in CUES.get(name, {}):
            if any(label == it or _re.search(r"\b" + _re.escape(label) + r"\b", it) for it in items):
                labels.add(label)
        out[name] = labels
    return out
JOHN_LABELS = _john_labels()

# Very common words: they still count, but only half as much.
WEAK_PATTERNS = {"first", "then", "next", "before", "after", "later", "finally", "result", "results", "need", "needs", "needed",
                 "case", "cases", "like a", "like an", "like the", "state of", "the state", "a state", "subject", "value*",
                 "values", "trust", "respect*", "keeps", "often", "usually", "cost*", "budget*", "the last", "failed", "worked",
                 "choose", "choice*", "decide*", "commit*", "test*", "pilot*", "idea", "ideas", "feel*", "want", "wants",
                 "the board", "told us", "told me", "order", "orders", "term", "terms", "named", "impact*", "effect*",
                 "review*", "standard*", "source*", "author*", "book", "limit*", "gain*", "benefit*", "target*", "aim*",
                 "link*", "connect*", "system*", "process*", "concept*", "context*", "feature*", "descri*", "measur*",
                 # first-guess tuning (Dec 10, 2026): common topic words that fired far more often than they were right
                 "policy", "policies", "rule", "rules", "procedure*", "belief*", "believe", "routine*", "recogni*", "habit*",
                 "is a", "is an", "are a", "is the", "should", "must", "has to", "have to", "need to", "needs to"}

# Words that should NOT trigger a cue when they appear in this phrase.
CUE_EXCEPTIONS = {
    "order": ["in order to", "in order for"],
    "like": ["would like", "looks like", "seems like", "feel like", "sounds like"],
    "state": ["united states", "state that", "states that", "stated"],
    "then": ["and then", "since then", "back then", "until then", "by then"],
    "first": ["at first"],
    "should": [],
    # A negated cue such as "not meant to" does not make a sentence Definition (supposed to) (John, Dec 8, 2026).
    "meant": ["not meant to", "never meant to", "isn't meant to", "aren't meant to", "wasn't meant to", "weren't meant to"],
    "supposed": ["not supposed to", "never supposed to", "isn't supposed to", "aren't supposed to"],
    # "will need" is a future need shaping a planned choice: Motivation (constraint), not need vs actual (Dec 8, 2026)
    "need": ["will need", "will not need", "won't need"],
    # requirement cues belong to Motivation (constraint), not Inspection (need vs actual) (Dec 8, 2026)
    "require": ["requirement", "requirements", "required for"],
}

# ---- Bridge words (from the JSX) -------------------------------------------
# John's original prompt list, kept word for word for the record. "I believe" and "I think" in it are NOT used as bridges.
JOHN_BRIDGE_WORDS = ("because, since, due to, given that, as a result of, in light of, illustrated by, demonstrated by, "
                     "therefore, consequently, based on, considering that, which means, so, thus, hence, for this reason, "
                     "this is why, as shown by, evidenced by, supported by, I feel, I want, I believe, I think, for ethical "
                     "reasons, for moral reasons, out of principle, on principle, for reasons of, in order to, so that, "
                     "to ensure, to avoid, to protect")
EXPLICIT_BRIDGES = {
    "strong": [
        "because", "because of", "therefore", "thus", "hence", "consequently", "accordingly", "ergo",
        "as a result", "as a result of", "as a consequence", "for this reason", "for that reason", "for these reasons",
        "which means", "this means", "that means", "it follows that", "that is why", "that's why", "which is why", "this is why",
        "in conclusion", "given that", "seeing that", "considering that", "inasmuch as", "now that",
        "due to", "owing to", "on account of", "in view of", "in light of", "by virtue of",
        "based on", "on the basis of", "on the grounds that", "for the reason that", "the reason is",
        "so that", "in order to", "evidenced by", "as evidenced by", "as shown by", "demonstrated by",
        "illustrated by", "supported by", "proves that",
        # explicit-reason pass v2 (Dec 12, 2026): bridge terms from argument-mapping lists (premise indicators, then conclusion indicators)
        "as indicated by", "as proven by",
        "requires that", "demands that", "obliges", "compels",
        "we can conclude that", "we conclude that", "i conclude that", "it can be inferred that", "we may infer",
        # John's original list (prompt) - added to the matcher here
        "i feel", "i want", "i like", "i hate", "i love", "i prefer",
        "for ethical reasons", "for moral reasons", "out of principle", "on principle", "for reasons of",
        "to ensure", "to avoid", "to protect",
    ],
    "medium": [
        "this shows", "which shows", "this suggests", "implies", "suggests that", "indicates that",
        "leads to", "results in", "insofar as", "thanks to",
        # "i believe" and "i think" are NOT bridges (John, Nov 26 2026): a claim with only these stays unsupported.
        "according to",                                   # added
        "for example", "for instance", "such as when",    # added: an example offered as support
        "research shows", "studies show", "data show", "data shows", "the data show", "evidence shows",  # added
        "as seen in", "as we saw", "as shown in", "as noted by", "as stated by",                        # added
        "the reason being", "that's because", "this is because", "because of this",                   # added
        # explicit-reason pass v2 (Dec 12, 2026)
        "judging from", "judging by", "follows from", "can be inferred from", "may be inferred from",
        "constrained by", "limited by",                    # a constraint named as the reason; no type hint (judged reports tag these Inspection or Definition as often as Motivation)
        "this demonstrates that", "which demonstrates that", "this entails that", "which entails that",
        "leading to the conclusion that",
    ],
    # "in that" and "after all" are guarded in analyzer_core.bridge_context_ok ("in that room" and "after all this time" are not bridges)
    "ambiguous": ["as", "so", "since", "given", "considering", "in that", "after all"],
}
CONCLUSION_BRIDGES = ["therefore", "thus", "hence", "consequently", "accordingly", "ergo", "in conclusion", "it follows that",
                      "as a result", "as a consequence", "for this reason", "for that reason", "for these reasons", "this is why",
                      "that is why", "that's why", "which is why",
                      "we can conclude that", "we conclude that", "i conclude that", "it can be inferred that", "we may infer"]
# Bridges where the REASON comes BEFORE the bridge (the claim follows it).
REASON_BEFORE = set(CONCLUSION_BRIDGES) | {"so", "which means", "this means", "that means", "this shows", "which shows",
                                           "requires that", "demands that", "obliges", "compels",
                                           "this suggests", "implies", "suggests that", "indicates that",
                                           "because of this",  # added
                                           "this demonstrates that", "which demonstrates that", "this entails that", "which entails that",
                                           "leading to the conclusion that"}
# Bridges that by themselves hint at a type (small nudge, used when no other word decides).
# Do not add TRADEOFF_HINTS ("rather than", "on the other hand") here: they must not
# auto-assign Motivation (John, Dec 6, 2026). "i prefer" stays Reaction (preference);
# a deliberate preference by weighing options is judged Motivation (tradeoff) by hand.
BRIDGE_HINTS = {
    "i feel": ("Reaction", "emotion"), "i want": ("Reaction", "preference"), "i like": ("Reaction", "preference"),
    "i hate": ("Reaction", "emotion"), "i love": ("Reaction", "emotion"), "i prefer": ("Reaction", "preference"),
    "in order to": ("Motivation", "goal"), "so that": ("Motivation", "goal"), "to ensure": ("Motivation", "goal"),
    "to avoid": ("Motivation", "error preference"), "to protect": ("Motivation", "error preference"),
    "for ethical reasons": ("Motivation", "ethical reasons"), "for moral reasons": ("Motivation", "ethical reasons"),
    "out of principle": ("Motivation", "ethical reasons"), "on principle": ("Motivation", "ethical reasons"),
    "therefore": ("Deduction", "premises"), "thus": ("Deduction", "premises"), "hence": ("Deduction", "premises"),
    "ergo": ("Deduction", "premises"), "it follows that": ("Deduction", "premises"), "consequently": ("Deduction", "premises"),
    "which means": ("Deduction", "specific conclusion"), "this means": ("Deduction", "specific conclusion"),
    "that means": ("Deduction", "specific conclusion"), "in conclusion": ("Deduction", "specific conclusion"),
    # "due to" / "because of" / "as a result" / "leads to" no longer auto-type Inspection (changed Nov 28, 2026)
    "evidenced by": ("Induction", "data"), "as evidenced by": ("Induction", "data"), "as shown by": ("Induction", "data"),
    "demonstrated by": ("Induction", "data"), "this shows": ("Induction", "data"), "which shows": ("Induction", "data"),
    "illustrated by": ("Association", "case"), # "for example" / "for instance" have no default type (removed Dec 8, 2026, John)
    "research shows": ("Citation", "reference"), "studies show": ("Citation", "reference"), "data show": ("Induction", "data"),
    "data shows": ("Induction", "data"), "the data show": ("Induction", "data"), "evidence shows": ("Induction", "data"),
    "as noted by": ("Citation", "reference"), "as stated by": ("Citation", "reference"), "as seen in": ("Association", "case"), "according to": ("Citation", "reference"), "supported by": ("Citation", "reference"),
    # "based on" names an analogy or a model something follows, so it is Association (John, Dec 16, 2026).
    "based on": ("Association", "analogy"),
    "proves that": ("Abduction", "confirmation seeking"),
    # explicit-reason pass v2: a conclusion drawn from stated premises is Deduction. No hints for the other new bridges:
    # a bridge that does not clearly signal one type leaves the type to the reason's own words (or Undetermined).
    "we can conclude that": ("Deduction", "specific conclusion"), "we conclude that": ("Deduction", "specific conclusion"),
    "i conclude that": ("Deduction", "specific conclusion"), "it can be inferred that": ("Deduction", "specific conclusion"),
    "we may infer": ("Deduction", "specific conclusion"), "this entails that": ("Deduction", "specific conclusion"),
    "which entails that": ("Deduction", "specific conclusion"),
}

STORY_PHASES = ["Ideation", "Expectation", "Affirmation", "Automation", "Disruption", "Investigation"]
