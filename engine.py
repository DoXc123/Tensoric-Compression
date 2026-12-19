"""Tensoric engine v0.5: a writer's proposals in, checked base + deltas out, for any flat records.

The writer (an LLM or a recorded answer) names shared behaviour, the calls that show it and how each member is
reached. It never supplies a result: code copies stored facts and a `witness` function observes behaviour.

  accept(records, proposals, witness) -> knowledge, journal     observe, search for counterexamples, check chains
  compress(snapshot, records, knowledge)  -> bytes, receipt      results once in the base, departures per member
  Reader(bytes)                                                  closed answers, with explicit expansion
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
from textwrap import dedent

from compressor import wire
import factors
import frames
from frames import carry
from meter import canonical, measure
import transport

MEMBERS = {"v", "layout", "sources", "claims", "evidence"}
OPTIONAL = {"base", "maps", "joint", "unresolved", "copies"}
EMPTY = ["", False, "", [], {}]   # a member that follows its base everywhere
ROUTES = 12                      # base candidates priced per record
TRIES, KEEP = 20, 4              # boundary inputs tried per frame, and how many separating ones are kept
CHAINS = 500                     # chains of agreeing links that are closed and checked
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.]*\w)")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(snapshot):
    """Bind an artifact to its sources: {source name: bytes}."""
    return sha256(wire({k: sha256(v).hexdigest() for k, v in snapshot.items()})).hexdigest()


def check_records(records, snapshot=None):
    """records: {"source:local": {"fields": {name: atom}, "span": [start, end]}}."""
    for key, row in records.items():
        source, _, local = key.partition(":")
        require(source and local, f"{key!r}: use source:local")
        require(row.keys() == {"fields", "span"}, f"{key}: fields and span")
        require(all(isinstance(f, str) and f and type(v) in (str, int, bool) for f, v in row["fields"].items()),
                f"{key}: fields hold strings, integers or booleans")
        start, end = row["span"]
        require(type(start) is int and type(end) is int and 0 <= start < end, f"{key}: span")
        if snapshot is not None:
            require(source in snapshot and end <= len(snapshot[source]), f"{key}: span outside its source")


# ------------------------------------------------------------------ 1 · check the writer's proposals

def verdict(left, right):
    """Compare observed outcomes cell by cell. Agreement on tested inputs is never proof of equivalence."""
    same, diff, undefined = [], [], 0
    for (args, a), (_, b) in zip(left, right):
        if "?" in (a[0], b[0]) or (a[0] == b[0] == "e"):
            undefined += 1           # not runnable, or both reject the input: says nothing about meaning
        elif a == b:
            same.append([args, a])
        else:
            diff.append([args, a, b])
    status = ("partial" if same and diff else "agrees" if same else "differs" if diff else "untested")
    return status, same, diff, undefined


def accept(records, proposals, witness=None):
    """Turn proposals into knowledge. Every dropped or changed proposal is journaled, none is repaired silently.

    proposals: [{"groups": [{"meaning", "calls": [args], "members": [{"f", "form", "d", "x", "call"}]}],
                 "joints": [{"f", "form", "a": [literal], "b": [literal], "why"}],
                 "links": [{"kind": "same"|"different", "left", "right", "form", "why", "calls": [args]}]}]
    witness:   [(record ID, args)] -> [outcome], outcome = ["v", text] | ["e", name] | ["?", reason]
    """
    journal, seen = [], {}
    clean = json.loads(json.dumps(proposals, ensure_ascii=False).encode("utf-8", "replace"))
    if clean != proposals:
        journal.append(dict(changed="text", why="lone surrogates replaced", item=None))
        proposals = clean

    def run(asked):
        fresh = [k for k in dict.fromkeys(asked) if k[1] is not None and k[0] in records and k not in seen]
        if fresh and witness:
            got = witness(fresh)
            require(len(got) == len(fresh), "witness returned the wrong number of outcomes")
            seen.update(zip(fresh, got))

    def out(f, args):
        """An observed outcome, or None. Both 'not runnable' and 'the map is undefined here' are unknown."""
        got = seen.get((f, args))
        return None if got is None or got[0] == "?" else got

    groups = [screen(records, g, journal) for p in proposals for g in p["groups"]]
    groups = [g for g in groups if g]
    links = pairs(records, [x for p in proposals for x in p["links"]], journal)
    joints = {}
    for j in (j for p in proposals for j in p.get("joints", ())):
        if joints.setdefault(wire([j[k] for k in ("f", "form", "a", "b")]), j) is not j:
            journal.append(dict(dropped="joint", why="proposed more than once", item=j))
    joints = list(joints.values())
    for g in groups:
        g["tries"] = search(g["calls"])
        # An example written for a member that takes the frame's own arguments may separate the others too.
        g["pool"] = [m["call"] for m in g["members"].values() if m["call"] and not m["form"]]
    for x in links:
        x["tries"] = search(x["calls"])
    run([(f, carry(m["form"], a)) for g in groups for f, m in g["members"].items()
         for a in [*g["calls"], *g["tries"], *g["pool"]]]
        + [(f, m["call"]) for g in groups for f, m in g["members"].items() if m["call"]]
        + [k for x in links for a in [*x["calls"], *x["tries"]]
           for k in ((x["left"], a), (x["right"], carry(x["form"], a)))]
        + [(j["f"], carry(j["form"], f"{a}, {b}")) for j in joints for a in j["a"] for b in j["b"]])

    knowledge = dict(groups={}, links=[], joints=[], unresolved=[])
    for g in groups:
        observe(g, out, seen, journal)
        key = f"g{len(knowledge['groups']) + 1}"
        knowledge["groups"][key] = {k: g[k] for k in ("meaning", "calls", "searched", "members")}
        text, members = g["meaning"], g["members"]
        # The failure found in the live runs: a member inherits prose that states another member's value.
        for number in sorted(set(NUMBER.findall(text))):
            bare = [f for f in members
                    if number not in NUMBER.findall(" ".join(map(str, records[f]["fields"].values())))]
            if bare:
                knowledge["unresolved"].append(dict(claims=sorted(bare), group=key,
                                                    reason=f"shared text says {number}, these records do not"))
    for x in links:
        knowledge["links"].append(settle(x, out, journal))
    knowledge["links"].sort(key=wire)
    for j in joints:
        made, why = table(records, j, out)
        if made:
            knowledge["joints"].append(made)
        else:
            journal.append(dict(dropped="joint", why=why, item=j))
    knowledge["joints"].sort(key=wire)
    knowledge["unresolved"] += chains(knowledge["links"], run, out)
    return knowledge, journal


def search(calls):
    """Boundary inputs near the first two calls, taken in turn."""
    rows = [frames.variants(a) for a in calls[:2]]
    mixed = [r[i] for i in range(max(map(len, rows), default=0)) for r in rows if i < len(r)]
    return [a for a in dict.fromkeys(mixed) if a not in calls][:TRIES]


def screen(records, g, journal):
    members = {}
    for m in g["members"]:
        if m["f"] not in records:
            journal.append(dict(dropped="member", why="unknown record", item=m))
        elif m["f"] in members:
            journal.append(dict(dropped="member", why="listed twice in one group", item=m))
        elif not frames.usable(m["form"]):
            # Its prose may still hold, but nothing can be observed through a form that is not one.
            journal.append(dict(flagged="member", why="unusable form", item=m))
            members[m["f"]] = dict(d=m["d"], x=bool(m["x"]), form=None, call=m["call"])
        else:
            members[m["f"]] = dict(d=m["d"], x=bool(m["x"]), form=m["form"], call=m["call"])
    meaning = g["meaning"].strip()
    if not members:
        return None
    if not meaning or len(members) == 1 and not any(m["d"] or m["x"] for m in members.values()):
        journal.append(dict(dropped="group", why="one member and no difference" if meaning else "no shared meaning", item=g))
        return None
    calls = [a for a in dict.fromkeys(g["calls"]) if frames.literals(a) is not None]
    if len(calls) < len(g["calls"]):
        journal.append(dict(flagged="group", why="repeated or non-literal shared calls", item=g["calls"]))
    return dict(meaning=meaning, calls=calls, members=dict(sorted(members.items())))


def observe(g, out, seen, journal):
    """Fill the member x call table, then add inputs that separate members in a way no written call does."""
    members = g["members"]
    forms = {f: m["form"] for f, m in members.items()}
    row = lambda a: [None if form is None else out(f, carry(form, a)) for f, form in forms.items()]
    values = lambda r: sum(o is not None and o[0] == "v" for o in r)
    kept = {a: r for a in g["calls"] if values(r := row(a))}
    for a in g["calls"]:
        if a not in kept:
            journal.append(dict(dropped="call", why="no member returned a value", item=a))
    patterns, extra, searched = {frames.pattern(r) for r in kept.values()}, 0, 0
    for a in dict.fromkeys([*g["pool"], *g["tries"]]):
        r = row(a)
        if a in kept or values(r) < 2:
            continue
        searched += 1
        if extra < KEEP and frames.pattern(r) not in patterns:
            patterns.add(frames.pattern(r))
            kept[a], extra = r, extra + 1
    g["calls"], g["searched"] = list(kept), searched
    shared = frames.shared(zip(*kept.values()))
    for i, (f, m) in enumerate(members.items()):
        call, m["cells"] = m.pop("call"), [r[i] for r in kept.values()]
        m["example"] = []
        if call and not (m["form"] == "" and call in kept):
            if found := out(f, call):
                m["example"] = [call, found]
            else:
                journal.append(dict(dropped="example", why=seen.get((f, call), ["?", "no witness"])[1], item=[f, call]))
        m["form"] = m["form"] or ""
        if not m["x"] and frames.departures(*shared, m["cells"]):
            journal.append(dict(found="exception", why="observed, not marked by the writer", item=f))


def pairs(records, links, journal):
    done, kept = set(), []
    for x in links:
        pair = tuple(sorted((x["left"], x["right"])))
        if x["left"] not in records or x["right"] not in records or x["left"] == x["right"] or pair in done:
            journal.append(dict(dropped="link", why="unknown, identical or repeated pair", item=x))
        elif not frames.usable(x["form"]):
            journal.append(dict(dropped="link", why="unusable form", item=x))
        else:
            done.add(pair)
            kept.append(dict(x, calls=[a for a in dict.fromkeys(x["calls"]) if a]))
    return kept


def settle(x, out, journal):
    cells = lambda calls: [[(a, out(x["left"], a) or ["?"]) for a in calls],
                           [(a, out(x["right"], carry(x["form"], a)) or ["?"]) for a in calls]]
    _, same, diff, undefined = verdict(*cells(x["calls"]))
    _, also, apart, skipped = verdict(*cells(x["tries"]))
    if not diff:                     # the writer showed no difference, so the search decides
        diff = apart[:2]
    status = "partial" if same and diff else "agrees" if same else "differs" if diff else "untested"
    refuted = status != "untested" and (x["kind"] == "same") == bool(diff)
    if status == "untested" or refuted:
        why = "no usable test" if status == "untested" else f"proposed {x['kind']}, observed {status}"
        journal.append(dict(flagged="link", why=why, undefined=undefined,
                            item={k: x[k] for k in ("kind", "left", "right", "form", "why", "calls")}))
    return dict(left=x["left"], right=x["right"], form=x["form"], proposed=x["kind"], status=status, why=x["why"],
                same=same, diff=diff, searched=len(also) + len(apart))


def table(records, j, out):
    """Keep a joint result as its whole table, and only if neither argument explains it alone."""
    if j["f"] not in records or not frames.usable(j["form"]):
        return None, "unknown record or unusable form"
    if not (2 <= len(set(j["a"])) == len(j["a"]) <= 4 and 2 <= len(set(j["b"])) == len(j["b"]) <= 4):
        return None, "needs two to four different values for each argument"
    rows = [[out(j["f"], carry(j["form"], f"{a}, {b}")) for b in j["b"]] for a in j["a"]]
    if any(o is None for r in rows for o in r):
        return None, "some combination could not be observed"
    if not frames.joint(rows):
        return None, "no interaction observed"
    return dict({k: j[k] for k in ("f", "form", "a", "b", "why")}, rows=rows), None


def across(link, start, args):
    """Follow one link from either end. Backwards only through the identity or an input that was tested."""
    if link["left"] == start:
        return carry(link["form"], args)
    if not link["form"]:
        return args
    back = [c[0] for c in link["same"] if carry(link["form"], c[0]) == args]
    return back[0] if len(back) == 1 else None


def chains(links, run, out):
    """If f agrees with k and k with h, test f against h on every input either link used. Agreement on
    different inputs does not compose by itself, so each broken chain is kept with its witness."""
    ends, todo = defaultdict(list), []
    for x in links:
        if x["status"] == "agrees":
            ends[x["left"]].append(x)
            ends[x["right"]].append(x)
    for k, edges in sorted(ends.items()):
        for i, x in enumerate(edges):
            for y in edges[i + 1:]:
                f, h = (e["right"] if e["left"] == k else e["left"] for e in (x, y))
                middle = [c[0] if e["left"] == k else carry(e["form"], c[0]) for e in (x, y) for c in e["same"]]
                todo.append((f, k, h, [(across(x, k, a), across(y, k, a)) for a in dict.fromkeys(middle)]))
    todo, broken = todo[:CHAINS], []
    run([key for f, _, h, cells in todo for a, b in cells if None not in (a, b) for key in ((f, a), (h, b))])
    for f, k, h, cells in todo:
        for a, b in cells:
            left, right = (None, None) if None in (a, b) else (out(f, a), out(h, b))
            if None not in (left, right) and left != right:
                broken.append(dict(claims=sorted({f, k, h}), at=[[f, a, left], [h, b, right]],
                                   reason=f"{f} and {h} each agree with {k} on tested inputs, but not with each other"))
                break
    return broken


def cycles(links):
    """Round trips through three linked records: f to k to h to f, on the inputs f was tested with."""
    edge, near, total = {}, defaultdict(set), Counter(triangles=0, inputs=0, defined=0, returned=0, merged=0)
    for x in links:
        if x["status"] in ("agrees", "partial"):
            edge[x["left"], x["right"]] = edge[x["right"], x["left"]] = x
            near[x["left"]].add(x["right"])
            near[x["right"]].add(x["left"])
    for f in sorted(near):
        for k in sorted(n for n in near[f] if n > f):
            for h in sorted(n for n in near[f] & near[k] if n > k):
                x = edge[f, k]
                domain = list(dict.fromkeys(a for c in x["same"] + x["diff"] if (
                    a := c[0] if x["left"] == f else carry(x["form"], c[0])) is not None))
                images, at = [], domain
                for here, there in ((f, k), (k, h), (h, f)):
                    step = [(a, across(edge[here, there], here, a)) for a in at]
                    images.append([[a, [] if b is None else [b]] for a, b in step])
                    at = list(dict.fromkeys(b for _, b in step if b is not None))
                if domain:
                    got = transport.cycle(images, domain)
                    total.update(triangles=1, inputs=len(domain), defined=round(got["defined"] * len(domain)),
                                 returned=round((got["exact"] or 0) * got["defined"] * len(domain)),
                                 merged=len(got["lost_pairs"]))
                if total["triangles"] >= CHAINS:
                    return dict(total)
    return dict(total)


def join(groups, joins):
    """Unite whole groups from separate reads. Code moves the members, so a join cannot lose or edit one."""
    by_id = {f"w{i}": g for i, g in enumerate(groups, 1)}
    used, out = set(), []
    for j in joins:
        ids = [i for i in dict.fromkeys(j["groups"]) if i in by_id and i not in used]
        if len(ids) < 2 or not j["meaning"].strip():
            continue
        used.update(ids)
        members = {}
        for i in ids:
            for m in by_id[i]["members"]:
                old = members.setdefault(m["f"], dict(m))
                if old != m:         # two reads described one record: keep both texts and any exception mark
                    # One map per member, so a second form stays visible as text.
                    other = f"another read passed the shared arguments as ({m['form'] or 'given'})" if m["form"] != old["form"] else ""
                    old["d"] = "; ".join(dict.fromkeys(filter(None, (old["d"], m["d"], other))))
                    old["x"], old["call"] = old["x"] or m["x"], old["call"] or m["call"]
        out.append(dict(meaning=j["meaning"], members=list(members.values()),
                        calls=list(dict.fromkeys(a for i in ids for a in by_id[i]["calls"]))))
    return out + [g for i, g in by_id.items() if i not in used]


# ------------------------------------------------------------------ 2 · storage

def template(rows):
    """The values most rows share, field by field. It may match no single row."""
    count = Counter((f, v if type(v) is str else (type(v).__name__, v)) for r in rows for f, v in r.items())
    raw = {(f, v if type(v) is str else (type(v).__name__, v)): v for r in rows for f, v in r.items()}
    return {k[0]: raw[k] for k, n in sorted(count.items(), key=repr) if 2 * n > len(rows)}


def mined(records, limit=4000):
    """Templates found by counting alone. The control for what the writer's groups add to storage."""
    by_name, by_shape = defaultdict(list), Counter()
    for key, row in records.items():
        by_name[key.rpartition(":")[2].rpartition(".")[2]].append(row["fields"])
        by_shape[wire({f: v for f, v in row["fields"].items() if f != "doc"})] += 1
    found = [template(rows) for rows in by_name.values() if len(rows) > 1]
    found += [json.loads(s) for s, n in by_shape.most_common(limit) if n > 1]
    return [json.loads(s) for s in sorted({wire(t) for t in found if t})]


