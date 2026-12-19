"""Source checks for the planted grammar. Never consult questions or the planted key.

This parser is a control for the compiler, not a discovery model for arbitrary prose.
"""
from collections import defaultdict
from itertools import combinations, product
import re

from base_codec import require
from compressor import wire
import planted
import slice_fake
import semantic_codec
import transport


def mentions(documents):
    for source, text in documents.items():
        matches = list(slice_fake.MENTION.finditer(text))
        require(len(matches) == text.count('In this report, "'), f"unsupported mention in {source}")
        for m in matches:
            event = slice_fake.event_of(m["desc"])
            origin = slice_fake.anchor_of(m["anchor"])
            scope = m["scope"]
            require(scope in ("every cohort, including the pilot cohort", "the regular cohort"),
                    "unrecognized scope")
            span = [source, len(text[:m.start()].encode()), len(text[:m.end()].encode())]
            yield (source, m["label"], "regular" if scope == "the regular cohort" else "all",
                   slice_fake.hours(m["hrs"]), transport.predicate(event, origin), span)
            if m["rest"]:
                value = None
                if m["phrs"]:
                    value = slice_fake.hours(m["phrs"])
                    anchor = m["rest"].split(" after ", 1)[1].removesuffix(".")
                    origin = slice_fake.anchor_of(anchor)
                yield source, m["label"], "pilot", value, transport.predicate(event, origin), span


def coverage(documents, kept):
    """Match only when the quoted span intersects the correct source definition."""
    expected = list(mentions(documents))
    found, extra, matched = set(), [], {}
    for cid, c in kept.items():
        key = (c["source"], c["local_label"], c["cohort"], None if c["hours"] == -1 else c["hours"])
        start, end = c["span"]
        hits = [i for i, row in enumerate(expected) if row[:4] == key
                and row[5][1] < end and start < row[5][2]]
        if len(hits) == 1:
            found.add(hits[0])
            matched[cid] = expected[hits[0]][4]
        else:
            extra.append(cid)
    gaps = [row for i, row in enumerate(expected) if i not in found]
    return dict(expected=len(expected), covered=len(found), gaps=gaps, unverified=extra, keys=matched)


def add_factor(records, src, op, span):
    args = []
    for i, term in enumerate((*planted.RULE_INPUTS, "flagged for review")):
        cid = f"{src}-v{i}"
        args.append(cid)
        records["claims"][cid] = dict(source=src, frame=src, local=term,
                                      body=dict(key=term, scope={"period": ["same week"]}, value=None))
        records["evidence"][cid] = [span]
    rows = [[x, y, (x != y if op == "xor" else x and y)] for x, y in product((False, True), repeat=2)]
    records.setdefault("factors", {})[src] = dict(args=args, proof=args, rows=rows,
                                                 scope={"period": ["same week"]})


def records_from_text(documents):
    """Canonical source control. Resolve the meaning from the complete local clause."""
    records = dict(documents=sorted(documents, key=wire), claims={}, evidence={})
    by_event = defaultdict(list)
    for i, (src, label, cohort, value, key, span) in enumerate(mentions(documents)):
        cid = f"d{i:03}"
        scope = {"cohort": ["pilot", "regular"] if cohort == "all" else [cohort]}
        body = dict(key=key, scope=scope, value=value)
        claim = dict(source=src, frame=src, local=label, body=body)
        if cohort == "pilot":
            claim["exception"] = True
        records["claims"][cid] = claim
        records["evidence"][cid] = [span]
        by_event[key].append(cid)
    for src, text in documents.items():
        copy = slice_fake.REPRINT.search(text)
        if copy:
            parent = copy[1]
            require(parent in documents and text.endswith("\n\n" + documents[parent]), "unverified reprint")
            records.setdefault("roots", {})[src] = parent
        for op in ("xor", "and"):
            clause = planted._rule_text({"op": op})
            start = text.find(clause)
            if start >= 0:
                offset = len(text[:start].encode())
                add_factor(records, src, op, [src, offset, offset + len(clause.encode())])
    for ids in by_event.values():
        for left, right in combinations(ids, 2):
            a, b = [records["claims"][cid]["body"] for cid in (left, right)]
            scope = semantic_codec.overlap(a["scope"], b["scope"])
            if scope is None:
                continue
            kind, image, _ = transport.compare(a, b)
            if kind in ("left_implies_right", "right_implies_left"):
                records.setdefault("conflicts", []).append(dict(left=left, right=right, scope=scope))
            edge = {"from": left, "to": right, "kind": kind, "image": image,
                    "scope": scope, "proof": [left, right]}
            records.setdefault("maps", {})[left + "/" + right] = edge
    if "conflicts" in records:
        records["conflicts"].sort(key=wire)
    return records


def verify_source(raw, documents):
    """Require the independent source projection, including proofs, exceptions and factors."""
    snapshot = {"documents": documents}
    decoded = semantic_codec.unpack(raw, snapshot)
    expected = records_from_text(documents)
    require(wire({k: v for k, v in decoded.items() if k in semantic_codec.SECTIONS}) == wire(expected),
            "source projection changed")
    return decoded


# Strict diagnostic for explicit numeric deadlines. Other forms remain unclassified.
HOURS = re.compile(r"\b(\d+)[ -]hours?\b", re.I)


def conflicting_text(body):
    return [int(n) for n in HOURS.findall(body["definition"]) if int(n) != body["hours"]]
