"""Compare rule encoders on longer definitions with varied overlap.

The v0.2 message format stays fixed. This trial calls the same rule encoders with
seven fields, an independently written evaluator and synthetic families whose
members differ in a controlled number of fields.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from compressor import decode_rules, encode_rules, wire
from savant_reader import write_once

FIELDS = ("event", "clock", "hours", "edge", "population", "exclusion", "instrument")
DOMAINS = {"clock": ("setback", "notice"), "edge": ("<=", "<"),
           "population": ("all", "regular", "pilot"),
           "exclusion": ("none", "goal", "notice"), "instrument": (1, 2, 3)}
# Each instrument version measures the interval with a fixed offset in hours.
OFFSET = {1: 0, 2: 3, 3: -4}
LAYOUTS = ("full", "exact", "exact-cost", "differential", "differential-cost")


def validate(rule):
    if rule == ["goal"]:
        return
    if (not isinstance(rule, list) or len(rule) != len(FIELDS) or rule[0] != "return"
            or type(rule[2]) is not int or rule[2] <= 0):
        raise ValueError("invalid extended rule")
    for position, field in enumerate(FIELDS[1:], 1):
        if field == "hours":
            if type(rule[position]) is not int or rule[position] <= 0:
                raise ValueError("invalid hours")
        elif rule[position] not in DOMAINS[field]:
            raise ValueError("invalid " + field)


def applies(rule, episode):
    """Independent reading of population, exclusions and instrument version."""
    if rule[0] == "goal":
        return True
    population, exclusion, instrument = rule[4], rule[5], rule[6]
    if population != "all" and population != episode["cohort"]:
        return False
    if exclusion == "goal" and episode["goal"]:
        return False
    if exclusion == "notice" and episode["notice"] is not None:
        return False
    return instrument in OFFSET


def evaluate(rule, episode):
    """Written from the field meanings, without compressor.evaluate."""
    if not applies(rule, episode):
        return "unknown"
    if rule[0] == "goal":
        return "unknown" if episode["goal"] is None else ("yes" if episode["goal"] else "no")
    hour = episode["hour"]
    if hour is None:
        return "unknown"
    if rule[1] == "notice":
        if episode["notice"] is None:
            return "unknown"
        hour -= episode["notice"]
    limit = rule[2] + OFFSET[rule[6]]
    if rule[3] == "<":
        limit -= 1
    return "yes" if hour <= limit else "no"


def other(rng, field, value):
    choices = [item for item in DOMAINS[field] if item != value]
    return rng.choice(choices)


def make_rule(rng, event="return", hours=None):
    if event == "goal":
        return ["goal"]
    return ["return", rng.choice(DOMAINS["clock"]),
            hours or rng.choice((6, 9, 12, 24, 36, 48, 72, 96, 120)),
            rng.choice(DOMAINS["edge"]), rng.choice(DOMAINS["population"]),
            rng.choice(DOMAINS["exclusion"]), rng.choice(DOMAINS["instrument"])]


def generate(seed=731905, families=120, changes=5):
    """One base, children at each change count, a duplicate and an unrelated rule."""
    rng = Random(seed)
    rules, labels = {}, {}
    for family in range(families):
        base = make_rule(rng, hours=rng.choice((9, 24, 48, 120)))
        keys = []

        def add(rule, kind, distance=None):
            key = f"R{family:06d}{len(keys):06d}"
            rules[key] = rule
            labels[key] = {"family": family, "kind": kind, "distance": distance,
                           "overlap": None if distance is None else len(FIELDS) - 1 - distance}
            keys.append(key)

        add(base, "base")
        for distance in range(1, changes + 1):
            child = list(base)
            for position in rng.sample(range(1, len(FIELDS)), distance):
                field = FIELDS[position]
                if field == "hours":
                    child[position] = max(1, child[position] + rng.choice((-12, -6, 6, 12)))
                else:
                    child[position] = other(rng, field, child[position])
            add(child, "change", distance)
        add(list(base), "duplicate")
        add(make_rule(rng, event=rng.choice(("return", "goal"))), "unrelated")
    return rules, labels


def compact_rules(rules):
    names = sorted(rules)
    index = {name: str(position) for position, name in enumerate(names)}
    return {index[key]: rule for key, rule in rules.items()}, names


def probes(rng, count=24):
    rows = []
    for _ in range(count):
        rows.append({"hour": rng.choice((0, 6, 12, 24, 30, 48, 72, 96, 120)),
                     "notice": rng.choice((None, 0, 6, 12)), "goal": rng.choice((None, False, True)),
                     "cohort": rng.choice(("regular", "pilot"))})
    return [row for row in rows if row["notice"] is None or row["hour"] is None or row["notice"] <= row["hour"]]


def run(seed, families, changes):
    rules, labels = generate(seed, families, changes)
    rows, attribution = {}, defaultdict(lambda: {"patches": 0, "saved": 0})
    check_points = probes(Random(seed + 1))
    for compact in (False, True):
        local, names = compact_rules(rules) if compact else (rules, None)
        map_bytes = len(wire(names)) if names is not None else 0
        for layout in LAYOUTS:
            cost = layout.endswith("-cost")
            nodes = encode_rules(local, layout[:-5] if cost else layout,
                                 fields=FIELDS, cost_aware=cost)
            decoded, depth = decode_rules(nodes, validate, fields=FIELDS)
            if decoded != local:
                raise ValueError(f"{layout}: decoded rules differ")
            for key, rule in local.items():
                if any(evaluate(rule, point) != evaluate(decoded[key], point) for point in check_points):
                    raise ValueError(f"{layout}: evaluator differs at {key}")
            counts = Counter("reference" if isinstance(node, str) else
                             "patch" if len(node) == 2 and isinstance(node[0], str) else "literal"
                             for node in nodes.values())
            row = {"rules_bytes": len(wire(nodes)), "id_map_bytes": map_bytes,
                   "total_bytes": len(wire(nodes)) + map_bytes,
                   "max_depth": max(depth.values(), default=0), "nodes": dict(counts)}
            rows[layout + ("-compact" if compact else "")] = row
            if layout == "differential-cost" and not compact:
                for key, node in nodes.items():
                    if not (len(node) == 2 and isinstance(node[0], str)):
                        continue
                    changed = len(node[1])
                    saved = len(wire(rules[key])) - len(wire(node))
                    group = attribution[(changed, len(wire(rules[key])))]
                    group["patches"] += 1
                    group["saved"] += saved
    groups = [{"changed_fields": changed, "rule_bytes": length, **counts}
              for (changed, length), counts in sorted(attribution.items())]
    baseline = rows["full"]["total_bytes"]
    for row in rows.values():
        row["saved_vs_full"] = baseline - row["total_bytes"]
    return {"seed": seed, "families": families, "changes": changes, "rules": len(rules),
            "fields": list(FIELDS), "instrument_offset": OFFSET,
            "variants": rows, "patch_groups": groups}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=731905)
    parser.add_argument("--families", type=int, default=120)
    parser.add_argument("--changes", type=int, default=5)
    parser.add_argument("--out", type=Path, default=Path("runs/extended-trial"))
    args = parser.parse_args()
    if args.families < 1 or not 0 <= args.changes < len(FIELDS) - 1:
        parser.error("need families and a change count within the changeable fields")
    report = run(args.seed, args.families, args.changes)
    data = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    path = args.out / f"extended-{sha256(data).hexdigest()}.json"
    write_once(path, data)
    print(f"saved {path}")
    print(f"\n{report['rules']} rules, {len(FIELDS)} fields")
    print(f"{'variant':24} {'rules':>9} {'id map':>8} {'total':>10} {'depth':>5}  nodes")
    for name, row in report["variants"].items():
        print(f"{name:24} {row['rules_bytes']:>9} {row['id_map_bytes']:>8} "
              f"{row['total_bytes']:>10} {row['max_depth']:>5}  {row['nodes']}")
    print("\npatches by changed fields and serialized rule length")
    print(f"{'changed':>7} {'rule bytes':>10} {'patches':>8} {'saved':>8}")
    for group in report["patch_groups"]:
        print(f"{group['changed_fields']:>7} {group['rule_bytes']:>10} "
              f"{group['patches']:>8} {group['saved']:>8}")


if __name__ == "__main__":
    main()
