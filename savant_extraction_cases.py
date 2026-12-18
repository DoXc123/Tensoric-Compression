"""Independent expected claims and reader questions for the source-prose trial."""

from savant_cases import CASES, episode, relation, study

ORCHARD = {
    "studies": {
        "L1": study("readiness", "setback", 36, "<"),
        "L2": study("resumption", "setback", 35, "<="),
        "L3": study("readiness", "notice", 36, "<"),
        "L4": study("goal continuity"),
        "L5": study("restart", "setback", 36, "<"),
    },
    "amendments": {"U": {"amends": "L1", "cohort": "pilot", "hours": 24}},
    "copies": {"C": {"copies": "L3"}},
    "archives": {"Q": [[0, 0, 1], [0, 1, 0], [1, 0, 0], [1, 1, 1]]},
}

ORCHARD_QUESTIONS = (
    ("boundary", episode("L1", 36), "no"),
    ("boundary", episode("L1", 35), "yes"),
    ("clock", episode("L3", 40, 6), "yes"),
    ("missing_notice", episode("L3", 40, None), "unknown"),
    ("scope", episode("L1", 24, cohort="pilot"), "no"),
    ("scope", episode("L5", 24, cohort="pilot"), "yes"),
    ("relation", relation("L1", "L2"), "equivalent"),
    ("relation", relation("L1", "L2", "pilot"), "left_implies_right"),
    ("definition", {"type": "definition", "id": "L1", "cohort": "pilot"},
     ["readiness", ["return", "setback", 24, "<"], ["L1", "U"]]),
    ("definition", {"type": "definition", "id": "L4", "cohort": "regular"},
     ["goal continuity", ["goal"], ["L4"]]),
    ("copy", {"type": "copy", "id": "C"}, "L3"),
    ("joint", {"type": "joint", "archive": "Q", "feedback": 0, "change": 1}, 0),
)

PROSE_CASES = {**CASES, "orchard": (ORCHARD, ORCHARD_QUESTIONS)}
