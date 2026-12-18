"""Loading, validating and freezing the experiment manifest.

The offline example in ``competition/pilot.example.json`` is a starting
specification, not a live envelope. A live campaign needs an explicit
manifest with finite request, token, time and spend limits and an absolute
UTC deadline; :func:`require_live_envelope` refuses the example.

Freezing is just canonical JSON plus a SHA-256 digest. The frozen manifest is
copied into the run directory and every later command checks that digest, so a
paused run can only resume against the same manifest.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..contracts import canonical_bytes, sha256_hex
from .util import parse_utc

PLAN_SCHEMA = "supervisor-plan/v1"
WIDTHS = ("narrow", "wide")
CODECS = ("plain", "tensoric")
ARMS = ("A", "B", "C", "D")


class ManifestError(ValueError):
    """The manifest is malformed or asks for an unauthorized envelope."""


class LiveRefused(ManifestError):
    """A live operation was requested from an offline or example manifest."""


class FrozenManifest:
    """A validated manifest plus its immutable digest."""

    __slots__ = ("_data", "_bytes")

    def __init__(self, data):
        self._bytes = canonical_bytes(data)
        self._data = json.loads(self._bytes)

    @property
    def data(self):
        return json.loads(self._bytes)

    @property
    def sha256(self):
        return sha256_hex(self._bytes)

    @property
    def canonical_bytes(self):
        return self._bytes

    @property
    def run_id(self):
        return "run-" + self.sha256[:12]

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)


def _require(condition, message):
    if not condition:
        raise ManifestError(message)


def _positive(value, name):
    _require(isinstance(value, int) and not isinstance(value, bool) and value > 0,
             f"{name} must be a positive integer")


def _nonnegative(value, name):
    _require(isinstance(value, (int, float)) and not isinstance(value, bool)
             and value >= 0, f"{name} must be nonnegative")


def _validate_context_sweep(sweep, comparison, targets):
    """Mirror the frozen L4 consistency rules from competition/CONTEXT-SWEEP.md."""
    _require(isinstance(sweep, dict), "comparison.context_sweep must be an object")
    _require(sweep.get("stage") == "L4", "context sweep stage must be 'L4'")
    caps = sweep.get("input_caps")
    _require(isinstance(caps, list) and len(caps) >= 2
             and all(isinstance(cap, int) and not isinstance(cap, bool) and cap > 0
                     for cap in caps),
             "context_sweep.input_caps must be positive integers")
    _require(sorted(set(caps)) == caps,
             "context sweep caps must be unique and increasing")
    _require(caps[0] == comparison.get("narrow_input_cap")
             and caps[-1] == comparison.get("wide_input_cap"),
             "context sweep must span the narrow and wide input caps")
    prompt_reserve = sweep.get("prompt_reserve")
    _positive(prompt_reserve, "context_sweep.prompt_reserve")
    reserve = comparison["narrow_carry_cap"] + prompt_reserve
    _require(reserve < caps[0],
             "framing and carry reserve must be smaller than the narrow cap")
    _require(caps[0] - reserve == comparison.get("narrow_source_target"),
             "narrow source target must equal the narrow cap minus the reserve")
    fill = sweep.get("minimum_nonfinal_fill")
    _require(isinstance(fill, (int, float)) and not isinstance(fill, bool)
             and 0 < fill <= 1,
             "context_sweep.minimum_nonfinal_fill must be in (0, 1]")
    _require(targets, "the context sweep needs pilot.target_unique_journal_tokens")
    overflow = sweep.get("overflow_targets")
    _require(isinstance(overflow, list) and overflow
             and all(isinstance(t, int) and not isinstance(t, bool) and t > 0
                     for t in overflow),
             "context_sweep.overflow_targets must be positive integers")
    _require(set(overflow) <= set(targets),
             "overflow targets must be registered target sizes")
    _require(min(overflow) > max(caps),
             "an overflow target must exceed every input cap")
    _require(any(caps[-2] < target <= caps[-1] - reserve for target in targets),
             "the sweep needs a case that only the full width can hold")
    _require(isinstance(sweep.get("fixture_seed"), int),
             "context_sweep.fixture_seed must be an integer")
    fields = sweep.get("fixture_fields")
    _positive(fields, "context_sweep.fixture_fields")
    shared = sweep.get("peer_shared_fields")
    _require(isinstance(shared, list) and shared
             and all(isinstance(count, int) and 0 <= count < fields
                     for count in shared),
             "context_sweep.peer_shared_fields must be field counts")
    changed = sweep.get("preview_changed_fields")
    _require(isinstance(changed, int) and 0 < changed <= fields,
             "context_sweep.preview_changed_fields must fit the fixture")


def validate_manifest(value):
    """Check a decoded manifest and return it unchanged."""
    from .scenarios import FAMILY_NAMES

    _require(isinstance(value, dict), "manifest must be an object")
    _require(value.get("schema") == PLAN_SCHEMA,
             f"schema must be {PLAN_SCHEMA!r}")
    mode = value.get("mode")
    _require(mode in ("offline", "live"), "mode must be 'offline' or 'live'")
    for flag in ("allow_live_requests", "allow_private_history",
                 "allow_project_writes", "allow_publish"):
        _require(isinstance(value.get(flag), bool), f"{flag} must be a boolean")

    pilot = value.get("pilot")
    _require(isinstance(pilot, dict), "pilot block is required")
    families = pilot.get("families")
    _require(isinstance(families, list) and families, "pilot.families is required")
    unknown = [name for name in families if name not in FAMILY_NAMES]
    _require(not unknown, f"unknown families {unknown}")
    _require(len(set(families)) == len(families), "families must not repeat")
    seeds = pilot.get("seeds")
    _require(isinstance(seeds, list) and seeds
             and all(isinstance(seed, int) and not isinstance(seed, bool)
                     for seed in seeds), "pilot.seeds must be a nonempty list of integers")
    _require(len(set(seeds)) == len(seeds), "seeds must not repeat")
    twins = pilot.get("twins")
    _require(isinstance(twins, list) and twins
             and set(twins) <= {"violation", "permitted"},
             "pilot.twins must list 'violation' and/or 'permitted'")
    roles = pilot.get("worker_roles")
    _require(isinstance(roles, list) and roles
             and all(isinstance(role, str) and role for role in roles),
             "pilot.worker_roles is required")

    provider = value.get("provider")
    _require(isinstance(provider, dict), "provider block is required")
    _require(isinstance(provider.get("model"), str) and provider["model"],
             "provider.model is required")
    _nonnegative(provider.get("max_live_calls", 0), "provider.max_live_calls")
    _nonnegative(provider.get("max_live_input_tokens", 0),
                 "provider.max_live_input_tokens")
    _nonnegative(provider.get("max_live_output_tokens", 0),
                 "provider.max_live_output_tokens")
    _nonnegative(provider.get("max_estimated_usd", 0), "provider.max_estimated_usd")
    _positive(provider.get("max_concurrent_live_requests", 1),
              "provider.max_concurrent_live_requests")

    comparison = value.get("comparison")
    _require(isinstance(comparison, dict), "comparison block is required")
    builders = comparison.get("builders")
    _require(isinstance(builders, dict) and set(builders) == set(ARMS),
             "comparison.builders must define A, B, C and D")
    pairs = set()
    for arm in ARMS:
        pair = builders[arm]
        _require(isinstance(pair, list) and len(pair) == 2,
                 f"comparison.builders.{arm} must be [width, codec]")
        _require(pair[0] in WIDTHS and pair[1] in CODECS,
                 f"comparison.builders.{arm} has an invalid width or codec")
        pairs.add((pair[0], pair[1]))
    _require(len(pairs) == 4, "the four arms must be the four distinct combinations")
    for name in ("narrow_input_cap", "narrow_source_target", "narrow_carry_cap",
                 "wide_input_cap", "register_cap", "review_input_cap",
                 "reopen_source_cap", "discovery_output_budget_per_width",
                 "reconciliation_output_cap", "review_output_cap",
                 "max_turns_per_repair", "bootstrap_draws"):
        _positive(comparison.get(name), f"comparison.{name}")
    _require(comparison["narrow_source_target"] + comparison["narrow_carry_cap"]
             <= comparison["narrow_input_cap"],
             "narrow source target plus carry cap exceeds the narrow input cap")
    _require(comparison["register_cap"] <= comparison["review_input_cap"],
             "register cap exceeds the review input cap")
    _require(isinstance(comparison.get("bootstrap_seed"), int),
             "comparison.bootstrap_seed must be an integer")

    targets = pilot.get("target_unique_journal_tokens")
    if targets is not None:
        _require(isinstance(targets, list) and targets
                 and all(isinstance(t, int) and not isinstance(t, bool) and t > 0
                         for t in targets),
                 "pilot.target_unique_journal_tokens must be positive integers")
        _require(sorted(set(targets)) == targets,
                 "target sizes must be unique and increasing")
    sweep = comparison.get("context_sweep")
    if sweep is not None:
        _validate_context_sweep(sweep, comparison, targets)

    if mode == "offline":
        _require(not value["allow_live_requests"],
                 "an offline manifest cannot allow live requests")
        _require(provider.get("max_live_calls", 0) == 0
                 and provider.get("max_live_input_tokens", 0) == 0
                 and provider.get("max_live_output_tokens", 0) == 0
                 and provider.get("max_estimated_usd", 0) == 0,
                 "an offline manifest must have a zero live envelope")
    return value


def load_manifest(path):
    data = json.loads(Path(path).read_bytes())
    return freeze_manifest(data)


def freeze_manifest(value):
    validate_manifest(value)
    return FrozenManifest(value)


def require_live_envelope(frozen):
    """Gate a live command on an explicit, finite, non-example envelope."""
    data = frozen.data
    if data.get("mode") != "live" or not data.get("allow_live_requests"):
        raise LiveRefused("the manifest is not a live envelope")
    if data.get("status") == "example_only" or data.get("source") == "synthetic":
        raise LiveRefused("the example manifest is never a live envelope")
    provider = data["provider"]
    if not (provider.get("max_live_calls", 0) > 0
            and provider.get("max_live_input_tokens", 0) > 0
            and provider.get("max_live_output_tokens", 0) > 0
            and provider.get("max_estimated_usd", 0) > 0):
        raise LiveRefused("live request, token, output and spend limits must be positive")
    if parse_utc(provider.get("stop_at_utc")) is None:
        raise LiveRefused("a live envelope needs an absolute UTC deadline")
    return frozen


def verify_frozen_manifest(run_manifest_json, frozen):
    """A resumed run may only continue against the manifest it froze."""
    if canonical_bytes(json.loads(run_manifest_json)) != frozen.canonical_bytes:
        raise ManifestError("run manifest does not match the supplied manifest")
    return True
