# Reason Analyzer: Review Guide (judged review)

This guide is for the reviewer: a person, or the AI judging step (which sends this guide to Grok with every batch).
It explains how to judge every sentence the way John Lewis's earlier Reason Analyzer did. In that version the 11 type
**descriptions are the logic** and the keywords are **only examples**. Follow it the same way every run so results stay comparable.

The type names, descriptions and keywords live in `reason_types.py`. They match John's earlier version word for word,
with one deliberate change: John changed the **Succession** description (Nov 26, 2026) to "Progression of stages in
sequence, process, or cycle". Later rule changes are dated in this guide.

## 1. Workflow
With a Grok API key, the browser page (`app.py`) or `python3 reason_analyzer.py FILE --judge` does all of these steps for you.
To judge by hand instead:
1. `python3 reason_analyzer.py FILE`
   This writes the free explicit-reason report plus `reports/<name>/review/batch_XX.md`.
2. Read each batch file in order. Every numbered line that is not indented, like `[12] Sentence text.`, needs exactly one decision.
   (The free pass never shows its own guess, so every sentence is judged fresh.) Indented `skipped` lines are context. Judge them only if one is really a claim (give it S or O).
3. Save the decisions for batch NN as `reports/<name>/review/decisions/batch_NN.json` (format in section 5).
4. `python3 reason_analyzer.py merge reports/<name>/<name>_analysis.json reports/<name>/review/decisions`
   This recounts everything and writes `<name>_ai_judged_report.pdf` and `_judged_analysis.json` (add `--csv` for the sentence-by-sentence
   spreadsheet `_judged_sentences.csv`).
   The merge lists any sentence ids that have no decision. Fix those and run merge again until it reports 0 missing.
   Always merge into the first-pass `<name>_analysis.json`, not the judged one.

For long documents, work one batch at a time; about 110 sentences per batch is the default (`--batch-size`).

**Short contrast claim.** When one sentence makes a short summary or contrast claim ("X is not the same as Y", "X is more than Y") and the next sentence gives the concrete details, pair that next sentence as the reason and keep both out of the orphan list.

**Built-in goal phrase.** "Seeking X around Y", "seeking X for Y", "in response to Y", and "dedicated to Y" inside one sentence are Motivation. Do not drop them as orphans or as self-support.

**Mechanism steps.** In a step-by-step description ("First, the sensor reads the signal...", "At each cycle, the controller updates its state..."), link each step as **Succession** to the prior step. Do not repeat the sentence as its own reason.

**Implied because.** When two adjacent sentences sit in the same paragraph, especially short statements with no bridge word, check whether inserting "because" between them makes natural sense and whether the second sentence genuinely explains why the first holds. If it does, pair the second sentence as the implied reason for the first and keep both out of the orphan list. Do not pair unrelated neighbors or contrasting opinion pairs, such as "Experts should be trusted." followed by "And experts should also be questioned."

**If-then claims.** "If <conditions>, then <derived consequence>" is Deduction when the consequence follows from the stated premises, including hours, budget, or logic calculations.

**Sequence lead-in.** "Here is the sequence I propose for a pilot." followed by "First, ..." is Succession, or a sequence lead-in. It is never Induction.

**Named study.** A sentence that names a specific external study, benchmark, or report as its backing is Citation. Do not drop it as self-support.

**Local observation.** A single local or anecdotal observation offered to dismiss a broad trend, to defend a view already held, is Abduction, not Inspection.

**Multi-speaker transcripts.** A different speaker's adjacent turn may support a claim only when that turn explains why the claim is true, such as finishing the other person's sentence. A reply, rebuttal, disagreement, or feeling is not a reason. Show that speaker's name after the reason.

**Informal source.** "I heard on TV that a researcher said...", "My neighbor told me...", and "My cousin agrees with me..." are Citation. Name the full source phrase as the reason, and show only the claim as the assertion. A claim is never its own reason.

## Cycle positions
Association, Definition, and Deduction stay inside Affirmation: they work from what is already known, without gathering new evidence. Inspection stops in Investigation: it reports what was observed. A broader pattern, hypothesis, or new design is Induction. Abduction starts from a held belief and works backward; looking only for data that fits that belief is cherry-picking. Motivation starts from a goal or design purpose. Succession is an ordered procedure leading to an outcome, not a numbered talking point. Narration is a full story arc.

## High-priority checklist
Apply these before the longer rules. They apply to every model, including grok-4.3 and grok-4.7.

1. **Pre-orphan check.** Before marking any sentence `O` (orphan), check three things:
   (a) explicit bridges, including "due to", "for", "to", and "in other words";
   (b) superscript or parenthetical citations (such as ¹⁰, ³, [12], or (Author, Year));
   (c) nearby support: the same paragraph, or the sentence immediately before or after, even across a paragraph break. Farther support counts only with an explicit pointer, or for an Introduction or Conclusion or Discussion claim supported by the results.
   If any of these is present, the sentence is not an orphan.
   A negated reason is never the chosen reason. "Not because", "not since", "not for", "not out of", "rather than because", and "it isn't that" set a clause aside. Use the affirmed clause after "but because", "rather because", or the matching "but" phrase. Made-up: "We take the longer path not because it is short, but because the bridge is closed." The reason is "the bridge is closed".
   A sentence with its own because, since, so that, or therefore reason stays supported even when another claim also uses that sentence.
   WHY must say why this reason fits this claim, using words from the reason or the claim. Do not put a page, paragraph, or timestamp in WHY.
   A claim is never its own reason. A bare "Because ..." line is not the assertion.
   "We climb it because it is there" is Motivation (autotelic). "I used the pen because it was there" is Reaction (convenience). "We chose the simpler tool because it's easier to support" is Motivation (tradeoff). A generic line such as "the reason is the support given for this claim" is not enough.
   The arrow follows the word order. A verb such as require, demand, oblige, compel, force, call for, or lead to can take an object, as in "require us to". The subject before that verb is the reason, so the arrow points up. If the reason starts before the claim, the arrow points up. A leading when, whenever, or once clause is a reason that comes first. So is the wording before "requires that", "demands that", "obliges", or "compels".
