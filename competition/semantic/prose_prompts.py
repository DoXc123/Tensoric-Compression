"""Frozen prose-pilot instructions and builder settings.

The canonical text is the block-quoted instruction set in competition/PROSE-PILOT.md.
This module extracts it, records its hashes and checks the generation splits, so a
future runner cannot silently drift from the documented experiment.

No provider access and no model calls.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOC = HERE.parent / "PROSE-PILOT.md"
NAMES = ("common", "tensoric", "conventional", "notes", "final")
SETTINGS = {
    "schema": "prose-prompts/v1",
    "pilot_input_cap": 70_000,
    "large_input_cap": 200_000,
    "framing_reserve": 4_000,
    "carry_max": 16_000,
    "account_max": 16_000,
    "notes_allowance": 24_576,
    "final_output_allowance": 24_576,
    "artifact_cap": 16_000,
    "notes_split": {
        "pilot": [3_072] * 8,
        "large": [2_458] * 9 + [2_454],
    },
}


def digest(text):
    return sha256(text.encode()).hexdigest()


def documented():
    """The five block-quoted instructions, in document order."""
    blocks, current = [], []
    for line in DOC.read_text().splitlines():
        if line.startswith("> "):
            current.append(line[2:])
        elif current:
            blocks.append("\n".join(current))
            current = []
    if current:
        blocks.append("\n".join(current))
    return blocks


def prompts():
    blocks = documented()
    if len(blocks) != len(NAMES):
        raise ValueError(f"expected {len(NAMES)} instruction blocks in {DOC.name}, found {len(blocks)}")
    return dict(zip(NAMES, blocks))


def manifest():
    rows = prompts()
    split = SETTINGS["notes_split"]
    checks = {
        "notes_splits_sum_to_allowance": all(
            sum(values) == SETTINGS["notes_allowance"] for values in split.values()),
        "pilot_source_budget": SETTINGS["pilot_input_cap"] - SETTINGS["framing_reserve"]
        - SETTINGS["carry_max"] == 50_000,
        "large_source_budget": SETTINGS["large_input_cap"] - SETTINGS["framing_reserve"]
        - SETTINGS["carry_max"] == 180_000,
        "artifact_cap_within_input": SETTINGS["artifact_cap"] <= SETTINGS["large_input_cap"],
        "all_prompts_present": all(rows.get(name) for name in NAMES),
    }
    return {
        "schema": SETTINGS["schema"],
        "source": "competition/PROSE-PILOT.md",
        "source_sha256": sha256(DOC.read_bytes()).hexdigest(),
        "prompts": {name: {"sha256": digest(rows[name]), "chars": len(rows[name])}
                    for name in NAMES},
        "settings": SETTINGS,
        "checks": checks,
        "ok": all(checks.values()),
    }


if __name__ == "__main__":
    result = manifest()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["ok"] else 1)
