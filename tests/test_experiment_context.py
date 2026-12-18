"""L4 context planning: packet counts, utilization, overflow and matching."""
import unittest

from supervisor.experiment.context import (
    BASES, ContextError, archive_fit, compression_record, matched_key,
    overflow_cells, partition_utilization, plan_matrix, planned_packets,
    source_allowance, stress_check, unique_source_tokens, width_label,
    width_labels,
)

CAPS = [128000, 256000, 512000, 1000000, 2000000, 3200000]
RESERVE = 32000


class WidthTests(unittest.TestCase):
    def test_labels_and_allowance(self):
        self.assertEqual(width_labels(CAPS),
                         ["128k", "256k", "512k", "1m", "2m", "3.2m"])
        self.assertEqual(width_label(3200000), "3.2m")
        self.assertEqual(source_allowance(128000, RESERVE), 96000)
        with self.assertRaises(ContextError):
            source_allowance(32000, RESERVE)

    def test_packet_counts_match_the_frozen_table(self):
        expected = {
            300312: [4, 2, 1, 1, 1, 1],
            1000336: [11, 5, 3, 2, 1, 1],
            2000128: [21, 9, 5, 3, 2, 1],
            3000344: [32, 14, 7, 4, 2, 1],
            4800224: [51, 22, 11, 5, 3, 2],
            8000152: [84, 36, 17, 9, 5, 3],
        }
        for source, counts in expected.items():
            self.assertEqual([planned_packets(source, cap, RESERVE)
                              for cap in CAPS], counts, source)

    def test_matrix_covers_every_run_and_width(self):
        runs = [{"target": 4800000, "source_tokens": 4800224, "source_sha256": "a" * 64},
                {"target": 8000000, "source_tokens": 8000152, "source_sha256": "b" * 64}]
        rows = plan_matrix(runs, CAPS, RESERVE, overflow_targets=(4800000, 8000000))
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(row["overflow"] for row in rows))
        self.assertTrue(all(row["stage"] == "L4" for row in rows))


class UtilizationTests(unittest.TestCase):
    def test_nonfinal_fill_requirement(self):
        result = partition_utilization([96000, 96000, 12000], 96000, 0.95)
        self.assertTrue(result["passes"])
        result = partition_utilization([50000, 250000], 96000, 0.95)
        self.assertFalse(result["passes"])
        self.assertEqual(result["underfilled"], [0])

    def test_stress_requires_every_criterion(self):
        packets = [96000, 96000, 96000, 12000]
        result = stress_check(300000, 128000, packets, RESERVE,
                              cross_packet_dependency=True,
                              basis="measured_local")
        self.assertTrue(result["stressed"], result["criteria"])
        self.assertIn("measured_local", BASES)
        self.assertEqual(result["packets"], 4)

    def test_a_single_packet_is_not_stressed(self):
        result = stress_check(90000, 128000, [90000], RESERVE)
        self.assertFalse(result["criteria"]["at_least_two_packets"])
        self.assertFalse(result["stressed"])

    def test_provider_confirmation_needs_actual_usage(self):
        packets = [96000, 96000, 96000, 12000]
        unconfirmed = stress_check(300000, 128000, packets, RESERVE,
                                   cross_packet_dependency=True,
                                   basis="provider_confirmed")
        self.assertFalse(unconfirmed["criteria"]["basis_confirmed"])
        self.assertFalse(unconfirmed["stressed"])
        confirmed = stress_check(300000, 128000, packets, RESERVE,
                                 cross_packet_dependency=True,
                                 basis="provider_confirmed",
                                 provider_input_tokens=120000)
        self.assertTrue(confirmed["stressed"])

    def test_a_call_over_the_cap_fails_its_cell(self):
        result = stress_check(300000, 128000, [96000, 96000, 96000, 12000],
                              RESERVE, cross_packet_dependency=True,
                              basis="provider_confirmed",
                              provider_input_tokens=130000)
        self.assertFalse(result["criteria"]["provider_within_cap"])
        self.assertFalse(result["stressed"])


class OverflowTests(unittest.TestCase):
    def test_overflow_cells_stay_partitioned(self):
        for target in (4800224, 8000152):
            result = overflow_cells(CAPS, target, RESERVE)
            self.assertTrue(result["overflow"])
            self.assertEqual(result["largest_width_cap"], 3200000)
            self.assertEqual(result["largest_width"], "3.2m")
            self.assertEqual(result["builder_kind"], "partitioned")
            self.assertEqual([cell["packets"] for cell in result["cells"]],
                             [planned_packets(target, cap, RESERVE) for cap in CAPS])

    def test_a_small_target_is_a_whole_prefix_trial(self):
        result = overflow_cells(CAPS, 2000000, RESERVE)
        self.assertFalse(result["overflow"])
        self.assertEqual(result["builder_kind"], "whole_prefix")

    def test_archive_fit_reproduces_the_preflight_table(self):
        # 4.8M high overlap: both fit; 8M high overlap: only Tensoric.
        self.assertEqual(archive_fit(2696514, RESERVE, CAPS), [3200000])
        self.assertEqual(archive_fit(1858391, RESERVE, CAPS), [2000000, 3200000])
        self.assertEqual(archive_fit(4494573, RESERVE, CAPS), [])
        self.assertEqual(archive_fit(3097972, RESERVE, CAPS), [3200000])
        # 8M low overlap: neither fits.
        self.assertEqual(archive_fit(4494360, RESERVE, CAPS), [])
        self.assertEqual(archive_fit(4494361, RESERVE, CAPS), [])

    def test_matched_key_carries_width_codec_and_source(self):
        base = matched_key("project", 4800000, "a" * 64, 128000, codec="plain")
        self.assertIn("128000", base)
        self.assertIn("plain", base)
        self.assertNotEqual(base, matched_key("project", 4800000, "a" * 64,
                                              256000, codec="plain"))
        self.assertNotEqual(base, matched_key("project", 4800000, "a" * 64,
                                              128000, codec="tensoric"))


class SourceCountingTests(unittest.TestCase):
    def test_duplicates_and_boilerplate_are_separate(self):
        records = [
            {"payload_sha256": "a", "tokens": 10, "kind": "message"},
            {"payload_sha256": "a", "tokens": 10, "kind": "message"},
            {"payload_sha256": "b", "tokens": 5, "kind": "marker"},
        ]
        result = unique_source_tokens(records)
        self.assertEqual(result["raw_tokens"], 25)
        self.assertEqual(result["unique_tokens"], 15)
        self.assertEqual(result["duplicate_read_tokens"], 10)
        self.assertEqual(result["boilerplate_tokens"], 5)
        self.assertEqual(result["effective_tokens"], 10)
        self.assertEqual(result["distinct_payloads"], 2)

    def test_compression_record_charges_everything_before_fit(self):
        record = compression_record("plain_exact", 1000, 300, 250, cap=500,
                                    roundtrip_complete=True)
        self.assertEqual(record.charged_tokens, 550)
        self.assertFalse(record.fits)
        self.assertAlmostEqual(record.capacity_gain, 1000 / 300)
        self.assertTrue(compression_record("tensoric_shared", 1000, 300, 100,
                                           cap=500,
                                           roundtrip_complete=True).fits)
        with self.assertRaises(ContextError):
            compression_record("magic", 1, 1, 0, cap=1, roundtrip_complete=True)


if __name__ == "__main__":
    unittest.main()
