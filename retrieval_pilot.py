"""Compare bounded passage retrieval on a frozen synthetic rule archive."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from compressor import FIELDS, UNKNOWN, decode_rules, encode_rules, evaluate, relation
from compressor import validate_rule, wire
from savant_compressor import load_json
from savant_reader import write_once

EXAMPLES = Path(__file__).parent / "examples"
ARMS = ("closed", "scoped", "document_order", "oracle")
DEADLINE = re.compile(
    r"Record a task return within ([1-9][0-9]*) hours after the setback, including the boundary\."
)
DEFAULT_BUDGET = 13


def build_artifact(profiles, source_hash):
    """Freeze the retained profiles before reading any questions or answers."""
    catalog, rules = {}, {}
    for study, profile in profiles.items():
        sources = {}
        for cohort, (source, rule) in profile["cohorts"].items():
            if source in rules:
                raise ValueError(f"duplicate profile source: {source}")
            rules[source] = rule
            sources[cohort] = source
        catalog[study] = {"edition": profile["edition"], "aliases": profile["aliases"],
                          "sources": sources}
    return wire({"source_sha256": source_hash, "catalog": catalog,
                 "rules": encode_rules(rules, "differential")})


def validate_profile(rule):
    if not isinstance(rule, list) or len(rule) != 4 or rule[0] != "return":
        raise ValueError("the retrieval pilot expects task return profiles")
    # A null deadline represents the one field that can be recovered in this pilot.
    validate_rule([*rule[:2], 1, rule[3]] if rule[2] is None else rule)


class Archive:
    """Index supplied scope metadata and keep passage text behind the read budget."""
    def __init__(self, packet):
        self.source_hash = sha256(wire(packet)).hexdigest()
        self.index, self.texts = {}, {}
        for row in packet:
            source = row["id"]
            if source in self.index or not row["text"].strip():
                raise ValueError("passages require unique IDs and nonempty text")
            self.texts[source] = row["text"]
            self.index[source] = {
                **{field: row[field] for field in ("study", "edition", "cohort", "aliases")},
                "source_whitespace_tokens": len(row["text"].split()),
            }

    def read(self, gaps, arm, budget, oracle_sources):
        if not gaps or arm == "closed":
            return []
        if arm == "oracle":
            candidates = oracle_sources
        else:
            candidates = []
            for source, entry in self.index.items():
                if any(source == gap["source"] for gap in gaps):
                    continue
                if arm == "scoped":
                    relevant = any(same_scope(entry, gap) for gap in gaps)
                else:
                    relevant = any(entry["study"] == gap["study"] or
                                   set(entry["aliases"]).intersection(gap["aliases"]) for gap in gaps)
                if relevant:
                    candidates.append(source)
            if arm == "scoped":
                # Prefer the measure's aliases over unrelated material in the same scope.
                candidates.sort(key=lambda source: not any(
                    same_scope(self.index[source], gap) and
                    set(self.index[source]["aliases"]).intersection(gap["aliases"]) for gap in gaps
                ))
        passages = []
        for source in candidates:
            entry = self.index[source]
            tokens = entry["source_whitespace_tokens"]
            if tokens > budget:
                break
            quote = self.texts[source]
            passages.append({"source": source, **entry, "start": 0, "end": len(quote),
                             "quote": quote,
                             "in_scope": any(same_scope(entry, gap) for gap in gaps)})
            budget -= tokens
        return passages


def same_scope(left, right):
    return all(left[field] == right[field] for field in ("study", "edition", "cohort"))


class Reader:
    def __init__(self, artifact):
        doc = load_json(artifact)
        self.catalog = doc["catalog"]
        self.rules, _ = decode_rules(doc["rules"], validate_profile)

    def scopes(self, question):
        studies = [question["study"]]
        if question["type"] == "relation":
            studies.append(question["other"])
        cohort = question["cohort"]
        for study in studies:
            profile = self.catalog[study]
            yield {"study": study, "edition": profile["edition"], "cohort": cohort,
                   "aliases": profile["aliases"], "source": profile["sources"][cohort]}

    def gaps(self, question):
        if question["type"] == "episode" and question["hour"] is None:
            return []
        return [{**scope, "field": "hours"} for scope in self.scopes(question)
                if self.rules[scope["source"]][2] is None]

    def answer(self, question, passages=()):
        rules, sources, evidence = [], [], []
        for scope in self.scopes(question):
            source = scope["source"]
            rule = self.rules[source]
            sources.append(source)
            if rule[2] is None:
                deadlines = set()
                for passage in passages:
                    if rule[1:] != ["setback", None, "<="] or not same_scope(passage, scope):
                        continue
                    if match := DEADLINE.fullmatch(passage["quote"]):
                        deadlines.add(int(match[1]))
                        sources.append(passage["source"])
                        evidence.append({key: passage[key] for key in ("source", "start", "end", "quote")})
                if len(deadlines) != 1:
                    return {"answer": UNKNOWN, "sources": [], "evidence": []}
                rule = [*rule[:2], deadlines.pop(), rule[3]]
            rules.append(rule)
        if question["type"] == "episode":
            answer = evaluate(rules[0], {"hour": question["hour"], "notice": None, "goal": None})
        else:
            answer = relation(*rules)
        return {"answer": answer, "sources": list(dict.fromkeys(sources)) if answer != UNKNOWN else [],
                "evidence": evidence if answer != UNKNOWN else []}


def benchmark(artifact, archive, reference, budget):
    reader = Reader(artifact)
    report = {
        "source_sha256": archive.source_hash,
        "reference_sha256": sha256(wire(reference)).hexdigest(),
        "artifact_sha256": sha256(artifact).hexdigest(),
        "artifact_bytes": len(artifact),
        "index_bytes": len(wire(archive.index)),
        "archive_source_whitespace_tokens": sum(
            row["source_whitespace_tokens"] for row in archive.index.values()
        ),
        "per_question_source_whitespace_token_budget": budget,
        "arms": {},
    }
    for arm in ARMS:
        rows = []
        for case in reference:
            question = case["question"]
            gaps = reader.gaps(question)
            offered = case["decisive"] if arm == "oracle" else ()
            passages = archive.read(gaps, arm, budget, offered)
            answer = reader.answer(question, passages)
            evidence_ids = {row["source"] for row in answer["evidence"]}
            read_ids = {row["source"] for row in passages}
            decisive = set(case["decisive"])
            rows.append({
                "question": case["id"], "expected": case["answer"], "expected_sources": case["sources"],
                **answer,
                "correct": answer["answer"] == case["answer"] and set(answer["sources"]) == set(case["sources"]),
                "missing_fields": [{"study": gap["study"], "field": gap["field"]} for gap in gaps],
                "read_sources": [row["source"] for row in passages],
                "decisive_passages_read": sorted(decisive & read_ids),
                "wrong_scope_reads": sum(not row["in_scope"] for row in passages),
                "wrong_scope_evidence": sum(not row["in_scope"] and row["source"] in evidence_ids
                                            for row in passages),
                "source_whitespace_tokens": sum(row["source_whitespace_tokens"] for row in passages),
                "source_bytes": sum(len(row["quote"].encode()) for row in passages),
            })
        closed = report["arms"].get("closed", {}).get("answers", rows)
        report["arms"][arm] = {
            "correct_with_sources": sum(row["correct"] for row in rows),
            "total": len(rows),
            "recovered_answers": sum(row["correct"] and not base["correct"]
                                     for row, base in zip(rows, closed)),
            "lost_answers": sum(base["correct"] and not row["correct"]
                                for row, base in zip(rows, closed)),
            "false_equivalences": sum(row["answer"] == "equivalent" != row["expected"] for row in rows),
            "correct_abstentions": sum(row["correct"] and row["expected"] == UNKNOWN for row in rows),
            "decisive_passages_read": sum(len(row["decisive_passages_read"]) for row in rows),
            **{metric: sum(row[metric] for row in rows) for metric in
               ("wrong_scope_reads", "wrong_scope_evidence", "source_whitespace_tokens", "source_bytes")},
            "answers": rows,
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                        help="additional whitespace-delimited source tokens per question")
    parser.add_argument("--out", type=Path, help="directory for the frozen artifact and report")
    args = parser.parse_args()
    if args.budget < 0:
        parser.error("--budget must be nonnegative")
    archive = Archive(load_json((EXAMPLES / "retrieval-sources.json").read_bytes()))
    profiles = load_json((EXAMPLES / "retrieval-profiles.json").read_bytes())
    artifact = build_artifact(profiles, archive.source_hash)
    reference = load_json((EXAMPLES / "retrieval-reference.json").read_bytes())
    report = json.dumps(benchmark(artifact, archive, reference, args.budget), indent=2, sort_keys=True) + "\n"
    if args.out:
        write_once(args.out / "artifact.json", artifact)
        write_once(args.out / "report.json", report.encode())
    print(report, end="")


if __name__ == "__main__":
    main()
