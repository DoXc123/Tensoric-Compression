"""Offline checks for the protocol audit, including negative controls."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from competition import distortion as bench
from competition import protocol_audit as audit
from supervisor.experiment.opencode_live import Invalid, load


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records, cls.key = audit.corpus(17, 48)
        cls.groups = audit.index(cls.records)

    def test_exact_lookup_needs_local_shift_and_keeps_all_conflicts(self):
        def read(mode):
            return audit.resolve(self.groups, {
                k: audit.retrieve(g, len, 8000, mode)[0] for k, g in self.groups.items()})
        self.assertEqual(read("calibrated"), self.key)
        blind = audit.grade(self.key, read("glossary"), 43)
        self.assertGreater(blind["wrong_links"], 0)
        self.assertGreater(blind["passed"], 0)
        self.assertGreater(blind["conflicts"], 0)
        self.assertGreater(blind["changes"], 0)
        group = next(iter(self.groups.values()))
        self.assertEqual(audit.retrieve(group, len, 1, "calibrated"), ([], 0))

    def test_same_bytes_and_generation_in_different_windows(self):
        jobs = list(bench.jobs(self.records, self.groups, len))
        self.assertGreater(len(jobs), 2)
        for arm in ("wide", "indexed"):
            parts = [(j, p, a) for j, p, a in jobs if j["arm"] == arm]
            self.assertEqual(sum(j["output_cap"] for j, _, _ in parts), bench.GENERATION)
            self.assertEqual(set.union(*(a for _, _, a in parts)), self.key.keys())
            self.assertTrue(all(len(p) <= j["cap"] for j, p, _ in parts))
        self.assertEqual("".join(p.removeprefix(bench.TASK) for _, p, _ in jobs[:-1]),
                         jobs[-1][1].removeprefix(bench.TASK))

    def test_receipt_failures_distinct_from_wrong_links(self):
        class Fake:
            def call(inner, job, prompt, cap, output):
                if job.startswith("wide"):
                    raise Invalid("empty response")
                rows = [json.loads(s) for s in prompt.removeprefix(bench.TASK).splitlines()]
                return {"links": [[k, *audit.retrieve(g, len, 8000, "calibrated")[0]]
                                  for k, g in audit.index(rows).items()]}
        arms, errors = bench.compare(self.records, self.groups, len, Fake())
        self.assertEqual(arms["indexed"], self.key)
        self.assertEqual(arms["wide"], {})
        self.assertEqual(errors[0]["studies"], len(self.key))
        self.assertEqual(audit.grade(self.key, arms["wide"], 0)["distortion"], 1)
        k = min(self.key)
        for links in ([[k, 0]], [[k, True]], [[k]], [[k, *self.key[k][2]]] * 2):
            with self.assertRaises(Invalid):
                bench.select({"links": links}, {k}, self.groups)

    def test_scope_and_citation_failures(self):
        changed = copy.deepcopy(self.key)
        k = next(k for k, row in changed.items() if row[-1] is None)
        changed[k][2].pop()
        self.assertEqual(audit.grade(self.key, changed, 0)["wrong_links"], 1)
        changed = copy.deepcopy(self.key)
        changed[k][-1] = changed[k][-2]
        score = audit.grade(self.key, changed, 0)
        self.assertEqual(score["false_equal"], 1)
        self.assertEqual(score["wrong_answers"], 1)
        self.assertEqual(score["conflicts_passed"], score["conflicts"] - 1)

    def test_question_seed_cannot_change_artifact(self):
        self.assertNotEqual(list(audit.probes(self.key, 7)), list(audit.probes(self.key, 9)))
        manifests = []
        for seed in (7, 9):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                result = bench.evaluate({"calibrated": self.key}, self.key, len, seed, root,
                                        dict.fromkeys(self.key, 3))
                manifests.append(load(root / "frozen.json"))
                for cell, row in result["calibrated"]["cells"].items():
                    text = (root / "artifacts/calibrated" / (cell + ".jsonl")).read_text()
                    self.assertLessEqual(len(text), int(cell.split("-")[-1]))
                    self.assertEqual(bench.sha256_hex(text.encode()), row["artifact_sha256"])
                    self.assertEqual(row["passed"], len(audit.decode(text)))
                    self.assertEqual(row["expanded_passed"], len(self.key))
                    self.assertEqual(row["reopened_tokens"], row["missing"] * 3)
        self.assertEqual(manifests[0], manifests[1])

    def test_preflight_has_no_model_evidence_and_records_every_budget(self):
        folder = Path(__file__).resolve().parents[1] / "competition"
        snapshot = load(folder / "distortion-preflight.json")
        self.assertEqual((snapshot["mode"], snapshot["model_calls"]), ("offline", 0))
        plan = snapshot["plan"]
        for file, sha in plan["code"].items():
            self.assertEqual(bench.sha256_hex((folder / file).read_bytes()), sha)
        for arm in ("wide", "indexed"):
            parts = [job for job in plan["jobs"] if job["arm"] == arm]
            self.assertEqual(sum(p["studies"] for p in parts), plan["studies"])
            self.assertEqual(sum(p["output_cap"] for p in parts), bench.GENERATION)
        for name, result in snapshot["results"].items():
            self.assertNotIn(name, ("wide", "indexed"))
            for codec in ("plain", "tensoric"):
                for cap in audit.CAPS:
                    cell = result["cells"][f"{codec}-{cap}"]
                    self.assertLessEqual(cell["tokens"], cap)
                    self.assertEqual(cell["total"], sum(cell[x] for x in
                                     ("missing", "passed", "wrong_links", "wrong_answers")))
                    self.assertEqual(cell["distortion"], 1 - cell["passed"] / cell["total"])
