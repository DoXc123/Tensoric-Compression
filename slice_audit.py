"""Offline evaluation only. Never pass the planted key or this trace to a builder."""
from collections import Counter
import json
from pathlib import Path
import sys

import slice_live as live
from grounding import conflicting_text

WIDTH = {"T2": 2, "T8": 8, "T40": 40, "X1": 2, "NB": 40}


def load(path):
    return json.loads(path.read_bytes())


def expand(artifact, node):
    if isinstance(node, str):
        return artifact["base"][node]
    if isinstance(node, list):
        return {**artifact["base"][node[0]], **node[1]}
    return node


def extraction(folder, corpus, width):
    outputs = []
    for w, _ in enumerate(live.windows(corpus["order"], width)):
        call = load(folder / "calls" / f"extract-k{width}-w{w:02d}.json")
        outputs.append((w, live.parse(call["result"])))
    raw, _, _ = live.gather_extractions(outputs)
    kept, _ = live.verify_claims(corpus, raw)
    return raw, {c["id"]: c for c in kept}


def trace(artifact, raw, kept, source, expected):
    label = live.norm(source["label"]).casefold()

    def matches(doc, term, body):
        return (doc == source["doc"] and live.norm(term).strip('"').casefold() == label
                and body["cohort"] == "pilot" and body["hours"] == expected)

    found = [c["id"] for c in raw if matches(c["source"], c["local_label"], c)]
    if not found:
        return "extraction", []
    verified = [key for key in found if key in kept]
    if not verified:
        return "quote", found
    for key in verified:
        claim = artifact["claims"].get(key)
        if (claim and matches(claim["source"], claim["local"], expand(artifact, claim["body"]))
                and artifact["evidence"].get(key) == [[source["doc"], *kept[key]["span"]]]):
            return "present", [key]
    return "compilation", verified


def audit_seed(folder):
    result = load(folder / "result.json")
    corpus = load(folder / "corpus.json")
    concepts = {c["id"]: c for c in corpus["truth"]["concepts"]}
    protected = {q["id"]: q for q in corpus["questions"] if q.get("exception")}
    cache, arms = {}, {}
    for arm, scores in result["arms"].items():
        rows = {r["id"]: r for r in scores["rows"]}
        info = {"exceptions": []}
        if arm in WIDTH:
            width = WIDTH[arm]
            if width not in cache:
                cache[width] = extraction(folder, corpus, width)
            raw, kept = cache[width]
            artifact = load(folder / f"artifact-{arm}.json")
            changed, mismatches, inherited = [], [], []
            for key, c in kept.items():
                record = artifact["claims"].get(key)
                if not record:
                    mismatches.append(key)
                    continue
                body = expand(artifact, record["body"])
                if body["definition"] != c["definition"]:
                    changed.append(key)
                if (isinstance(record["body"], list) and "hours" in record["body"][1]
                        and conflicting_text(body) and not conflicting_text(live.literal(c))):
                    inherited.append(key)
                if (record["source"] != c["source"] or record["local"] != c["local_label"]
                        or any(body[k] != live.literal(c)[k] for k in ("hours", "cohort"))
                        or artifact["evidence"].get(key) != [[c["source"], *c["span"]]]):
                    mismatches.append(key)
            info.update(extracted=len(raw), kept=len(kept), definition_changes=changed,
                        inherited_hour_flags=inherited, mismatches=mismatches,
                        extra_claims=sorted(artifact["claims"].keys() - kept.keys()))
        for qid, q in protected.items():
            row = rows[qid]
            source, = [s for s in concepts[q["concept"]]["sources"]
                       if "copy_of" not in s and s["pilot"][0] == "value"]
            candidates = [c["id"] for c in concepts.values() for src in c["sources"]
                          if src["doc"] == source["doc"] and src["label"] == source["label"]
                          and src["pilot"][0] != "none"]
            stage, ids = "untraced", []
            if arm in WIDTH:
                stage, ids = trace(artifact, raw, kept, source, int(q["value"]))
            info["exceptions"].append(dict(id=qid, source=source["doc"], expected=q["value"],
                                           got=row["got"], correct=row["ok"], claims=ids, stage=stage,
                                           ambiguous=len(candidates) > 1))
        arms[arm] = info
    return {"seed": result["seed"], "arms": arms}


def run(root):
    seeds = [audit_seed(p.parent) for p in sorted(root.glob("seed-*/result.json"))]
    if not seeds:
        return "no results"
    lines = ["# Protected exceptions", "",
             "Stage shows the first missing pilot value. Present means source, local label, "
             "cohort, hours and span survived. A changed definition needs separate review. "
             "Baseline contexts have no claim trace.", "",
             "| Seed | Arm | Question | Source | Hours | Artifact | Answer |",
             "|---:|---|---|---|---:|---|---|"]
    summary = {}
    for seed in seeds:
        for arm, info in seed["arms"].items():
            counts = summary.setdefault(arm, Counter())
            counts["definition_changes"] += len(info.get("definition_changes", []))
            counts["inherited_hour_flags"] += len(info.get("inherited_hour_flags", []))
            counts["mismatches"] += len(info.get("mismatches", [])) + len(info.get("extra_claims", []))
            if info.get("kept") == 0:
                counts["empty"] += 1
            for e in info["exceptions"]:
                counts["total"] += 1
                counts["ambiguous_questions"] += e["ambiguous"]
                if not e["correct"]:
                    counts["wrong"] += 1
                    counts[e["stage"]] += 1
                if e["correct"] and not e["ambiguous"] and e["stage"] in ("present", "untraced"):
                    continue
                got = json.dumps(e["got"], ensure_ascii=False).replace("|", "&#124;")
                if e["ambiguous"]:
                    got += " (ambiguous label)"
                lines.append(f"| {seed['seed']} | {arm} | {e['id']} | {e['source']} | "
                             f"{e['expected']} | {e['stage']} | {got} |")
    for ext, data in [("json", json.dumps({"summary": summary, "seeds": seeds}, indent=2)),
                      ("md", "\n".join(lines))]:
        path = root / ("exceptions." + ext)
        tmp = path.with_suffix("." + ext + ".tmp")
        tmp.write_text(data + "\n")
        tmp.replace(path)
    return json.dumps(summary)


if __name__ == "__main__":
    print(run(Path(sys.argv[1])))
