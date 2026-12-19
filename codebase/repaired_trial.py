"""Does the repaired full read beat BM25 at matched reader tokens? Offline unless --live.

Design, fixed before any call. Both full reads are replayed from disk with the name and argument repair of combined.py, so
only readers are paid for. Every arm gets about the same number of reader tokens. JSON takes more tokens per byte than code,
so the source arms get more bytes. Three repeats shuffle the order of the frozen questions, the same way for every arm.

  full-1, full-2   the repaired artifact alone, from the full read of run 1 and of run 2
  bm25             source passages chosen by BM25 after seeing the questions
  lookup           whole definitions of the functions a question names, then BM25. Code only, no model wrote any of it
  engine           lookup plus the findings of full read 1, then BM25 (hybrid.py)

Pass rules. An arm beats another if it gets more of the 52 right in every repeat.
  1. full-1 or full-2 against bm25: does the wide read replace retrieval?
  2. engine against bm25: is the application better than plain retrieval?
  3. engine against lookup: do Savant's findings add anything? Without this, a win in 2 belongs to the lookup.
Full read 1 is used in the engine because full read 2 named only 18 functions. The questions are not new: earlier
runs used them, so this is an exploratory check and not a confirmation.

Added after seeing the answers: the strict grader marks 'c' wrong where the answer is c, and raises binascii.Error wrong where
it is raises Error. A reader picks one notation for a whole reply, so that moved strict totals by up to 17. notation()
accepts these, for every arm alike, and both scores are reported. All pass rules give the same verdict under both.
"""
import argparse
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import random
import re
import shutil

import engine
from codebase import combined, corpus, hybrid, questions as asked, sandbox, trial
from codebase.savant import Savant

OUT = corpus.RUN / "repaired"
SOURCE_BYTES = 720_000      # about 185,000 tokens at the 3.9 bytes a token Savant counted for source passages
ROOM, AT_ONCE = 900_000, 3  # a small share of the key, because other jobs use it
CAP_USD = .75
REPEATS = 3
ARMS = ("full-1", "full-2", "bm25", "lookup", "engine")
PAIRS = [("full-1", "bm25"), ("full-2", "bm25"), ("engine", "bm25"), ("engine", "lookup"), ("lookup", "bm25")]


def artifact(snapshot, records, templates, number, run):
    source = corpus.RUN / run
    saved = next(source.glob("observations-*.jsonl"))
    copy = OUT / f"build-{number}-{saved.name}"
    if not copy.exists():
        shutil.copy(saved, copy)
    changes = Counter()
    raw, receipt = trial.build(Savant(source), "r1-full", trial.reads(trial.ordered(snapshot, 1), 1, "full"), snapshot, records,
                               sandbox.Witness(corpus.LIB, copy), templates, prepare=lambda p: combined.prepare(p, records, changes))
    engine.require(raw and not receipt["failed"], f"missing cached full read in {run}")
    return raw, dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), repairs=changes,
                     **{k: receipt[k] for k in ("functions_named", "groups", "links", "joints")})


def contexts(snapshot, records, questions):
    templates = engine.mined(records)
    made = {i: artifact(snapshot, records, templates, i, run) for i, run in enumerate(("main", "artifact-r1"), 1)}
    search, text = hybrid.Retrieval(snapshot, made[1][0]), [q["question"] for q in questions]
    packets = {f"full-{i}": trial.LEGEND + raw.decode() for i, (raw, _) in made.items()}
    info = {f"full-{i}": row for i, (_, row) in made.items()}
    for arm, mode in (("bm25", "bm25"), ("lookup", "definitions"), ("engine", "hybrid")):
        packets[arm], row = search.retrieve(text, SOURCE_BYTES, mode)
        info[arm] = dict(bytes=row["bytes"], findings_bytes=row["relationship_bytes"], pairs=row["pairs"],
                         coverage=hybrid.coverage(records, row["spans"], questions))
    return packets, info


def shuffled(questions, repeat):
    rows = list(questions)
    random.Random(repeat).shuffle(rows)
    return rows


