"""Replayable offline comparison of rule encoders on the large synthetic archives.

Each variant is decoded and checked against the same archive. Historical layouts
keep their exact output. Experimental variants add cost-aware choices and compact
internal IDs, and every compact artifact carries and pays for its ID map.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from compressor import Reader, archive_id, compress, unpack, wire
from large_context import DEFAULT_FAMILIES, make_case, sample_questions
from savant_archive import score
from savant_reader import write_once

VARIANTS = ("full", "exact", "differential", "exact-cost", "differential-cost")
CONTENT = ("terms", "rules", "amends", "copies", "joint")


def build(case, variant, compact):
    if variant.endswith("-cost"):
        return compress(case, variant[:-5], cost_aware=True, compact=compact)
    return compress(case, variant, compact=compact)


def field_bytes(doc):
    """Split one serialized object into entries plus structural overhead."""
    keys = sorted(doc)
    sizes = {key: len(wire(key)) + 1 + len(wire(doc[key])) for key in keys}
    overhead = 2 + max(len(keys) - 1, 0)
    if sum(sizes.values()) + overhead != len(wire(doc)):
        raise ValueError("field sizes do not reconcile")
    return sizes, overhead


def rule_stats(nodes):
    counts = {"literal": 0, "reference": 0, "patch": 0}
    sizes = {"keys": 0, "literal": 0, "reference": 0, "patch": 0}
    for key, node in nodes.items():
        if isinstance(node, str):
            kind = "reference"
        elif len(node) == 2 and isinstance(node[0], str):
            kind = "patch"
        else:
            kind = "literal"
        counts[kind] += 1
        sizes["keys"] += len(wire(key))
        sizes[kind] += len(wire(node))
    entries = sum(len(wire(key)) + 1 + len(wire(node)) for key, node in nodes.items())
    if 2 + entries + max(len(nodes) - 1, 0) != len(wire(nodes)):
        raise ValueError("rule sizes do not reconcile")
    return counts, sizes


def local_questions(doc, questions):
    """Translate question IDs into a compact artifact's internal names."""
    mapping = doc.get("ids")
    if mapping is None:
        return questions
    index = {name: str(position) for position, name in enumerate(mapping)}
    return {key: {**question, **{field: index[question[field]]
                                for field in ("id", "other") if field in question}}
            for key, question in questions.items()}


def stable_answer(answer, doc):
    """Restore stable IDs in a reader answer when the artifact uses compact ones."""
    mapping = doc.get("ids")
    if mapping is None:
        return answer

    def name(value):
        return mapping[int(value)] if value.isdigit() and int(value) < len(mapping) else value

    if isinstance(answer, str):
        return name(answer)
    if isinstance(answer, list) and len(answer) == 3 and isinstance(answer[2], list):
        return [answer[0], answer[1], [name(value) for value in answer[2]]]
    return answer


def stable(doc):
    """Restore stable source IDs so compact and original artifacts can be compared."""
    mapping = doc.get("ids")
    if mapping is None:
        return doc

    def name(key):
        return mapping[int(key)]

    rules = {}
    for key, node in doc["rules"].items():
        if isinstance(node, str):
            node = name(node)
        elif len(node) == 2 and isinstance(node[0], str):
            node = [name(node[0]), node[1]]
        rules[name(key)] = node
    return {**doc,
            "terms": {name(k): v for k, v in doc["terms"].items()},
            "rules": rules,
            "amends": {name(k): [name(p), c] for k, (p, c) in doc["amends"].items()},
            "copies": {name(k): name(p) for k, p in doc["copies"].items()}}


def score_stable(message, families):
    """Keep the original bytes for packing, restore external IDs for scoring only."""
    raw = json.loads(message)
    if "ids" in raw:
        restored = stable(raw)
        restored.pop("ids")
        message = wire(restored)
    return score(message, families)


def run(families, full_checks):
    case, records, spec = make_case(families)
    _, questions, checks = sample_questions(spec)
    provenance = archive_id(case)
    reference, reference_depth = unpack(compress(case, "full"))
    reference_content = {key: reference[key] for key in CONTENT}
    rows = {}
    for compact in (False, True):
        for variant in VARIANTS:
            name = variant + ("-compact" if compact else "")
            message = build(case, variant, compact)
            raw = json.loads(message)
            doc, depth = unpack(message)
            if doc["sources"] != provenance:
                raise ValueError(f"{name}: provenance changed")
            restored = stable(doc)
            if {key: restored[key] for key in CONTENT} != reference_content:
                raise ValueError(f"{name}: decoded content differs")
            reader = Reader(message)
            for key, question in local_questions(raw, questions).items():
                if stable_answer(reader.answer(question), raw) != checks[key][2]:
                    raise ValueError(f"{name}: sampled answer differs at {key}")
            counts, node_sizes = rule_stats(raw["rules"])
            fields, overhead = field_bytes(raw)
            row = {"bytes": len(message), "sha256": sha256(message).hexdigest(),
                   "layout": raw["layout"], "sources": raw["sources"],
                   "max_depth": max(depth.values(), default=0),
                   "nodes": counts, "node_bytes": node_sizes,
                   "fields": fields, "field_overhead": overhead,
                   "id_map_bytes": fields.get("ids", 0)}
            if full_checks:
                measured = score_stable(message, spec["families"])
                row.update({key: measured[key] for key in
                            ("checks_correct", "checks", "paired_correct", "paired_total",
                             "false_equivalences")})
            rows[name] = row
    return {"families": families, "records": len(records),
            "source_bytes": len(wire(records)), "source_sha256": sha256(wire(records)).hexdigest(),
            "provenance": provenance, "sample_questions": len(questions),
            "full_checks": full_checks, "variants": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--families", type=int, nargs="+", default=[DEFAULT_FAMILIES, 4500])
    parser.add_argument("--full-checks", action="store_true",
                        help="score every paired distinction for every variant")
    parser.add_argument("--out", type=Path, default=Path("runs/encoder-trial"))
    args = parser.parse_args()
    if any(count < 3 for count in args.families):
        parser.error("need at least three families")
    report = {"runs": [run(count, args.full_checks) for count in args.families]}
    data = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    path = args.out / f"encoder-{sha256(data).hexdigest()}.json"
    write_once(path, data)
    print(f"saved {path}")
    for row in report["runs"]:
        print(f"\n{row['families']} families, {row['records']} records")
        print(f"{'variant':24} {'bytes':>9} {'depth':>5} {'literal':>8} {'ref':>7} {'patch':>6} {'id map':>8}")
        for name, variant in row["variants"].items():
            nodes = variant["nodes"]
            print(f"{name:24} {variant['bytes']:>9} {variant['max_depth']:>5} "
                  f"{nodes['literal']:>8} {nodes['reference']:>7} {nodes['patch']:>6} "
                  f"{variant['id_map_bytes']:>8}")


if __name__ == "__main__":
    main()
