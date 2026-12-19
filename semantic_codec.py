"""Finite v0.3 prose subset with scoped deadline maps and ordered joint factors."""
from collections import defaultdict
from copy import deepcopy

from base_codec import base_ids, envelope, name, require, subsets
from claim_index import ClaimIndex
from compressor import archive_id, wire
from meter import canonical
import factors
import transport

SECTIONS = {"documents", "roots", "claims", "evidence", "unresolved", "conflicts", "maps", "factors"}
DEADLINE = "last qualifying return hour after setback"


def atom(value):
    return type(value) in (bool, int) or name(value)


def ordered(values, valid):
    return (isinstance(values, list) and all(valid(v) for v in values)
            and list(map(wire, values)) == sorted(set(map(wire, values))))


def scope_ok(scope):
    return isinstance(scope, dict) and all(name(k) and v and ordered(v, atom) for k, v in scope.items())


def overlap(left, right):
    common = {**left, **right}
    for key in left.keys() & right.keys():
        allowed = set(map(wire, right[key]))
        common[key] = [v for v in left[key] if wire(v) in allowed]
        if not common[key]:
            return None
    return common


def body_ok(body):
    return (isinstance(body, dict) and body.keys() == {"key", "scope", "value"}
            and name(body["key"]) and scope_ok(body["scope"])
            and (body["value"] is None or atom(body["value"]))
            and (body["key"] != DEADLINE or body["value"] is None
                 or (type(body["value"]) is int and body["value"] >= 0)))


def expand(binding, bases):
    if isinstance(binding, dict):
        return binding
    if isinstance(binding, str):
        require(binding in bases, "missing base")
        return bases[binding]
    require(isinstance(binding, list) and len(binding) == 2 and name(binding[0])
            and binding[0] in bases and isinstance(binding[1], dict) and binding[1]
            and binding[1].keys() <= {"key", "scope", "value"}, "invalid binding")
    return {**bases[binding[0]], **binding[1]}


def support(body, claims, roots):
    # A replaced parent cannot support its old proposition over the entire scope.
    replaced = {c["replaces"] for c in claims.values() if "replaces" in c}
    matches = sorted((k for k, c in claims.items()
                      if k not in replaced and wire(c["body"]) == wire(body)), key=wire)
    origins = {roots.get(claims[k]["source"], claims[k]["source"]) for k in matches}
    if len(origins) >= 2 and body["value"] is not None:
        return {"claims": matches}
    return None


def validate_replacements(claims):
    children = defaultdict(list)
    for cid, c in claims.items():
        if "replaces" not in c:
            continue
        parent = c["replaces"]
        require(name(parent) and parent in claims, "unknown replacement parent")
        p = claims[parent]
        scope, broad = c["body"]["scope"], p["body"]["scope"]
        require(c["source"] == p["source"] and c["body"]["key"] == p["body"]["key"]
                and wire(scope) != wire(broad) and wire(overlap(scope, broad)) == wire(scope),
                "replacement must narrow the same source and predicate")
        for other in children[parent]:
            require(overlap(scope, other) is None, "competing replacements")
        children[parent].append(scope)
    # Strictly decreasing domains rule out cycles.


