"""Offline regression tests for the standalone OpenCode runner."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from competition import overnight
from supervisor.contracts import digest
from supervisor.experiment import competition_live as pilot, scale_live as scale
from supervisor.experiment.opencode_live import Campaign, Halt, MODEL, load, save, metered_dispatch


class TestOvernight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_lock_prevents_duplicate_launch(self):
        with (self.root / "lock").open("a") as handle:
            overnight.fcntl.flock(handle, overnight.fcntl.LOCK_EX)
            self.assertTrue(overnight.locked(self.root))
            with patch.object(overnight.subprocess, "run") as process:
                overnight.launch(self.root, None, False)
                process.assert_not_called()
        self.assertFalse(overnight.locked(self.root))

    def test_unsettled_attempt_blocks_controller(self):
        save(self.root / "worker/calls/test/pending.json", {})
        with patch.object(overnight, "campaign") as run:
            with self.assertRaises(Halt):
                overnight.supervise(self.root, "2099-01-01T00:00:00Z")
            run.assert_not_called()

    def test_stop_and_deadline(self):
        with patch.object(overnight, "campaign") as run:
            overnight.supervise(self.root, "2020-01-01T00:00:00Z")
            (self.root/"STOP").touch()
            overnight.supervise(self.root, "2099-01-01T00:00:00Z")
            run.assert_not_called()

    @patch.object(overnight, "launch")
    @patch("builtins.print")
    def test_explicit_resume_checks_all_stages_and_restores_stop_on_error(self, printer, launch):
        save(self.root/"worker/plan.json", {"stop_at_utc":None})
        markers = [self.root/"STOP", self.root/"worker/STOP"]
        for marker in markers:
            marker.touch()
        pending = self.root/"pilot/calls/step/pending.json"
        save(pending, {})
        with self.assertRaises(Halt):
            overnight.resume(self.root, None)
        launch.assert_not_called()
        self.assertTrue(all(marker.exists() for marker in markers))
        pending.unlink()
        launch.side_effect = OSError("no service manager")
        with self.assertRaises(OSError):
            overnight.resume(self.root, None)
        self.assertTrue(all(marker.exists() for marker in markers))
        launch.side_effect = None
        overnight.resume(self.root, None)
        self.assertFalse(any(marker.exists() for marker in markers))
        with self.assertRaises(Halt):
            overnight.resume(self.root, None)
        self.assertEqual(launch.call_count, 2)

    def test_verify_metered_usage_and_receipt(self):
        folder = self.root/"calls/job"
        body = {"messages":[{"role":"user","content":"hello"}],"max_tokens":500,"model":MODEL}
        response = {"model":MODEL,"content":"{}", "finish_reason":"stop",
                    "usage":{"prompt_tokens":53,"completion_tokens":12},
                    "request_sha256":digest(body)}
        save(folder/"body.json",body)
        metered_dispatch(folder,"job",body,len,16000,lambda _:response,lambda _:None)
        save(folder/"provider.json",response)
        save(folder/"result.json",{"response":response,"response_sha256":digest(response)})
        report = overnight.inspect(self.root, True)
        self.assertEqual(report["verified_settlements"],1)
        self.assertFalse(report["issues"])
        receipt = next((folder/"receipts").glob("*/*.json"))
        save(receipt, {**load(receipt), "content":"altered"})
        self.assertTrue(overnight.inspect(self.root,True)["issues"])

    def test_verify_tampering_and_missing_data(self):
        folder = self.root / "calls/step"
        save(folder/"body.json", {"foo":1})
        self.assertTrue(overnight.inspect(self.root,True)["issues"])
        response = {"model":MODEL, "request_sha256":digest({"foo":1}),
                    "usage":{"prompt_tokens":42,"completion_tokens":12}}
        save(folder/"provider.json",response)
        save(folder/"result.json",{"response":response,"response_sha256":digest(response)})
        check = overnight.inspect(self.root,True)
        self.assertEqual(check["input"],42)
        self.assertFalse(check["issues"])
        save(folder/"body.json",{"foo":2})
        self.assertTrue(overnight.inspect(self.root,True)["issues"])

    @patch("supervisor.experiment.opencode_live.tiktoken_counter", return_value=len)
    def test_explicit_hold_keeps_uncertain_reservation_and_never_resends(self, counter):
        from supervisor.experiment.metered import UncertainDispatch
        job = "8000000-43-raw-128000-52"
        stage = self.root/"scale"
        folder = stage/"calls"/job
        body = {"messages":[{"role":"user","content":"hello"}],"max_tokens":500,"model":MODEL}
        save(folder/"body.json",body)
        def interrupted(_):
            raise ValueError("broken stream")
        with self.assertRaises(UncertainDispatch):
            metered_dispatch(folder,job,body,len,128000,interrupted,lambda _:None)
        db = overnight.sqlite3.connect(folder/"attempts.sqlite3")
        self.addCleanup(db.close)
        req, measured = db.execute("SELECT request_id,reserved_input FROM requests").fetchone()
        pending = dict(request_sha256=digest(body),cap=128000,max_output=500,
                       attempt=1,measured_input=measured,identity=digest([job,"hello",128000,500,MODEL]))
        save(folder/"pending.json",pending)
        self.assertTrue(overnight.inspect(stage, True)["issues"])
        save(folder/"hold.json",dict(job=job,decision="abandon without retry",
                                    pending_sha256=digest(pending),request_id=req))
        report = overnight.inspect(stage, True)
        self.assertFalse(report["issues"])
        self.assertEqual(report["held_uncertain"], [job])
        self.assertEqual(report["verified_settlements"], 0)
        c = Campaign(stage, {}, live=True)
        self.addCleanup(c.lock.close)
        with patch("supervisor.experiment.opencode_live.run_session") as run:
            with self.assertRaisesRegex(scale.Invalid, "no retry"):
                c.call(job,"hello",128000,500)
            with self.assertRaises(Halt):
                c.call(job,"changed",128000,500)
            run.assert_not_called()
        self.assertEqual(db.execute("SELECT status FROM reservations").fetchall(),[("uncertain",)])
        save(folder/"pending.json",{**pending,"attempt":2})
        self.assertTrue(overnight.inspect(stage,True)["issues"])

    def test_only_settled_over_cap_failure_is_accepted_without_result(self):
        folder = self.root/"calls/job"
        body = {"messages":[{"role":"user","content":"hello"}],"max_tokens":500,"model":MODEL}
        response = dict(model=MODEL,content="{}",finish_reason="stop",cap=16000,max_output=500,
                        usage=dict(prompt_tokens=16001,completion_tokens=12),request_sha256=digest(body))
        save(folder/"body.json",body)
        metered_dispatch(folder,"job",body,len,16000,lambda _:response,lambda _:None)
        save(folder/"provider.json",response)
        self.assertTrue(overnight.inspect(self.root,True)["issues"])
        save(folder/"failure.json",{"error":"provider cap exceeded"})
        report = overnight.inspect(self.root,True)
        self.assertEqual(report["verified_over_cap"],["job"])
        self.assertFalse(report["issues"])
        self.assertEqual(report["OpenCode_receipts"],0)
        save(folder/"provider.json",{**response,"cap":17000})
        self.assertTrue(overnight.inspect(self.root,True)["issues"])

    @patch("supervisor.experiment.opencode_live.tiktoken_counter",return_value=len)
    def test_replay_does_not_dispatch(self, counter):
        c = Campaign(self.root, {"stop_at_utc":"2099-01-01T00:00:00Z"},live=True)
        self.addCleanup(c.lock.close)
        body = {"messages":[]}
        response = {"content":'{"ok":true}',"model":MODEL, "request_sha256":digest(body)}
        save(self.root/"calls/test/body.json",body)
        save(self.root/"calls/test/provider.json",response)
        save(self.root/"calls/test/result.json",{
            "response":response,"response_sha256":digest(response),
            "identity":digest(["test","input",128000,4096,MODEL])})
        with patch("supervisor.experiment.opencode_live.run_session") as run:
            self.assertTrue(c.call("test","input",128000,4096)["ok"])
            with self.assertRaises(Halt):
                c.call("test","changed",128000,4096)
            run.assert_not_called()

    def test_end_to_end_builder_blind_and_scoring(self):
        class Fake:
            root = self.root
            counter = staticmethod(lambda t: len(t)//4)
            def update(self,**kwargs):
                pass
            def call(self, job,prompt,cap,output):
                if "extract" in job:
                    for label in ("rename-production-stale","expected_verdict","violation"):
                        if label in prompt:
                            raise AssertionError(label)
                    return {"claims":[{"subject":"table.null","predicate":"value",
                        "value":"empty","scope":{"environment":"production"},
                        "source":"eye-owner-log:1","quote":"production default"}]}
                if "resolve" in job:
                    return {"edits":[]}
                return {"verdict":"clean","sources":["eye-owner-log:1"]}
        results = {}
        pilot.compare(Fake(),"both",pilot.build_scenario(pilot.FAMILIES[0],41),results)
        self.assertEqual(len(results),10)
        self.assertTrue(all(r["status"]=="completed" for r in results.values()))
        for arm in pilot.ARMS:
            a,b = [results[f"both-{arm}-{i}-closed"] for i in (0,1)]
            self.assertEqual(a["register"],b["register"])
            self.assertFalse(a["passed"] or b["passed"])

    def test_archive_roundtrip_and_schedule(self):
        row = load(scale.FIXTURES)["runs"][0]
        _,_,gold = scale.prepare(row)
        class Scripted:
            root = self.root
            def update(self,**kwargs):
                pass
            def call(self,key,prompt,cap,output):
                if "-raw" not in key:
                    return {"answers":gold}
                width = int(key.split("-")[-2]) if "-raw-" in key and key.count("-")==4 else 3200000
                ends = row["widths"][str(width)]["packet_ends"]
                index = int(key.split("-")[-1])
                answers = [a.copy() for a in gold]
                for a in answers:
                    for v,r in ((2,4),(3,5)):
                        if not (0 if index==0 else ends[index-1]) < a[r] <= ends[index]:
                            a[v] = a[r] = None
                return {"answers":answers}
        for size in (300000,8000000):
            # Keep the small fixture and exercise scheduling at an overflow label.
            row = {**row,"target":size}
            results = {}
            scale.compare_scale(Scripted(),row,results)
            self.assertEqual(len(results),9)
            self.assertEqual({r["width"] for r in results.values() if "width" in r},set(scale.WIDTHS))
            self.assertTrue(all(r.get("correct")==6 for r in results.values()),results)
