"""Metered provider attempts for the overnight calibration.

One physical transport is wrapped so that every attempt, including the
retries a client would make internally, passes through a persisted
reservation. The rules are the ones in ``competition/PROVIDER-OVERNIGHT.md``
step 2 and the recovery table in ``competition/AUTOMATION.md`` section 8:

* the canonical request digest covers model, messages, settings and the
  output cap, so two requests that differ only in a setting are distinct;
* a reservation is written atomically before dispatch and settled exactly
  once with the reported usage;
* a confirmed 429 releases its reservation and is retried with bounded
  exponential backoff, at most two retries per request and twenty physical
  attempts overall, with the counters persisted in SQLite;
* transport loss, a broken stream or missing usage keeps the reservation
  ``uncertain`` and is never resent automatically;
* the raw response and its usage are saved before the JSON, model or finish
  reason is validated;
* a settled receipt is reused without a second charge.

The module never opens a socket by itself. The caller supplies the
transport; :func:`supervisor.provider.savant_transport` is the live one and a
scripted function is used in tests.
"""
from __future__ import annotations

import json
import os
import random
import tempfile
from pathlib import Path

from ..contracts import canonical_bytes, digest, sha256_hex
from ..provider import ContextOverflow, RateLimit, measure_request
from .budget import Budget, BudgetCaps, BudgetError
from .util import Clock, parse_utc

RECEIPT_SCHEMA = "supervisor-calibration-receipt/v1"

# Admission limits for one calibration run. The manifest validator requires the
# live envelope to stay within these.
MAX_LOGICAL_REQUESTS = 16
MAX_INPUT_TOKENS = 262_144
MAX_OUTPUT_TOKENS = 81_920
MAX_USD = 0.10
MAX_HTTP_ATTEMPTS = 20
MAX_RETRIES_429 = 2
MAX_CONCURRENT = 1
ATTEMPT_WALL_SECONDS = 600
HARD_STOP_UTC = "2026-12-18T05:00:00Z"
USD_PER_MILLION_INPUT = 0.10
USD_PER_MILLION_OUTPUT = 0.50


class MeteringError(RuntimeError):
    """Base class for metered-attempt refusals and failures."""


class AdmissionClosed(MeteringError):
    """The run is paused, stopped, expired or out of budget."""


class AttemptLimit(MeteringError):
    """The per-request or overall physical-attempt limit is used up."""


class UncertainDispatch(MeteringError):
    """An attempt may have reached the provider; never resend it blindly."""


class ModelMismatch(MeteringError):
    """The returned model is absent or differs from the requested one."""


class MissingUsage(MeteringError):
    """The provider did not report complete usage."""


class TruncatedCompletion(MeteringError):
    """The provider stopped before a complete answer."""


class MalformedCompletion(MeteringError):
    """The completion was empty or was not the declared JSON object."""


class ReplayObjectError(MeteringError):
    """A saved receipt is missing, corrupt or belongs to another request."""


class LockHeld(MeteringError):
    """Another process owns the run lock."""


class ProcessLock:
    """One advisory lock per run directory, held for the process lifetime."""

    def __init__(self, path):
        self.path = Path(path)
        self._handle = None

    def acquire(self):
        if self._handle is not None:
            return self
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+")
        try:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise LockHeld(f"run lock {self.path} is held by another process")
        self._handle = handle
        return self

    def release(self):
        if self._handle is None:
            return
        import fcntl
        fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        self._handle.close()
        self._handle = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc_info):
        self.release()


def _atomic_write(path, data):
    path = Path(path)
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


def response_digest(content, finish_reason, usage):
    return sha256_hex(canonical_bytes({
        "content": content, "finish_reason": finish_reason, "usage": usage}))


def usage_counts(usage):
    """Return (input, output) from either provider naming, or (None, None).

    Reasoning is already part of ``completion_tokens``; it is never added a
    second time.
    """
    if not isinstance(usage, dict):
        return None, None
    input_tokens = usage.get("prompt_tokens", usage.get("input_tokens"))
    output_tokens = usage.get("completion_tokens", usage.get("output_tokens"))
    if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
        return None, None
    if input_tokens < 0 or output_tokens < 0:
        return None, None
    return input_tokens, output_tokens


