"""Phase 1B. Compare whole rules and individual visit exceptions under fixed caps."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random

from compressor import decode_rules, encode_rules, wire
from extended_trial import FIELDS, compact_rules, generate
from savant_reader import write_once

WIDTHS = (7, 12, 24, 48)
CARDINALITIES = (4, 32)
OVERLAPS = (0.25, 0.90)
EXCEPTIONS = (0.05, 0.40)
SEEDS = (731905, 731906, 731907)
FRACTIONS = (0.25, 0.50, 0.75)
TOKENIZER = "o200k_base"
LAYOUTS = ("exact", "differential", "mask", "shared")


def measure(data, tokens):
    return {"bytes": len(data), "tokens": tokens(data),
            "sha256": sha256(data).hexdigest()}


def original_trial(tokens, seed):
    """Replicate the seven-field comparison, charging the dictionary and ID map."""
    rules, _ = generate(seed)
    vocab = {str(i): sorted({r[i] for r in rules.values() if len(r) > i})
             for i in (0, 1, 3, 4, 5)}
    results = {}
    for tagged, compact, layout in product((False, True), (False, True), ("exact", "differential")):
        values = vocab if tagged else {}
        coded = {k: [values[str(i)].index(v) if str(i) in values else v
                     for i, v in enumerate(r)] for k, r in rules.items()}
        local, names = compact_rules(coded) if compact else (coded, None)
        nodes = encode_rules(local, layout, fields=FIELDS, cost_aware=True)
        packet = {"rules": nodes}
        if tagged:
            packet["vocab"] = values
        if compact:
            packet["ids"] = names
        data = wire(packet)
        saved = json.loads(data)
        decoded, depth = decode_rules(saved["rules"], lambda _: None, fields=FIELDS)
        table = saved.get("vocab", {})
        restored = {saved["ids"][int(k)] if "ids" in saved else k:
                    [table[str(i)][v] if str(i) in table else v for i, v in enumerate(r)]
                    for k, r in decoded.items()}
        if restored != rules:
            raise ValueError("seven-field round trip failed")
        name = ("dictionary-" if tagged else "") + layout + ("-compact" if compact else "")
        results[name] = {**measure(data, tokens), "max_depth": max(depth.values()),
                         "patches": sum(isinstance(n, list) and len(n) == 2 for n in nodes.values())}
    return results


def generate_studies(seed, families, width, cardinality, overlap, exceptions):
    """Each family has two studies. Each study has regular and pilot source IDs.

    Field zero is the event. Each other field gives the inclusive return deadline
    at one follow-up visit. Use independent random streams for the two edits.
    """
    visits = width - 1
    studies = []
    for family in range(families):
        def stream(name):
            return Random(f"{seed}/{family}/{name}")

        def change(base, fraction, rng):
            result = base.copy()
            for i in rng.sample(range(visits), round(visits * fraction)):
                result[i] = (base[i] + rng.randrange(1, cardinality)) % cardinality
            return result

        rng = stream("regular")
        first = [rng.randrange(cardinality) for _ in range(visits)]
        peer = change(first, 1 - overlap, stream("overlap"))
        for j, regular in enumerate((first, peer)):
            pilot = change(regular, exceptions, stream(f"pilot/{j}"))
            ids = stream(f"ids/{j}")
            sources = [f"R{ids.getrandbits(48):012x}" for _ in range(2)]
            # Keep source values in hours. The encoder sees these before questions exist.
            studies.append([*sources, *[[6 * (v + 1) for v in row] for row in (regular, pilot)]])
    if len({s for row in studies for s in row[:2]}) != 2 * len(studies):
        raise ValueError("duplicate source ID")
    return studies


def encode(studies, cardinality, layout):
    """Each prefix is self-contained. The row positions are internal IDs."""
    if layout not in LAYOUTS:
        raise ValueError("unknown trial layout")
    width = len(studies[0][2]) + 1
    fields = tuple(map(str, range(width)))
    vocab = ["return", *range(6, 6 * cardinality + 1, 6)]
    codes = {v: i for i, v in enumerate(vocab)}
    rules, changes = {}, []
    for i, (_, _, regular, pilot) in enumerate(studies):
        rules[str(2*i)] = [0, *(codes[v] for v in regular)]
        if layout in ("mask", "shared"):
            positions = [j for j, (a, b) in enumerate(zip(regular, pilot)) if a != b]
            changes.append([sum(1 << j for j in positions), [codes[pilot[j]] for j in positions]])
        else:
            rules[str(2*i+1)] = [0, *(codes[v] for v in pilot)]
    method = "exact" if layout in ("exact", "mask") else "differential"
    nodes = encode_rules(rules, method, fields=fields, cost_aware=True)
    records = [[a, b, nodes[str(2*i)], changes[i] if changes else nodes[str(2*i+1)]]
               for i, (a, b, _, _) in enumerate(studies)]
    return {"layout": layout, "width": width, "vocab": vocab, "records": records}


def decode(data):
    """Missing pilot edits are unknown. Only unmarked fields may inherit."""
    doc = json.loads(data)
    width, rows, vocab = doc["width"], doc["records"], doc["vocab"]
    shared = doc["layout"] in ("mask", "shared")
    if doc["layout"] not in LAYOUTS or vocab[0] != "return":
        raise ValueError("invalid trial schema")
    nodes = {str(2*i+j): row[2+j] for i, row in enumerate(rows)
             for j in range(1 if shared else 2)}

    def validate(rule):
        if (len(rule) != width or rule[0] != 0
                or any(type(v) is not int or not 0 < v < len(vocab) for v in rule[1:])):
            raise ValueError("invalid coded visit rule")

    decoded, _ = decode_rules(nodes, validate, fields=tuple(map(str, range(width))))
    result = {}
    for i, (a, b, _, delta) in enumerate(rows):
        base = decoded[str(2*i)][1:]
        if shared:
            mask, edits = delta
            if (not 0 <= mask < 1 << (width-1) or len(edits) > mask.bit_count()
                    or any(type(v) is not int or not 0 < v < len(vocab) for v in edits)):
                raise ValueError("invalid exception mask or values")
            values = iter(edits)
            pilot = [next(values, None) if mask >> j & 1 else v for j, v in enumerate(base)]
        else:
            pilot = decoded[str(2*i+1)][1:]
        result[a] = ([vocab[v] for v in base], [a])
        result[b] = ([vocab[v] if v is not None else None for v in pilot], [a, b])
    return result


def pack(doc, limit, cost, partial=False):
    """Freeze study order. For selective packing add edits by round, then study."""
    records = doc["records"]
    if partial and doc["layout"] != "shared":
        raise ValueError("partial packing needs an exception mask")

    def fit(render, maximum):
        lo, hi = 0, maximum
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if cost(render(mid)) <= limit:
                lo = mid
            else:
                hi = mid - 1
        return lo

    if cost(wire({**doc, "records": []})) > limit:
        raise ValueError("budget cannot hold the dictionary")
    if not partial:
        def prefix(n):
            return wire({**doc, "records": records[:n]})
        return prefix(fit(prefix, len(records)))

    def selective(n, count=0):
        rounds, extra = divmod(count, n or 1)
        subset = [[a, b, rule, [mask, edits[:rounds + (i < extra)]]]
                  for i, (a, b, rule, (mask, edits)) in enumerate(records[:n])]
        return wire({**doc, "records": subset})

    n = fit(selective, len(records))
    # Every study in a cell has the same number of changed visits.
    if len({len(row[3][1]) for row in records}) != 1:
        raise ValueError("round-robin allocation requires equal exception counts")
    maximum = n * len(records[0][3][1])
    return selective(n, fit(lambda k: selective(n, k), maximum))


def answers(decoded, a, b, visit, hour):
    """Closed reader. Return the two decisions and unchanged regular control."""
    if a not in decoded or b not in decoded:
        return None
    regular, pilot = decoded[a][0][visit], decoded[b][0][visit]
    if pilot is None:
        return None
    return (hour <= regular, hour <= pilot, regular, pilot, decoded[a][1], decoded[b][1])


def assess(studies, data):
    """Score paired deadlines and a regular-cohort control at every visit."""
    decoded = decode(data)
    totals = Counter(paired=0, exceptions_kept=0, false_equivalences=0,
                     withheld_edits=0, complete_studies=0)
    family_scores = []
    for i, (a, b, regular, pilot) in enumerate(studies):
        if i % 2 == 0:
            family_scores.append(0)
        if (a in decoded) != (b in decoded):
            raise ValueError("incomplete study provenance")
        if a in decoded:
            base, evidence = decoded[a]
            revised, support = decoded[b]
            if evidence != [a] or support != [a, b] or base != regular:
                raise ValueError("incorrect source attribution or base")
            totals["complete_studies"] += None not in revised
        else:
            base = revised = [None] * len(regular)
        for j, (left, right) in enumerate(zip(regular, pilot)):
            changed = left != right
            totals["groups"] += 1
            totals["exceptions"] += changed
            totals["withheld_edits"] += base[j] is not None and revised[j] is None
            if revised[j] is None and base[j] is not None and not changed:
                raise ValueError("unchanged control lost")
            if revised[j] is not None and revised[j] != right:
                raise ValueError("incorrect pilot deadline")
            totals["false_equivalences"] += changed and base[j] is not None and base[j] == revised[j]
            # Deadlines are inclusive. At the earlier limit + 1 the two decisions
            # differ exactly when there is an exception. Recheck the regular boundary.
            witness = min(left, right) + 1
            expected = (left > min(left, right), right > min(left, right), left, right, [a], [a, b])
            passed = (answers(decoded, a, b, j, witness) == expected
                      and answers(decoded, a, b, j, left)[0])
            totals["paired"] += passed
            family_scores[-1] += passed
            totals["exceptions_kept"] += changed and passed
    return {**totals, "family_paired": family_scores}


def trial(studies, cardinality, tokens, fractions=FRACTIONS):
    docs = {name: encode(studies, cardinality, name) for name in LAYOUTS}
    full = {}
    for name, doc in docs.items():
        data = wire(doc)
        result = assess(studies, data)
        if result["paired"] != result["groups"]:
            raise ValueError("lossless trial dropped a distinction")
        full[name] = measure(data, tokens)
    rows = []
    for unit, cost in (("bytes", len), ("tokens", tokens)):
        for fraction in fractions:
            cap = int(fraction * full["exact"][unit])
            for name in (*LAYOUTS, "selective"):
                partial = name == "selective"
                data = pack(docs["shared" if partial else name], cap, cost, partial)
                metrics = measure(data, tokens)
                if metrics[unit] > cap:
                    raise ValueError("budget exceeded")
                rows.append({"unit": unit, "cap": cap, "fraction": fraction, "layout": name,
                             **metrics, **assess(studies, data)})
    return {"source_sha256": sha256(wire(studies)).hexdigest(), "full": full, "budgets": rows}


def run(tokens, families, seeds):
    cases = []
    for seed, width, card, overlap, rate in product(seeds, WIDTHS, CARDINALITIES, OVERLAPS, EXCEPTIONS):
        studies = generate_studies(seed, families, width, card, overlap, rate)
        cases.append({"seed": seed, "width": width, "cardinality": card,
                      "overlap": overlap, "exception_rate": rate,
                      "matched_fields": width - 1 - round((width - 1) * (1 - overlap)),
                      "changed_fields": round((width - 1) * rate),
                      **trial(studies, card, tokens)})
    return {"families_per_cell": families, "seeds": seeds,
            "original": [original_trial(tokens, seed) for seed in seeds], "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/distinction-trial"))
    parser.add_argument("--families", type=int, default=24)
    parser.add_argument("--seeds", nargs="+", type=int, default=list(SEEDS))
    args = parser.parse_args()
    if args.families < 1:
        parser.error("families must be positive")
    try:
        import tiktoken
    except ImportError:
        parser.error("install tiktoken==0.14.0 to measure artifact tokens")
    tokenizer = tiktoken.get_encoding(TOKENIZER)
    report = run(lambda data: len(tokenizer.encode_ordinary(data.decode())), args.families, args.seeds)
    report.update(tokenizer=TOKENIZER, tiktoken=tiktoken.__version__)
    data = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    path = args.out / f"distinctions-{sha256(data).hexdigest()}.json"
    write_once(path, data)
    print(f"saved {path}")


if __name__ == "__main__":
    main()
