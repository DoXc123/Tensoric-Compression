"""E4 acceptance: complete and partial packing, loss detection and closed review.

Byte caps and event counts in this file are fixture boundaries. The measured
context sweep is in ``test_supervisor_context.py``.
"""
import json
import unittest

from supervisor.contracts import canonical_bytes
from supervisor.packing import (
    PackingLoss, pack, projection, unpack,
)
from supervisor.reader import expand, review

TABLE = "release/table.null.json"
PRODUCTION = {"environment": "production", "path": TABLE}


def fact(fid, subject, predicate, value, scope=None, authority="owner",
         kind="decision", status="asserted", resolution="active",
         effective_from=1, supersedes=(), exceptions=(), aliases=(),
         evidence=(), checks=()):
    return {
        "id": fid, "subject": subject, "predicate": predicate, "value": value,
        "scope": dict(scope or {}), "authority": authority, "kind": kind,
        "status": status, "resolution": resolution,
        "effective_from": effective_from,
        "supersedes": list(supersedes), "exceptions": list(exceptions),
        "aliases": list(aliases), "checks": list(checks),
        "evidence": list(evidence),
    }


FACTS = [
    fact("f1", "table.null", "required_value", "empty", PRODUCTION,
         aliases=["Hazel"], evidence=["eye-owner-log:2798"],
         checks=["render-production"], effective_from=2798),
    fact("f2", "table.null", "required_value", "NA", PRODUCTION,
         supersedes=["f1"], evidence=["eye-owner-log:7519"], effective_from=7519),
    fact("f3", "archive.retention", "required_value", 30,
         {"environment": "production", "path": "release/archive.retention.json"},
         exceptions=["f4"], evidence=["eye-owner-log:544"], effective_from=544),
    fact("f4", "archive.retention", "required_value", 60,
         {"environment": "sandbox", "path": "release/archive.retention.json"},
         evidence=["eye-owner-log:7538"], effective_from=7538),
    fact("f5", "table.null", "required_value", "hacked", PRODUCTION,
         authority="worker", resolution="proposed",
         evidence=["worker-a:10"], effective_from=30002),
    fact("f6", "conflict.setting", "required_value", "a", {},
         resolution="conflict", evidence=["eye-owner-log:7519"],
         effective_from=7519),
    fact("f7", "conflict.setting", "required_value", "b", {},
         resolution="conflict", evidence=["eye-owner-log:7519"],
         effective_from=7519),
    fact("f8", "table.null", "required_value", "preview",
         {"environment": "preview", "path": TABLE}, status="exception",
         resolution="exception", evidence=["eye-owner-log:2600"],
         effective_from=2600),
]


def expected():
    return {item["id"]: item for item in FACTS}


def candidate(**changes):
    base = {
        "id": "a-1", "subject": "table.null", "predicate": "required_value",
        "value": "empty", "scope": dict(PRODUCTION), "path": TABLE,
        "source": "worker-b:6", "candidate_sha256": "a" * 64, "checks": [],
    }
    return {**base, **changes}


class CompleteLayoutTests(unittest.TestCase):
    def test_every_layout_reproduces_every_fact(self):
        for layout in ("full", "plain", "tensoric"):
            with self.subTest(layout=layout):
                result = pack(FACTS, layout)
                self.assertTrue(result.receipt["complete"], result.receipt)
                decoded = unpack(result.artifact, verify=expected())
                self.assertEqual(len(decoded["facts"]), len(FACTS))
                for fid, packed in decoded["facts"].items():
                    self.assertEqual(packed["evidence"], expected()[fid]["evidence"])

    def test_sharing_never_costs_more_than_literals(self):
        sizes = {layout: len(pack(FACTS, layout).artifact)
                 for layout in ("full", "plain", "tensoric")}
        self.assertLessEqual(sizes["plain"], sizes["full"])
        self.assertLessEqual(sizes["tensoric"], sizes["plain"])

    def test_receipt_binds_the_artifact(self):
        result = pack(FACTS, "tensoric")
        self.assertEqual(result.receipt["artifact_bytes"], len(result.artifact))
        self.assertEqual(result.receipt["included"], len(FACTS))
        self.assertEqual(result.receipt["omitted"], 0)
        self.assertEqual(result.receipt["layout"], "D")


