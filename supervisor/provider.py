"""Model provider boundary: canonical requests, a durable attempt ledger and replay.

The provider never silently repeats a request whose outcome is unknown. A
reservation is written before dispatch. A confirmed rate limit releases it and
allows a bounded retry of the same request hash. Transport loss leaves the
reservation uncertain, because the provider may already have charged for it.
A cached response is reused across restarts without another dispatch.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile

from .contracts import canonical_bytes, digest

MODEL = "subq-savant-1.4"
LEDGER_SCHEMA = "supervisor-provider-ledger/v1"
RESPONSE_SCHEMA = "supervisor-provider-response/v1"
PROMPTS = Path(__file__).resolve().parent / "prompts"
PROMPT_NAME = re.compile(r"[a-z][a-z0-9_-]*")

# The six widths compared in the L4 context sweep (competition/CONTEXT-SWEEP.md).
CONTEXT_LIMITS = (128_000, 256_000, 512_000, 1_000_000, 2_000_000, 3_200_000)
PROMPT_RESERVE = 16_000
CARRY_RESERVE = 16_000
MESSAGE_OVERHEAD = 4
REPLY_PRIMING = 2


class ProviderError(RuntimeError):
    """Base class for provider failures."""


class ContextOverflow(ProviderError):
    """A complete request would exceed its declared input cap.

    Raised before dispatch, so nothing is charged. ``sections`` gives the
    measured size of each part and ``request_sha256`` identifies the request.
    """

    def __init__(self, measured, cap, reason, sections=None, request_sha256=None):
        self.measured_tokens = measured
        self.cap = cap
        self.reason = reason
        self.sections = dict(sections or {})
        self.request_sha256 = request_sha256
        super().__init__(
            f"request needs {measured} tokens but the input cap is {cap} ({reason})")


class MissingRecord(ProviderError):
    """Replay was requested for a request that has no saved response."""


class UncertainAttempt(ProviderError):
    """A previous dispatch may have charged for this request."""


class RateLimited(ProviderError):
    """Every allowed attempt received a confirmed rate limit."""


class TransportFailure(ProviderError):
    """The request may or may not have reached the provider."""


class TruncatedResponse(ProviderError):
    """The provider stopped before the answer was complete."""

    def __init__(self, response):
        self.response = response
        super().__init__(f"incomplete generation ({response.get('finish_reason')!r})")


class MalformedResponse(ProviderError):
    """The completion was empty or was not the declared JSON."""

    def __init__(self, message, response):
        self.response = response
        super().__init__(message)


class RateLimit(ProviderError):
    """A confirmed 429. The attempt was not charged and may be retried."""

    def __init__(self, message="rate limited", retry_after=None):
        self.retry_after = retry_after
        super().__init__(message)


def backoff(attempt):
    """Deterministic delay before retry number ``attempt`` (1-based)."""
    return min(2 ** attempt, 30)


def approximate_counter(text):
    """Fixture estimate only: four UTF-8 bytes per token.

    This is deterministic and dependency free, but it is not a tokenizer.
    Reports that use it must label the count as a fixture estimate.
    """
    if not isinstance(text, str):
        raise TypeError("token counting needs text")
    return max(1, (len(text.encode("utf-8")) + 3) // 4)


approximate_counter.name = "fixture-approx"
approximate_counter.measured = False


def tiktoken_counter(name="o200k_base"):
    """Measured local counter using the project's Phase 1B tokenizer."""
    import tiktoken
    encoding = tiktoken.get_encoding(name)
    def count(text):
        if not isinstance(text, str):
            raise TypeError("token counting needs text")
        return len(encoding.encode_ordinary(text))
    count.name = name
    count.measured = True
    return count


def context_allowances(cap, prompt_reserve=PROMPT_RESERVE,
                       carry_reserve=CARRY_RESERVE):
    """Split one numeric input cap into framing, carry and source allowances."""
    if type(cap) is not int or cap <= 0:
        raise ValueError("input cap must be a positive integer")
    if type(prompt_reserve) is not int or prompt_reserve < 0:
        raise ValueError("prompt reserve must be a nonnegative integer")
    if type(carry_reserve) is not int or carry_reserve < 0:
        raise ValueError("carry reserve must be a nonnegative integer")
    if prompt_reserve + carry_reserve >= cap:
        raise ValueError("reserves must leave room for source material")
    return {"input_cap": cap,
            "prompt_reserve": prompt_reserve,
            "carry_reserve": carry_reserve,
            "source_allowance": cap - prompt_reserve - carry_reserve}


