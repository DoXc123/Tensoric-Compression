"""Rotate the three probed service pairs in the frozen 1M high-overlap archive."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import threading

from competition.compare_widths import Reader, check_scale
from competition.context_scale import archive_rows, fingerprint, restore
from supervisor.contracts import digest
from supervisor.experiment import scale_live as scale
from supervisor.experiment.opencode_live import Campaign, Invalid, MODEL, load, save
from supervisor.provider import tiktoken_counter

RUNS = Path(__file__).resolve().parents[1] / "runs"
STAGE = RUNS / "load-20261217.JM9vNyCl/scale"
ROOT = RUNS / "recommendations-20261217/position"
PROFILE = "1000000-43"
CAP = 600000
OUTPUT = 24576


@contextmanager
def session(root, plan, live):
    if not live:
        if load(root/"plan.json") != plan:
            raise ValueError("frozen plan changed")
        yield Reader(root)
        return
    c = Campaign(root, plan, live=True)
    thread = threading.Thread(target=c.pulse, daemon=True)
    thread.start()
    try:
        yield Reader(root, campaign=c)
    finally:
        c.finished.set()
        thread.join()
        c.lock.close()


def rotate(lines, ids, offset):
    """Move intact neighbor pairs without renumbering services or source IDs."""
    out = list(lines)
    if len(set(ids)) != 3 or not all(i % 2 and 0 < i < len(lines)-1 for i in ids):
        raise ValueError("expected three distinct second members")
    for slot, service in enumerate(ids):
        dest = ids[(slot+offset)%3]
        out[dest:dest+2] = lines[service:service+2]
    return out


def evaluate(answers, gold, ids, offset, peers):
    results = []
    for a,g in zip(answers,gold,strict=True):
        i = (ids.index(g[0])+offset)%3
        neighbor = peers[g[0], g[1]]
        results.append(dict(service=g[0], check=g[1], location=("early","middle","late")[i],
                            correct=a==g, expected=g, actual=a, neighbor=neighbor,
                            wrong_neighbor_values=a[2:4]!=g[2:4] and a[2:4]==neighbor))
    return results


def prepare():
    check_scale(STAGE)
    row = next(r for r in load(scale.FIXTURES)["runs"]
               if f'{r["target"]}-{r["shared_fields"]}' == PROFILE)
    services, raw, gold = scale.prepare(row)
    ids = list(dict.fromkeys(g[0] for g in gold))
    peers = {(s,k): [values[k] for values in services[s-1]] for s,k,*_ in gold}
    count = tiktoken_counter()
    reader = Reader(STAGE)
    baseline, jobs = {}, {}
    for layout in ("plain","tensoric"):
        lines = list(archive_rows(services,layout))
        if restore(lines)!=raw or fingerprint(lines)!=row["archives"][layout]["sha256"]:
            raise ValueError("archive drift")
        original = scale.ask(reader, PROFILE+"-"+layout, len(services), lines, gold, True)
        baseline[layout+"-0"] = evaluate(original,gold,ids,0,peers)
        for offset in (1,2):
            shifted = rotate(lines,ids,offset)
            if rotate(shifted,ids,-offset)!=lines:
                raise ValueError("pair corruption")
            jobs[f"{layout}-{offset}"] = shifted
    order = ["plain-1","tensoric-2","tensoric-1","plain-2"]
    plan = dict(task="position rotation", model=MODEL, stop_at_utc=None, profile=PROFILE,
                services=len(services), probes=[g[:2] for g in gold], cap=CAP, output=OUTPUT,
                instructions=digest([scale.TASK,scale.PACKED]), order=order,
                baseline=digest(baseline), max_new_usd=4*(CAP*.1+OUTPUT*.5)/1e6,
                jobs={k:dict(hash=fingerprint(v),tokens=count("".join(v))) for k,v in jobs.items()})
    if max(j["tokens"] for j in plan["jobs"].values()) > CAP-4000:
        raise ValueError("insufficient input reserve")
    return plan, jobs, baseline, gold, ids, peers


def run(live=False,replay=False):
    plan, jobs, results, gold, ids, peers = prepare()
    print(json.dumps(plan),flush=True)
    if not (live or replay):
        return
    with session(ROOT,plan,live) as c:
        for name in plan["order"]:
            try:
                reply = scale.ask(c,name,plan["services"],jobs[name],gold,True,CAP)
                results[name] = evaluate(reply,gold,ids,int(name[-1]),peers)
            except (Invalid, ValueError, KeyError, TypeError, IndexError) as exc:
                results[name] = dict(failure=str(exc))
            print(name,results[name],flush=True)
            if live:
                save(ROOT/"scores.json",results)
        if live:
            c.campaign.update(status="complete")
        elif results != load(ROOT/"scores.json"):
            raise ValueError("scores changed")
    return results


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--live",action="store_true")
    mode.add_argument("--replay",action="store_true")
    run(**vars(parser.parse_args()))
