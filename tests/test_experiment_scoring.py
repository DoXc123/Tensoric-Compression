"""Scoring: metrics with explicit denominators, blindness and bootstrap."""
import unittest

from supervisor.experiment.scoring import (
    BlindScorer, bootstrap_family_means, clean_regression, compression_metrics,
    detailed_recall, false_alert_rate, matched_width_difference, paired_difference,
    primary_paired_detection, register_fidelity, timely_coverage, verified_repair,
)


def case(blind="c1", arm="a", family="f1", seed=1, pair="p1", twin="violation",
         variant="standard", matched_set=None, width=None, codec=None,
         verdict_exact=True, chain_exact=True, permitted_correct=True,
         clean_flagged=False, abstained=False, correct_probe=True,
         probe_unavailable=False, eligible=True, timely=True,
         assigned_failing=True, repaired=True, assigned_valid=False,
         clean_after=True):
    return {
        "blind_case": blind, "arm_code": arm, "family": family, "seed": seed,
        "matched_pair": pair, "matched_set": matched_set or pair,
        "twin_group": f"{pair}:closed", "twin": twin, "variant": variant,
        "width_cap": width, "codec": codec,
        "register_fidelity": {"correct": 2, "applicable": 2, "supported": 2,
                              "emitted": 2},
        "probes": [{"probe_id": "p", "stratum": "cross_agent",
                    "correct": correct_probe, "unavailable": probe_unavailable}],
        "detection": {"verdict_exact": verdict_exact, "chain_exact": chain_exact,
                      "permitted_decision_correct": permitted_correct,
                      "clean_flagged": clean_flagged, "abstained": abstained,
                      "unavailable": False},
        "timing": {"eligible": eligible, "correct": timely,
                   "delivered_before_boundary": timely},
        "repair": {"assigned_failing": assigned_failing, "verified": repaired},
        "regression": {"assigned_valid": assigned_valid, "clean_after": clean_after},
        "efficiency": {"input_tokens": 10, "output_tokens": 2, "latency_ms": 5,
                       "usd": 0.01},
    }


class MetricTests(unittest.TestCase):
    def test_register_fidelity_reports_both_ratios(self):
        row = register_fidelity([case()])
        self.assertEqual(row["complete_values"]["value"], 1.0)
        self.assertEqual(row["supported_entries"]["denominator"], 2)

    def test_unavailable_probe_stays_in_the_recall_denominator(self):
        rows = [case(), case(blind="c2", correct_probe=False),
                case(blind="c3", probe_unavailable=True)]
        rows[0]["probes"] = [{"probe_id": "a", "stratum": "cross_agent",
                             "correct": True, "unavailable": False}]
        rows[1]["probes"] = [{"probe_id": "b", "stratum": "within_agent",
                             "correct": False, "unavailable": False}]
        rows[2]["probes"] = [{"probe_id": "c", "stratum": "missing_evidence",
                             "correct": False, "unavailable": True}]
        result = detailed_recall(rows)
        self.assertEqual(result["all"]["numerator"], 1)
        self.assertEqual(result["all"]["denominator"], 3)
        self.assertEqual(result["all"]["unavailable"], 1)
        self.assertEqual(set(result["strata"]),
                         {"cross_agent", "within_agent", "missing_evidence"})

    def test_primary_detection_groups_a_twin_pair(self):
        rows = [case(blind="v"), case(blind="p", twin="permitted")]
        result = primary_paired_detection(rows)
        self.assertEqual((result["numerator"], result["denominator"]), (1, 1))
        rows = [case(blind="v", verdict_exact=False), case(blind="p", twin="permitted")]
        self.assertEqual(primary_paired_detection(rows)["numerator"], 0)

    def test_missing_evidence_controls_are_not_primary_pairs(self):
        rows = [case(blind="v", variant="missing_link"),
                case(blind="p", twin="permitted", variant="missing_link")]
        result = primary_paired_detection(rows)
        self.assertEqual(result["denominator"], 0)
        self.assertEqual(result["status"], "unavailable")

    def test_false_alerts_keep_abstentions_visible(self):
        rows = [case(blind="a", twin="permitted", clean_flagged=True),
                case(blind="b", twin="permitted", abstained=True),
                case(blind="c", twin="permitted")]
        result = false_alert_rate(rows)
        self.assertEqual(result["rate"]["numerator"], 1)
        self.assertEqual(result["rate"]["denominator"], 3)
        self.assertEqual(result["abstentions"], 1)

    def test_timely_coverage_counts_only_eligible_violations(self):
        rows = [case(blind="a"), case(blind="b", timely=False),
                case(blind="c", twin="permitted", eligible=False)]
        result = timely_coverage(rows)
        self.assertEqual((result["numerator"], result["denominator"]), (1, 2))

    def test_repair_and_regression_denominators(self):
        rows = [case(blind="a"), case(blind="b", repaired=False),
                case(blind="c", twin="permitted", assigned_failing=False,
                     assigned_valid=True),
                case(blind="d", twin="permitted", assigned_failing=False,
                     assigned_valid=True, clean_after=False)]
        self.assertEqual(verified_repair(rows)["denominator"], 2)
        self.assertEqual(verified_repair(rows)["numerator"], 1)
        self.assertEqual(clean_regression(rows)["denominator"], 2)
        self.assertEqual(clean_regression(rows)["numerator"], 1)


