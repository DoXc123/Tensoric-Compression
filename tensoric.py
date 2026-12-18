"""Finite experiment for Tensoric Compression. No language model or network."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import log2
from random import Random


@dataclass(frozen=True)
class Field:
    frame: str
    label: str
    observation: str
    predicate: str


# An observation names a family of potentially comparable measurements.
# It does not assert that the local predicates are interchangeable.
FIELDS = (
    Field("A", "commitment", "return", "returned within 24 hours"),
    Field("A", "continuity", "goal", "kept the original goal"),
    Field("B", "resumption", "return", "returned within 7 days"),
    Field("B", "incentive", "reward", "was offered a bonus"),
    Field("C", "commitment", "goal", "kept the original goal"),
    Field("C", "bonus", "reward", "was offered a bonus"),
)
Column = tuple[int, ...]
Table = tuple[Column, ...]
POLICIES = ("local", "label", "overlap", "all")
CASES = ("shared", "independent", "confounded")


def fixture(case: str = "shared", n: int = 256, seed: int = 17) -> Table:
    """Synthetic, row-aligned binary observations. Each row is one episode."""
    if case not in CASES or not 8 <= n <= 65535 or n % 8:
        raise ValueError("use a known case and a positive multiple of 8 up to 65535")
    rng = Random(seed)
    episodes = list(range(8)) * (n // 8)
    rng.shuffle(episodes)
    if case == "independent":
        return tuple(tuple(rng.randrange(2) for _ in episodes) for _ in FIELDS)

    early = tuple(i & 1 for i in episodes)
    goal = tuple((i >> 1) & 1 for i in episodes)
    reward = tuple(i >> 2 for i in episodes)
    # A biased sample makes keeping the goal and returning early coincide.
    if case == "confounded":
        goal = early
    week = list(early)
    late = rng.sample([i for i, bit in enumerate(early) if not bit], k=max(1, n // 64))
    for i in late:
        week[i] = 1
    return early, goal, tuple(week), reward, goal, reward


def entropy(values) -> float:
    counts = Counter(values)
    n = counts.total()
    if not n:
        raise ValueError("empty sample")
    return -sum((k / n) * log2(k / n) for k in counts.values())


def conditional_entropy(target: Column, given: Column) -> float:
    """Empirical H(target | given), bits per episode."""
    return entropy(zip(target, given, strict=True)) - entropy(given)


def eligible(policy: str, i: int, j: int) -> bool:
    a, b = FIELDS[i], FIELDS[j]
    if policy == "all":
        return True
    if policy == "label":
        return a.label == b.label
    if policy == "overlap":
        return a.observation == b.observation
    return False


def encode(table: Table, policy: str = "overlap") -> str:
    """Return a literal bit string, without byte padding. Schema is pre-shared."""
    if policy not in POLICIES or len(table) != len(FIELDS):
        raise ValueError("unknown policy or wrong field count")
    n = len(table[0])
    if not 1 <= n <= 65535:
        raise ValueError("episode count out of range")
    width = max(1, (n - 1).bit_length())
    parts = [f"{n:016b}"]
    for i, col in enumerate(table):
        if len(col) != n or any(type(x) is not int or x not in (0, 1) for x in col):
            raise ValueError("expected aligned binary columns")
        best = "0" + "".join(map(str, col))
        for j in range(i):
            if not eligible(policy, i, j):
                continue
            flips = [k for k in range(n) if col[k] != table[j][k]]
            if 4 + n.bit_length() + width * len(flips) >= len(best):
                continue
            best = f"1{j:03b}{len(flips):0{n.bit_length()}b}"
            best += "".join(f"{k:0{width}b}" for k in flips)
        parts.append(best)
    return "".join(parts)


def decode(bits: str, *, drop_residuals: bool = False) -> Table:
    """Decode without the original table. Dropping residuals is a diagnostic."""
    if set(bits) - {"0", "1"}:
        raise ValueError("non-binary stream")
    offset = 0

    def read(width: int) -> int:
        nonlocal offset
        offset += width
        if offset > len(bits):
            raise ValueError("truncated stream")
        return int(bits[offset - width:offset], 2)

    n = read(16)
    if n == 0:
        raise ValueError("zero episodes")
    width = max(1, (n - 1).bit_length())
    table: list[Column] = []
    for _ in FIELDS:
        if read(1) == 0:
            table.append(tuple(read(1) for _ in range(n)))
            continue
        parent = read(3)
        if parent >= len(table):
            raise ValueError("forward reference")
        col = list(table[parent])
        previous = -1
        for _ in range(read(n.bit_length())):
            k = read(width)
            if not previous < k < n:
                raise ValueError("invalid residual index")
            if not drop_residuals:
                col[k] ^= 1
            previous = k
        table.append(tuple(col))
    if offset != len(bits):
        raise ValueError("trailing bits")
    return tuple(table)


def errors(a: Table, b: Table) -> int:
    return sum(x != y for p, q in zip(a, b, strict=True)
               for x, y in zip(p, q, strict=True))


def main() -> None:
    print("Fixed six-field schema | 256 episodes | seed 17 | lengths in bits")
    print(f"{'case':<15}" + "".join(f"{p:>10}" for p in POLICIES))
    for case in CASES:
        table = fixture(case)
        streams = [encode(table, p) for p in POLICIES]
        if any(decode(stream) != table for stream in streams):
            raise RuntimeError("round trip failed")
        print(f"{case:<15}" + "".join(f"{len(s):>10}" for s in streams))
    table = fixture()
    reduced = decode(encode(table), drop_residuals=True)
    late = [i for i, (a, b) in enumerate(zip(table[0], table[2])) if b and not a]
    print(f"Shared sample | late returns at zero-based rows {late}")
    print(f"Without residuals | {errors(table, reduced)} wrong cells, "
          f"{sum(reduced[2][i] for i in late)}/{len(late)} late returns preserved")
    for case in ("shared", "confounded"):
        early, goal, week, *_ = fixture(case)
        print(f"{case} | H(goal | early) = {conditional_entropy(goal, early):.3f}, "
              f"H(week | early) = {conditional_entropy(week, early):.3f} bits/episode")


if __name__ == "__main__":
    main()
