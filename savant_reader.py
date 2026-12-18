"""Compare how Savant reads equivalent Tensoric layouts on two fresh synthetic cases."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from tempfile import NamedTemporaryFile
from threading import Thread
from time import monotonic
from urllib.error import HTTPError, URLError

from compressor import Reader, compress, unpack, wire
from pilot import MODEL, complete, digest
from savant_cases import CASES

LIVE_TIMEOUT = 600
PROGRESS_INTERVAL = 30

ARMS = {
    "full-direct": ("full", False),
    "differential-direct": ("differential", False),
    "chain-direct": ("chain", False),
    "chain-stepwise": ("chain", True),
}

CONVENTIONS = """
Read two independent Tensoric artifacts and answer the questions for each case.
Only the artifact in that case supplies its facts. An ID in terms denotes a study.
A rule node is a literal ["goal"] or ["return", clock, hours, edge], a parent ID
string (exact alias), or [parent ID, edits]. Follow parents recursively, then apply
the child's edits (possible fields: clock, hours, edge). In amends, a source ID
maps to [study ID, cohort]. Use that source's resolved rule for that study in
that cohort. The evidence IDs are the study followed by the applicable amendment.
Storage parents do not contribute evidence or transfer amendments. The copies
map associates a copy ID with its original study ID and confers no authority.
The sources digest is opaque.

Definition: return an object with term, event, clock, hours, edge, and sources.
Use the local term, the effective rule fields, and an array of ordered evidence
IDs. For a goal rule, use event "goal", clock and edge "none", and 0 for hours.
Episodes: the original goal is retained when goal is true, lost when false, and
unknown when null. Hour and notice are integer times since setback, or null if
missing. For a return rule, null hour means unknown. A setback-clock rule
compares hour with the deadline. A notice-clock rule compares hour minus notice
with the deadline. If notice is missing for a known hour, consider every integer
notice from 0 through hour inclusive and answer unknown if the outcomes disagree.
Return yes or no for a known result.
Relations: compare scoped rules for complete observations. Different events are
distinct. Different clocks for the same event are unresolved. Equal predicates
are equivalent. A strict integer deadline has a last valid hour one less than its
bound. If one predicate is tighter on the same clock, return left_implies_right
or right_implies_left according to the order id, other.
Copy: return the original study ID.
Joint: return the integer outcome at index 2*feedback + change in the archive.
""".strip()


def formatted_answer(question, value):
    if question["type"] != "definition":
        return value
    term, rule, sources = value
    event, clock, hours, edge = rule if len(rule) == 4 else ["goal", "none", 0, "none"]
    return {"term": term, "event": event, "clock": clock, "hours": hours,
            "edge": edge, "sources": sources}


def prepare(layout, stepwise):
    """Freeze and verify the actual artifacts before creating the model request."""
    data, checks, resolved, metrics = {}, {}, {}, {}
    for name, (case, rows) in CASES.items():
        message = compress(case, layout)
        document, depth = unpack(message)
        baseline, _ = unpack(compress(case, "full"))
        document.pop("layout")
        baseline.pop("layout")
        if document != baseline:
            raise ValueError(f"{name}/{layout} changes the decoded contents")
        reader = Reader(message)
        data[name] = {"artifact": json.loads(message), "questions": {}}
        metrics[name] = {"bytes": len(message), "max_links": max(depth.values())}
        for i, (family, q, expected) in enumerate(rows, 1):
            number = f"{name}_{i:02d}"
            if wire(reader.answer(q)) != wire(expected):
                raise ValueError(f"symbolic reader disagrees with the answer key at {number}")
            data[name]["questions"][number] = q
            checks[number] = (name, family, formatted_answer(q, expected))
            if stepwise and q["type"] in ("episode", "definition", "relation"):
                ids = (q["id"], q["other"]) if q["type"] == "relation" else (q["id"],)
                for study_id in ids:
                    definition = {"type": "definition", "id": study_id, "cohort": q["cohort"]}
                    tag = f"{name}_{study_id}_{q['cohort']}"
                    resolved[tag] = formatted_answer(definition, reader.answer(definition))

    instruction = (
        'Return a single JSON object with an "answers" object keyed by question ID. '
        "Include every question exactly once. Use raw JSON without Markdown or prose."
    )
    if stepwise:
        instruction += (
            ' Place a "resolved" object before "answers". Populate it with the effective '
            "definition for each listed key (case, study ID, cohort). Use these definitions "
            "to answer the questions.\nDefinition keys: " + ", ".join(sorted(resolved))
        )
    body = {"model": MODEL, "max_tokens": 20000, "reasoning_effort": "low",
            "stream": True, "stream_options": {"include_usage": True},
            "messages": [
                {"role": "system", "content": CONVENTIONS + "\n\n" + instruction},
                {"role": "user", "content": wire(data).decode()},
            ]}
    return body, checks, resolved, metrics


def score(answers, checks):
    if not isinstance(answers, dict):
        raise ValueError("answer group must be an object")
    correct, totals, errors = Counter(), Counter(), {}
    for number, (case, family, expected) in checks.items():
        groups = ("all", f"case/{case}", f"family/{family}")
        totals.update(groups)
        actual = answers.get(number)
        if wire(actual) == wire(expected):
            correct.update(groups)
        else:
            errors[number] = {"case": case, "family": family, "expected": expected,
                              "answer": actual, "missing": number not in answers}
    return {"scores": {group: [correct[group], total] for group, total in totals.items()},
            "errors": errors, "unexpected_keys": sorted(answers.keys() - checks.keys())}


def request_completion(body, timeout, progress=None):
    """Bound the whole wait, including DNS, independently of the socket timeout."""
    outcomes = Queue(maxsize=1)

    def send():
        try:
            outcomes.put((complete(body, timeout=timeout, progress=progress), None))
        except Exception as exc:
            outcomes.put((None, exc))

    start = monotonic()
    Thread(target=send, daemon=True).start()
    while True:
        remaining = timeout - (monotonic() - start)
        if remaining <= 0:
            raise TimeoutError
        wait = min(remaining, PROGRESS_INTERVAL) if progress is not None else remaining
        try:
            completion, failure = outcomes.get(timeout=wait)
            break
        except Empty:
            elapsed = monotonic() - start
            if progress is not None and elapsed < timeout:
                progress(f"Still waiting for the request to finish ({elapsed:.0f}s elapsed).")
    if failure is not None:
        raise failure
    return completion


def send_live(body, timeout, label):
    def progress(message):
        print(f"{label} | {message}", file=sys.stderr, flush=True)

    progress(f"Sending one Savant request. Wait limit {timeout}s.")
    return request_completion(body, timeout, progress)


def write_once(path, data):
    """Publish a complete file and keep the first version if writers race."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        temporary.write_bytes(data)
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
    finally:
        temporary.unlink()


