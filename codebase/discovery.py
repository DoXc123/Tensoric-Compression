"""Find cross-module comparisons from a frozen Tensoric artifact, before questions exist."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import engine
import frames
from codebase import bm25, corpus, sandbox
from compressor import wire

DEFAULT = corpus.RUN / "main/r1-200k.tensoric.json"
OUTPUT = corpus.RUN / "hybrid"


def description(key, record):
    """Use a function's own name and contract, without its module prefix."""
    fields = record["fields"]
    parameters = [name[2:] for name in fields if name.startswith("p.")]
    return " ".join([key.partition(":")[2], fields.get("doc", ""), *parameters])


def probes(observed):
    """Keep runnable examples, including failures when a function also returned a value."""
    calls = [args for args in observed if args and sandbox.usable(args)]
    if not any(observed[a][0] == "v" for a in calls):
        return []
    return calls


def informative(same):
    """Require two distinct values and at least one transformation. Reject echo-only matches."""
    if len({value[1] for _, value in same}) < 2:
        return False
    for args, value in same:
        pos, named = frames.literals(args)
        if value[1] not in {repr(x) for x in [*pos, *named.values()]}:
            return True
    return False


def challenge(links, witness):
    """Try to break apparent agreements with other partners' examples and more boundary inputs."""
    examples = defaultdict(dict)
    for link in links:
        for side in ("left", "right"):
            for cell in link["same"] + link["diff"]:
                examples[link[side]][cell[0]] = None
    tests = []
    for link in links:
        if link["diff"]:
            continue
        left, right = link["left"], link["right"]
        args = list(examples[left] | examples[right])
        extra = engine.search(args)
        # Both / and the empty /tmp working directory are mount points in the sandbox.
        # Include an ordinary directory and file when testing filesystem predicates.
        if any(frames.literals(a) in [(["/"], {}), (["."], {})] for a in args):
            extra.extend(["'/usr/bin'", "'/usr/bin/python3'"])
        # Text and byte strings often exercise different branches.
        for a in args:
            pos, named = frames.literals(a)
            if len(pos) == 1 and not named and type(pos[0]) in (str, bytes):
                other = frames.carry("text(a)" if isinstance(pos[0], bytes) else "bytes(a)", a)
                if other is not None:
                    extra.append(other)
        fresh = set(args + extra) - {row[0] for row in link["same"]}
        tests.append((link, sorted(fresh)))
    asked = list(dict.fromkeys((link[side], a) for link, args in tests for side in ("left", "right") for a in args))
    results = dict(zip(asked, witness(asked), strict=True))
    for link, args in tests:
        _, same, diff, unknown = engine.verdict(
            [(a, results[link["left"], a]) for a in args], [(a, results[link["right"], a]) for a in args])
        link["same"].extend(same)
        link["diff"].extend(diff)
        link["searched"] += len(args) - unknown
        if diff:
            link["status"] = "partial"
    return len(asked)


