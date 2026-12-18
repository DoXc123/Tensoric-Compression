"""E7 automation loop for the supervisor experiment.

This package owns the experiment infrastructure around the engineering
pipeline: scenario generation, simulated owner behaviour, durable scheduling,
budget reservations, blind scoring and recovery. It talks to the builder,
packer, reader and provider (E2-E4) only through the small ports in
:mod:`supervisor.experiment.ports`, so the loop can be developed and tested
offline while those components are still being written.

Nothing here performs a live provider call. The offline example manifest has
zero live calls, zero spend and no permission to alter an application, and the
CLI refuses a live envelope that is not separately frozen.
"""
from __future__ import annotations

__version__ = "0.1.0"

SCHEMA = "supervisor-experiment/v1"
