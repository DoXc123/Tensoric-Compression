"""Paired Savant input limits. Default to an offline plan, never implicit live calls."""
from __future__ import annotations

import argparse
from copy import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import threading

from competition.context_scale import archive_rows, fingerprint, partition, restore
from competition.overnight import check_hold, inspect, now, rejected_over_cap, settled
from supervisor.contracts import digest, sha256_hex
from supervisor.experiment import scale_live as scale
from supervisor.experiment.opencode_live import (Campaign, Halt, Invalid, MODEL,
                                                  load, parse_reply, save)
from supervisor.provider import tiktoken_counter

BASE = Path(__file__).resolve().parents[1]
LAYOUTS = ("raw", "plain", "tensoric")


class ParallelCampaign(Campaign):
    """Share one run lock and STOP marker, but publish progress per worker."""
    def __init__(self, root, plan):
        super().__init__(root, plan, live=True)
        self.guard = threading.RLock()
        self.state.update(status="running", workers={})

    def heartbeat(self):
        with self.guard:
            super().heartbeat()

    def call(self, job, prompt, cap, output):
        # The relay runs in another thread. Carry its owning slot into callbacks.
        session = copy(self)
        session.slot = threading.current_thread().name
        return Campaign.call(session, job, prompt, cap, output)

    def update(self, **fields):
        with self.guard:
            if threading.current_thread() is threading.main_thread():
                return super().update(**fields)
            slot = getattr(self, "slot", threading.current_thread().name)
            worker = self.state["workers"].setdefault(slot, {})
            if "job" in fields:
                worker.clear()
            worker.update(fields, progress_at=now())
            self.heartbeat()


def parallel_pairs(rows, caps, layouts, campaign, reuse, workers):
    """Each worker owns one pair at a time. No packet can race its predecessor."""
    if not 1 <= workers <= 4:
        raise ValueError("use one to four workers")
    def run(task):
        row, layout = task
        try:
            campaign.check()
            campaign.update(status="preparing",job=f'{row["target"]}-{row["shared_fields"]}-{layout}')
            reader = Reader(campaign.root, campaign, reuse)
            pair, = compare([row], caps, [layout], campaign.counter, reader, reuse=bool(reuse))
            campaign.update(status="pair saved")
            return pair, reader.system_hash
        except BaseException:
            (campaign.root/"STOP").touch()
            raise

    tasks = [(r, layout) for r in rows for layout in layouts]
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="pair") as pool:
        results = list(pool.map(run, tasks))
    systems = {system for _,system in results if system is not None}
    if len(systems) != 1:
        raise Halt("inconsistent system prompts")
    return [pair for pair,_ in results], systems.pop()


def checkpoint(root, state, report=None):
    """Retain the last verified state separately from answers and billing evidence."""
    audit = inspect(root, True)
    if audit["issues"] or audit["pending"]:
        state = "needs reconciliation"
    data = {"at":now(), "status":state, "audit":audit,
            "plan_sha256":digest(load(root/"plan.json")),
            "arms":{p.name:digest(load(p)) for p in sorted((root/"arms").glob("*.json"))}}
    if report:
        data.update(summary=report["summary"], comparison_sha256=digest(report))
    save(root/"checkpoint.json",data)
    return state


