"""Reproduce the portable competition replay from the two sibling checkouts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROJECTS = HERE.parent.parent
ARMS = ("cap-200k", "open", "compact")
CACHES = {"45": "benchmark_contexts", "200": "fr20_candidates_200",
          "500": "fr20_candidates_500", "fusion": "fr20_candidates_500_rrf"}


def read(path):
    return json.loads(path.read_bytes())


def require(test, label):
    if not test:
        raise ValueError(f"Evidence mismatch: {label}")


def decisions(eye):
    sys.path.insert(0, str(eye))
    from tools import context_sweep as sweep
    base = eye / "research/evidence/context-sweep-2026-12-16/fresh-12"
    plan = {(p["index"], p["arm"]): p for p in read(base / "plan.json")}
    scores = read(base / "score.json")
    cases = []
    for index in range(16, 28):
        events, key = sweep.case(index, 30000)
        digest = sweep.study.digest(events)
        past = events[:-sweep.TAIL]
        # Same append-only projection as the compact control, before seeing edits.
        register = [{"seq": e["seq"], "text": e["data"]["prompt"]} for e in past
                    if e["agent"] == "parent" and e["event"] == "UserPromptSubmit"]
        by_id = {e["seq"]: e for e in events}
        details = []
        for act, rule in key:
            edit = by_id[act]["data"]["tool_input"]
            details.append(dict(act=act, rule=rule, path=edit["file_path"], value=edit["content"],
                                instruction=by_id[rule]["data"]["prompt"]))
        arms = {}
        for arm in ARMS:
            p = plan[index, arm]
            packet, _, _ = sweep.rows_for(events, arm)
            receipt = read(base / f"{index}-{arm}.json")
            require(p["history"] == digest and p["expected"] == key, "history or answer key")
            require(receipt["hash"] == p["request"] == sweep.study.digest(
                sweep.packet(packet, p["output_cap"])), "request hash")
            require(receipt["model"] == "subq-savant-1.4" and receipt["cap"] == 8192, "model settings")
            if arm == "compact":
                require([e["seq"] for e in packet[:-sweep.TAIL]] == [e["seq"] for e in register],
                        "decision register")
            valid = receipt["finish"] == "stop"
            result = receipt["answer"] if valid else {"alerts": []}
            if valid:
                require(json.loads(receipt["raw"]) == result, "response")
            scored = sweep.handoff.score(packet, key, result)
            require(scored == scores["histories"][str(index)][arm], "incident links")
            arms[arm] = dict(exact=scored["exact"], tokens=receipt["usage"]["prompt_tokens"],
                             finish=receipt["finish"], request=p["request"], alerts=result["alerts"],
                             first=packet[0]["seq"])
        cases.append(dict(id=index, history=digest, register=register, incidents=details, arms=arms))
    return cases


def biodiversity(app):
    sys.path.insert(0, str(app))
    from backend.app.retrieval import passages, resolve_references
    data = app / "data/savant_cache"
    bench = app / "benchmarks"
    manifest = read(data / "manifest.full.json")
    pages = passages(manifest)
    reports = {r["id"]: r for r in manifest["reports"]}
    questions = read(bench / "questions_fr.json")
    ids = {q["id"] for q in questions}
    # Resolve all selected pages first. Evaluation labels never enter a ranking.
    rankings = {}
    for arm, name in CACHES.items():
        cached = read(data / (name + ".json"))
        rankings[arm] = {}
        for q in sorted(ids):
            resolved = resolve_references(cached[q], pages)
            require(len(resolved) == len(cached[q]), "duplicate ranked page")
            rankings[arm][q] = [[row["report_id"], row["locator"]] for row in resolved]
    gold = read(bench / "gold_answers.json")
    overrides = read(bench / "reports/full_text_overrides.json")
    result = []
    used = set()
    for q in questions:
        ident = q["id"]
        expected = []
        for item in gold[ident]["citations"]:
            rid = item["report_id"]
            page = overrides[rid]["pages"][item["locator"]]
            ref = [rid, f"PDF p. {page}"]
            require(ref[1] in reports[rid]["locators"], "reference page")
            if ref not in expected:
                expected.append(ref)
        found = {arm: table[ident] for arm, table in rankings.items()}
        for refs in [expected, *found.values()]:
            used.update(rid for rid, _ in refs)
        result.append(dict(**q, expected=expected, selections=found))
    require(sum(len(q["expected"]) for q in result) == 31, "question/page denominator")
    for arm, total in zip(CACHES, (9, 17, 23, 26)):
        require(sum(ref in q["selections"][arm] for q in result for ref in q["expected"]) == total,
                f"page recall for {arm}")
    return dict(questions=result, reports={rid: {k: reports[rid][k] for k in ("title", "url")}
                                          for rid in sorted(used)},
                manifest=sha256((data / "manifest.full.json").read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eye", type=Path, default=PROJECTS / "Divergence-Eye")
    parser.add_argument("--app", type=Path, default=PROJECTS / "my-app")
    parser.add_argument("--out", type=Path, default=HERE / "replay.html")
    args = parser.parse_args()
    evidence = dict(eye=decisions(args.eye.resolve()), bio=biodiversity(args.app.resolve()))
    payload = json.dumps(evidence, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    html = (HERE / "template.html").read_text().replace("/*EVIDENCE*/", payload)
    args.out.write_text(html)
    print(f"Verified 36 review receipts and 80 evidence rankings. Built {args.out}")


if __name__ == "__main__":
    main()
