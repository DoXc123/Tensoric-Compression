"""Finite perspective and anchor experiments. Bit i is coordinate i, starting at 0."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
import json
from math import log2


def masks(n: int, size: int):
    for indices in combinations(range(n), size):
        yield sum(1 << i for i in indices)


def parity(word: int) -> int:
    return word.bit_count() & 1


def project(word: int, checks: tuple[int, ...]) -> int:
    """One XOR per row of a binary measurement matrix."""
    return sum(parity(word & check) << i for i, check in enumerate(checks))


def binary_entropy(ones: int, total: int) -> float:
    return sum((k / total) * log2(total / k) for k in (ones, total - ones) if k)


def perspective_profile(n: int, target) -> list[dict]:
    """Best possible single-subset reader under a uniform input distribution."""
    answers = [target(x) for x in range(1 << n)]
    prior = binary_entropy(sum(answers), len(answers))
    rows = []
    for size in range(n + 1):
        best = len(answers)
        most_info = 0.0
        count = 0
        for mask in masks(n, size):
            count += 1
            buckets = defaultdict(int)
            for x, y in enumerate(answers):
                buckets[x & mask] += y
            group_size = 1 << (n - size)
            errors = sum(min(y, group_size - y) for y in buckets.values())
            remaining = sum(binary_entropy(y, group_size) for y in buckets.values()) / len(buckets)
            most_info = max(most_info, prior - remaining)
            best = min(best, errors)
        rows.append({"width": size, "subsets": count, "max_information_bits": round(most_info, 9),
                     "best_correct": len(answers) - best})
    return rows


def archive_twins(n: int) -> dict:
    """Two uniform archives differing only in the parity of their full rows."""
    worlds = range(1 << n)
    archives = [[x for x in worlds if parity(x) == y] for y in (0, 1)]
    identical = 0
    for mask in worlds:
        left, right = (Counter(x & mask for x in rows) for rows in archives)
        if left == right:
            identical += 1
    return {"rows_each": len(archives[0]), "shared_rows": len(set(archives[0]) & set(archives[1])),
            "identical_marginals_including_empty": identical, "all_masks": len(worlds)}


def chain(n: int) -> tuple[int, ...]:
    return tuple(3 << i for i in range(n - 1))


def star(n: int) -> tuple[int, ...]:
    return tuple(1 | (1 << i) for i in range(1, n))


def triples(n: int) -> tuple[int, ...]:
    return tuple(sum(1 << ((i + j) % n) for j in range(3)) for i in range(n))


def conflicts(messages, answers) -> set[int]:
    """Coordinate differences between indistinguishable worlds needing different answers."""
    groups = defaultdict(list)
    for x, (message, answer) in enumerate(zip(messages, answers, strict=True)):
        groups[message].append((x, answer))
    return {x ^ y for group in groups.values()
            for (x, a), (y, b) in combinations(group, 2) if a != b}


def minimum_anchors(n: int, messages, answers) -> list[int]:
    """All smallest fixed sets of raw coordinates hitting every conflict."""
    if len(messages) != 1 << n:
        raise ValueError("one message per world required")
    differences = conflicts(messages, answers)
    for size in range(n + 1):
        solutions = [s for s in masks(n, size) if all(s & d for d in differences)]
        if solutions:
            return solutions
    raise AssertionError("all raw coordinates always suffice")


def anchor_profile(n: int, messages, answers) -> dict:
    solutions = minimum_anchors(n, messages, answers)
    message_sizes = Counter(messages)
    first = solutions[0]
    return {"worlds": 1 << n, "distinct_messages": len(message_sizes),
            "largest_group": max(message_sizes.values()),
            "minimum_fixed": first.bit_count(), "optimal_sets": len(solutions),
            "example_coordinates": [i for i in range(n) if (first >> i) & 1]}


def routing_example() -> dict:
    """Two public mode bits name one omitted coordinate of four data bits."""
    worlds = range(64)
    def retained(x):
        mode = x >> 4
        kept = tuple((x >> i) & 1 for i in range(4) if i != mode)
        return mode, kept

    messages = [retained(x) for x in worlds]
    row = anchor_profile(6, messages, worlds)
    # Choose the missing coordinate from the message only, before reading its value.
    routes = {message: message[0] for message in messages}
    augmented = [(m, (x >> routes[m]) & 1) for x, m in enumerate(messages)]
    row.update(adaptive_anchors=1, adaptive_distinct_messages=len(set(augmented)))
    return row


def report() -> dict:
    profiles = {f"parity_{n}": perspective_profile(n, parity) for n in (3, 4, 6, 8)}
    profiles["majority_7"] = perspective_profile(7, lambda x: int(x.bit_count() >= 4))
    profiles["and_8"] = perspective_profile(8, lambda x: int(x == 255))
    models = {
        "chain_8": (8, chain(8)),
        "star_8": (8, star(8)),
        "two_chains_8": (8, tuple(c for c in chain(8) if c != 3 << 3)),
        "global_parity_8": (8, (255,)),
        "triples_6": (6, triples(6)),
        "triples_8": (8, triples(8)),
    }
    anchors = {}
    for name, (n, checks) in models.items():
        worlds = range(1 << n)
        messages = [project(x, checks) for x in worlds]
        anchors[name] = anchor_profile(n, messages, worlds)
    worlds = range(256)
    messages = [project(x, chain(8)) for x in worlds]
    anchors["chain_8_endpoint_difference_only"] = anchor_profile(
        8, messages, [parity(x & 129) for x in worlds])
    anchors["mode_dependent"] = routing_example()
    twins = {n: archive_twins(n) for n in (3, 4, 6, 8)}
    return {"perspectives": profiles, "twins": twins, "anchors": anchors}


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
