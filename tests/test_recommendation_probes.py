"""No model access or local run artifacts required."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from competition.position_probe import evaluate, rotate
from competition.scope_probe import classify, scopes
from competition.semantic import discovery_probe as d
from supervisor.experiment.opencode_live import Invalid, load, save


class ArchiveTests(unittest.TestCase):
    def test_pairs_move_intact_and_cover_positions(self):
        rows = ["header", 0, 1, 2, 3, 4, 5, 6, 7]
        ids = [1, 5, 7]
        for offset in range(3):
            moved = rotate(rows, ids, offset)
            self.assertEqual(rotate(moved, ids, -offset), rows)
            self.assertEqual(moved[3:5], [2, 3])
            self.assertCountEqual(rows, moved)
            for i, original in enumerate(ids):
                slot = ids[(i+offset)%3]
                self.assertEqual(moved[slot:slot+2], [original-1, original])
                row, = evaluate([[original,0,64,64]], [[original,0,8,8]], ids, offset,
                                {(original,0): [64,64]})
                self.assertEqual(row["location"], {1:"early", 5:"middle", 7:"late"}[slot])
                self.assertTrue(row["wrong_neighbor_values"])
        with self.assertRaises(ValueError):
            rotate(rows, [1, 4, 7], 1)

    def test_scope_and_identity_both_required(self):
        questions = [[1, 5], [3, 7]]
        packet = scopes(questions, 4, 1, 6)
        self.assertEqual(packet, {(1,5,0):2, (1,5,1):6, (3,7,0):4})
        rows = [[1,5,30,40,4,6], [3,7,2,9,None,8]]
        self.assertEqual([status for _,status,_ in classify(rows, packet)],
                         ["wrong_source", "attributed", "uncited", "wrong_source"])
        self.assertFalse(scopes(questions, 4, 6, 7))


def perfect(cases):
    return dict(facts=dict(d.FACTS), answers={
        f"Q{i}":dict(verdict=v, citations=[o[0] for o in clauses], scope="example", rationale="example")
        for i, (_,v,clauses) in enumerate(cases.values(), 1)})


class FakeReader:
    def __init__(self, root, fail=None):
        self.root, self.fail, self.campaign, self.jobs = root, fail, True, []

    def call(self, job, prompt, cap, output):
        self.jobs.append(job)
        if job.startswith("reader-"):
            if not (self.root/"blind-notes.json").exists():
                raise AssertionError("reader saw prompt before freeze")
            return {} if self.fail == job else perfect(d.key())
        save(self.root/"calls"/job/"result.json",
             dict(response=dict(usage=dict(completion_tokens=output if self.fail == job else 500))))
        return dict(notes=prompt.split("Source\n")[-1])


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.cases = d.key()
        self.allrefs = " ".join(f"[{r}]" for _,_,req in self.cases.values()
                                for opts in req for r in opts)
        self.packets = dict.fromkeys(("X1","X2","Y1","Y2","W"), self.allrefs)

    def test_only_own_first_note_carried_and_no_questions(self):
        notes = dict(TX1="permitted", CX1="control", TY1="other schedule")
        prompt = d.build_prompt("TX2", self.packets, notes)
        self.assertIn("permitted", prompt)
        self.assertNotIn("other schedule", prompt)
        self.assertNotIn("control", prompt)
        self.assertNotIn("permitted", d.build_prompt("TW", self.packets, notes))
        for q, _, _ in self.cases.values():
            self.assertNotIn(q, prompt)
        questions = d.read_prompt("input", self.cases).split("Questions\n")[1]
        self.assertNotIn("contradicted", questions)
        self.assertNotIn("twin", questions)
        self.assertNotIn("dadbeae5af73", questions)

    def test_notes_need_current_reference_and_headroom(self):
        s, p, bogus = "[aaaaaaaaaaaa.003]", "[bbbbbbbbbbbb.001]", "[cccccccccccc.001]"
        d.validate_note(s+p, s, p, 11059, False, len)
        for text in ("", p, s+bogus, s+"[.003]", s+"x"*1500):
            with self.assertRaises(Invalid):
                d.validate_note(text, s, p, 100, False, len)
        with self.assertRaises(Invalid):
            d.validate_note(s, s, p, 11060, False, len)

    def test_delete_critical_paragraph_or_change_fact(self):
        reply = perfect(self.cases)
        self.assertTrue(d.assess(reply, self.allrefs, self.cases)["qualified"])
        for ref in ("92ecc883050c.044", "dadbeae5af73.028", "cbb435c9c294.044"):
            reduced = self.allrefs.replace("["+ref+"]", "")
            self.assertFalse(d.assess(reply, reduced, self.cases)["qualified"])
        reply["facts"]["turkish_items"] = 15
        self.assertFalse(d.assess(reply, self.allrefs, self.cases)["qualified"])

    def test_dispatch_order_calibration_stop_and_read_gate(self):
        for fail, expected in (("TX1", 1), ("reader-originals", 11), ("reader-passages", 12), (None, 18)):
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
                reader = FakeReader(Path(tmp), fail)
                with self.assertRaises(Invalid) if fail else contextlib.nullcontext():
                    d.execute(reader, self.cases, self.packets, self.allrefs, len)
                self.assertEqual(len(reader.jobs), expected)
                if not fail:
                    self.assertEqual(len(load(Path(tmp)/"blind-notes.json")), 6)
                    self.assertEqual(reader.jobs[:10], list(d.BUILD))
