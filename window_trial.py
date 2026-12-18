"""Measure single-request and split Savant extraction with a shared claim registry."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.error import HTTPError

from compressor import wire
from pilot import digest
from savant_archive import score
from savant_compressor import evaluate, load_corpus, load_json, payload, score_claims, validate
from savant_reader import record_for, write_once


def windows(records, name, count, allowance):
    """Preserve the sorted JSON record order across the two arms."""
    if count > len(records) or allowance < count:
        raise ValueError("each request needs a record and a generation allowance")
    keys = sorted(records)
    for i in range(count):
        selection = keys[i * len(keys) // count:(i + 1) * len(keys) // count]
        part = {key: records[key] for key in selection}
        tokens = allowance // count + int(i < allowance % count)
        label = name if count == 1 else f"{name}-{count}-part-{i+1}"
        if count == 2:
            label = f"{name}-half-{i+1}"
        yield label, part, payload(part, max_tokens=tokens)


def extract(records, name, count, args, result):
    claims, positions = {}, {}
    fingerprints = []
    for label, part, body in windows(records, name, count, args.allowance):
        fingerprint = digest(body)
        fingerprints.append(fingerprint)
        request = {"name": label, "records": len(part), "request_sha256": fingerprint,
                   "generation_cap": body["max_tokens"], "source_bytes": len(wire(part))}
        result["requests"].append(request)
        record = record_for(body, args.cache, label, args.replay, args.timeout)
        request.update({k: record[k] for k in ("model", "usage", "seconds", "finish_reason")})
        if record["finish_reason"] != "stop" or not record["content"]:
            raise ValueError(f"{label} incomplete extraction")
        batch = load_json(record["content"])
        validate(part, batch)
        claims.update(batch)
        positions.update(dict.fromkeys(part, label))
    # Resolve links only when the registry contains all windows, before opening the key.
    registry_id = fingerprints[0] if count == 1 else sha256(wire(fingerprints)).hexdigest()
    result.update(evaluate(name, records, claims, None, args.out / "artifacts", registry_id))
    return claims, positions


def assess(name, result, claims, positions, reference):
    result["claim_scores"] = score_claims(name, claims, reference["claims"])
    deadlines = {"within": [], "across": []}
    for key, expected in reference["claims"].items():
        if expected["kind"] == "amendment":
            location = "within" if positions[key] == positions[expected["amends"]] else "across"
            observed = {k: v for k, v in claims[key].items() if k != "quote"}
            deadlines[location].append(observed == expected)
    result["correct_amendments"] = {key: [sum(rows), len(rows)] for key, rows in deadlines.items()}
    if "failure" in result:
        return
    for layout, info in result["artifacts"].items():
        message = (Path(result["output"]) / f"{layout}.json").read_bytes()
        if sha256(message).hexdigest() != info["sha256"]:
            raise ValueError("artifact hash mismatch")
        measurement = score(message, reference["families"])
        info.update({k: v for k, v in measurement.items() if k != "families"})
        if layout == "differential":
            result["families"] = measurement["families"]


def run(args):
    corpus = load_corpus(args.corpus)
    name, = corpus
    records = corpus[name]
    report = {"case": name, "records": len(records), "source_sha256": sha256(wire(records)).hexdigest(),
              "generation_allowance_per_arm": args.allowance, "arms": {}}
    extracted = {}
    for count in args.windows:
        result = {"requests": []}
        report["arms"][str(count)] = result
        try:
            extracted[count] = extract(records, name, count, args, result)
        except HTTPError as exc:
            result["failure"] = f"HTTP {exc.code}"
            exc.close()
            break
        except (ValueError, KeyError, OSError) as exc:
            result["failure"] = str(exc) or type(exc).__name__
    data = args.reference.read_bytes()
    reference = load_json(data)
    if reference["claims"].keys() != records.keys():
        raise ValueError("evaluation source IDs do not match the corpus")
    report["reference_sha256"] = sha256(data).hexdigest()
    for count, (claims, positions) in extracted.items():
        assess(name, report["arms"][str(count)], claims, positions, reference)
    groups = [checks for family in reference["families"].values() for checks in family["groups"].values()]
    for arm in report["arms"].values():
        if "failure" in arm:
            arm["closed"] = {"checks_correct": 0, "checks": sum(map(len, groups)),
                             "paired_correct": 0, "paired_total": len(groups)}
        else:
            row = arm["artifacts"]["differential"]
            arm["closed"] = {k: row[k] for k in ("checks_correct", "checks", "paired_correct", "paired_total")}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--windows", nargs="+", type=int, default=[1, 2])
    parser.add_argument("--allowance", type=int, default=20000)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--cache", type=Path, default=Path("runs/savant-compressor"))
    parser.add_argument("--out", type=Path, default=Path("runs/window-trial"))
    args = parser.parse_args()
    if args.timeout <= 0 or min(args.windows) < 1:
        parser.error("timeout and number of windows must be positive")
    report = run(args)
    data = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    write_once(args.out / f"report-{sha256(data).hexdigest()}.json", data)
    print(data.decode(), end="")
    return int(any("failure" in row for row in report["arms"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
