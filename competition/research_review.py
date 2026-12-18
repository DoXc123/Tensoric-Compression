"""Read-only checks for the December research review. No provider dispatch."""
from collections import Counter
import json
from pathlib import Path

from competition.compare_widths import Reader
from competition.context_scale import archive_rows, fingerprint, restore
from competition.semantic import audit, experiment as ex, register
from compressor import wire
from supervisor.experiment import scale_live as scale
from supervisor.provider import tiktoken_counter


def direct_reads():
    """Replay the two largest high-overlap direct archive comparisons."""
    stage = Path("runs/load-20261217.JM9vNyCl/scale").resolve()
    scores = ex.read_json(stage / "scores.json")
    reader = Reader(stage)
    results = {}
    for row in ex.read_json(scale.FIXTURES)["runs"]:
        if row["shared_fields"] != 43 or row["target"] not in (4800000, 8000000):
            continue
        name = f'{row["target"]}-43'
        services, raw, gold = scale.prepare(row)
        assert gold == ex.read_json(stage / "keys" / (name + ".json"))
        queries = [item[:2] for item in gold]
        ids = {i for i, _ in queries}
        result = results[name] = {}
        for layout in ("plain", "tensoric", "retrieval"):
            job = f"{name}-{layout}"
            saved = scores[job]
            stats = result[layout] = {}
            if layout == "retrieval":
                rows = [line for line in raw if json.loads(line)[2] in ids]
            else:
                rows = list(archive_rows(services, layout))
                spec = row["archives"][layout]
                assert restore(rows) == raw and fingerprint(rows) == spec["sha256"]
                stats["local_tokens"] = spec["tokens"]
                if not spec["fits"]:
                    assert saved["feasible"] is False
                    stats["status"] = "infeasible"
                    continue
            answers = scale.ask(reader, job, len(services), rows, queries, packed=layout != "retrieval")
            assert answers == saved["answers"]
            misses = []
            for answer, expected in zip(answers, gold, strict=True):
                if answer == expected:
                    continue
                i, check = expected[:2]
                inherited = False
                if layout != "retrieval":
                    node = json.loads(rows[i+1])[3]
                    inherited = node[0] == "0" and str(check) not in node[1]
                misses.append(dict(expected=expected, observed=answer,
                                   production_inherited=inherited, position=(i+1)/len(services)))
            assert len(gold) - len(misses) == saved["correct"]
            call = reader.calls[-1]
            stats.update(correct=saved["correct"], probes=len(gold), misses=misses,
                         provider_input=call["input"], output=call["output"],
                         seconds=call["seconds"], request_sha256=call["request_sha256"])
    assert len(results) == 2
    return results


def citation_packets(papers, cap=ex.SOURCE_TARGET):
    """Keep connected components together, in order of first appearance. No keys."""
    doi = {p["doi"]: p["id"] for p in papers}
    graph = {p["id"]: set() for p in papers}
    edges = []
    for paper in papers:
        for cited in paper["cites"]:
            a, b = paper["id"], doi[cited]
            edges.append((a, b))
            graph[a].add(b)
            graph[b].add(a)
    packets, seen = [], set()
    for doc in graph:
        if doc in seen:
            continue
        todo, component = [doc], set()
        while todo:
            current = todo.pop()
            if current not in component:
                component.add(current)
                todo.extend(graph[current] - component)
        seen.update(component)
        members = [p for p in papers if p["id"] in component]
        size = sum(p["tokens"] for p in members)
        if size > cap:
            raise ValueError("component exceeds source allowance")
        if not packets or packets[-1]["source_tokens"] + size > cap:
            packets.append(dict(papers=[], source_tokens=0))
        packets[-1]["papers"].extend(p["id"] for p in members)
        packets[-1]["source_tokens"] += size
    return edges, packets