def measure_request(body, counter):
    """Measure the complete input of a chat request with the supplied counter.

    Every message is charged its role, content and framing overhead, plus the
    reply priming. Output allowance is a separate provider limit and is not
    part of this input measurement.
    """
    if not callable(counter):
        raise ProviderError("a token counter is required")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ProviderError("request has no messages")
    sections = {}
    total = 0
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise ProviderError("invalid message")
        role, content = message.get("role", ""), message.get("content")
        if not isinstance(role, str) or not isinstance(content, str):
            raise ProviderError("message role and content must be text")
        size = MESSAGE_OVERHEAD + counter(role) + counter(content)
        sections[f"message_{index}_{role}"] = size
        total += size
    sections["reply_priming"] = REPLY_PRIMING
    total += REPLY_PRIMING
    return {"tokens": total, "sections": sections}


def request_tokens(body, counter):
    return measure_request(body, counter)["tokens"]


class AttemptLedger:
    """One canonical JSON record per request hash, written atomically."""

    STATES = ("new", "reserved", "released", "uncertain", "settled")

    def __init__(self, root):
        self.root = Path(root)

    def path(self, fingerprint):
        if not isinstance(fingerprint, str) or len(fingerprint) != 64:
            raise ValueError("invalid request fingerprint")
        return self.root / f"{fingerprint}.json"

    def read(self, fingerprint):
        path = self.path(fingerprint)
        if not path.is_file():
            return {"schema": LEDGER_SCHEMA, "request_sha256": fingerprint,
                    "state": "new", "attempts": [], "response": None}
        record = json.loads(path.read_bytes())
        if record.get("schema") != LEDGER_SCHEMA or record.get("request_sha256") != fingerprint:
            raise ProviderError("ledger record does not match its request")
        return record

    def _write(self, fingerprint, record):
        document = {**record, "schema": LEDGER_SCHEMA, "request_sha256": fingerprint}
        data = canonical_bytes(document)
        path = self.path(fingerprint)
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
        return document

    def reserve(self, fingerprint, attempt):
        record = self.read(fingerprint)
        if record["state"] not in ("new", "released"):
            raise UncertainAttempt(
                f"request {fingerprint[:12]} is {record['state']}; refusing a new dispatch")
        record["state"] = "reserved"
        record["attempts"] = [*record["attempts"],
                              {"attempt": attempt, "outcome": "reserved"}]
        return self._write(fingerprint, record)

    def _close(self, fingerprint, attempt, outcome, **changes):
        record = self.read(fingerprint)
        if record["state"] != "reserved":
            raise ProviderError("no reservation to close")
        if not record["attempts"] or record["attempts"][-1]["attempt"] != attempt:
            raise ProviderError("attempt does not match the reservation")
        record["attempts"][-1] = {**record["attempts"][-1], "outcome": outcome}
        record.update(changes)
        return self._write(fingerprint, record)

    def release(self, fingerprint, attempt, reason):
        return self._close(fingerprint, attempt, "released", state="released",
                           reason=reason, response=None)

    def uncertain(self, fingerprint, attempt, reason):
        return self._close(fingerprint, attempt, "uncertain", state="uncertain",
                           reason=reason, response=None)

    def settle(self, fingerprint, attempt, response):
        return self._close(fingerprint, attempt, "settled", state="settled",
                           reason=None, response=response)


def _normalize_response(result, body, fingerprint, attempt,
                        measurement=None, cap=None):
    if not isinstance(result, dict):
        raise ProviderError("transport returned no response object")
    usage = result.get("usage")
    returned_model = result.get("model")
    return {
        "schema": RESPONSE_SCHEMA,
        "request_sha256": fingerprint,
        "attempt": attempt,
        "requested_model": body.get("model"),
        "model": returned_model or body.get("model"),
        "model_matches": (returned_model == body.get("model")
                          if returned_model is not None else None),
        "content": result.get("content"),
        "finish_reason": result.get("finish_reason"),
        "usage": usage,
        "usage_missing": usage is None,
        "seconds": result.get("seconds"),
        "measured_input_tokens": measurement["tokens"] if measurement else None,
        "input_cap": cap,
        "replayed": False,
    }


