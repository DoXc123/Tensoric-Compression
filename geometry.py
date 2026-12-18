"""Enumerate all eight-vertex tree shapes and fit two readers on each."""
import argparse
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from pathlib import Path
from statistics import correlation

from neural_decoder import SEEDS, PAIR_TASKS, folds, network, project, signs, np
from attention import transformer


PAIRS = list(combinations(range(8), 2))


def shape(edges):
    """Canonical code of a free tree, with all possible roots considered."""
    adj = [[] for _ in range(len(edges) + 1)]
    for i, j in edges:
        adj[i].append(j)
        adj[j].append(i)

    def rooted(i, parent):
        return "(" + "".join(sorted(rooted(j, i) for j in adj[i] if j != parent)) + ")"

    return min(rooted(i, -1) for i in range(len(adj)))


def trees(n=8):
    pool = {"()": ()}
    for size in range(1, n):
        next_pool = {}
        for edges in pool.values():
            for i in range(size):
                new = (*edges, (i, size))
                next_pool.setdefault(shape(new), new)
        pool = next_pool
    return list(pool.values())


def distances(edges):
    d = [[0 if i == j else 99 for i in range(8)] for j in range(8)]
    for i, j in edges:
        d[i][j] = d[j][i] = 1
    for k in range(8):
        for i, j in PAIRS:
            d[i][j] = d[j][i] = min(d[i][j], d[i][k] + d[k][j])
    return d


def describe(edges):
    d = distances(edges)
    hops = [d[i][j] for i, j in PAIRS]
    solutions = []
    for count in (1, 2, 4):
        # Minimize worst then total distance from each vertex to a reference.
        options = []
        for anchors in combinations(range(8), count):
            costs = [min(row[p] for p in anchors) for row in d]
            options.append((max(costs), sum(costs), anchors))
        radius, total, selected = min(options)
        solutions.append({"anchors": selected, "radius": radius, "mean": total/8})
    return {"edges": edges, "diameter": max(hops), "mean": sum(hops)/28,
            "paths": hops, "centers": solutions}


def fit_job(job):
    idx, edges, seed, fold = job
    # Every complementary pair has the same inputs AND the same 28 targets.
    train, test = list(folds(seed))[fold]
    train, test = train[train < 128], test[test < 128]
    # Permute both labels and bit order between repeats, fixed over folds/readers.
    rng = np.random.default_rng(seed + 500)
    labels = rng.permutation(8)
    checks = tuple((1 << int(labels[i])) | (1 << int(labels[j])) for i, j in edges)
    checks = tuple(int(c) for c in rng.permutation(checks))
    x = signs([project(i, checks) for i in range(128)], 7)
    y = signs([project(i, PAIR_TASKS) for i in range(128)], 28)
    order = [PAIRS.index(tuple(sorted((labels[i], labels[j])))) for i, j in PAIRS]
    row = {"id": idx, "seed": seed, "fold": fold}
    for name, fit in (("mlp", network), ("transformer", transformer)):
        reader = fit(x[train], y[train], seed * 10 + fold)
        ok = reader(x[test]) == y[test]
        row[name] = {"by_pair": ok.sum(axis=0)[order].tolist(),
                     "correct": int(ok.sum()), "exact": int(ok.all(axis=1).sum()),
                     "train_exact": int((reader(x[train]) == y[train]).all(axis=1).sum())}
    return row


def summarize(graphs, runs):
    summary = {}
    for model in ("mlp", "transformer"):
        scores = []
        strata = {h: [0, 0] for h in range(1, 8)}
        for i, g in enumerate(graphs):
            group = [r[model] for r in runs if r["id"] == i]
            trials = 32 * len(group)
            for record in group:
                for hop, ok in zip(g["paths"], record["by_pair"], strict=True):
                    strata[hop][0] += ok
                    strata[hop][1] += 32
            scores.append({"id": i, "trials": trials, "exact": sum(r["exact"] for r in group),
                           "correct": sum(r["correct"] for r in group),
                           "train_exact": sum(r["train_exact"] for r in group)})
        summary[model] = {"graphs": scores, "hops": strata}
        for feature in ("mean", "diameter"):
            summary[model][feature + "_r"] = correlation(
                [g[feature] for g in graphs], [s["correct"]/(s["trials"]*28) for s in scores])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", type=Path, default=Path("runs/geometry.json"))
    args = parser.parse_args()
    graphs = sorted(map(describe, trees()), key=lambda g: (g["mean"], g["diameter"]))
    jobs = [(i, g["edges"], seed, fold) for i, g in enumerate(graphs)
            for seed in SEEDS for fold in range(4)]
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        runs = list(pool.map(fit_job, jobs))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps({"graphs": graphs, "runs": runs,
                                      "summary": summarize(graphs, runs)}) + "\n")


if __name__ == "__main__":
    main()