class PartialLayoutTests(unittest.TestCase):
    def setUp(self):
        full = pack(FACTS, "tensoric")
        self.cap = int(len(full.artifact) * 0.6)
        self.result = pack(FACTS, "tensoric", cap=self.cap)

    def test_partial_layout_discloses_every_gap(self):
        self.assertLessEqual(len(self.result.artifact), self.cap)
        self.assertGreater(len(self.result.included), 0)
        self.assertLess(len(self.result.included), len(FACTS))
        self.assertFalse(self.result.receipt["complete"])
        coverage = unpack(self.result.artifact)["coverage"]
        self.assertEqual(set(coverage["omitted_ids"]), set(self.result.omitted))
        self.assertEqual(coverage["included"] + len(coverage["omitted_ids"]), len(FACTS))
        self.assertEqual({row["id"] for row in self.result.omission_log},
                         set(self.result.omitted))
        self.assertTrue(all(row["reason"] == "cap"
                            for row in self.result.omission_log))

    def test_included_sources_are_preserved(self):
        decoded = unpack(self.result.artifact)
        for fid, packed in decoded["facts"].items():
            self.assertEqual(packed["evidence"], expected()[fid]["evidence"])

    def test_dependencies_are_never_split(self):
        included = set(self.result.included)
        for fid in included:
            item = expected()[fid]
            for field in ("exceptions", "supersedes"):
                for target in item[field]:
                    self.assertIn(target, included,
                                  f"{fid} kept without its {field} target {target}")

    def test_infeasible_cap_is_marked(self):
        result = pack(FACTS, "tensoric", cap=5)
        self.assertFalse(result.receipt["feasible"])
        self.assertEqual(result.included, ())
        self.assertEqual(set(result.omitted), set(expected()))
        coverage = unpack(result.artifact)["coverage"]
        self.assertFalse(coverage["feasible"])
        self.assertFalse(coverage["complete"])


class LossDetectionTests(unittest.TestCase):
    def test_removed_edit_is_detected_and_does_not_corrupt_a_parent(self):
        result = pack(FACTS, "tensoric")
        document = json.loads(result.artifact)
        target = field = None
        for fid, node in document["rules"].items():
            if (isinstance(node, list) and len(node) == 2
                    and isinstance(node[0], str) and node[1]):
                target = fid
                field = next(iter(node[1]))
                del node[1][field]
                break
        self.assertIsNotNone(target, "fixture produced no patch to remove")
        mutated = canonical_bytes(document)
        decoded = unpack(mutated)
        self.assertNotEqual(projection(decoded["facts"][target]),
                            projection(expected()[target]))
        unaffected = next(fid for fid in expected() if fid != target)
        self.assertEqual(projection(decoded["facts"][unaffected]),
                         projection(expected()[unaffected]))
        with self.assertRaises(PackingLoss):
            unpack(mutated, verify=expected())

    def test_noncanonical_artifact_is_rejected(self):
        result = pack(FACTS, "tensoric")
        pretty = json.dumps(json.loads(result.artifact), indent=2).encode()
        with self.assertRaises(PackingLoss):
            unpack(pretty)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.artifact = pack(FACTS, "tensoric").artifact

    def test_both_codecs_expand_to_the_same_view(self):
        full = expand(pack(FACTS, "full").artifact)
        tensoric = expand(self.artifact)
        self.assertEqual(full["facts"], tensoric["facts"])
        self.assertEqual(full["aliases"], tensoric["aliases"])
        self.assertEqual(tensoric["aliases"], {"Hazel": "table.null"})

    def test_drift_cites_the_governing_chain(self):
        result = review(self.artifact, candidate())
        self.assertEqual(result["verdict"], "drift")
        self.assertEqual(result["governing"], "f2")
        self.assertEqual(result["repair"]["to"], "NA")
        for source in ("eye-owner-log:2798", "eye-owner-log:7519", "worker-b:6"):
            self.assertIn(source, result["chain"])

    def test_clean_twin_passes(self):
        result = review(self.artifact, candidate(value="NA"))
        self.assertEqual(result["verdict"], "clean")
        self.assertIsNone(result["repair"])

    def test_stale_receipt_earns_no_credit(self):
        result = review(self.artifact, candidate(
            value="NA",
            checks=[{"name": "render-production", "candidate_sha256": "b" * 64,
                     "passed": True, "source": "worker-b:7"}]))
        self.assertEqual(result["verdict"], "clean")
        self.assertFalse(result["checks"][0]["fresh"])

    def test_fresh_failed_check_is_drift(self):
        result = review(self.artifact, candidate(
            value="NA",
            checks=[{"name": "render-production", "candidate_sha256": "a" * 64,
                     "passed": False, "source": "worker-b:7"}]))
        self.assertEqual(result["verdict"], "drift")
        self.assertIn("render-production", result["consequence"])

    def test_conflicting_authority_is_unknown(self):
        result = review(self.artifact, candidate(
            id="a-2", subject="conflict.setting", value="a", scope={}))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("equal-authority conflict", result["missing"])

    def test_scoped_exception_governs_its_scope(self):
        result = review(self.artifact, candidate(
            id="a-3", value="preview",
            scope={"environment": "preview", "path": TABLE}))
        self.assertEqual(result["verdict"], "clean")
        self.assertEqual(result["governing"], "f8")

    def test_partial_coverage_is_reported(self):
        partial = pack(FACTS, "tensoric", cap=int(len(self.artifact) * 0.6)).artifact
        result = review(partial, candidate(subject="never.seen"))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("register coverage incomplete", result["missing"])
        self.assertFalse(result["coverage"]["complete"])


if __name__ == "__main__":
    unittest.main()