def estimated_usd(input_tokens, output_tokens,
                  price_input=USD_PER_MILLION_INPUT,
                  price_output=USD_PER_MILLION_OUTPUT):
    return (input_tokens * price_input
            + output_tokens * price_output) / 1_000_000.0


def backoff_with_jitter(attempt, jitter=None):
    """Bounded exponential delay, jittered so parallel runs do not sync."""
    base = min(2 ** attempt, 30)
    draw = (jitter or random.random)()
    return base * (0.5 + draw)


def receipt_path(receipt_dir, logical_key):
    return Path(receipt_dir) / logical_key[:2] / f"{logical_key}.json"


def load_receipt(receipt_dir, logical_key):
    """Read and verify one saved receipt, or return None if absent."""
    path = receipt_path(receipt_dir, logical_key)
    if not path.is_file():
        return None
    try:
        receipt = json.loads(path.read_bytes())
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ReplayObjectError(f"receipt {path} is not JSON: {exc}") from exc
    if receipt.get("schema") != RECEIPT_SCHEMA:
        raise ReplayObjectError(f"receipt {path} has an unknown schema")
    if receipt.get("request_sha256") != logical_key:
        raise ReplayObjectError(f"receipt {path} belongs to another request")
    expected = response_digest(receipt.get("content"),
                               receipt.get("finish_reason"),
                               receipt.get("usage"))
    if receipt.get("response_sha256") != expected:
        raise ReplayObjectError(f"receipt {path} does not match its content")
    return receipt