def record_for(body, directory, arm, replay, timeout):
    fingerprint = digest(body)
    path = directory / f"{arm}-{fingerprint}.json"
    if not replay and not path.exists():
        completion = send_live(body, timeout, arm)
        write_once(path, wire({"request_sha256": fingerprint, **completion}))
    result = json.loads(path.read_bytes())
    if result["request_sha256"] != fingerprint:
        raise ValueError("cached record does not match the request")
    return result


def trial(arm, directory, mode, timeout=LIVE_TIMEOUT):
    layout, stepwise = ARMS[arm]
    body, checks, resolved, metrics = prepare(layout, stepwise)
    result = {"arm": arm, "artifacts": metrics, "request_sha256": digest(body)}
    if mode == "offline":
        response = {"answers": {q: expected for q, (_, _, expected) in checks.items()}}
        if stepwise:
            response["resolved"] = resolved
    else:
        record = record_for(body, directory, arm, mode == "replay", timeout)
        result.update({k: record[k] for k in ("model", "usage", "seconds", "finish_reason")})
        if record["finish_reason"] != "stop" or not record["content"]:
            return {**result, "failure": "no complete answer"}
        try:
            response = json.loads(record["content"])
        except json.JSONDecodeError:
            return {**result, "failure": "completion content was not valid JSON"}
    if not isinstance(response, dict) or not isinstance(response.get("answers"), dict):
        return {**result, "failure": "completion lacks an answers object"}
    result.update(score(response["answers"], checks))
    if stepwise:
        definitions = {k: (k.split("_")[0], "definition", value) for k, value in resolved.items()}
        readback = response.get("resolved")
        result["resolved"] = score(readback if isinstance(readback, dict) else {}, definitions)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="send up to four synthetic Savant requests")
    mode.add_argument("--replay", action="store_true", help="score cached requests without network access")
    parser.add_argument("--dir", type=Path, default=Path("runs/savant-reader"))
    parser.add_argument("--arm", choices=ARMS, action="append", help="choose arms, repeatable")
    parser.add_argument("--timeout", type=int, default=LIVE_TIMEOUT,
                        help="live request wait limit in seconds (default: %(default)s)")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    selected = args.arm or list(ARMS)
    run_mode = "live" if args.live else "replay" if args.replay else "offline"
    records = []
    for arm in selected:
        stop = False
        try:
            result = trial(arm, args.dir, run_mode, args.timeout)
        except HTTPError as exc:
            failure = f"SubQ HTTP {exc.code}"
            if exc.code == 429:
                failure += " (organization limit or model busy)"
            stop = exc.code in (401, 402, 403, 429)
            exc.close()
            result = {"arm": arm, "failure": failure}
        except URLError as exc:
            result = {"arm": arm, "failure": f"SubQ connection failed ({exc.reason})"}
            stop = True
        except TimeoutError:
            result = {"arm": arm, "failure": f"Savant request did not complete within {args.timeout}s"}
            stop = True
        except (OSError, ValueError, KeyError) as exc:
            result = {"arm": arm, "failure": str(exc)}
        records.append(result)
        if args.live:
            status = result.get("failure", "Complete")
            print(f"{arm} | {status}", file=sys.stderr, flush=True)
        if stop:
            break
    print(json.dumps({"mode": run_mode, "trials": records}, indent=2))
    return int(any("failure" in record for record in records))


if __name__ == "__main__":
    sys.exit(main())
