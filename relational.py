"""Three finite relational models. Reproduce the report with python3 -B relational.py."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from itertools import combinations, permutations, product
from math import comb

from tensoric import entropy

# 1. Each perspective is a directed successor function on the same six concepts.
NODES = tuple(range(6))
Permutation = tuple[int, ...]
Edge = tuple[int, int]


def ring(order: Permutation) -> Permutation:
    successor = dict(zip(order, order[1:] + order[:1]))
    return tuple(successor[i] for i in NODES)


def rename(view: Permutation, key: Permutation) -> Permutation:
    out = [0] * len(view)
    for i, j in enumerate(view):
        out[key[i]] = key[j]
    return tuple(out)


def alignments(*views: Permutation) -> dict[tuple[Permutation, ...], list[Permutation]]:
    """Index all observable targets by the maps consistent with the named relations."""
    matches = defaultdict(list)
    for key in permutations(NODES):
        matches[tuple(rename(v, key) for v in views)].append(key)
    return dict(matches)


def alignment_report() -> dict:
    first = ring(NODES)
    second = ring((0, 2, 5, 3, 1, 4))
    single = alignments(first)
    joint = alignments(first, second)
    # After one view fixes the admissible maps, check every possible second ring.
    stabilizer = single[(first,)]
    ambiguity = Counter()
    for tail in permutations(NODES[1:]):
        view = ring((0, *tail))
        ambiguity[sum(rename(view, k) == view for k in stabilizer)] += 1
    # Change only the second relation. Even its cycle length remains identical.
    swaps = [p for p in permutations(NODES) if sum(i != v for i, v in enumerate(p)) == 2]
    rejected = sum((first, rename(second, p)) not in joint for p in swaps)
    return {
        "renamings": sum(map(len, joint.values())),
        "maps_per_single_view_target": sorted({len(v) for v in single.values()}),
        "unique_joint_recoveries": sum(len(v) == 1 for v in joint.values()),
        "rejected_single_relation_swaps": rejected,
        "swaps": len(swaps),
        "second_rings_by_number_of_valid_maps": dict(sorted(ambiguity.items())),
    }


# 2. Find an exact optimum over all deterministic two-bit encoders of three flags.
WORLDS = tuple(product(range(2), repeat=3))
QUESTIONS = ("A xor B", "B xor C", "A xor C", "A")
ANSWERS = tuple((a ^ b, b ^ c, a ^ c, a) for a, b, c in WORLDS)


def partitions(n: int, limit: int, prefix: tuple[int, ...] = ()):
    """Generate each partition once by numbering cells in order of first use."""
    if len(prefix) == n:
        yield prefix
        return
    for cell in range(min(limit, max(prefix, default=-1) + 2)):
        yield from partitions(n, limit, prefix + (cell,))


def mistakes(code: tuple[int, ...]) -> tuple[int, ...]:
    """Lowest possible number of mistakes for each question given the code."""
    cells = defaultdict(list)
    for symbol, row in zip(code, ANSWERS, strict=True):
        cells[symbol].append(row)
    errors = [0] * len(QUESTIONS)
    for rows in cells.values():
        for i, answers in enumerate(zip(*rows)):
            errors[i] += min(sum(answers), len(rows) - sum(answers))
    return tuple(errors)


def pareto(points):
    """Keep only undominated (total comparison errors, anchor errors) pairs."""
    best = float("inf")
    for x, y in sorted(set(points)):
        if y < best:
            yield x, y
            best = y


def compression_report() -> dict:
    costs = Counter()
    for code in partitions(len(WORLDS), 4):
        ab, bc, ac, a = mistakes(code)
        costs[ab + bc + ac, a] += 1
    # Raw selection must retain two fixed input coordinates, independent of the question.
    raw_errors = []
    for i, j in combinations(range(3), 2):
        code = tuple(2 * row[i] + row[j] for row in WORLDS)
        raw_errors.append(sum(mistakes(code)[:3]))
    target = [a ^ b for a, b, _ in WORLDS]
    a, b, _ = zip(*WORLDS)

    def info(observation):
        return entropy(target) + entropy(observation) - entropy(zip(target, observation))

    return {
        "encoders_up_to_symbol_names": sum(costs.values()),
        "comparison_trials": 24,
        "anchor_trials": 8,
        "best_raw_two_flag_comparison_errors": min(raw_errors),
        "pareto_frontier": [
            {"comparison_errors": x, "anchor_errors": y, "partitions": costs[x, y]}
            for x, y in pareto(costs)
        ],
        "mutual_information_for_A_xor_B": {
            "A": info(a), "B": info(b), "joint": info(tuple(zip(a, b))),
        },
        "minimum_symbols_for_exact_comparisons": len({row[:3] for row in ANSWERS}),
        "minimum_symbols_with_anchor": len(set(ANSWERS)),
    }


# 3. Learn which binary scales run in opposite directions from paired observations.
# A global sign change preserves all relative orientations, so fix the first bit.
SIGNS = tuple((0, *tail) for tail in product(range(2), repeat=5))
ISLANDS = ((0, 1), (1, 2), (0, 2), (3, 4), (4, 5), (3, 5))
LOOP = ((0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (0, 5))
TEST = tuple(sorted(set(combinations(NODES, 2)) - set(ISLANDS) - set(LOOP)))
# Equal-cost follow-up. Both designs leave the same three opposite pairs unseen.
OPPOSITES = ((0, 3), (1, 4), (2, 5))
CROSS_CHECKS = tuple(e for e in combinations(NODES, 2) if e not in OPPOSITES)


def predict(signs: tuple[int, ...], pairs: tuple[Edge, ...]) -> tuple[int, ...]:
    return tuple(signs[i] ^ signs[j] for i, j in pairs)


def fit(pairs: tuple[Edge, ...], observed: tuple[int, ...]):
    """All least-disagreement fits. No probe labels or true signs enter the fit."""
    by_cost = defaultdict(list)
    for signs in SIGNS:
        cost = sum(x != y for x, y in zip(predict(signs, pairs), observed, strict=True))
        by_cost[cost].append(signs)
    return by_cost[min(by_cost)]


def transfer_report(pairs: tuple[Edge, ...], flips: int, probes: tuple[Edge, ...] = TEST) -> dict:
    if {tuple(sorted(e)) for e in pairs} & {tuple(sorted(e)) for e in probes}:
        raise ValueError("training and test pairs overlap")
    if not 0 <= flips <= len(pairs):
        raise ValueError("invalid error count")
    # Fit once per observed input, including ties. Score every possible world.
    hypotheses = {}
    counts = Counter()
    for truth in SIGNS:
        train = predict(truth, pairs)
        for bad in combinations(range(len(pairs)), flips):
            observed = tuple(bit ^ (i in bad) for i, bit in enumerate(train))
            if observed not in hypotheses:
                fitted = fit(pairs, observed)
                hypotheses[observed] = list(zip(*(predict(s, probes) for s in fitted)))
            for votes, gold in zip(hypotheses[observed], predict(truth, probes), strict=True):
                if len(set(votes)) > 1:
                    counts["abstained"] += 1
                elif votes[0] == gold:
                    counts["correct"] += 1
                else:
                    counts["wrong"] += 1
    return {
        "worlds_and_error_patterns": len(SIGNS) * comb(len(pairs), flips),
        **{key: counts[key] for key in ("correct", "wrong", "abstained")},
    }


def systematic_error() -> dict:
    """A shared source miscoded one scale in every comparison involving it."""
    counts = Counter()
    for truth in SIGNS:
        clean = predict(truth, CROSS_CHECKS)
        for node in NODES:
            observed = tuple(bit ^ (node in edge) for bit, edge in zip(clean, CROSS_CHECKS))
            models = fit(CROSS_CHECKS, observed)
            if len(models) != 1 or predict(models[0], CROSS_CHECKS) != observed:
                raise RuntimeError("expected exactly one perfect fit")
            counts["perfect_fits"] += 1
            for edge in OPPOSITES:
                wrong = predict(models[0], (edge,)) != predict(truth, (edge,))
                subset = "affected" if node in edge else "unaffected"
                counts[subset + "_trials"] += 1
                counts[subset + "_wrong"] += wrong
    return dict(counts)


def report() -> dict:
    return {
        "alignment": alignment_report(),
        "compression": compression_report(),
        "transfer": {
            "held_out_pairs": TEST,
            **{name: {f"{k}_flipped": transfer_report(pairs, k) for k in range(3)}
               for name, pairs in (("two_triangles", ISLANDS), ("one_ring", LOOP))},
        },
        "equal_cost_audit": {
            "held_out_pairs": OPPOSITES,
            **{name: {f"{k}_flipped": transfer_report(pairs, k, OPPOSITES) for k in range(3)}
               for name, pairs in (("repeat_ring", LOOP * 2), ("distinct_pairs", CROSS_CHECKS))},
        },
        "systematic_error": systematic_error(),
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
