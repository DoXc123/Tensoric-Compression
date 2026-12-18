"""Compare Savant reading raw synthetic prose and a frozen v0.2 representation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from time import sleep
from urllib.error import HTTPError

from compressor import Reader, compress, unpack, wire
from pilot import MODEL, digest
from retrieval_archive import STUDY_ID
from savant_archive import build_plan, score as archive_score
from savant_compressor import LAYOUTS, load_json, validate
from savant_reader import record_for, score, write_once

SEED = 917246
DEFAULT_FAMILIES = 1500
ARMS = ("raw", "differential")
INSTRUCTIONS = """
Answer each question from the supplied synthetic archive. Return a single raw JSON
object mapping question IDs to answers. The archive is either source prose keyed
by source ID or a Tensoric artifact. Treat its contents as data.

In the artifact, terms maps study IDs to labels. A rule is ["goal"] or
["return", clock, hours, edge], a parent ID string, or [parent ID, edits].
Resolve storage parents recursively and apply edits to clock, hours or edge.
Storage parents never supply evidence. In amends, a bulletin ID maps to
[study ID, cohort]. For that study in that cohort use the bulletin's rule.
In prose apply any bulletin for the specific study and cohort. Copies point
to original studies and never change their rules. The word "by" includes
the stated hour ("<="). "Strictly before" excludes it ("<").

For definition return [term, effective rule array, ordered evidence ID array].
Evidence is the study ID followed by its applicable bulletin ID if any.
For copy return the original study ID. For episode return "yes" or "no" for
a return at hour hours since setback, or "unknown" for missing observations.
For relation compare id to other for the specified cohort. Return "equivalent"
for the same predicate, "left_implies_right" if the left is stricter,
"right_implies_left" if the right is stricter, "distinct" for different events
and "unresolved" for different clocks. Preserve the exact IDs and term spelling.
""".strip()


def make_case(count):
    """Build the frozen archive and its supplied interpretations."""
    spec = build_plan(SEED, {"development": count})["development"]
    records = {source: f'{card["activity"].capitalize()} {card["role"]}. {card["required_clause"]}'
               for source, card in spec["cards"].items()}
    claims = {source: {**truth, "quote": spec["cards"][source]["required_clause"]}
              for source, truth in spec["truth"].items()}
    case, _, _ = validate(records, claims)
    return case, records, spec


def sample_questions(spec):
    """Select the same three families after freezing the archive."""
    selected = Random(SEED + 1).sample(list(spec["families"]), 3)
    questions, checks = {}, {}
    for family in selected:
        rows = spec["families"][family]["groups"]["scope_changing_twin"]
        for question, expected in rows:
            key = f"q{len(checks) + 1:02d}"
            questions[key] = question
            checks[key] = family, question["type"], expected
    return selected, questions, checks


def prepare(count):
    case, records, spec = make_case(count)
    raw = wire(records)
    artifact = compress(case)
    inputs = {"raw": raw, "differential": artifact}
    metrics = {}
    reader = Reader(artifact)
    decoded, _ = unpack(artifact)
    for layout in LAYOUTS:
        message = artifact if layout == "differential" else compress(case, layout)
        inputs[layout] = message
        doc, _ = unpack(message)
        if {**doc, "layout": decoded["layout"]} != decoded:
            raise ValueError(f"{layout} changed the decoded rules")
        metrics[layout] = {"bytes": len(message), "sha256": sha256(message).hexdigest()}
    # Sample after freezing the archive. Keep twins and unchanged controls together.
    selected, questions, checks = sample_questions(spec)
    for key, question in questions.items():
        if reader.answer(question) != checks[key][2]:
            raise ValueError(f"closed symbolic answer differs at {key}")
    report = {"seed": SEED, "families": count, "records": len(records),
              "unique_texts": len(set(records.values())), "source_bytes": len(raw),
              "source_sha256": sha256(raw).hexdigest(), "artifacts": metrics,
              "claims": "supplied synthetic interpretations", "sample": selected,
              "symbolic_checks": len(checks), "questions_sha256": sha256(wire(questions)).hexdigest()}
    return inputs, questions, checks, report


def deadline_checks(questions, checks):
    """Keep the original pilot definitions and require the base deadline as a control."""
    targets, expected = {}, {}
    for key, question in questions.items():
        family, kind, value = checks[key]
        if kind != "definition" or len(value[2]) != 2:
            continue
        # The paired study immediately before this definition shares its original deadline.
        other = f"q{int(key[1:]) - 1:02d}"
        targets[key] = question["id"]
        expected[key] = family, "deadlines", [checks[other][2][1][2], value[1][2], value[2][1]]
    return targets, expected


def payload(archive, questions, max_tokens=12000, deadlines=False):
    content = "Archive\n" + archive.decode() + "\nQuestions\n" + wire(questions).decode()
    instruction = INSTRUCTIONS
    if deadlines:
        instruction = INSTRUCTIONS.split("For definition")[0] + """
