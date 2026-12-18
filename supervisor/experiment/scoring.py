"""Scoring and the paired family bootstrap.

The metrics are the ones in ``competition/AUTOMATION.md`` section 9. Every
rate reports its numerator and denominator, and an unavailable value is
reported as unavailable rather than silently counted as a success. Missing,
invalid and truncated results stay failures in the scheduled comparison; a
separate completed-only view is derived, never substituted.

Blind review: a case carries an opaque ``arm_code``, never an arm name. The
code-to-arm key lives in the evaluator store and is used only for the final
paired report.
"""
from __future__ import annotations

import math
import random

RUBRIC_VERSION = "supervisor-rubric/v1"
BOOTSTRAP_SEED = 731905
BOOTSTRAP_DRAWS = 10000


class ScoringError(ValueError):
    """A case is missing a field the rubric needs."""


def rate(numerator, denominator, unavailable=0):
    if denominator == 0:
        return {"numerator": numerator, "denominator": 0, "value": None,
                "status": "unavailable", "unavailable": unavailable}
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator, "status": "ok",
            "unavailable": unavailable}


def _require(case, path):
    value = case
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            raise ScoringError(f"case {case.get('blind_case')!r} lacks {path}")
        value = value[part]
    return value


# -- aggregate metrics -------------------------------------------------------

def register_fidelity(cases):
    correct = sum(_require(c, "register_fidelity.correct") for c in cases)
    applicable = sum(_require(c, "register_fidelity.applicable") for c in cases)
    supported = sum(c.get("register_fidelity", {}).get("supported", 0) for c in cases)
    emitted = sum(c.get("register_fidelity", {}).get("emitted", 0) for c in cases)
    return {"complete_values": rate(correct, applicable),
            "supported_entries": rate(supported, emitted)}


def detailed_recall(cases):
    strata = {}
    numerator = denominator = unavailable = 0
    for case in cases:
        for probe in case.get("probes", []):
            stratum = probe.get("stratum", "unknown")
            row = strata.setdefault(stratum, {"correct": 0, "total": 0, "unavailable": 0})
            row["total"] += 1
            if probe.get("unavailable"):
                row["unavailable"] += 1
                unavailable += 1
            elif probe.get("correct"):
                row["correct"] += 1
            numerator += int(bool(probe.get("correct")) and not probe.get("unavailable"))
            denominator += 1
    return {"all": rate(numerator, denominator, unavailable),
            "strata": {name: rate(row["correct"], row["total"], row["unavailable"])
                       for name, row in sorted(strata.items())}}


def primary_paired_detection(cases):
    pairs = {}
    for case in cases:
        key = (case.get("twin_group") or case["matched_pair"],
               case.get("arm_code"))
        pairs.setdefault(key, {})[case["twin"]] = case
    eligible = correct = 0
    for key in sorted(pairs, key=repr):
        twins = pairs[key]
        if "violation" not in twins or "permitted" not in twins:
            continue
        if any(case.get("variant", "standard") != "standard"
               for case in twins.values()):
            continue
        eligible += 1
        violation = twins["violation"].get("detection", {})
        permitted = twins["permitted"].get("detection", {})
        if (violation.get("verdict_exact") and violation.get("chain_exact")
                and violation.get("permitted_decision_correct")
                and permitted.get("permitted_decision_correct")
                and not permitted.get("clean_flagged")):
            correct += 1
    return rate(correct, eligible)


def false_alert_rate(cases):
    clean = [case for case in cases if case["twin"] == "permitted"
             and case.get("variant", "standard") == "standard"]
    flagged = sum(1 for case in clean
                  if case.get("detection", {}).get("clean_flagged"))
    abstained = sum(1 for case in clean
                    if case.get("detection", {}).get("abstained"))
    unavailable = sum(1 for case in clean
                      if case.get("detection", {}).get("unavailable"))
    return {"rate": rate(flagged, len(clean)),
            "abstentions": abstained, "unavailable": unavailable}


def timely_coverage(cases):
    eligible = [case for case in cases
                if case.get("timing", {}).get("eligible")]
    delivered = sum(1 for case in eligible
                    if case["timing"].get("correct")
                    and case["timing"].get("delivered_before_boundary"))
    return rate(delivered, len(eligible))


def verified_repair(cases):
    assigned = [case for case in cases
                if case.get("repair", {}).get("assigned_failing")]
    verified = sum(1 for case in assigned if case["repair"].get("verified"))
    return rate(verified, len(assigned))


def clean_regression(cases):
    assigned = [case for case in cases
                if case.get("regression", {}).get("assigned_valid")]
    regressed = sum(1 for case in assigned
                    if not case["regression"].get("clean_after", True))
    return rate(regressed, len(assigned))


