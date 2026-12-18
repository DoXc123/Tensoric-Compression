"""Offline flow and admission checks for the SubQ-supervised trial."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from competition.semantic import width_harness as h
from supervisor.experiment.opencode_live import Halt, Invalid, save


class Worker:
    def __init__(self, path, stop=None):
        self.root, self.stop = path, stop
        self.campaign = self
        self.prompts = {}

    def update(self, **kw):
        pass

    def call(self, job, prompt, cap, output):
        self.prompts[job] = prompt
        if self.campaign:
            save(self.root/"calls"/job/"provider.json",dict(usage=dict(prompt_tokens=42,completion_tokens=12)))
        if job.startswith("supervisor"):
            return dict(decision="stop" if job==self.stop else "continue",report="checked")
        if job.startswith("reader"):
            assert (self.root/"blind-accounts.json").exists()
            return dict(facts=h.pilot.FACTS, answers={
                f"Q{i}":dict(scope="scope",rationale="reason",citations=["P001"],verdict="supported")
                for i in range(1,len(h.pilot.GATE)+1)})
        if job.startswith("edit"):
            if self.stop == job:
                raise Invalid("truncated after 32768 generated tokens, usage settled")
            return dict(paragraphs=["statement [P001]"]) if self.stop != "oversize" else dict(paragraphs=["[P001]"+"a"*h.FINAL_CAP])
        raise AssertionError("should reuse all drafts and controls")


class HarnessTests(unittest.TestCase):
    def simulate(self, worker):
        materials = {arm:("claim [P001]",["verify"],"[P001] verify hidden evidence") for arm in h.ARMS}
        controls = {k:dict(facts=True,qualified=True,strict=7,verdicts=9) for k in ("originals","passages")}
        questions={k:["unseen question","supported",[["P001"]]] for k in h.pilot.GATE}
        with patch.object(h,"questions",return_value=questions):
            return h.execute(worker,{},materials,controls,{},len)

    def test_isolation_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=Worker(Path(tmp))
            state=self.simulate(w)
            self.assertEqual(len(w.prompts),28)
            self.assertEqual(set(w.prompts), set(h.SCHEDULE))
            self.assertEqual(state["status"],"complete")
            self.assertNotIn("hidden evidence",w.prompts["edit-TX-notes"])
            self.assertIn("hidden evidence",w.prompts["edit-TX-search"])
            self.assertTrue(all("unseen question" not in p for j,p in w.prompts.items()
                                if not j.startswith("reader")))
            replay=Worker(Path(tmp))
            replay.campaign=None
            self.assertEqual(self.simulate(replay),state)
            self.assertEqual(replay.prompts,w.prompts)

    def test_supervisor_veto_and_hard_stop(self):
        for stop in ("oversize","supervisor-qualification"):
            with tempfile.TemporaryDirectory() as tmp:
                w=Worker(Path(tmp),stop)
                with self.assertRaises(Halt):
                    self.simulate(w)
                expected = ["supervisor-qualification"]
                if stop == "oversize":
                    expected.extend(["edit-TX-notes","edit-TX-search","supervisor-editors"])
                self.assertEqual(list(w.prompts),expected)

    def test_equal_editor_limits_and_partial_failure(self):
        edits = [caps for job,caps in h.SCHEDULE.items() if job.startswith("edit-")]
        self.assertEqual(edits, [(24000,32768)]*12)
        self.assertEqual(h.FINAL_CAP,4096)
        self.assertIn("4096 tokens",h.editor_prompt("TX","draft",[],""))
        with tempfile.TemporaryDirectory() as tmp:
            worker = Worker(Path(tmp),"edit-TX-notes")
            state = self.simulate(worker)
            self.assertEqual(state["status"],"complete with failures")
            self.assertIn("TX-notes",state["failures"])
            self.assertNotIn("reader-TX-notes",worker.prompts)
            self.assertFalse(state["contrasts"]["T-notes"]["complete"])
            self.assertTrue(state["contrasts"]["T-search"]["complete"])

    def test_selection_and_visibility(self):
        spans={"P001":"one red","P002":"two blue","P003":"three green"}
        self.assertEqual(h.retrieve(spans,["absent"],len),"")
        self.assertEqual(h.retrieve(spans,["red","red","blue"],len,16),"[P001] one red\n")
        with self.assertRaises(Invalid):
            h.validate("claim [P002]","[P001]",100,len)

    def test_numeric_fields_ignore_explanation_only(self):
        facts = dict(h.pilot.FACTS, count_note="Explains draft and retained item counts")
        self.assertTrue(h.facts_match(facts))
        for key in h.pilot.FACTS:
            missing = facts.copy()
            del missing[key]
            self.assertFalse(h.facts_match(missing))
            for bad in (None, True, 99, str(facts[key])):
                self.assertFalse(h.facts_match({**facts,key:bad}))
        for invalid in (None, [], "12", 0):
            self.assertFalse(h.facts_match(invalid))

    def test_explanation_does_not_restore_missing_support(self):
        cases = {k:["q","supported",[["P001"],["P243"]]] for k in h.pilot.GATE}
        reply = dict(facts=dict(h.pilot.FACTS,count_note="extra"),answers={
            f"Q{i}":dict(scope="scope",rationale="reason",citations=["P001"],verdict="supported")
            for i in range(1,len(cases)+1)})
        result = h.screen(reply,"[P001] [P243]",cases)
        self.assertTrue(result["qualified"])
        self.assertEqual(result["strict"],0)
        self.assertEqual(result["decisions"]["clinical-skills.base"]["missing"],[["P243"]])
        reply["facts"]["original_items"] = 15
        self.assertFalse(h.screen(reply,"[P001] [P243]",cases)["qualified"])

    def test_account_charges_separators_and_never_trims(self):
        s = h.assemble({"paragraphs":["x [P001]","y [P002]"]})
        self.assertEqual(s,"x [P001]\n\ny [P002]")
        h.validate(s,s,len(s),len)
        with self.assertRaises(Invalid):
            h.validate(s,s,len(s)-1,len)
        for bad in ("text", [], ["   "], [1]):
            with self.assertRaises(Invalid):
                h.assemble({"paragraphs":bad})

    def test_width_contrast_tracks_missing_cells(self):
        scores = {"TW-notes":{"strict":5},"TX-notes":{"strict":3},"TY-notes":{"strict":6}}
        self.assertEqual(h.contrasts(scores)["T-notes"]["delta"],.5)
        self.assertTrue(h.contrasts(scores)["T-notes"]["complete"])
        del scores["TX-notes"]
        self.assertFalse(h.contrasts(scores)["T-notes"]["complete"])
        self.assertEqual(h.contrasts(scores)["T-notes"]["delta"],2)

    def test_published_width_summary(self):
        path = Path(__file__).resolve().parents[1] / "examples/width-v3-summary.json"
        state = json.loads(path.read_bytes())
        screens = state["screens"]
        self.assertEqual(state["status"], "complete with failures")
        self.assertEqual(h.contrasts(screens), state["contrasts"])
        self.assertEqual(set(state["edits"]) | set(state["failures"]),
                         {job[5:] for job in h.SCHEDULE if job.startswith("edit-")})
        self.assertEqual(set(screens), set(state["edits"]) | {"originals", "passages"})
        for name, result in screens.items():
            decisions = result["decisions"]
            self.assertEqual(len(decisions), 9, name)
            verdicts = sum(row["verdict_matches"] for row in decisions.values())
            strict = sum(row["passed_screen"] and
                         (result["facts"] or key not in {"clinical-skills.base", "clinical-skills.twin"})
                         for key, row in decisions.items())
            self.assertEqual((verdicts, strict), (result["verdicts"], result["strict"]), name)
