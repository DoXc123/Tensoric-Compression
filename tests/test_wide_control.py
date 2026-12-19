"""Eight-field synthetic pricing control from the design handoff §9.6."""
from pathlib import Path
import unittest

from base_codec import joint_witnesses, masks, route
from compressor import decode_rules, wire
from meter import canonical

FIELDS = ("event", "f0", "f1", "f2", "f3", "f4", "f5", "f6")


def validate(row):
    if (not isinstance(row, list) or len(row) != 8
            or not all(isinstance(s, str) and s.isascii() for s in row)
            or not row[0].isdigit() or len(row[0]) != 2
            or any(v != "x" and len(v) != 48 for v in row[1:])):
        raise ValueError("invalid wide row")


def fixture():
    bases = {f"@{g}": [f"{g}{g}"] + [f"{g}{j}".ljust(48, "a") for j in range(7)]
             for g in range(10)}
    rules = {}
    for i in range(70):
        row = bases[f"@{i % 10}"].copy()
        row[1 + i // 10] = "x"
        rules[f"{i:02}"] = row
    doc = dict(base=bases, rules=route(rules, bases, FIELDS),
               support={k: masks(v, rules, list(rules)) for k, v in bases.items()})
    return rules, doc


class WideControl(unittest.TestCase):
    def test_mosaic_price_and_reconstruction(self):
        rules, expected = fixture()
        path = Path(__file__).resolve().parents[1] / "examples/v03-wide-control.json"
        raw = path.read_bytes()
        self.assertEqual(wire(expected), raw)
        self.assertEqual(len(raw), 7082)
        self.assertEqual(len(wire({"rules": route(rules, {}, FIELDS)})), 7971)
        doc = canonical(raw)
        for key, base in doc["base"].items():
            validate(base)
            self.assertEqual(joint_witnesses(doc["support"][key]), 0)
        decoded, _ = decode_rules({**doc["base"], **doc["rules"]}, validate, FIELDS)
        self.assertEqual({k: decoded[k] for k in doc["rules"]}, rules)
