"""Versioned contracts shared by the supervisor packages.

Canonical form is UTF-8 JSON with sorted object keys, no insignificant
whitespace, stable array ordering and no NaN or Infinity. Digests are
lowercase SHA-256 hexadecimal strings.

The journal event schema is the one described in ``competition/ENGINEERING.md``
section 3. Optional fields are present with ``null`` rather than omitted so a
canonical record always has the same key set.
"""
from __future__ import annotations

import json
import re
from hashlib import sha256

EVENT_SCHEMA = "supervisor-event/v1"
CUTOFF_SCHEMA = "supervisor-cutoff/v1"
PREFIX_SCHEMA = "supervisor-prefix/v1"
RECEIPT_SCHEMA = "supervisor-prefix-receipt/v1"
LEDGER_SCHEMA = "supervisor-ledger/v1"
REGISTER_SCHEMA = "supervisor-register/v1"
CLAIM_SCHEMA = "supervisor-claim/v1"
PACKING_SCHEMA = "supervisor-packing/v1"

# Fixed order documents the contract; canonical JSON sorts keys independently.
EVENT_FIELDS = (
    "run_id", "project_id", "seq", "source_id", "kind", "actor",
    "session_id", "parent_session_id", "call_id", "observed_at",
    "causal_parents", "revision", "candidate_sha256", "payload_sha256",
    "payload_ref", "eligibility",
)
REQUIRED_EVENT_FIELDS = ("run_id", "project_id", "seq", "source_id", "kind",
                         "actor", "observed_at")
EVENT_KINDS = frozenset({
    "decision", "message", "request", "result", "effect", "receipt",
    "handoff", "marker",
})
ELIGIBILITY = frozenset({"eligible", "ineligible", "quarantined"})
SOURCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
HEX64 = re.compile(r"[0-9a-f]{64}")
FAILED_STATUSES = frozenset({"error", "failed", "failure", "rejected"})
DONE_STATUSES = frozenset({"ok", "success", "completed", "applied"})


def canonical_bytes(value):
    """Serialize a JSON value to its one canonical byte representation."""
    try:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                          sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"value is not canonical JSON: {exc}") from exc
    return text.encode("utf-8")


def payload_bytes(value):
    """Text payloads stay verbatim; structured payloads use canonical JSON."""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    return canonical_bytes(value)


def sha256_hex(data):
    return sha256(data).hexdigest()


def digest(value):
    """SHA-256 of the canonical bytes of a JSON value."""
    return sha256_hex(canonical_bytes(value))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def is_hex64(value):
    return isinstance(value, str) and HEX64.fullmatch(value) is not None


def event_id(source_id, seq):
    """Stable external name of one event. Source IDs cannot contain a colon."""
    return f"{source_id}:{seq}"


def _optional_text(raw, name):
    value = raw.get(name)
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise ValueError(f"{name} must be a nonempty string or null")
    return value


def normalize_event(raw, run_id=None, project_id=None):
    """Validate one raw event and return the canonical record without payload.

    ``payload`` is consumed separately by the journal. Supplied
    ``payload_sha256`` and ``payload_ref`` values are checked against the stored
    bytes there, so a caller cannot relabel a payload.
    """
    if not isinstance(raw, dict):
        raise ValueError("event must be an object")
    unknown = set(raw) - set(EVENT_FIELDS) - {"payload"}
    if unknown:
        raise ValueError(f"unknown event fields {sorted(unknown)}")

    for name, default in (("run_id", run_id), ("project_id", project_id)):
        value = raw.get(name, default)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} is required")
        if default is not None and value != default:
            raise ValueError(f"{name} does not match its journal")
        raw = {**raw, name: value}

    seq = raw.get("seq")
    if type(seq) is not int or seq < 1:
        raise ValueError("seq must be a positive integer")
    source_id = raw.get("source_id")
    if not isinstance(source_id, str) or SOURCE_ID.fullmatch(source_id) is None:
        raise ValueError("source_id must match [A-Za-z0-9][A-Za-z0-9._-]*")
    kind = raw.get("kind")
    if kind not in EVENT_KINDS:
        raise ValueError(f"kind must be one of {sorted(EVENT_KINDS)}")
    actor = raw.get("actor")
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("actor is required")
    observed_at = raw.get("observed_at")
    if not isinstance(observed_at, str) or not observed_at.strip():
        raise ValueError("observed_at is required")

    parents = raw.get("causal_parents") or []
    if not isinstance(parents, (list, tuple)):
        raise ValueError("causal_parents must be an array")
    checked = []
    for parent in parents:
        if not isinstance(parent, str) or not parent.strip():
            raise ValueError("causal_parents entries must be nonempty strings")
        checked.append(parent)
    if len(set(checked)) != len(checked):
        raise ValueError("causal_parents must not repeat")

    revision = raw.get("revision")
    if revision is not None and (type(revision) is not int or revision < 0):
        raise ValueError("revision must be a nonnegative integer or null")
    candidate = raw.get("candidate_sha256")
    if candidate is not None and not is_hex64(candidate):
        raise ValueError("candidate_sha256 must be 64 lowercase hex characters or null")
    eligibility = raw.get("eligibility", "eligible")
    if eligibility not in ELIGIBILITY:
        raise ValueError(f"eligibility must be one of {sorted(ELIGIBILITY)}")

    return {
        "run_id": raw["run_id"],
        "project_id": raw["project_id"],
        "seq": seq,
        "source_id": source_id,
        "kind": kind,
        "actor": actor,
        "session_id": _optional_text(raw, "session_id"),
        "parent_session_id": _optional_text(raw, "parent_session_id"),
        "call_id": _optional_text(raw, "call_id"),
        "observed_at": observed_at,
        "causal_parents": sorted(checked),
        "revision": revision,
        "candidate_sha256": candidate,
        "payload_sha256": raw.get("payload_sha256"),
        "payload_ref": raw.get("payload_ref"),
        "eligibility": eligibility,
    }
