#!/usr/bin/env python3
"""Aggregate a thin-slice campaign into report.json and report.md (offline, no calls).

  python3 slice_report.py runs/thin-slice/NAME
"""
import json
import random
import sys
from pathlib import Path

ARMS = ("T2", "T8", "T40", "X1", "NB", "SUM", "BM25", "RAW")
CONTRASTS = [("T40", "T2", "E7 width: full vs narrow"), ("T8", "T2", "E7 width: mid vs narrow"),
             ("T40", "T8", "E7 width: full vs mid"),
             ("X1", "T2", "E7 mechanism: full synthesis over narrow extraction vs narrow"),
             ("T40", "X1", "E7 mechanism: full extraction vs narrow extraction (both full synthesis)"),
             ("T40", "NB", "E8 written base vs flat claims (same extraction)"),
             ("T40", "SUM", "E8 Tensoric vs summary"), ("T40", "BM25", "E8 Tensoric vs BM25"),
             ("T40", "RAW", "E8 Tensoric vs truncated raw text")]


def acc(rows, pred=lambda r: True):
    sel = [r for r in rows if pred(r)]
    return (sum(r["ok"] for r in sel) / len(sel)) if sel else None


def boot(diffs, n=10000, seed=0):
    if len(diffs) < 2:
        return None, None
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


SLICES = {
    "all": lambda r: True,
    "cross-document": lambda r: r["cross"],
    "single-document": lambda r: not r["cross"],
    "near": lambda r: r["place"] == "near",
    "mid": lambda r: r["place"] == "mid",
    "far": lambda r: r["place"] == "far",
    "far cross-document": lambda r: r["cross"] and r["place"] == "far",
    "factual": lambda r: r["class"] == "factual",
    "contextual": lambda r: r["class"] == "contextual",
    "definitional": lambda r: r["class"] == "definitional",
    "epistemic": lambda r: r["class"] == "epistemic",
    "inferential": lambda r: r["class"] == "inferential",
    "relational": lambda r: r["class"] == "relational",
    "jingle traps": lambda r: r["trap"] == "jingle",
    "near-miss traps": lambda r: r["trap"] == "near-miss",
    "lineage (reprint) counts": lambda r: r["lineage"],
    "protected exceptions": lambda r: r["exception"],
}
BUILD_KEYS = ("claims", "bases", "bound", "proposed_bases", "unsupported_bases",
              "priced_out_bases", "repairs", "bytes", "false_merges", "redundant_share",
              "extraction_recall", "dropped_quotes", "unmapped_claims")


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def main(folder):
    root = Path(folder)
    results = [json.loads(p.read_text()) for p in sorted(root.glob("seed-*/result.json"))]
    if not results:
        print("no finished seeds")
        return
    rep = {"seeds": [r["seed"] for r in results], "n": len(results), "arms": {}, "contrasts": [],
           "lost_exceptions": {}, "usage": {}}
    for arm in ARMS:
        per_seed = {name: [acc(r["arms"][arm]["rows"], f) for r in results]
                    for name, f in SLICES.items()}
        builds = [r["arms"][arm]["build"] for r in results if r["arms"][arm]["build"]]
        rep["arms"][arm] = {
            "accuracy": {k: mean(v) for k, v in per_seed.items()},
            "per_seed_all": per_seed["all"],
            "reader_prompt_tokens": mean([r["arms"][arm]["reader_prompt_tokens"] for r in results]),
            "context_chars": mean([r["arms"][arm]["context_chars"] for r in results]),
            "build": {k: mean([b.get(k) for b in builds]) for k in BUILD_KEYS} if builds else None,
        }
        rep["lost_exceptions"][arm] = [f"seed {r['seed']} {row['id']}"
                                       for r in results for row in r["arms"][arm]["rows"]
                                       if row["exception"] and not row["ok"]]
    for a, b, label in CONTRASTS:
        for name in ("all", "cross-document", "far cross-document", "single-document"):
            diffs = []
            for r in results:
                x, y = acc(r["arms"][a]["rows"], SLICES[name]), acc(r["arms"][b]["rows"], SLICES[name])
                if x is not None and y is not None:
                    diffs.append(x - y)
            lo, hi = boot(diffs)
            rep["contrasts"].append({"contrast": f"{a} - {b}", "label": label, "slice": name,
                                     "n": len(diffs), "mean": mean(diffs), "ci95": [lo, hi]})
    rep["usage"] = {k: sum(r["usage"][k] for r in results)
                    for k in ("calls", "prompt_tokens", "completion_tokens", "usd")}
    (root / "report.json").write_text(json.dumps(rep, indent=1))
    (root / "report.md").write_text(render(rep))
    print(render(rep))


def pct(x):
    return "–" if x is None else f"{100 * x:.1f}"


def render(rep):
    out = [f"# Thin-slice results · {rep['n']} seeds (exploratory, no win condition)", "",
           f"Seeds: {rep['seeds']}. Savant calls: {rep['usage']['calls']}, "
           f"{rep['usage']['prompt_tokens']:,} prompt and {rep['usage']['completion_tokens']:,} "
           f"completion tokens, about ${rep['usage']['usd']:.2f} at project rates.", "",
           "## Accuracy by arm (percent of questions, status and value both right)", ""]
    names = list(SLICES)
    out.append("| Slice | " + " | ".join(ARMS) + " |")
    out.append("|---|" + "---:|" * len(ARMS))
    for name in names:
        out.append(f"| {name} | " + " | ".join(pct(rep["arms"][a]["accuracy"][name])
                                              for a in ARMS) + " |")
    out.append("| reader prompt tokens | " + " | ".join(
        f"{rep['arms'][a]['reader_prompt_tokens']:,.0f}" for a in ARMS) + " |")
    out += ["", "## Paired differences (percentage points, bootstrap 95% CI over seeds)", "",
            "| Contrast | Slice | n | Mean | 95% CI |", "|---|---|---:|---:|---|"]
    for c in rep["contrasts"]:
        lo, hi = c["ci95"]
        ci = "–" if lo is None else f"[{100 * lo:+.1f}, {100 * hi:+.1f}]"
        m = "–" if c["mean"] is None else f"{100 * c['mean']:+.1f}"
        out.append(f"| {c['label']} | {c['slice']} | {c['n']} | {m} | {ci} |")
    out += ["", "## Build (mean per seed)", "", "| Metric | " + " | ".join(ARMS[:5]) + " |",
            "|---|" + "---:|" * 5]
    for k in BUILD_KEYS:
        vals = []
        for a in ARMS[:5]:
            v = rep["arms"][a]["build"][k] if rep["arms"][a]["build"] else None
            vals.append("–" if v is None else (f"{v:.3f}" if isinstance(v, float) and v < 2
                                               else f"{v:,.1f}"))
        out.append(f"| {k} | " + " | ".join(vals) + " |")
    out += ["", "## Lost protected exceptions", ""]
    for a in ARMS:
        lost = rep["lost_exceptions"][a]
        out.append(f"- **{a}** ({len(lost)}): " + (", ".join(lost) if lost else "none"))
    out += ["", "Arms: T2/T8/T40 = extraction and base writing at 2, 8 or all 40 reports per "
            "window; X1 = narrow extraction, full-width base writing; NB = full extraction, no "
            "base; SUM = Savant summary, BM25 = retrieved passages, RAW = truncated raw text, "
            "each at the T40 artifact's size in characters."]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main(sys.argv[1])
