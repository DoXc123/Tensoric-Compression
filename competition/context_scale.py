"""Offline context sweep. Run with python -m competition.context_scale."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
from random import Random

from compressor import decode_rules, encode_rules, wire

HERE = Path(__file__).resolve().parent


def validate(plan):
    comparison = plan["comparison"]
    sweep = comparison["context_sweep"]
    widths = sweep["input_caps"]
    targets = plan["pilot"]["target_unique_journal_tokens"]
    overflow = sweep["overflow_targets"]
    reserve = comparison["narrow_carry_cap"] + sweep["prompt_reserve"]
    if (not widths or sorted(set(widths)) != widths or
            widths[0] != comparison["narrow_input_cap"] or
            widths[-1] != comparison["wide_input_cap"] or
            reserve >= widths[0] or widths[0] - reserve != comparison["narrow_source_target"]):
        raise ValueError("inconsistent context sweep or reserves")
    if (not overflow or not set(overflow) <= set(targets) or min(overflow) <= max(widths)
            or not any(widths[-2] < target <= widths[-1] - reserve for target in targets)):
        raise ValueError("need both a full-width-only fit and genuine overflow")
    if (plan["provider"]["model"] != "subq-savant-1.4" or
            plan["provider"]["reasoning_effort"] != "low"):
        raise ValueError("matched Savant configuration required")
    if not 0 < sweep["minimum_nonfinal_fill"] <= 1:
        raise ValueError("invalid fill requirement")
    return sweep, reserve


def partition(lengths, capacity, min_fill):
    """Return exclusive record ends. Never drop or split a source record."""
    ends, used = [], []
    total = 0
    for i, size in enumerate(lengths):
        if not 0 < size <= capacity:
            raise ValueError("invalid or oversized record")
        if total + size > capacity:
            if total < capacity * min_fill:
                raise ValueError("underfilled nonfinal packet")
            ends.append(i)
            used.append(total)
            total = 0
        total += size
    if not total:
        raise ValueError("empty history")
    return ends + [len(lengths)], used + [total]


def pairs(seed, fields, shared, changes):
    """Neighbor services have related production policies. Preview supersedes locally."""
    rng = Random(seed)
    while True:
        base = [rng.randrange(1, 257) for _ in range(fields)]
        peer = mutate(rng, base, fields - shared)
        yield [(row, mutate(rng, row, changes)) for row in (base, peer)]


def mutate(rng, row, count):
    result = row.copy()
    for i in rng.sample(range(len(row)), count):
        result[i] = (row[i] + rng.randrange(1, 256) - 1) % 256 + 1
    return result


def line(row):
    return wire(row).decode() + "\n"


def journal_rows(index, base, preview):
    # Source ID is the one-based line number in the frozen journal.
    return (line(["owner", "service", index, "production", base]),
            line(["owner", "client", index, "preview", preview]))


def archive_rows(rows, codec):
    """Apply Phase 1B's common exception mask to both production layouts."""
    width = len(rows[0][0])
    fields = ("rule", *map(str, range(width)))
    mode = {"plain": "exact", "tensoric": "differential"}[codec]
    yield line({"version": 1, "codec": codec, "fields": width, "services": len(rows),
                "source": ["owner", "service", "production", "client", "preview"],
                "unit": "ms", "peer_group": 2})
    for start in range(0, len(rows), 2):
        group = rows[start:start+2]
        rules = {str(i): [0, *base] for i, (base, _) in enumerate(group)}
        nodes = encode_rules(rules, mode, fields=fields, cost_aware=True)
        for i, (base, preview) in enumerate(group):
            edits = [j for j in range(width) if base[j] != preview[j]]
            service = start + i
            yield line([service, service + 1, len(rows) + service + 1, nodes[str(i)],
                        sum(1 << j for j in edits), [preview[j] for j in edits]])


def restore(archive):
    """Recover every original record, including scope and source order."""
    header = json.loads(archive[0])
    width, n = header["fields"], header["services"]
    fields = ("rule", *map(str, range(width)))
    if len(archive) != n + 1 or n % 2:
        raise ValueError("incomplete archive")
    output = [None] * (2*n)
    owner, a, primary, b, secondary = header["source"]
    for start in range(0, n, 2):
        group = [json.loads(row) for row in archive[start+1:start+3]]
        nodes = {str(i): row[3] for i, row in enumerate(group)}
        rules, _ = decode_rules(nodes, lambda rule: None, fields=fields)
        for i, (service, first, second, _, mask, values) in enumerate(group):
            if (service != start+i or first != service+1 or second != n+first
                    or not 0 <= mask < 1 << width or mask.bit_count() != len(values)):
                raise ValueError("invalid links or incomplete amendments")
            base = rules[str(i)][1:]
            edits = iter(values)
            preview = [next(edits) if mask >> j & 1 else v for j, v in enumerate(base)]
            output[first-1] = line([owner, a, service, primary, base])
            output[second-1] = line([owner, b, service, secondary, preview])
    return output


