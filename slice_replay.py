"""Question-blind unary replay from saved thin-slice extractions. No model calls.

Keep all local definitions verbatim, mark every pilot claim for protection, and
test local pilot lookups only after freezing the bytes. This does not evaluate
transport, factors, synthesis, or the live free-text reader.
"""
import json
from pathlib import Path
import sys

from base_codec import require
from compressor import wire
import semantic_codec as codec
from slice_audit import extraction, load


def freeze(documents, kept, roots):
    require(kept, "empty extraction")
    records = dict(documents=sorted(documents, key=wire), claims={}, evidence={})
    if roots:
        records["roots"] = roots
    for cid, c in kept.items():
        cohort, hours = c["cohort"], c["hours"]
        require(cohort in ("regular", "pilot", "all") and type(hours) is int and hours >= -1,
                "invalid deadline")
        scope = {"cohort": ["pilot", "regular"] if cohort == "all" else [cohort]}
        body = dict(key=c["definition"], scope=scope, value=None if hours == -1 else hours)
        claim = dict(source=c["source"], frame=c["source"], local=c["local_label"], body=body)
        if cohort == "pilot":
            claim["exception"] = True
        records["claims"][cid] = claim
        records["evidence"][cid] = [[c["source"], *c["span"]]]
    return codec.compress({"documents": documents}, records)


def pilot(reader, source, label):
    # This operation is restricted to the replay grammar, with no replacements.
    ids = reader.index.select(("source", source), ("term", label),
                              ("scope", "cohort", wire("pilot")))
    if not ids:
        return {"status": "missing", "value": None}
    claims = reader.doc["claims"]
    keys = {claims[k]["body"]["key"] for k in ids}
    if len(keys) != 1:
        return {"status": "unknown", "value": None, "claims": ids}
    key, = keys
    # Another term may share a predicate. Avoid using its evidence as this term's proof.
    ans = reader.lookup(key, {"cohort": "pilot"}, source)
    if set(ans["effective"]) != set(ids):
        return {"status": "unknown", "value": None, "claims": ids}
    return ans


def replay(folder, width):
    corpus = load(folder / "corpus.json")
    _, kept = extraction(folder, corpus, width)
    roots = load(folder / f"artifact-T{width}.json")["roots"]
    row = dict(seed=corpus["seed"], width=width, claims=len(kept))
    try:
        frozen = freeze(corpus["documents"], kept, roots)
    except ValueError as exc:
        return dict(row, rejected=str(exc))
    reader = codec.Reader(frozen)
    checks = []
    for c in corpus["truth"]["concepts"]:
        if c["type"] != "exception":
            continue
        src, = [s for s in c["sources"] if "copy_of" not in s and s["pilot"][0] == "value"]
        ans = pilot(reader, src["doc"], src["label"])
        checks.append(dict(source=src["doc"], expected=src["pilot"][1], answer=ans,
                           ok=ans["status"] == "answered" and ans["value"] == src["pilot"][1]))
    return dict(row, bytes=len(frozen), checks=checks)


def main(root):
    rows = [replay(p.parent, w) for p in sorted(root.glob("seed-*/result.json")) for w in (2, 8, 40)]
    (root / "unary-replay.json").write_text(json.dumps(rows, indent=2))
    for row in rows:
        checks = row.get("checks", [])
        print(row["seed"], row["width"], row.get("rejected") or
              f"{sum(c['ok'] for c in checks)}/{len(checks)} protected")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
