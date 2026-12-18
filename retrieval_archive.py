"""Measure deadline recovery on an archive under fixed source budgets."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
import sqlite3

from compressor import Reader, UNKNOWN, compress, definition, wire
from savant_archive import build_plan, check_prose, requests
from savant_compressor import load_json, validate
from savant_reader import LIVE_TIMEOUT, record_for, write_once

ARMS = ("closed", "document_order", "lexical", "scoped", "oracle")
BUDGETS = (0, 64, 128, 256)
SEED = 20261217
TOKENIZER = "unicode61"
STUDY_ID = re.compile(r"\bR[0-9a-f]{12}\b")
AMENDMENT = re.compile(
    rf"For the (pilot|regular) cohort only, replace the deadline in ({STUDY_ID.pattern}) "
    r"with ([1-9][0-9]*) hours\. Keep the original event, time origin, and endpoint convention\."
)
COPY_NOTICE = "This copy does not amend the study."


def fingerprint(value):
    return sha256(wire(value)).hexdigest()


class PassageIndex:
    def __init__(self, database, records, order):
        self.database = database
        self.records = records
        self.positions = {source: position for position, source in enumerate(order)}
        self.references = defaultdict(set)
        self.scope_cues = {}
        self.hashes = {source: sha256(text.encode()).hexdigest() for source, text in records.items()}
        self.tokens = {source: len(text.split()) for source, text in records.items()}
        database.execute(f"CREATE VIRTUAL TABLE passages USING fts5(id UNINDEXED, text, tokenize='{TOKENIZER}')")
        database.executemany("INSERT INTO passages VALUES (?, ?)", ((source, records[source]) for source in order))
        for source in order:
            text = records[source]
            for referenced in {source, *STUDY_ID.findall(text)}:
                self.references[referenced].add(source)
            if COPY_NOTICE not in text:
                self.scope_cues[source] = re.findall(r"For the (pilot|regular) cohort only", text)

    def candidates(self, gaps, terms, arm):
        exact = set().union(*(self.references[study] for study, _ in gaps))
        phrases = {study for study, _ in gaps} | {terms[study] for study, _ in gaps}
        query = " OR ".join('"' + phrase.replace('"', '""') + '"' for phrase in sorted(phrases))
        lexical = dict(self.database.execute("SELECT id, bm25(passages) FROM passages WHERE passages MATCH ?", (query,)))
        candidates = exact | lexical.keys()
        if arm == "document_order":
            return sorted(candidates, key=self.positions.__getitem__)

        def rank(source):
            scoped_reference = any(
                source in self.references[study] and cohort in self.scope_cues.get(source, ())
                for study, cohort in gaps
            )
            return (arm == "scoped" and not scoped_reference, source not in exact,
                    lexical.get(source, 0), self.positions[source])

        return sorted(candidates, key=rank)

    def read(self, candidates, budget):
        for source in candidates:
            if self.tokens[source] > budget:
                break
            budget -= self.tokens[source]
            yield source, self.records[source]

    def size(self):
        exact = {study: sorted(sources) for study, sources in self.references.items()}
        return {"fts_bytes": len(self.database.serialize()), "exact_lookup_bytes": len(wire(exact)),
                "scope_cue_bytes": len(wire(self.scope_cues))}


def freeze(records, spec):
    """Keep the base codec intact and record missing study/cohort coverage."""
    retained = {source: claim for source, claim in spec["truth"].items() if claim["kind"] != "amendment"}
    base_text = {source: records[source] for source in retained}
    claims = {source: {**claim, "quote": spec["cards"][source]["required_clause"]}
              for source, claim in retained.items()}
    case, _, _ = validate(base_text, claims)
    gaps = sorted([claim["amends"], claim["cohort"]] for claim in spec["truth"].values()
                  if claim["kind"] == "amendment")
    return wire({"base": load_json(compress(case)), "coverage_gaps": gaps,
                 "source_sha256": fingerprint(records)})


class DeadlineReader:
    def __init__(self, artifact):
        frozen = load_json(artifact)
        self.base = Reader(wire(frozen["base"]))
        self.doc, = self.base.worlds
        self.missing = {tuple(gap) for gap in frozen["coverage_gaps"]}

    def gaps(self, question):
        if question["type"] == "copy" or (question["type"] == "episode" and question["hour"] is None):
            return []
        studies = [question["id"]]
        if question["type"] == "relation":
            studies.append(question["other"])
        return [gap for study in studies if (gap := (study, question["cohort"])) in self.missing]

    def answer(self, question, gaps, passages):
        if not gaps:
            return self.base.answer(question), [], None
        supported = defaultdict(list)
        for source, text in passages:
            if source in self.doc["copies"] or source in self.doc["terms"] or COPY_NOTICE in text:
                continue
            for match in AMENDMENT.finditer(text):
                cohort, study, hours = match.groups()
                if (study, cohort) in gaps:
                    supported[study, cohort].append((int(hours), source, match))

        rules, amendments, evidence = self.doc["rules"].copy(), self.doc["amends"].copy(), []
        for study, cohort in gaps:
            matches = supported[study, cohort]
            if not matches:
                return UNKNOWN, [], "missing_passage"
            if len({hours for hours, _, _ in matches}) != 1:
                return UNKNOWN, [], "conflicting_passages"
            hours, source, match = matches[0]
            rule = definition(self.doc, study, cohort)[1].copy()
            rule[2] = hours
            rules[source], amendments[source] = rule, [study, cohort]
            evidence.append({"source": source, "start": match.start(), "end": match.end(), "quote": match[0]})

        reader = copy(self.base)
        reader.worlds = [{**self.doc, "rules": rules, "amends": amendments}]
        return reader.answer(question), evidence, None


def measure(reader, index, spec, arm, budget):
    decisive = {(claim["amends"], claim["cohort"]): source for source, claim in spec["truth"].items()
                if claim["kind"] == "amendment"}
    totals, example = Counter(), None
    for family in spec["families"].values():
        for checks in family["groups"].values():
            paired = True
            for question, expected in checks:
                gaps = reader.gaps(question)
                required = {decisive[gap] for gap in gaps}
                candidates = []
                if gaps and arm == "oracle":
                    candidates = sorted(required, key=index.positions.__getitem__)
                elif gaps and arm != "closed":
                    candidates = index.candidates(gaps, reader.doc["terms"], arm)
                passages = list(index.read(candidates, budget))
                actual, evidence, reason = reader.answer(question, gaps, passages)
                cited = {row["source"] for row in evidence}
                read = {source for source, _ in passages}
                wrong_scope = {source for source, text in passages if any(
                    (match[2], match[1]) not in gaps for match in AMENDMENT.finditer(text)
                )}
                correct = actual == expected and cited == required
                paired &= correct
                totals.update({"checks": 1, "correct_with_sources": correct, "recoverable": bool(gaps),
                               "recovered_with_sources": bool(gaps) and correct,
                               "expected_unknowns_preserved": expected == UNKNOWN == actual,
                               "false_equivalences": actual == "equivalent" != expected,
                               "decisive_passages_read": len(required & read),
                               "citations": len(cited), "correct_citations": len(cited & required),
                               "wrong_scope_reads": len(wrong_scope), "wrong_scope_citations": len(cited & wrong_scope),
                               "other_passages_read": len(read - required),
                               "source_whitespace_tokens": sum(index.tokens[source] for source in read),
                               "source_bytes": sum(len(text.encode()) for _, text in passages)})
                if reason and arm != "closed":
                    if reason == "missing_passage":
                        if required <= read:
                            reason = "reader_miss"
                        elif required <= set(candidates):
                            reason = "budget_exhausted"
                        else:
                            reason = "retrieval_miss"
                    totals[reason] += 1
                if evidence and example is None:
                    example = [{**row, "source_sha256": index.hashes[row["source"]],
                                "position": index.positions[row["source"]]} for row in evidence]
            totals.update({"paired_total": 1, "paired_correct": paired})
    return {**totals, "example_evidence": example}


def run(records, spec, budgets=BUDGETS):
    artifact = freeze(records, spec)
    reader = DeadlineReader(artifact)
    order = sorted(records)
    Random(SEED).shuffle(order)
    runs = {}
    for name in ("shuffled", "reversed"):
        with closing(sqlite3.connect(":memory:")) as database:
            index = PassageIndex(database, records, order)
            runs[name] = {"order_sha256": fingerprint(order), "index_size": index.size(),
                          "budgets": {budget: {arm: measure(reader, index, spec, arm, budget) for arm in ARMS}
                                      for budget in budgets}}
        order.reverse()
    cap = next((budget for budget in budgets if all(
        (oracle := run["budgets"][budget]["oracle"])["recovered_with_sources"] == oracle["recoverable"]
        for run in runs.values())), None)
    return artifact, {"source_sha256": fingerprint(records), "sources": len(records),
                      "archive_source_bytes": sum(len(text.encode()) for text in records.values()),
                      "archive_source_whitespace_tokens": sum(len(text.split()) for text in records.values()),
                      "artifact_sha256": sha256(artifact).hexdigest(), "artifact_bytes": len(artifact),
                      "reference_sha256": fingerprint({"claims": spec["truth"], "families": spec["families"]}),
                      "order_seed": SEED, "fts_tokenizer": TOKENIZER, "sqlite_version": sqlite3.sqlite_version,
                      "smallest_complete_oracle_budget": cap, "orders": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--corpus", type=Path, help="authored corpus; default uses staged clauses")
    inputs.add_argument("--batch", help="replay one cached development authoring batch")
    parser.add_argument("--heldout", action="store_true", help="use the frozen 64-token cap on the held-out split")
    parser.add_argument("--out", type=Path, help="directory for the report and frozen artifact")
    args = parser.parse_args()
    split = "heldout" if args.heldout else "development"
    spec = build_plan()[split]
    provenance = {"source_kind": "staged_scoring_clauses"}
    if args.heldout:
        if args.batch:
            parser.error("--heldout requires the whole split")
        provenance.update(split=split, fixed_budget=64)
    try:
        if args.batch:
            batches = {name: (cards, body) for name, cards, body in requests(spec, "development")}
            cards, body = batches[args.batch]
            completion = record_for(body, Path("runs/savant-archive/responses"), args.batch, True, LIVE_TIMEOUT)
            records = load_json(completion["content"])
            check_prose(cards, records)
            spec = {"cards": cards, "truth": {source: spec["truth"][source] for source in cards},
                    "families": {name: family for name, family in spec["families"].items()
                                 if set(family["sources"]) <= cards.keys()}}
            provenance.update(source_kind="authored_partial_development",
                              authoring_request_sha256=completion["request_sha256"])
        elif args.corpus:
            records = load_json(args.corpus.read_bytes())[split]
            check_prose(spec["cards"], records)
            provenance["source_kind"] = "authored"
        else:
            records = {source: card["required_clause"] for source, card in spec["cards"].items()}
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    artifact, report = run(records, spec, (64,) if args.heldout else BUDGETS)
    report.update(provenance)
    data = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        write_once(args.out / f"artifact-{report['artifact_sha256']}.json", artifact)
        write_once(args.out / f"report-{sha256(data.encode()).hexdigest()}.json", data.encode())
    print(data, end="")
    return int(report["smallest_complete_oracle_budget"] is None)


if __name__ == "__main__":
    raise SystemExit(main())