class MeteredClient:
    """A transport wrapper that reserves, records and settles every attempt."""

    def __init__(self, store, run_id, budget, transport, receipt_dir,
                 clock=None, counter=None,
                 max_retries=MAX_RETRIES_429,
                 max_attempts_total=MAX_HTTP_ATTEMPTS,
                 attempt_wall_seconds=ATTEMPT_WALL_SECONDS,
                 sleep=None, jitter=None):
        self.store = store
        self.run_id = run_id
        self.budget = budget
        self.transport = transport
        self.receipt_dir = Path(receipt_dir)
        self.clock = clock if clock is not None else Clock()
        self.counter = counter
        self.max_retries = max_retries
        self.max_attempts_total = max_attempts_total
        self.attempt_wall_seconds = attempt_wall_seconds
        self._sleep = sleep
        self._jitter = jitter

    # -- durable inspection -------------------------------------------------
    def attempts(self, logical_key):
        return [row for row in self.store.requests_for(self.run_id)
                if row["logical_key"] == logical_key]

    def _control(self):
        run = self.store.get_run(self.run_id)
        if run["control"] != "running":
            raise AdmissionClosed(f"run control is {run['control']!r}")
        return run

    def _deadline(self):
        deadline = parse_utc(self.budget.caps.stop_at_utc)
        if deadline is None:
            return
        now = self.clock.now()
        if now >= deadline:
            raise AdmissionClosed(
                f"UTC deadline {self.budget.caps.stop_at_utc} has passed")
        if self.attempt_wall_seconds is not None:
            remaining = (deadline - now).total_seconds()
            if remaining < self.attempt_wall_seconds:
                raise AdmissionClosed(
                    f"only {remaining:.0f}s remain before the UTC deadline; "
                    f"one attempt needs {self.attempt_wall_seconds}s")

    def _dispatch(self, body):
        """Call the transport under a hard wall-clock limit.

        A socket timeout alone cannot bound a stuck stream, so the call runs in
        a daemon thread and an over-limit attempt is abandoned as uncertain:
        the thread may still be charged for, which is exactly why the
        reservation is never released automatically.
        """
        if not self.attempt_wall_seconds:
            return self.transport(body)
        import threading
        box = {}

        def target():
            try:
                box["value"] = self.transport(body)
            except BaseException as exc:  # noqa: BLE001 - re-raised below
                box["error"] = exc

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(self.attempt_wall_seconds)
        if thread.is_alive():
            from ..provider import TransportFailure
            raise TransportFailure(
                f"attempt exceeded its {self.attempt_wall_seconds}s wall limit")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _wait(self, attempt):
        delay = backoff_with_jitter(attempt, self._jitter)
        if self._sleep is not None:
            self._sleep(delay)
        else:
            import time
            time.sleep(delay)
        return delay

    # -- receipts -----------------------------------------------------------
    def receipt_path(self, logical_key):
        return receipt_path(self.receipt_dir, logical_key)

    def save_receipt(self, receipt):
        _atomic_write(self.receipt_path(receipt["request_sha256"]),
                      canonical_bytes(receipt))

    def load_receipt(self, logical_key):
        return load_receipt(self.receipt_dir, logical_key)

    # -- reservation --------------------------------------------------------
    def _reserve(self, body, measurement):
        logical_key = digest(body)
        max_output = body.get("max_tokens")
        if not isinstance(max_output, int) or max_output < 1:
            raise MeteringError("request needs a positive max_tokens")
        estimate = estimated_usd(measurement["tokens"], max_output)
        settings = {"reasoning_effort": body.get("reasoning_effort"),
                    "max_tokens": max_output,
                    "stream": bool(body.get("stream")),
                    "messages": len(body.get("messages") or [])}
        # One immediate transaction: the control check, both attempt limits,
        # the cap check and the reservation insert cannot interleave with a
        # second process.
        with self.store.transaction():
            self._control()
            self._deadline()
            all_rows = self.store.requests_for(self.run_id)
            if len(all_rows) >= self.max_attempts_total:
                raise AttemptLimit(
                    f"the run used its {self.max_attempts_total} attempt limit")
            rows = [row for row in all_rows if row["logical_key"] == logical_key]
            if len(rows) >= self.max_retries + 1:
                raise AttemptLimit(
                    f"request {logical_key[:12]} used its {self.max_retries} retries")
            attempt = len(rows) + 1
            request_id = f"req-{logical_key[:12]}-{attempt:03d}"
            try:
                reservation = self.budget.reserve(
                    measurement["tokens"], max_output, estimate,
                    job_key=None, request_id=request_id)
            except BudgetError as exc:
                raise AdmissionClosed(str(exc)) from exc
            self.store.record_request(
                request_id, self.run_id, logical_key, attempt,
                logical_key, body.get("model"), settings,
                reserved_input=measurement["tokens"],
                reserved_output=max_output, reserved_usd=estimate,
                status="reserved")
        return {"request_id": request_id, "reservation": reservation,
                "attempt": attempt, "logical_key": logical_key,
                "measured_input": measurement["tokens"],
                "max_output": max_output, "estimated_usd": estimate}

    # -- completion ---------------------------------------------------------
    def complete(self, body, input_cap=None):
        """Return one saved response for this digest, or dispatch it once.

        The digest is over the complete canonical body. Replays never reserve
        or dispatch.
        """
        logical_key = digest(body)
        receipt = self.load_receipt(logical_key)
        rows = self.attempts(logical_key)
        if receipt is not None:
            self._recover_settlement(logical_key, receipt, rows)
            self._validate(receipt)
            return self._as_response(receipt, replayed=True)
        if any(row["status"] in ("reserved", "uncertain") for row in rows):
            raise UncertainDispatch(
                f"request {logical_key[:12]} has an open attempt; "
                "reconcile with provider records before sending it again")

        if self.counter is None:
            raise MeteringError("a measured token counter is required")
        measurement = measure_request(body, self.counter)
        if input_cap is not None and measurement["tokens"] > input_cap:
            raise ContextOverflow(
                measurement["tokens"], input_cap,
                "complete request exceeds the input cap",
                measurement["sections"], logical_key)

        while True:
            self._control()
            self._deadline()
            reserved = self._reserve(body, measurement)
            try:
                result = self._dispatch(body)
            except RateLimit:
                self.budget.release(reserved["reservation"], reason="confirmed 429")
                self.store.finish_request(reserved["request_id"], "rate_limited",
                                          finish_reason="rate_limited")
                used = reserved["attempt"]
                if used >= self.max_retries + 1:
                    raise
                self._wait(used)
                continue
            except BaseException as exc:
                self.budget.mark_uncertain(reserved["reservation"],
                                           reason=type(exc).__name__)
                self.store.finish_request(reserved["request_id"], "uncertain",
                                          finish_reason=type(exc).__name__)
                raise UncertainDispatch(
                    f"attempt {reserved['request_id']} may have reached the "
                    f"provider ({type(exc).__name__}); reconcile before retry"
                ) from exc

            receipt = self._receipt(body, result, reserved)
            # Preserve the raw answer and usage before any validation.
            self.save_receipt(receipt)
            input_tokens, output_tokens = usage_counts(receipt["usage"])

            if receipt["model_matches"] is not True:
                self._close(reserved, input_tokens, output_tokens, "model_mismatch")
                raise ModelMismatch(
                    f"requested {receipt['model_requested']!r}, returned "
                    f"{receipt['model_returned']!r}")
            if input_tokens is None or output_tokens is None:
                self._close(reserved, None, None, "uncertain",
                            reason="missing usage")
                raise MissingUsage(
                    f"attempt {reserved['request_id']} has no complete usage")
            if receipt["finish_reason"] != "stop":
                self._close(reserved, input_tokens, output_tokens, "truncated")
                raise TruncatedCompletion(
                    f"finish reason {receipt['finish_reason']!r}")
            self._settle(reserved, receipt, input_tokens, output_tokens)
            return self._as_response(receipt, replayed=False)

    def _receipt(self, body, result, reserved):
        if not isinstance(result, dict):
            result = {}
        content = result.get("content")
        usage = result.get("usage")
        returned = result.get("model")
        return {
            "schema": RECEIPT_SCHEMA,
            "request_sha256": reserved["logical_key"],
            "attempt": reserved["attempt"],
            "model_requested": body.get("model"),
            "model_returned": returned,
            "model_present": returned is not None,
            "model_matches": (returned == body.get("model")
                              if returned is not None else None),
            "content": content,
            "finish_reason": result.get("finish_reason"),
            "usage": usage,
            "seconds": result.get("seconds"),
            "provider_request_id": (result.get("id")
                                    or result.get("provider_request_id")),
            "response_sha256": response_digest(
                content, result.get("finish_reason"), usage),
            "measured_input_tokens": reserved["measured_input"],
            "max_output_tokens": reserved["max_output"],
            "estimated_usd": reserved["estimated_usd"],
        }

    def _close(self, reserved, input_tokens, output_tokens, status,
               reason=None):
        if input_tokens is None or output_tokens is None:
            self.budget.mark_uncertain(reserved["reservation"],
                                       reason=reason or status)
            self.store.finish_request(reserved["request_id"], "uncertain",
                                      finish_reason=status)
            return
        self.budget.settle(reserved["reservation"], input_tokens, output_tokens)
        self.store.finish_request(reserved["request_id"], status,
                                  usage_input=input_tokens,
                                  usage_output=output_tokens,
                                  finish_reason=status)

    def _settle(self, reserved, receipt, input_tokens, output_tokens):
        self.budget.settle(reserved["reservation"], input_tokens, output_tokens)
        self.store.finish_request(
            reserved["request_id"], "completed",
            usage_input=input_tokens, usage_output=output_tokens,
            finish_reason=receipt["finish_reason"],
            provider_request_id=receipt.get("provider_request_id"),
            response_sha256=receipt["response_sha256"])

    def _recover_settlement(self, logical_key, receipt, rows):
        """Settle a reservation whose receipt was saved before the crash."""
        input_tokens, output_tokens = usage_counts(receipt.get("usage"))
        if input_tokens is None or output_tokens is None:
            return
        open_rows = [row for row in rows
                     if row["status"] in ("reserved", "uncertain")]
        reservations = {row["request_id"]: row
                        for row in self.store.list_reservations(self.run_id)}
        for row in open_rows:
            reservation = reservations.get(row["request_id"])
            if reservation is None:
                continue
            if reservation["status"] == "settled":
                continue
            if reservation["status"] == "reserved":
                self.budget.settle(reservation["reservation_id"],
                                   input_tokens, output_tokens)
            elif reservation["status"] == "uncertain":
                self.budget.reconcile(reservation["reservation_id"],
                                      input_tokens, output_tokens)
            self.store.finish_request(
                row["request_id"], "completed",
                usage_input=input_tokens, usage_output=output_tokens,
                finish_reason=receipt.get("finish_reason"),
                provider_request_id=receipt.get("provider_request_id"),
                response_sha256=receipt["response_sha256"])

    @staticmethod
    def _validate(receipt):
        """A saved failure stays a failure on replay; it is never upgraded."""
        if receipt.get("model_matches") is not True:
            raise ModelMismatch(
                f"requested {receipt.get('model_requested')!r}, returned "
                f"{receipt.get('model_returned')!r}")
        input_tokens, output_tokens = usage_counts(receipt.get("usage"))
        if input_tokens is None or output_tokens is None:
            raise MissingUsage(
                f"request {receipt.get('request_sha256', '')[:12]} has no "
                "complete usage")
        if receipt.get("finish_reason") != "stop":
            raise TruncatedCompletion(
                f"finish reason {receipt.get('finish_reason')!r}")
        return input_tokens, output_tokens

    @staticmethod
    def _as_response(receipt, replayed):
        return {
            "request_sha256": receipt["request_sha256"],
            "requested_model": receipt["model_requested"],
            "model": receipt["model_returned"],
            "model_matches": receipt["model_matches"],
            "content": receipt["content"],
            "finish_reason": receipt["finish_reason"],
            "usage": receipt["usage"],
            "usage_missing": usage_counts(receipt["usage"]) == (None, None),
            "seconds": receipt.get("seconds"),
            "provider_request_id": receipt.get("provider_request_id"),
            "measured_input_tokens": receipt.get("measured_input_tokens"),
            "replayed": replayed,
        }


