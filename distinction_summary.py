"""Summarize a saved Phase 1B run without a tokenizer or network access."""
import argparse
from collections import Counter
import json
from pathlib import Path
from random import Random


def pooled(cases, unit, fraction):
    """Pool visit counts, so the unit of analysis is a visit, not a cell."""
    counts = {}
    for case in cases:
        for row in case["budgets"]:
            if row["unit"] == unit and row["fraction"] == fraction:
                total = counts.setdefault(row["layout"], Counter())
                for key in ("paired", "groups", "exceptions_kept", "exceptions", "false_equivalences"):
                    total[key] += row[key]
    return counts


def paired_interval(cases, layout="shared", baseline="mask", repeats=2000):
    """Descriptive token half-budget differences with matched families resampled.

    A seed and family position recur across every factor combination. Keep all
    those observations together, including both studies and all visits.
    """
    clusters = Counter()
    groups = 0
    for case in cases:
        rows = {r["layout"]: r for r in case["budgets"]
                if r["unit"] == "tokens" and r["fraction"] == .5}
        left, right = rows[layout], rows[baseline]
        if left["groups"] != right["groups"] or left["cap"] != right["cap"]:
            raise ValueError("unmatched comparisons")
        groups += left["groups"]
        for i, (a, b) in enumerate(zip(left["family_paired"], right["family_paired"], strict=True)):
            clusters[case["seed"], i] += a - b
    # In a balanced grid every cluster has the same number of observations.
    deltas = list(clusters.values())
    rng = Random(731905)
    draws = sorted(100 * sum(rng.choices(deltas, k=len(deltas))) / groups for _ in range(repeats))
    return 100 * sum(deltas) / groups, draws[int(repeats * .025)], draws[int(repeats * .975)]


def summarize(report):
    cases = report["cases"]
    print(f"{len(cases)} cells, {report['families_per_cell']} families each, {report['tokenizer']}")
    print("Original seven-field example, first seed")
    for layout, row in report["original"][0].items():
        print(f"{layout:36} {row['bytes']:6} bytes {row['tokens']:6} tokens")

    print("\nFull artifacts, % savings over dictionary exact (bytes/tokens)")
    print("group                    differential          mask        shared")
    groups = [("all", cases)]
    for key in ("width", "overlap", "exception_rate", "cardinality"):
        for value in sorted({c[key] for c in cases}):
            groups.append((f"{key}={value}", [c for c in cases if c[key] == value]))
    for name, subset in groups:
        def size(layout, unit):
            return sum(c["full"][layout][unit] for c in subset)
        print(f"{name:24}", end="")
        for layout in ("differential", "mask", "shared"):
            savings = [100 * (1 - size(layout, unit) / size("exact", unit)) for unit in ("bytes", "tokens")]
            print(f" {savings[0]:6.2f}/{savings[1]:5.2f}", end="")
        print()

    print("\ncap           layout         paired        %     exceptions       %   false eq")
    for unit in ("tokens", "bytes"):
        for fraction in (.25, .5, .75):
            for layout, counts in pooled(cases, unit, fraction).items():
                a, b = counts["paired"], counts["groups"]
                c, d = counts["exceptions_kept"], counts["exceptions"]
                print(f"{unit:6} {fraction:4.0%}  {layout:12} {a:6}/{b:6} {100*a/b:6.2f}"
                      f"  {c:6}/{d:6} {100*c/d:6.2f} {counts['false_equivalences']:6}")

    print("\nHalf token cap, shared minus mask in percentage points (95% family bootstrap)")
    for name, subset in groups:
        delta, low, high = paired_interval(subset)
        print(f"{name:24} {delta:+6.2f} [{low:+6.2f}, {high:+6.2f}]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    summarize(json.loads(parser.parse_args().report.read_bytes()))