class ProviderClient:
    """Dispatch through a transport while preserving one charge per request."""

    def __init__(self, ledger, transport, max_attempts=3, sleep=None,
                 backoff_fn=backoff, counter=None, input_cap=None):
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        self.ledger = ledger
        self.transport = transport
        self.max_attempts = max_attempts
        self._sleep = sleep
        self.backoff = backoff_fn
        self.counter = counter
        self.input_cap = input_cap

    def _wait(self, attempt):
        if self._sleep is not None:
            self._sleep(self.backoff(attempt))
        else:
            import time
            time.sleep(self.backoff(attempt))

    def complete(self, body, input_cap=None):
        """Return the one saved response for this request, or dispatch it once.

        With a numeric input cap the complete request is measured first. An
        over-limit request raises :class:`ContextOverflow` before any ledger
        reservation, so it is never sent and never charged.
        """
        cap = self.input_cap if input_cap is None else input_cap
        measurement = None
        if cap is not None:
            if self.counter is None:
                raise ProviderError("a token counter is required to enforce an input cap")
            measurement = measure_request(body, self.counter)
            if measurement["tokens"] > cap:
                raise ContextOverflow(
                    measurement["tokens"], cap,
                    "complete request exceeds the input cap",
                    measurement["sections"], digest(body))
        measured = measurement["tokens"] if measurement else None
        fingerprint = digest(body)
        record = self.ledger.read(fingerprint)
        if record["state"] == "settled":
            return {**record["response"], "replayed": True,
                    "measured_input_tokens": measured,
                    "input_cap": cap}
        if record["state"] in ("reserved", "uncertain"):
            raise UncertainAttempt(
                f"request {fingerprint[:12]} is {record['state']}; "
                "reconcile with provider records before sending it again")
        attempts = len(record["attempts"])
        while attempts < self.max_attempts:
            attempts += 1
            self.ledger.reserve(fingerprint, attempts)
            try:
                result = self.transport(body)
            except RateLimit as exc:
                self.ledger.release(fingerprint, attempts, str(exc))
                if attempts >= self.max_attempts:
                    raise RateLimited(
                        f"request {fingerprint[:12]} was rate limited "
                        f"{attempts} times") from exc
                self._wait(attempts)
                continue
            except BaseException as exc:
                self.ledger.uncertain(fingerprint, attempts, type(exc).__name__)
                raise
            response = _normalize_response(result, body, fingerprint, attempts,
                                           measurement, cap)
            self.ledger.settle(fingerprint, attempts, response)
            return response
        raise RateLimited(f"request {fingerprint[:12]} exhausted its attempts")

    def complete_json(self, body, input_cap=None):
        """Return ``(value, response)`` only for a complete, valid JSON answer."""
        response = self.complete(body, input_cap=input_cap)
        if response["finish_reason"] != "stop":
            raise TruncatedResponse(response)
        content = response["content"]
        if not isinstance(content, str) or not content.strip():
            raise MalformedResponse("completion content is empty", response)
        try:
            value = json.loads(content)
        except json.JSONDecodeError as exc:
            raise MalformedResponse(
                f"completion content is not valid JSON: {exc}", response) from exc
        return value, response


def savant_transport(body, timeout=600, progress=None):
    """Live transport. Imports the network client only when it is used."""
    from urllib.error import HTTPError, URLError

    from pilot import complete
    try:
        return complete(body, timeout=timeout, progress=progress)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 429:
            raise RateLimit("SubQ HTTP 429", retry_after=None) from None
        raise TransportFailure(f"SubQ HTTP {code}") from None
    except URLError as exc:
        raise TransportFailure(f"SubQ connection failed ({exc.reason})") from exc


def chat_body(system, user, model=MODEL, max_tokens=20000,
              reasoning_effort="low", stream=True):
    """Build the OpenAI-compatible request both the live and fake paths see."""
    body = {
        "model": model,
        "max_tokens": max_tokens,
        "reasoning_effort": reasoning_effort,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
    }
    if stream:
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
    return body


def load_prompt(name):
    """Read a frozen prompt template by its file stem."""
    if not isinstance(name, str) or PROMPT_NAME.fullmatch(name) is None:
        raise ValueError(f"invalid prompt name {name!r}")
    path = PROMPTS / f"{name}.md"
    if not path.is_file():
        raise FileNotFoundError(f"no prompt named {name!r}")
    return path.read_text(encoding="utf-8")
