"""Fresh synthetic cases and manually labeled questions for the Savant reader trial."""


def study(term, clock=None, hours=None, edge=None):
    if clock is None:
        return {"term": term, "text": f"{term} measures retention of the original goal.",
                "rule": ["goal"]}
    boundary = {"<": "strictly before", "<=": "by"}[edge]
    return {"term": term, "text": f"{term} requires return {boundary} hour {hours} after {clock}.",
            "rule": ["return", clock, hours, edge]}


def episode(study_id, hour, notice=0, cohort="regular", goal=True):
    return {"type": "episode", "id": study_id, "hour": hour, "notice": notice,
            "cohort": cohort, "goal": goal}


def relation(left, right, cohort="regular"):
    return {"type": "relation", "id": left, "other": right, "cohort": cohort}


KILN = {
    "studies": {
        "S1": study("restart", "setback", 18, "<="),
        "S2": study("restart", "setback", 18, "<"),
        "S3": study("reopening", "notice", 18, "<"),
        "S4": study("recovery", "notice", 30, "<"),
        "S5": study("recovery", "notice", 30, "<="),
        "S6": study("recovery"),
        "S7": study("return", "notice", 30, "<="),
    },
    "amendments": {"V": {"text": "The pilot cohort uses 12 hours for S5 only.",
                         "amends": "S5", "cohort": "pilot", "hours": 12}},
    "copies": {"K": {"text": "Copied from the original S5 protocol.", "copies": "S5"}},
    "archives": {"X": [[0, 0, 0], [0, 1, 1], [1, 0, 0], [1, 1, 1]]},
}

RELAY = {
    "studies": {
        "D1": study("continuation", "notice", 15, "<"),
        "D2": study("re-engagement", "notice", 15, "<="),
        "D3": study("continuation", "setback", 15, "<="),
        "D4": study("readiness", "setback", 9, "<="),
        "D5": study("resumption", "setback", 10, "<"),
        "D6": study("readiness", "setback", 10, "<"),
        "D7": study("continuation"),
    },
    "amendments": {"J": {"text": "The regular cohort uses 5 hours for D6 only.",
                         "amends": "D6", "cohort": "regular", "hours": 5}},
    "copies": {"P": {"text": "Copied from the original D6 protocol.", "copies": "D6"}},
    "archives": {"Y": [[0, 0, 1], [0, 1, 1], [1, 0, 1], [1, 1, 0]]},
}

CASES = {
    "kiln": (KILN, (
        ("boundary", episode("S2", 18), "no"),
        ("boundary", episode("S1", 18), "yes"),
        ("clock", episode("S3", 23, 6), "yes"),
        ("missing_notice", episode("S3", 18, None), "unknown"),
        ("missing_notice", episode("S3", 17, None), "yes"),
        ("scope", episode("S5", 21, 8, "pilot"), "no"),
        ("scope", episode("S5", 21, 8), "yes"),
        ("scope", episode("S7", 21, 8, "pilot"), "yes"),
        ("goal", episode("S6", None, None, goal=False), "no"),
        ("goal", episode("S6", 12, goal=None), "unknown"),
        ("relation", relation("S4", "S5"), "left_implies_right"),
        ("relation", relation("S2", "S3"), "unresolved"),
        ("relation", relation("S5", "S6", "pilot"), "distinct"),
        ("definition", {"type": "definition", "id": "S5", "cohort": "pilot"},
         ["recovery", ["return", "notice", 12, "<="], ["S5", "V"]]),
        ("definition", {"type": "definition", "id": "S7", "cohort": "pilot"},
         ["return", ["return", "notice", 30, "<="], ["S7"]]),
        ("copy", {"type": "copy", "id": "K"}, "S5"),
        ("joint", {"type": "joint", "archive": "X", "feedback": 0, "change": 1}, 1),
    )),
    "relay": (RELAY, (
        ("boundary", episode("D1", 19, 4), "no"),
        ("boundary", episode("D2", 19, 4), "yes"),
        ("clock", episode("D3", 19, 4), "no"),
        ("missing_notice", episode("D1", 15, None), "unknown"),
        ("missing_notice", episode("D1", 14, None), "yes"),
        ("scope", episode("D6", 5), "no"),
        ("scope", episode("D6", 5, cohort="pilot"), "yes"),
        ("scope", episode("D5", 5), "yes"),
        ("goal", episode("D7", None, None), "yes"),
        ("missing_return", episode("D6", None, None), "unknown"),
        ("relation", relation("D4", "D5"), "equivalent"),
        ("relation", relation("D5", "D6"), "right_implies_left"),
        ("relation", relation("D5", "D6", "pilot"), "equivalent"),
        ("definition", {"type": "definition", "id": "D6", "cohort": "regular"},
         ["readiness", ["return", "setback", 5, "<"], ["D6", "J"]]),
        ("definition", {"type": "definition", "id": "D7", "cohort": "regular"},
         ["continuation", ["goal"], ["D7"]]),
        ("copy", {"type": "copy", "id": "P"}, "D6"),
        ("joint", {"type": "joint", "archive": "Y", "feedback": 1, "change": 1}, 0),
    )),
}
