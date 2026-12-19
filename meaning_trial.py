"""Offline v0.3 source controls and diagnostic replay of completed live extractions."""
import argparse
from collections import Counter
import json
from pathlib import Path

from base_codec import require
from compressor import wire
import grounding
import planted
import semantic_codec as codec
from slice_audit import WIDTH, expand, extraction, load
from slice_live import literal
from slice_replay import pilot
import transport


def control(seed):
    corpus = planted.generate(seed)
    documents = corpus["documents"]
    records = grounding.records_from_text(documents)
    snapshot = {"documents": documents}
    # A single deterministic storage candidate. No questions or answer key.
    candidates = Counter(wire(c["body"]) for c in records["claims"].values()
                         if c["body"]["value"] is not None)
    candidate = json.loads(candidates.most_common(1)[0][0])
    raw = codec.compress(snapshot, records, [candidate])
    grounding.verify_source(raw, documents)
    reader = codec.Reader(raw)
    # Reveal the generator's truth only after freezing and re-reading the artifact.
    counts = Counter()
    for concept in corpus["truth"]["concepts"]:
        key = transport.predicate(concept["event"], concept["anchor"])
        for src in concept["sources"]:
            doc = src["doc"]
            answer = reader.lookup(key, {"cohort": "regular"}, doc)
            require(answer["status"] == "answered" and answer["value"] == concept["regular"],
                    f"{seed} {doc} regular")
            counts["regular"] += 1
            kind, value = src["pilot"]
            ans = reader.lookup(key, {"cohort": "pilot"}, doc)
            status = {"same": "answered", "value": "answered", "unknown": "unknown",
                      "none": "out_of_scope"}[kind]
            require(ans["status"] == status and ans["value"] == value, f"{seed} {doc} pilot")
            counts["pilot"] += 1
            if concept["type"] == "exception" and kind == "value" and "copy_of" not in src:
                local = pilot(reader, doc, src["label"])
                require(all(reader.doc["claims"][cid].get("exception") for cid in ans["effective"]),
                        "protected marker missing")
                counts["protected"] += 1
                if local["status"] == "unknown":
                    keys = {reader.doc["claims"][cid]["body"]["key"] for cid in local["claims"]}
                    require(len(keys) > 1, "unexplained protected abstention")
                    counts["ambiguous_label"] += 1
                    print("ambiguous", seed, doc, src["label"], sorted(keys))
                else:
                    require(local["status"] == "answered" and local["value"] == value,
                            "protected label answer failed")
                    counts["label_answered"] += 1
    for rule in corpus["truth"]["rules"]:
        doc = rule["doc"]
        a, b, y = reader.doc["factors"][doc]["args"]
        for x1 in (False, True):
            for x2 in (False, True):
                result = reader.project([doc], y, {a: x1, b: x2}, {"period": "same week"})
                expected = x1 != x2 if rule["op"] == "xor" else x1 and x2
                require(result["status"] == "answered" and result["value"] is expected, "factor lost")
                counts["joint"] += 1
    counts.update(bytes=len(raw), maps=len(reader.doc.get("maps", {})),
                  sources=len(documents), questions=len(corpus["questions"]),
                  input_bytes=sum(len(t.encode()) for t in documents.values()))
    return counts


def literal_fallback(art, kept):
    """Storage control only. Drop uncertified base links, preserve local facts and proofs."""
    require(art["claims"].keys() == kept.keys(), "different claim set")
    flat = {k: v for k, v in art.items() if k not in ("base", "support", "claims")}
    flat["claims"] = {}
    for cid, c in kept.items():
        prev = art["claims"][cid]
        require(c["source"] == prev["source"] and c["local_label"] == prev["local"]
                and art["evidence"][cid] == [[c["source"], *c["span"]]], "bad identity or span")
        flat["claims"][cid] = dict(prev, body=literal(c))
    return flat


def inspect_artifact(art, kept, anchors):
    flat = literal_fallback(art, kept)
    changed, collisions, ungrounded = [], [], []
    for cid, c in art["claims"].items():
        body = expand(art, c["body"])
        local = flat["claims"][cid]["body"]
        if body["definition"] != local["definition"]:
            changed.append(cid)
        if isinstance(c["body"], list) and "hours" in c["body"][1]:
            nums = grounding.conflicting_text(body)
            if nums and not grounding.conflicting_text(local):
                collisions.append(dict(id=cid, source=c["source"], term=c["local"],
                                       numeric=body["hours"], inherited=body["definition"]))
    mixed = []
    for bid in art.get("base", {}):
        members = [cid for cid, c in art["claims"].items()
                   if c["body"] == bid or isinstance(c["body"], list) and c["body"][0] == bid]
        if len({anchors[k] for k in members if k in anchors}) > 1:
            mixed.append(bid)
        if any(k not in anchors for k in members):
            ungrounded.append(bid)
    return dict(changed=changed, collisions=collisions, mixed=mixed, ungrounded=ungrounded,
                live_bytes=len(wire(art)), flat_bytes=len(wire(flat)))


def replay(folder):
    corpus = load(folder / "corpus.json")
    out = dict(seed=corpus["seed"], widths={}, arms={})
    for width in sorted(set(WIDTH.values())):
        _, kept = extraction(folder, corpus, width)
        checks = grounding.coverage(corpus["documents"], kept)
        counts = [load(p)["result"]["usage"]["prompt_tokens"]
                  for p in (folder / "calls").glob(f"extract-k{width}-w??.json")]
        out["widths"][width] = dict(checks, prompt_tokens=counts)
        for arm, k in WIDTH.items():
            if k == width:
                art = load(folder / f"artifact-{arm}.json")
                out["arms"][arm] = inspect_artifact(art, kept, checks["keys"])
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign", type=Path, default=Path("runs/thin-slice/night"))
    parser.add_argument("--out", type=Path, default=Path("runs/meaning/control.json"))
    args = parser.parse_args()
    totals = Counter()
    for seed in range(1, 61):
        totals.update(control(seed))
    print("60 template controls", totals)
    saved = [replay(p.parent) for p in sorted(args.campaign.glob("seed-*/result.json"))]
    for width in sorted(set(WIDTH.values())):
        rows = [r["widths"][width] for r in saved]
        print(width, "covered", sum(r["covered"] for r in rows), "/", sum(r["expected"] for r in rows),
              "unverified", sum(len(r["unverified"]) for r in rows))
    for arm in WIDTH:
        rows = [r["arms"][arm] for r in saved]
        print(arm, {k: sum(len(r[k]) if isinstance(r[k], list) else r[k] for r in rows)
                    for k in ("changed", "collisions", "mixed", "ungrounded", "live_bytes", "flat_bytes")})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(dict(template_control=totals, cached=saved), indent=2))


if __name__ == "__main__":
    main()