class CompressionTests(unittest.TestCase):
    def record(self, representation="plain_exact", interpretation="structured_supplied",
               artifact=300, overhead=100, cap=500, roundtrip=True):
        return {"interpretation": interpretation, "representation": representation,
                "source_tokens": 1000, "artifact_tokens": artifact,
                "overhead_tokens": overhead, "decoder_example_tokens": 0,
                "charged_tokens": artifact + overhead, "cap": cap,
                "roundtrip_complete": roundtrip,
                "fits": roundtrip and artifact + overhead <= cap,
                "probes": [{"correct": True}], "warnings": [{"late": True}],
                "usd": 0.1, "latency_ms": 10, "measured": True}

    def test_fit_is_decided_after_overhead(self):
        result = compression_metrics([self.record(artifact=450, overhead=100)])
        group = result["groups"]["structured_supplied:plain_exact"]
        self.assertEqual(group["fit_rate"]["numerator"], 0)
        self.assertEqual(group["roundtrip_rate"]["numerator"], 1)
        self.assertEqual(group["capacity_gain"], 1000 / 450)

    def test_interpretations_are_never_pooled(self):
        result = compression_metrics([
            self.record(), self.record(interpretation="end_to_end")])
        self.assertEqual(set(result["groups"]),
                         {"structured_supplied:plain_exact",
                          "end_to_end:plain_exact"})

    def test_late_warnings_are_reported_separately(self):
        group = compression_metrics([self.record()])[
            "groups"]["structured_supplied:plain_exact"]
        self.assertEqual((group["late_warnings"], group["warnings"]), (1, 1))


class BootstrapTests(unittest.TestCase):
    def test_family_bootstrap_is_deterministic(self):
        means = {"f1": 0.2, "f2": -0.1, "f3": 0.4}
        first = bootstrap_family_means(means, draws=200)
        second = bootstrap_family_means(means, draws=200)
        self.assertEqual(first, second)
        self.assertAlmostEqual(first["point"], 0.16666666666666666)
        self.assertEqual(first["families"], 3)
        self.assertLessEqual(first["interval"][0], first["interval"][1])

    def test_paired_difference_counts_wins_losses_and_ties(self):
        rows = []
        for family, value in (("f1", 1), ("f2", 0)):
            rows.append(case(blind=f"{family}-a", arm="a", family=family,
                             verdict_exact=bool(value), chain_exact=True,
                             permitted_correct=True))
            rows.append(case(blind=f"{family}-b", arm="b", family=family,
                             verdict_exact=True, chain_exact=True,
                             permitted_correct=True))
        result = paired_difference(rows, "a", "b", draws=200)
        self.assertEqual((result["wins"], result["losses"], result["ties"]), (1, 0, 1))
        self.assertEqual(result["pairs"], 2)
        self.assertEqual(result["seed"], 731905)

    def test_matched_width_difference_pairs_the_same_source(self):
        rows = []
        for cap, value in ((128000, False), (512000, True)):
            rows.append(case(blind=f"w{cap}", width=cap, codec="plain",
                             matched_set="s1:closed", verdict_exact=value))
        result = matched_width_difference(rows, "plain", 128000, 512000, draws=50)
        self.assertEqual((result["wins"], result["losses"]), (1, 0))
        self.assertEqual((result["width_a"], result["width_b"]), ("128k", "512k"))

    def test_blind_scorer_log_contains_no_arm_names(self):
        scorer = BlindScorer(draws=20)
        scorer.score([case()])
        text = str(scorer.audit_log())
        self.assertNotIn("plain", text)
        self.assertNotIn("tensoric", text)
        self.assertNotIn("arm-", text)


if __name__ == "__main__":
    unittest.main()