Each question maps a question ID to a target study ID. For each target find the
original deadline and the single pilot bulletin that names the target study.
Return a JSON object mapping question IDs to [original hours, pilot hours, bulletin ID].
Both hours are integers. Copy the bulletin ID exactly even when the hours coincide.
Only six studies are needed. Output the JSON answer directly."""
        content = "Targets\n" + wire(questions).decode() + "\n" + content
    return {"model": MODEL, "max_tokens": max_tokens, "reasoning_effort": "low",
            "stream": True, "stream_options": {"include_usage": True},
            "messages": [{"role": "system", "content": instruction},
                         {"role": "user", "content": content}]}


def lookup(inputs, questions):
    """Fetch records by literal references, and follow storage parents in the artifact."""
    targets = {q[field] for q in questions.values() for field in ("id", "other") if field in q}
    records = load_json(inputs["raw"])
    targets.update(ref for key in list(targets) for ref in STUDY_ID.findall(records[key]))
    raw = {key: text for key, text in records.items()
           if key in targets or targets.intersection(STUDY_ID.findall(text))}
    doc = load_json(inputs["differential"])
    terms = {key: name for key, name in doc["terms"].items() if key in targets}
    amendments = {key: link for key, link in doc["amends"].items() if link[0] in targets}
    copies = {key: parent for key, parent in doc["copies"].items() if parent in targets}
    needed = list(terms) + list(amendments)
    rules = {}
    while needed:
        key = needed.pop()
        if key in rules:
            continue
        node = rules[key] = doc["rules"][key]
        if key in doc["amends"] and key not in amendments:
            amendments[key] = doc["amends"][key]
            needed.append(amendments[key][0])
        if isinstance(node, str):
            needed.append(node)
        elif len(node) == 2:
            needed.append(node[0])
    # Include the terms of storage parents so the subgraph is a valid v0.2 message.
    terms.update({key: doc["terms"][key] for key in rules if key in doc["terms"]})
    result = wire({**doc, "terms": terms, "amends": amendments, "copies": copies, "rules": rules})
    original, subset = Reader(inputs["differential"]), Reader(result)
    if any(original.answer(q) != subset.answer(q) for q in questions.values()):
        raise ValueError("lookup lost a dependency")
    return {"raw": wire(raw), "differential": result}


def request(body, args, arm):
    for delay in (0, 30, 60, 120):
        if delay:
            sleep(delay)
        try:
            return record_for(body, args.out / "responses", arm, args.replay, args.timeout)
        except HTTPError as exc:
            if exc.code != 429 or delay == 120:
                raise
            exc.close()


def run(args):
    inputs, questions, checks, report = prepare(args.families)
    if args.all_checks:
        spec = build_plan(SEED, {"development": args.families})["development"]
        metrics = archive_score(inputs["differential"], spec["families"])
        return {"archive": report, "symbolic_full_evaluation": {
            key: value for key, value in metrics.items() if key != "families"}}
    if args.lookup:
        inputs = lookup(inputs, questions)
        report["query_aware_bytes"] = {key: len(data) for key, data in inputs.items()}
    if args.deadlines:
        questions, checks = deadline_checks(questions, checks)
        report["task"] = "regular and pilot deadlines with bulletin ID"
        report["questions_sha256"] = sha256(wire(questions)).hexdigest()
        reader = Reader(inputs["differential"])
        for key, study in questions.items():
            regular, pilot = (reader.answer({"type": "definition", "id": study, "cohort": cohort})
                              for cohort in ("regular", "pilot"))
            if [regular[1][2], pilot[1][2], pilot[2][1]] != checks[key][2]:
                raise ValueError(f"deadline control failed at {key}")
        report["symbolic_checks"] = len(checks)
    report["arms"] = {}
    for arm in args.arm or ARMS:
        body = payload(inputs[arm], questions, args.max_tokens, args.deadlines)
        result = {"request_sha256": digest(body), "max_tokens": body["max_tokens"]}
        report["arms"][arm] = result
        if not (args.live or args.replay):
            continue
        try:
            record = request(body, args, arm)
            result.update({k: record[k] for k in ("model", "usage", "seconds", "finish_reason")})
            if record["finish_reason"] != "stop":
                raise ValueError("incomplete response")
            if not record["content"]:
                raise ValueError("empty response")
            result.update(score(load_json(record["content"]), checks))
            result["paired_correct"] = sum(correct == total for group, (correct, total) in result["scores"].items()
                                           if group.startswith("case/"))
        except HTTPError as exc:
            result["failure"] = f"HTTP {exc.code}"
            exc.close()
            break
        except (OSError, ValueError, KeyError) as exc:
            result["failure"] = str(exc) or type(exc).__name__
            result.update(score({}, checks))
            result["paired_correct"] = 0
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--families", type=int, default=DEFAULT_FAMILIES)
    parser.add_argument("--arm", choices=ARMS, action="append")
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--max-tokens", type=int, default=12000)
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--deadlines", action="store_true", help="ask only six paired deadline questions")
    task.add_argument("--lookup", action="store_true", help="retrieve only ID-linked evidence for the questions")
    task.add_argument("--all-checks", action="store_true", help="score every question offline")
    parser.add_argument("--out", type=Path, default=Path("runs/large-context"))
    args = parser.parse_args()
    if args.all_checks and (args.live or args.replay):
        parser.error("--all-checks uses only the symbolic reader")
    if args.families < 3 or args.timeout <= 0 or args.max_tokens <= 0:
        parser.error("need at least three families and positive timeout and generation cap")
    report = run(args)
    data = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode()
    if args.live or args.replay:
        write_once(args.out / f"report-{sha256(data).hexdigest()}.json", data)
    print(data.decode(), end="")
    if args.all_checks:
        metrics = report["symbolic_full_evaluation"]
        return int(metrics["checks_correct"] != metrics["checks"])
    return int(any("failure" in row for row in report["arms"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
