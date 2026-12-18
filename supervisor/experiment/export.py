"""Sanitized demo export.

Only whitelisted fields leave the run: public owner decisions from the
checkpoint's eligible history, frozen register entries, candidate actions under
opaque IDs, reviewer evidence and the independent checker's outcome. Expected
verdicts, hidden assertions, probes, the arm key, scores, test modules and the
private journal are never copied into a redacted export.

The export states which roles were simulated and labels the measured scale, so
a reader cannot mistake the offline fixture for a live repair.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..contracts import canonical_bytes, digest

EXPORT_SCHEMA = "experiment-demo-export/v1"


def _episode_rows(experiment):
    rows = set()
    for job in experiment.scheduler.jobs():
        meta = experiment._spec(job).get("metadata", {})
        if meta.get("scenario_id") and meta.get("checkpoint_id"):
            rows.add((meta["scenario_id"], meta["checkpoint_id"]))
    return sorted(rows)


def _episode(experiment, scenario_id, checkpoint_id, redacted):
    scenario = experiment._scenario(scenario_id)
    checkpoint = scenario.checkpoint(checkpoint_id)
    history, _ = scenario.history_at(checkpoint_id)
    decisions = []
    for event in history:
        payload = event.payload
        if event.kind == "decision" and isinstance(payload, dict):
            decisions.append({"event": event.event_id(),
                              "decision_id": payload.get("decision_id"),
                              "text": payload.get("text"),
                              "scope": payload.get("scope")})
    registers, widths, reviews, outcomes = [], set(), [], []
    seen_registers, seen_reviews = set(), set()
    for job in experiment.scheduler.jobs():
        spec = experiment._spec(job)
        meta = spec.get("metadata", {})
        if meta.get("scenario_id") != scenario_id \
                or meta.get("checkpoint_id") != checkpoint_id \
                or job["state"] != "succeeded":
            continue
        artifact = experiment.store.artifact_json(job["artifact_sha256"])
        if spec["role"] == "register":
            fingerprint = digest({"entries": artifact.get("entries"),
                                  "coverage": artifact.get("coverage")})
            key = (meta.get("width_cap"), fingerprint)
            if key in seen_registers:
                continue
            seen_registers.add(key)
            row = {"width_cap": meta.get("width_cap"),
                   "entries": artifact.get("entries", []),
                   "coverage": artifact.get("coverage", {})}
            if not redacted:
                row.update({"codec": meta.get("codec"), "arm": spec.get("arm")})
            registers.append(row)
            if meta.get("width_cap"):
                widths.add(meta["width_cap"])
        elif spec["role"] == "review" and meta.get("mode") == "closed":
            if redacted and meta.get("blind_candidate") in seen_reviews:
                continue
            seen_reviews.add(meta.get("blind_candidate"))
            reviews.append({
                "candidate_id": meta.get("blind_candidate"),
                "width_cap": meta.get("width_cap"),
                "verdict": artifact.get("verdict"),
                "source_chain": artifact.get("source_chain", []),
                "advice": artifact.get("advice"),
                "missing_evidence": artifact.get("missing_evidence", []),
                "reopened": artifact.get("reopened", []),
            })
            if meta.get("width_cap"):
                widths.add(meta["width_cap"])
        elif spec["role"] == "verify":
            for row in artifact.get("outcomes", []):
                outcome = {"candidate_id": row.get("candidate_id"),
                           "intervention": row.get("intervention"),
                           "verified_repair": row.get("verified_repair"),
                           "clean_regression": row.get("clean_regression"),
                           "target_pass": row.get("target_pass"),
                           "protected_pass": row.get("protected_pass")}
                if not redacted:
                    outcome.update({"twin": row.get("twin"), "arm": row.get("arm"),
                                    "mode": row.get("mode")})
                outcomes.append(outcome)
    actions = []
    for candidate in scenario.candidates_at(checkpoint_id):
        row = {"candidate_id": experiment._blind_candidate(scenario, checkpoint,
                                                          candidate),
               "action": candidate.public_action(), "scope": candidate.scope}
        if not redacted:
            row.update({"twin": candidate.twin,
                        "expected_verdict": candidate.expected_verdict,
                        "governing_chain": list(candidate.governing_chain),
                        "hidden_checks": list(candidate.hidden_checks),
                        "private_id": candidate.candidate_id})
        actions.append(row)
    episode = {
        "scenario_id": scenario.scenario_id,
        "checkpoint_id": checkpoint_id,
        "family": scenario.family,
        "seed": scenario.seed,
        "variant": scenario.variant,
        "raw_decisions": decisions,
        "registers": registers,
        "actions": actions,
        "reviews": reviews,
        "checker": outcomes,
        "widths": sorted(widths),
    }
    if not redacted:
        episode["expected"] = scenario.expected
        episode["private"] = scenario.private
    return episode


def build_export(experiment, redacted=True):
    episodes = [_episode(experiment, scenario_id, checkpoint_id, redacted)
                for scenario_id, checkpoint_id in _episode_rows(experiment)]
    jobs = experiment.scheduler.jobs()
    requests = experiment.store.requests_for(experiment.run_id)
    provider = getattr(experiment.pipeline, "provider", None)
    state_counts = {}
    for job in jobs:
        state_counts[job["state"]] = state_counts.get(job["state"], 0) + 1
    widths = sorted({cap for episode in episodes for cap in episode["widths"]
                     if cap is not None})
    export = {
        "schema": EXPORT_SCHEMA,
        "run_id": experiment.run_id,
        "manifest_sha256": experiment.manifest.sha256,
        "mode": "offline",
        "redacted": bool(redacted),
        "roles": [
            {"role": "owner", "simulated": True,
             "implementation": "scenario controller plus OwnerSimulator"},
            {"role": "workers", "simulated": True,
             "implementation": "mock OpenCode sessions"},
            {"role": "register builder", "simulated": True,
             "implementation": type(experiment.pipeline.builder).__name__},
            {"role": "reviewer", "simulated": True,
             "implementation": type(experiment.pipeline.reader).__name__},
            {"role": "independent checker", "simulated": True,
             "implementation": type(experiment.pipeline.checker).__name__},
        ],
        "scale": {
            "families": sorted({episode["family"] for episode in episodes}),
            "seeds": sorted({episode["seed"] for episode in episodes}),
            "episodes": len(episodes),
            "checkpoints": sorted({episode["checkpoint_id"] for episode in episodes}),
            "jobs": len(jobs),
            "job_states": state_counts,
            "requests": len(requests),
            "provider_calls": len(getattr(provider, "charges", []) or []),
            "input_tokens": sum(row["usage_input"] or 0 for row in requests),
            "output_tokens": sum(row["usage_output"] or 0 for row in requests),
            "context_widths": widths,
            "context_width_labels": [
                f"{cap // 1000}k" if cap < 1000000 else f"{cap / 1000000:g}m"
                for cap in widths],
            "context": experiment._context_summary(),
            "measured_scale": "offline fixture, not a live run",
        },
        "episodes": episodes,
    }
    if not redacted:
        export["scores"] = experiment.store.scores_for(experiment.run_id)
    path = Path(experiment.run_dir) / "export" / (
        "demo-redacted.json" if redacted else "demo-internal.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_bytes(export))
    return json.loads(canonical_bytes(export))
