"""Offline v0.6 experiment. Decode the last checkpoint, search again and measure predictive gain."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import isfinite, log2
from pathlib import Path

import engine
import frames
from codebase import corpus, discovery, sandbox
from compressor import wire
from supervisor.provider import tiktoken_counter

ROOT = corpus.RUN / "iterative"


def variants(args, tag, offset):
    """Perturb one literal at a time, independently of the discovery boundary search."""
    parsed = frames.literals(args)
    if not parsed:
        return
    pos, kw = parsed
    for i, value in enumerate([*pos, *kw.values()]):
        if type(value) in (str, bytes):
            mark = tag if type(value) is str else tag.encode()
            changes = [value + mark, mark + value]
        elif type(value) in (int, float):
            changes = [value + offset, value - offset]
        elif type(value) in (tuple, list) and value:
            changes = [type(value)([*value, value[-1]]), type(value)([value[0], *value])]
        else:
            continue
        for change in changes:
            p, k = pos.copy(), kw.copy()
            if i < len(pos):
                p[i] = change
            else:
                k[list(kw)[i - len(pos)]] = change
            candidate = frames.write(p, k)
            if sandbox.usable(candidate):
                yield candidate


def signature(args):
    """Ignore whitespace and quoting differences between literal calls."""
    return repr(frames.literals(args))


def probe_links(links, witness, excluded):
    """Score only new identity links on unseen inputs. Labels never enter the codec."""
    plans = []
    for link in links:
        left, right = link["left"], link["right"]
        same, diff = link["same"], link["diff"]
        # KT posterior predictive probability of agreement. A missing link predicts 1/2.
        probability = (len(same) + .5) / (len(same) + len(diff) + 1)
        chosen = {}
        for cell in same + diff:
            for a in variants(cell[0], "Z7", 17):
                key = signature(a)
                if (left, key) not in excluded and (right, key) not in excluded:
                    chosen.setdefault(key, a)
                    if len(chosen) == 4:
                        break
            if len(chosen) == 4:
                break
        plans.extend((left, right, a, probability) for a in chosen.values())
    calls = list(dict.fromkeys((f, a) for l, r, a, _ in plans for f in (l, r)))
    outcomes = dict(zip(calls, witness(calls), strict=True))
    loss = 0.
    counts = Counter(same=0, different=0, unknown=0, missed_differences=0)
    for left, right, args, p in plans:
        a, b = outcomes[left, args], outcomes[right, args]
        if "?" in (a[0], b[0]) or a[0] == b[0] == "e":
            counts["unknown"] += 1
            continue
        match = a == b
        counts["same" if match else "different"] += 1
        counts["missed_differences"] += int(not match and p > .5)
        loss -= log2(p if match else 1 - p)
    scored = counts["same"] + counts["different"]
    return dict(counts, calls=len(calls), scored=scored, loss_bits=loss, gain_bits=scored - loss), calls


def checkpoint(folder, state, data):
    # The state file is the commit point. An interrupted round can replay from the witness cache.
    digest = sha256(data).hexdigest()
    filename = digest + ".tensoric.json"
    discovery.save(folder / filename, data)
    state["artifact"] = filename
    discovery.save(folder / "state.json", wire(state) + b"\n")


def iterate(source, snapshot, witness, validate, count, folder, *, neighbors=3, rounds=6,
            threshold=.001, patience=2):
    """Continue the exact same policy, keeping even rejected pair IDs across restarts."""
    if min(neighbors, rounds, patience) < 1 or not isfinite(threshold) or threshold < 0:
        raise ValueError("use positive limits and a finite nonnegative threshold")
    digest = engine.digest(snapshot)
    seed = engine.Reader(source)
    engine.require(seed.digest == digest, "artifact and corpus differ")
    policy = dict(version=1, seed=sha256(source).hexdigest(), corpus=digest, witness=sandbox.VERSION,
                  tokenizer=count.name, neighbors=neighbors, rounds=rounds, threshold=threshold, patience=patience)
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "state.json"
    if file.exists():
        state = json.loads(file.read_bytes())
        engine.require(state["policy"] == policy, "checkpoint policy or input changed, use another folder")
        data = (folder / state["artifact"]).read_bytes()
        engine.require(sha256(data).hexdigest() + ".tensoric.json" == state["artifact"], "invalid checkpoint")
    else:
        data = source
        state = dict(policy=policy, seed_bytes=len(source), seed_tokens=count(source.decode()), history=[],
                     attempted=[], reserved=[], low_rounds=0, stop=None)
        checkpoint(folder, state, data)

    attempted = set(map(tuple, state["attempted"]))
    reserved = set(map(tuple, state["reserved"]))
    while not state["stop"]:
        before = engine.Reader(data)
        prior = {tuple(sorted((x["left"], x["right"]))) for x in before.knowledge["links"]}
        old_tokens = state["history"][-1]["tokens"] if state["history"] else state["seed_tokens"]
        requested = set()

        def train(asked):
            # Fence off validation calls even if a later boundary search rediscovers one.
            allowed = [x for x in asked if (x[0], signature(x[1])) not in reserved]
            requested.update(allowed)
            values = dict(zip(allowed, witness(allowed), strict=True))
            return [values.get(x, ["?", "reserved for validation"]) for x in asked]

        previous = len(attempted)
        raw, report = discovery.discover(before, snapshot, train, rounds=1, neighbors=neighbors, attempted=attempted)
        after = engine.Reader(raw)
        links = [x for x in after.knowledge["links"] if tuple(sorted((x["left"], x["right"]))) not in prior]
        endpoints = {x[side] for x in links for side in ("left", "right")}
        excluded = {(f, signature(a)) for f, a in requested | set(getattr(witness, "seen", {}))
                    if f in endpoints} | reserved
        for key in endpoints:
            excluded.update((key, signature(a)) for a in after.observations(key))
        validation, calls = probe_links(links, validate, excluded)
        reserved.update((f, signature(a)) for f, a in calls)
        tokens = count(raw.decode())
        delta = tokens - old_tokens
        gain = validation["gain_bits"]
        rate = gain / delta if delta > 0 else None
        # A cost-free improvement counts as progress. Unsupported links provide no evidence either way.
        low = gain <= 0 or (rate is not None and rate <= threshold)
        if links and not validation["scored"]:
            low = False
        state["low_rounds"] = state["low_rounds"] + 1 if low else 0
        row = dict(round=len(state["history"]) + 1, artifact=report["sha256"] + ".tensoric.json",
                   pairs=len(attempted) - previous, training_calls=len(requested), added=len(links),
                   final=report["final"], bytes=len(raw), delta_bytes=len(raw) - len(data),
                   tokens=tokens, delta_tokens=delta, validation=validation, bits_per_added_token=rate)
        state["history"].append(row)
        if not row["pairs"]:
            state["stop"] = "exhausted"
        elif state["low_rounds"] >= patience:
            state["stop"] = "low_gain"
        elif row["round"] >= rounds:
            state["stop"] = "round_limit"
        state.update(attempted=sorted(attempted), reserved=sorted(reserved))
        checkpoint(folder, state, raw)
        data = raw
        print(json.dumps(row), flush=True)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=discovery.DEFAULT)
    parser.add_argument("--out", type=Path, default=ROOT)
    parser.add_argument("--neighbors", type=int, default=3)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--threshold", type=float, default=.001, help="bits per added artifact token")
    parser.add_argument("--patience", type=int, default=2)
    args = parser.parse_args()
    manifest = corpus.verify()
    count = tiktoken_counter()
    args.out.mkdir(parents=True, exist_ok=True)
    suffix = f"{manifest['digest'][:12]}-{sandbox.VERSION}.jsonl"
    training = sandbox.Witness(corpus.LIB, args.out / ("training-" + suffix))
    # Reuse the frozen v0.6 pilot observations without writing to that store.
    old = sandbox.Witness(corpus.LIB, discovery.OUTPUT / ("observations-" + suffix))
    for key, value in old.seen.items():
        training.seen.setdefault(key, value)
    validation = sandbox.Witness(corpus.LIB, args.out / ("validation-" + suffix))
    state = iterate(args.artifact.read_bytes(), corpus.load(), training, validation, count, args.out,
                    neighbors=args.neighbors, rounds=args.rounds, threshold=args.threshold, patience=args.patience)
    print(state["stop"], args.out / state["artifact"])


if __name__ == "__main__":
    main()