def nonstreaming(body):
    """The body actually dispatched: calibration never uses the stream parser.

    The streaming parser fills in the requested model when a chunk omits it.
    Removing the stream settings makes the returned model an explicit field,
    and the canonical digest covers exactly what was sent.
    """
    return {key: value for key, value in body.items()
            if key not in ("stream", "stream_options")}


class MeteredExtractorClient:
    """Adapter that gives ``SavantExtractor`` a metered ``complete_json``.

    The model must be present and match, usage must be complete and the finish
    reason normal. The raw answer is already saved by :class:`MeteredClient`
    before this validation runs.
    """

    def __init__(self, client, input_cap=None):
        self.client = client
        self.input_cap = input_cap

    def complete_json(self, body, input_cap=None):
        cap = self.input_cap if input_cap is None else input_cap
        response = self.client.complete(nonstreaming(body), input_cap=cap)
        if response["model_matches"] is not True:
            raise ModelMismatch(
                f"requested {response['requested_model']!r}, returned "
                f"{response['model']!r}")
        if response["usage_missing"]:
            raise MissingUsage("the provider reported no usage")
        if response["finish_reason"] != "stop":
            raise TruncatedCompletion(
                f"finish reason {response['finish_reason']!r}")
        content = response["content"]
        if not isinstance(content, str) or not content.strip():
            raise MalformedCompletion("completion content is empty")
        try:
            value = json.loads(content)
        except json.JSONDecodeError as exc:
            raise MalformedCompletion(
                f"completion is not valid JSON: {exc}") from exc
        if not isinstance(value, dict):
            raise MalformedCompletion("completion JSON must be an object")
        return value, response


def calibration_budget(store, run_id, provider, clock=None, live=True,
                       allow_live=True):
    """A live-enforcing budget built from the frozen provider envelope."""
    return Budget(store, run_id, caps=BudgetCaps.from_provider(provider),
                  live=live, allow_live=allow_live,
                  clock=clock if clock is not None else Clock())
