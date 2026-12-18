"""Neural reconstruction probe. NumPy only. Run with python3 -B neural_decoder.py."""

from __future__ import annotations

import os

for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[key] = "1"

import json
from itertools import combinations
import numpy as np

from higher_order import chain, parity, project, star, triples


RAW = tuple(1 << i for i in range(8))
CASES = {
    "raw": RAW,
    "unanchored_chain": (0, *chain(8)),
    **{f"chain_{i}": (1 << i, *chain(8)) for i in range(8)},
    "star_hub": (1, *star(8)),
    "cyclic_triples": triples(8),
}
SEEDS = (13, 61, 127, 211)
STEPS = 300
HIDDEN = 64
RATE = 0.01


PAIR_TASKS = tuple((1 << i) | (1 << j) for i, j in combinations(range(8), 2))
PAIR_CASES = {"chain": chain(8), "star": star(8)}


def signs(words, width=8):
    bits = (np.asarray(words, dtype=int)[:, None] >> np.arange(width)) & 1
    return (2 * bits - 1).astype(float)


def folds(seed):
    # A world and its complement share all pair differences. Never split the two.
    ids = np.random.default_rng(seed).permutation(128)
    for hold in ids.reshape(4, 32):
        test = np.concatenate((hold, 255 - hold))
        yield np.setdiff1d(np.arange(256), test), test


def network(x, y, seed, steps=STEPS):
    """One ReLU hidden layer. Full-batch binary cross-entropy and Adam."""
    rng = np.random.default_rng(seed)
    d, out = x.shape[1], y.shape[1]
    params = [rng.normal(0, (2 / d) ** .5, (d, HIDDEN)), np.zeros(HIDDEN),
              rng.normal(0, HIDDEN ** -.5, (HIDDEN, out)), np.zeros(out)]
    first = [np.zeros_like(p) for p in params]
    second = [np.zeros_like(p) for p in params]
    for t in range(1, steps + 1):
        w, b, v, c = params
        h = np.maximum(0, x @ w + b)
        logits = h @ v + c
        dz = -y / (1 + np.exp(np.clip(y * logits, -80, 80))) / y.size
        dh = (dz @ v.T) * (h > 0)
        grads = (x.T @ dh, dh.sum(axis=0), h.T @ dz, dz.sum(axis=0))
        for p, m, s, g in zip(params, first, second, grads):
            m *= .9
            m += .1 * g
            s *= .999
            s += .001 * g * g
            p -= RATE * (m / (1 - .9 ** t)) / (np.sqrt(s / (1 - .999 ** t)) + 1e-8)

    def decode(features):
        w, b, v, c = params
        logits = np.maximum(0, features @ w + b) @ v + c
        return np.where(logits >= 0, 1., -1.)

    return decode


def xor_reader(words, labels, train, test):
    """Fit XOR expressions from training data alone and abstain if none match."""
    # Each candidate matrix column is one subset parity of the eight input bits.
    lookup = np.array([2 * parity(i) - 1 for i in range(256)])
    hypotheses = lookup[np.asarray(words)[:, None] & np.arange(256)]
    output = np.zeros_like(labels[test])
    degrees = []
    for j in range(labels.shape[1]):
        fits = np.flatnonzero(np.all(hypotheses[train] == labels[train, j:j+1], axis=0))
        if fits.size:
            mask = min(map(int, fits), key=int.bit_count)
            output[:, j] = hypotheses[test, mask]
            degrees.append(mask.bit_count())
        else:
            degrees.append(None)
    return output, degrees


def shared_step(x, y, train, test, seed):
    """Learn one transition on training edges and apply it seven times, starting at A."""
    previous = y[train, :-1].ravel()
    changes = x[train, 1:].ravel()
    features = np.column_stack((previous, changes))
    targets = y[train, 1:].reshape(-1, 1)
    # Count each distinct local example once and verify it has an unambiguous label.
    unique, ix, inverse = np.unique(features, axis=0, return_index=True, return_inverse=True)
    if not np.array_equal(targets[ix][inverse.ravel()], targets):
        raise ValueError("ambiguous local relation")
    local = network(unique, targets[ix], seed)
    output = x[test, :1].copy()
    for i in range(1, 8):
        step = local(np.column_stack((output[:, -1], x[test, i])))
        output = np.column_stack((output, step))
    return output


def metrics(found, expected):
    ok = found == expected
    return {"bits": int(ok.sum()), "worlds": int(ok.all(axis=1).sum()),
            "by_position": ok.sum(axis=0).tolist()}


def evaluate(cases=CASES, seeds=SEEDS, steps=STEPS, targets=RAW):
    labels = signs([project(x, targets) for x in range(256)], len(targets))
    runs = []
    for case, checks in cases.items():
        words = [project(x, checks) for x in range(256)]
        x = signs(words, len(checks))
        for seed in seeds:
            for fold, (train, test) in enumerate(folds(seed)):
                init = 10 * seed + fold
                decode = network(x[train], labels[train], init, steps)
                symbolic, degrees = xor_reader(words, labels, train, test)
                row = {"case": case, "seed": seed, "fold": fold,
                       "train": metrics(decode(x[train]), labels[train]),
                       "test": metrics(decode(x[test]), labels[test]),
                       "xor_fit": metrics(symbolic, labels[test]), "degrees": degrees}
                if case == "chain_0" and steps == STEPS:
                    local_predictions = shared_step(x, labels, train, test, init)
                    row["shared_step"] = metrics(local_predictions, labels[test])
                runs.append(row)
    return runs


def summary(runs):
    result = {}
    for case in dict.fromkeys(r["case"] for r in runs):
        group = [r for r in runs if r["case"] == case]
        row = {}
        for key in ("train", "test", "xor_fit", "shared_step"):
            if key not in group[0]:
                continue
            n = 192 if key == "train" else 64
            metrics_group = [r[key] for r in group]
            row[key] = {
                "trials": n * len(group),
                "correct_bits": sum(m["bits"] for m in metrics_group),
                "correct_worlds": sum(m["worlds"] for m in metrics_group),
                "by_position": np.sum([m["by_position"] for m in metrics_group], axis=0).tolist(),
            }
        result[case] = row
    return result


def experiment():
    runs = evaluate()
    longer = evaluate({c: CASES[c] for c in ("chain_0", "chain_3", "cyclic_triples")},
                      seeds=SEEDS[:1], steps=1200)
    pairs = evaluate(PAIR_CASES, targets=PAIR_TASKS)
    return {"numpy": np.__version__, "hidden": HIDDEN, "steps": STEPS,
            "rate": RATE, "seeds": SEEDS, "summary": summary(runs), "runs": runs,
            "comparisons": {"summary": summary(pairs), "runs": pairs},
            "longer": {"steps": 1200, "seed": SEEDS[0], "summary": summary(longer), "runs": longer}}


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
