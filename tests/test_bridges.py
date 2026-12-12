"""Explicit bridge terms of the free explicit-reason pass. Made-up sentences only, no source documents. No network.

    python3 tests/test_bridges.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import analyzer_core as A


def first(text, prev=None):
    br = A.detect_bridge(text)
    if not br: return None
    a, r = A.split_on_bridge(text, br, prev)
    return br["bridge"], a, r


# (sentence, expected bridge, expected claim contains, expected reason contains)
FOUND = [
    ("The rollout slipped because the vendor shipped late.", "because", "rollout slipped", "vendor shipped late"),
    ("We should pause the launch, given that the testers found three blockers.", "given that", "pause the launch", "testers found"),
    ("The plan is risky in that it relies on a single supplier.", "in that", "plan is risky", "single supplier"),
    ("We should wait, after all, the budget is not approved yet.", "after all", "should wait", "budget is not approved"),
    ("The team is behind, as indicated by the missed milestones on the board.", "as indicated by", "team is behind", "missed milestones"),
    ("The pilot worked, as proven by the signed renewals this quarter.", "as proven by", "pilot worked", "signed renewals"),
    ("Judging from the survey, most staff prefer a shorter week.", "judging from", "most staff prefer", "survey"),
    ("Judging by the queue, the service is overloaded.", "judging by", "service is overloaded", "queue"),
    ("The design is sound, which follows from the earlier load tests.", "follows from", "design is sound", "earlier load tests"),
    ("The cost of the build is constrained by the grant ceiling.", "constrained by", "cost of the build", "grant ceiling"),
    ("The scheduler is limited by its single worker.", "limited by", "scheduler is", "single worker"),
    ("The queue was empty all morning. We can conclude that the fix worked.", "we can conclude that", "fix worked", "queue was empty"),
    ("Every part passed. We conclude that the batch is safe.", "we conclude that", "batch is safe", "Every part passed"),
    ("I conclude that the pricing is too high.", "i conclude that", "pricing is too high", ""),
    ("Both tests failed. It can be inferred that the cable is bad.", "it can be inferred that", "cable is bad", "Both tests failed"),
    ("The totals match, which demonstrates that the import is complete.", "which demonstrates that", "import is complete", "totals match"),
    ("The totals match, which entails that nothing was dropped.", "which entails that", "nothing was dropped", "totals match"),
]
for text, bridge, claim, reason in FOUND:
    got = first(text, "The queue was empty all morning.")
    assert got, f"no bridge found: {text}"
    assert got[0] == bridge, (text, got)
    assert claim.lower() in got[1].lower(), (text, got)
    assert reason.lower() in got[2].lower(), (text, got)

# sentence-initial "After all" supports the sentence before it
b, a, r = first("After all, the budget is not approved yet.", "We should wait.")
assert b == "after all" and a == "We should wait." and "budget" in r, (b, a, r)

# words that look like bridges but are not
NOT_BRIDGES = [
    "We met in that room on Friday.",                       # a place, not a clause
    "He was in that state for a week.",
    "They shipped them in that order.",
    "After all this time the server still runs.",           # no comma, no clause
    "The meeting ended after all of the votes were counted.",
    "In that case we keep the old plan.",                   # nothing before it
    # contrast, addition, conditions and sequencing are not reasons
    "The pilot was small; however, the results were clear.",
    "Although the team was tired, the launch went well.",
    "Moreover, the second site is open.",
    "In addition, the second site is open.",
    "Furthermore the second site is open.",
    "If the numbers hold, the plan works.",
    "Unless the vendor changes, the price stays.",
    "The tool is cheap instead of free.",
    "First, we open the file.",
    "The report is long and detailed.",
    "He left for the airport.",
    "The model is slowly improving, ultimately.",
    "That is, the plan is final.",
    "We can conclude the meeting now.",                    # not "we can conclude that"
]
for text in NOT_BRIDGES:
    got = A.detect_bridge(text)
    assert got is None, (text, got)

# the guess for a conclusion drawn from premises is Deduction (specific conclusion), the other new bridges name no type
for term in ("we can conclude that", "we conclude that", "i conclude that", "it can be inferred that", "we may infer"):
    assert A.RT.BRIDGE_HINTS[term] == ("Deduction", "specific conclusion"), term
for term in ("in that", "after all", "constrained by", "limited by", "as indicated by", "as proven by", "judging from", "judging by"):
    assert term not in A.RT.BRIDGE_HINTS, term
# tradeoff phrases stay hint-only: never bridges, never BRIDGE_HINTS (REASON_TYPES tradeoff rule)
for term in A.RT.TRADEOFF_HINTS:
    assert term not in A.RT.BRIDGE_HINTS and term not in A.BRIDGE_INFO, term

# the renamed bucket
assert A.UNCLASSIFIED == "Undetermined"
assert "Undetermined" in A.RT.TYPE_DESCRIPTIONS and "Unclassified" not in A.RT.TYPE_DESCRIPTIONS
old = [{"type": "Unclassified", "label": "Unclassified"}, {"type": "Citation", "label": "Citation (law)"}]
A.upgrade_legacy_types(old)
assert old[0]["type"] == "Undetermined" and old[0]["label"] == "Undetermined" and old[1]["type"] == "Citation"

# no sentence is an orphan-turned-supported by the old papers rule: an unbridged claim stays an orphan
recs = A.analyze_units([{"id": 1, "speaker": A.DOCUMENT_SPEAKER, "label": "p1", "section": None, "page": 1, "para": 1, "turn": None,
                         "text": "The warehouse holds twelve pallets. The dock faces north."}], False, None)
assert [r["status"] for r in recs] == ["orphan", "orphan"], [r["status"] for r in recs]
assert not any(r.get("type") == "Definition" for r in recs)
print("OK: new explicit bridges split claim and reason, non-bridges are ignored, Undetermined rename and orphan default hold.")
