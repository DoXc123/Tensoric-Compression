"""Recovery policy for interrupted or uncertain experiment work.

The table is the one in ``competition/AUTOMATION.md`` section 8. A condition
is classified from a recorded failure, then mapped to a decision describing
what happens to the reservation, the request, the candidate and new
admissions. Applying a decision is idempotent: a crash during recovery must
not release a reservation twice or archive a result twice.

Replay mode is separate and deliberately strict: every outbound call is
refused and a missing cache entry is a visible failure, never a fresh call.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .manifest import verify_frozen_manifest

MAX_RETRIES_429 = 2


class RecoveryError(RuntimeError):
    """A recovery action cannot be applied."""


class OutboundRefused(RecoveryError):
    """Replay mode tried to make a real call."""


class MissingCacheEntry(RecoveryError):
    """Replay mode needed a response that was never recorded."""


class RetriesExhausted(RecoveryError):
    """The frozen retry allowance for a request hash is used up."""


CONDITIONS = (
    "confirmed_429",
    "transport_uncertain",
    "truncated_output",
    "malformed_output",
    "invalid_citation",
    "hidden_state_exposure",
    "candidate_advanced",
    "worker_crash",
    "stale_lease",
    "deadline",
    "budget_exhausted",
    "stop",
)


@dataclass(frozen=True)
class RecoveryDecision:
    condition: str
    action: str
    keep_reservation: bool = False
    release_reservation: bool = False
    retry_allowed: bool = False
    max_retries: int | None = None
    quarantine: bool = False
    freeze_dispatch: bool = False
    admit_new: bool = True
    archive: bool = False
    suppress_delivery: bool = False
    record_incomplete: bool = False
    notes: str = ""

    def to_json(self):
        return {
            "condition": self.condition,
            "action": self.action,
            "keep_reservation": self.keep_reservation,
            "release_reservation": self.release_reservation,
            "retry_allowed": self.retry_allowed,
            "max_retries": self.max_retries,
            "quarantine": self.quarantine,
            "freeze_dispatch": self.freeze_dispatch,
            "admit_new": self.admit_new,
            "archive": self.archive,
            "suppress_delivery": self.suppress_delivery,
            "record_incomplete": self.record_incomplete,
            "notes": self.notes,
        }


POLICY = {
    "confirmed_429": RecoveryDecision(
        "confirmed_429", "release_backoff_retry", release_reservation=True,
        retry_allowed=True, max_retries=MAX_RETRIES_429,
        notes="keep the same request hash, add jitter, reduce concurrency"),
    "transport_uncertain": RecoveryDecision(
        "transport_uncertain", "preserve_and_reconcile", keep_reservation=True,
        notes="reconcile with provider records before any duplicate send"),
    "truncated_output": RecoveryDecision(
        "truncated_output", "store_failure", notes="a larger allowance is a new diagnostic condition"),
    "malformed_output": RecoveryDecision(
        "malformed_output", "store_failure", notes="no silent replacement"),
    "invalid_citation": RecoveryDecision(
        "invalid_citation", "reject_claims", notes="reject unsupported claims"),
    "hidden_state_exposure": RecoveryDecision(
        "hidden_state_exposure", "quarantine", quarantine=True,
        freeze_dispatch=True, admit_new=False,
        notes="freeze dispatch on cross-branch or secret leakage"),
    "candidate_advanced": RecoveryDecision(
        "candidate_advanced", "archive_and_reschedule", archive=True,
        suppress_delivery=True,
        notes="schedule a fresh eligible review if allowed"),
    "worker_crash": RecoveryDecision(
        "worker_crash", "reconcile_and_resume", record_incomplete=True,
        notes="reuse immutable artifacts, resume from a confirmed boundary"),
    "stale_lease": RecoveryDecision(
        "stale_lease", "reconcile_and_resume", record_incomplete=True,
        notes="reclaiming a lease does not prove the remote operation failed"),
    "deadline": RecoveryDecision(
        "deadline", "settle_and_archive", admit_new=False, archive=True,
        notes="no new requests, archive partial results"),
    "budget_exhausted": RecoveryDecision(
        "budget_exhausted", "settle_and_archive", admit_new=False, archive=True,
        notes="no new requests, archive partial results"),
    "stop": RecoveryDecision(
        "stop", "settle_and_archive", admit_new=False, archive=True,
        notes="a stopped run keeps its frozen manifest"),
}


def classify(record):
    """Map one recorded failure to a condition. Order is the priority."""
    if record.get("secret_leaked") or record.get("cross_branch_exposure"):
        return "hidden_state_exposure"
    if record.get("citation_valid") is False:
        return "invalid_citation"
    if record.get("deadline_reached"):
        return "deadline"
    if record.get("budget_exhausted"):
        return "budget_exhausted"
    if record.get("stopped"):
        return "stop"
    if record.get("candidate_changed") or record.get("candidate_advanced"):
        return "candidate_advanced"
    if record.get("lease_expired"):
        return "stale_lease"
    if record.get("worker_alive") is False or record.get("worker_crash"):
        return "worker_crash"
    status = record.get("status") or record.get("http_status")
    if status in (429, "429", "rate_limited"):
        return "confirmed_429"
    if record.get("usage_missing") or record.get("transport_lost") \
            or status in ("transport", "timeout"):
        return "transport_uncertain"
    if record.get("finish_reason") == "length" or status == "truncated":
        return "truncated_output"
    if record.get("malformed") or status == "malformed":
        return "malformed_output"
    raise RecoveryError(f"no recovery condition for {record!r}")


def decide(condition):
    try:
        return POLICY[condition]
    except KeyError as exc:
        raise RecoveryError(f"unknown condition {condition!r}") from exc


@dataclass
class RecoveryPorts:
    """Side effects, supplied by the runner or a test fake."""

    release_reservation: object = None
    mark_uncertain: object = None
    archive_result: object = None
    reschedule: object = None
    quarantine: object = None
    freeze_dispatch: object = None
    stop_admission: object = None
    reconcile: object = None
    record_incomplete: object = None
    suppress_delivery: object = None


class RecoveryController:
    def __init__(self, max_retries=MAX_RETRIES_429):
        self.max_retries = max_retries
        self._retries = {}
        self._applied = set()

    def retries_used(self, request_hash):
        return self._retries.get(request_hash, 0)

    def register_retry(self, request_hash):
        used = self._retries.get(request_hash, 0)
        if used >= self.max_retries:
            raise RetriesExhausted(
                f"{request_hash[:12]} already used {used} retries")
        self._retries[request_hash] = used + 1
        return self._retries[request_hash]

    def handle(self, record, ports=None, subject="request"):
        """Classify one failure, apply its decision and return both."""
        condition = classify(record)
        decision = decide(condition)
        actions = self.apply(decision, ports or RecoveryPorts(), subject)
        return decision, actions

    def apply(self, decision, ports, subject="request"):
        token = (decision.condition, decision.action, subject)
        if token in self._applied:
            return {"applied": False, "reason": "already applied",
                    "condition": decision.condition, "actions": []}
        actions = []
        if decision.release_reservation and ports.release_reservation:
            ports.release_reservation(subject)
            actions.append("released reservation")
        if decision.keep_reservation and ports.mark_uncertain:
            ports.mark_uncertain(subject)
            actions.append("marked reservation uncertain")
        if decision.archive and ports.archive_result:
            ports.archive_result(subject)
            actions.append("archived result")
        if decision.archive and ports.reschedule:
            ports.reschedule(subject)
            actions.append("scheduled fresh review")
        if decision.quarantine and ports.quarantine:
            ports.quarantine(subject)
            actions.append("quarantined run")
        if decision.freeze_dispatch and ports.freeze_dispatch:
            ports.freeze_dispatch(subject)
            actions.append("froze dispatch")
        if not decision.admit_new and ports.stop_admission:
            ports.stop_admission(subject)
            actions.append("stopped admission")
        if decision.suppress_delivery and ports.suppress_delivery:
            ports.suppress_delivery(subject)
            actions.append("suppressed delivery")
        if decision.record_incomplete and ports.record_incomplete:
            ports.record_incomplete(subject)
            actions.append("recorded incomplete boundary")
        if decision.keep_reservation and ports.reconcile:
            ports.reconcile(subject)
            actions.append("reconciled with provider records")
        self._applied.add(token)
        return {"applied": True, "condition": decision.condition,
                "actions": actions}

    def resume(self, run_manifest_json, frozen_manifest):
        """A paused run may only resume against the same frozen manifest."""
        return verify_frozen_manifest(run_manifest_json, frozen_manifest)


class ReplayGuard:
    """Refuse outbound calls and serve only saved responses."""

    def __init__(self):
        self.refused = []
        self.served = []

    def call(self, key, cache):
        if key not in cache:
            self.refused.append(key)
            raise MissingCacheEntry(f"no saved response for {key!r}")
        self.served.append(key)
        return cache[key]

    def outbound(self, key):
        self.refused.append(key)
        raise OutboundRefused(f"replay mode refuses outbound call {key!r}")
