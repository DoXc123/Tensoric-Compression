"""Independent answer key for the public six-study development corpus.

The compressor never imports this module. This oracle uses explicit acceptance
sets in absolute time and the source instructions, independent of the wire format.
"""
from itertools import combinations, product

STUDIES = "ABCDEF"
COHORTS = ("regular", "pilot")


def episodes():
    for notice in (0, 10, None):
        limits = {24, 72, 168}
        if notice is not None:
            limits.add(notice + 24)
        hours = sorted({h + d for h in limits for d in (-1, 0, 1)} | {0, 30, 48, 96})
        for hour, goal, cohort in product([*hours, None], (False, True, None), COHORTS):
            if hour is not None and notice is not None and hour < notice:
                continue
            yield dict(hour=hour, notice=notice, goal=goal, cohort=cohort)


def gold_definition(key, cohort):
    pilot = cohort == "pilot"
    return {
        "A": ["commitment", ["return", "setback", 24, "<="], ["A"]],
        "B": ["resumption", ["return", "setback", 72 if pilot else 168, "<="],
              ["B", "R"] if pilot else ["B"]],
        "C": ["commitment", ["goal"], ["C"]],
        "D": ["persistence", ["return", "setback", 24, "<"], ["D"]],
        "E": ["follow-through", ["return", "setback", 24, "<="], ["E"]],
        "F": ["resumption", ["return", "notice", 24, "<="], ["F"]],
    }[key]


def gold_episode(key, hour, notice, goal, cohort):
    if key == "C":
        return {True: "yes", False: "no", None: "unknown"}[goal]
    if hour is None:
        return "unknown"
    if key == "F":
        origins = range(hour + 1) if notice is None else [notice]
        results = {hour in range(start, start + 25) for start in origins}
        if len(results) != 1:
            return "unknown"
        ok = results.pop()
    elif key == "B":
        ok = hour in range(73 if cohort == "pilot" else 169)
    elif key == "D":
        ok = hour in range(24)
    else:
        ok = hour in range(25)
    return "yes" if ok else "no"


def gold_relation(a, b):
    if "C" in (a, b):
        return "distinct"
    if "F" in (a, b):
        return "unresolved"
    rank = {"D": 0, "A": 1, "E": 1, "B": 2}
    if rank[a] == rank[b]:
        return "equivalent"
    return "left_implies_right" if rank[a] < rank[b] else "right_implies_left"


def questions():
    for cohort in COHORTS:
        for key in STUDIES:
            yield dict(type="definition", id=key, cohort=cohort), gold_definition(key, cohort)
        for a, b in combinations(STUDIES, 2):
            yield dict(type="relation", id=a, other=b, cohort=cohort), gold_relation(a, b)
    for episode in episodes():
        for key in STUDIES:
            yield dict(type="episode", id=key, **episode), gold_episode(key, **episode)
    yield dict(type="copy", id="K"), "B"
    for name, a, b in product("XY", (0, 1), (0, 1)):
        yield dict(type="joint", archive=name, feedback=a, change=b), a ^ b ^ int(name == "Y")


def score(answer, tests):
    counts = {}
    false_merges = 0

    def tally(label, success):
        counts.setdefault(label, [0, 0])
        counts[label][0] += int(success)
        counts[label][1] += 1

    for q, expected in tests:
        value = answer(q)
        correct = value == expected
        tally(q["type"], correct)
        tally("all", correct)
        if q["type"] == "relation" and expected != "equivalent":
            false_merges += value == "equivalent"
        if q["type"] == "episode":
            if expected == "unknown":
                tally("unknown", correct)
            if q["hour"] == 24 and q["id"] in "ADE":
                tally("boundary", correct)
            if q["id"] == "B" and q["cohort"] == "pilot" and q["hour"] in range(73, 169):
                tally("override", correct)
            if q["id"] == "F" and q["notice"] == 10 and q["hour"] in range(25, 35):
                tally("shifted_clock", correct)
    return {**counts, "false_equivalences": false_merges}