def notation(truth, value):
    """The right answer, also if it has quotes around letters, a module before an error name, or a string without its quotes."""
    if trial.same(truth, value):
        return True
    value = value.strip()
    if re.fullmatch("[a-d]+", truth) or truth == "none" or truth.startswith("raises"):
        bare = value.strip("'\"`")
        error = re.fullmatch(r"(raises\s+)(?:\w+\.)+(\w+)", bare)
        return trial.same(truth, error[1] + error[2] if error else bare)
    try:
        ast.literal_eval(value)
        return False  # it is a literal, just not the right one
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        want = ast.literal_eval(truth)
        return isinstance(want, str) and value == want


def compare(right):
    """right: {arm: {repeat: {question ID: bool}}}. Counts per repeat, and questions gained and lost by majority."""
    out = {}
    for a, b in PAIRS:
        both = sorted(set(right.get(a, {})) & set(right.get(b, {})))
        if not both:
            continue
        totals = [(sum(right[a][r].values()), sum(right[b][r].values())) for r in both]
        most = lambda arm, q: 2 * sum(right[arm][r][q] for r in both) > len(both)
        ids = sorted(right[a][both[0]])
        out[f"{a} vs {b}"] = dict(right=totals, passes=len(both) == REPEATS and all(x > y for x, y in totals),
                                  gained=[q for q in ids if most(a, q) and not most(b, q)],
                                  lost=[q for q in ids if most(b, q) and not most(a, q)])
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--live", action="store_true", help="send the 15 reader requests to Savant")
    args = p.parse_args()
    corpus.verify()
    frozen = asked.FILE.read_bytes()
    engine.require(sha256(frozen).hexdigest() == asked.FROZEN, "the questions changed after freezing")
    OUT.mkdir(parents=True, exist_ok=True)
    questions, snapshot = json.loads(frozen), corpus.load()
    records = corpus.extract(snapshot)
    packets, info = contexts(snapshot, records, questions)
    for arm in ARMS:
        print(arm, json.dumps(info[arm])[:400])
    call = Savant(OUT, live=args.live, cap_usd=CAP_USD, room=ROOM)
    witness = sandbox.Witness(corpus.LIB, OUT / f"grading-{engine.digest(snapshot)[:12]}-{sandbox.VERSION}.jsonl")

    def ask(job):
        repeat, arm = job
        rows, problem = trial.answer(call, f"{arm}-r{repeat}", packets[arm], shuffled(questions, repeat), records, witness)
        print(arm, repeat, problem or trial.score(rows), flush=True)
        return job, rows, problem

    with ThreadPoolExecutor(AT_ONCE) as pool:
        done = list(pool.map(ask, [(r, a) for r in range(1, REPEATS + 1) for a in ARMS]))
    by_id, strict, right = {q["id"]: q for q in questions}, {}, {}
    report = dict(arms=info, reads={}, failed={})
    for (repeat, arm), rows, problem in done:
        if problem:
            report["failed"][f"{arm}-r{repeat}"] = problem
            continue
        strict.setdefault(arm, {})[repeat] = {r["id"]: r["right"] for r in rows}
        right.setdefault(arm, {})[repeat] = {
            r["id"]: r["right"] or r["kind"] != "find" and notation(by_id[r["id"]]["answer"], r["value"]) for r in rows}
        report["reads"][f"{arm}-r{repeat}"] = dict(score=trial.score(rows), answers=sorted(rows, key=lambda r: r["id"]))
    report.update(comparison_strict=compare(strict), comparison=compare(right))
    report["right"] = {name: {arm: ["".join(str(int(row[q["id"]])) for q in questions) for _, row in sorted(reps.items())]
                              for arm, reps in table.items()} for name, table in (("strict", strict), ("tolerant", right))}
    (OUT / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    for name in ("comparison_strict", "comparison"):
        for pair, row in report[name].items():
            print(name, pair, row)
    print(f"spent ${call.spent():.3f} at assumed rates")


if __name__ == "__main__":
    main()
