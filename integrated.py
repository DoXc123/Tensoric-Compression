"""Reproduce the v0.2 development comparison or query a frozen artifact."""
import argparse
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import sys

from compressor import (DOMAINS, LAYOUTS, Reader, compress, definition, evidence, perspectives,
                        relation, relative, sources, unpack, wire, witness)
from semantic_anchors import expand, selections, solve

CASE = Path(__file__).parent / "examples/integrated.json"
CAPS = (420, 480, 500, 525)
EXPANSION_CAP = 160


def fit(case, layout, cap):
    """Keep the most whole studies, including every dependent revision and copy."""
    ids = sorted(case["studies"])
    for n in range(len(ids), -1, -1):
        for keys in combinations(ids, n):
            message = compress(case, layout, keys)
            if len(message) <= cap:
                return message
    raise ValueError("budget cannot fit even the header and joint maps")


def probes(left, right):
    """Generate counterexamples from the proposed rules, without the test grid."""
    for notice in (0, 1):
        points = {0}
        for rule in (left, right):
            if rule[0] == "return":
                end = rule[2] + (notice if rule[1] == "notice" else 0)
                points.update((end - 1, end, end + 1))
        for hour, goal in product(sorted(points), (False, True)):
            if hour >= notice:
                yield {"hour": hour, "notice": notice, "goal": goal}


def proposals(views, message):
    # A name collision or a common event proposes comparison, never substitution.
    pairs = {pair for view, ids in views.items() if view.startswith(("term/", "event/"))
             for pair in combinations(sorted(ids), 2)}
    doc, _ = unpack(message)
    for a, b in sorted(pairs):
        for cohort in DOMAINS["cohort"]:
            _, left, refs_a = definition(doc, a, cohort)
            _, right, refs_b = definition(doc, b, cohort)
            yield {"pair": [a, b], "cohort": cohort, "sources": [refs_a, refs_b],
                   "relation": relation(left, right),
                   "witness": witness(left, right, probes(left, right))}


def freeze(case):
    layouts = {mode: compress(case, mode) for mode in LAYOUTS}
    budgets = {str(cap): {mode: fit(case, mode, cap) for mode in LAYOUTS} for cap in CAPS}
    views = perspectives(case)
    links = list(proposals(views, layouts["differential"]))
    relative_message = relative(layouts["shared"])
    candidates = evidence(unpack(layouts["full"])[0])
    optimum = solve(relative_message, candidates)
    trials = selections(relative_message, candidates, optimum)
    # Negative control. Delete the distinguishing boundary edit.
    wrong = json.loads(layouts["differential"])
    wrong["rules"]["D"] = "A"
    return layouts, budgets, views, links, optimum, trials, wire(wrong)


def report(case, out=None):
    layouts, budgets, views, links, optimum, trials, wrong = freeze(case)
    def store(name, message):
        if out is not None:
            (out / (name + ".json")).write_bytes(message)
        return {"bytes": len(message), "sha256": sha256(message).hexdigest()}

    records = {mode: store(mode, m) for mode, m in layouts.items()}
    anchor_records = {name: store("anchor-" + name, m) for name, m in trials.items()}
    capped_records = {cap: {mode: store(f"cap-{cap}-{mode}", m) for mode, m in runs.items()}
                      for cap, runs in budgets.items()}
    wrong_record = store("wrong-merge", wrong)

    # The independent oracle is downstream of every encoding and selection decision.
    from integrated_cases import questions, score
    tests = list(questions())

    def measure(message):
        return score(Reader(message).answer, tests)

    natural = {}
    for mode, message in layouts.items():
        _, depths = unpack(message)
        natural[mode] = {**records[mode], "rule_bytes": len(wire(json.loads(message)["rules"])),
                         "depth": depths, "scores": measure(message)}
    limited = {}
    for cap, runs in budgets.items():
        limited[cap] = {}
        for mode, message in runs.items():
            kept = sorted(json.loads(message)["terms"])
            limited[cap][mode] = {**capped_records[cap][mode], "kept": kept, "scores": measure(message)}

    anchors = {}
    for name, message in trials.items():
        reader = Reader(message)
        closed = score(reader.answer, tests)
        expanded, packet = expand(message, case, EXPANSION_CAP)
        anchors[name] = {**anchor_records[name],
                         "selected": json.loads(message)["anchors"], "worlds": len(reader.worlds),
                         "closed": closed, "packet_bytes": len(packet),
                         "retrieved": json.loads(packet)["anchor"] if packet else None,
                         "expanded": measure(expanded)}

    probe = dict(type="episode", id="D", cohort="regular", hour=24, notice=0, goal=True)
    return {"case": "v0.2 synthetic development", "source_bytes": len(wire(sources(case))),
            "archive_bytes": len(wire(case)),
            "views": views, "proposals": links, "natural": natural, "budgets": limited,
            "anchor_solver": optimum, "expansion_cap": EXPANSION_CAP, "anchors": anchors,
            "wrong_merge": {**wrong_record, "question": probe, "original": Reader(layouts["full"]).answer(probe),
                            "merged": Reader(wrong).answer(probe), "scores": measure(wrong)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--out", type=Path, help="write report and frozen messages to this directory")
    modes.add_argument("--compress", type=Path, help="encode a structured case to stdout")
    parser.add_argument("--layout", choices=LAYOUTS, help="layout for --compress")
    modes.add_argument("--read", type=Path, help="query a message without loading source material")
    parser.add_argument("--question", type=json.loads, help="one JSON question for --read")
    args = parser.parse_args()
    if bool(args.read) != (args.question is not None):
        parser.error("--read and --question go together")
    if args.layout and not args.compress:
        parser.error("--layout requires --compress")
    if args.compress:
        case = json.loads(args.compress.read_bytes())
        sys.stdout.buffer.write(compress(case, args.layout or "differential"))
        return
    if args.read:
        print(json.dumps(Reader(args.read.read_bytes()).answer(args.question)))
        return
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    result = report(json.loads(CASE.read_text(encoding="utf-8")), args.out)
    if args.out:
        (args.out / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        for mode, row in result["natural"].items():
            correct, total = row["scores"]["all"]
            print(f"{mode:14} {row['bytes']} bytes  {correct}/{total}")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
