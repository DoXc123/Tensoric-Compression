"""Tensoric v0.2. Structured sources in, self-contained UTF-8 messages out."""
from collections import defaultdict
from hashlib import sha256
from itertools import product
import json

LAYOUTS = {"full": "F", "exact": "E", "differential": "D", "chain": "C", "shared": "S", "local": "L"}
FIELDS = ("event", "clock", "hours", "edge")
DOMAINS = {"clock": ("setback", "notice"), "edge": ("<=", "<"), "cohort": ("regular", "pilot")}
UNKNOWN = "unknown"


def wire(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def archive_id(case):
    return sha256(wire(case)).hexdigest()


def sources(case):
    spans = {}
    for group in ("studies", "amendments", "copies"):
        for key, row in case[group].items():
            if key in spans or not row["text"]:
                raise ValueError("each source needs a unique ID and a nonempty span")
            spans[key] = row["text"]
    return spans


def compact_case(case, keep=None):
    """Rename the sources that the artifact keeps to decimal indices.

    The returned list maps each index back to its stable source ID. Callers must
    charge the list to the artifact that uses the names.
    """
    studies = {k: row for k, row in case["studies"].items() if keep is None or k in keep}
    amendments = {k: row for k, row in case["amendments"].items() if row["amends"] in studies}
    copies = {k: row for k, row in case["copies"].items() if row["copies"] in studies}
    names = sorted({*studies, *amendments, *copies})
    index = {name: str(position) for position, name in enumerate(names)}
    return {**case,
            "studies": {index[k]: row for k, row in studies.items()},
            "amendments": {index[k]: {**row, "amends": index[row["amends"]]}
                           for k, row in amendments.items()},
            "copies": {index[k]: {**row, "copies": index[row["copies"]]}
                       for k, row in copies.items()}}, names


def perspectives(case):
    """IDs in overlapping views refer to the same whole-source spans."""
    groups = defaultdict(list)
    for key, row in case["studies"].items():
        rule = row["rule"]
        groups["term/" + row["term"]].append(key)
        groups["event/" + rule[0]].append(key)
        if rule[0] == "return":
            groups["clock/" + rule[1]].append(key)
        groups["cohort/*"].append(key)
    for key, row in case["amendments"].items():
        groups["cohort/" + row["cohort"]].append(key)
        groups["history/" + row["amends"]].append(key)
    for key, row in case["copies"].items():
        groups["history/" + row["copies"]].append(key)
    for name in groups:
        if name.startswith("history/"):
            groups[name].insert(0, name.split("/", 1)[1])
    return dict(groups)


def patch(parent, base, rule, fields=FIELDS):
    changes = {k: v for k, u, v in zip(fields, base, rule) if u != v}
    return [parent, changes] if changes else parent


def encode_rules(rules, layout, fields=FIELDS, cost_aware=False):
    """Parents always precede children. A reference never transfers source authority."""
    if layout not in LAYOUTS:
        raise ValueError("unknown layout")
    if layout == "full":
        return rules
    if layout in ("exact", "differential"):
        if cost_aware:
            return encode_cost_aware(rules, layout, fields)
        return encode_repeated_rules(rules, layout, fields)
    nodes = {}
    for key, rule in rules.items():
        parents = [p for p in nodes if rules[p][0] == rule[0]]
        if layout == "chain":
            parents = parents[-1:]
        elif layout == "shared":
            parents = parents[:1]
        elif layout == "local":
            parents = [p for p in parents if rules[p][:2] == rule[:2]][:1]
        options = [patch(p, rules[p], rule, fields) for p in parents]
        if not options:
            options.append(rule)
        # Each node includes the complete route and edits. Later nodes can use
        # any earlier decoded rule, so each local length minimum is independent.
        nodes[key] = min(options, key=lambda x: len(wire(x)))
    return nodes


def encode_repeated_rules(rules, layout, fields, prefer_literal=False):
    """Equal rules give equal edits, so only their shortest parent ID can win."""
    nodes = {}
    parents = defaultdict(dict)
    shortest = {}
    for position, (key, rule) in enumerate(rules.items()):
        event = rule[0]
        literal = wire(rule)
        candidates = parents[event]
        existing = candidates.get(literal)
        if layout == "exact":
            nodes[key] = existing[2] if existing else rule
        elif existing and existing[0] == shortest[event]:
            # An alias this short beats any patch. Ties favor the earlier parent.
            use_ref = existing[0] < len(literal) or (not prefer_literal and existing[0] == len(literal))
            nodes[key] = existing[2] if use_ref else rule
        else:
            best = (len(literal), -1 if prefer_literal else position)
            nodes[key] = rule
            for _, index, parent in candidates.values():
                option = patch(parent, rules[parent], rule, fields)
                cost = (len(wire(option)), index)
                if cost < best:
                    best, nodes[key] = cost, option
        length = len(wire(key))
        if not existing or length < existing[0]:
            candidates[literal] = (length, position, key)
            shortest[event] = min(length, shortest.get(event, length))
    return nodes


def encode_cost_aware(rules, layout, fields):
    """Choose the shortest serialized option. Ties keep the literal or earlier parent.

    For differential encoding, an index per event records the shortest parent for
    every pattern of matching fields. A candidate found there can never be worse
    than a longer parent with the same matches, because its edits are a subset.
    """
    nodes = {}
    if layout == "exact":
        shortest = {}
        for key, rule in rules.items():
            literal = wire(rule)
            parent = shortest.get(literal)
            if parent is not None and len(wire(parent)) < len(literal):
                nodes[key] = parent
            else:
                nodes[key] = rule
            if parent is None or len(key) < len(parent):
                shortest[literal] = key
        return nodes
    # Avoid an exponential pattern index for wide rules. Compare one shortest
    # parent per distinct prior literal, keeping the cost-aware tie convention.
    if len(fields) > 8:
        return encode_repeated_rules(rules, layout, fields, prefer_literal=True)
    index = defaultdict(dict)
    for position, (key, rule) in enumerate(rules.items()):
        event, literal = rule[0], wire(rule)
        changeable = range(1, len(rule))
        masks = range(1 << len(changeable))
        best = (len(literal), -1, rule)
        for mask in masks:
            pattern = tuple(rule[i] if not (mask >> (i - 1)) & 1 else None for i in changeable)
            candidate = index[event].get(pattern)
            if candidate is None:
                continue
            _, parent_position, parent, parent_rule = candidate
            option = patch(parent, parent_rule, rule, fields)
            cost = (len(wire(option)), parent_position)
            if cost < best[:2]:
                best = cost[0], cost[1], option
        nodes[key] = best[2]
        for mask in masks:
            pattern = tuple(rule[i] if not (mask >> (i - 1)) & 1 else None for i in changeable)
            slot = index[event].get(pattern)
            if slot is None or (len(key), position) < (len(slot[2]), slot[1]):
                index[event][pattern] = (len(key), position, key, rule)
    return nodes


def validate_rule(rule, coded=False):
    if rule == ["goal"]:
        return
    if (not isinstance(rule, list) or len(rule) != 4 or rule[0] != "return"
            or type(rule[2]) is not int or rule[2] <= 0):
        raise ValueError("invalid rule")
    for field, value in (("clock", rule[1]), ("edge", rule[3])):
        if coded:
            if type(value) is not int or value not in (0, 1):
                raise ValueError("invalid relative class")
        elif value not in DOMAINS[field]:
            raise ValueError("invalid " + field)


def compress(case, layout="differential", keep=None, cost_aware=False, compact=False):
    if layout not in LAYOUTS:
        raise ValueError("unknown layout")
    sources(case)  # Validate all source IDs before any budget exclusions.
    provenance = archive_id(case)
    names = None
    if compact:
        case, names = compact_case(case, keep)
        keep = None
    studies = {k: row for k, row in sorted(case["studies"].items()) if keep is None or k in keep}
    rules = {k: row["rule"] for k, row in studies.items()}
    for rule in rules.values():
        validate_rule(rule)
    amendments, copies = {}, {}
    covered = set()
    for key, row in sorted(case["amendments"].items()):
        parent, scope = row["amends"], row["cohort"]
        if (parent not in case["studies"] or case["studies"][parent]["rule"][0] != "return"
                or scope not in DOMAINS["cohort"] or (parent, scope) in covered
                or type(row["hours"]) is not int or row["hours"] <= 0):
            raise ValueError("invalid or conflicting amendment")
        if parent in studies:
            covered.add((parent, scope))
            amendments[key] = [parent, scope]
            rules[key] = [*rules[parent][:2], row["hours"], rules[parent][3]]
    for key, row in case["copies"].items():
        if row["copies"] not in case["studies"]:
            raise ValueError("unknown original")
        if row["copies"] in studies:
            copies[key] = row["copies"]
    # Preserve the joint map, indexed by the two input bits. Never pool marginals.
    joint = {}
    for name, rows in case["archives"].items():
        if (sorted([a, b] for a, b, y in rows) != [[0, 0], [0, 1], [1, 0], [1, 1]]
                or any(y not in (0, 1) for a, b, y in rows)):
            raise ValueError("one binary outcome per input pair required")
        joint[name] = [y for a, b, y in sorted(rows)]
    message = {"v": "0.2", "layout": LAYOUTS[layout], "sources": provenance,
               "terms": {k: row["term"] for k, row in studies.items()},
               "rules": encode_rules(rules, layout, cost_aware=cost_aware),
               "amends": amendments, "copies": copies, "joint": joint}
    if names is not None:
        message["ids"] = names
    return wire(message)


def decode_rules(nodes, validate, fields=FIELDS):
    """Resolve acyclic routes independently of JSON key order."""
    rules, depth, active = {}, {}, set()

    def resolve(key):
        if key in rules:
            return rules[key]
        if key in active or key not in nodes:
            raise ValueError("cyclic or missing parent")
        active.add(key)
        node = nodes[key]
        if isinstance(node, str) or (isinstance(node, list) and len(node) == 2):
            parent, edits = (node, {}) if isinstance(node, str) else node
            if not isinstance(parent, str) or not isinstance(edits, dict):
                raise ValueError("invalid patch")
            rule = resolve(parent).copy()
            if edits and edits.keys() - set(fields[1:len(rule)]):
                raise ValueError("invalid edits")
            for field, value in edits.items():
                rule[fields.index(field)] = value
            depth[key] = depth[parent] + 1
        else:
            rule = node
            depth[key] = 0
        validate(rule)
        rules[key] = rule
        active.remove(key)
        return rule

    for key in nodes:
        resolve(key)
    return rules, depth


def unpack(message):
    """Validate the v0.2 envelope and reconstruct its rules."""
    doc = json.loads(message)
    if doc["v"] != "0.2" or doc["layout"] not in LAYOUTS.values():
        raise ValueError("unsupported format")
    ids = set(doc["terms"])
    if (ids & doc["amends"].keys() or set(doc["rules"]) != ids | doc["amends"].keys()
            or any(parent not in ids for parent in doc["copies"].values())):
        raise ValueError("invalid source reference")
    mapping = doc.get("ids")
    if mapping is not None:
        valid = {str(i) for i in range(len(mapping))} if isinstance(mapping, list) else set()
        if (not isinstance(mapping, list) or not all(isinstance(name, str) and name for name in mapping)
                or len(set(mapping)) != len(mapping) or not set(doc["rules"]) <= valid
                or any(parent not in valid for parent, _ in doc["amends"].values())
                or any(parent not in valid for parent in doc["copies"].values())):
            raise ValueError("invalid identifier map")
    coded = "anchors" in doc
    seen = set()
    for parent, scope in doc["amends"].values():
        if (parent not in ids or scope not in ((0, 1) if coded else DOMAINS["cohort"])
                or (parent, scope) in seen):
            raise ValueError("invalid or conflicting amendment")
        seen.add((parent, scope))
    rules, depth = decode_rules(doc["rules"], lambda rule: validate_rule(rule, coded))
    return {**doc, "rules": rules}, depth


def evidence(doc):
    """Normalized single-field anchors. Copied and inherited fields have no vote."""
    values = {}
    for key in sorted(doc["terms"]):
        rule = doc["rules"][key]
        if rule[0] == "return":
            values[key, "clock"] = rule[1]
            values[key, "edge"] = rule[3]
    for key, (_, scope) in sorted(doc["amends"].items()):
        values[key, "cohort"] = scope
    return values


def relative(message):
    """Replace absolute meanings with equality classes numbered by first use."""
    doc, _ = unpack(message)
    labels = {field: {} for field in DOMAINS}
    for (_, field), value in evidence(doc).items():
        labels[field].setdefault(value, len(labels[field]))
    for rule in doc["rules"].values():
        if rule[0] == "return":
            rule[1] = labels["clock"][rule[1]]
            rule[3] = labels["edge"][rule[3]]
    for link in doc["amends"].values():
        link[1] = labels["cohort"][link[1]]
    layout = next(k for k, tag in LAYOUTS.items() if tag == doc["layout"])
    doc["rules"] = encode_rules(doc["rules"], layout)
    return wire({**doc, "anchors": []})


def ground(message, anchors):
    return wire({**json.loads(message), "anchors": list(anchors)})


def meanings(message):
    doc, _ = unpack(message)
    if "anchors" not in doc:
        return [doc]
    possible = []
    for flips in product((0, 1), repeat=len(DOMAINS)):
        choices = {k: v[::-1] if flip else v for (k, v), flip in zip(DOMAINS.items(), flips)}
        rules = {k: (r if r[0] == "goal" else
                     [r[0], choices["clock"][r[1]], r[2], choices["edge"][r[3]]])
                 for k, r in doc["rules"].items()}
        links = {k: [p, choices["cohort"][s]] for k, (p, s) in doc["amends"].items()}
        world = {**doc, "rules": rules, "amends": links}
        values = evidence(world)
        if all((k, field) in values and values[k, field] == v for k, field, v in doc["anchors"]):
            possible.append(world)
    if not possible:
        raise ValueError("inconsistent anchors")
    return possible


def definition(doc, key, cohort):
    if key not in doc["terms"]:
        return None
    ids = [key]
    for ref, link in doc["amends"].items():
        if link == [key, cohort]:
            ids.append(ref)
    return [doc["terms"][key], doc["rules"][ids[-1]], ids]


def evaluate(rule, episode):
    hour, notice, goal = (episode[k] for k in ("hour", "notice", "goal"))
    if rule[0] == "goal":
        return UNKNOWN if goal is None else ("yes" if goal else "no")
    if hour is None:
        return UNKNOWN
    _, clock, limit, edge = rule
    # In integer hours, strict endpoints move the last qualifying hour back by one.
    last = limit - (edge == "<")
    if clock == "notice":
        if notice is None:
            return "yes" if hour <= last else UNKNOWN
        hour -= notice
    return "yes" if hour <= last else "no"


def relation(left, right):
    """Proof from predicates on a common cohort and complete observations."""
    if left == right:
        return "equivalent"
    if left[0] != right[0]:
        return "distinct"
    if left[1] != right[1]:
        return "unresolved"
    a, b = (r[2] - (r[3] == "<") for r in (left, right))
    if a == b:
        return "equivalent"
    return "left_implies_right" if a < b else "right_implies_left"


def witness(left, right, probes):
    for episode in probes:
        a, b = evaluate(left, episode), evaluate(right, episode)
        if a != b and UNKNOWN not in (a, b):
            return {"episode": episode, "left": a, "right": b}
    return None


class Reader:
    """Closed reader. A missing study is distinct from an unknown observation."""
    def __init__(self, message):
        self.worlds = meanings(message)

    def answer(self, question):
        kind = question["type"]
        if kind in ("episode", "definition", "relation") and question["cohort"] not in DOMAINS["cohort"]:
            raise ValueError("invalid cohort")
        if kind == "episode":
            hour, notice, goal = (question[k] for k in ("hour", "notice", "goal"))
            if (any(t is not None and (type(t) is not int or t < 0) for t in (hour, notice))
                    or (hour is not None and notice is not None and notice > hour)
                    or (goal is not None and type(goal) is not bool)):
                raise ValueError("invalid episode")
        if kind == "joint" and any(question[k] not in (0, 1) for k in ("feedback", "change")):
            raise ValueError("invalid joint input")

        def read(doc):
            if kind == "joint":
                return doc["joint"][question["archive"]][2 * question["feedback"] + question["change"]]
            if kind == "copy":
                return doc["copies"].get(question["id"])
            left = definition(doc, question["id"], question["cohort"])
            if left is None or kind == "definition":
                return left
            if kind == "episode":
                return evaluate(left[1], question)
            if kind == "relation":
                right = definition(doc, question["other"], question["cohort"])
                return relation(left[1], right[1]) if right else None
            raise ValueError("unknown question type")

        results = [read(doc) for doc in self.worlds]
        return results[0] if all(r == results[0] for r in results) else UNKNOWN
