"""Does a larger context make Tensoric Compression better? The same model reads the same code in windows of 200K tokens,
1M tokens, and all of it at once. Offline unless --live.

  python3 -m codebase.trial plan                 every request with its size and input cost, nothing sent
  python3 -m codebase.trial run                  replay saved answers only
  python3 -m codebase.trial run --live --only full     the first full read alone
  python3 -m codebase.trial run --live           every size, the baselines and the frozen questions
"""
import argparse
import ast
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import random
import re

import engine
from codebase import bm25, corpus, questions as asked, reach, sandbox, width
from codebase.savant import BYTES_PER_TOKEN, CallFailed, CONCURRENT, Savant, USD_IN, USD_OUT, other_jobs, room_beside_others

RUN = corpus.RUN / "main"
SIZES = {"200k": 200_000, "1m": 1_000_000, "full": None}    # input tokens per read, prompt included
REPEATS = 1                      # the owner's choice. Six is the fewest that can reach p < 0.05
S = {"type": "string"}


def obj(**props):
    return dict(type="object", additionalProperties=False, required=list(props), properties=props)


def arr(items):
    return dict(type="array", items=items)


GROUP = obj(meaning=S, calls=arr(S), members=arr(obj(f=S, form=S, d=S, x={"type": "boolean"}, call=S)))
JOINT = obj(f=S, form=S, a=arr(S), b=arr(S), why=S)
LINK = obj(kind=dict(type="string", enum=["same", "different"]), left=S, right=S, form=S, why=S, calls=arr(S))
WRITE = obj(packages=arr(obj(package=S, groups=arr(GROUP), joints=arr(JOINT), links=arr(LINK))))
JOIN = obj(joins=arr(obj(meaning=S, groups=arr(S))), links=arr(LINK))

RULES = """This copy of the library differs from the public release in places. Trust only the text you are given, never what you remember.

A function is named module:qualified.name, such as colorsys:rgb_to_hls or zipfile:ZipFile.open. Code already stores every public function's parameters, defaults, raised errors and first line of documentation exactly. Do not repeat those.

packages: work through the library one package at a time, in the order you read it. A package is everything before the first dot of a module name. Give every package with public functions its own entry, even an empty one, and do not stop before the last. Under each, record every finding that involves one of its functions and is not recorded yet. For each function, look for partners in the rest of the library first, then in its own package. Well-known pairs are only the start. Each entry has groups, joints and links.

groups: behaviour that several functions share, written once. Group by what the code does, never by name. Prefer groups that span modules.
  meaning: one sentence that holds for every member. State no numbers or literal values in it.
  calls: two to five literal argument lists that show the shared behaviour, such as "[3, 1], 2" or "'ab', 1". They are Python, so strings keep their quotes. Include ordinary inputs and inputs where members may part. Code runs every call on every member, stores the common result once and keeps each member's departures, so never state a result.
  members: f, the function. form, how f takes the shared arguments: their positions are named a, b, c, so "b, a" swaps two, "a, reverse=True" fixes an option, and "bytes(a)" or "text(a)" converts between text and bytes. "" passes them unchanged. d, what this function does differently from the meaning or from its own documentation: special cases, dropped or added steps, constants in the body. "" if nothing. x, true when losing d would change somebody's answer. call, literal arguments of f itself that show d, or "" if the shared calls do.
joints: results that depend on two arguments together, so that neither explains them alone. List every one you find.
  f, form as above, where a and b are the two arguments that vary. a, b: two to four literals for each. why: one short sentence. Code runs every combination.
links: every pair worth comparing across the library.
  kind same: different names, same behaviour. kind different: the same or a similar name, different behaviour.
  left, right: two functions. form: how right takes left's arguments, as above. why: one short sentence. calls: two to five literal argument lists for left. For "different", include one that separates them. Code runs them on both.
Write as much as the findings need. Spend words on differences and exceptions that a signature does not show. Never invent a function. Output JSON only."""
WRITE_SYSTEM = "You compress a codebase for readers who will later ask questions nobody knows yet. Each module starts with ### MODULE and its name.\n\n" + RULES
LINK_SYSTEM = "You compress a codebase for readers who will later ask questions nobody knows yet. You see an outline: each function's signature, errors and documentation, without its body. Say in d only what the outline supports.\n\n" + RULES
JOIN_SYSTEM = """You join partial accounts of one codebase, written from separate parts of it. Each account has groups of functions that share a behaviour, with what each member does differently.

joins: sets of group IDs (w1, w2, ...) that describe the same behaviour, with one meaning that holds for all their members. State no numbers or literal values in it. Leave out groups with no partner. When unsure, do not join.
links: every pair of functions from different parts that is worth comparing.
""" + RULES[RULES.index("  kind same"):RULES.index("Write as much")] + "Never invent a function. Output JSON only."
READ_SYSTEM = """Answer each question about a Python library. The library differs from the public release in places, so use the CONTEXT first. Only where it says nothing may you fall back on general knowledge, and then set "source" to "memory", otherwise "context".
For "What does ... return?" give the exact Python literal, or "raises Name" if it raises. For "Name one public function", any function that fits is right. For letters, give them in order without separators, or "none". Return one JSON object keyed by question ID. Output JSON only."""
LEGEND = """CONTEXT is canonical JSON. claims.r holds each module's functions as fields: p.NAME is a parameter (position, or * for keyword-only, then =default), raises lists errors raised directly, out says whether a value is returned. A string in place of fields names a base in "base" whose f fields apply unchanged. A pair [base, edits] applies the edits to that base, and null removes a field.
base.m is a shared meaning and base.c its calls as [shared arguments, shared result]. claims.n lists its members as [difference, is an exception, form, [own arguments, observed result], departures], with empty values at the end left out. form says how the member takes the shared arguments, whose positions are named a, b, c; an empty form passes them unchanged. A member returns the shared result on every call except the numbered ones in departures, counted from 0. null there means not observed. A null shared result means no two members agreed, and a member without a departure on that call was not observed.
maps holds tested pairs: "same" lists [left's arguments, result] where both agreed, "diff" lists [left's arguments, left result, right result], and form says how right takes left's arguments. joint holds results that depend on two arguments together: rows[i][j] is the result for a[i] and b[j]. A result is ["v", value] or ["e", error]. A value ends with "arguments now" and the arguments if the call changed them. unresolved lists doubts. copies lists functions with identical source, whose agreement is one piece of evidence.

"""


