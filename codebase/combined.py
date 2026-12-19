"""Replay saved Savant writers, then apply identical question-blind discovery to each."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re

import engine
import frames
from codebase import corpus, discovery, iterate, reach, sandbox, trial
from codebase.savant import Savant
from compressor import wire

ROOT = corpus.RUN / "combined"
DEPTH = 2


def prepare(proposal, records, changes):
    """Repair only uniquely resolved names. Keep ambiguous list arguments and also try unpacking."""
    def resolve(name):
        if name in records:
            return name
        parts = re.sub(r"\(.*\)$", "", name.strip()).replace(":", ".").split(".")
        hits = [k for i in range(1, len(parts))
                if (k := ".".join(parts[:i]) + ":" + ".".join(parts[i:])) in records]
        if len(hits) == 1:
            changes["resolved"] += 1
            return hits[0]
        changes["unresolved"] += 1
        return name

    for group in proposal["groups"]:
        for member in group["members"]:
            member["f"] = resolve(member["f"])
    for joint in proposal["joints"]:
        joint["f"] = resolve(joint["f"])
    for link in proposal["links"]:
        for side in ("left", "right"):
            link[side] = resolve(link[side])
    for row in proposal["groups"] + proposal["links"]:
        for args in list(row["calls"]):
            parsed = frames.literals(args)
            if not parsed:
                continue
            pos, named = parsed
            if len(pos) == 1 and not named and isinstance(pos[0], list) and pos[0]:
                other = frames.write(pos[0], {})
                if other not in row["calls"] and sandbox.usable(other):
                    changes["extra_inputs"] += 1
                    row["calls"].append(other)


def connect(artifacts, windows):
    """Count verified shared links and counterexamples separately, pooling probes across widths."""
    pooled = defaultdict(dict)
    sources = {}
    for key, raw in artifacts.items():
        found, cells = reach.claims(raw)
        sources[key] = found
        for pair, outcomes in cells.items():
            pooled[pair].update(outcomes)
    verdicts = {pair: reach.judge(rows) for pair, rows in pooled.items()}
    result = {}
    for size in trial.SIZES:
        seed, final = sources[size, 0], sources[size, DEPTH]
        discovered = final["shared"] - seed["shared"]
        categories = {
            "writer_shared": {p for p in seed["shared"] if verdicts.get(p) == "shared"},
            "writer_distinct": {p for p in seed["distinct"] if verdicts.get(p) == "distinct"},
            "added_shared": {p for p in discovered if verdicts.get(p) == "shared"},
            "added_partial": {p for p in discovered if verdicts.get(p) == "distinct"},
        }
        result[size] = {k: dict(total=len(pairs), across=sum(reach.reach(windows, *p) != "200k" for p in pairs),
                                pairs=sorted(pairs)) for k, pairs in categories.items()}
    return result


def build():
    digest = corpus.verify()["digest"]
    snapshot = corpus.load()
    records = corpus.extract(snapshot)
    templates = engine.mined(records)
    ROOT.mkdir(exist_ok=True)
    suffix = f"observations-{digest[:12]}-{sandbox.VERSION}.jsonl"
    witness = sandbox.Witness(corpus.LIB, ROOT / suffix)
    for path in (trial.RUN / suffix, discovery.OUTPUT / suffix, iterate.ROOT / suffix.replace("observations-", "training-")):
        for key, outcome in sandbox.Witness(corpus.LIB, path).seen.items():
            witness.seen.setdefault(key, outcome)
    order = trial.ordered(snapshot, 1)
    windows = {s: {k: i for i, part in enumerate(parts) for k in part}
               for s, parts in trial.windows(order).items()}
    report = dict(corpus=digest, witness=sandbox.VERSION, rounds=DEPTH, sizes={})
    cached = Savant(trial.RUN, live=False)
    artifacts = {}
    for size in trial.SIZES:
        arm = "r1-" + size
        changes = Counter()
        raw, receipt = trial.build(cached, arm, trial.reads(order, 1, size), snapshot, records, witness, templates,
                                   prepare=lambda row: prepare(row, records, changes))
        engine.require(raw and not receipt["failed"], f"missing cached writer for {size}")
        row = dict(functions=receipt["functions_named"], reads=receipt["reads"], changes=changes,
                   written=cached.written(arm), history=[])
        report["sizes"][size] = row
        tried = set()
        for depth in range(DEPTH + 1):
            info = {}
            if depth:
                raw, info = discovery.discover(engine.Reader(raw), snapshot, witness, rounds=1,
                                               neighbors=3, attempted=tried)
            artifacts[size, depth] = raw
            name = sha256(raw).hexdigest() + ".tensoric.json"
            discovery.save(ROOT / name, raw)
            row["history"].append(dict(artifact=name, bytes=len(raw), added=info.get("added", 0),
                                       pairs_tried=len(tried), final=info.get("final", {})))
            print(size, depth, row["history"][-1], flush=True)
    report["connections"] = connect(artifacts, windows)
    discovery.save(ROOT / "writers.json", wire(report) + b"\n")
    for size, data in report["connections"].items():
        print(size, {k: (v["total"], v["across"]) for k, v in data.items()})


if __name__ == "__main__":
    build()
