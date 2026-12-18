"""Append-only evidence journal with content-addressed payloads.

Ingestion is order independent: an event's canonical record depends only on
its own bytes and the journal's run and project IDs, never on when it arrived.
Exact duplicates are counted once. A second event with the same source ID and
sequence number but different content is a conflict and is rejected.

A frozen prefix is immutable. It contains the eligible events, a per-stream
cutoff with explicit missing intervals and a SHA-256 receipt. Later events can
produce a new prefix; they cannot rewrite an earlier one.
"""
from __future__ import annotations

import json
import os
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .contracts import (
    CUTOFF_SCHEMA, DONE_STATUSES, FAILED_STATUSES, PREFIX_SCHEMA,
    RECEIPT_SCHEMA, SOURCE_ID, canonical_bytes, event_id, normalize_event,
    payload_bytes, sha256_hex,
)


class JournalError(ValueError):
    """Invalid journal content or operation."""


class JournalConflict(JournalError):
    """Two different events claim the same source ID and sequence number."""

    def __init__(self, source_id, seq, existing_sha256, incoming_sha256):
        self.source_id = source_id
        self.seq = seq
        self.existing_sha256 = existing_sha256
        self.incoming_sha256 = incoming_sha256
        super().__init__(
            f"conflicting event for {event_id(source_id, seq)}: "
            f"{existing_sha256[:12]} != {incoming_sha256[:12]}")


@dataclass(frozen=True)
class IngestResult:
    event: dict
    duplicate: bool