def validate_relations(doc, claims):
    """Only explicit directional maps with independently recomputable images."""
    for group in ("maps", "factors"):
        if group not in doc:
            continue
        links = doc[group]
        require(links and isinstance(links, dict) and all(map(name, links)), group)
        for link in links.values():
            fields = {"from", "to", "kind", "image"} if group == "maps" else {"args", "rows"}
            require(isinstance(link, dict) and link.keys() == fields | {"proof", "scope"}
                    and scope_ok(link["scope"]) and link["proof"]
                    and ordered(link["proof"], lambda x: name(x) and x in claims), "bad link")
            args = [link["from"], link["to"]] if group == "maps" else link["args"]
            require(isinstance(args, list) and len(args) >= 2 and all(map(name, args))
                    and len(set(args)) == len(args) and set(args) <= set(link["proof"]), "link proof")
            scope = link["scope"]
            for cid in args:
                require(wire(overlap(scope, claims[cid]["body"]["scope"])) == wire(scope),
                        "link outside scope")
            for c in claims.values():
                if c.get("replaces") in args:
                    require(overlap(c["body"]["scope"], scope) is None, "link crosses replacement")
            for issue in doc.get("unresolved", []):
                if set(issue["claims"]).intersection(args):
                    require(overlap(issue["scope"], scope) is None, "link crosses unresolved scope")
            if group == "maps":
                kind, image, _ = transport.compare(*(claims[k]["body"] for k in args))
                require(link["kind"] == kind and wire(image) == wire(link["image"]),
                        "unsupported transport")
            else:
                require(link["rows"] and ordered(link["rows"], lambda row: isinstance(row, list)
                        and len(row) == len(args) and all(map(atom, row))), "invalid joint rows")


def validate_links(doc, claims):
    for group in ("conflicts", "unresolved"):
        if group in doc:
            require(doc[group] and ordered(doc[group], lambda x: isinstance(x, dict)), group)
    for entry in doc.get("conflicts", []):
        require(entry.keys() == {"left", "right", "scope"} and
                all(name(entry[k]) and entry[k] in claims for k in ("left", "right")), "conflict IDs")
        a, b = (claims[entry[k]]["body"] for k in ("left", "right"))
        require(a["key"] == b["key"] and a["value"] is not None and b["value"] is not None
                and wire(a["value"]) != wire(b["value"]) and scope_ok(entry["scope"])
                and wire(overlap(a["scope"], b["scope"])) == wire(entry["scope"]), "invalid conflict")
        for c in claims.values():
            if c.get("replaces") in (entry["left"], entry["right"]):
                require(overlap(c["body"]["scope"], entry["scope"]) is None,
                        "split conflict at replacement boundary")
    for entry in doc.get("unresolved", []):
        require(entry.keys() == {"claims", "scope", "reason", "alternatives"}
                and name(entry["reason"]) and scope_ok(entry["scope"]) and entry["claims"]
                and ordered(entry["claims"], lambda k: name(k) and k in claims)
                and ordered(entry["alternatives"], body_ok), "invalid unresolved record")
        for key in entry["claims"]:
            body = claims[key]["body"]
            require(wire(overlap(body["scope"], entry["scope"])) == wire(entry["scope"])
                    and all(b["key"] == body["key"] for b in entry["alternatives"]),
                    "unresolved scope or predicate")


def unpack(message, snapshot=None):
    doc = canonical(message)
    envelope(doc, SECTIONS)
    require(doc["layout"] == "D" and "ids" not in doc and not doc["terms"] and not doc["joint"]
            and {"documents", "claims", "evidence"} <= doc.keys(), "expected prose subset")
    docs, claims, spans = (doc[k] for k in ("documents", "claims", "evidence"))
    require(docs and ordered(docs, name) and isinstance(claims, dict) and claims
            and all(map(name, claims)) and isinstance(spans, dict)
            and claims.keys() == spans.keys(), "invalid documents, claims or evidence")
    roots, bases = doc.get("roots", {}), doc.get("base", {})
    require(isinstance(roots, dict) and roots.keys() <= set(docs)
            and all(name(p) and p in docs and p not in roots for p in roots.values()),
            "invalid lineage")
    require(not bases.keys() & set(docs) and all(map(body_ok, bases.values())), "base type or ID")
    if snapshot is not None:
        require(archive_id(snapshot) == doc["sources"] and set(docs) <= snapshot["documents"].keys(),
                "archive mismatch")
    expanded = {}
    for cid, claim in claims.items():
        require(isinstance(claim, dict) and {"source", "frame", "local", "body"} <= claim.keys()
                <= {"source", "frame", "local", "body", "exception", "replaces"}
                and claim["source"] in docs and name(claim["frame"]) and name(claim["local"])
                and claim.get("exception", True) is True, "invalid claim " + cid)
        body = expand(claim["body"], bases)
        require(body_ok(body), "invalid body " + cid)
        if body["key"].startswith(transport.PREFIX):
            transport.unpack(body)
        expanded[cid] = dict(claim, body=deepcopy(body))
        require(ordered(spans[cid], lambda s: isinstance(s, list) and len(s) == 3 and s[0] in docs
                        and type(s[1]) is type(s[2]) is int and 0 <= s[1] < s[2])
                and any(s[0] == claim["source"] for s in spans[cid]), "missing evidence " + cid)
        if snapshot is not None:
            for src, start, end in spans[cid]:
                raw = snapshot["documents"][src].encode()
                require(end <= len(raw), "span out of bounds")
                raw[start:end].decode("utf-8")
    validate_replacements(expanded)
    validate_links(doc, expanded)
    validate_relations(doc, expanded)
    for bid, body in bases.items():
        expected = support(body, expanded, roots)
        require(expected and doc["support"][bid] == expected, "incorrect support " + bid)
    return {**{k: v for k, v in doc.items() if k not in ("base", "support")}, "claims": expanded}


