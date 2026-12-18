"""Find possible gaps in whole-paper retrieval on the public corpus.

For each paper, build a query from its title and abstract, rank every paragraph
with the same BM25 used by the pilot, and select whole papers within 120K. A
candidate is an omitted peer with qualifying language. Peers come from topic
labels and shared vocabulary. Reviewers must check whether the passage changes
an answer. The miss count deduplicates targets, while controls count pairs.
"""
from collections import Counter
import json
from math import log
import re

from competition.semantic import audit, experiment as ex
from supervisor.provider import tiktoken_counter

ROOT = ex.DEFAULT_CORPUS.parent / "semantic-pilot-v2-20261217"
EXCEPTION = ("however", "but ", "only", "partial", "not supported", "did not", "cannot",
             "unable", "limitation", "except", "caution", "failed", "no evidence",
             "not establish", "should be interpreted")


def exception_rows(spans):
    rows = []
    for span in spans:
        text = span["text"]
        low = text.lower()
        hits = sum(low.count(word) for word in EXCEPTION)
        if hits:
            rows.append({"id": span["id"], "hits": hits, "text": text[:260]})
    rows.sort(key=lambda r: (-r["hits"], r["id"]))
    return rows


def search(data, count):
    papers = audit.check_source(data["root"], data["manifest"])
    rank = audit.ranker(papers)
    titles = {p["id"]: p["title"] for p in papers}
    abstracts = {p["id"]: " ".join(s["text"] for s in p["spans"]
                                  if s["section"][0] == "Abstract") for p in papers}
    document_terms = {pid: set(re.findall(r"[a-z]{4,}", text.lower()))
                      for pid, text in abstracts.items()}
    frequency = Counter(term for terms in document_terms.values() for term in terms)
    idf = {term: round(log((len(papers) + 1) / (n + 0.5)), 3)
           for term, n in frequency.items()}
    full = {p["id"]: f'[{p["id"]}] {p["title"]}\n' + "".join(
        f'[{s["id"]}] {s["text"]}\n' for s in p["spans"]) for p in papers}
    sizes = {pid: count(text) for pid, text in full.items()}
    spans = {p["id"]: p["spans"] for p in papers}
    exceptions = {pid: exception_rows(rows) for pid, rows in spans.items()}
    topic = {m["id"]: m.get("candidate_topic") for m in data["documents"].values()}
    vocab = ("grit", "perseverance", "consistency", "invariance", "factor", "reliability",
             "validity", "likert", "self-efficacy", "resilience", "engagement", "burnout",
             "procrastination", "scale", "instrument", "questionnaire", "psychometric")
    keywords = {pid: {word for word in vocab if word in abstract.lower()}
                for pid, abstract in abstracts.items()}
    peers = {}
    for source in titles:
        peers[source] = sorted(
            other for other in titles if other != source and (
                topic.get(other) == topic.get(source)
                or len(keywords[source] & keywords[other]) >= 2
            )
        )
    candidates, controls = [], []
    for source, targets in peers.items():
        if not targets:
            continue
        query = titles[source] + ". " + abstracts.get(source, "")
        ranking = rank(query)
        first_rank = {}
        for position, ref in enumerate(ranking, 1):
            first_rank.setdefault(ref.split(".")[0], position)
        chosen, left = set(), 120_000
        for pid in first_rank:
            if sizes[pid] <= left:
                chosen.add(pid)
                left -= sizes[pid]
        source_terms = document_terms[source]
        for target in targets:
            rows = exceptions[target]
            hits = sum(r["hits"] for r in rows)
            top = rows[0] if rows else None
            span_terms = set(re.findall(r"[a-z]{4,}", top["text"].lower())) if top else set()
            shared = sorted(source_terms & span_terms, key=lambda t: -idf.get(t, 0))
            weight = round(sum(idf.get(t, 0) for t in shared if idf.get(t, 0) > 1), 3)
            row = {"source": source, "target": target,
                   "source_title": titles[source], "target_title": titles[target],
                   "target_best_span_rank": first_rank.get(target), "papers_selected": len(chosen),
                   "source_selected": source in chosen,
                   "exception_spans": rows[:3],
                   "exception_hits": hits,
                   "exception_density": round(hits / max(1, len(spans[target])), 4),
                   "shared_terms": shared[:12], "shared_count": len(shared),
                   "shared_weight": weight}
            (controls if target in chosen else candidates).append(row)
    candidates = [r for r in candidates if r["shared_weight"] > 2 and r["source_selected"]]
    candidates.sort(key=lambda r: (-r["shared_weight"], -r["exception_density"]))
    controls.sort(key=lambda r: (-r["shared_weight"], -r["exception_density"]))
    seen, unique = set(), []
    for row in candidates:
        if row["target"] in seen:
            continue
        seen.add(row["target"])
        unique.append(row)
    candidates = unique
    return {"status": "candidate search only; relationships require adjudication",
            "model_calls": 0,
            "source_sha256": data["manifest"]["input_sha256"],
            "counts": {"candidate_pairs": sum(len(v) for v in peers.values()),
                       "missed_with_qualifier": len(candidates),
                       "retrieved_controls": len(controls)},
            "candidates": candidates[:20],
            "retrieved_controls": controls[:10]}


if __name__ == "__main__":
    result = search(ex.corpus(ex.DEFAULT_CORPUS), tiktoken_counter())
    (ROOT / "retrieval-candidates.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["counts"]))
    for row in result["candidates"][:8]:
        first = row["exception_spans"][0]["id"] if row["exception_spans"] else "-"
        print(row["source"], "->", row["target"], "rank", row["target_best_span_rank"],
              "hits", row["exception_hits"], first)