class PayloadStore:
    """Content-addressed original bytes, in memory or under a directory."""

    def __init__(self, root=None):
        self.root = Path(root) if root is not None else None
        self._memory = {}

    def _path(self, hexdigest):
        return self.root / hexdigest[:2] / hexdigest[2:]

    def put(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        if not isinstance(data, bytes):
            raise TypeError("payload must be bytes, text or a JSON value")
        hexdigest = sha256_hex(data)
        ref = "sha256:" + hexdigest
        if self.root is None:
            self._memory.setdefault(hexdigest, data)
        else:
            path = self._path(hexdigest)
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                handle, temporary = tempfile.mkstemp(dir=path.parent)
                try:
                    with os.fdopen(handle, "wb") as stream:
                        stream.write(data)
                    os.replace(temporary, path)
                except BaseException:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
                    raise
        return hexdigest, ref

    def _hexdigest(self, ref):
        if not isinstance(ref, str) or not ref.startswith("sha256:"):
            raise JournalError(f"invalid payload reference {ref!r}")
        hexdigest = ref.split(":", 1)[1]
        if len(hexdigest) != 64:
            raise JournalError(f"invalid payload reference {ref!r}")
        return hexdigest

    def get(self, ref):
        hexdigest = self._hexdigest(ref)
        if self.root is None:
            data = self._memory.get(hexdigest)
        else:
            path = self._path(hexdigest)
            data = path.read_bytes() if path.is_file() else None
        if data is None:
            raise KeyError(ref)
        if sha256_hex(data) != hexdigest:
            raise JournalError(f"payload digest mismatch for {ref}")
        return data

    def has(self, ref):
        try:
            self.get(ref)
        except KeyError:
            return False
        return True


def _history_record(event):
    """Candidate-independent projection used for the history digest."""
    keys = ("source_id", "seq", "kind", "actor", "session_id",
            "parent_session_id", "call_id", "observed_at", "causal_parents",
            "revision", "payload_sha256", "eligibility")
    return {key: event[key] for key in keys}


def _missing(seqs, high):
    """Contiguous inclusive intervals absent from ``seqs`` within 1..high."""
    present = set(seqs)
    intervals, start = [], None
    for seq in range(1, high + 1):
        if seq in present:
            if start is not None:
                intervals.append([start, seq - 1])
                start = None
        elif start is None:
            start = seq
    if start is not None:
        intervals.append([start, high])
    return intervals


def _status(event, payload):
    """Outcome stated by a result payload, or ``unverified`` if it states none."""
    if isinstance(payload, dict):
        stated = payload.get("status")
        if stated in FAILED_STATUSES:
            return "failed"
        if stated in DONE_STATUSES:
            return "completed"
    return "unverified"


class FrozenPrefix:
    """Immutable canonical export plus its cutoff and receipt.

    Parsed views return fresh objects, so a caller cannot mutate the frozen
    artifact through them.
    """

    __slots__ = ("_export", "_cutoff", "_receipt")

    def __init__(self, export, cutoff, receipt):
        self._export = export
        self._cutoff = canonical_bytes(cutoff)
        self._receipt = canonical_bytes(receipt)

    @property
    def export(self):
        return self._export

    @property
    def cutoff(self):
        return json.loads(self._cutoff)

    @property
    def cutoff_bytes(self):
        return self._cutoff

    @property
    def receipt(self):
        return json.loads(self._receipt)

    @property
    def receipt_bytes(self):
        return self._receipt

    @property
    def events(self):
        return json.loads(self._export)["events"]


class Journal:
    """One run's append-only events."""

    def __init__(self, run_id, project_id, store=None):
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id is required")
        if not isinstance(project_id, str) or not project_id.strip():
            raise ValueError("project_id is required")
        self.run_id = run_id
        self.project_id = project_id
        self.store = store if store is not None else PayloadStore()
        self._entries = {}
        self._duplicates = 0
        self._conflicts = []
        self._ingested_bytes = 0
        self._repeated_bytes = 0

    def ingest(self, raw):
        """Store one event. Return whether it was an exact duplicate."""
        record = normalize_event(raw, self.run_id, self.project_id)
        if "payload" not in raw:
            raise JournalError("event needs a payload")
        data = payload_bytes(raw["payload"])
        hexdigest, ref = self.store.put(data)
        if record["payload_sha256"] not in (None, hexdigest):
            raise JournalError("supplied payload_sha256 does not match the payload")
        if record["payload_ref"] not in (None, ref):
            raise JournalError("supplied payload_ref does not match the payload")
        record["payload_sha256"] = hexdigest
        record["payload_ref"] = ref
        key = (record["source_id"], record["seq"])
        existing = self._entries.get(key)
        if existing is not None:
            if canonical_bytes(existing) == canonical_bytes(record):
                self._duplicates += 1
                self._repeated_bytes += len(data)
                return IngestResult(existing, True)
            row = {"source_id": key[0], "seq": key[1],
                   "existing_sha256": sha256_hex(canonical_bytes(existing)),
                   "incoming_sha256": sha256_hex(canonical_bytes(record))}
            self._conflicts.append(row)
            raise JournalConflict(key[0], key[1], row["existing_sha256"],
                                  row["incoming_sha256"])
        self._entries[key] = record
        self._ingested_bytes += len(data)
        return IngestResult(record, False)

    def ingest_many(self, events):
        return [self.ingest(event) for event in events]

    def payload(self, event):
        return self.store.get(event["payload_ref"])

    def payload_json(self, event):
        try:
            return json.loads(self.payload(event))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None

    def call_summary(self):
        """Pair requests, results and verified effects without inventing any.

        A request with no result is ``unknown``. A result with no request is
        ``orphan``. A failed result never becomes a successful edit merely
        because a separate effect event exists.
        """
        groups = {}
        for event in sorted(self._entries.values(),
                            key=lambda e: (e["source_id"], e["seq"])):
            if event["kind"] not in ("request", "result", "effect"):
                continue
            if event["call_id"] is None:
                continue
            group = groups.setdefault(event["call_id"],
                                      {"request": [], "result": [], "effect": []})
            group[event["kind"]].append(event)
        rows = []
        for call_id in sorted(groups):
            group = groups[call_id]
            ids = {kind: [event_id(e["source_id"], e["seq"]) for e in rows_]
                   for kind, rows_ in group.items()}
            if not group["request"]:
                status = "orphan" if (group["result"] or group["effect"]) else "unknown"
            elif not group["result"]:
                status = "unknown"
            else:
                stated = {_status(e, self.payload_json(e)) for e in group["result"]}
                if "failed" in stated and "completed" in stated:
                    status = "conflict"
                elif "failed" in stated:
                    status = "failed"
                elif stated == {"completed"}:
                    status = "completed"
                else:
                    status = "unverified"
            rows.append({"call_id": call_id, "status": status,
                         "request": ids["request"], "result": ids["result"],
                         "effects": ids["effect"],
                         "verified_effect": status == "completed" and bool(ids["effect"])})
        return rows

    def freeze(self, expected_high_water=None):
        """Freeze the eligible prefix and its explicit coverage.

        ``expected_high_water`` maps a source ID to the last sequence number
        believed to exist. It makes a missing tail explicit; without it only
        interior gaps are visible.
        """
        expected = {}
        for source_id, high in (expected_high_water or {}).items():
            if not isinstance(source_id, str) or SOURCE_ID.fullmatch(source_id) is None:
                raise JournalError(f"invalid source ID {source_id!r}")
            if type(high) is not int or high < 1:
                raise JournalError("declared high water must be a positive integer")
            expected[source_id] = high

        records = sorted(self._entries.values(),
                         key=lambda e: (e["source_id"], e["seq"]))
        by_source = defaultdict(list)
        for event in records:
            by_source[event["source_id"]].append(event)

        streams, missing_total = {}, 0
        for source_id in sorted(set(by_source) | set(expected)):
            rows = by_source.get(source_id, [])
            seqs = [event["seq"] for event in rows]
            if rows and source_id in expected and expected[source_id] < max(seqs):
                raise JournalError(
                    f"declared high water for {source_id} precedes observed events")
            high = max([expected.get(source_id, 0), *seqs]) if seqs else expected[source_id]
            intervals = _missing(seqs, high)
            missing_total += sum(b - a + 1 for a, b in intervals)
            eligible = [event["seq"] for event in rows
                        if event["eligibility"] == "eligible"]
            streams[source_id] = {
                "first_seq": min(seqs) if seqs else None,
                "last_seq": max(seqs) if seqs else None,
                "last_eligible_seq": max(eligible) if eligible else None,
                "events": len(rows),
                "eligible": len(eligible),
                "ineligible": len(rows) - len(eligible),
                "missing_intervals": intervals,
            }

        eligible_events = [event for event in records
                           if event["eligibility"] == "eligible"]
        inventory = [[source_id, stream["events"], stream["first_seq"],
                      stream["last_seq"]] for source_id, stream in streams.items()]
        cutoff = {
            "schema": CUTOFF_SCHEMA,
            "run_id": self.run_id,
            "project_id": self.project_id,
            "streams": streams,
            "declared_high_water": {key: expected[key] for key in sorted(expected)},
            "source_inventory_sha256": sha256_hex(canonical_bytes(inventory)),
            "history_sha256": sha256_hex(canonical_bytes(
                [_history_record(event) for event in eligible_events])),
            "coverage": {
                "streams": len(streams),
                "events": len(records),
                "eligible": len(eligible_events),
                "ineligible": len(records) - len(eligible_events),
                "missing_events": missing_total,
            },
        }
        export = canonical_bytes({
            "schema": PREFIX_SCHEMA,
            "run_id": self.run_id,
            "project_id": self.project_id,
            "cutoff": cutoff,
            "events": eligible_events,
        })
        receipt = {
            "schema": RECEIPT_SCHEMA,
            "prefix_sha256": sha256_hex(export),
            "prefix_bytes": len(export),
            "event_count": len(eligible_events),
            "cutoff_sha256": sha256_hex(canonical_bytes(cutoff)),
            "history_sha256": cutoff["history_sha256"],
            "source_inventory_sha256": cutoff["source_inventory_sha256"],
        }
        return FrozenPrefix(export, cutoff, receipt)

    def stats(self):
        refs = {event["payload_ref"] for event in self._entries.values()}
        distinct = sum(len(self.store.get(ref)) for ref in refs)
        return {
            "events": len(self._entries),
            "duplicates": self._duplicates,
            "conflicts": len(self._conflicts),
            "distinct_payloads": len(refs),
            "distinct_payload_bytes": distinct,
            "ingested_payload_bytes": self._ingested_bytes,
            "repeated_payload_bytes": self._repeated_bytes,
            "token_count_method": "unavailable",
        }

    def __len__(self):
        return len(self._entries)

    def __contains__(self, key):
        return key in self._entries
