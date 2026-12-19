"""Generate fresh executable find questions after discovery stops. No model or question bank."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import engine
from codebase import bm25, corpus, discovery, hybrid, iterate, sandbox
from compressor import wire
from supervisor.provider import tiktoken_counter

LIMIT = 8  # maximum candidate functions an execution-assisted reader may test per packet


def functions(reader):
    return sorted(k for k, r in reader.records.items()
                  if "." not in k.partition(":")[2] and "#" not in k and not r["fields"].get("async"))


def relation(target, partner):
    """Match both returns, or distinguish a single departure. Two errors never establish agreement."""
    if any(v[0] != "v" for v in target) or any(v[0] == "?" for v in partner):
        return None
    matches = tuple(a == b for a, b in zip(target, partner, strict=True))
    return {(True, True): "both", (True, False): "first", (False, True): "second"}.get(matches)


def tasks(seed, snapshot, witness, excluded, *, replication=False):
    """Fix the sampling frame from the seed alone. Exclude inputs used in training or validation."""
    keys = functions(seed)
    docs = [discovery.description(k, seed.records[k]) for k in keys]
    index = bm25.Index(docs)
    copies = engine.copied_records(snapshot, seed.records, keys)
    roots = {f: row[0] for row in copies for f in row}
    named = set(engine.named(seed.knowledge))
    plans = []
    for key, doc in zip(keys, docs):
        if key not in named:
            continue
        partners = [keys[i] for i in index.rank(doc)
                    if key.partition(":")[0] != keys[i].partition(":")[0]
                    and roots.get(key, key) != roots.get(keys[i], keys[i])][:6]
        chosen = {}
        for a, value in seed.observations(key).items():
            if value[0] != "v" or not a:
                continue
            tag, offset = (" P8&", 41) if replication else ("Q4/", 29)
            for candidate in iterate.variants(a, tag, offset):
                sig = iterate.signature(candidate)
                if sig not in excluded:
                    chosen.setdefault(sig, candidate)
                if len(chosen) == 2:
                    break
            if len(chosen) == 2:
                break
        if len(chosen) == 2 and partners:
            plans.append((key, list(chosen.values()), partners))
    calls = list(dict.fromkeys((f, a) for key, args, partners in plans for f in [key, *partners] for a in args))
    seen = dict(zip(calls, witness(calls), strict=True))
    rows = []
    for key, args, partners in plans:
        target = [seen[key, a] for a in args]
        # Exclude two constant returns and trivial identity functions from this transfer test.
        if any(v[0] != "v" for v in target) or not discovery.informative(list(zip(args, target))):
            continue
        by_kind = defaultdict(list)
        for other in partners:
            kind = relation(target, [seen[other, a] for a in args])
            if kind:
                by_kind[kind].append(other)
        for kind, references in sorted(by_kind.items()):
            request = "both calls" if kind == "both" else f"only the {kind} call and differs on the other"
            name = key.replace(":", ".")
            question = (f"Find a public function in another module that, given the same arguments, "
                        f"matches {name} on {request}. The calls are {name}({args[0]}) and {name}({args[1]}).")
            rows.append(dict(question=question, key=key, args=args, kind=kind, references=references))
    return rows, dict(targets=len(plans), calls=len(calls))


def candidates(spans, eligible, key, roots):
    """Read only complete functions, in packet order, resolving byte offsets through the shared index."""
    covered = []
    for module, start, end in spans:
        if covered and covered[-1][0] == module and covered[-1][2] == start:
            covered[-1][2] = end
        else:
            covered.append([module, start, end])
    found = {}
    for module, lo, hi in covered:
        if module != key.partition(":")[0]:
            for start, end, other in eligible[module]:
                if lo <= start and end <= hi and roots.get(key, key) != roots.get(other, other):
                    found[other] = None
    return list(found)[:LIMIT]


def lexical_packet(search, question, budget, keys, guided=False):
    """Rank by the queried name. Optionally spend leftover bytes on tested Tensoric neighbors."""
    spans, parts = [], []
    for anchor in dict.fromkeys(search.anchors(question)):
        module, _, name = anchor.partition(":")
        ranked = [search.keys[i] for i in search.functions.rank(name)]
        if guided:
            ranked.extend(other for _, other, _ in search.related(anchor))
        for key in dict.fromkeys(ranked):
            if key not in keys or key.partition(":")[0] == module:
                continue
            span = hybrid.span(search.records, key)
            source, lo, hi = span
            part = f"\n[{key} bytes {lo}:{hi}]\n".encode() + search.snapshot[source][lo:hi] + b"\n"
            if len(part) <= budget and span not in spans:
                spans.append(span)
                parts.append(part)
                budget -= len(part)
    text = b"".join(parts)
    return text.decode(), dict(bytes=len(text), spans=spans)


def evaluate(search, rows, mode, budget, witness, count):
    eligible = defaultdict(list)
    keys = functions(search.reader)
    roots = {f: row[0] for row in engine.copied_records(search.snapshot, search.records, keys) for f in row}
    for k in keys:
        module, lo, hi = hybrid.span(search.records, k)
        eligible[module].append((lo, hi, k))
    for group in eligible.values():
        group.sort()
    packets = []
    for row in rows:
        if mode in ("function_bm25", "guided"):
            text, info = lexical_packet(search, row["question"], budget, keys, guided=mode == "guided")
        else:
            text, info = search.retrieve([row["question"]], budget, mode)
        choices = candidates(info["spans"], eligible, row["key"], roots)
        packets.append(dict(bytes=info["bytes"], tokens=count(text), choices=choices,
                            context_sha256=sha256(text.encode()).hexdigest()))
    calls = list(dict.fromkeys((f, a) for row, packet in zip(rows, packets)
                               for f in [row["key"], *packet["choices"]] for a in row["args"]))
    seen = dict(zip(calls, witness(calls), strict=True))
    for row, packet in zip(rows, packets):
        key = row["key"]
        target = [seen[key, a] for a in row["args"]]
        for other in packet["choices"]:
            if relation(target, [seen[other, a] for a in row["args"]]) == row["kind"]:
                packet["answer"] = other
                break
    exceptions = [p for p, q in zip(packets, rows) if q["kind"] != "both"]
    return dict(correct=sum("answer" in p for p in packets), total=len(rows),
                exceptions=sum("answer" in p for p in exceptions), exceptions_total=len(exceptions),
                bytes=sum(p["bytes"] for p in packets), tokens=sum(p["tokens"] for p in packets),
                unique_calls=len(calls), packets=packets)


def run(folder, snapshot, witness, count, budget, *, replication=False):
    state = json.loads((folder / "state.json").read_bytes())
    policy = state["policy"]
    engine.require(state["stop"] and policy["corpus"] == engine.digest(snapshot)
                   and policy["witness"] == sandbox.VERSION and policy["tokenizer"] == count.name,
                   "need completed discovery with matching corpus, witness and tokenizer")

    def read(name):
        data = (folder / name).read_bytes()
        engine.require(sha256(data).hexdigest() + ".tensoric.json" == name, "invalid checkpoint")
        return data

    source = read(policy["seed"] + ".tensoric.json")
    seed = engine.Reader(source)
    excluded = {iterate.signature(a) for k in set(engine.named(seed.knowledge)) for a in seed.observations(k)}
    excluded.update(sig for _, sig in state["reserved"])
    suffix = f"{seed.digest[:12]}-{sandbox.VERSION}.jsonl"
    for path in (discovery.OUTPUT / ("observations-" + suffix), folder / ("training-" + suffix)):
        if path.exists():
            excluded.update(iterate.signature(a) for _, a in sandbox.Witness(corpus.LIB, path).seen)
    if replication:
        original = folder / ("transfer-" + suffix)
        engine.require(original.exists(), "run the first transfer test before replication")
        excluded.update(iterate.signature(a) for _, a in sandbox.Witness(corpus.LIB, original).seen)
    rows, design = tasks(seed, snapshot, witness, excluded, replication=replication)
    if replication:
        design["replication"] = True
    report = dict(policy=policy, budget=budget, candidate_limit=LIMIT, design=design, questions=rows, results={})
    search = hybrid.Retrieval(snapshot, source)
    for mode in ("bm25", "definitions", "function_bm25", "hybrid", "guided"):
        report["results"][mode] = evaluate(search, rows, mode, budget, witness, count)
    for row in state["history"]:
        current = hybrid.Retrieval(snapshot, read(row["artifact"]))
        for mode, prefix in (("hybrid", "round"), ("guided", "guided-round")):
            result = evaluate(current, rows, mode, budget, witness, count)
            result["artifact"] = row["artifact"]
            report["results"][f"{prefix}-{row['round']}"] = result
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=iterate.ROOT)
    parser.add_argument("--budget", type=int, default=hybrid.QUERY_BYTES)
    parser.add_argument("--replication", action="store_true", help="use new inputs outside the first transfer cache")
    args = parser.parse_args()
    digest = corpus.verify()["digest"]
    stage = "replication" if args.replication else "transfer"
    witness = sandbox.Witness(corpus.LIB, args.out / f"{stage}-{digest[:12]}-{sandbox.VERSION}.jsonl")
    report = run(args.out, corpus.load(), witness, tiktoken_counter(), args.budget, replication=args.replication)
    output = args.out / (sha256(wire(report)).hexdigest()[:16] + ".transfer.json")
    discovery.save(output, wire(report) + b"\n")
    for mode, row in report["results"].items():
        print(mode, {k: v for k, v in row.items() if k != "packets"})
    print(output)


if __name__ == "__main__":
    main()