# ------------------------------------------------------------------ what each arm reads

def split(snapshot, cap):
    """Whole modules in order, each exactly once."""
    out, size = [[]], 0
    for name, raw in snapshot.items():
        more = len(raw) + len(f"\n### MODULE {name}\n\n")
        if out[-1] and size + more > cap:
            out.append([])
            size = 0
        out[-1].append(name)
        size += more
    return out


def source_text(snapshot, names):
    return "".join(f"\n### MODULE {n}\n{snapshot[n].decode()}" for n in names)


def outline(snapshot, records, budget=None):
    """Signature, errors and documentation of every function. With a budget, every docstring gets an equal cap."""
    rows = []
    for key, row in records.items():
        source, _, local = key.partition(":")
        node = ast.parse("if 1:\n " + snapshot[source][slice(*row["span"])].decode()).body[0].body[0]
        doc = " ".join((ast.get_docstring(node) or "").split())
        extra = f" raises {row['fields']['raises']}" if "raises" in row["fields"] else ""
        rows.append((f"{key}({ast.unparse(node.args)}){extra}", doc))

    def text(cap):
        return "".join(head + (f" # {doc[:cap]}" if doc[:cap] else "") + "\n" for head, doc in rows)

    if budget is None:
        return text(600)
    low, high = 0, 20_000
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if len(text(middle).encode()) <= budget else (low, middle - 1)
    return text(low).encode()[:budget].decode(errors="ignore")


def retrieve(snapshot, questions, budget, size=1500):
    """BM25 over source passages, chosen after seeing the questions. Round-robin over their rankings."""
    context, _ = bm25.Passages(snapshot, size).select([q["question"] for q in questions], budget)
    return context


# ------------------------------------------------------------------ building

def ordered(snapshot, repeat):
    """Each repeat reads the packages in another order, the same one for every size. So no single lucky split decides.

    Modules of one package stay together. Scattering them would handicap small windows unfairly.
    """
    packages = defaultdict(list)
    for name in snapshot:
        packages[name.partition(".")[0]].append(name)
    keys = list(packages)
    if repeat > 1:
        random.Random(repeat).shuffle(keys)
    return {n: snapshot[n] for k in keys for n in packages[k]}


