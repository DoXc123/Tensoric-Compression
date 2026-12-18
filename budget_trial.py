"""Fixed-budget comparison. Pack whole studies and their links in a frozen order.

The priority order comes from the seeded development archive. Artifacts are built,
hashed and only then scored against a frozen family sample, so the questions cannot
influence what fits.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from compressor import compress, unpack, wire
from encoder_trial import score_stable
from large_context import DEFAULT_FAMILIES, SEED, make_case
from savant_reader import write_once

LAYOUTS = (("full", False), ("exact", False), ("exact-cost", True),
           ("differential", False), ("differential-cost", True))
FRACTIONS = (0.1, 0.25, 0.5)


def priority(spec):
    """Studies in family order, then source order. Each carries its own links."""
    return [source for family in spec["families"].values()
            for source in family["sources"] if spec["truth"][source]["kind"] == "study"]


def artifact(case, layout, cost, studies, compact):
    keep = set(studies) if studies else set()
    base = layout[:-5] if cost else layout
    return compress(case, base, keep=keep, cost_aware=cost, compact=compact)


def fit(case, layout, cost, order, budget, compact):
    """Largest prefix of the frozen order whose artifact stays within budget."""
    low, high = 0, len(order)
    while low < high:
        middle = (low + high + 1) // 2
        if len(artifact(case, layout, cost, order[:middle], compact)) <= budget:
            low = middle
        else:
            high = middle - 1
    while low > 0 and len(artifact(case, layout, cost, order[:low], compact)) > budget:
        low -= 1
    while low < len(order) and len(artifact(case, layout, cost, order[:low + 1], compact)) <= budget:
        low += 1
    message = artifact(case, layout, cost, order[:low], compact)
    return low, message


def run(families, sample, fractions, compact):
    case, records, spec = make_case(families)
    order = priority(spec)
    full = len(compress(case))
    budgets = sorted({max(1, int(full * fraction)) for fraction in fractions})
    chosen = Random(SEED + 2).sample(sorted(spec["families"]), min(sample, len(spec["families"])))
    sample_spec = {family: spec["families"][family] for family in chosen}
    rows = []
    for budget in budgets:
        for layout, cost in LAYOUTS:
            kept, message = fit(case, layout, cost, order, budget, compact)
            # Hash the artifact before the questions are opened.
            digest = sha256(message).hexdigest()
            doc, depth = unpack(message)
            measured = score_stable(message, sample_spec)
            rows.append({
                "budget": budget, "layout": layout + ("-compact" if compact else ""),
                "bytes": len(message), "artifact_sha256": digest,
                "kept_studies": kept, "omitted_studies": len(order) - kept,
                "kept_rules": len(doc["rules"]), "max_depth": max(depth.values(), default=0),
                "checks_correct": measured["checks_correct"], "checks": measured["checks"],
                "paired_correct": measured["paired_correct"], "paired_total": measured["paired_total"],
                "false_equivalences": measured["false_equivalences"]})
    return {"families": families, "records": len(records), "studies": len(order),
            "source_bytes": len(wire(records)), "full_differential_bytes": full,
            "sampled_families": chosen, "sample_checks": rows[0]["checks"] if rows else 0,
            "compact": compact, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--families", type=int, default=DEFAULT_FAMILIES)
    parser.add_argument("--sample", type=int, default=200, help="families scored after packing")
    parser.add_argument("--fractions", type=float, nargs="+", default=list(FRACTIONS))
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("runs/budget-trial"))
    args = parser.parse_args()
    if (args.families < 3 or not 1 <= args.sample <= args.families
            or any(not 0 < fraction <= 1 for fraction in args.fractions)):
        parser.error("need three families, a sample within them and fractions in (0, 1]")
    report = run(args.families, args.sample, args.fractions, args.compact)
    data = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    path = args.out / f"budget-{sha256(data).hexdigest()}.json"
    write_once(path, data)
    print(f"saved {path}")
    print(f"\n{report['studies']} studies, full differential {report['full_differential_bytes']} bytes, "
          f"{report['sample_checks']} sampled checks")
    print(f"{'budget':>9} {'layout':22} {'bytes':>9} {'kept':>6} {'checks':>13} {'paired':>10} {'false eq':>8}")
    for row in report["rows"]:
        print(f"{row['budget']:>9} {row['layout']:22} {row['bytes']:>9} {row['kept_studies']:>6} "
              f"{row['checks_correct']:>6}/{row['checks']:<6} {row['paired_correct']:>4}/{row['paired_total']:<5} "
              f"{row['false_equivalences']:>8}")


if __name__ == "__main__":
    main()