def patch(key, base, fields):
    edit = {f: v for f, v in fields.items() if f not in base or type(base[f]) is not type(v) or base[f] != v}
    edit.update((f, None) for f in base if f not in fields)
    return [key, edit] if edit else key


def route(records, bases):
    """Choose a literal or base + edits for each record, then close bases that do not pay for themselves.

    Local search: it proves no optimum. Byte costs of nodes and base fields add, so each step is exact.
    """
    index = defaultdict(list)
    for key, b in bases.items():
        for item in b.items():
            index[wire(item)].append(key)
    options, choice, users = {}, {}, defaultdict(set)
    for r, row in records.items():
        shared = Counter(b for item in row["fields"].items() for b in index.get(wire(item), ()))
        near = sorted(shared, key=lambda b: (len(bases[b]) - 2 * shared[b], b))[:ROUTES]
        nodes = [row["fields"]] + [patch(b, bases[b], row["fields"]) for b in near]
        options[r] = sorted(((len(wire(n)), i, n) for i, n in enumerate(nodes)), key=lambda o: o[:2])
    owner = lambda node: None if isinstance(node, dict) else node if isinstance(node, str) else node[0]
    alive = set(bases)
    best = lambda r: next(o for o in options[r] if owner(o[2]) is None or owner(o[2]) in alive)
    for r in records:
        choice[r] = best(r)
        users[owner(choice[r][2])].add(r)
    changed = True
    while changed:
        changed = False
        for b in sorted(alive, key=lambda b: (len(users[b]), b)):
            alive.discard(b)
            moved = {r: best(r) for r in users[b]}
            if sum(o[0] - choice[r][0] for r, o in moved.items()) <= len(wire(bases[b])) + len(b) + 4:
                for r, o in moved.items():
                    choice[r] = o
                    users[owner(o[2])].add(r)
                del users[b]
                changed = True
            else:
                alive.add(b)
    return {r: o[2] for r, o in choice.items()}, {b: bases[b] for b in alive}