def windows(snapshot):
    """{size: lists of modules}. Every size covers the whole library exactly once."""
    return {size: split(snapshot, int(tokens * BYTES_PER_TOKEN) - len(WRITE_SYSTEM.encode())) if tokens else [list(snapshot)]
            for size, tokens in SIZES.items()}


def reads(snapshot, repeat, size):
    """[(name, system, text)] for one build."""
    parts = windows(snapshot)[size]
    return [(f"r{repeat}-{size}-{i}", WRITE_SYSTEM, source_text(snapshot, p)) for i, p in enumerate(parts, 1)]


def guarded(call, *request):
    try:
        return call(*request), None
    except CallFailed as exc:
        return None, str(exc)


def shown(groups):
    return "\n".join(f"# w{i} {g['meaning']} | calls: {' ; '.join(g['calls'])}\n" + "\n".join(
        f"{m['f']}({m['form'] or '...'}) | {'! ' if m['x'] else ''}{m['d']}" for m in g["members"])
        for i, g in enumerate(groups, 1))


def build(call, arm, requests, snapshot, records, witness, templates, *, prepare=None):
    with ThreadPoolExecutor(CONCURRENT) as pool:
        raw = list(pool.map(lambda r: guarded(call, *r, WRITE), requests))
    failed = {r[0]: problem for r, (_, problem) in zip(requests, raw) if problem}
    made = [m for m, _ in raw if m]
    if len(failed) == len(requests):
        return None, dict(failed=failed)
    groups, joints, links = ([x for m in made for p in m["packages"] for x in p[k]] for k in ("groups", "joints", "links"))
    if len(requests) > 1:
        joined, problem = guarded(call, f"{arm}-join", JOIN_SYSTEM, shown(groups), JOIN)
        if problem:
            failed[f"{arm}-join"] = problem
        else:
            groups, links = engine.join(groups, joined["joins"]), links + joined["links"]
    proposal = dict(groups=groups, joints=joints, links=links)
    if prepare:
        prepare(proposal)  # after the join so cached writer and join requests stay byte-identical
    knowledge, journal = engine.accept(records, [proposal], witness)
    raw, receipt = engine.compress(snapshot, records, knowledge, templates=templates)
    receipt.update(reads=len(requests), failed=failed, packages=len({p["package"] for m in made for p in m["packages"]}),
                   functions_named=len(set(engine.named(knowledge))),
                   journal=dict(Counter(next(iter(j.items()))[1] + ": " + j["why"].split(":")[0] for j in journal)),
                   groups_across_modules=sum(len({f.partition(":")[0] for f in g["members"]}) > 1
                                             for g in knowledge["groups"].values()),
                   links_across_modules=sum(x["left"].partition(":")[0] != x["right"].partition(":")[0]
                                            for x in knowledge["links"]))
    return raw, dict(receipt, full_journal=journal)


# ------------------------------------------------------------------ answering

def same(truth, value):
    value, truth = value.strip(), truth.strip()
    if value == truth:
        return True
    if re.fullmatch("[a-d]+", truth) or truth == "none" or truth.startswith("raises"):
        return re.sub(r"[\s,()]+", "", value.lower()) == truth.lower().replace(" ", "")
    try:
        a, b = ast.literal_eval(value), ast.literal_eval(truth)
        return type(a) is type(b) and a == b
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return False


def answer(call, arm, context, questions, records, witness):
    schema = obj(**{q["id"]: obj(value=S, source=dict(type="string", enum=["context", "memory"])) for q in questions})
    text = ("CONTEXT\n" + context if context else "CONTEXT is empty.") + "\n\nQUESTIONS\n" + "\n".join(
        f"{q['id']}: {q['question']}" for q in questions)
    made, problem = guarded(call, f"read-{arm}", READ_SYSTEM, text, schema)
    rows = []
    for q in questions:
        given = (made or {}).get(q["id"], dict(value="", source="context"))
        right = (asked.found(q, given["value"], records, witness) if q["kind"] == "find"
                 else same(q["answer"], given["value"]))
        rows.append(dict(id=q["id"], kind=q["kind"], changed=q["changed"], right=right,
                         original=q["changed"] and same(q["original"], given["value"]), **given))
    return rows, problem


def score(rows):
    part = lambda keep: f"{sum(r['right'] for r in rows if keep(r))}/{sum(map(bool, map(keep, rows)))}"
    return dict(all=part(lambda r: True), changed_single=part(lambda r: r["changed"] and r["kind"] == "single"),
                changed_pair=part(lambda r: r["changed"] and r["kind"] == "pair"),
                unchanged=part(lambda r: not r["changed"] and r["kind"] != "find"),
                find=part(lambda r: r["kind"] == "find"),
                gave_the_original_answer=sum(r["original"] for r in rows),
                said_memory=sum(r["source"] == "memory" for r in rows))


