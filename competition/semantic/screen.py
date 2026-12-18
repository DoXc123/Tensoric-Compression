"""Reproducible development diagnostics. Semantic adjudication stays with a person."""
import argparse
import json
from pathlib import Path

from competition.semantic import audit, experiment as ex, pilot, review_live
from supervisor.contracts import digest
from supervisor.experiment.opencode_live import parse_reply, save


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def check_transfers(answer, eligible):
    transfers = answer.get("transfers")
    pairs = answer.get("limitations")
    well_formed = (isinstance(transfers, list) and all(nonempty(t) for t in transfers)
                   and len(transfers) == len(set(transfers)))
    predicted = set(transfers) if well_formed else set()
    truth = set(eligible)
    tp = len(predicted & truth)
    explained = (isinstance(pairs, dict) and set(pairs) == {"A-B", "A-C", "B-C"}
                 and all(nonempty(v) for v in pairs.values()))
    return dict(present=well_formed, pair_limitations_present=explained,
                exact=well_formed and predicted == truth,
                precision=tp / len(predicted) if predicted else None,
                recall=tp / len(truth) if truth and well_formed else None,
                extra=sorted(predicted - truth), missing=sorted(truth - predicted))


def screen_group(group, answers, visible):
    """Check structure, verdict, and one visible reference per required evidence clause."""
    rows = {}
    for key in group["question"]:
        row = answers.get(key)
        row = row if isinstance(row, dict) else {}
        refs = row.get("citations")
        valid = isinstance(refs, list) and bool(refs) and all(nonempty(r) for r in refs)
        cited = set(refs) if valid else set()
        missing = [opts for opts in group["required"][key] if not cited.intersection(opts)]
        checks = dict(verdict_matches=row.get("verdict") in group["acceptable"][key],
                      citations_visible=valid and cited <= visible, covers_key=not missing,
                      scope_present=nonempty(row.get("scope")),
                      rationale_present=nonempty(row.get("rationale")))
        details = dict(missing=missing, unavailable=sorted(cited-visible))
        if key == "base" and group.get("exhaustive"):
            tr = check_transfers(row, group["eligible"])
            details["transfer_check"] = tr
            checks["transfer_set_and_limitations"] = tr["exact"] and tr["pair_limitations_present"]
        rows[key] = dict(**details, **checks, passed_screen=all(checks.values()))
    return dict(decisions=rows, passed_screen=all(r["passed_screen"] for r in rows.values()))


def receipt(root, job, plan):
    saved = ex.read_json(root / "calls" / job / "result.json")
    response = saved["response"]
    body = ex.read_json(root / "calls" / job / "body.json")
    prompt = body["messages"][-1]["content"]
    target = plan["jobs"][job] if "jobs" in plan else plan
    identity = digest([job, prompt, plan["cap"], plan["output"], plan["model"]])
    if (digest(prompt) != target["prompt_sha256"] or saved["identity"] != identity
            or response["identity"] != identity or response["model"] != plan["model"]
            or digest(body) != response["request_sha256"]
            or digest(response) != saved["response_sha256"]):
        raise ValueError(f"{job} receipt mismatch")
    return response


def sensitivity(data, revised, root):
    """Keep the original wording, decisions and support citations. Never pool alternatives."""
    plan = ex.read_json(root / "plan.json")
    old = ex.resolve_refs(ex.read_json(review_live.QUESTIONS), data)
    if (digest(old) != plan["questions_sha256"]
            or plan["source_sha256"] != data["manifest"]["input_sha256"]):
        raise ValueError("review plan changed")
    old_groups = {g["id"]: g for g in old["groups"]}
    report = {}
    visible = {s["id"] for name in "ABC" for s in data["spans"][data["documents"][name]["id"]]}
    for job in ("review-1", "review-2"):
        reply = parse_reply(receipt(root, job, plan)["content"])
        issues, answers = review_live.validate_review(reply, data)
        if issues or answers != ex.read_json(root / f"{job}.json")["rows"]:
            raise ValueError("review mismatch")
        rows, excluded = {}, []
        for g in revised["groups"]:
            orig = old_groups[g["id"]]
            for k, text in g["question"].items():
                rid = g["id"] + "." + k
                if orig["question"][k] != text:
                    excluded.append(rid)
                    continue
                a = answers[rid]
                refs = set(a["supporting_spans"])
                valid = bool(refs) and refs <= visible
                def meets(group):
                    return (valid and a["decision"] in group["acceptable"][k]
                            and audit.covered(group["required"][k], refs))
                rows[rid] = dict(original=meets(orig), revised=meets(g))
        report[job] = dict(unchanged=len(rows), excluded=excluded, decisions=rows,
                           **{key: sum(r[key] for r in rows.values()) for key in ("original", "revised")})
    return report


def analyze(root, data, questions):
    plan = ex.read_json(root / "plan.json")
    if (digest(questions) != plan["questions_sha256"]
            or data["manifest"]["input_sha256"] != plan["source_sha256"]
            or data["manifest"]["spans_sha256"] != plan["spans_sha256"]):
        raise ValueError("pilot input changed")
    groups = {g["id"]: g for g in questions["groups"]}
    results, totals = {}, {}
    for job, spec in plan["jobs"].items():
        gid, arm = job.split("-")
        response = receipt(root, job, plan)
        visible = (set(spec["supplied_spans"]) if arm == "supplied" else
                   {s["id"] for d in spec["documents"] for s in data["spans"][d]})
        outcome = screen_group(groups[gid], parse_reply(response["content"]), visible)
        usage = response["usage"]
        inp, out = usage["prompt_tokens"], usage["completion_tokens"]
        cached = usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)
        cost = (inp-cached)*ex.INPUT_RATE + cached*ex.CACHED_RATE + out*ex.OUTPUT_RATE
        metrics = dict(input=inp, output=out, cached=cached, usd=round(cost, 8),
                       seconds=response["seconds"], groups=int(outcome["passed_screen"]),
                       decisions=sum(r["passed_screen"] for r in outcome["decisions"].values()),
                       verdicts=sum(r["verdict_matches"] for r in outcome["decisions"].values()),
                       valid_citations=sum(r["citations_visible"] for r in outcome["decisions"].values()))
        results[job] = dict(**outcome, metrics=metrics, response_sha256=digest(response))
        total = totals.setdefault(arm, {})
        for k, v in metrics.items():
            total[k] = round(total.get(k, 0) + v, 8)
    return dict(primary_score=None, status="development screen only, human review pending",
                jobs=results, totals=totals, plan_sha256=digest(plan))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=pilot.ROOT)
    parser.add_argument("--reviews-only", action="store_true")
    args = parser.parse_args()
    data = ex.corpus(ex.DEFAULT_CORPUS)
    questions = ex.resolve_refs(ex.read_json(pilot.KEY), data)
    old = sensitivity(data, questions, review_live.DEFAULT_ROOT)
    save(args.root / "sensitivity.json", old)
    print(json.dumps(old, indent=2))
    if not args.reviews_only:
        report = analyze(args.root, data, questions)
        save(args.root / "comparison.json", report)
        print(json.dumps(report["totals"], indent=2))


if __name__ == "__main__":
    main()