def discover(reader, snapshot, witness, *, rounds=2, neighbors=3, attempted=None):
    """Extend tested links only. A new endpoint can propose further comparisons next round."""
    engine.require(engine.digest(snapshot) == reader.digest, "artifact and corpus differ")
    records, knowledge = reader.records, reader.knowledge
    # Only module-level functions take literal arguments without a constructed instance.
    keys = sorted(key for key, row in records.items()
                  if "." not in key.partition(":")[2] and not row["fields"].get("async") and "#" not in key)
    docs = {key: description(key, records[key]) for key in keys}
    index = bm25.Index(docs.values())
    meanings = defaultdict(list)
    tried = set()
    for group in knowledge["groups"].values():
        for key in group["members"]:
            meanings[key].append(group["meaning"])
        tried.update(combinations(sorted(group["members"]), 2))
    for link in knowledge["links"]:
        tried.add(tuple(sorted((link["left"], link["right"]))))
    copies = engine.copied_records(snapshot, records, keys)
    roots = {f: group[0] for group in copies for f in group}
    if attempted is not None:
        tried.update(attempted)
    active = set(engine.named(knowledge)) & docs.keys()
    observations = {key: reader.observations(key) for key in active}
    additions, history = [], []
    for _ in range(rounds):
        candidates = {}
        for key in sorted(active):
            calls = probes(observations[key])
            if not calls or neighbors <= 0:
                continue
            query = " ".join([docs[key], *meanings[key]])
            count = 0
            for i in index.rank(query):
                other = keys[i]
                pair = tuple(sorted((key, other)))
                if pair in tried or key.partition(":")[0] == other.partition(":")[0]:
                    continue
                if roots.get(key, key) == roots.get(other, other):
                    continue
                tried.add(pair)
                if attempted is not None:
                    attempted.add(pair)
                examples = list(dict.fromkeys(calls + probes(observations.get(other, {}))))
                candidates[key, other] = examples + engine.search(examples)[:6]
                count += 1
                if count >= neighbors:
                    break
        if not candidates:
            break

        asked = list(dict.fromkeys((f, a) for pair, args in candidates.items() for f in pair for a in args))
        outcomes = dict(zip(asked, witness(asked), strict=True))
        new, counts = set(), Counter()
        for (left, right), args in candidates.items():
            status, same, diff, unknown = engine.verdict(
                [(a, outcomes[left, a]) for a in args], [(a, outcomes[right, a]) for a in args])
            if not informative(same):
                continue
            counts[status] += 1
            additions.append(dict(left=left, right=right, form="", proposed="same", status=status,
                                  why="BM25 candidate tested on shared literal arguments.",
                                  same=same, diff=diff, searched=len(args) - unknown))
            if right not in observations:
                new.add(right)
        history.append(dict(pairs=len(candidates), calls=len(asked), kept=dict(counts)))
        if not new:
            break
        active = new
        for key in new:
            observations[key] = {}
        for link in additions:
            if link["right"] in new:
                for args, value in link["same"]:
                    observations[link["right"]][args] = value
    checked = challenge(additions, witness)
    links = sorted(knowledge["links"] + additions, key=wire)
    raw, receipt = engine.compress(snapshot, records, dict(knowledge, links=links), templates=engine.mined(records))
    return raw, dict(rounds=history, challenge_calls=checked, final=dict(Counter(x["status"] for x in additions)),
                     added=len(additions), bytes=receipt["bytes"], sha256=receipt["sha256"],
                     pairs=[[x["left"], x["right"], x["status"]] for x in additions])


def save(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=DEFAULT)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--neighbors", type=int, default=3)
    args = parser.parse_args()
    if min(args.rounds, args.neighbors) < 1:
        parser.error("rounds and neighbors must be positive")
    corpus.verify()
    source = args.artifact.read_bytes()
    reader = engine.Reader(source)
    OUTPUT.mkdir(exist_ok=True)
    store = OUTPUT / f"observations-{reader.digest[:12]}-{sandbox.VERSION}.jsonl"
    witness = sandbox.Witness(corpus.LIB, store)
    raw, report = discover(reader, corpus.load(), witness, rounds=args.rounds, neighbors=args.neighbors)
    report.update(source_sha256=sha256(source).hexdigest(), source_bytes=len(source), corpus=reader.digest,
                  neighbors=args.neighbors, max_rounds=args.rounds, witness=sandbox.VERSION)
    prefix = OUTPUT / sha256(wire(report)).hexdigest()[:16]
    path = prefix.with_suffix(".tensoric.json")
    save(path, raw)
    save(prefix.with_suffix(".discovery.json"), wire(report) + b"\n")
    print(report["rounds"])
    print("After counterexample search", report["final"])
    print(f'{report["added"]} new comparisons, {len(raw):,} bytes. Artifact at {path}')


if __name__ == "__main__":
    main()
