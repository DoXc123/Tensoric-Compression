"""Shared fixtures for the experiment tests (not collected by unittest)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def example_plan():
    return json.loads((ROOT / "competition/pilot.example.json").read_bytes())


def tiny_plan(families=("rename-and-revoke",), seeds=(41,), missing=False,
              context_caps=None, targets=None, twins=None):
    plan = example_plan()
    plan["pilot"]["families"] = list(families)
    plan["pilot"]["seeds"] = list(seeds)
    plan["pilot"]["missing_evidence_control"] = missing
    if twins is not None:
        plan["pilot"]["twins"] = list(twins)
    if targets is not None:
        plan["pilot"]["target_unique_journal_tokens"] = list(targets)
    if context_caps is not None:
        plan["comparison"]["context_sweep"]["input_caps"] = list(context_caps)
    return plan