def numbers(rows, questions, window):
    """Counts for the paired comparison. 'across' are the questions whose functions lie in different 200K windows."""
    far = {q["id"] for q in questions if len({window.get(f.partition(":")[0]) for f in
                                              q["functions"] + ([q["answer"]] if q["kind"] == "find" else [])}) > 1}
    right = lambda keep: sum(r["right"] for r in rows if keep(r))
    return dict(questions=right(lambda r: True), changed=right(lambda r: r["changed"]), find=right(lambda r: r["kind"] == "find"),
                across=right(lambda r: r["id"] in far), across_asked=len(far))


def run(call, snapshot, records, questions, witness, *, repeats=REPEATS, only=None, folder=None, matched=None):
    report = dict(runs={}, baselines={}, scores={}, answers={}, comparison={})
    templates, artifacts, maps = engine.mined(records), {}, {}

    def make(name, requests, sender=None):
        sender = sender or call
        raw, receipt = build(sender, name, requests, snapshot, records, witness, templates)
        if raw and folder:
            (folder / f"{name}.tensoric.json").write_bytes(raw)
        return raw, dict(receipt, written=sender.written(name) if hasattr(sender, "written") else None)

    def ask(name, context):
        rows, problem = answer(call, name, context, questions, records, witness)
        report["answers"][name] = rows
        report["scores"][name] = dict(failed=problem) if problem else dict(score(rows), bytes=len(context.encode()))
        return rows, problem

    for repeat in range(1, (1 if only else repeats) + 1):
        order = ordered(snapshot, repeat)
        maps[repeat] = {size: {m: i for i, part in enumerate(parts) for m in part} for size, parts in windows(order).items()}
        sizes = [only] if only else list(SIZES)

        def one(size):
            """Build one size and ask it the questions. All sizes run side by side, within the limits of the key."""
            name = f"r{repeat}-{size}"
            requests = reads(order, repeat, size)
            raw, receipt = make(name, requests, width.sender(call, matched, len(requests) + 1))
            row = dict(repeat=repeat, size=size, complete=bool(raw) and not receipt["failed"], receipt=receipt)
            if raw and not only:
                rows, problem = ask(name, LEGEND + raw.decode())
                row["numbers"] = None if problem else numbers(rows, questions, maps[repeat]["200k"])
            return raw, row

        with ThreadPoolExecutor(len(SIZES) + 1) as pool:
            jobs = {size: pool.submit(one, size) for size in sizes}
            extra = pool.submit(make, "linked", [("linked-1", LINK_SYSTEM, outline(snapshot, records))]) if repeat == 1 and not only else None
            for size, job in jobs.items():
                raw, report["runs"][f"r{repeat}-{size}"] = job.result()
                if raw:
                    artifacts[repeat, size] = raw
            if extra:
                raw, report["baselines"]["linked"] = extra.result()
        if extra and artifacts:
            size = max(len((LEGEND + a.decode()).encode()) for a in artifacts.values())
            others = dict(linked=LEGEND + raw.decode()) if raw else {}
            others.update(outline=outline(snapshot, records, size), bm25=retrieve(snapshot, questions, size), memory="")
            with ThreadPoolExecutor(len(others)) as pool:
                list(pool.map(lambda item: ask(*item), others.items()))
    for (repeat, size), row in reach.measure(artifacts, maps).items():
        report["runs"][f"r{repeat}-{size}"]["reach"] = row
    report["comparison"] = compare(report["runs"].values())
    return report


MEASURES = {
    "shared behaviour across 200K windows": lambda r: r["reach"]["shared"]["across"],
    "exceptions across 200K windows": lambda r: r["reach"]["exceptions"]["across"],
    "different behaviour across 200K windows": lambda r: r["reach"]["distinct"]["across"],
    "share of claims of shared behaviour confirmed": lambda r: r["reach"]["shared"]["confirmed"] / (r["reach"]["shared"]["claimed"] or 1),
    "questions right": lambda r: r.get("numbers") and r["numbers"]["questions"],
    "changed questions right": lambda r: r.get("numbers") and r["numbers"]["changed"],
    "find questions right": lambda r: r.get("numbers") and r["numbers"]["find"],
    "questions across 200K windows right": lambda r: r.get("numbers") and r["numbers"]["across"],
    "tokens written": lambda r: r["receipt"]["written"],
    "artifact bytes": lambda r: r["receipt"]["bytes"],
}


