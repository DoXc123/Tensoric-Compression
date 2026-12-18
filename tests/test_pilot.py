import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pilot


class PilotTests(unittest.TestCase):
    def test_linked_sources_and_roundtrip(self):
        for seed in range(20):
            targets, sources, gold = pilot.layout(seed, 100)
            ids = {c[f] for c in gold for f in pilot.FIELDS[-3:]}
            self.assertEqual(set(pilot.linked(targets, sources)), ids)
            self.assertEqual(pilot.unpack(pilot.compress(gold)), gold)
            self.assertEqual(pilot.score(gold, gold)["correct_episodes_with_sources"], 24)
            self.assertEqual(len(pilot.compress(gold)["rules"]), 6)

    def test_missing_duplicate_wrong_source_and_boundary(self):
        _, _, gold = pilot.layout()
        self.assertEqual(pilot.score([], gold)["correct_episodes_with_sources"], 0)
        with self.assertRaises(ValueError):
            pilot.score([gold[0], *gold], gold)
        for change, expected in (({"inclusive": False}, 23), ({"manual": "bogus"}, 21)):
            result = pilot.score([{**gold[0], **change}, *gold[1:]], gold)
            self.assertEqual(result["correct_episodes_with_sources"], expected)
            self.assertEqual(result["exact_with_sources"], 7)

    def test_replay_no_new_calls(self):
        _, _, gold = pilot.layout()
        with TemporaryDirectory() as work, patch("pilot.call", return_value={"claims":gold}) as mock:
            args = SimpleNamespace(seed=43, extra=24, dir=Path(work), live=True, replay=False)
            with contextlib.redirect_stdout(io.StringIO()):
                pilot.run(args)
                pilot.run(args)
                args.replay, args.live = True, False
                pilot.run(args)
            self.assertEqual(mock.call_count, 2)
            path = next(Path(work).glob("linked*.json"))
            payload = json.loads(path.read_text())
            payload["request_hash"] = "wrong"
            path.write_text(json.dumps(payload))
            with self.assertRaises(ValueError):
                pilot.run(args)