def fingerprint(lines):
    h = sha256()
    for row in lines:
        h.update(row.encode())
    return h.hexdigest()


def measure(plan, target, shared, count, export=None):
    sweep, reserve = validate(plan)
    if target not in plan["pilot"]["target_unique_journal_tokens"]:
        raise ValueError("unregistered target")
    records, lengths = [[], []], [[], []]
    rows = []
    distinct = set()
    tokens = 0
    for group in pairs(sweep["fixture_seed"], sweep["fixture_fields"], shared,
                       sweep["preview_changed_fields"]):
        for base, preview in group:
            for j, text in enumerate(journal_rows(len(rows), base, preview)):
                size = count(text)
                records[j].append(text)
                lengths[j].append(size)
                tokens += size
            distinct.update((bytes(v-1 for v in base), bytes(v-1 for v in preview)))
            rows.append((base, preview))
        if tokens >= target:
            break
    journal = records[0] + records[1]
    sizes = lengths[0] + lengths[1]
    if len(distinct) != len(journal):
        raise ValueError("duplicate policy payloads")
    source_hash = fingerprint(journal)
    starts = list(accumulate(sizes, initial=0))
    n = len(rows)
    distances = [starts[n+i] - starts[i+1] for i in range(n)]
    report = {"target": target, "shared_fields": shared, "services": n,
              "distinct_payloads": len(distinct), "source_tokens": tokens,
              "source_sha256": source_hash, "min_link_gap": min(distances),
              "max_link_gap": max(distances), "widths": {}, "archives": {}}
    if export:
        export.mkdir(parents=True, exist_ok=True)
        (export / "source.jsonl").write_bytes("".join(journal).encode())
    for cap in sweep["input_caps"]:
        capacity = cap - reserve
        ends, used = partition(sizes, capacity, sweep["minimum_nonfinal_fill"])
        spans = sum(bisect_right(ends, i) != bisect_right(ends, i+n) for i in range(n))
        report["widths"][str(cap)] = {
            "raw_one_pass": len(ends) == 1, "stressed": tokens > cap,
            "packet_ends": ends, "packet_tokens": used, "split_links": spans}
        if target in sweep["overflow_targets"] and (len(ends) < 2 or not spans):
            raise ValueError("failed overflow or cross-packet coverage")
    for codec in ("plain", "tensoric"):
        encoded = list(archive_rows(rows, codec))
        if restore(encoded) != journal:
            raise ValueError("source reconstruction failed")
        total = sum(map(count, encoded))
        report["archives"][codec] = {
            "tokens": total, "sha256": fingerprint(encoded), "round_trip": True,
            "fits": [cap for cap in sweep["input_caps"] if total + reserve <= cap]}
        if export:
            (export / (codec + ".jsonl")).write_bytes("".join(encoded).encode())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=HERE / "pilot.example.json")
    parser.add_argument("--target", type=int)
    parser.add_argument("--export", type=Path, help="directory for generated JSONL")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    import tiktoken
    plan = json.loads(args.config.read_bytes())
    sweep, reserve = validate(plan)
    tokenizer = plan["provider"]["packing_tokenizer"]
    enc = tiktoken.get_encoding(tokenizer)
    def count(text):
        return len(enc.encode_ordinary(text))
    targets = [args.target] if args.target else plan["pilot"]["target_unique_journal_tokens"]
    report = {"schema": "context-preflight/v1", "model_calls": 0,
              "manifest_sha256": sha256(wire(plan)).hexdigest(),
              "tokenizer": tokenizer, "version": tiktoken.__version__,
              "reserve": reserve, "runs": []}
    for target in targets:
        for shared in sweep["peer_shared_fields"]:
            path = args.export / f"{target}-{shared}" if args.export else None
            row = measure(plan, target, shared, count, path)
            report["runs"].append(row)
            print(target, shared, row["source_tokens"],
                  *(a["tokens"] for a in row["archives"].values()), flush=True)
    if args.report:
        args.report.write_bytes(wire(report) + b"\n")


if __name__ == "__main__":
    main()
