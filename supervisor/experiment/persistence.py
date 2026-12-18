"""Durable SQLite state for one experiment run.

The store is the controller's private record. It keeps the tables named in
``competition/AUTOMATION.md`` section 8 (jobs, requests, artifacts, actions,
reviews and deliveries, scores) plus the run row, numbered job attempts and
budget reservations.

Two invariants matter most:

* an artifact is immutable and content addressed, and
* a job's success commits the artifact hash and the next state in one
  transaction, so a crash can never leave a job "succeeded" without its
  artifact (or the reverse).

Worker trees never see this database. Only a reviewed export leaves the run.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ..contracts import canonical_bytes, digest, sha256_hex
from .util import Clock, isoformat

SCHEMA_VERSION = 1


class StoreError(RuntimeError):
    """Invalid durable state or operation."""


class ImmutabilityError(StoreError):
    """An existing artifact or row would be rewritten with different content."""


class DuplicateRequest(StoreError):
    """A logical request attempt was already recorded."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    manifest_sha256 TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    state TEXT NOT NULL,
    control TEXT NOT NULL DEFAULT 'running',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    job_key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    spec_json TEXT NOT NULL,
    spec_sha256 TEXT NOT NULL,
    state TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 0,
    depends_on TEXT NOT NULL,
    lease_holder TEXT,
    lease_expires_at TEXT,
    artifact_sha256 TEXT,
    error TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_run_state ON jobs(run_id, state);