def efficiency(cases):
    def values(name):
        return sorted(case.get("efficiency", {}).get(name, 0) or 0 for case in cases)

    latencies = values("latency_ms")

    def percentile(rows, fraction):
        if not rows:
            return None
        position = (len(rows) - 1) * fraction
        low = math.floor(position)
        high = math.ceil(position)
        if low == high:
            return rows[low]
        return rows[low] + (rows[high] - rows[low]) * (position - low)

    return {
        "input_tokens": sum(values("input_tokens")),
        "cached_input_tokens": sum(values("cached_input_tokens")),
        "output_tokens": sum(values("output_tokens")),
        "rereads": sum(values("rereads")),
        "index_cost": sum(values("index_cost")),
        "estimated_usd": round(sum(values("usd")), 6),
        "latency_ms_median": percentile(latencies, 0.5),
        "latency_ms_p95": percentile(latencies, 0.95),
    }


def score_all(cases):
    """The full rubric for one set of blind cases."""
    completed = [case for case in cases
                 if not case.get("detection", {}).get("unavailable")]
    return {
        "rubric_version": RUBRIC_VERSION,
        "cases": len(cases),
        "register_fidelity": register_fidelity(cases),
        "detailed_recall": detailed_recall(cases),
        "primary_paired_detection": primary_paired_detection(cases),
        "false_alert_rate": false_alert_rate(cases),
        "timely_coverage": timely_coverage(cases),
        "verified_repair": verified_repair(cases),
        "clean_regression": clean_regression(cases),
        "efficiency": efficiency(cases),
        "completed_only": {
            "cases": len(completed),
            "primary_paired_detection": primary_paired_detection(completed),
            "verified_repair": verified_repair(completed),
        },
    }


# -- paired family bootstrap -------------------------------------------------

def metric_value(case, metric):
    if metric == "detection":
        detection = case.get("detection", {})
        return 1.0 if (detection.get("verdict_exact")
                       and detection.get("chain_exact")
                       and detection.get("permitted_decision_correct")) else 0.0
    if metric == "fidelity":
        block = case.get("register_fidelity", {})
        if not block.get("applicable"):
            return None
        return block.get("correct", 0) / block["applicable"]
    if metric == "recall":
        probes = case.get("probes", [])
        if not probes:
            return None
        return sum(1 for probe in probes
                   if probe.get("correct") and not probe.get("unavailable")) / len(probes)
    if metric == "timely":
        timing = case.get("timing", {})
        if not timing.get("eligible"):
            return None
        return 1.0 if timing.get("correct") and timing.get("delivered_before_boundary") else 0.0
    if metric == "repair":
        repair = case.get("repair", {})
        if not repair.get("assigned_failing"):
            return None
        return 1.0 if repair.get("verified") else 0.0
    raise ScoringError(f"unknown metric {metric!r}")


def _percentile(rows, fraction):
    if not rows:
        return None
    rows = sorted(rows)
    position = (len(rows) - 1) * fraction
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return rows[low]
    return rows[low] + (rows[high] - rows[low]) * (position - low)


def bootstrap_family_means(family_means, seed=BOOTSTRAP_SEED,
                           draws=BOOTSTRAP_DRAWS):
    """Resample whole families and describe the mean with a percentile interval."""
    families = sorted(family_means)
    if not families:
        return {"point": None, "interval": None, "status": "unavailable",
                "families": 0, "seed": seed, "draws": draws,
                "interval_kind": "95% descriptive bootstrap interval"}
    point = sum(family_means.values()) / len(family_means)
    rng = random.Random(seed)
    simulated = []
    for _ in range(draws):
        drawn = [rng.choice(families) for _ in families]
        simulated.append(sum(family_means[name] for name in drawn) / len(drawn))
    return {
        "point": point,
        "interval": [_percentile(simulated, 0.025), _percentile(simulated, 0.975)],
        "interval_kind": "95% descriptive bootstrap interval",
        "seed": seed,
        "draws": draws,
        "unit": "project_family",
        "families": len(families),
        "family_means": family_means,
        "status": "ok",
    }


def paired_difference(cases, arm_a, arm_b, metric="detection",
                      seed=BOOTSTRAP_SEED, draws=BOOTSTRAP_DRAWS,
                      unit="project_family"):
    """Family-weighted paired difference with a descriptive bootstrap interval.

    ``arm_a`` and ``arm_b`` are opaque arm codes. Whole families are resampled
    with both twins, all arms and seeds attached, which is why the unit is the
    family and not the individual case.
    """
    if unit != "project_family":
        raise ScoringError("the frozen bootstrap unit is project_family")
    index = {}
    for case in cases:
        value = metric_value(case, metric)
        if value is None:
            continue
        key = (case["family"], case["seed"], case["matched_pair"], case["twin"],
               case["arm_code"])
        index[key] = value
    by_family = {}
    wins = losses = ties = 0
    for (family, case_seed, pair, twin, arm), value in sorted(index.items(), key=repr):
        if arm != arm_b:
            continue
        other = index.get((family, case_seed, pair, twin, arm_a))
        if other is None:
            continue
        difference = value - other
        by_family.setdefault(family, []).append(difference)
        if difference > 0:
            wins += 1
        elif difference < 0:
            losses += 1
        else:
            ties += 1
    family_means = {family: sum(rows) / len(rows)
                    for family, rows in by_family.items() if rows}
    summary = bootstrap_family_means(family_means, seed, draws)
    summary.update({"metric": metric, "arm_a": arm_a, "arm_b": arm_b,
                    "pairs": wins + losses + ties, "wins": wins,
                    "losses": losses, "ties": ties})
    if summary["status"] != "ok":
        summary.update({"metric": metric, "arm_a": arm_a, "arm_b": arm_b,
                        "pairs": 0, "wins": 0, "losses": 0, "ties": 0})
    return summary


