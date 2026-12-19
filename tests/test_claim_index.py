import unittest

from compressor import wire
from semantic_codec import Reader
from slice_replay import freeze, pilot


class Replay(unittest.TestCase):
    def setUp(self):
        self.documents = {"A": "Pilot deadline: one day.", "B": "A second record."}
        self.kept = {"c1": dict(source="A", local_label="return", definition="return after event",
                                hours=24, cohort="pilot", span=[0, 24])}

    def reader(self):
        return Reader(freeze(self.documents, self.kept, {}))

    def test_scoped_replay(self):
        self.assertEqual(pilot(self.reader(), "A", "return")["value"], 24)
        self.assertEqual(pilot(self.reader(), "B", "return")["status"], "missing")
        self.assertTrue(self.reader().doc["claims"]["c1"]["exception"])
        self.assertRaisesRegex(ValueError, "empty extraction", freeze, self.documents, {}, {})
        self.kept["c1"]["hours"] = -1
        self.assertEqual(pilot(self.reader(), "A", "return")["status"], "unknown")

    def test_conflicting_cell_is_multivalued(self):
        self.kept["c2"] = dict(self.kept["c1"], hours=48)
        reader = self.reader()
        self.assertEqual(list(reader.index.cells.values()), [{"c1", "c2"}])
        self.assertEqual(reader.index.select(("source", "A"), ("scope", "cohort", wire("pilot"))),
                         ["c1", "c2"])
        self.assertEqual(pilot(reader, "A", "return")["status"], "conflict")
        self.kept["c2"]["definition"] = "resume after notice"
        self.assertEqual(pilot(self.reader(), "A", "return")["status"], "unknown")
