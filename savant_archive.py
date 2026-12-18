"""Commission synthetic study documents from Savant and score frozen artifacts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from urllib.error import HTTPError, URLError

from compressor import Reader, compress, wire
from pilot import MODEL, digest
from savant_compressor import LAYOUTS, load_json, validate
from savant_reader import LIVE_TIMEOUT, record_for, write_once

SPLITS = {"development": 6, "heldout": 24}
LABELS = {
    "development": ("resumption", "task continuity", "re-entry", "persistence", "follow-through"),
    "heldout": ("re-engagement", "response continuity", "renewal", "return tracking", "recovery"),
}
SETTINGS = ("language practice", "map reading", "puzzle solving", "note taking",
            "diagram annotation", "sequence recall", "pattern matching", "proofreading")
BATCH_SIZE = 3
MAX_TOKENS = 8192
AUTHOR = """
Write original fictional study records for a benchmark of protocol interpretation. Return
one raw JSON object mapping every supplied ID to its record text. Keep each required
clause exactly once, character for character. Add one or two short sentences of original
context about the supplied activity and the document's role. Vary wording and format.
For base studies, add no scoring conditions, thresholds, or observations beyond the
clause. For bulletins, preserve their cohort and revision authority. For archival
copies, preserve the statement that they have no amendment authority. Do not invent
external references, data, IDs, extra clauses, or claims about a real study. Keep the
records self-contained and use plain text, with no fields besides ID and record text.
""".strip()


def build_plan(seed=20261216, splits=None):
    """Freeze paired questions from controlled rules before prose authoring."""
    rng = Random(seed)
    plan = {}
    for split, count in (SPLITS if splits is None else splits).items():
        cards, truth, families = {}, {}, {}
        for number in range(count):
            family = f"{split}-{number + 1:02d}"
            groups, family_sources = {}, []
            hour = rng.choice(range(18, 61, 2))
            label = rng.choices(LABELS[split], k=6)
            activity = rng.choice(SETTINGS)
            for changed in (False, True):
                ids = [f"R{rng.getrandbits(48):012x}" for _ in range(9)]
                a, b, goal, notice, strict, cross, update, cross_update, copy = ids
                if len(set(ids)) != len(ids) or set(ids) & cards.keys():
                    raise ValueError("duplicate generated source ID")
                family_sources.extend(ids)
                b_limit = hour + 6 if changed else hour
                rules = [
                    ["return", "setback", hour, "<="],
                    ["return", "setback", hour, "<="],
                    ["goal"],
                    ["return", "notice", hour, "<="],
                    ["return", "setback", hour, "<"],
                    ["return", "setback", hour - 6, "<="],
                ]
                for source, term, rule in zip(ids, label, rules):
                    if rule == ["goal"]:
                        criterion = "the participant retained the original goal"
                    else:
                        _, clock, limit, edge = rule
                        boundary = "by" if edge == "<=" else "strictly before"
                        origin = "the setback" if clock == "setback" else "the notice"
                        criterion = f"the participant returned to the interrupted task {boundary} hour {limit} after {origin}"
                    clause = f'Record "{term}" when {criterion}.'
                    cards[source] = {"role": "base study", "activity": activity, "required_clause": clause}
                    truth[source] = {"kind": "study", "term": term, "rule": rule}
                for source, parent, limit in ((update, b, b_limit), (cross_update, cross, hour + 6)):
                    clause = (f"For the pilot cohort only, replace the deadline in {parent} with {limit} hours. "
                              "Keep the original event, time origin, and endpoint convention.")
                    cards[source] = {"role": "revision bulletin", "activity": activity, "required_clause": clause}
                    truth[source] = {"kind": "amendment", "amends": parent, "cohort": "pilot", "hours": limit}
                clause = f"Copied from the original {b} protocol. This copy does not amend the study. "
                clause += cards[b]["required_clause"]
                cards[copy] = {"role": "archival copy", "activity": activity, "required_clause": clause}
                truth[copy] = {"kind": "copy", "copies": b}

                def check(group, kind, expected, source, cohort="regular", **observation):
                    query = {"type": kind, "id": source, "cohort": cohort, **observation}
                    groups.setdefault(group, []).append([query, expected])

                def episode(group, expected, source, at, cohort="regular", alert=0, retained=False):
                    check(group, "episode", expected, source, cohort, hour=at, notice=alert, goal=retained)

                def definition(group, position, source, cohort="regular", revision=None, limit=None):
                    rule = rules[position].copy()
                    refs = [source]
                    if revision is not None:
                        rule[2] = limit
                        refs.append(revision)
                    check(group, "definition", [label[position], rule, refs], source, cohort)

                group = "scope_changing_twin"
                check(group, "relation", "left_implies_right" if changed else "equivalent", a, "pilot", other=b)
                episode(group, "yes" if changed else "no", b, hour + 1, "pilot")
                episode(group, "no", b, hour + 1)
                definition(group, 0, a, "pilot")
                definition(group, 1, b, "pilot", update, b_limit)
                check(group, "copy", b, copy)
                group = "strict_implies_inclusive"
                check(group, "relation", "left_implies_right", strict, other=a)
                episode(group, "no", strict, hour)
                episode(group, "yes", a, hour)
                definition(group, 4, strict)
                definition(group, 0, a)
                group = "inclusive_has_strict_subset"
                check(group, "relation", "right_implies_left", b, other=strict)
                episode(group, "yes", b, hour)
                episode(group, "no", strict, hour)
                definition(group, 1, b)
                definition(group, 4, strict)
                group = "cohort_overlap"
                check(group, "relation", "left_implies_right", cross, other=a)
                check(group, "relation", "right_implies_left", cross, "pilot", other=a)
                episode(group, "no", cross, hour)
                episode(group, "yes", cross, hour + 1, "pilot")
                definition(group, 5, cross)
                definition(group, 5, cross, "pilot", cross_update, hour + 6)
                definition(group, 0, a)
                group = "distinct_event"
                check(group, "relation", "distinct", a, other=goal)
                episode(group, "yes", goal, None, retained=True)
                episode(group, "unknown", a, None, retained=True)
                definition(group, 0, a)
                definition(group, 2, goal)
                group = "unresolved_clock"
                check(group, "relation", "unresolved", a, other=notice)
                episode(group, "unknown", notice, hour + 1, alert=None)
                episode(group, "yes", notice, hour + 1, alert=1)
                definition(group, 0, a)
                definition(group, 3, notice)
            families[family] = {"sources": family_sources, "groups": groups}
        plan[split] = {"cards": cards, "truth": truth, "families": families}
    return plan


def requests(spec, split, max_tokens=MAX_TOKENS):
    family_ids = list(spec["families"])
    for i in range(0, len(family_ids), BATCH_SIZE):
        ids = [source for family in family_ids[i:i + BATCH_SIZE]
               for source in spec["families"][family]["sources"]]
        cards = {source: spec["cards"][source] for source in ids}
        body = {"model": MODEL, "max_tokens": max_tokens, "reasoning_effort": "low",
                "stream": True, "stream_options": {"include_usage": True},
                "messages": [{"role": "system", "content": AUTHOR},
                             {"role": "user", "content": wire(cards).decode()}]}
        yield f"{split}-{i // BATCH_SIZE + 1:02d}", cards, body


def check_prose(cards, records):
    if not isinstance(records, dict) or cards.keys() != records.keys():
        raise ValueError("authored records must match all requested source IDs exactly")
    for source, card in cards.items():
        text = records[source]
        clause = card["required_clause"]
        if not isinstance(text, str) or text.count(clause) != 1:
            raise ValueError(f"{source}: required scoring clause must appear verbatim once")
        if not any(char.isalpha() for char in text.replace(clause, "")):
            raise ValueError(f"{source}: authored record needs context around its scoring clause")


def score(artifact, families):
    reader = Reader(artifact)
    results = {}
    for family, spec in families.items():
        groups = {}
        for name, checks in spec["groups"].items():
            answers = [reader.answer(question) for question, _ in checks]
            misses = [{"question": question, "expected": expected, "actual": actual}
                      for actual, (question, expected) in zip(answers, checks) if actual != expected]
            groups[name] = {
                "correct": len(checks) - len(misses),
                "total": len(checks),
                "false_equivalences": sum(miss["actual"] == "equivalent" for miss in misses),
                "misses": misses,
            }
        results[family] = groups
    counts = [group for groups in results.values() for group in groups.values()]
    return {
        "checks_correct": sum(group["correct"] for group in counts),
        "checks": sum(group["total"] for group in counts),
        "paired_correct": sum(group["correct"] == group["total"] for group in counts),
        "paired_total": len(counts),
        "false_equivalences": sum(group["false_equivalences"] for group in counts),
        "families": results,
    }


def compression_check(records, spec):
    claims = {source: {**truth, "quote": spec["cards"][source]["required_clause"]}
              for source, truth in spec["truth"].items()}
    case, _, unresolved = validate(records, claims)
    if unresolved:
        raise ValueError("reference claims contain unresolved records")
    result = {}
    for layout in LAYOUTS:
        artifact = compress(case, layout)
        measured = score(artifact, spec["families"])
        if measured["paired_correct"] != measured["paired_total"]:
            raise ValueError(f"{layout}: reference artifact misses a frozen paired distinction")
        result[layout] = {"bytes": len(artifact), "paired_distinctions": measured["paired_total"],
                          "checks": measured["checks"], "artifact_sha256": sha256(artifact).hexdigest()}
    return result


def prepare(directory, spec, split, max_tokens=MAX_TOKENS):
    batches = list(requests(spec, split, max_tokens))
    for name, _, body in batches:
        write_once(directory / "authoring" / f"{name}-{digest(body)}.json", wire(body))
    reference = wire({"claims": spec["truth"], "families": spec["families"]})
    reference_id = sha256(reference).hexdigest()
    path = directory / "evaluation" / f"{split}-{reference_id}.json"
    write_once(path, reference)
    clauses = {source: card["required_clause"] for source, card in spec["cards"].items()}
    return batches, {"families": len(spec["families"]), "sources": len(clauses), "batches": [],
                     "reference": str(path), "reference_sha256": reference_id,
                     "planned_requests": len(batches), "reference_only_codec": compression_check(clauses, spec)}


def author(directory, split, spec, batches, report, replay, timeout, retry_max_tokens=None):
    records = {}
    for name, cards, body in batches:
        batch = {"name": name, "request_sha256": digest(body)}
        report["batches"].append(batch)
        completion = record_for(body, directory / "responses", name, replay, timeout)
        batch.update({key: completion[key] for key in ("model", "usage", "seconds", "finish_reason")})
        if completion["finish_reason"] == "length" and retry_max_tokens:
            retry = {**body, "max_tokens": retry_max_tokens}
            batch = {"name": name, "request_sha256": digest(retry), "max_tokens": retry_max_tokens}
            report["batches"].append(batch)
            write_once(directory / "authoring" / f"{name}-{digest(retry)}.json", wire(retry))
            completion = record_for(retry, directory / "responses", name, replay, timeout)
            batch.update({key: completion[key] for key in ("model", "usage", "seconds", "finish_reason")})
        if completion["finish_reason"] != "stop" or not completion["content"]:
            raise ValueError(f"{name}: Savant did not finish writing the records")
        prose = load_json(completion["content"])
        check_prose(cards, prose)
        records.update(prose)
    report["authored_codec"] = compression_check(records, spec)
    corpus = wire({split: records})
    fingerprint = sha256(corpus).hexdigest()
    path = directory / "corpus" / f"{split}-{fingerprint}.json"
    write_once(path, corpus)
    report.update(corpus=str(path), corpus_sha256=fingerprint)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="send the synthetic authoring requests")
    mode.add_argument("--replay", action="store_true", help="reuse cached Savant authoring responses")
    mode.add_argument("--score", type=Path, help="score a frozen artifact against the chosen split")
    parser.add_argument("--split", choices=("all", *SPLITS), default="all")
    parser.add_argument("--out", type=Path, default=Path("runs/savant-archive"))
    parser.add_argument("--reference", type=Path, help="frozen evaluation JSON for --score")
    parser.add_argument("--timeout", type=int, default=LIVE_TIMEOUT)
    parser.add_argument("--max-tokens", type=int, default=MAX_TOKENS, help="generation cap per authoring request")
    parser.add_argument("--retry-max-tokens", type=int, help="larger allowance for one retry of a truncated batch")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.max_tokens <= 0:
        parser.error("--max-tokens must be positive")
    if args.retry_max_tokens is not None and args.retry_max_tokens <= args.max_tokens:
        parser.error("--retry-max-tokens must exceed --max-tokens")
    if args.score:
        if args.reference is None:
            parser.error("--score requires a frozen --reference")
        try:
            reference = load_json(args.reference.read_bytes())
            print(json.dumps(score(args.score.read_bytes(), reference["families"]), indent=2))
        except (OSError, ValueError, KeyError) as exc:
            parser.error(str(exc))
        return 0
    if args.reference is not None:
        parser.error("--reference requires --score")

    plan = build_plan()
    splits = SPLITS if args.split == "all" else (args.split,)
    run_mode = "live" if args.live else "replay" if args.replay else "prepare"
    report = {"mode": run_mode, "splits": {}}
    for split in splits:
        spec = plan[split]
        batches, summary = prepare(args.out, spec, split, args.max_tokens)
        report["splits"][split] = summary
        if run_mode == "prepare":
            continue
        try:
            author(args.out, split, spec, batches, summary, args.replay, args.timeout, args.retry_max_tokens)
        except HTTPError as exc:
            summary["failure"] = f"SubQ HTTP {exc.code}"
            exc.close()
            break
        except (URLError, OSError, ValueError, KeyError) as exc:
            summary["failure"] = str(exc) or type(exc).__name__
            break
    data = json.dumps(report, indent=2, sort_keys=True) + "\n"
    report_id = sha256(data.encode()).hexdigest()
    write_once(args.out / "reports" / f"{run_mode}-{report_id}.json", data.encode())
    print(data, end="")
    return int(any("failure" in summary for summary in report["splits"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