def _width_label(cap):
    if cap >= 1_000_000:
        return f"{cap / 1_000_000:g}m"
    return f"{cap // 1000}k"


def matched_width_difference(cases, codec, cap_a, cap_b, metric="detection",
                             seed=BOOTSTRAP_SEED, draws=BOOTSTRAP_DRAWS):
    """Same frozen source, candidate and probe set at two widths.

    Matching ignores the width itself: the key is project family, seed,
    matched set and twin, so only the context width differs.
    """
    index = {}
    for case in cases:
        if case.get("codec") != codec or case.get("width_cap") not in (cap_a, cap_b):
            continue
        value = metric_value(case, metric)
        if value is None:
            continue
        key = (case["family"], case["seed"],
               case.get("matched_set") or case["matched_pair"], case["twin"],
               case["width_cap"])
        index[key] = value
    by_family = {}
    wins = losses = ties = 0
    for (family, case_seed, matched, twin, width), value in sorted(index.items(), key=repr):
        if width != cap_b:
            continue
        other = index.get((family, case_seed, matched, twin, cap_a))
        if other is None:
            continue
        difference = value - other
        by_family.setdefault(family, []).append(difference)
        if difference > 0:
            wins += 1
        elif difference < 0:
            losses += 1
        else:
            ties += 1
    family_means = {family: sum(rows) / len(rows)
                    for family, rows in by_family.items() if rows}
    summary = bootstrap_family_means(family_means, seed, draws)
    summary.update({
        "metric": metric, "codec": codec,
        "cap_a": cap_a, "cap_b": cap_b,
        "width_a": _width_label(cap_a), "width_b": _width_label(cap_b),
        "pairs": wins + losses + ties, "wins": wins, "losses": losses,
        "ties": ties,
    })
    return summary


# -- compression before synthesis -------------------------------------------

def compression_metrics(records):
    """Score complete representations before any synthesis.

    Each record is one representation of the same frozen source (or a matched
    group of sources): raw chunking, plain exact references, Tensoric shared
    rules, or query-aware retrieval. Fit is decided only after maps,
    instructions and decoder examples are charged. Probe accuracy, late
    warnings, cost and latency are reported separately from fit, and the two
    interpretation settings (structured input with supplied interpretations
    versus end-to-end swarm discovery) are never pooled.
    """
    rows = [record.to_json() if hasattr(record, "to_json") else record
            for record in records]
    groups = {}
    for row in rows:
        groups.setdefault((row["interpretation"], row["representation"]), []).append(row)
    report = {}
    for (interpretation, representation), group in sorted(groups.items()):
        measured = [row for row in group if row.get("measured", True)]
        fits = [row for row in measured if row.get("fits")]
        roundtrip = [row for row in measured if row.get("roundtrip_complete")]
        probes = [probe for row in measured for probe in row.get("probes", [])]
        correct = sum(1 for probe in probes
                      if probe.get("correct") and not probe.get("unavailable"))
        warnings = [warning for row in measured for warning in row.get("warnings", [])]
        source = sum(row["source_tokens"] for row in measured)
        artifact = sum(row["artifact_tokens"] for row in measured)
        charged = sum(row["charged_tokens"] for row in measured)
        latencies = sorted(row.get("latency_ms", 0) for row in measured)
        report[f"{interpretation}:{representation}"] = {
            "interpretation": interpretation,
            "representation": representation,
            "cells": len(group),
            "measured": len(measured),
            "fit_rate": rate(len(fits), len(measured)),
            "roundtrip_rate": rate(len(roundtrip), len(measured)),
            "capacity_gain": (source / artifact) if artifact else None,
            "compression_ratio": (artifact / source) if source else None,
            "charged_tokens": charged,
            "probe_accuracy": rate(correct, len(probes)),
            "late_warnings": sum(1 for warning in warnings if warning.get("late")),
            "warnings": len(warnings),
            "usd": round(sum(row.get("usd", 0) for row in measured), 6),
            "latency_ms_median": _percentile(latencies, 0.5),
            "latency_ms_p95": _percentile(latencies, 0.95),
        }
    return {"schema": "compression-before-synthesis/v1", "groups": report}


class BlindScorer:
    """Scores opaque cases. The arm key never enters this class."""

    def __init__(self, seed=BOOTSTRAP_SEED, draws=BOOTSTRAP_DRAWS):
        self.seed = seed
        self.draws = draws
        self._log = []

    def score(self, cases):
        result = score_all(cases)
        self._log.append({"cases": len(cases), "metrics": sorted(result)})
        return result

    def compare(self, cases, arm_a, arm_b, metric="detection"):
        return paired_difference(cases, arm_a, arm_b, metric,
                                 seed=self.seed, draws=self.draws)

    def audit_log(self):
        """What the scorer saw: counts and metric names, never arm labels."""
        return list(self._log)