2. **No lazy reason placeholders.** Never write "given in the assertion itself" (or similar filler) in the `r` (reason) field, and never leave `r` empty. `r` must be the actual reason words, a cited reference, or the evidence location (for example the result at `p. N ¶ N` from the document outline).
3. **No truncation or mid-phrase splits.** Quote the complete assertion (`a`) and the complete reason (`r`). The report wraps long lines. Do not truncate them with "…" or "...", and do not split in the middle of a phrase.
4. **Drop leaked figure or table captions.** If a line is a figure or table caption fragment, or garbled caption text, mark it `X` (not an assertion) rather than `O` (orphan).

## Document outline and judging tiers
Judging has three depths. The default run uses Analyze, then Theorize. Recognize stays off unless someone turns it on.

1. **Outline first (planning pass).** Before any sentence is judged, one short call reads the document and returns a compact outline: the main thesis, each section's main claims with their locations (`p. N ¶ N`), and where the evidence or results for those claims sit. For a conversation, the outline names topics and each speaker's main points instead. The outline is kept with the run, so a later review does not have to make it again. It is included with every judging batch.
2. **Nearby support, a pointer, or an introduction or conclusion claim.** A prior sentence counts only when "Claim, because Prior Sentence" genuinely explains why the claim holds. A poetic or narrative line that only continues the scene is not a Definition reason. Each numbered sentence is shown with the sentence just before it and the sentence just after it, even across a paragraph break. Nearby means the same paragraph, or the sentence immediately before or after, even across a paragraph break. Support farther away counts only when the text explicitly points to it, for example "see Section 4", "as shown in Table 2" or "Fig. 3", "in our experiments", "below", or "as discussed earlier". The WHY (`w`) says where, as `p. N ¶ N`. Claims in the Introduction, and claims in the Conclusion or Discussion summary, may be supported by results or evidence elsewhere in the document, because readers expect that. Again the WHY says where. A claim in the body with no nearby reason and no pointer stays an orphan, even if the outline shows related evidence elsewhere, unless it is one item in a list that carries out a goal stated once for that list (goal-scoped support, below). The section of each sentence is shown on its batch heading.
3. **Analyze (default).** The chosen model judges every assertion in its batch, with the outline and the section name in view. Keyword guesses are not shown. Each decision stays compact: status, a short type code, the bridge span, the complete reason span, a location when needed, and a WHY of at most about 12 words.
4. **Theorize (orphan recheck).** After that pass, only assertions judged Orphan, plus any marked low confidence (`c`: `"low"`), are sent again. The recheck uses the same nearby, pointer, and introduction or conclusion rules. It does not mark a body claim supported merely because the outline mentions related evidence. It may turn an Orphan into Supported, with a reason and a location, keep it an Orphan, or mark leaked caption text as `X`. It does not change a supported assertion. Several small recheck batches run at once. If the recheck cannot finish, the first pass stands.
5. **Recognize (off by default).** When this is turned on, a sentence with a clear explicit bridge word or a citation keeps the keyword-rule result and is not sent to the model. Leave it off for a normal report.

## 2. Stage 1: is it an assertion, and is it supported?
An **assertion** is a statement of fact, claim, or position: what someone thinks or believes.
- Not assertions (decide `X`): questions, greetings and filler ("Right.", "Sorry, I was on mute."), headings, figure or table
  fragments, citations or reference entries on their own, and pure instructions or procedural talk with no claim.
- **Narrating personal activity is not an assertion** (John, Nov 28, 2026). Logistics, screen-sharing talk, scheduling,
  reading list items aloud, and lines such as "I'll open the file now", "give me a second to find that slide", or "I'll share my notes later" (made-up examples) are `X`,
  not orphans.
- **Spoken text is credited to the speaker** (John, Nov 28, 2026), including an AI review or a document read aloud. Keep it
  simple: the person who said it is the speaker of the assertion.
- **Supported (`S`)**: a reason is connected to the claim, either
  - **explicitly**, with a bridge word (because, since, therefore, so that, in order to, due to, according to, for example…), or
  - **implicitly**, with no bridge word, when a nearby sentence by the same speaker plainly gives the reason or evidence
    (e.g. "Let's hold the workshop indoors. Rain is in the forecast." — made-up example). Count implied support.
    Put the supporting sentence's id in `rs`. That sentence is then counted as the reason, not as a separate claim.
  - In papers, a cited source "(Author, Year)" or a quoted authority counts as support. It is typed Citation only when the
    claim rests on that source's authority (see "Citation only when…" below).
- **Orphaned (`O`)**: a claim with no reason anywhere nearby.
- **"I think …" / "I believe …" are NOT bridges** (John, Nov 26, 2026). A claim whose only support is "I think" stays `O`,
  unless something else in it or next to it gives a reason.