def packets(row, services, raw, layout, cap, count, frozen=False):
    """Cover every record once. A differential reference never crosses a cut."""
    if layout == "raw":
        header, records, stride = [], raw, 1
    else:
        archive = list(archive_rows(services, layout))
        if (fingerprint(archive) != row["archives"][layout]["sha256"]
                or restore(archive) != raw):
            raise Halt("archive drift")
        header, records, stride = archive[:1], archive[1:], 2
    if frozen:
        # Reconstruct the existing raw sweep exactly, including its 32K reserve.
        if layout != "raw" or str(cap) not in row["widths"]:
            raise Halt("the overnight sweep only varies width on raw records")
        ends = row["widths"][str(cap)]["packet_ends"]
    else:
        # Leave room for tokenizer differences as well as the actual chat framing.
        reserve = max(min(32000, cap // 4), cap // 32)
        budget = cap - reserve - sum(map(count, header))
        sizes = [sum(map(count, records[i:i+stride])) for i in range(0, len(records), stride)]
        ends = [stride * k for k in partition(sizes, budget, 0)[0]]
    if not ends or ends[-1] != len(records):
        raise Halt("incomplete coverage")
    start = 0
    for end in ends:
        if not start < end <= len(records) or end % stride:
            raise Halt("bad packet boundary")
        yield start, end, header + records[start:end]
        start = end


def merge(outputs, answers, start, end, n, packed):
    for output, answer in zip(outputs, answers, strict=True):
        for value, ref in ((2, 4), (3, 5)):
            source = answer[ref]
            if source is None:
                if answer[value] is not None:
                    raise Invalid("value without citation")
                continue
            index = source - (n if packed and ref == 5 else 0)
            if not start < index <= end or output[ref] is not None:
                raise Invalid("citation outside packet or duplicate source")
            output[value], output[ref] = answer[value], source


class Reader:
    """Same request path for both widths, with read-only verification on replay."""
    def __init__(self, root, campaign=None, reuse=None):
        self.root, self.campaign = root, campaign
        self.reuse = reuse
        self.system_hash = None
        self.calls = []

    def call(self, job, prompt, cap, output):
        reused = self.reuse is not None and job.endswith(("-plain", "-tensoric"))
        folder = (self.reuse if reused else self.root)/"calls"/job
        item = {"job": job, "cap": cap, "prompt_sha256": digest(prompt), "reused":reused}
        self.calls.append(item)
        if self.campaign and not reused:
            try:
                self.campaign.call(job, prompt, cap, output)
            except (Invalid, json.JSONDecodeError):
                if not (folder/"provider.json").exists():
                    raise
        if (folder/"hold.json").exists():
            check_hold(folder)
            item["usage_unknown"] = True
            raise Invalid("held uncertain dispatch")
        if not (folder/"provider.json").exists():
            raise Halt("no completed provider receipt for " + job)
        try:
            return self.read(folder, prompt, cap, output, item)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise Halt("corrupt receipt for " + job) from exc

    def read(self, folder, prompt, cap, output, item):
        job = folder.name
        record, body = load(folder/"provider.json"), load(folder/"body.json")
        identity = digest([job, prompt, cap, output, MODEL])
        if (record["identity"] != identity or record["cap"] != cap
                or record["model"] != MODEL or body["model"] != MODEL
                or body["max_tokens"] != output or body["reasoning_effort"] != "low"
                or [m["role"] for m in body["messages"]] != ["system", "user"]
                or body["messages"][1]["content"] != prompt
                or record["request_sha256"] != digest(body) or not settled(folder, record)):
            raise Halt("unverified request or settlement for " + job)
        system = digest(body["messages"][0])
        if self.system_hash is not None and system != self.system_hash:
            raise Halt("system prompt changed between arms")
        self.system_hash = system
        usage = record["usage"]
        item.update(request_sha256=record["request_sha256"], seconds=record["seconds"],
                    local_input=record["measured_input"], input=usage["prompt_tokens"],
                    cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                    output=usage["completion_tokens"])
        if record["finish_reason"] == "length":
            if (record["max_output"] != output or max(item["input"],item["local_input"]) > cap
                    or item["output"] > output):
                raise Halt("truncated response outside verified limits for " + job)
            raise Invalid(f"truncated after {item['output']} generated tokens, usage settled")
        if rejected_over_cap(folder, record):
            raise Invalid("provider cap exceeded")
        entry = load(folder/"result.json")
        if (entry["identity"] != identity or digest(entry["response"]) != entry["response_sha256"]
                or any(entry["response"].get(k) != v for k,v in record.items())):
            raise Halt("OpenCode receipt mismatch for " + job)
        if max(item["input"], item["local_input"]) > cap or item["output"] > output:
            raise Invalid("cap exceeded")
        try:
            return parse_reply(record["content"])
        except json.JSONDecodeError as exc:
            raise Invalid("empty response" if not record["content"].strip()
                          else "invalid JSON response") from exc


def evaluate(reader, row, gold, layout, cap, parts, frozen=False, reuse=False):
    n = row["services"]
    key = f'{row["target"]}-{row["shared_fields"]}-{layout}'
    reuse_full = reuse and layout != "raw" and cap == 3200000 and len(parts) == 1
    if not reuse_full and (not frozen or cap != 3200000):
        key += f"-{cap}"
    result = {"cap":cap, "planned_calls":len(parts), "total":len(gold),
              "ends":[end for _,end,_ in parts], "reuse_full":reuse_full}
    if reader is None:
        return result
    reader.calls = []
    merged = [a[:2]+[None]*4 for a in gold]
    try:
        for i, (start, end, records) in enumerate(parts):
            job = key if reuse_full else f"{key}-{i}"
            answers = scale.ask(reader, job, n, records, gold, layout!="raw", cap)
            merge(merged, answers, start, end, n, layout!="raw")
        result.update(status="completed", answers=merged,
                      correct=sum(a == b for a,b in zip(merged, gold, strict=True)))
    except (Invalid, KeyError, TypeError, IndexError) as exc:
        # An invalid packet invalidates the group. Never score a partial merge.
        result.update(status="failed", correct=0, error=str(exc)[:240])
    calls = reader.calls
    result.update(calls=calls, max_input=max((c.get("input",0) for c in calls),default=0),
                  usage_incomplete=any("input" not in c for c in calls))
    for k in ("input","output","cached","seconds"):
        result[k] = round(sum(c.get(k,0) for c in calls),3)
    return result


def compare(rows, caps, layouts, count, reader=None, frozen=False, reuse=False):
    comparisons = []
    for row in rows:
        services, raw, gold = scale.prepare(row)
        for layout in layouts:
            arms = {}
            order = list(caps)
            random.Random(731905 + row["target"] + row["shared_fields"]).shuffle(order)
            for cap in order:
                parts = list(packets(row, services, raw, layout, cap, count, frozen))
                arms[cap] = evaluate(reader, row, gold, layout, cap, parts, frozen, reuse)
                if reader and reader.campaign:
                    name = f'{row["target"]}-{row["shared_fields"]}-{layout}-{cap}.json'
                    save(reader.root/"arms"/name, arms[cap])
            narrow, wide = [arms[cap] for cap in caps]
            pair = dict(target=row["target"], shared_fields=row["shared_fields"],
                        layout=layout, source_sha256=row["source_sha256"], gold=gold,
                        capped=narrow, wide=wide)
            if reader is not None:
                pair["wide_minus_capped"] = wide["correct"]-narrow["correct"]
                pair["both_completed"] = narrow["status"]==wide["status"]=="completed"
            comparisons.append(pair)
    return comparisons


def summary(pairs):
    """Keep aborted groups in scheduled scores. Compare time on complete pairs only."""
    completed = [p for p in pairs if p["both_completed"]]
    data = {"scheduled_pairs":len(pairs), "completed_pairs":len(completed)}
    for arm in ("capped", "wide"):
        data[arm] = {
            "correct":sum(p[arm]["correct"] for p in pairs),
            "scheduled":sum(p[arm]["total"] for p in pairs),
            "matched_correct":sum(p[arm]["correct"] for p in completed),
            "matched_total":sum(p[arm]["total"] for p in completed),
            "matched_calls":sum(len(p[arm]["calls"]) for p in completed),
            "matched_seconds":round(sum(p[arm]["seconds"] for p in completed),3),
            "matched_input":sum(p[arm]["input"] for p in completed),
            "matched_output":sum(p[arm]["output"] for p in completed)}
    return data


def check_scale(root):
    saved = load(root/"plan.json")
    if (saved.get("stage") != "L4 structured direct reading" or saved["model"] != MODEL
            or saved["fixtures"] != sha256_hex(scale.FIXTURES.read_bytes())
            or saved["prompts"] != digest([scale.RAW, scale.PACKED, scale.TASK])):
        raise Halt("frozen sweep mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capped", type=int, default=128000)
    parser.add_argument("--wide", type=int, default=3200000)
    parser.add_argument("--workers", type=int, choices=range(1,5), default=4,
                        help="maximum concurrent live calls, default 4")
    parser.add_argument("--sizes", type=int, nargs="+", choices=scale.SIZES, default=[300000,3000000])
    parser.add_argument("--layouts", nargs="+", choices=LAYOUTS, default=["raw"])
    parser.add_argument("--reuse-scale", type=Path,
                        help="reuse verified whole 3.2M archive calls from this scale directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay", type=Path, help="existing scale or paired run directory")
    mode.add_argument("--live", type=Path, help="new directory under runs/ for real Savant calls")
    args = parser.parse_args()
    caps = [args.capped, args.wide]
    if not 8192 <= caps[0] < caps[1] <= 3200000:
        parser.error("require 8192 <= capped < wide <= 3200000 input tokens")
    if len(set(args.layouts)) != len(args.layouts):
        parser.error("duplicate layouts")
    fixtures = load(scale.FIXTURES)["runs"]
    rows = [row for row in fixtures if row["target"] in args.sizes]
    plan = dict(stage="paired-widths-v1", model=MODEL, caps=caps, layouts=args.layouts,
                sizes=sorted(set(args.sizes)), fixtures=digest(fixtures), stop_at_utc=None,
                prompts=digest([scale.TASK, scale.RAW, scale.PACKED]), output_per_call=24576)
    reuse = args.reuse_scale.resolve() if args.reuse_scale else None
    if args.replay and not reuse:
        previous = load(args.replay/"plan.json").get("reuse_scale")
        if previous:
            reuse = Path(previous)
    if reuse:
        if "raw" in args.layouts or args.wide != 3200000:
            parser.error("--reuse-scale requires archive layouts and a 3200000 wide cap")
        check_scale(reuse)
        plan["reuse_scale"] = str(reuse)
    frozen = False
    campaign = reader = None
    if args.replay:
        root = args.replay.resolve()
        saved = load(root/"plan.json")
        frozen = saved.get("stage") == "L4 structured direct reading"
        if frozen:
            check_scale(root)
        elif saved != plan:
            raise Halt("paired plan differs from replay settings")
        reader = Reader(root,reuse=reuse)
    if args.live:
        if reuse:
            state = inspect(reuse, True)
            if (state["active"] or state["issues"] or state["pending"] or state["stopped"]
                    or (reuse.parent/"STOP").exists() or not state["status"].startswith("complete")):
                raise Halt("wait for a verified completed scale run")
        root = args.live.resolve()
        if not root.is_relative_to(BASE/"runs") or root.exists():
            parser.error("choose an unused directory under runs/")
        root.mkdir(parents=True, mode=0o700)
        campaign = ParallelCampaign(root, plan)
        pulse = threading.Thread(target=campaign.pulse,daemon=True)
        pulse.start()
    completed = None
    try:
        if campaign:
            pairs, system = parallel_pairs(rows,caps,args.layouts,campaign,reuse,args.workers)
        else:
            count = None if frozen else tiktoken_counter()
            pairs = compare(rows,caps,args.layouts,count,reader,frozen,bool(reuse))
            system = reader.system_hash if reader else None
        report = {"mode":"live" if campaign else "replay" if reader else "plan",
                  "plan":plan, "frozen_sweep":frozen, "comparisons":pairs}
        if reader or campaign:
            report["system_sha256"] = system
            report["summary"] = {name:summary([p for p in pairs if p["layout"] == name])
                                 for name in args.layouts}
        else:
            arms = [p[a] for p in pairs for a in ("capped","wide")]
            report["planned_new_calls"] = sum(a["planned_calls"] for a in arms if not a["reuse_full"])
            report["planned_reused_calls"] = sum(a["reuse_full"] for a in arms)
        if campaign:
            report["workers"] = args.workers
            save(root/"comparison.json",report)
            completed = report
            campaign.update(status="complete" if all(p["both_completed"] for p in pairs)
                            else "complete with failures")
        print(json.dumps(report,indent=2))
    except BaseException as exc:
        if campaign:
            (root/"STOP").touch()
            campaign.update(status="halted",reason=type(exc).__name__)
        raise
    finally:
        if campaign:
            campaign.finished.set()
            pulse.join()
            campaign.lock.close()
            state = checkpoint(root, campaign.state["status"], completed)
            if completed and state == "needs reconciliation":
                (root/"STOP").touch()
                raise Halt("check checkpoint.json before accepting results")


if __name__ == "__main__":
    main()