def compare(rows):
    """Larger minus smaller context, within each repeat. A build with a failed read is left out, and counted as left out."""
    rows = list(rows)
    out = dict(left_out=[f"r{r['repeat']}-{r['size']}" for r in rows if not r["complete"]])
    for name, read in MEASURES.items():
        values = defaultdict(dict)
        for r in rows:
            if r["complete"] and (value := read(r)) is not None:
                values[r["size"]][r["repeat"]] = value
        out[name] = reach.paired(values)
    return out


def plan(snapshot, records, repeats):
    total = 0.0
    for size in SIZES:
        parts = [len((s + text).encode()) / BYTES_PER_TOKEN for _, s, text in reads(snapshot, 1, size)]
        total += repeats * sum(parts) * USD_IN
        print(f"{size:5} {len(parts):3} read(s) a repeat, about {sum(parts):,.0f} input tokens, largest {max(parts):,.0f}")
    total += (3 * repeats + 4) * 170_000 * USD_IN + len(outline(snapshot, records)) / BYTES_PER_TOKEN * USD_IN
    print(f"{repeats} repeats, then joins, {3 * repeats + 4} question reads and 1 outline read.\n"
          f"Input about ${total:.2f} at list prices. Answers have no limit and cost ${USD_OUT * 1e5:.2f} per 100,000 tokens. "
          "Nothing was sent.")
    return total


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", choices=["plan", "run"])
    p.add_argument("--live", action="store_true", help="send requests to Savant")
    p.add_argument("--only", choices=SIZES)
    p.add_argument("--beside", action="store_true",
                   help="run next to another Savant job, with a smaller share of the rate limit")
    p.add_argument("--repeats", type=int, default=REPEATS)
    p.add_argument("--cap", type=float, default=None, help="optional: stop before a call that could pass this many dollars")
    p.add_argument("--matched", type=int, default=None,
                   help="optional: the same total output-token budget for every size, so a narrower arm cannot win by writing more")
    p.add_argument("--out", default=None, help="folder for calls and the report (default runs/codebase/main)")
    args = p.parse_args()
    corpus.verify()
    snapshot = corpus.load()
    records = corpus.extract(snapshot)
    if args.mode == "plan":
        return plan(snapshot, records, args.repeats) and None
    raw = asked.FILE.read_bytes()
    if sha256(raw).hexdigest() != asked.FROZEN:
        raise SystemExit("codebase/questions.json has changed since it was frozen")
    if args.live and not args.beside and (busy := other_jobs()):
        raise SystemExit(f"Another Savant job is running (process {busy}). Wait for it to finish.")
    if args.live and args.cap is not None and not args.only and (need := plan(snapshot, records, args.repeats)) > args.cap:
        raise SystemExit(f"The input alone costs about ${need:.2f}. Raise --cap above it, or lower --repeats.")
    RUN.mkdir(parents=True, exist_ok=True)
    out = Path(args.out) if args.out else RUN
    out.mkdir(parents=True, exist_ok=True)
    look = sandbox.Witness(corpus.LIB, out / f"observations-{engine.digest(snapshot)[:12]}-{sandbox.VERSION}.jsonl")
    report = run(Savant(out, live=args.live, cap_usd=args.cap, room=room_beside_others() if args.beside else None), snapshot, records, json.loads(raw), look,
                 repeats=args.repeats, only=args.only, folder=out, matched=args.matched)
    name = f"report-{args.only}.json" if args.only else "report.json"
    (out / name).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    show(report)


def show(report):
    for name, row in report["runs"].items():
        print(name, "complete" if row["complete"] else f"INCOMPLETE {row['receipt']['failed']}",
              {k: row["receipt"].get(k) for k in ("bytes", "written", "packages", "functions_named", "groups", "links", "joints")})
        for kind, found in row.get("reach", {}).items():
            print(f"    {kind}: {found}")
    for name, result in report["scores"].items():
        print(f"{name:8} {result}")
    for measure, result in report["comparison"].items():
        print(measure, *([result] if measure == "left_out" else (f"\n    {k}: {v}" for k, v in result.items())))


if __name__ == "__main__":
    main()
