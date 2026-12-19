"""Retrieve source and tested relationships locally. Only benchmark --live calls a reader."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

import engine
from codebase import bm25, corpus, discovery, questions, sandbox, trial
from codebase.savant import Savant, other_jobs
from compressor import wire

QUERY_BYTES = 8192
NEIGHBORS = 3


def span(records, key):
    return key.partition(":")[0], *records[key]["span"]


class Retrieval:
    """Bind the search index and Tensoric evidence to one immutable snapshot."""

    def __init__(self, snapshot, artifact):
        self.reader = engine.Reader(artifact)
        self.snapshot = dict(snapshot)
        engine.require(self.reader.digest == engine.digest(self.snapshot), "artifact and corpus differ")
        self.records = self.reader.records
        engine.check_records(self.records, self.snapshot)
        self.passages = bm25.Passages(self.snapshot)
        self.names = defaultdict(list)
        self.neighbors = defaultdict(set)
        self.keys = sorted(self.records)
        for key in self.keys:
            self.names[key.split("#")[0].replace(":", ".")].append(key)
        for group in self.reader.knowledge["groups"].values():
            for key in group["members"]:
                self.neighbors[key].update(group["members"])
                self.neighbors[key].discard(key)
        for link in self.reader.knowledge["links"]:
            if link["status"] != "untested":
                self.neighbors[link["left"]].add(link["right"])
                self.neighbors[link["right"]].add(link["left"])
        self.functions = bm25.Index(discovery.description(k, self.records[k]) for k in self.keys)

    def anchors(self, query):
        tokens = re.findall(r"\b\w+(?:[.:]\w+)+", query)
        return [key for token in tokens for key in self.names.get(token.replace(":", "."), ())]

    def related(self, key):
        """Prefer cross-file links with witnesses for both agreement and departure."""
        rows = []
        for other in sorted(self.neighbors[key]):
            result = self.reader.compare(key, other)
            if result["copies"] or result["status"] != "answered":
                continue
            cross = key.partition(":")[0] != other.partition(":")[0]
            priority = (not cross, result["value"] != "partial", -len(result["same"]))
            rows.append((priority, other, result))
        return sorted(rows)[:NEIGHBORS]

    def retrieve(self, queries, budget, mode="hybrid"):
        """Use question strings only. Charge labels, observations and code against the same byte limit."""
        if mode not in ("bm25", "definitions", "hybrid") or budget < 0:
            raise ValueError("invalid mode or byte budget")
        queries = list(queries)
        parts, spans, selected, expanded = [], [], set(), []
        remaining = budget

        def include(key, evidence=None):
            nonlocal remaining
            module, start, end = span(self.records, key)
            text = b""
            if evidence:
                text = b"\n" + wire(evidence) + b"\n"
            if key not in selected:
                text += f"\n[{key} bytes {start}:{end}]\n".encode() + self.snapshot[module][start:end] + b"\n"
            if len(text) > remaining:
                return False
            remaining -= len(text)
            parts.append(text)
            if key not in selected:
                spans.append((module, start, end))
                selected.add(key)
            return True

        anchors = []
        if mode != "bm25":
            for query in queries:
                matches = self.anchors(query)
                if not matches:
                    matches = [self.keys[i] for i in self.functions.rank(query)[:1]]
                anchors.append(matches)
            for key in bm25.interleave(anchors):
                include(key)
        direct = len(selected)
        source_bytes = budget - remaining
        comparisons = []
        if mode == "hybrid":
            # Keep at least half the residual allowance available for passage search.
            reserved = remaining // 2
            remaining -= reserved
            seeds = [key for key in bm25.interleave(anchors) if key in selected]
            for key in seeds:
                observed = self.reader.observations(key)
                if observed:
                    include(key, dict(function=key, tested_arguments=observed,
                                      legend="v = returned value, e = raised exception"))
            ranked = {key: self.related(key) for key in seeds}
            seen = set()
            for depth in range(NEIGHBORS):
                for key, rows in ranked.items():
                    if depth >= len(rows):
                        continue
                    _, other, result = rows[depth]
                    pair = tuple(sorted((key, other)))
                    if pair in seen:
                        continue
                    seen.add(pair)
                    proof = dict(left=key, right=other, on_tested_inputs=result["value"],
                                 agreement_examples=result["same"][:2], counterexamples=result["diff"][:2])
                    if include(other, proof):
                        comparisons.append(pair)
                        expanded.append(other.replace(":", "."))
            for key in seeds:
                # The writer's descriptions are search hints. Observations above are executable evidence.
                for note in self.reader.record(key)["notes"]:
                    hint = dict(function=key, proposed_meaning=note["meaning"],
                                proposed_difference=note["difference"], warnings=note["warnings"])
                    if include(key, hint):
                        expanded.append(note["meaning"])
            remaining += reserved

        extra_bytes = budget - remaining - source_bytes
        context, passages = self.passages.select(queries, remaining, spans, expanded)
        context = b"".join(parts).decode() + context
        return context, dict(bytes=len(context.encode()), direct_definitions=direct, direct_bytes=source_bytes,
                             relationship_bytes=extra_bytes, pairs=comparisons, spans=spans + passages)


def coverage(records, spans, asked):
    """Measure evidence after retrieval. Adjacent selected chunks cover a definition together."""
    ranges = defaultdict(list)
    for module, start, end in sorted(spans):
        rows = ranges[module]
        if rows and rows[-1][1] >= start:
            rows[-1][1] = max(rows[-1][1], end)
        else:
            rows.append([start, end])

    def covered(key):
        if key not in records:
            return False
        module, start, end = span(records, key)
        return any(lo <= start and end <= hi for lo, hi in ranges[module])

    named = {key for q in asked for key in q["functions"]}
    complete = [q for q in asked if all(map(covered, q["functions"]))]
    partners = [q["answer"] for q in asked if q["kind"] == "find" and q["answer"] in records]
    return dict(named=sum(map(covered, named)), named_total=len(named), questions=len(complete),
                questions_total=len(asked), changed=sum(q["changed"] for q in complete),
                changed_total=sum(q["changed"] for q in asked),
                reference_partners=sum(map(covered, partners)), indexed_partners=len(partners))


def benchmark(search, asked, budget, call=None, witness=None):
    results = {}
    for mode in ("bm25", "definitions", "hybrid"):
        context, info = search.retrieve([q["question"] for q in asked], budget, mode)
        info["coverage"] = coverage(search.records, info["spans"], asked)
        # A partner may be named by a different question in the batch. Check each search in isolation too.
        isolated = []
        for q in asked:
            if q["kind"] == "find":
                _, packet = search.retrieve([q["question"]], QUERY_BYTES, mode)
                if coverage(search.records, packet["spans"], [q])["reference_partners"]:
                    isolated.append(q["id"])
        info["isolated_partner_hits"] = isolated
        info["context_sha256"] = sha256(context.encode()).hexdigest()
        if call is not None:
            rows, problem = trial.answer(call, mode, context, asked, search.records, witness)
            if problem:
                info["failed"] = problem
            else:
                info.update(scores=trial.score(rows), answers=rows)
        results[mode] = info
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=discovery.DEFAULT)
    parser.add_argument("--budget", type=int, help="maximum UTF-8 bytes for the entire evidence packet")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("query").add_argument("text")
    bench = commands.add_parser("benchmark")
    bench.add_argument("--live", action="store_true", help="send the three evidence packets to Savant for grading")
    args = parser.parse_args()
    if args.budget is not None and args.budget < 0:
        parser.error("budget must be nonnegative")
    corpus.verify()
    source = args.artifact.read_bytes()
    search = Retrieval(corpus.load(), source)
    if args.command == "query":
        context, _ = search.retrieve([args.text], args.budget if args.budget is not None else QUERY_BYTES)
        print(context, end="")
        return

    raw = questions.FILE.read_bytes()
    if sha256(raw).hexdigest() != questions.FROZEN:
        parser.error("questions changed after freezing")
    budget = args.budget if args.budget is not None else len(source) + len(trial.LEGEND.encode())
    folder = discovery.OUTPUT
    folder.mkdir(exist_ok=True)
    call = witness = None
    if args.live:
        if other_jobs() or (trial.RUN / "STOP").exists():
            parser.error("another Savant job or main trial STOP blocks live reads")
        call = Savant(folder, live=True)
        witness = sandbox.Witness(corpus.LIB, folder / f"grading-{search.reader.digest[:12]}-{sandbox.VERSION}.jsonl")
    results = benchmark(search, json.loads(raw), budget, call, witness)
    report = dict(artifact_sha256=sha256(source).hexdigest(), artifact_bytes=len(source), corpus=search.reader.digest,
                  questions=questions.FROZEN, budget=budget, isolated_budget=QUERY_BYTES, results=results)
    path = folder / (sha256(wire(report)).hexdigest()[:16] + ".benchmark.json")
    discovery.save(path, wire(report) + b"\n")
    for mode, info in results.items():
        print(mode, info["bytes"], "bytes", len(info["pairs"]), "comparisons", info["coverage"])
        print("Isolated reference partner hits", info["isolated_partner_hits"])
        if args.live:
            print(info.get("scores") or info["failed"])
    print("Report at", path)


if __name__ == "__main__":
    main()