def binding(body, bases):
    choices = [body]
    for key, base in bases.items():
        edits = {k: v for k, v in body.items() if wire(base[k]) != wire(v)}
        choices.append([key, edits] if edits else key)
    return min(choices, key=lambda x: len(wire(x)))


def verify(message, frozen, snapshot=None):
    decoded = unpack(message, snapshot)
    for cid, claim in frozen["claims"].items():
        if claim.get("exception"):
            require(wire(decoded["claims"].get(cid)) == wire(claim)
                    and wire(decoded["evidence"].get(cid)) == wire(frozen["evidence"][cid]),
                    "protected exception mismatch " + cid)
    require(wire(decoded) == wire(frozen), "reconstruction mismatch")


def compress(snapshot, records, proposals=(), *, force=False, cap=None):
    """Price complete alternatives against a literal target frozen before optimization."""
    require(records.keys() <= SECTIONS, "supply literal record sections only")
    target = dict(v="0.3", layout="D", sources=archive_id(snapshot), terms={}, rules={},
                  amends={}, copies={}, joint={}, **records)
    frozen = unpack(wire(target), snapshot)
    claims = frozen["claims"]
    proposals = list(proposals)
    supported = {}
    for body in proposals:
        require(body_ok(body), "invalid proposal")
        proof = support(body, claims, frozen.get("roots", {}))
        if proof:
            supported[wire(body)] = proof
        elif force:
            raise ValueError("insufficient support")
    best = None
    for chosen in subsets([b for b in proposals if wire(b) in supported], force):
        bases = dict(zip(base_ids(set(frozen["documents"])), chosen))
        trial = dict(frozen)
        if bases:
            trial.update(base=bases, support={k: supported[wire(b)] for k, b in bases.items()})
            trial["claims"] = {cid: dict(c, body=binding(c["body"], bases)) for cid, c in claims.items()}
        raw = wire(trial)
        verify(raw, frozen, snapshot)
        if best is None or len(raw) < len(best):
            best = raw
    require(cap is None or len(best) <= cap, "infeasible cap for retained records")
    return best