def semantic():
    count = tiktoken_counter()
    data = ex.corpus(ex.DEFAULT_CORPUS)
    plan = ex.read_json("runs/semantic-offline-20261217/plan.json")
    assert plan["corpus"]["input_sha256"] == data["manifest"]["input_sha256"]
    builders = plan["builders"]
    original = builders["narrow"]["packets"]
    papers = audit.check_source(data["root"], data["manifest"])
    edges, grouped = citation_packets([dict(p, tokens=count(wire(p).decode()) + 1)
                                       for p in data["papers"]])
    abstracts = audit.freeze(papers, count)
    abstract_ids = {ref for _, _, rows in map(json.loads, abstracts.splitlines()) for ref, _ in rows}
    rank = audit.ranker(papers)
    lengths = {s["id"]: count(wire([s["id"], s["text"]]).decode() + "\n")
               for p in papers for s in p["spans"]}
    full = {p["id"]: p["serialized_tokens"] for p in data["documents"].values()}
    questions = ex.resolve_refs(ex.read_json(ex.QUESTIONS), data)
    assert plan["questions_sha256"] == ex.checksum(wire(questions))
    groups = questions["groups"]
    needs = {f'{g["id"]}.{k}': req for g in groups for k, req in g["required"].items()}
    assert all(r in lengths for req in needs.values() for opts in req for r in opts)

    def geometry(packets):
        owner = {pid: i for i, p in enumerate(packets) for pid in p["papers"]}
        assert Counter(pid for p in packets for pid in p["papers"]) == Counter(full.keys())
        return dict(tokens=[p["source_tokens"] for p in packets],
                    crossing_citations=[[a, b] for a, b in edges if owner[a] != owner[b]],
                    covered_per_packet=[sum(audit.covered(req, {r for r in lengths
                        if owner[r.split(".")[0]] == i}) for req in needs.values())
                        for i in range(len(packets))])

    def take(order, sizes, budget):
        selected = set()
        for key in order:
            if sizes[key] <= budget:
                selected.add(key)
                budget -= sizes[key]
        return selected

    coverage = {}
    # Post hoc sensitivity, make the named subcollection explicit to search.
    scope = " ".join(data["documents"][key]["title"] for key in "ABC")
    named_scope = {}
    scorer_passes = []
    for group in groups:
        # Negative control with access to the key. No explanation, scope or transfer set.
        stub = {}
        for key, question in group["question"].items():
            req = group["required"][key]
            stub[key] = dict(verdict=group["acceptable"][key][0], citations=[o[0] for o in req])
            ranking = rank(question)
            chosen = take(dict.fromkeys(r.split(".")[0] for r in ranking), full, 120000)
            if group["id"] == "G6":
                reranked = rank(question + " " + scope)
                scoped = take(dict.fromkeys(r.split(".")[0] for r in reranked), full, 120000)
                named_scope[key] = audit.covered(
                    req, {r for r in lengths if r.split(".")[0] in scoped})
            selected = {"abstracts_16k": abstract_ids,
                        "whole_120k": {r for r in lengths if r.split(".")[0] in chosen},
                        "bm25_8k": take(ranking, lengths, 8000),
                        "bm25_120k": take(ranking, lengths, 120000)}
            coverage[f'{group["id"]}.{key}'] = {
                method: audit.covered(req, ids) for method, ids in selected.items()}
        if register.score_group(group, stub, data["spans"])["passed"]:
            scorer_passes.append(group["id"])
    return dict(corpus_sha256=plan["corpus"]["input_sha256"], questions_sha256=plan["questions_sha256"],
                decisions=len(needs), groups=len(groups), directed_citations=len(edges),
                saved_crossing_count=builders["narrow"]["cross_packet"]["links"],
                saved_regrouping_identical=original == builders["regrouped"]["packets"],
                original=geometry(original), citation_grouped=geometry(grouped),
                generation={k: builders[k]["output"] for k in ("wide", "narrow", "regrouped")},
                key_only_groups_passing=scorer_passes, abstracts_tokens=count(abstracts.decode()),
                posthoc_g6_whole_120k_with_scope_titles=named_scope,
                coverage={k: sum(row[k] for row in coverage.values()) for k in next(iter(coverage.values()))},
                missing={k: [m for m, ok in row.items() if not ok] for k, row in coverage.items()})


if __name__ == "__main__":
    print(json.dumps(dict(new_model_calls=0, direct=direct_reads(), semantic=semantic()), indent=2))
