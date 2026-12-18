"""Ports between the experiment loop and the engineering pipeline.

E2 (provider), E3 (builders, authority) and E4 (packing, reader) plug in here.
Until they exist, :mod:`supervisor.experiment.mocks` supplies deterministic
implementations with the same signatures. The loop never imports a builder or
reader directly, so swapping a mock for the real component changes one wiring
line in the runner.

Every provider call goes through a ``call`` function supplied by the executor.
That function reserves budget, records the request, dispatches, settles and
returns the response. A port that bypassed it would escape accounting, so the
ports take the callable instead of a raw provider.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from ..contracts import digest


@dataclass(frozen=True)
class ProviderRequest:
    model: str
    prompt: dict
    settings: dict
    max_output_tokens: int = 1024
    expect: str = "text"

    def prompt_sha256(self):
        return digest({"prompt": self.prompt, "expect": self.expect})

    def settings_sha256(self):
        return digest(self.settings)

    def to_json(self):
        return {
            "model": self.model,
            "prompt": self.prompt,
            "settings": self.settings,
            "max_output_tokens": self.max_output_tokens,
            "expect": self.expect,
        }


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    usage_input: int | None
    usage_output: int | None
    finish_reason: str
    provider_request_id: str | None = None
    status: str = "ok"
    cached: bool = False

    def to_json(self):
        return {
            "text": self.text,
            "usage_input": self.usage_input,
            "usage_output": self.usage_output,
            "finish_reason": self.finish_reason,
            "provider_request_id": self.provider_request_id,
            "status": self.status,
            "cached": self.cached,
        }


@runtime_checkable
class Provider(Protocol):
    """E2 surface: one completion, no budgeting of its own."""

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        ...


@runtime_checkable
class Builder(Protocol):
    """E3: extract a validated claim ledger from an eligible prefix."""

    def build(self, prefix, width, call):
        ...


@runtime_checkable
class Packer(Protocol):
    """E4: encode a ledger into a frozen register under a cap."""

    def pack(self, ledger, codec, cap):
        ...


@runtime_checkable
class Reader(Protocol):
    """E4: review one candidate against one frozen register."""

    def review(self, register, candidate, mode, call):
        ...


@runtime_checkable
class Checker(Protocol):
    """Independent verification of a forked worker branch."""

    def verify(self, candidate, branch):
        ...


class Call:
    """Signature of the executor's metered provider call."""

    def __call__(self, request: ProviderRequest) -> ProviderResponse:  # pragma: no cover - typing aid
        raise NotImplementedError