def nest(flat):
    out = {}
    for key in sorted(flat):
        source, _, local = key.partition(":")
        out.setdefault(source, {})[local] = flat[key]
    return out


def named(knowledge):
    """Every record the knowledge speaks about."""
    return ([f for g in knowledge["groups"].values() for f in g["members"]] + [j["f"] for j in knowledge["joints"]]
            + [x[s] for x in knowledge["links"] for s in ("left", "right")])


def copied(snapshot, records, knowledge):
    """Named records whose source text is identical apart from indentation. Their agreement is one witness, not two."""
    return copied_records(snapshot, records, named(knowledge))


def copied_records(snapshot, records, keys):
    """Find source copies among the specified record IDs."""
    same = defaultdict(list)
    for key in sorted(set(keys)):
        start, end = records[key]["span"]
        first, _, rest = snapshot[key.partition(":")[0]][start:end].decode().partition("\n")
        same[first + "\n" + dedent(rest)].append(key)
    return sorted(keys for keys in same.values() if len(keys) > 1)


def trim(row):
    while row and row[-1] == EMPTY[len(row) - 1]:
        row = row[:-1]
    return row


def encode(snapshot_digest, records, knowledge, bases, share=True):
    """share=False writes every observed result with its member, to price what the shared results save."""
    nodes, kept = route(records, bases) if bases else ({k: r["fields"] for k, r in records.items()}, {})
    base, notes = {}, {}
    for g, row in knowledge["groups"].items():
        shared, _ = frames.shared(m["cells"] for m in row["members"].values())
        shared = shared if share else [None] * len(shared)
        base[g] = dict(m=row["meaning"])
        if row["calls"]:
            base[g]["c"] = [[a, o] for a, o in zip(row["calls"], shared, strict=True)]
        if row["searched"]:
            base[g]["s"] = row["searched"]
        notes[g] = {f: trim([m["d"], m["x"], m["form"], m["example"], frames.difference(shared, m["cells"])])
                    for f, m in row["members"].items()}
    for key, fields in kept.items():
        base.setdefault(key, {})["f"] = fields
    claims = dict(r=nest(nodes))
    if notes:
        claims["n"] = notes
    spans = nest({k: r["span"] for k, r in records.items()})
    doc = dict(v="0.5", layout="R", sources=snapshot_digest, claims=claims,
               evidence={s: list(rows.values()) for s, rows in spans.items()})
    for field, value in (("base", base), ("maps", knowledge["links"]), ("joint", knowledge["joints"]),
                         ("unresolved", knowledge["unresolved"]), ("copies", knowledge["copies"])):
        if value:
            doc[field] = value
    return wire(doc)


