"""Two independent live Savant reviews of the six development questions.

Each review runs in its own isolated, tool-disabled OpenCode session through the
metered campaign. No request is retried for accuracy and no uncertain dispatch is
resent. This does not send the private corpus manifest or any reviewer output to
another reviewer.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import threading

from competition.semantic import experiment as ex
from competition.semantic import register as reg
from supervisor.experiment.opencode_live import (Campaign, Halt, Invalid, MODEL,
                                                 load, now, save)
from supervisor.contracts import digest

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
CORPUS = BASE / "runs/semantic-development"
QUESTIONS = HERE / "questions.json"
DEFAULT_ROOT = BASE / "runs/semantic-reviews-20261217"
CAP = 128_000
OUTPUT = 16_384

REVIEWER = """Use only the supplied articles. For each question state the narrowest justified answer
and mark it supported, contradicted or unresolved. Keep subparts separate. Cite each necessary
paragraph by document ID and zero-based index. List alternative sufficient passages, the
population, instrument version, scoring direction and one condition that would change your
conclusion. Record contradictory passages separately. Correlation or similar labels alone do not
license a conversion. If the evidence is insufficient, name the missing comparison. Return the
completed review form without reading other reviews."""

SCHEMA = """Return JSON only, matching:
{"reviews":[{"id":str,"decision":"supported|contradicted|unresolved","scope":str,
"supporting_spans":[str],"alternatives":[str],"population":str,"instrument_version":str,
"scoring_direction":str,"changes_conclusion":str,"rationale":str}]}
Every question id must appear exactly once. supporting_spans use "<document-id>.<index>"."""


def render_source(data, names=("A", "B", "C")):
    spans = data["spans"]
    papers = {p["id"]: p for p in data["papers"]}
    out = []
    for name in names:
        pid = data["documents"][name]["id"]
        paper = papers[pid]
        out.append(f"[{pid}] {paper['title']}")
        headings = {int(k): v for k, v in paper.get("sections", {}).items()}
        for index, paragraph in enumerate(paper["paragraphs"]):
            if index in headings:
                out.append(" / ".join(headings[index]))
            out.append(f"[{spans[pid][index]['id']}] {paragraph}")
        out.append("")
    return "\n".join(out)


def render_questions(questions):
    lines = []
    for group in questions["groups"]:
        for key in ("base", "twin", "control"):
            lines.append(f"[{group['id']}.{key}] {group['question'][key]}")
    return "\n".join(lines)


def prompt_for(data, questions):
    return (REVIEWER + "\n\nArticles:\n" + render_source(data)
            + "\n\nQuestions:\n" + render_questions(questions) + "\n\n" + SCHEMA + "\n")


def validate_review(reply, data):
    issues, rows = [], {}
    if not isinstance(reply, dict) or not isinstance(reply.get("reviews"), list):
        return ["reply is not a review form"], rows
    for item in reply["reviews"]:
        rid = item.get("id")
        if not isinstance(rid, str) or rid in rows:
            issues.append(f"bad or duplicate id {rid!r}")
            continue
        if item.get("decision") not in reg.VERDICTS:
            issues.append(f"{rid} has an invalid decision")
        spans = data["spans"]
        for citation in item.get("supporting_spans") or []:
            doc, _, index = str(citation).rpartition(".")
            try:
                index = int(index)
            except ValueError:
                issues.append(f"{rid} citation {citation!r} is malformed"); continue
            if doc not in spans or not 0 <= index < len(spans[doc]):
                issues.append(f"{rid} citation {citation!r} does not exist")
        rows[rid] = item
    return issues, rows


def run(root, reviewers, live):
    data = ex.corpus(CORPUS)
    questions = ex.resolve_refs(json.loads(QUESTIONS.read_bytes()), data)
    prompt = prompt_for(data, questions)
    plan = {"model": MODEL, "task": "independent semantic reviews",
            "stop_at_utc": None, "cap": CAP, "output": OUTPUT,
            "source_sha256": data["manifest"]["input_sha256"],
            "questions_sha256": digest(questions),
            "prompt_sha256": digest(prompt), "reviewers": reviewers}
    root = Path(root)
    campaign = Campaign(root, plan, live=live)
    thread = threading.Thread(target=campaign.pulse, daemon=True)
    thread.start()
    results, failures = {}, {}
    try:
        for n in range(1, reviewers + 1):
            job = f"review-{n}"
            try:
                reply = campaign.call(job, prompt, CAP, OUTPUT)
            except Invalid as exc:
                failures[job] = str(exc)
                campaign.update(status="review failed", reason=str(exc)[:200])
                continue
            issues, rows = validate_review(reply, data)
            save(root / f"{job}.json", {"reply": reply, "rows": rows, "issues": issues,
                                        "at": now()})
            results[job] = rows
            if issues:
                failures[job] = "; ".join(issues)
    finally:
        campaign.finished.set()
        thread.join()
        campaign.lock.close()
    summary = {"at": now(), "reviewers_requested": reviewers,
               "completed": sorted(results), "failures": failures,
               "counts": {k: len(v) for k, v in results.items()}}
    if len(results) == 2:
        left, right = (results[f"review-{n}"] for n in (1, 2))
        shared = sorted(set(left) & set(right))
        summary["agreement"] = {
            "questions": len(shared),
            "same_decision": sum(left[q].get("decision") == right[q].get("decision")
                                 for q in shared),
            "disagreements": [q for q in shared
                              if left[q].get("decision") != right[q].get("decision")]},
    save(root / "summary.json", summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--reviewers", type=int, default=2)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args(argv)
    summary = run(args.root, args.reviewers, live=not args.replay)
    print(json.dumps(summary, indent=2))
    return 0 if not summary["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
