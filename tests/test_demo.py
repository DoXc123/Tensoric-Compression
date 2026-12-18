import json
import unittest

import demo
from integrated_cases import gold_episode


class DemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = demo.build_data()

    def test_published_demo_is_reproducible(self):
        page = demo.render()
        self.assertEqual(demo.OUTPUT.read_bytes(), page.encode())
        payload = page.split("const data=", 1)[1].split(";\n", 1)[0]
        self.assertEqual(json.loads(payload), self.data)

    def test_export_and_scores_match_benchmark(self):
        results = json.loads((demo.ROOT / "examples/integrated-results.json").read_bytes())
        for name, layout in self.data["layouts"].items():
            reference = results["wrong_merge"] if name == "merged" else results["natural"][name]
            self.assertEqual(layout["score"], reference["scores"]["all"])
            self.assertEqual(layout["size"], len(layout["message"].encode()))
            self.assertEqual(layout["size"], reference["bytes"])
        artifact = self.data["layouts"]["differential"]["message"].encode()
        self.assertEqual(artifact, (demo.ROOT / "examples/differential.json").read_bytes())

    def test_every_selectable_episode(self):
        self.assertEqual(len(self.data["episodes"]), 264)
        for i, episode in enumerate(self.data["episodes"]):
            expected = [gold_episode(key, **episode) for key in self.data["studies"]]
            for name in ("full", "exact", "differential"):
                self.assertEqual(self.data["layouts"][name]["answers"][i], expected)
            if episode["hour"] == 24:
                expected[self.data["studies"].index("D")] = "yes"
            self.assertEqual(self.data["layouts"]["merged"]["answers"][i], expected)

    def test_live_unseen_times_and_missing_notice(self):
        for query, answer in (("hour=47&notice=23", "yes"), ("hour=47&notice=22", "no"),
                              ("hour=47&notice=", "unknown"), ("hour=&notice=5", "unknown")):
            data = demo.build_data(demo.parse_times(query))
            self.assertTrue(data["live"])
            layout = data["layouts"]["differential"]
            self.assertEqual(layout["answers"][0][data["studies"].index("F")], answer)
            self.assertEqual(layout["score"], [1635, 1635])

    def test_invalid_times(self):
        for query in ("hour=3&notice=4", "hour=-1&notice=", "hour=4.5&notice=",
                      "hour=10", "hour=11&hour=9&notice=0", "hour=1000000&notice=0"):
            with self.assertRaises(ValueError):
                demo.parse_times(query)