def decode(message):
    """Expand every storage route. Returns the digest, records and knowledge, independent of the encoder."""
    doc = canonical(message)
    require(MEMBERS <= doc.keys() <= MEMBERS | OPTIONAL and doc["v"] == "0.5" and doc["layout"] == "R",
            "unsupported envelope")
    require(isinstance(doc["sources"], str) and re.fullmatch("[0-9a-f]{64}", doc["sources"]), "source digest")
    base, claims, records = doc.get("base", {}), doc["claims"], {}
    require({"r"} <= claims.keys() <= {"r", "n"} and doc["evidence"].keys() == claims["r"].keys(), "claims")
    for key, b in base.items():
        require(b and b.keys() <= {"m", "f", "c", "s"} and ("m" in b or b.keys() == {"f"}), f"{key}: base")
    for source, rows in claims["r"].items():
        require(len(rows) == len(doc["evidence"][source]), f"{source}: evidence")
        for (local, node), span in zip(sorted(rows.items()), doc["evidence"][source]):
            if isinstance(node, dict):
                fields = dict(node)
            else:
                key, edit = (node, {}) if isinstance(node, str) else node
                require(key in base and "f" in base[key], f"{source}:{local}: dangling base {key}")
                fields = dict(base[key]["f"])
                for f, v in edit.items():
                    if v is None:
                        require(f in fields, f"{source}:{local}: removes a missing field")
                        del fields[f]
                    else:
                        fields[f] = v
            records[f"{source}:{local}"] = dict(fields=fields, span=span)
    check_records(records)
    notes = claims.get("n", {})
    require(notes.keys() == {k for k, b in base.items() if "m" in b}, "every shared meaning needs members")
    groups = {}
    for g, rows in notes.items():
        calls, shared = [c[0] for c in base[g].get("c", [])], [c[1] for c in base[g].get("c", [])]
        members = {}
        for f, row in rows.items():
            require(len(row) <= len(EMPTY) and trim(row) == row, f"{g} {f}: member")
            d, x, form, example, delta = row + EMPTY[len(row):]
            members[f] = dict(d=d, x=x, form=form, example=example, cells=frames.restore(shared, delta))
        groups[g] = dict(meaning=base[g]["m"], calls=calls, searched=base[g].get("s", 0), members=members)
    links, joints = doc.get("maps", []), doc.get("joint", [])
    knowledge = dict(groups=groups, links=links, joints=joints, unresolved=doc.get("unresolved", []),
                     copies=doc.get("copies", []))
    require(all(f in records for f in [*named(knowledge), *sum(knowledge["copies"], [])]), "reference to a missing record")
    return doc["sources"], records, knowledge


