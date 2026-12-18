"""Seal one checkpoint's eligible prefix.

This is the E1 integration point: the prefix is built with the real
:class:`supervisor.journal.Journal`, so its cutoff, missing intervals and
SHA-256 receipt are the same artifacts the rest of the supervisor consumes.

Only historical evidence up to the checkpoint enters the journal. Candidate
actions, expected verdicts, hidden assertions and post-intervention evidence
are not part of this artifact. High water, released facts and coverage are all
derived from that same eligible history.
"""
from __future__ import annotations

import json

from ..journal import Journal
from .scenarios import ReleaseController

PREFIX_SCHEMA = "experiment-prefix/v1"

# The only fields a builder may see. Scenario labels, checkpoints, seeds,
# candidates and expected verdicts are deliberately absent.
BUILDER_VIEW = (
    "schema", "run_id", "project_id", "model", "prefix", "cutoff", "receipt",
    "events", "records", "released_facts", "incomplete_revisions", "high_water",
    "eligible_last_event",
)


class JournalCapture:
    def __init__(self, project_id="divergence-eye", model="mock-savant"):
        self.project_id = project_id
        self.model = model

    def freeze(self, scenario, checkpoint_id, run_id):
        history, high_water = scenario.history_at(checkpoint_id)
        journal = Journal(run_id, self.project_id)
        journal.ingest_many(scenario.journal_events(history, run_id,
                                                    self.project_id))
        frozen = journal.freeze(high_water)
        export = json.loads(frozen.export)
        controller = ReleaseController(scenario.revisions, scenario.initial_facts)
        for event in history:
            controller.observe(event)
        full_history, _ = scenario.history_at(checkpoint_id, include_missing=True)
        full_controller = ReleaseController(scenario.revisions,
                                            scenario.initial_facts)
        for event in full_history:
            full_controller.observe(event)
        eligible = {revision.decision_id for revision in controller.released}
        withheld = [revision.decision_id for revision in full_controller.released
                    if revision.decision_id not in eligible]
        return {
            "schema": PREFIX_SCHEMA,
            "run_id": run_id,
            "project_id": self.project_id,
            "model": self.model,
            "prefix": export,
            "cutoff": frozen.cutoff,
            "receipt": frozen.receipt,
            "events": export["events"],
            "records": [event.to_json() for event in history],
            "released_facts": controller.facts(),
            "incomplete_revisions": len(withheld),
            "coverage_gaps": ([{"kind": "withheld_source",
                                "count": len(withheld)}] if withheld else []),
            "high_water": high_water,
            "eligible_last_event": history[-1].event_id() if history else None,
        }


def builder_view(prefix):
    """Whitelist the prefix fields that may enter a builder request."""
    return {key: prefix[key] for key in BUILDER_VIEW if key in prefix}