- "I feel / I want / I like / I hate / I love / I prefer" DO count as a reason of the **Reaction** type (a rule from the earlier version).
- A sentence that only gives the reason for another claim is `R` with `"of": <claim sid>`, or listed in that claim's `rs`.
- Each assertion appears once. Never list the same claim as both S and O.
- Concluding statements (therefore…, thus…, so…, in conclusion…) are usually the main point. Never skip them.

## 3. Stage 2: which type is the reason? (judge by the DESCRIPTION; keywords are only examples)
| Type | Description (the logic) | Keywords (examples only) |
|---|---|---|
| Reaction | Instinctive, habitual, or emotional responses | habit, recognize, emotion, belief, duty, programming, preference, prefer, want, like, trigger, policy, procedure, rule, instinct, gut, reflex, error, I feel, I want, I like, I hate, I love |
| Citation | Any citation or named source. An explicit because or since wins when it gives another reason. Citation appeals to established authority without investigating or testing. | authority, expert, reference, according to, prior work, law, consensus |
| Association | A static likeness or membership: like, part of, or belongs to. Inspired by is not Association. | connection, analogy, like, similar, part of, belongs to |
| Definition | A built-in property, capability, or purpose that the claim follows from: what the thing is, has, or is built to do. A description by itself is not this type | label, symbol, identity, meaning, inherent, properties, supposed to |
| Deduction | Drawing specific conclusions from premises | premises, arguments, specific conclusion, fallacy |
| Abduction | Working backward from belief to find supporting evidence | working backwards from a belief to find supporting evidence, retroduction, seeking justification for pre-existing conclusion, defending what you already believe, cherry-picking evidence, confirmation seeking, rationalization |
| Succession | Progression of stages in sequence, process, or cycle | progression, stage, phase, sequence, order, chain, process, prioritization, outcome |
| Inspection | Analysis through direct observation, factors, and benchmarks against what is actually happening | analysis, direct observation, root cause, benchmarks, factors, chance, systems thinking, need vs actual |
| Induction | Data patterns to form hypotheses and generalizations | trends, starting with observations or data, forming patterns from instances, scientific method, systematic testing, developing hypothesis from evidence, generalizing from specific cases, pattern questions, reframing, creative brainstorming, ideation, data and hypothesis and test, evaluation |
| Motivation | Goals, desires, and obligations of a person or an AI acting as an agent | inspiration, desire, goal, volition, purpose, obligation, constraint, err on the side of, rather be safe than sorry, risk-reward, tradeoff, ethical reasons, values-based |
| Narration | Story-driven, transformational, project-based thinking | projects, agile, innovation, transformation, story |

Judge **the reason**, not the claim. Ask: *what kind of support is being offered?*


## No bridge word implies a reason type (John, Nov 28, 2026)

**No bridge word always implies a specific type of reason.** "Because", "so", "therefore", "so that", and the rest
only join a reason to a claim. The type is decided by *what kind of support is being offered*, not by the bridge.

Ask what the reason is doing, using John's questions:

| What the support is saying | Type |
|---|---|
| What it *is*, *has*, or *is built to do*, and the claim follows from that | **Definition** (property, capability, or purpose). A description with no such link is not Definition |
| What it logically *could be* | **Deduction** (a conclusion from stated premises); or, by context, **Induction** (a hypothesis or generalization from observations/data) or **Abduction** (working backward from a belief already held to find support) |
| What I *want* (a preference or gut want, without a deliberate goal) | **Reaction** (want, preference, emotion) |
| What I *want it to be* (a goal, purpose, or desired future state) | **Motivation** (goal, purpose, desire) |
| The claim is my emotional response ("makes me angry/happy/afraid"), even if the reason names someone's goal | **Reaction** (emotion) |
| A wanted goal I act on | **Motivation** (goal, purpose) |
| What it *appears to be* (what is seen or observed in this case) | **Inspection** (direct observation) |
| What it *should be* | See the subject test below: **Motivation** if a person or agent has to or should; **Definition** (description) if an inanimate object and how it is supposed to work; **Inspection** (benchmark, need vs actual) only when that should-be is compared to what is actually happening |

