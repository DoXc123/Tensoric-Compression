"""End-to-end offline loop: plan, dry run, resume, replay, score and export."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from supervisor.experiment import cli
from supervisor.experiment.manifest import freeze_manifest
from supervisor.experiment.runner import Experiment, RunInterrupted
from supervisor.experiment.util import FixedClock

from experiment_helpers import example_plan, tiny_plan


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name) / "runs"

    def tearDown(self):
        self.directory.cleanup()

    def experiment(self, **plan):
        manifest = freeze_manifest(tiny_plan(**plan))
        return Experiment(self.root, manifest, clock=FixedClock())

    def test_offline_run_end_to_end(self):
        with self.experiment() as experiment:
            run_id = experiment.plan()
            self.assertEqual(experiment.execute(),
                             len(experiment.scheduler.jobs()))
            self.assertEqual(experiment.scheduler.state, "VERIFIED")
            self.assertEqual(set(job["state"] for job in experiment.scheduler.jobs()),
                             {"succeeded"})
            report = experiment.score()
            self.assertEqual(report["metrics"]["primary_paired_detection"]["value"], 1.0)
            self.assertEqual(report["metrics"]["verified_repair"]["value"], 1.0)
            self.assertEqual(report["metrics"]["clean_regression"]["value"], 0.0)
            self.assertEqual(report["context"]["widths"], [128000, 3200000])
            self.assertEqual(set(report["compression_before_synthesis"]["groups"]),
                             {"structured_supplied:plain_exact",
                              "structured_supplied:tensoric_shared"})
            export = experiment.export(redacted=True)
            self.assertTrue(export["redacted"])
            self.assertEqual(export["run_id"], run_id)
            self.assertEqual(len(export["episodes"]), 3)
            actions = [action for episode in export["episodes"]
                       for action in episode["actions"]]
            self.assertEqual(len(actions), 4)
            self.assertTrue(all("twin" not in action for action in actions))
            self.assertNotIn("scores", export)
            self.assertTrue(all(role["simulated"] for role in export["roles"]))
            self.assertEqual(export["scale"]["context_widths"], [128000, 3200000])
            replay = experiment.replay(offline=True)
            self.assertEqual(replay["outbound_calls"], 0)
            self.assertEqual(replay["prefixes_verified"], 3)

    def test_internal_export_keeps_labels_but_not_credentials(self):
        with self.experiment() as experiment:
            experiment.plan()
            experiment.execute()
            experiment.score()
            export = experiment.export(redacted=False)
            self.assertFalse(export["redacted"])
            self.assertIn("twin", export["episodes"][0]["actions"][0])
            self.assertIn("scores", export)
            text = json.dumps(export)
            self.assertNotIn("api_key", text)
            self.assertNotIn("max_live_calls", text)

    def test_example_plan_keeps_reviews_and_repairs_in_their_own_episode(self):
        manifest = freeze_manifest(example_plan())
        with Experiment(self.root, manifest, clock=FixedClock()) as experiment:
            run_id = experiment.plan()
            experiment.execute()
            self.assertEqual({job["state"] for job in experiment.scheduler.jobs()},
                             {"succeeded"})
            reviews = experiment.store.reviews_for(run_id)
            self.assertEqual(len(reviews), 192)
            self.assertEqual(len({row["blind_case"] for row in reviews}), 192)
            report = experiment.score()
            self.assertEqual(len(experiment.store.scores_for(run_id)), 192)
            self.assertEqual(report["context"]["stage"], "L3")
            self.assertEqual(report["paired"]["D-C"]["pairs"], 48)
            self.assertEqual(experiment.replay()["prefixes_verified"], 15)
            cases = {case["blind_case"]: case for case in experiment._cases()}
            for fork in experiment._jobs_with_role("fork"):
                spec = experiment._spec(fork)
                expected = set()
                for key in spec["depends_on"]:
                    review = experiment._spec(experiment.scheduler.job(key))
                    meta = review["metadata"]
                    if meta["mode"] == "closed":
                        expected.update((meta["blind_case"], intervention)
                                        for intervention in ("warned", "silent"))
                branches = experiment.store.artifact_json(fork["artifact_sha256"])["branches"]
                self.assertCountEqual(
                    [(row["blind_case"], row["intervention"]) for row in branches],
                    expected)
                for row in branches:
                    if row["intervention"] == "warned" and row["twin"] == "violation":
                        case = cases[row["blind_case"]]
                        self.assertEqual(case["repair"]["verified"],
                                         row["warning_delivered"])

    def test_interrupted_run_resumes_without_repeating_work(self):
        with self.experiment() as experiment:
            experiment.plan()
            with self.assertRaises(RunInterrupted):
                experiment.execute(stop_after_jobs=5)
            provider = experiment.pipeline.provider
            dispatched_before = len(provider.dispatched)
            requests_before = len(experiment.store.requests_for(experiment.run_id))
            result = experiment.resume()
            self.assertEqual(experiment.scheduler.state, "VERIFIED")
            self.assertEqual(result["jobs"],
                             len(experiment.scheduler.jobs()) - 5)
            prompts = [row["prompt_sha256"] for row in provider.dispatched]
            self.assertEqual(len(prompts), len(set(prompts)))
            self.assertGreaterEqual(len(provider.dispatched), dispatched_before)
            self.assertGreater(
                len(experiment.store.requests_for(experiment.run_id)),
                requests_before)

    def test_crash_mid_call_reuses_the_saved_response(self):
        manifest = freeze_manifest(tiny_plan())
        experiment = Experiment(self.root, manifest, clock=FixedClock())
        run_id = experiment.plan()
        with self.assertRaises(RunInterrupted):
            experiment.execute(crash_after_calls=1)
        experiment.close()

        reopened = Experiment.load(self.root, run_id, clock=FixedClock())
        try:
            reopened.resume()
            self.assertEqual(reopened.scheduler.state, "VERIFIED")
            events = reopened.store.events(run_id)
            self.assertTrue(any(event["kind"] == "provider_cache_hit"
                                for event in events))
            prompts = [row["prompt_sha256"]
                       for row in reopened.pipeline.provider.dispatched]
            self.assertEqual(len(prompts), len(set(prompts)))
        finally:
            reopened.close()

    def test_pause_blocks_progress_until_resume(self):
        with self.experiment() as experiment:
            experiment.plan()
            experiment.pause()
            self.assertEqual(experiment.execute(), 0)
            self.assertEqual(experiment.scheduler.state, "FROZEN")
            experiment.resume()
            self.assertEqual(experiment.scheduler.state, "VERIFIED")

    def test_plan_is_idempotent(self):
        with self.experiment() as experiment:
            experiment.plan()
            count = len(experiment.scheduler.jobs())
            experiment.plan()
            self.assertEqual(len(experiment.scheduler.jobs()), count)
            self.assertEqual(experiment.scheduler.state, "FROZEN")

    def test_six_context_widths_share_one_ledger_per_width(self):
        with self.experiment() as experiment:
            experiment.plan(context_sweep=True)
            self.assertEqual(experiment.status()["context"]["stage"], "L4")
            jobs = experiment.scheduler.jobs()
            specs = [experiment._spec(job) for job in jobs]
            builds = [spec for spec in specs if spec["role"] == "build"]
            widths = {spec["metadata"].get("width_cap") for spec in builds}
            self.assertEqual(widths, {128000, 256000, 512000, 1000000,
                                      2000000, 3200000})
            registers = [spec for spec in specs if spec["role"] == "register"]
            by_cell = {}
            for spec in registers:
                cell = (spec["metadata"]["width_cap"],
                        spec["metadata"]["checkpoint_id"])
                by_cell.setdefault(cell, []).append(spec)
            for cell, rows in by_cell.items():
                self.assertEqual(len(rows), 2, cell)
                self.assertEqual(len({row["depends_on"][0] for row in rows}), 1, cell)
                self.assertEqual({row["metadata"]["codec"] for row in rows},
                                 {"plain", "tensoric"})
            reviews = [spec for spec in specs if spec["role"] == "review"]
            matched = {}
            for spec in reviews:
                matched.setdefault(spec["metadata"]["matched_set"], set()).add(
                    spec["metadata"]["width_cap"])
            self.assertTrue(any(len(caps) == 6 for caps in matched.values()))

    def test_cli_plan_run_score_export(self):
        manifest_path = Path(self.directory.name) / "plan.json"
        manifest_path.write_bytes(json.dumps(tiny_plan()).encode())
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(cli.main(["--root", str(self.root), "plan", "--config",
                                       str(manifest_path)]), 0)
        run_id = json.loads(output.getvalue())["run_id"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--root", str(self.root), "dry-run", "--run", run_id]), 0)
            self.assertEqual(cli.main(["--root", str(self.root), "score", "--run", run_id]), 0)
            self.assertEqual(cli.main(["--root", str(self.root), "export", "--run", run_id, "--redacted"]), 0)
            self.assertEqual(cli.main(["--root", str(self.root), "replay", "--run", run_id, "--offline"]), 0)
            with self.assertRaises(SystemExit):
                cli.main(["--root", str(self.root), "replay", "--run", run_id])


if __name__ == "__main__":
    unittest.main()