class Reader:
    """Lookup at one fully specified cell, optionally across all retained sources."""
    def __init__(self, message):
        self.doc = unpack(message)
        self.index = ClaimIndex(self.doc)

    def _links(self, group, ids, cell):
        require(isinstance(cell, dict) and all(name(k) and atom(v) for k, v in cell.items())
                and ids and all(name(k) and k in self.doc.get(group, {}) for k in ids), "invalid query")
        links = [self.doc[group][key] for key in ids]
        proof = sorted({cid for link in links for cid in link["proof"]})
        answer = dict(status="unknown", value=None, scope=cell, claims=proof,
                      evidence={cid: self.doc["evidence"][cid] for cid in proof})
        for link in links:
            for key, allowed in link["scope"].items():
                if key not in cell:
                    return [], answer
                if wire(cell[key]) not in set(map(wire, allowed)):
                    return [], dict(answer, status="out_of_scope")
        return links, answer

    def translate(self, path, value, cell):
        """Transport a boolean success flag, never a numeric deadline."""
        require(type(value) is bool, "expected a boolean")
        edges, answer = self._links("maps", path, cell)
        if not edges:
            return answer
        require(all(a["to"] == b["from"] for a, b in zip(edges, edges[1:])), "broken path")
        possible, partial = transport.follow([e["image"] for e in edges], value)
        answer.update(maps=path, alternatives=possible, undefined=partial)
        if not partial and len(possible) == 1:
            answer.update(status="answered", value=possible[0])
        return answer

    def project(self, relations, target, given, cell, *, limit=10000):
        links, answer = self._links("factors", relations, cell)
        if not links:
            return answer
        args = {cid for f in links for cid in f["args"]}
        require(target in args and given.keys() <= args and all(map(atom, given.values())),
                "unknown variable or invalid observation")
        inputs = dict(given)
        for cid in args:
            value = self.doc["claims"][cid]["body"]["value"]
            if value is not None:
                if cid in inputs and wire(value) != wire(inputs[cid]):
                    return dict(answer, status="conflict")
                inputs[cid] = value
        status, values = factors.project(links, target, inputs, limit)
        return dict(answer, factors=relations, status=status, alternatives=values,
                    value=values[0] if status == "answered" else None)

    def lookup(self, key, cell, source=None, *, hour=None):
        require(name(key) and (source is None or name(source)) and isinstance(cell, dict)
                and all(name(k) and atom(v) for k, v in cell.items()), "invalid query")
        if hour is not None:
            require(type(hour) is int and hour >= 0 and
                    (key == DEADLINE or key.startswith(transport.PREFIX)), "unsupported evaluation")
        result = dict(status="missing", value=None, scope=cell, claims=[], evidence={}, sources=[])
        if source is not None and source not in self.doc["documents"]:
            return result
        claims = self.doc["claims"]
        views = [("predicate", key)]
        if source is not None:
            views.append(("source", source))
        local = self.index.select(*views)
        if not local:
            return result

        def applies(scope):
            return all(wire(cell[k]) in set(map(wire, vs)) for k, vs in scope.items())

        dimensions = {d for cid in local for d in claims[cid]["body"]["scope"]}
        relevant = [entry for entry in self.doc.get("unresolved", [])
                    if set(entry["claims"]).intersection(local)]
        for entry in relevant:
            dimensions.update(entry["scope"])
        if dimensions - cell.keys():
            return dict(result, status="unknown", missing_conditions=sorted(dimensions - cell.keys()))
        applicable = [cid for cid in local if applies(claims[cid]["body"]["scope"])]
        if not applicable:
            return dict(result, status="out_of_scope")
        replaced = {claims[k].get("replaces") for k in applicable}
        effective = [k for k in applicable if k not in replaced]
        values = [claims[k]["body"]["value"] for k in effective]
        if hour is not None:
            if key.startswith(transport.PREFIX):
                fields, _ = transport.unpack(claims[effective[0]]["body"])
                require(fields[2] == "hours", "hour query on another unit")
                values = [transport.unpack(claims[k]["body"])[1] for k in effective]
            values = [hour <= v if v is not None else None for v in values]
        known = {wire(v): v for v in values if v is not None}
        gaps = [e for e in relevant if applies(e["scope"]) and set(e["claims"]).intersection(effective)]
        proof = sorted(set(applicable).union(*(e["claims"] for e in gaps)))
        result.update(claims=proof, effective=effective, sources=sorted({claims[k]["source"] for k in proof}),
                      evidence={k: self.doc["evidence"][k] for k in proof})
        if len(known) > 1:
            return dict(result, status="conflict", alternatives=list(known.values()))
        if None in values or gaps:
            return dict(result, status="unknown", unresolved=gaps)
        return dict(result, status="answered", value=values[0])