CREATE TABLE IF NOT EXISTS attempts (
    job_key TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    state TEXT NOT NULL,
    lease_holder TEXT,
    started_at TEXT,
    finished_at TEXT,
    artifact_sha256 TEXT,
    error TEXT,
    PRIMARY KEY (job_key, attempt)
);
CREATE TABLE IF NOT EXISTS artifacts (
    sha256 TEXT PRIMARY KEY,
    schema TEXT NOT NULL,
    parent_ids TEXT NOT NULL,
    location TEXT NOT NULL,
    content_length INTEGER NOT NULL,
    token_method TEXT,
    coverage_gaps TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    job_key TEXT,
    attempt INTEGER,
    logical_key TEXT NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    model TEXT NOT NULL,
    settings_sha256 TEXT NOT NULL,
    provider_request_id TEXT,
    reserved_input INTEGER NOT NULL DEFAULT 0,
    reserved_output INTEGER NOT NULL DEFAULT 0,
    reserved_usd REAL NOT NULL DEFAULT 0,
    usage_input INTEGER,
    usage_output INTEGER,
    finish_reason TEXT,
    started_at TEXT,
    finished_at TEXT,
    response_sha256 TEXT,
    retry_parent TEXT,
    status TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS requests_logical_attempt
    ON requests(logical_key, attempt);
CREATE TABLE IF NOT EXISTS reservations (
    reservation_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    request_id TEXT,
    job_key TEXT,
    input_tokens INTEGER NOT NULL,
    max_output_tokens INTEGER NOT NULL,
    estimated_usd REAL NOT NULL,
    status TEXT NOT NULL,
    reason TEXT,
    actual_input INTEGER,
    actual_output INTEGER,
    actual_usd REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reservations_run_status
    ON reservations(run_id, status);
CREATE TABLE IF NOT EXISTS actions (
    action_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    worker_session TEXT,
    original_call TEXT,
    proposed_effect TEXT,
    observed_result TEXT,
    candidate_before TEXT,
    candidate_after TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    review_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    register_sha256 TEXT NOT NULL,
    candidate_sha256 TEXT NOT NULL,
    action TEXT,
    verdict TEXT,
    source_chain TEXT,
    recipient TEXT,
    delivered_at TEXT,
    acknowledged_at TEXT,
    stale_reason TEXT,
    blind_case TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (
    delivery_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    review_id TEXT,
    recipient TEXT,
    queued_at TEXT,
    delivered_at TEXT,
    acknowledged_at TEXT,
    stale_reason TEXT
);
CREATE TABLE IF NOT EXISTS scores (
    score_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    rubric_version TEXT NOT NULL,
    blind_case TEXT NOT NULL,
    matched_pair TEXT,
    components TEXT NOT NULL,
    unavailable_reason TEXT,
    checker_receipt TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class Store:
    """One run's private database plus its content-addressed artifact root."""

    def __init__(self, path, artifact_root=None, clock=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.artifact_root = Path(artifact_root) if artifact_root is not None else self.path.parent / "objects"
        self.artifact_root.mkdir(parents=True, exist_ok=True)
        self.clock = clock if clock is not None else Clock()
        self._connection = sqlite3.connect(str(self.path), isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        self._connection.executescript(SCHEMA)
        self._depth = 0
        self._memory_blobs = {}
        self._initialize_meta()

    # -- lifecycle ---------------------------------------------------------
    def _initialize_meta(self):
        with self.transaction():
            row = self._connection.execute(
                "SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if row is None:
                self._connection.execute(
                    "INSERT INTO meta(key, value) VALUES('schema_version', ?)",
                    (str(SCHEMA_VERSION),))
            elif int(row["value"]) != SCHEMA_VERSION:
                raise StoreError(f"unsupported store schema {row['value']}")

    def close(self):
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    @contextmanager
    def transaction(self):
        """Serializable write transaction, nestable through savepoints."""
        outer = self._depth == 0
        if outer:
            self._connection.execute("BEGIN IMMEDIATE")
        else:
            self._connection.execute(f"SAVEPOINT sp{self._depth}")
        self._depth += 1
        try:
            yield self._connection
        except BaseException:
            self._depth -= 1
            if outer:
                self._connection.execute("ROLLBACK")
            else:
                self._connection.execute(f"ROLLBACK TO sp{self._depth}")
                self._connection.execute(f"RELEASE sp{self._depth}")
            raise
        else:
            self._depth -= 1
            if outer:
                self._connection.execute("COMMIT")
            else:
                self._connection.execute(f"RELEASE sp{self._depth}")

    # -- runs --------------------------------------------------------------
    def create_run(self, run_id, manifest, state, now=None):
        now = now or self.clock.iso()
        manifest_json = canonical_bytes(manifest).decode("utf-8")
        with self.transaction():
            existing = self._connection.execute(
                "SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if existing is not None:
                if existing["manifest_sha256"] != sha256_hex(canonical_bytes(manifest)):
                    raise ImmutabilityError("run exists with a different manifest")
                return dict(existing)
            self._connection.execute(
                "INSERT INTO runs(run_id, manifest_sha256, manifest_json, state, control,"
                " created_at, updated_at) VALUES(?,?,?,?,'running',?,?)",
                (run_id, sha256_hex(canonical_bytes(manifest)), manifest_json,
                 state, now, now))
            self._append_event(run_id, "run_created", {"state": state}, now)
        return self.get_run(run_id)

    def get_run(self, run_id):
        row = self._connection.execute(
            "SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise StoreError(f"unknown run {run_id!r}")
        return dict(row)

    def set_run_state(self, run_id, state, now=None):
        now = now or self.clock.iso()
        with self.transaction():
            current = self.get_run(run_id)
            self._connection.execute(
                "UPDATE runs SET state=?, updated_at=? WHERE run_id=?",
                (state, now, run_id))
            self._append_event(run_id, "run_state", {"from": current["state"], "to": state}, now)

    def set_run_control(self, run_id, control, now=None):
        if control not in ("running", "paused", "stopped"):
            raise StoreError(f"invalid control {control!r}")
        now = now or self.clock.iso()
        with self.transaction():
            self.get_run(run_id)
            self._connection.execute(
                "UPDATE runs SET control=?, updated_at=? WHERE run_id=?",
                (control, now, run_id))
            self._append_event(run_id, "run_control", {"control": control}, now)

    # -- jobs --------------------------------------------------------------
    def add_job(self, run_id, job_key, spec, now=None):
        now = now or self.clock.iso()
        spec_json = canonical_bytes(spec).decode("utf-8")
        spec_sha = sha256_hex(canonical_bytes(spec))
        depends = canonical_bytes(list(spec.get("depends_on", []))).decode("utf-8")
        with self.transaction():
            row = self._connection.execute(
                "SELECT * FROM jobs WHERE job_key=?", (job_key,)).fetchone()
            if row is not None:
                if row["spec_sha256"] != spec_sha:
                    raise ImmutabilityError(f"job {job_key!r} exists with a different spec")
                return False
            self._connection.execute(
                "INSERT INTO jobs(job_key, run_id, spec_json, spec_sha256, state, attempt,"
                " depends_on, updated_at) VALUES(?,?,?,?,'pending',0,?,?)",
                (job_key, run_id, spec_json, spec_sha, depends, now))
            self._append_event(run_id, "job_added", {"job_key": job_key}, now)
        return True

    def get_job(self, job_key):
        row = self._connection.execute(
            "SELECT * FROM jobs WHERE job_key=?", (job_key,)).fetchone()
        if row is None:
            raise StoreError(f"unknown job {job_key!r}")
        return dict(row)

    def list_jobs(self, run_id, state=None):
        if state is None:
            rows = self._connection.execute(
                "SELECT * FROM jobs WHERE run_id=? ORDER BY job_key", (run_id,))
        else:
            rows = self._connection.execute(
                "SELECT * FROM jobs WHERE run_id=? AND state=? ORDER BY job_key",
                (run_id, state))
        return [dict(row) for row in rows]

    def update_job(self, job_key, now=None, **fields):
        allowed = {"state", "attempt", "lease_holder", "lease_expires_at",
                   "artifact_sha256", "error"}
        unknown = set(fields) - allowed
        if unknown:
            raise StoreError(f"cannot update {sorted(unknown)}")
        now = now or self.clock.iso()
        assignments = ", ".join(f"{name}=?" for name in fields)
        self._connection.execute(
            f"UPDATE jobs SET {assignments}, updated_at=? WHERE job_key=?",
            (*fields.values(), now, job_key))

    def start_attempt(self, job_key, holder, lease_expires, now=None):
        now = now or self.clock.iso()
        with self.transaction():
            job = self.get_job(job_key)
            if job["state"] == "running":
                raise StoreError(f"job {job_key!r} already running")
            attempt = job["attempt"] + 1
            self._connection.execute(
                "INSERT INTO attempts(job_key, attempt, state, lease_holder, started_at)"
                " VALUES(?,?,?,?,?)", (job_key, attempt, "running", holder, now))
            self.update_job(job_key, now=now, state="running", attempt=attempt,
                            lease_holder=holder, lease_expires_at=lease_expires,
                            error=None)
            return attempt

    def finish_attempt(self, job_key, state, artifact_sha256=None, error=None, now=None):
        now = now or self.clock.iso()
        job = self.get_job(job_key)
        if job["attempt"] < 1:
            raise StoreError(f"job {job_key!r} has no attempt")
        self._connection.execute(
            "UPDATE attempts SET state=?, finished_at=?, artifact_sha256=?, error=?"
            " WHERE job_key=? AND attempt=?",
            (state, now, artifact_sha256, error, job_key, job["attempt"]))

    # -- artifacts ---------------------------------------------------------
    def put_artifact(self, schema, value, parent_ids=(), token_method=None,
                     coverage_gaps=(), now=None):
        """Write canonical JSON to the content-addressed root and record it."""
        now = now or self.clock.iso()
        data = canonical_bytes(value)
        hexdigest = sha256_hex(data)
        location = f"objects/{hexdigest[:2]}/{hexdigest}.json"
        path = self.artifact_root / location[len("objects/"):]
        with self.transaction():
            existing = self._connection.execute(
                "SELECT * FROM artifacts WHERE sha256=?", (hexdigest,)).fetchone()
            if existing is not None:
                if existing["content_length"] != len(data):
                    raise ImmutabilityError("artifact length mismatch")
                return hexdigest
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                handle, temporary = tempfile.mkstemp(dir=path.parent)
                try:
                    with os.fdopen(handle, "wb") as stream:
                        stream.write(data)
                    os.replace(temporary, path)
                except BaseException:
                    if os.path.exists(temporary):
                        os.unlink(temporary)
                    raise
            elif path.read_bytes() != data:
                raise ImmutabilityError(f"artifact file {path} has different content")
            self._connection.execute(
                "INSERT INTO artifacts(sha256, schema, parent_ids, location,"
                " content_length, token_method, coverage_gaps, created_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (hexdigest, schema,
                 canonical_bytes(list(parent_ids)).decode("utf-8"), location,
                 len(data), token_method,
                 canonical_bytes(list(coverage_gaps)).decode("utf-8"), now))
        return hexdigest

    def put_artifact_file(self, schema, data, parent_ids=(), token_method=None,
                          coverage_gaps=(), now=None):
        """Same as :meth:`put_artifact` for already serialized bytes."""
        hexdigest = sha256_hex(data)
        if sha256_hex(canonical_bytes(_decode_json(data))) != hexdigest:
            raise StoreError("artifact bytes are not canonical JSON")
        return self.put_artifact(schema, _decode_json(data), parent_ids,
                                 token_method, coverage_gaps, now)

    def get_artifact(self, hexdigest):
        row = self._connection.execute(
            "SELECT * FROM artifacts WHERE sha256=?", (hexdigest,)).fetchone()
        if row is None:
            raise StoreError(f"unknown artifact {hexdigest!r}")
        return dict(row)

    def artifact_bytes(self, hexdigest):
        row = self.get_artifact(hexdigest)
        path = self.artifact_root / row["location"][len("objects/"):]
        if path.exists():
            data = path.read_bytes()
        elif hexdigest in self._memory_blobs:
            data = self._memory_blobs[hexdigest]
        else:
            raise StoreError(f"artifact {hexdigest!r} is missing from disk")
        if sha256_hex(data) != hexdigest:
            raise StoreError(f"artifact {hexdigest!r} does not match its digest")
        return data

    def artifact_json(self, hexdigest):
        import json
        return json.loads(self.artifact_bytes(hexdigest))

    def commit_job_success(self, job_key, schema, value, next_state=None,
                          token_method=None, coverage_gaps=(), parent_ids=(),
                          now=None):
        """Atomically store an artifact, finish the attempt and advance the job."""
        now = now or self.clock.iso()
        with self.transaction():
            job = self.get_job(job_key)
            hexdigest = self.put_artifact(schema, value, parent_ids, token_method,
                                         coverage_gaps, now)
            self.finish_attempt(job_key, "succeeded", hexdigest, now=now)
            fields = {"state": "succeeded", "artifact_sha256": hexdigest,
                      "lease_holder": None, "lease_expires_at": None}
            self.update_job(job_key, now=now, **fields)
            self._append_event(job["run_id"], "job_succeeded",
                               {"job_key": job_key, "artifact": hexdigest,
                                "next_state": next_state}, now)
            if next_state is not None:
                self.set_run_state(job["run_id"], next_state, now)
        return hexdigest

    # -- requests ----------------------------------------------------------
    def record_request(self, request_id, run_id, logical_key, attempt,
                       prompt_sha256, model, settings, job_key=None,
                       reserved_input=0, reserved_output=0, reserved_usd=0.0,
                       retry_parent=None, status="reserved", now=None):
        now = now or self.clock.iso()
        settings_sha = digest(settings)
        with self.transaction():
            try:
                self._connection.execute(
                    "INSERT INTO requests(request_id, run_id, job_key, attempt,"
                    " logical_key, prompt_sha256, model, settings_sha256,"
                    " reserved_input, reserved_output, reserved_usd, retry_parent,"
                    " status, started_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (request_id, run_id, job_key, attempt, logical_key,
                     prompt_sha256, model, settings_sha, reserved_input,
                     reserved_output, reserved_usd, retry_parent, status, now))
            except sqlite3.IntegrityError as exc:
                raise DuplicateRequest(
                    f"request {logical_key!r} attempt {attempt} already exists") from exc
        return request_id

    def get_request(self, request_id):
        row = self._connection.execute(
            "SELECT * FROM requests WHERE request_id=?", (request_id,)).fetchone()
        return None if row is None else dict(row)

    def requests_for(self, run_id):
        return [dict(row) for row in self._connection.execute(
            "SELECT * FROM requests WHERE run_id=? ORDER BY logical_key, attempt",
            (run_id,))]

    def finish_request(self, request_id, status, usage_input=None,
                       usage_output=None, finish_reason=None,
                       provider_request_id=None, response_sha256=None, now=None):
        now = now or self.clock.iso()
        with self.transaction():
            row = self.get_request(request_id)
            if row is None:
                raise StoreError(f"unknown request {request_id!r}")
            if row["status"] not in ("reserved", "retrying", "uncertain"):
                raise StoreError(f"request {request_id!r} is already {row['status']}")
            self._connection.execute(
                "UPDATE requests SET status=?, usage_input=?, usage_output=?,"
                " finish_reason=?, provider_request_id=?, response_sha256=?,"
                " finished_at=? WHERE request_id=?",
                (status, usage_input, usage_output, finish_reason,
                 provider_request_id, response_sha256, now, request_id))

    # -- reservations ------------------------------------------------------
    def insert_reservation(self, reservation):
        with self.transaction():
            self._connection.execute(
                "INSERT INTO reservations(reservation_id, run_id, request_id,"
                " job_key, input_tokens, max_output_tokens, estimated_usd, status,"
                " reason, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,'reserved',NULL,?,?)",
                (reservation["reservation_id"], reservation["run_id"],
                 reservation.get("request_id"), reservation.get("job_key"),
                 reservation["input_tokens"], reservation["max_output_tokens"],
                 reservation["estimated_usd"], reservation["created_at"],
                 reservation["created_at"]))

    def update_reservation(self, reservation_id, now=None, **fields):
        allowed = {"status", "reason", "actual_input", "actual_output",
                   "actual_usd", "request_id"}
        unknown = set(fields) - allowed
        if unknown:
            raise StoreError(f"cannot update {sorted(unknown)}")
        now = now or self.clock.iso()
        assignments = ", ".join(f"{name}=?" for name in fields)
        self._connection.execute(
            f"UPDATE reservations SET {assignments}, updated_at=? WHERE reservation_id=?",
            (*fields.values(), now, reservation_id))

    def get_reservation(self, reservation_id):
        row = self._connection.execute(
            "SELECT * FROM reservations WHERE reservation_id=?",
            (reservation_id,)).fetchone()
        if row is None:
            raise StoreError(f"unknown reservation {reservation_id!r}")
        return dict(row)

    def list_reservations(self, run_id):
        return [dict(row) for row in self._connection.execute(
            "SELECT * FROM reservations WHERE run_id=? ORDER BY created_at, reservation_id",
            (run_id,))]

    # -- reviews, deliveries, actions, scores ------------------------------
    def record_action(self, action_id, run_id, worker_session, original_call,
                      proposed_effect, observed_result, candidate_before,
                      candidate_after, now=None):
        now = now or self.clock.iso()
        with self.transaction():
            self._connection.execute(
                "INSERT INTO actions(action_id, run_id, worker_session, original_call,"
                " proposed_effect, observed_result, candidate_before, candidate_after,"
                " created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (action_id, run_id, worker_session, original_call, proposed_effect,
                 observed_result, candidate_before, candidate_after, now))

    def record_review(self, review_id, run_id, register_sha256, candidate_sha256,
                      action, verdict, source_chain, recipient=None,
                      delivered_at=None, acknowledged_at=None, stale_reason=None,
                      blind_case=None, now=None):
        now = now or self.clock.iso()
        with self.transaction():
            self._connection.execute(
                "INSERT INTO reviews(review_id, run_id, register_sha256,"
                " candidate_sha256, action, verdict, source_chain, recipient,"
                " delivered_at, acknowledged_at, stale_reason, blind_case, created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (review_id, run_id, register_sha256, candidate_sha256, action,
                 verdict, source_chain, recipient, delivered_at, acknowledged_at,
                 stale_reason, blind_case, now))

    def record_delivery(self, delivery_id, run_id, review_id, recipient,
                        queued_at, delivered_at=None, acknowledged_at=None,
                        stale_reason=None):
        with self.transaction():
            self._connection.execute(
                "INSERT INTO deliveries(delivery_id, run_id, review_id, recipient,"
                " queued_at, delivered_at, acknowledged_at, stale_reason)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (delivery_id, run_id, review_id, recipient, queued_at,
                 delivered_at, acknowledged_at, stale_reason))

    def record_score(self, score_id, run_id, rubric_version, blind_case,
                     matched_pair, components, unavailable_reason=None,
                     checker_receipt=None, now=None):
        now = now or self.clock.iso()
        with self.transaction():
            self._connection.execute(
                "INSERT INTO scores(score_id, run_id, rubric_version, blind_case,"
                " matched_pair, components, unavailable_reason, checker_receipt,"
                " created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (score_id, run_id, rubric_version, blind_case, matched_pair,
                 canonical_bytes(components).decode("utf-8"), unavailable_reason,
                 canonical_bytes(checker_receipt) if checker_receipt is not None else None,
                 now))

    def scores_for(self, run_id):
        import json
        return [{**dict(row), "components": json.loads(row["components"])}
                for row in self._connection.execute(
                    "SELECT * FROM scores WHERE run_id=? ORDER BY blind_case",
                    (run_id,))]

    def reviews_for(self, run_id):
        return [dict(row) for row in self._connection.execute(
            "SELECT * FROM reviews WHERE run_id=? ORDER BY blind_case, review_id",
            (run_id,))]

    def deliveries_for(self, run_id):
        return [dict(row) for row in self._connection.execute(
            "SELECT * FROM deliveries WHERE run_id=? ORDER BY delivery_id",
            (run_id,))]

    # -- events ------------------------------------------------------------
    def _append_event(self, run_id, kind, payload, now):
        self._connection.execute(
            "INSERT INTO events(run_id, kind, payload_json, created_at)"
            " VALUES(?,?,?,?)",
            (run_id, kind, canonical_bytes(payload).decode("utf-8"), now))

    def append_event(self, run_id, kind, payload, now=None):
        now = now or self.clock.iso()
        with self.transaction():
            self._append_event(run_id, kind, payload, now)

    def events(self, run_id):
        import json
        return [{**dict(row), "payload": json.loads(row["payload_json"])}
                for row in self._connection.execute(
                    "SELECT * FROM events WHERE run_id=? ORDER BY event_id",
                    (run_id,))]

    # -- recovery and integrity -------------------------------------------
    def open_attempts(self, run_id):
        """Running jobs and attempts that a crash may have orphaned."""
        return [dict(row) for row in self._connection.execute(
            "SELECT j.job_key, j.state AS job_state, j.attempt, j.lease_holder,"
            " j.lease_expires_at, a.state AS attempt_state, a.started_at"
            " FROM jobs j LEFT JOIN attempts a"
            " ON a.job_key=j.job_key AND a.attempt=j.attempt"
            " WHERE j.run_id=? AND (j.state='running' OR a.state='running')"
            " ORDER BY j.job_key", (run_id,))]

    def check_artifacts(self):
        """Every recorded artifact must still match its digest on disk."""
        bad = []
        for row in self._connection.execute("SELECT sha256, location FROM artifacts"):
            path = self.artifact_root / row["location"][len("objects/"):]
            if not path.exists():
                bad.append({"sha256": row["sha256"], "reason": "missing"})
                continue
            if sha256_hex(path.read_bytes()) != row["sha256"]:
                bad.append({"sha256": row["sha256"], "reason": "digest mismatch"})
        return bad


def _decode_json(data):
    import json
    return json.loads(data)