def compress(snapshot, records, knowledge, *, templates=(), cap=None):
    """Try no bases, the writer's, the mined ones and both. Keep the shortest that decodes exactly."""
    check_records(records, snapshot)
    bound, knowledge = digest(snapshot), dict(knowledge, copies=copied(snapshot, records, knowledge))
    frozen = wire([bound, records, knowledge])
    written = {g: t for g, row in knowledge["groups"].items()
               if len(row["members"]) > 1 and (t := template([records[f]["fields"] for f in row["members"]]))}
    counted = {f"s{i}": t for i, t in enumerate(templates, 1)}
    sizes, best = {}, None
    for name, bases in (("no base", {}), ("written", written), ("mined", counted), ("both", {**written, **counted})):
        if name != "no base" and not bases:
            continue
        raw = encode(bound, records, knowledge, bases)
        require(wire(list(decode(raw))) == frozen, f"{name}: decoded records differ from the frozen ones")
        sizes[name] = len(raw)
        if best is None or len(raw) < len(best[1]):
            best = name, raw
    name, raw = best
    require(cap is None or len(raw) <= cap, f"{len(raw)} bytes do not fit the cap of {cap}. Nothing was dropped")
    empty = dict(groups={}, links=[], joints=[], unresolved=[], copies=[])
    plain = len(encode(bound, records, empty, {}))
    cells, departed = Counter(base=0, delta=0, unknown=0), {}
    for g, row in knowledge["groups"].items():
        shared = frames.shared(m["cells"] for m in row["members"].values())
        for f, m in row["members"].items():
            cells.update("unknown" if o is None else "base" if o == b else "delta" for b, o in zip(shared[0], m["cells"]))
            departed[g, f] = bool(frames.departures(*shared, m["cells"]))
    root = {f: keys[0] for keys in knowledge["copies"] for f in keys}
    cells["shared_by_copies_only"] = sum(
        len(frames.roots(row["members"], i, root)) == 1 for row in knowledge["groups"].values() for i in range(len(row["calls"])))
    cells["joint"] = sum(len(r) for j in knowledge["joints"] for r in j["rows"])
    marked = {(g, f): m for g, row in knowledge["groups"].items() for f, m in row["members"].items() if m["x"]}
    return raw, dict(bytes=len(raw), route=name, bytes_by_route=sizes, records=len(records),
                     plain_records_bytes=plain, meaning_bytes=sizes["no base"] - plain,
                     bytes_by_group=measure(raw)["bytes_by_group"], source_bytes=sum(map(len, snapshot.values())),
                     groups=len(knowledge["groups"]), links=dict(Counter(x["status"] for x in knowledge["links"])),
                     unresolved=len(knowledge["unresolved"]), protected=len(marked),
                     protected_with_example=sum(bool(m["example"]) or departed[k] for k, m in marked.items()),
                     found_exceptions=sum(v for k, v in departed.items() if k not in marked),
                     observed_cells=dict(cells), joints=len(knowledge["joints"]), cycles=cycles(knowledge["links"]),
                     saved_by_shared_results=len(encode(bound, records, knowledge, {}, share=False)) - sizes["no base"],
                     sha256=sha256(raw).hexdigest())


