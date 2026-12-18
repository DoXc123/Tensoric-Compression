"""No external calls. Exercise actual packet planning, merging and durable verification."""
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

from competition import compare_widths as widths
from supervisor.experiment.opencode_live import (Halt, Invalid, MODEL, digest, load,
                                                 metered_dispatch, save)


class TestWidths(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.row = load(widths.scale.FIXTURES)["runs"][0]

    def test_packets_cover_input_without_splitting_reference_pairs(self):
        services, raw, _ = widths.scale.prepare(self.row)
        for layout in widths.LAYOUTS:
            parts = list(widths.packets(self.row, services, raw, layout, 8192, len))
            self.assertGreater(len(parts), 1)
            self.assertTrue(all(sum(map(len,rows)) <= 6144 for _,_,rows in parts))
            if layout == "raw":
                self.assertEqual([r for _,_,rows in parts for r in rows],raw)
            else:
                self.assertTrue(all(i%2==j%2==0 for i,j,_ in parts))
                archive = parts[0][2][:1]+[r for _,_,rows in parts for r in rows[1:]]
                self.assertEqual(widths.restore(archive),raw)
        with self.assertRaises(ValueError):
            list(widths.packets(self.row, services, raw, "raw", 8192, lambda _: 9000))

    def test_merge_and_citation_checks(self):
        merged = [[1,2,None,None,None,None]]
        widths.merge(merged,[[1,2,7,None,2,None]],0,2,10,False)
        widths.merge(merged,[[1,2,None,9,None,12]],10,12,10,False)
        self.assertEqual(merged,[[1,2,7,9,2,12]])
        with self.assertRaises(Invalid):
            widths.merge(merged,[[1,2,7,None,2,None]],0,2,10,False)
        with self.assertRaises(Invalid):
            widths.merge([[1,2,None,None,None,None]],[[1,2,7,9,2,13]],0,2,10,True)

    def test_replay_validates_body_and_provider_usage(self):
        folder = self.root/"calls"/"case"
        body = {"messages":[{"role":"system","content":"read"},{"role":"user","content":"hello"}],
                "model":MODEL,"reasoning_effort":"low","max_tokens":500}
        identity = digest(["case","hello",8192,500,MODEL])
        response = dict(model=MODEL,identity=identity,cap=8192,measured_input=25,
                        max_output=500,content="{}",seconds=1,finish_reason="stop",
                        usage=dict(prompt_tokens=8200,completion_tokens=25),request_sha256=digest(body))
        metered_dispatch(folder,"case",body,len,8192,lambda _:response,lambda _:None)
        save(folder/"body.json",body)
        save(folder/"provider.json",response)
        save(folder/"failure.json",{"error":"provider cap exceeded"})
        reader = widths.Reader(self.root)
        with self.assertRaises(Invalid):
            reader.call("case","hello",8192,500)
        self.assertEqual(reader.calls[0]["input"],8200)
        save(folder/"body.json",{**body,"model":"other"})
        with self.assertRaises(Halt):
            reader.call("case","hello",8192,500)

    def test_settled_truncation_cannot_be_scored_or_mask_receipt_drift(self):
        folder = self.root/"calls"/"case"
        body = dict(model=MODEL,max_tokens=500,reasoning_effort="low",
                    messages=[dict(role="system",content="read"),dict(role="user",content="hello")])
        record = dict(model=MODEL,identity=digest(["case","hello",8192,500,MODEL]),
                      cap=8192,measured_input=25,max_output=500,content="{}",seconds=1,
                      finish_reason="length",usage=dict(prompt_tokens=30,completion_tokens=500),
                      request_sha256=digest(body))
        with self.assertRaisesRegex(Invalid,"TruncatedCompletion"):
            metered_dispatch(folder,"case",body,len,8192,lambda _:record,lambda _:None)
        save(folder/"body.json",body)
        save(folder/"provider.json",record)
        reader = widths.Reader(self.root)
        with self.assertRaises(Halt):
            reader.call("case","hello",8192,500)
        save(folder/"failure.json",{"error":"TruncatedCompletion"})
        with self.assertRaisesRegex(Invalid,"truncated after 500"):
            reader.call("case","hello",8192,500)
        audit = widths.inspect(self.root,True)
        self.assertEqual(audit["verified_truncations"],["case"])
        self.assertEqual(audit["verified_settlements"],1)
        self.assertEqual(audit["OpenCode_receipts"],0)
        self.assertFalse(audit["issues"])
        save(folder/"provider.json",{**record,"content":"changed"})
        with self.assertRaises(Halt):
            reader.call("case","hello",8192,500)

    @patch("supervisor.experiment.opencode_live.tiktoken_counter",return_value=len)
    def test_four_slots_and_checkpoint(self, counter):
        campaign = widths.ParallelCampaign(self.root,{})
        self.addCleanup(campaign.lock.close)
        gate = threading.Barrier(4,timeout=10)
        def run(rows,caps,layouts,count,reader,**kwargs):
            reader.system_hash = "common"
            campaign.update(status="test")
            gate.wait()
            return [dict(target=rows[0]["target"])]
        with patch.object(widths,"compare",side_effect=run):
            results, system = widths.parallel_pairs([self.row]*8,[8192,16000],["raw"],campaign,None,4)
        self.assertEqual(len(results),8)
        self.assertEqual(len(campaign.state["workers"]),4)
        self.assertEqual(system,"common")
        with self.assertRaises(ValueError):
            widths.parallel_pairs([],[],[],campaign,None,5)
        with patch.object(widths,"compare",side_effect=Halt("interrupted")):
            with self.assertRaises(Halt):
                widths.parallel_pairs([self.row]*6,[8192,16000],["raw"],campaign,None,4)
        self.assertTrue((self.root/"STOP").is_file())
        campaign.lock.close()
        save(self.root/"calls"/"x"/"pending.json",{})
        self.assertEqual(widths.checkpoint(self.root,"halted"),"needs reconciliation")
        self.assertTrue(load(self.root/"checkpoint.json")["audit"]["issues"])

    def test_reuse_full_only_for_whole_wide_archives(self):
        parts = [(0,2,["header","a","b"])]
        for cap, expected in ((128000,False),(3200000,True)):
            arm = widths.evaluate(None,self.row,[],"plain",cap,parts,reuse=True)
            self.assertEqual(arm["reuse_full"],expected)

    @patch("supervisor.experiment.opencode_live.tiktoken_counter",return_value=len)
    def test_paired_archive_round_trip_with_metered_fake_responses(self, counter):
        campaign = widths.ParallelCampaign(self.root,{})
        self.addCleanup(campaign.lock.close)
        row = dict(self.row, target=300000)
        _, _, gold = widths.scale.prepare(row)
        def fake_call(session, job, prompt, cap, output):
            folder = self.root/"calls"/job
            lines = prompt.split("Records:\n")[1].split("\nQuestions:")[0].splitlines()
            ids = {json.loads(line)[0] for line in lines[1:]}
            answers = [a if a[0] in ids else a[:2]+[None]*4 for a in gold]
            body = dict(model=MODEL,max_tokens=output,reasoning_effort="low",
                        messages=[dict(role="system",content="read"),dict(role="user",content=prompt)])
            identity = digest([job,prompt,cap,output,MODEL])
            response = dict(model=MODEL,identity=identity,cap=cap,measured_input=len(prompt)+16,
                            max_output=output,content=json.dumps(dict(answers=answers)),
                            seconds=0.1,finish_reason="stop",request_sha256=digest(body),
                            usage=dict(prompt_tokens=len(prompt)+20,completion_tokens=75))
            save(folder/"body.json",body)
            metered_dispatch(folder,job,body,len,cap,lambda _:response,lambda _:None)
            save(folder/"provider.json",response)
            save(folder/"result.json",dict(identity=identity,response=response,response_sha256=digest(response)))
        caps, layouts = [200000,1000000], ["plain","tensoric"]
        with patch.object(widths.Campaign,"call",fake_call):
            pairs, _ = widths.parallel_pairs([row],caps,layouts,campaign,None,4)
        campaign.lock.close()
        replay = widths.compare([row],caps,layouts,len,widths.Reader(self.root))
        self.assertEqual(pairs,replay)
        for pair in pairs:
            self.assertGreater(pair["capped"]["planned_calls"],1)
            self.assertEqual(pair["wide"]["planned_calls"],1)
            for arm in ("capped","wide"):
                self.assertEqual(pair[arm]["correct"],6)
                self.assertLess(pair[arm]["max_input"],pair[arm]["cap"])
        self.assertEqual(widths.checkpoint(self.root,"complete",{"summary":widths.summary(pairs)}),"complete")
        self.assertEqual(len(load(self.root/"checkpoint.json")["arms"]),4)

    def test_failed_groups_are_not_in_matched_latency(self):
        ok = dict(correct=6,total=6,calls=[{}],seconds=8,input=22,output=8)
        failed = dict(ok,correct=0,seconds=1)
        result = widths.summary([dict(capped=ok,wide=ok,both_completed=True),
                                 dict(capped=failed,wide=ok,both_completed=False)])
        self.assertEqual(result["wide"]["correct"],12)
        self.assertEqual(result["capped"]["correct"],6)
        self.assertEqual(result["capped"]["scheduled"],12)
        self.assertEqual(result["wide"]["matched_seconds"],8)
