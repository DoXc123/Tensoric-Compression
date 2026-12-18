"""L4 direct reading of public structured archives. Independent of discovery scores."""
from itertools import islice
from pathlib import Path
import random

from competition.context_scale import archive_rows, fingerprint, journal_rows, pairs, restore
from .competition_live import logged, string
from .opencode_live import Halt, Invalid, load, save

FIXTURES = Path(__file__).resolve().parents[2] / "competition/context-preflight.json"
SIZES = (300000, 3000000, 8000000, 4800000, 1000000, 2000000)
WIDTHS = (128000, 256000, 512000, 1000000, 2000000, 3200000)
TASK = """Read the supplied service policy records. Return only JSON
{"answers":[[service,check,production_limit,preview_limit,production_source,preview_source]]}.
Use zero-based check positions. Supply null for both limit and source when a scope is
absent from this packet. Preserve question order. Return integers, no explanation."""
RAW = """Each row contains owner, worker role, service, scope and a 48-number vector.
Original production source = service + 1. Preview source = service + 1 + service count."""
PACKED = """The header gives service count. Each later row holds service, original
production source, preview source, production node, preview bit mask, replacement values.
An integer 0 leading a production node is a marker, followed by 48 limits. A string "0"
instead refers to the previous even service's vector. Apply the following zero-based
dictionary edits to that vector before using it. In preview, bits 0 through 47 of the
mask identify replaced positions. Apply replacements in ascending set-bit order."""


def prepare(row):
    n = row["services"]
    services = [item for pair in islice(pairs(731905, 48, row["shared_fields"], 3), n//2)
                for item in pair]
    source = [journal_rows(i, *service)[j] for j in (0, 1)
              for i, service in enumerate(services)]
    if fingerprint(source) != row["source_sha256"]:
        raise Halt("fixture drift")
    gold = []
    for i in [1, n//2 | 1, n-1]:
        a, b = services[i]
        for changed in (True, False):
            k = next(k for k in range(48) if (a[k] != b[k]) == changed)
            gold.append([i, k, a[k], b[k], i+1, i+1+n])
    return services, source, gold


def ask(c, job, n, rows, gold, packed=False, width=3200000):
    questions = [r[:2] for r in gold]
    prompt = (TASK + "\n" + (PACKED if packed else RAW) +
              f"\nService count: {n}\nQuestions: {string(questions)}\nRecords:\n" +
              "".join(rows) + "\nQuestions: " + string(questions))
    answers = c.call(job, prompt, width, 24576)["answers"]
    if not isinstance(answers, list) or [a[:2] for a in answers] != questions or any(
            len(a) != 6 or any(v is not None and type(v) is not int for v in a)
            for a in answers):
        raise Invalid("invalid probe schema")
    return answers


def compare_scale(c, row, results):
    n = row["services"]
    base = f'{row["target"]}-{row["shared_fields"]}'
    services, raw, gold = prepare(row)
    save(c.root / "keys" / (base + ".json"), gold)
    hits = sorted({source - 1 for answer in gold for source in answer[-2:]})
    retrieved = [raw[i] for i in hits]

    def grade(answers):
        return {"correct":sum(a == b for a,b in zip(answers,gold)),
                "total":len(gold), "answers":answers, "source":row["source_sha256"]}

    def raw_read(width, key):
        ends = row["widths"][str(width)]["packet_ends"]
        start = 0
        merged = [a[:2]+[None]*4 for a in gold]
        for index, end in enumerate(ends):
            reply = ask(c, f"{key}-{index}", n, raw[start:end], gold, width=width)
            for output, answer in zip(merged,reply):
                for val, ref in ((2,4),(3,5)):
                    if answer[ref] is not None:
                        if not start < answer[ref] <= end or output[ref] is not None:
                            raise Invalid("citation outside packet or duplicate source")
                        output[val], output[ref] = answer[val], answer[ref]
            start = end
        return {**grade(merged), "packets":len(ends), "width":width}

    def compact(codec, key):
        archive = list(archive_rows(services, codec))
        spec = row["archives"][codec]
        if fingerprint(archive) != spec["sha256"] or restore(archive) != raw:
            raise Halt("archive integrity failure")
        if not spec["fits"]:
            return {"feasible":False, "tokens":spec["tokens"], "fits":[]}
        return {**grade(ask(c,key,n,archive,gold,True)), "feasible":True,
                "tokens":spec["tokens"], "local_fit_caps":spec["fits"]}

    methods = ["plain", "tensoric", "retrieval", "raw"]
    random.Random(731905 + row["target"]).shuffle(methods)
    for method in methods:
        key = base+"-"+method
        if method == "raw":
            logged(c,results,key,lambda:raw_read(3200000,key))
        elif method == "retrieval":
            logged(c,results,key,lambda:grade(ask(c,key,n,retrieved,gold)))
        else:
            logged(c,results,key,lambda:compact(method,key))
    # Compare identical sources at all six widths, including overflow histories.
    # Run larger caps first so each profile reaches the wide baselines early.
    for cap in reversed(WIDTHS[:-1]):
        key = f"{base}-raw-{cap}"
        logged(c,results,key,lambda:raw_read(cap,key))


def run(c):
    fixtures = load(FIXTURES)["runs"]
    results = {}
    for size in SIZES:
        for row in fixtures:
            if row["target"] == size:
                c.check()
                compare_scale(c,row,results)
    return results
