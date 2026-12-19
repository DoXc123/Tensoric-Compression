import fcntl
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import slice_live
import slice_supervise as sup
from slice_fake import FakeSavant
import slice_audit


class Supervisor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "night"
        self.root.mkdir()
        (self.root / "status.json").write_text('{"mode":"live"}')
        (self.root / "log.jsonl").write_text("")
        (self.root / "checkins.md").write_text("previous check\n")
        (self.root.parent / "limits.json").write_text('{"shared_cap":0}')

    def test_stop_and_lock(self):
        with patch.object(sup.subprocess, "run") as run, patch.object(sup.subprocess, "Popen") as start:
            for d in (self.root.parent, self.root):
                marker = d / "STOP"
                marker.touch()
                sup.supervise(self.root, False)
                marker.unlink()
            run.assert_not_called()
            start.assert_not_called()
        with (self.root / "lock").open("a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assertTrue(sup.worker_alive(self.root))
        self.assertFalse(sup.worker_alive(self.root))

    def test_retry_limit(self):
        events = [dict(event="seed_failed", seed=2)] * 3
        self.assertEqual(sup.pending(events, [1, 3]), list(range(4, 61)))

    def test_host_sampling_stdin_and_no_restart(self):
        def run(cmd, **kw):
            if "slice_slots.py" in cmd:
                return Mock(returncode=0, stdout='{"other_trial_alive": true}')
            self.assertIn(sup.MODEL, cmd)
            self.assertEqual(cmd[-1], "-")
            self.assertIn("previous check", kw["input"])
            self.assertIn('"other_trial_alive": true', kw["input"])
            Path(cmd[cmd.index("-o")+1]).write_text("healthy\nwait")
            return Mock(returncode=0)

        for inspect, others, shared_cap in ((True, [], 0), (False, ["shared"], 0),
                                            (False, ["shared"], 1)):
            (self.root.parent / "limits.json").write_text(json.dumps({"shared_cap": shared_cap}))
            with patch.object(sup.subprocess, "run", run), patch.object(sup.subprocess, "Popen") as start, \
                    patch.object(sup.slice_live.Gate, "_others_alive", return_value=others):
                sup.supervise(self.root, inspect)
                start.assert_not_called()
                self.assertIn("healthy wait", (self.root / "checkins.md").read_text())

    def test_restart_once_for_eligible_seeds_only(self):
        (self.root / "log.jsonl").write_text('{"seed":2,"event":"seed_failed"}\n'*3)
        with patch.object(sup.subprocess, "run", side_effect=RuntimeError("stop after spawn")), \
                patch.object(sup.subprocess, "Popen") as start, \
                patch.object(sup.slice_live.Gate, "_others_alive", return_value=[]):
            self.assertRaises(RuntimeError, sup.supervise, self.root, False)
            start.assert_called_once()
            args = start.call_args.args[0]
            self.assertEqual(args[args.index("--seeds")+1].split(","),
                             [str(i) for i in sup.SEEDS if i != 2])

    def test_audit_separates_reader_and_compiler(self):
        folder = self.root / "seed-003"
        slice_live.run_seed(3, self.root, slice_live.Caller(folder, FakeSavant(), lambda *a, **k: None),
                            log=lambda *a, **k: None)
        report = json.loads(slice_audit.run(self.root))
        self.assertEqual(report["X1"]["present"], 3)
        self.assertEqual(report["X1"]["mismatches"], 0)
        trace = json.loads((self.root / "exceptions.json").read_bytes())
        key = trace["seeds"][0]["arms"]["X1"]["exceptions"][0]["claims"][0]
        path = folder / "artifact-X1.json"
        art = json.loads(path.read_bytes())
        del art["claims"][key]
        path.write_text(json.dumps(art))
        updated = json.loads(slice_audit.run(self.root))
        self.assertEqual(updated["X1"]["mismatches"], 1)
        self.assertEqual(updated["X1"]["compilation"], 1)

    def test_trace_first_missing_stage(self):
        src = {"doc":"A", "label":"test"}
        raw = [{"id":"k", "source":"A", "cohort":"pilot", "local_label":"test", "hours":24}]
        self.assertEqual(slice_audit.trace({}, [], {}, src, 24)[0], "extraction")
        self.assertEqual(slice_audit.trace({}, raw, {}, src, 24)[0], "quote")
