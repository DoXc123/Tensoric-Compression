"""Absolute v0.3 structured codec. Candidate templates are supplied by the caller."""
from functools import reduce
from itertools import combinations
import json
from operator import and_
import re

import compressor as v2
from compressor import wire
from meter import canonical

CORE = {"v", "layout", "sources", "terms", "rules", "amends", "copies", "joint"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def name(value):
    return isinstance(value, str) and bool(value)


def envelope(doc, extensions=()):
    require(CORE <= doc.keys() <= CORE | {"ids", "base", "support"} | set(extensions),
            "missing or unknown member")
    require(doc["v"] == "0.3" and doc["layout"] in v2.LAYOUTS.values(), "unsupported version/layout")
    require(name(doc["sources"]) and re.fullmatch("[0-9a-f]{64}", doc["sources"]), "archive hash")
    for field in ("terms", "rules", "amends", "copies", "joint", "base", "support"):
        entries = doc.get(field, {})
        require(isinstance(entries, dict) and all(map(name, entries)), "invalid " + field)
    require(all(map(name, doc["terms"].values())), "empty term")
    studies, amendments, copies = (doc[k].keys() for k in ("terms", "amends", "copies"))
    sources = studies | amendments | copies
    require(len(sources) == len(studies) + len(amendments) + len(copies), "source collision")
    require(doc["rules"].keys() == studies | amendments, "rule owners")
    require(all(name(s) and s in studies for s in doc["copies"].values()), "invalid copy")
    seen = set()
    for link in doc["amends"].values():
        require(isinstance(link, list) and len(link) == 2 and name(link[0])
                and link[0] in studies and link[1] in v2.DOMAINS["cohort"]
                and tuple(link) not in seen, "invalid amendment")
        seen.add(tuple(link))
    for values in doc["joint"].values():
        require(isinstance(values, list) and len(values) == 4 and
                all(type(x) is int and x in (0, 1) for x in values), "invalid joint")
    if "ids" in doc:
        ids = doc["ids"]
        require(isinstance(ids, list) and all(map(name, ids)) and ids == sorted(set(ids))
                and sources == set(map(str, range(len(ids)))), "identifier map")
    bases = doc.get("base", {})
    if "base" in doc or "support" in doc:
        require(doc["layout"] == "D" and bases and bases.keys() == doc.get("support", {}).keys()
                and not (bases.keys() & (sources | set(doc.get("ids", [])))), "base namespace")
    return {s: doc["ids"][int(s)] if "ids" in doc else s for s in sources}


def masks(base, rules, studies):
    """studies is ordered by stable name. Amendments and copies never have bits."""
    width = (len(studies) + 3) // 4
    result = []
    for j, field in enumerate(base):
        mask = sum(1 << i for i, key in enumerate(studies)
                   if rules[key][0] == base[0] and rules[key][j] == field)
        require(mask, "unsupported template field")
        result.append(f"{mask:0{width}x}")
    return result


def joint_witnesses(support):
    return reduce(and_, (int(m, 16) for m in support)).bit_count()


def unpack(message):
    doc = canonical(message)
    stable = envelope(doc)
    bases = doc.get("base", {})
    for base in bases.values():
        v2.validate_rule(base)
    rules, depth = v2.decode_rules({**bases, **doc["rules"]}, v2.validate_rule)
    studies = sorted(doc["terms"], key=stable.get)
    for key, base in bases.items():
        require(masks(base, rules, studies) == doc["support"][key], "incorrect support")
    for key, (parent, _) in doc["amends"].items():
        a, b = rules[key], rules[parent]
        require(a[0] == "return" and a[:2] == b[:2] and a[3] == b[3], "illegal amendment")
    expanded = {k: v for k, v in doc.items() if k not in ("base", "support")}
    expanded["rules"] = {s: rules[s] for s in doc["rules"]}
    return expanded, {s: depth[s] for s in doc["rules"]}


def base_ids(taken):
    i = -1
    while True:
        key = "@" if i == -1 else "@" + str(i)
        if key not in taken:
            yield key
        i += 1


def subsets(proposals, force):
    vals = sorted({wire(p): p for p in proposals}.values(), key=wire)
    if force:
        yield vals
        return
    require(len(vals) <= 12, "exact search supports at most twelve distinct candidates")
    for n in range(len(vals) + 1):
        yield from combinations(vals, n)


def route(rules, bases, fields=v2.FIELDS):
    # Source routes are independent of base use by their parents.
    nodes = v2.encode_cost_aware(rules, "differential", fields)
    # The legacy index prices parent IDs by character count. Recheck routes when
    # JSON escapes or multibyte names can change which earlier alias is cheapest.
    unusual = any(len(wire(s)) != len(s) + 2 for s in rules)
    previous = {}
    for s, rule in rules.items():
        if unusual:
            choices = [rule] + [v2.patch(k, r, rule, fields)
                                for k, r in previous.items() if r[0] == rule[0]]
            nodes[s] = min(choices, key=lambda x: len(wire(x)))
            previous[s] = rule
        choices = [nodes[s]] + [v2.patch(k, b, rule, fields)
                                for k, b in bases.items() if b[0] == rule[0]]
        nodes[s] = min(choices, key=lambda x: len(wire(x)))
    return nodes


def compress(case, proposals=(), *, compact=False, keep=None, force=False, cap=None):
    """Enumerate supplied flat base sets, preserving every retained source and amendment."""
    frozen = json.loads(v2.compress(case, layout="full", keep=keep, compact=compact))
    frozen.update(v="0.3", layout="D")
    stable = envelope(frozen)
    studies = sorted(frozen["terms"], key=stable.get)
    order = sorted(frozen["terms"]) + sorted(frozen["amends"])
    rules = {s: frozen["rules"][s] for s in order}
    supported = []
    for proposal in proposals:
        v2.validate_rule(proposal)
        try:
            masks(proposal, rules, studies)
        except ValueError:
            if force:
                raise
            continue
        supported.append(proposal)
    best = None
    for chosen in subsets(supported, force):
        bases = dict(zip(base_ids(set(stable) | set(stable.values())), chosen))
        trial = dict(frozen, rules=route(rules, bases))
        if bases:
            trial.update(base=bases, support={k: masks(b, rules, studies) for k, b in bases.items()})
        raw = wire(trial)
        require(wire(unpack(raw)[0]) == wire(frozen), "reconstruction mismatch")
        if best is None or len(raw) < len(best):
            best = raw
    require(cap is None or len(best) <= cap, "infeasible cap for retained records")
    return best


class Reader(v2.Reader):
    """Use stable source names and exclude all storage templates from authority."""
    def __init__(self, message):
        doc, _ = unpack(message)
        stable = envelope(doc)
        for group in ("terms", "rules"):
            doc[group] = {stable[k]: v for k, v in doc[group].items()}
        doc["amends"] = {stable[k]: [stable[p], scope] for k, (p, scope) in doc["amends"].items()}
        doc["copies"] = {stable[k]: stable[p] for k, p in doc["copies"].items()}
        doc.pop("ids", None)
        self.worlds = [doc]


def reader(message):
    header = json.loads(message)
    if not isinstance(header, dict):
        raise ValueError("invalid envelope")
    if header.get("v") == "0.2":
        return v2.Reader(message)
    if "documents" in header:
        from semantic_codec import Reader as SemanticReader
        return SemanticReader(message)
    return Reader(message)
