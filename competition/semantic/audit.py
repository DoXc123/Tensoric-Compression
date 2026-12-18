"""Measure passage availability, independently of any model's interpretation."""
import argparse
from collections import Counter
import json
from math import log
from pathlib import Path
import re

from competition.semantic.prepare import HERE, OUTPUT, checksum
from compressor import wire
from supervisor.provider import tiktoken_counter


def terms(text):
    return re.findall(r"[^\W_]+", text.casefold())


def ranker(papers):
    entries = []
    frequency = Counter()
    for doc in papers:
        for span in doc["spans"]:
            counts = Counter(terms(span["text"]))
            frequency.update(counts.keys())
            entries.append((span["id"], counts, counts.total()))
    average = sum(size for _, _, size in entries) / len(entries)

    def rank(query):
        weight = {w: log((len(entries)+1)/(frequency[w]+0.5)) for w in sorted(set(terms(query)))}
        scores = {}
        for ref, counts, length in entries:
            norm = 1.2 * (0.25 + 0.75 * length / average)
            scores[ref] = sum(v * counts[w] * 2.2 / (counts[w]+norm)
                              for w, v in weight.items() if w in counts)
        return sorted(scores, key=lambda k: (-scores[k], k))
    return rank


def freeze(papers, count, cap=16000):
    """Question-blind comparator. Prefer whole abstracts in frozen corpus order."""
    pieces = []
    used = 0
    for doc in papers:
        rows = [r for r in doc["spans"] if r["section"][0] == "Abstract"]
        text = wire([doc["id"], doc["title"], [[r["id"], r["text"]] for r in rows]]).decode()+"\n"
        size = count(text)
        if used + size <= cap:
            pieces.append(text)
            used += size
    data = "".join(pieces)
    if count(data) > cap:
        raise ValueError("register overflow")
    return data.encode()


def covered(required, selected):
    return all(set(alternatives).intersection(selected) for alternatives in required)


def check_source(out, manifest):
    source = (out / "input/papers.jsonl").read_bytes()
    spans = (out / "spans.jsonl").read_bytes()
    if checksum(source) != manifest["input_sha256"] or checksum(spans) != manifest["spans_sha256"]:
        raise ValueError("collection changed")
    by_id = {row["id"]: row for row in manifest["documents"].values()}
    papers = list(map(json.loads, spans.splitlines()))
    for public, doc in zip(map(json.loads, source.splitlines()), papers, strict=True):
        data = (out / "text" / (doc["id"]+".txt")).read_bytes()
        if checksum(data) != by_id[doc["id"]]["text_sha256"] or doc["id"] != public["id"]:
            raise ValueError("paper mismatch")
        for r, text in zip(doc["spans"], public["paragraphs"], strict=True):
            if r["text"] != text or data[r["start"]:r["end"]].decode() != text:
                raise ValueError("span mismatch")
    return papers


def audit(out, count):
    manifest = json.loads((out / "manifest.json").read_bytes())
    papers = check_source(out, manifest)
    register = freeze(papers, count)
    (out / "abstracts-16k.jsonl").write_bytes(register)
    closed = {p[0] for _, _, rows in map(json.loads, register.splitlines()) for p in rows}
    full = {doc["id"]: doc for doc in papers}
    full_cost = {row["id"]: row["serialized_tokens"] for row in manifest["documents"].values()}
    rank = ranker(papers)
    spans = {s["id"]: s for d in papers for s in d["spans"]}
    costs = {k: count(wire([k, row["text"]]).decode()+"\n") for k, row in spans.items()}
    key = json.loads((HERE / "decisions.json").read_bytes())
    profiles, review, results = {}, [], {}
    docs = manifest["documents"]
    def expand(ref):
        label, number = ref.split(".")
        return f'{docs[label]["id"]}.{int(number):03d}'
    for name, profile in key["profiles"].items():
        profiles[name] = dict(profile, source=docs[name],
                              evidence=[spans[expand(f"{name}.{i}")] for i in profile["paragraphs"]])
    for case in key["cases"]:
        review.append(dict(id=case["id"], question=case["question"], decision=None,
                           supporting_spans=[], scope=None, rationale=None))
        needs = [[expand(ref) for ref in choice] for choice in case["needs"]]
        for choice in needs:
            for ref in choice:
                if ref not in spans:
                    raise ValueError("unknown provisional reference")
        ranking = rank(case["question"])
        scores = {}
        for cap in (8000, 120000):
            chosen, used = [], 0
            for ref in ranking:
                if used + costs[ref] <= cap:
                    chosen.append(ref)
                    used += costs[ref]
            scores[str(cap)] = dict(covered=covered(needs, chosen), used=used,
                                    passages=len(chosen))
        # Select entire documents by best passage, with a fixed 8K framing reserve.
        selected, used, paper_ids = set(), 0, []
        for doc in dict.fromkeys(ref.split(".")[0] for ref in ranking):
            if used + full_cost[doc] <= 120000:
                used += full_cost[doc]
                paper_ids.append(doc)
                selected.update(s["id"] for s in full[doc]["spans"])
        results[case["id"]] = dict(abstracts=covered(needs, closed), lexical=scores,
                                   whole_papers=dict(covered=covered(needs, selected),
                                                     used=used, ids=paper_ids),
                                   best_ranks=[min(ranking.index(r)+1 for r in opts) for opts in needs])
    (out / "review-blank.json").write_text(json.dumps(review, indent=2)+"\n")
    (out / "provisional-evidence.json").write_bytes(wire(dict(profiles=profiles, cases=key["cases"])))
    report = dict(status=key["status"], model_calls=0, input_sha256=manifest["input_sha256"],
                  source_tokens=manifest["text_tokens"], input_tokens=manifest["serialized_tokens"],
                  paragraphs=len(spans), documents=len(papers), closed_sha256=checksum(register),
                  closed_tokens=count(register.decode()), decisions=results,
                  coverage_only=dict(whole_120000=sum(x["whole_papers"]["covered"] for x in results.values()),
                                     abstracts=sum(x["abstracts"] for x in results.values()),
                                     **{f"bm25_{cap}":sum(x["lexical"][cap]["covered"]
                                                          for x in results.values())
                                        for cap in ("8000","120000")}))
    (out / "coverage.json").write_bytes(wire(report))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(json.dumps(audit(args.out, tiktoken_counter()), indent=2))
