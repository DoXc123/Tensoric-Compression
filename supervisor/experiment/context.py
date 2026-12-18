"""L4 context-sweep planning, matching and token-utilization checks.

The frozen settings live in ``comparison.context_sweep``. Every measured
history is expanded across all input caps and both codecs, and the same frozen
source bytes, candidate pairs and evidence probes are used at every width.
This module only plans and checks; it never calls a model.

Three bases are kept apart, because a local estimate is not a provider fact:

``mock``
    Synthetic values from the offline fixtures.
``measured_local``
    Counts from the pinned local tokenizer (``o200k_base``).
``provider_confirmed``
    Usage reported by the provider for the actual request.

The measurement contract is the one already implemented by
``competition.context_scale``; its saved receipt is the local preflight this
planner consumes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..contracts import canonical_bytes, sha256_hex

BASES = ("mock", "measured_local", "provider_confirmed")
STAGE = "L4"
REPRESENTATIONS = ("raw_chunking", "plain_exact", "tensoric_shared",
                   "query_aware_retrieval")
INTERPRETATIONS = ("structured_supplied", "end_to_end")


class ContextError(ValueError):
    """Inconsistent context-sweep settings or measurements."""


def sweep_settings(manifest):
    return manifest.get("comparison", {}).get("context_sweep")


def reserve_tokens(manifest):
    comparison = manifest.get("comparison", {})
    sweep = sweep_settings(manifest) or {}
    return comparison.get("narrow_carry_cap", 0) + sweep.get("prompt_reserve", 0)


def source_allowance(cap, reserve):
    allowance = cap - reserve
    if allowance <= 0:
        raise ContextError("the reserve leaves no source allowance")
    return allowance


def width_label(cap):
    if cap >= 1_000_000:
        return f"{cap / 1_000_000:g}m"
    return f"{cap // 1000}k"


def width_labels(caps):
    return [width_label(cap) for cap in caps]


def endpoint_arm(cap, comparison):
    builders = comparison.get("builders", {})
    for width, field in (("narrow", "narrow_input_cap"),
                         ("wide", "wide_input_cap")):
        if comparison.get(field) == cap:
            for arm in sorted(builders):
                if builders[arm][0] == width and builders[arm][1] == "plain":
                    return arm
    return None


def planned_packets(source_tokens, cap, reserve):
    """Raw extraction calls for one pass, as in the CONTEXT-SWEEP table."""
    if source_tokens <= 0:
        raise ContextError("source tokens must be positive")
    return max(1, math.ceil(source_tokens / source_allowance(cap, reserve)))


def plan_matrix(runs, caps, reserve, overflow_targets=()):
    """One row per (measured run, width): packets, stress and overflow."""
    rows = []
    for run in runs:
        source = run["source_tokens"]
        for cap in caps:
            packets = planned_packets(source, cap, reserve)
            rows.append({
                "project_id": run.get("project_id", "context-fixture"),
                "target": run.get("target"),
                "source_tokens": source,
                "source_sha256": run.get("source_sha256"),
                "width_cap": cap,
                "width": width_label(cap),
                "stage": STAGE,
                "packets": packets,
                "stressed": source > cap,
                "overflow": run.get("target") in set(overflow_targets),
                "source_allowance": source_allowance(cap, reserve),
            })
    return rows


def partition_utilization(packet_tokens, allowance, minimum_fill):
    """At least ``minimum_fill`` of every nonfinal source allowance."""
    if not packet_tokens:
        raise ContextError("no packets to check")
    nonfinal = list(packet_tokens[:-1])
    fills = [tokens / allowance for tokens in nonfinal]
    underfilled = [index for index, fill in enumerate(fills)
                   if fill < minimum_fill]
    return {
        "nonfinal_fills": fills,
        "minimum_fill": minimum_fill,
        "passes": not underfilled,
        "underfilled": underfilled,
        "final_tokens": packet_tokens[-1],
    }


def stress_check(source_tokens, cap, packet_tokens, reserve,
                 minimum_fill=0.95, cross_packet_dependency=False,
                 ordered_coverage=True, basis="mock",
                 provider_input_tokens=None):
    """The frozen stress criterion, with its basis stated explicitly."""
    if basis not in BASES:
        raise ContextError(f"unknown basis {basis!r}")
    allowance = source_allowance(cap, reserve)
    utilization = partition_utilization(packet_tokens, allowance, minimum_fill)
    criteria = {
        "measured_source_exceeds_width": source_tokens > cap,
        "at_least_two_packets": len(packet_tokens) >= 2,
        "complete_ordered_coverage": bool(ordered_coverage)
        and sum(packet_tokens) == source_tokens,
        "cross_packet_dependency": bool(cross_packet_dependency),
        "nonfinal_utilization": utilization["passes"],
        "provider_within_cap": provider_input_tokens is None
        or provider_input_tokens <= cap,
        "basis_confirmed": basis != "provider_confirmed"
        or provider_input_tokens is not None,
    }
    return {
        "width_cap": cap,
        "width": width_label(cap),
        "stage": STAGE,
        "basis": basis,
        "source_tokens": source_tokens,
        "packets": len(packet_tokens),
        "packet_tokens": list(packet_tokens),
        "source_allowance": allowance,
        "utilization": utilization,
        "provider_input_tokens": provider_input_tokens,
        "criteria": criteria,
        "stressed": all(criteria.values()),
    }


def overflow_cells(caps, target, reserve):
    """Overflow cells keep B/D as the largest *partitioned* builder."""
    largest = max(caps)
    cells = [{"width_cap": cap, "width": width_label(cap),
              "packets": planned_packets(target, cap, reserve),
              "overflow": target > cap}
             for cap in caps]
    return {
        "target": target,
        "overflow": target > largest,
        "largest_width_cap": largest,
        "largest_width": width_label(largest),
        "cells": cells,
        "builder_kind": "partitioned" if target > largest else "whole_prefix",
    }


def archive_fit(archive_tokens, reserve, caps):
    return [cap for cap in caps if archive_tokens + reserve <= cap]


def matched_key(project_id, target, source_sha256, cap, stage=STAGE,
                codec="plain"):
    """Durable key: the same source at every width, distinct per codec."""
    return "|".join((str(project_id), str(target), str(cap), stage, codec,
                    str(source_sha256)[:16]))


def unique_source_tokens(records, boilerplate_kinds=("marker",)):
    """Count payloads once, then remove boilerplate-only events.

    ``records`` rows need ``payload_sha256``, ``tokens`` and ``kind``.
    """
    raw = sum(row["tokens"] for row in records)
    seen = set()
    unique = 0
    duplicate_tokens = 0
    boilerplate = 0
    for row in records:
        key = row["payload_sha256"]
        if key in seen:
            duplicate_tokens += row["tokens"]
            continue
        seen.add(key)
        unique += row["tokens"]
        if row["kind"] in boilerplate_kinds:
            boilerplate += row["tokens"]
    return {
        "raw_tokens": raw,
        "unique_tokens": unique,
        "duplicate_read_tokens": duplicate_tokens,
        "boilerplate_tokens": boilerplate,
        "effective_tokens": unique - boilerplate,
        "distinct_payloads": len(seen),
    }


@dataclass(frozen=True)
class CompressionRecord:
    representation: str
    interpretation: str
    source_tokens: int
    artifact_tokens: int
    overhead_tokens: int
    decoder_example_tokens: int
    cap: int
    roundtrip_complete: bool
    width_cap: int | None = None
    codec: str | None = None
    probes: tuple = ()
    warnings: tuple = ()
    usd: float = 0.0
    latency_ms: float = 0.0
    measured: bool = True

    @property
    def charged_tokens(self):
        return self.artifact_tokens + self.overhead_tokens + self.decoder_example_tokens

    @property
    def fits(self):
        return bool(self.roundtrip_complete and self.charged_tokens <= self.cap)

    @property
    def capacity_gain(self):
        if not self.artifact_tokens:
            return None
        return self.source_tokens / self.artifact_tokens

    def to_json(self):
        return {
            "representation": self.representation,
            "interpretation": self.interpretation,
            "source_tokens": self.source_tokens,
            "artifact_tokens": self.artifact_tokens,
            "overhead_tokens": self.overhead_tokens,
            "decoder_example_tokens": self.decoder_example_tokens,
            "charged_tokens": self.charged_tokens,
            "cap": self.cap,
            "roundtrip_complete": self.roundtrip_complete,
            "fits": self.fits,
            "capacity_gain": self.capacity_gain,
            "width_cap": self.width_cap,
            "codec": self.codec,
            "probes": list(self.probes),
            "warnings": list(self.warnings),
            "usd": self.usd,
            "latency_ms": self.latency_ms,
            "measured": self.measured,
        }


def compression_record(representation, source_tokens, artifact_tokens,
                       overhead_tokens, cap, roundtrip_complete,
                       decoder_example_tokens=0,
                       interpretation="structured_supplied", **extra):
    if representation not in REPRESENTATIONS:
        raise ContextError(f"unknown representation {representation!r}")
    if interpretation not in INTERPRETATIONS:
        raise ContextError(f"unknown interpretation {interpretation!r}")
    return CompressionRecord(
        representation=representation, interpretation=interpretation,
        source_tokens=source_tokens, artifact_tokens=artifact_tokens,
        overhead_tokens=overhead_tokens, decoder_example_tokens=decoder_example_tokens,
        cap=cap, roundtrip_complete=bool(roundtrip_complete), **extra)


def source_digest(records):
    return sha256_hex(canonical_bytes(list(records)))