**Subject test for should / have to / need** (John, Nov 28, 2026):
- When the subject is "I" or any person (or an AI acting as an agent), "have to", obligation, or "should" is **Motivation**
  (the agent's want, goal, or obligation).
- When the subject is an inanimate object, describing how it works or what it should be doing is **Definition** (description).
- If that should-be is compared against what is actually happening, it is **Inspection** (benchmark, need vs actual).
- The earlier line "need/should standard = Inspection" now applies only when a should-be or need is compared to what is
  actually happening.

**Cause is not automatically Inspection.** A "because" or "so" that names a cause still has to be typed by the kind of
support: a look at what is actually happening in this case, or a should-be compared to actual → Inspection; a conclusion
that follows from a premise → Deduction; a pattern from several cases or data → Induction; a goal or obligation of an
agent → Motivation; a built-in property, capability, or purpose the claim follows from → Definition. A description by itself is not Definition.

The official descriptions and keyword lists for Definition, Inspection, and Motivation in `reason_types.py` were tightened
on Nov 28, 2026 to match these rules. Succession wording is unchanged (John, Nov 26).

Close calls (from the earlier version's instructions, word for word in meaning):
- **Abduction vs Induction.** ABDUCTION already holds a belief and works backwards to find support (rationalization,
  cherry-picking). INDUCTION starts with observations and works forward to a hypothesis (discovery, pattern-building).
- **Inspection vs Induction.** INSPECTION analyzes within an existing framework (root cause, systems thinking,
  benchmarking). INDUCTION goes beyond the paradigm (reframing, ideation, a hypothesis from scratch, a paradigm shift).
- **Reaction vs Motivation.** REACTION is instinctive, automatic or emotional: preferences and wants without deliberate
  reasoning. MOTIVATION is thoughtful and deliberate: weighing goals, constraints, tradeoffs, risk-reward.
  **Emotion-driven claim vs a wanted goal** (John, Nov 28, 2026): when the claim is the speaker's emotional response
  ("makes me angry/happy/afraid"), the type is **Reaction** even if the reason names someone's goal or purpose.
  A wanted goal the speaker acts on is **Motivation**.
  **Three-way distinction (Automation habit or Disruption reflex, vs a mindful goal, vs no reason).**
  Keep the rules above. Use this split when the sentence could be any of the three:
  - **Reaction (Automation habit / Disruption reflex).** Driven by immediate emotion, reflex, defensiveness, ego-protection, a focus on winning or clapping back, assumed bad intent, blame-shifting, disproportionate pushback, or a rigid habit ("how we always do it"). An exclamation point paired with emotional, defensive, or emphatic wording is a strong cue for **Reaction**. A factual exclamation (for example, "We hit 98% accuracy!") is just emphasis: judge it on its actual reason. When a speaker uses profanity, swearing, or a coarse expletive to vent, dismiss something, or back up a claim emotionally, classify it as **Reaction**. If the sentence also gives a genuine explicit reason, such as data or evidence after "because", that explicit reason wins.
  - **Motivation (mindful goal / value / tradeoff).** A deliberate, reflective choice aligned with a stated goal, value, tradeoff, or constructive future outcome. It is open to context and the bigger picture, not a heat-of-the-moment reflex.
  - **Orphan (`O`, no reason given).** A bare claim, opinion, or wish with no explicit or implied reason, no reactive reflex or habit, and no deliberate goal or purpose attached (for example, "This is a promising direction" with nothing supporting it).
  "Want" stays **Reaction**. "Need" never goes in **Reaction**. "Err on the side of" and "rather be safe than sorry" stay **Motivation**.
- **Tradeoff (John, Dec 6, 2026).** A deliberate choice by an agent (a person, an organization,
  or an AI acting as an agent) between named options, giving something up or balancing one
  option against another, is **Motivation** (tradeoff). Clear signals include "at the cost of",
  "at the expense of", "comes at the expense of", "sacrifice" / "requires sacrificing",
  "balanced against", "on balance", and "tradeoff". "Rather than" and "on the other hand" are
  hints only: they count as tradeoff when the agent is choosing one option over another, never
  for plain contrast or description. They do not auto-assign Motivation, and the implied-type
  bridge map must not force them to Motivation.
  Example: "They need to start small, build rather than buy, and be selective" → **Motivation** (tradeoff).
  Example (made up): "The brochure lists the garden club and the chess club, showing different interests rather than ranking them." → not a tradeoff (plain contrast).
  A deliberate preference made by weighing options ("we prefer X over Y because of cost") is
  **Motivation** (tradeoff). A gut liking or want, without that weighing, stays **Reaction** (preference).
  Do not remove preference from Reaction.
  When a "should" or "need to" sentence for an agent is really a choice between named options,
  prefer **Motivation** (tradeoff) over obligation.

**Audit rules (John, Dec 6–8, 2026).** Approved after John's review of the Dec 6 accuracy audit.
1. **Inspection (benchmarks)** is a standard or point of reference, not test results. Reported results are
   **Inspection (direct observation)**, or **Induction (evaluation)** when a testing method is described. Results compared
   on a benchmark are **Inspection (analysis)**. Example: "HRM outperforms much larger models on ARC" → Inspection (analysis);
   "The results are impressive" → Inspection (direct observation).
2. **"For example" / "for instance" has no default type.** Judge by what the example does: showing how something is put into
   practice → **Succession (process)**; placing it in a kind → **Association (taxonomy)**; a single instance as evidence →
   **Association (case)**; several instances pointing to a pattern → **Induction (generalizing)**. When the example only
   repeats the claim before it with another supporting sentence, count the claim once (the example becomes a reason of it).
3. **Captions are always skipped**, even when they make a claim (Figure/Table captions and their panel text, "Left: …",
   "Right: …", "(a) …").
4. **Constraint vs tradeoff.** An agent choosing an option because it meets a requirement is **Motivation (constraint)**
   ("we chose these models because they allow access to the thinking tokens"; "a critical requirement for our analysis").
   **Tradeoff** only when one benefit is given up for another.
5. Requirement cues for **Motivation (constraint)**: "requirement", "required for", "prerequisite", "necessary for".
   "Capability" and "solution" are not cues.
6. **"Want" stays Reaction. "Need" never goes in Reaction.** A current need compared with what is happening ("does need") is
   **Inspection (need vs actual)**; a future need shaping a planned choice ("will need") is **Motivation (constraint)**.
7. **"Designed to", "built to", "intended to"** are **Motivation (purpose)** even when an object is the subject ("HRM is
   designed to…"). **Definition (supposed to)** stays for how an object works. A negated cue such as "not meant to" does not
   make a sentence Definition (supposed to); type it by what the sentence does (e.g. Definition (properties)).
8. **One data point:** stays **Induction (hypothesis)** while hedged ("suggests", "may"); becomes **Abduction (one example as
   proof)** once stated as established ("HRM autonomously discovers an organizational principle…").
9. **Motivation (enabler)** (new keyword): an agent choosing an option for what it makes possible. Cues: enable*, allows,
   lets us, makes it possible to. Count it only when an agent is choosing; otherwise **Definition (properties)**.
   Constraint = must meet; enabler = makes possible; tradeoff = a benefit given up.
10. **Succession vs Narration.** Shared sequence cues (first, then, next, after that), even across several sentences, are
    **Succession** when the order is doing the explaining, and **Narration (story)** when it is not.
11. **Restated reason = a repeat (John, Dec 8, 2026, 12:27 PM).** If the support only rewords the claim (often with
    "in other words", "thus", a summary sentence, or no bridge word), the row is unsupported: mark it `O` with a note that
    it is a repeat. If the support adds something new, such as a definition, a consequence, data, or a cause, it keeps its
    reason. A restatement is just restating, not claiming authority: a citation attached to an "in other words" sentence
    does not make the restated claim Citation. Scope: this applies to support given by another sentence or by a bridged
    clause. It does not undo the standing rule that an author's own description, definition, plan, or reported
    observation is supported by its type (the `r` field written for such a row is a summary, not separate support).
    Examples: "This establishes effective governance…" supported only by "This process, called harness engineering,
    establishes and ensures effective governance…" → repeat; "In other words, personal assistants must undergo continual
    training by humans… (Wilson & Daugherty, 2018)" restating the sentence before → repeat; "…davinci-002 solved 70% of ToM
    tasks…" in the abstract, supported only by the results sentence giving the same 70% → repeat. Kept: "In other words, it
    falls into the category of models that can simulate any Turing machine, overcoming the limitations of standard
    Transformers" (adds a consequence).

More house rules, added so every run stays consistent:
- Someone else's statement used as support (a manager, the board, a researcher, "they told us") → **Citation** (authority,
  hearsay, reference).
- A rule, policy or law as support: **Citation** (law, rule-as-authority) when it is pointed to as an outside authority,
  **Reaction** (policy, habit) when it is just "how we always do it".
- A past event, a case story, or "what happened at X" → **Narration** if it is told as a story or a transformation;
  **Association** (case) if it is used as a comparable case.
- Survey results, numbers, trends, "every time…", "exit interviews keep mentioning…" → **Induction** (data, trends).
- A cost, benchmark (a standard or point of reference, not results; Dec 8, 2026), or factor may still point to **Inspection** (benchmarks, need vs actual). A cause does **not**
  automatically make it Inspection: type it by the kind of support (see "No bridge word implies a reason type" above).
- "So that…", "in order to…", "to avoid…", values, ethics, risk-reward → **Motivation** (what an agent wants it to be).
  "Have to", "should", or "need" follow the subject test above, not this line alone.
- "If A then B; A, so B", or a conclusion that follows from stated premises → **Deduction** (what it logically could be).
- What a term means, or a built-in property, capability, or purpose the claim follows from → **Definition** (John, Dec 16, 2026). A description alone is an assertion, not a Definition reason. Stages in sequence, process, or cycle → **Succession**.
- The topic of the text does not decide the type. A paper about stories is not all Narration.
- **Keyword** (`k`): optional. A short word, ideally from that type's keyword list (e.g. habit, law, consensus, data,
  root cause, goal). It shows in the report as "Citation (law)".

More house rules for papers and reports (revised Nov 26, 2026 after John's feedback on the JIM paper):

**Judge in context, never one sentence in isolation** (how John's earlier version worked).
- **Documents:** the logical context is the **paragraph**, plus the paragraphs just before and after. The batch files group
  sentences under their `## p. N, ¶M` heading; read the whole group (and its neighbors) before deciding any one sentence.
  Ask: what is this paragraph doing (defining a model, walking through stages, arguing a point, quoting a source)?
- **Transcripts:** there are no paragraphs. The context is the **surrounding turns**: the same speaker's turn plus the turns
  just before and after (what was asked, what is being answered or pushed back on).
- You still give one decision per sentence, but every decision must make sense for the paragraph or exchange it sits in.
- Page references (`p. N`) are kept for documents in every section of the report.

**A reference marker only credits a source** (John, Dec 16, 2026). It is **Citation** only when the claim leans on that source's authority or findings ("as shown by", "according to", "prior work found", "is well established") and the sentence states no other reason. If the sentence or the nearby text gives its own reason, label that reason. "Like X", "part of", and "belongs to" are **Association**. "Inspired by" is not Association: use **Induction** when a pattern from prior work or nature is turned into a new design, or **Motivation** when the sentence is framed around a goal. Never print a bare marker, such as a short code or "[12]" alone, as the reason text. Quote the real reason phrase. Made-up: "The desk lamp is Northstar [12], which is inspired by an old library lamp." → Induction, reason "inspired by an old library lamp." "The room is brighter, as shown by the lighting study (Lee, 2020)." → Citation.

**Citation only when the claim rests on someone else's authority** ("this is true BECAUSE so-and-so said so").
- When the author gives the reason (a definition, a deduction, a sequence of stages, an analysis), **that is the reason**,
  even if a citation or a reference to earlier work is attached. An attached "(Author, Year)" alone does not make it Citation.
- When the author cites **his own earlier work** (e.g. Lewis, 2019), it is his own reasoning: type it by what the reason is.
- Crediting a model to its source ("from PMI", "developed by Blake Snyder", "popularized by Joseph Campbell") is
  attribution, not the reason. Type the sentence by the actual reason. A description alone is not Definition. It is Citation only
  when the claim leans on that authority to be believed.
- Keep Citation for: direct quotations used as support (Cron, Peterson, Argyris, Deming, Jung, Stockdale), research
  findings the author could not show himself ("Researchers found…", Kwon et al. on SOAP errors), a creator's own stated
  intent (Weed on SOAP), and a law or rule pointed to as authority (fair-use law).
- Examples:
  - "Cognitive narratology is the study of how people view events as a story narrative… (Herman 2007)."
    → **Definition (meaning)**: the author defines the field; the citation identifies the source.
  - "The five phases of project management, from the Project Management Institute (PMI), are initiating, planning…"
    → not **Definition** merely because it describes a model. If the reason is the order of phases, it is **Succession**. PMI is credited, not the reason.
  - "Projects should consider an evaluation at each of these developmental stages (Lewis, 2019)."
    → **Succession (stage)**: the reason is the progression of stages, and the citation is to the author's own book.
  - "Our brains are 'built to process stories more quickly…' (Kelly, 2016, p. 88)." → **Citation (reference)**: the claim
    rests on the quoted source.

**A description is an assertion. It is Definition only when a property carries the claim** (John, Dec 16, 2026).
- Definition requires a built-in property, capability, or purpose. The reason must say what the thing is, has, or is built
  to do, and the claim must follow from that. It should read as "because X is/has [property], [claim]."
  Made-up pass: "The reading lamp is built to light a whole desk" because "it has two bulbs, one for the page and one for the room."
- A neighboring sentence that only continues the description, with no such property, is not support. Made-up: "The reading lamp has a paper shade. The shade is blue." Neither sentence gives a reason for the other.
- No self-support. "Describes how it works", "defines the components", and "states a property" are not reasons. Do not use the claim as its own reason.
- The reason for a description may be any of the 11 types. A goal or purpose is **Motivation**. Something found by looking is **Inspection**. An analogy to another design is **Association**. A source is **Citation**. If the nearby rule finds no reason, the description is an **orphan**.
- A description can be the reason for a different claim when it truly supports that claim. Made-up: "The lamp has four parts, so it has to be taken apart to examine it" → **Inspection**.
- When a description walks through stages in order or around a cycle, the reason is **Succession**.
- "Like X…", "expands on X", "based on X's paradigm", "aligned with X" → **Association** (analogy, inherit, link).
- Short headings and labels that end in a colon, such as "Slow planner:", are not assertions. Mark them `X`.
- Still **orphaned**: evaluative or sweeping claims with nothing nearby behind them.

**A goal stated once can support the list that carries it out** (John, Dec 16, 2026).
- When a passage states a goal, purpose, or requirement once ("X is designed to achieve Y", "to do Y we need", "we propose X to") and then lists features, components, or steps that carry that goal out, each of those items is supported. The type is **Motivation** (goal), not Definition.
- The goal does not have to be repeated in the item, and it may be more than one sentence away.
- The items must clearly belong to that goal: the same section or subsection, or a list or paragraph run introduced by the goal, with no new topic in between.
- The reason words are the goal. The WHY points to where the goal was stated, as `p. N ¶ N`.
- An item that does not plausibly serve the stated goal stays an **orphan**.
- Made-up: "The reading lamp is designed to keep a late reader awake." Then "It has a warm bulb." "It has a dimmer." "It has a clip for the page." Those three are Motivation (goal), pointing back to that sentence. "The shade is blue." does not serve that goal, so it stays an orphan.

Other conventions:
- **Lists, captions (always, even when they state a finding; Dec 8, 2026), keyword lines, figure text, "Primary Model Type" lines, list fragments:** `X`.
- **Examples.** A worked case or story that backs a general claim is support (Association case/analogy, or Narration story).
- **"After reviewing / In our comparison / As we saw with several models"** → Induction (generalizing, data, patterns).
- **A neighboring sentence is not always a reason.** A proposal can sit next to a sentence that does not support it. If that sentence does not
  actually support the claim (e.g. "The new printer is very quiet. The office mail arrives late on Fridays." — made-up example), judge both on their own.

## 4. Explanation and notes
- `w` (why, for S): 6–25 words saying what in the reason signals the type, and, if it was close, why not the nearest
  other type. Do not start with the speaker's name.
- `n` (note, for O, optional): what kind of claim it is and what reason would support it. If left out, a rule-based note is used.

## 5. Decision format (one JSON list per batch)
```json
[
  {"sid": 12, "s": "S", "t": "Induction", "k": "data", "rs": [13], "w": "Support-team data shows where people drop off; a pattern from observations."},
  {"sid": 13, "s": "R", "of": 12},
  {"sid": 14, "s": "S", "t": "Motivation", "k": "goal", "b": "so that", "r": "we learn before scaling", "w": "States a purpose."},
  {"sid": 15, "s": "O", "n": "A value judgement with no figures; a cost comparison would support it."},
  {"sid": 16, "s": "X"}
]
```
Fields: `sid` (required); `s` = S | O | R | X (required); for S: `t` type (required), `k` keyword, `b` bridge as written
(omit for implied, or to use the bridge the script found), `rs` ids of supporting sentences, `r` short reason (≤25 words,
optional), `a` short assertion (optional), `w` why; for R: `of`; for O: `n` note.
Tie-break fields (John, Nov 30, 2026): add `"tb": true` and `"alt": "<the other plausible type>"` to any S decision whose type
was chosen by the speaker reasoning profile (section below). The argument map shows a TIE-BROKEN marker naming the alternative.

## Speaker reasoning profile (John, Nov 30, 2026)
The 11-reasons wheel has two halves. **Lower half** = reasons 1–6 (Reaction, Citation, Association, Definition, Deduction,
Abduction). **Upper half** = reasons 7–11 (Succession, Inspection, Induction, Motivation, Narration).

**Build the profile before typing ambiguous cases.** For each speaker (or the single author of a document), first type the
clear-cut assertions, then mark six observable signals adapted from the NCS-6 (Lins de Holanda Coelho, Hanel & Wolf, 2020;
items 01, 02, 03R, 04R, 11, 15). Each is `present`, `absent`, or `reverse`, with a short example and its sid:

| # (NCS item) | Present | Reverse |
|---|---|---|
| 1 (01) | weighs complexity or several factors | "obviously just X" |
| 2 (02) | takes on the thinking themself | hands the thinking to others (an uncle, a neighbor) |
| 3R (03R) | treats thinking and analysis as worth doing | dismisses thinking or analysis |
| 4R (04R) | Challenges thinking abilities: questions their own view, tries a harder line of reasoning, or takes on a counterargument | does not test or stretch their own thinking |
| 5 (11) | proposes new options or solutions | — (no options offered against stated problems) |
| 6 (15) | stays with the hard question, asks for evidence, suggests a test | drops the hard question for a quick answer |

- Six observations can be enough (the NCS-6 logic). A speaker needs roughly **6 or more assertions**; otherwise skip the profile.
- Save the signals in `reports/<name>/review/profile.json` (NOT in the decisions folder):
  `{"speakers": {"<speaker>": {"signals": {"1": {"v": "reverse", "ex": "\"obviously a hoax\" (sid 1)"}, ...}, "shift": "", "suggestion": ""}}}`.
  For a document the speaker name is `Document`. The merge reads this file and the PDF shows a "Reasoning profile" section.
- **The profile only breaks ties** between types that are honestly plausible. Clear evidence always wins. Flag every
  tie-broken decision with `"tb": true, "alt": "<other type>"`.
- **Never lock in.** Read the profile over a moving window (about 10 assertions). A speaker who starts reactive and turns
  curious gets credit for the later part; note any shift in `"shift"`.
- **Weigh the kinds of reasons given, not the amount of talk.** Casual conversation, short replies, or a low support rate are
  not low cognition.
- The profile describes the text, not the person. The engagement suggestion is a plain next step (citation-heavy: offer
  better sources; reaction-heavy: acknowledge the concern first).

**Tighter type tests (John, Nov 30, 2026):**
- **Induction** normally needs several instances or data. ONE data point counts as Induction only if the speaker goes on to a
  hypothesis, a test, or a call for more data. Tag the wheel location in the keyword from context: Induction (pattern) in
  Investigation, Induction (hypothesis) in Ideation, Induction (testing) in Expectation.
- **Abduction** (Peirce's retroduction) reasons from consequent to antecedent: the belief comes first and evidence is picked to
  fit (cherry-picking, one example used as proof). Keyword: one example as proof, cherry-picking evidence, retroduction.
- **Inspection** needs an observation that actually fits the claim's scale. Winter snow does not inspect a global trend.
- **Deduction** needs a stated premise that really does the work. A premise that only restates the claim, or has no referent,
  does not make it Deduction (leave it orphaned or type it by what the support really is).

## Neutrality (John, Nov 30 2026)
The analyzer never takes sides on a topic (for example climate change). It judges only how claims are supported: the type of reason, whether a reason is given, and whether the evidence matches the scale of the claim. In WHY lines, notes, fallacy remarks and suggestions, describe the support ("one example is offered as proof", "the two recommendations sit in tension"), never the truth of the conclusion ("this is false", "a failed prediction", "oversimplified"). Suggestions are collaborative questions, never corrections of the view.

## Report summary (John, Nov 30 2026)
The PDF ends with a **Report summary** that replaces the separate Reasoning profile section. It speaks about the overall results only; it never names or targets an individual speaker (it may say "the conversation moved from reaction toward investigation around the halfway point"). Reviewer input lives in `review/profile.json` under `"overall"`:
```json
{"overall": {"signals": {"1": {"v": "shown|partly|missing", "ex": "example (sid N)"}, "2": {}, "3R": {}, "4R": {}, "5": {}, "6": {}},
  "assessment": "overall NCS reading of the text", "strength": "one thing done well",
  "suggestions": ["2-3 concrete steps"], "questions": ["2-3 questions that invite more cognitive effort"],
  "stuck": "optional override of the stuck-pattern note", "emotions": "optional override of the emotion note"}}
```
Per-speaker entries (`"speakers"`) may stay for tie-breaking, but they are not printed. Traits are phrased positively (no reverse scoring shown).

**Report summary layout (John, Dec 4, 2026).** Key insights do not mention the 11-reasons wheel (too deep for this report). The "Where the thinking sits" block (wheel graphic, stuck-pattern note, emotion emphasis) is kept in code but not printed. The traits section is headed **Cognitive effort**: a two-column intro (effort explanation on the left, the same distribution sparkline as the cover on the right) sits above the six-trait table. Trait 4R is **Challenges thinking abilities** (not "Seeks challenge over ease"): the example should show the text testing or stretching its own thinking — questioning its own view, trying a harder line of reasoning, or taking on a counterargument — and should stay distinct from "Prefers complex problems" and "Chooses the hard, important task." In reader-facing report text, refer to assertions by their visible entry numbers and section, for example "argument map entry 12", "argument map entries 1, 8 and 10", or "orphans 1 to 5"; never write "sid" or "sentence 12". The number at the left of each argument-map and orphaned-assertion entry is that entry number (1, 2, 3…; orphans restart at 1). The internal field remains `sid`. Locations show page and paragraph for documents (e.g. p. 3 ¶ 2) or speaker, turn and time for transcripts, not the sentence number.

**Feeling Stuck (Lingering) wheel (confirmed by John, Dec 1 2026).** The stuck-pattern note names the area where one phase holds at least 70% of every rolling window over a long stretch, using John's mapping:

| Phase | Lingering name | What it looks like |
|---|---|---|
| Disruption | Blustering | reacting to the disruption again and again without moving on to look into it |
| Investigation | Analysis Paralysis | gathering and examining without moving on to ideas |
| Ideation | Dithering | circling among ideas without choosing one to try |
| Expectation | Languishing | holding to the plan and waiting on it without moving on to see what does work |
| Affirmation | Perfectionism | confirming and evaluating again and again, never feeling it is good enough to share |
| Automation | Unchallenged | the routine goes on unquestioned |

Reasons sit in phases as on the 11-reasons wheel: 1 Reaction = Disruption; 2–6 (Citation, Association, Definition, Deduction, Abduction) = Affirmation; 7 Succession = Expectation; 8–9 (Inspection, Induction) = Investigation; 10 Motivation = Ideation; 11 Narration = Automation. Phrase it as where the energy sits, never as a diagnosis, and claim it only when evident.

## 6. Checks before you finish
- Every judgeable sid in the batch has one decision (merge prints any that are missing).
- Each `R` points to an `S`. An `rs` sentence that is also a claim in its own right may keep its own `S`/`O` decision
  (it then counts as its own assertion and also as the support); otherwise mark it `R`.
- After merge, "Totals add up: yes". The report cover then says **JUDGED REVIEW**.

## Clean parts: the ASSERTION is only the claim (John, Nov 27, 2026)
Every supported entry must come apart into four lines:
- **ASSERTION** (`a`) = the claim only. No bridge word, no reason clause, no citation parenthetical.
  Start it with a capital letter; you may add "[It is]" style brackets when the claim needs a subject.
- **BRIDGE** (`b`) = the bridge word as written (because, since, so, like, when, given, in that…), or `implied`.
- **REASON** (`r`) = the reason text only, in the author's own words where possible.
- **CONTEXT** is filled in by the report: the full original sentence, so the parts can be seen together.
- If the sentence cannot be parsed into a clear claim and a reason, it is an ORPHAN (`"s": "O"` with a short note `n`), not a supported assertion.

Good model, entry #177 in the Nov 27 paper report (sid 1919):
ASSERTION "The SOAP model was never intended to be the entire Clinical Process Model." / BRIDGE implied /
REASON the next sentence (Weed's own words, `rs`) / CITATION (ORIGIN).

Fixed, entry #179 (sid 1927). Before: the whole sentence sat in the ASSERTION
("SOAP is more than just “notes” since they “shape providers’ thinking during the process of documentation” (Lenert, 2016, p. 763).").
After: `"a": "SOAP is more than just “notes”", "b": "since", "r": "they “shape providers’ thinking during the process of documentation”"`,
type Citation (reference); the citation appears once, in CONTEXT.

More examples:
- sid 35 "When watching a movie or listening to someone tell their story, there is a general pattern…" →
  a "There is a general pattern for how the story starts, how it evolves, and how it ends." / b "When" / r "watching a movie or listening to someone tell their story".
- sid 184 "Individuals, like organizations, can focus on…" → a "Individuals can focus on the top or bottom of the story…" / b "like" / r "organizations".
- Made-up meeting example: "I love the new recipe cards, so I think we should add them to the club newsletter." →
  a "I think we should add them to the club newsletter." / b "so" / r "I love the new recipe cards".
- Orphaned on Nov 27 (no clear claim-and-reason pair): sids 185, 186, 187 (statements with no support),
  317 (the boiling-frog analogy does not support "not necessarily bad"),
  2095 ("it is similar to the innovator's big bet", a comparison with no claim).

Direct quotations: keep the normal Citation keyword (reference, origin, authority…); there is no "quotation" keyword.
- Whole sentence is the quotation, no bridge: the report shows REASON "Direct quotation", ASSERTION = the quoted words
  without the citation parenthetical, and WHY names the source once.
- A claim joined by a bridge word to a quoted reason (sid 1927): split it as above; REASON is the quoted words.

Before a merge is final, `merge` prints "Parts check" listing any ASSERTION that still holds its bridge word; fix those with `a`.

## Building one model stage onto a prior one is Succession (progression) (John, Nov 27, 2026)
When a model is presented as the next stage built on an earlier one (single → double → triple → quad loop), judge it
Succession (progression): a progression of stages, not Association. Example: sid 1909 "Quad-Loop Learning expands on the
Double-Loop Learning concept from Chris Argyris." was an orphan and is now Succession (progression), bridge implied, with the reason
that the loops build in stages (Double-Loop's first and second loops, then Loop 3 and Loop 4).

### Short emotion vs. emotion plus goal (John, Nov 28 2026)
A short emotional assertion on its own ("I felt nervous", "that makes me angry") is Reaction. When the speaker continues with a goal or purpose as the reason (made-up example: "I felt nervous at first because we want everyone to try the new tool"), it is Motivation.

**"I feel like" + a short judgment about others (John, Nov 30 2026).** Made-up example: "I feel like people are overthinking the new coffee machine because they saw one slow cup and complained" fits the short-emotion Reaction rule: the claim is a felt judgment about others, so it is **Reaction**, not Abduction, even though the reason is a single example. Use Abduction only when a belief is clearly held first and evidence is picked to defend it (confirmed by John).
