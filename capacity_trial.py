"""Offline context-capacity controls. One disjoint source pass at each token cap."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from base_codec import require
from competition.context_scale import partition
from compressor import wire
from grounding import mentions
import planted
import slice_live
from supervisor.provider import tiktoken_counter


def digest(text):
    return sha256(text.encode()).hexdigest()


def block(entry):
    source, text = entry
    return f"=== Report {source} ===\n{text}\n\n"


def development(seed=10001, collections=60):
    # Fresh prose. Exclude intentional reprints and namespace IDs before packing.
    entries = []
    for group in range(seed, seed + collections):
        corpus = planted.generate(group)
        for key in corpus["order"]:
            text = corpus["documents"][key]
            if "verbatim reprint of report" in text:
                continue
            uid = f"G{group}-{key}"
            entries.append((uid, text.replace(f"Report {key} ", f"Report {uid} ", 1)))
    Random(seed).shuffle(entries)
    return entries


def allocate(sizes, total):
    """Same aggregate generation allowance at every cap, including reasoning."""
    n = sum(sizes)
    quotas = [tokens * total // n for tokens in sizes]
    order = sorted(range(len(sizes)), key=lambda i: -(sizes[i] * total % n))
    for i in order[:total - sum(quotas)]:
        quotas[i] += 1
    require(min(quotas) > 0, "generation budget too small")
    return quotas


def arm(entries, sizes, cap, count, framing=2048, generation=32000):
    """Pack in source order. Reserve the same total output across all arms."""
    require(entries and len(entries) == len(sizes) and len(dict(entries)) == len(entries), "source IDs")
    require(framing > 0 and generation > 0 and cap > framing + generation, "invalid capacity")
    # For packet size s, s + ceil(s * generation / total) + framing must fit.
    total = sum(sizes)
    capacity = (cap - framing) * total // (total + generation)
    ends, used = partition(sizes, capacity, .95)
    packets, seen, local = [], [], {}
    start = 0
    for i, (end, size, allowance) in enumerate(zip(ends, used, allocate(used, generation))):
        chunk = entries[start:end]
        text = "".join(map(block, chunk))
        require(count(text) == size, "nonadditive token boundaries, remeasure packets")
        request = slice_live.body(slice_live.EXTRACT_SYSTEM, text, slice_live.EXTRACT_SCHEMA,
                                  "extraction", max_tokens=allowance)
        # Tokenize message content as received, not HTTP JSON escape characters.
        shell = slice_live.body(slice_live.EXTRACT_SYSTEM, "", slice_live.EXTRACT_SCHEMA,
                                "extraction", max_tokens=allowance)
        overhead = count(slice_live.wire(shell))
        require(overhead <= framing and size + framing + allowance <= cap, "request over cap")
        # This control sees only its packet. It cannot consult other packets or questions.
        docs = dict(chunk)
        reference = []
        for source, label, cohort, value, key, (_, lo, hi) in mentions(docs):
            local.setdefault(key, []).append((source, label, cohort, value, i))
            reference.append(dict(source=source, local_label=label, definition=key, cohort=cohort,
                                  hours=-1 if value is None else value,
                                  quote=docs[source].encode()[lo:hi].decode()))
        reference_tokens = count(slice_live.wire({"claims": reference, "reprints": [], "rules": []}))
        seen.extend(chunk)
        packets.append(dict(start=start, end=end, source_tokens=size, output_limit=allowance,
                            estimated_framing=overhead, reference_tokens=reference_tokens,
                            source_hash=digest(text),
                            request_hash=digest(slice_live.wire(request))))
        start = end
    require(seen == entries, "gap, duplicate or order change")
    # Independent question-free verification after union. Count one link per source pair.
    pairs = set()
    for rows in local.values():
        members = sorted(set((s, packet) for s, _, _, _, packet in rows))
        for j, (s, p) in enumerate(members):
            for other, q in members[j+1:]:
                pairs.add((s, other, p != q))
    frozen = {key: [row[:-1] for row in rows] for key, rows in local.items()}
    return dict(cap=cap, source_allowance=capacity, reads=len(packets), reports=len(seen),
                source_tokens=sum(used), source_hash=digest("".join(map(block, seen))),
                extraction_hash=sha256(wire(frozen)).hexdigest(), mentions=sum(map(len, local.values())),
                cross_packet_pairs=sum(cross for _, _, cross in pairs), pairs=len(pairs), packets=packets)


def run(entries, targets, caps, count, framing=2048, generation=32000):
    sizes = [count(block(entry)) for entry in entries]
    profiles = []
    for target in targets:
        end = 0
        total = 0
        while end < len(entries) and total + sizes[end] <= target:
            total += sizes[end]
            end += 1
        require(total >= .99*target, "insufficient source text for target")
        arms = [arm(entries[:end], sizes[:end], c, count, framing, generation) for c in caps]
        require(len({(a["source_hash"], a["extraction_hash"]) for a in arms}) == 1,
                "source or deterministic extraction changed with capacity")
        profiles.append(dict(target=target, actual=total, arms=arms))
    return profiles


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/capacity/control.json"))
    parser.add_argument("--caps", type=int, nargs="+", default=[200000, 400000, 1000000, 1100000])
    parser.add_argument("--targets", type=int, nargs="+", default=[800000, 1000000])
    parser.add_argument("--framing", type=int, default=2048)
    parser.add_argument("--generation", type=int, default=32000)
    args = parser.parse_args()
    count = tiktoken_counter()
    profiles = run(development(), args.targets, args.caps, count, args.framing, args.generation)
    summary = dict(mode="offline template control", tokenizer=count.name, model=slice_live.MODEL,
                   framing=args.framing, generation=args.generation, profiles=profiles)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2))
    for p in profiles:
        for a in p["arms"]:
            print(p["actual"], a["reports"], a["cap"], a["reads"], a["mentions"],
                  a["cross_packet_pairs"], a["pairs"], [x["source_tokens"] for x in a["packets"]])


if __name__ == "__main__":
    main()
