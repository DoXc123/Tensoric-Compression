"""What did a larger context find that a small window could not see? Counted from the artifacts, not the questions.

A finding has a reach: the smallest context whose single read held both of its functions. Findings are claimed by the
model and confirmed by running. Every run is judged on the test inputs of all runs together, so a run cannot look good
by testing its own claims weakly.
"""
from collections import defaultdict
from itertools import combinations, product

import engine
import frames

LEVELS = ("200k", "1m", "full")


def claims(raw):
    """What one artifact claims, and everything that was observed about those pairs."""
    reader, cells = engine.Reader(raw), defaultdict(dict)
    found = dict(shared=set(), distinct=set(), exceptions=defaultdict(set))
    origin = lambda f: reader.root.get(f, f)

    def add(kind, f, h, rows):
        if origin(f) != origin(h):               # a verbatim copy is no discovery
            found[kind].add((f, h) if f < h else (h, f))
            for a, b, m, n in rows:
                key, value = ((a, b), (m, n)) if f < h else ((b, a), (n, m))
                cells[min(f, h), max(f, h)][key] = value

    for g, row in reader.knowledge["groups"].items():
        members = row["members"]
        for (f, p), (h, q) in combinations(members.items(), 2):
            add("shared", f, h, [(frames.carry(p["form"], a), frames.carry(q["form"], a), m, n)
                                 for a, m, n in zip(row["calls"], p["cells"], q["cells"]) if None not in (m, n)])
        base, split = reader.shared[g]
        for f, m in members.items():
            for i in frames.departures(base, split, m["cells"]) if m["x"] else ():
                if base[i] is not None:          # marked by the model, and seen to depart from what others share
                    found["exceptions"][f] |= {h for h, q in members.items() if q["cells"][i] == base[i]}
    for x in reader.knowledge["links"]:
        add("shared" if x["proposed"] == "same" else "distinct", x["left"], x["right"],
            [(c[0], frames.carry(x["form"], c[0]), c[1], c[-1]) for c in x["same"] + x["diff"]])
    return found, cells


def judge(cells):
    """shared: no tested input separates them, and they agree on at least two different results."""
    values = [(m, n) for m, n in cells.values() if not m[0] == n[0] == "e"]
    if any(m != n for m, n in values):
        return "distinct"
    return "shared" if len({m[1] for m, _ in values}) > 1 else "untested"


def reach(windows, f, h):
    f, h = f.partition(":")[0], h.partition(":")[0]
    return next(size for size in LEVELS if windows[size][f] == windows[size][h])


def measure(artifacts, windows):
    """artifacts: {(repeat, size): bytes}. windows: {repeat: {size: {module: window number}}}."""
    seen, pooled = {k: claims(raw) for k, raw in artifacts.items()}, defaultdict(dict)
    for _, cells in seen.values():
        for pair, rows in cells.items():
            pooled[pair].update(rows)
    verdicts = {pair: judge(rows) for pair, rows in pooled.items()}
    pool = {kind: {p for found, _ in seen.values() for p in found[kind] if verdicts.get(p) == kind}
            for kind in ("shared", "distinct")}
    out = {}
    for (repeat, size), (found, _) in seen.items():
        w, row = windows[repeat], {}
        for kind in ("shared", "distinct"):
            good = found[kind] & pool[kind]
            levels = [reach(w, *p) for p in good]
            beyond = {p for p in pool[kind] if reach(w, *p) != "200k"}
            row[kind] = dict(claimed=len(found[kind]), confirmed=len(good),
                             reach={level: levels.count(level) for level in LEVELS},
                             across=len(good & beyond), across_known=len(beyond))
        nearest = [min((reach(w, f, h) for h in shared), key=LEVELS.index) for f, shared in found["exceptions"].items()]
        row["exceptions"] = dict(confirmed=len(nearest), reach={level: nearest.count(level) for level in LEVELS},
                                 across=sum(level != "200k" for level in nearest))
        out[repeat, size] = row
    return out


def paired(values):
    """values: {size: {repeat: number}}. Same repeat, same module order, so each difference is paired.

    p is the exact two-sided sign-flip test. Six repeats that all agree give 0.031, five can only reach 0.063.
    """
    out = {}
    for big, small in (("full", "200k"), ("full", "1m"), ("1m", "200k")):
        both = sorted(values.get(big, {}).keys() & values.get(small, {}).keys())
        diff = [values[big][r] - values[small][r] for r in both]
        if not diff:
            continue
        total = abs(sum(diff))
        flips = [abs(sum(s * d for s, d in zip(signs, diff))) >= total - 1e-12 for signs in product((1, -1), repeat=len(diff))]
        out[f"{big} - {small}"] = dict(repeats=len(diff), mean=round(sum(diff) / len(diff), 4), low=round(min(diff), 4),
                                       high=round(max(diff), 4), larger_wins=sum(d > 0 for d in diff),
                                       p=round(sum(flips) / len(flips), 4))
    return out