# ------------------------------------------------------------------ 3 · reading

class Reader:
    """Answers from the artifact alone. Source text is reachable only through expand()."""

    def __init__(self, message):
        self.digest, self.records, self.knowledge = decode(message)
        self.shared = {g: frames.shared(m["cells"] for m in row["members"].values())
                       for g, row in self.knowledge["groups"].items()}
        self.root = {f: keys[0] for keys in self.knowledge["copies"] for f in keys}

    def record(self, key):
        if key not in self.records:
            return dict(status="missing", value=None, proof=[])
        notes = []
        for g, row in self.knowledge["groups"].items():
            if m := row["members"].get(key):
                base = self.shared[g]
                notes.append(dict(
                    group=g, meaning=row["meaning"], difference=m["d"], exception=m["x"], form=m["form"],
                    observed=m["example"] or None, standing=frames.standing(*base, m["cells"]),
                    departures=[[carry(m["form"], row["calls"][i]), m["cells"][i], base[0][i]]
                                for i in frames.departures(*base, m["cells"])],
                    witnesses=[len(frames.roots(row["members"], i, self.root)) for i in range(len(row["calls"]))],
                    warnings=[u["reason"] for u in self.knowledge["unresolved"]
                              if u.get("group") == g and key in u["claims"]]))
        return dict(status="answered", value=dict(self.records[key]["fields"]), notes=notes,
                    proof=[[key.partition(":")[0], *self.records[key]["span"]]])

    def observations(self, key):
        """{the record's own arguments: outcome} for everything that was run and kept."""
        found = {}
        for row in self.knowledge["groups"].values():
            if m := row["members"].get(key):
                found.update({carry(m["form"], a): o for a, o in zip(row["calls"], m["cells"]) if o is not None})
                if m["example"]:
                    found[m["example"][0]] = m["example"][1]
        for x in self.knowledge["links"]:
            if x["left"] == key:
                found.update({c[0]: c[1] for c in x["same"] + x["diff"]})
            if x["right"] == key:
                found.update({carry(x["form"], c[0]): c[-1] for c in x["same"] + x["diff"]})
        for j in self.knowledge["joints"]:
            if j["f"] == key:
                found.update({carry(j["form"], f"{a}, {b}"): o
                              for a, r in zip(j["a"], j["rows"]) for b, o in zip(j["b"], r)})
        return found

    def returns(self, key, args):
        """The observed result of one call. Anything that was not run is unknown, never guessed from the group."""
        if key not in self.records:
            return dict(status="missing", value=None)
        wanted = frames.literals(args)
        hits = [o for a, o in self.observations(key).items() if wanted and repr(frames.literals(a)) == repr(wanted)]
        return dict(status="answered", value=hits[0]) if hits else dict(status="unknown", value=None)

    def combined(self, key, **given):
        """Query a joint table. Giving only one of a and b leaves every result the other one allows."""
        for j in self.knowledge["joints"]:
            if j["f"] == key and all(v in j[k] for k, v in given.items()):
                rows = [[a, b, o] for a, r in zip(j["a"], j["rows"]) for b, o in zip(j["b"], r)]
                status, values = factors.project([dict(args=["a", "b", "result"], rows=rows)], "result", given)
                return dict(status=status, value=values, form=j["form"])
        return dict(status="unknown", value=[])

    def compare(self, left, right):
        """What was observed for a pair, from its own link and every frame both belong to.

        Cells are [left arguments, right arguments, result] or [.., .., left result, right result].
        'agrees' holds for the tested inputs only.
        """
        if left not in self.records or right not in self.records:
            return dict(status="missing", value=None)
        cells, routes, why = {}, [], ""
        for x in self.knowledge["links"]:
            if {x["left"], x["right"]} == {left, right}:
                routes.append("link")
                why = x["why"]
                for c in x["same"] + x["diff"]:
                    ends = [(c[0], c[1]), (carry(x["form"], c[0]), c[-1])]
                    (a, m), (b, n) = ends if x["left"] == left else ends[::-1]
                    cells[a, b] = m, n
        for g, row in self.knowledge["groups"].items():
            if left in row["members"] and right in row["members"]:
                f, h = row["members"][left], row["members"][right]
                known = {(carry(f["form"], a), carry(h["form"], a)): (m, n)
                         for a, m, n in zip(row["calls"], f["cells"], h["cells"]) if None not in (m, n)}
                if known:
                    routes.append(g)
                    cells.update(known)
        keys = list(cells)
        status, same, diff, _ = verdict([(k, cells[k][0]) for k in keys], [(k, cells[k][1]) for k in keys])
        return dict(status="unknown" if status == "untested" else "answered",
                    value=status if routes else None, routes=routes, why=why,
                    copies=left != right and self.root.get(left, left) == self.root.get(right, right),
                    same=[[*k, o] for k, o in same], diff=[[*k, m, n] for k, m, n in diff])

    def expand(self, key, snapshot):
        """Return a record's source text after checking that these are the sources the artifact was built from."""
        require(digest(snapshot) == self.digest, "these are not the sources of this artifact")
        start, end = self.records[key]["span"]
        return snapshot[key.partition(":")[0]][start:end].decode()
