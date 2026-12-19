import json
import random
import unittest
import warnings

import engine

SOURCE = {"a": b"def quote(s): ...", "b": b"def quote(s, safe='/'): ...", "c": b"def esc(s): ..."}
RECORDS = {
    "a:quote": dict(fields={"s": "0", "out": "value", "doc": "Quote a word."}, span=[0, 17]),
    "b:quote": dict(fields={"s": "0", "safe": "1='/'", "out": "value"}, span=[0, 27]),
    "c:esc": dict(fields={"s": "0", "out": "value", "async": True}, span=[0, 15]),
}
BEHAVIOUR = {"a:quote": lambda a: ["v", a], "b:quote": lambda a: ["v", a if a == "'x'" else a.upper()],
             "c:esc": lambda a: ["e", "TypeError"] if a == "3" else ["v", a]}


def member(f, d="", x=False, call="", form=""):
    return dict(f=f, form=form, d=d, x=x, call=call)


def group(meaning, *members, calls=()):
    return dict(meaning=meaning, calls=list(calls), members=list(members))


def link(kind, left, right, *calls, form=""):
    return dict(kind=kind, left=left, right=right, form=form, why="", calls=list(calls))


def witness(calls):
    return [BEHAVIOUR[f](a) for f, a in calls]


def proposal(groups=(), links=(), joints=()):
    return [dict(groups=list(groups), links=list(links), joints=list(joints))]


def world(**functions):
    """Records and a witness for real Python functions, so a test can state behaviour directly."""
    rows = {f"{n}:f": dict(fields={"out": "value"}, span=[0, 1]) for n in functions}

    def look(calls):
        out = []
        for f, args in calls:
            if engine.frames.literals(args) is None:      # the real sandbox refuses these too
                out.append(["?", "arguments are not plain literals"])
                continue
            pos, named = engine.frames.literals(args)
            try:
                out.append(["v", repr(functions[f[:-2]](*pos, **named))])
            except Exception as exc:
                out.append(["e", type(exc).__name__])
        return out
    return rows, look, {n: n.encode() for n in functions}


def second_decoder(raw):
    """Written from the format description in codebase/trial.py's LEGEND. Shares no code with the engine."""
    doc, records, observed = json.loads(raw), {}, {}
    base = doc.get("base", {})
    for source, rows in doc["claims"]["r"].items():
        for local, node in rows.items():
            name, edits = (None, node) if isinstance(node, dict) else (node, {}) if isinstance(node, str) else node
            fields = {**(base[name]["f"] if name else {}), **edits}
            records[f"{source}:{local}"] = {k: v for k, v in fields.items() if v is not None}
    for g, rows in doc["claims"].get("n", {}).items():
        for f, row in rows.items():
            changed = row[4] if len(row) > 4 else {}
            observed[g, f] = [changed[str(i)] if str(i) in changed else shared
                              for i, (_, shared) in enumerate(base[g].get("c", []))]
    return records, observed


def build(functions, **proposed):
    rows, look, source = world(**functions)
    knowledge, journal = engine.accept(rows, proposal(**proposed), look)
    raw, receipt = engine.compress(source, rows, knowledge, templates=engine.mined(rows))
    frozen = ({k: r["fields"] for k, r in rows.items()},
              {(g, f): m["cells"] for g, row in knowledge["groups"].items() for f, m in row["members"].items()})
    if second_decoder(raw) != frozen:
        raise AssertionError("the second decoder disagrees with the frozen target")
    return engine.Reader(raw), receipt, journal


class Engine(unittest.TestCase):
    def build(self, proposals, **kw):
        knowledge, journal = engine.accept(RECORDS, proposals, witness)
        raw, receipt = engine.compress(SOURCE, RECORDS, knowledge, **kw)
        return engine.Reader(raw), receipt, journal, raw

    def test_round_trip_with_exact_values_copied_by_code(self):
        made = group("Makes text safe to embed.", member("a:quote"), member("b:quote", "upper-cases", True, "'ab'"),
                     member("c:esc"), calls=["'x'"])
        reader, receipt, journal, raw = self.build(proposal([made]), templates=engine.mined(RECORDS))
        self.assertEqual({k: r["fields"] for k, r in reader.records.items()},
                         {k: r["fields"] for k, r in RECORDS.items()})
        note = reader.record("b:quote")["notes"][0]
        self.assertTrue(note["exception"])
        self.assertIn(["'ab'", ["v", "'AB'"], ["v", "'ab'"]], note["departures"])
        self.assertEqual((receipt["protected"], receipt["protected_with_example"], journal), (1, 1, []))
        self.assertEqual(sum(receipt["bytes_by_group"].values()), len(raw))

    def test_a_false_equivalence_is_refuted_with_its_witness(self):
        reader, receipt, journal, _ = self.build(proposal(links=[link("same", "a:quote", "b:quote", "'x'", "'ab'")]))
        seen = reader.compare("b:quote", "a:quote")
        self.assertEqual(seen["value"], "partial")
        self.assertEqual(seen["diff"], [["'ab'", "'ab'", ["v", "'AB'"], ["v", "'ab'"]]])
        self.assertEqual(journal[0]["why"], "proposed same, observed partial")

    def test_a_claimed_difference_without_a_witness_is_flagged(self):
        _, _, journal, _ = self.build(proposal(links=[link("different", "a:quote", "c:esc", "'x'")]))
        self.assertEqual(journal[0]["why"], "proposed different, observed agrees")

    def test_untested_pairs_stay_unknown(self):
        reader, _, _, _ = self.build(proposal(links=[link("same", "a:quote", "c:esc")]))
        self.assertEqual(reader.compare("a:quote", "c:esc")["status"], "unknown")
        self.assertEqual(reader.compare("b:quote", "c:esc")["status"], "unknown")
        self.assertEqual(reader.compare("b:quote", "zzz")["status"], "missing")

    def test_two_rejections_are_not_agreement(self):
        both = [("3", ["e", "TypeError"])]
        self.assertEqual(engine.verdict(both, both)[0], "untested")

    def test_shared_prose_cannot_lend_its_number_to_a_member(self):
        rows = {"a:f": dict(fields={"n": "0=3"}, span=[0, 1]), "a:g": dict(fields={"n": "0=2"}, span=[1, 2])}
        knowledge, _ = engine.accept(rows, proposal([group("Returns at most 3 items.", member("a:f"), member("a:g"))]))
        raw, _ = engine.compress({"a": b"xx"}, rows, knowledge)
        reader = engine.Reader(raw)
        self.assertIn("says 3", reader.record("a:g")["notes"][0]["warnings"][0])
        self.assertEqual(reader.record("a:f")["notes"][0]["warnings"], [])

    def test_invented_records_are_journaled_and_single_exceptions_survive(self):
        reader, receipt, journal, _ = self.build(proposal([
            group("Quotes.", member("a:quote", "never fails", True), member("z:gone"))]))
        self.assertEqual([j["why"] for j in journal], ["unknown record"])
        self.assertTrue(reader.record("a:quote")["notes"][0]["exception"])

    def test_join_keeps_every_member_and_exception(self):
        groups = [group("A", member("a:quote", "one", True), calls=["1"]),
                  group("B", member("a:quote", "two"), member("b:quote"), calls=["2", "1"]),
                  group("C", member("c:esc", "alone"))]
        out = engine.join(groups, [dict(meaning="AB", groups=["w1", "w2", "w9"])])
        self.assertEqual(out[0]["members"], [member("a:quote", "one; two", True), member("b:quote")])
        self.assertEqual(out[0]["calls"], ["1", "2"])
        groups[1]["members"][0]["form"] = "b, a"
        out = engine.join(groups, [dict(meaning="AB", groups=["w1", "w2"])])
        self.assertEqual(out[0]["members"][0]["form"], "")
        self.assertIn("as (b, a)", out[0]["members"][0]["d"])
        self.assertEqual(out[1]["members"], [member("c:esc", "alone")])

    def test_bases_open_only_when_they_pay(self):
        rows = {f"m{i}:f": dict(fields={"path": "0", "encoding": "1='utf-8'", "errors": "2='strict'",
                                        "out": "value", "n": i}, span=[0, 1]) for i in range(40)}
        source = {f"m{i}": b"x" for i in range(40)}
        knowledge, _ = engine.accept(rows, [])
        _, receipt = engine.compress(source, rows, knowledge, templates=engine.mined(rows))
        self.assertLess(receipt["bytes"], receipt["bytes_by_route"]["no base"] * 0.7)
        _, alone = engine.compress({"a": b"x"}, {"a:f": dict(fields={"p": "0"}, span=[0, 1])}, knowledge,
                                   templates=[{"p": "0"}])
        self.assertEqual(alone["route"], "no base")

    def test_types_are_not_confused(self):
        rows = {"a:f": dict(fields={"n": 1}, span=[0, 1]), "a:g": dict(fields={"n": True}, span=[0, 1]),
                "a:h": dict(fields={"n": 1}, span=[0, 1])}
        raw, _ = engine.compress({"a": b"x"}, rows, engine.accept(rows, [])[0], templates=[{"n": 1}, {"n": True}])
        self.assertIs(engine.Reader(raw).records["a:g"]["fields"]["n"], True)

    def test_cap_and_tampering_fail_loudly(self):
        with self.assertRaisesRegex(ValueError, "Nothing was dropped"):
            self.build(proposal(), cap=50)
        reader, _, _, raw = self.build(proposal())
        self.assertEqual(reader.expand("a:quote", SOURCE), "def quote(s): ...")
        with self.assertRaisesRegex(ValueError, "not the sources"):
            reader.expand("a:quote", dict(SOURCE, a=b"def quote(s): pass"))
        doc = json.loads(raw)
        doc["claims"]["r"]["a"]["quote"] = "s9"
        with self.assertRaisesRegex(ValueError, "dangling base"):
            engine.decode(engine.wire(doc))

    def test_a_tampered_member_row_is_refused(self):
        _, _, _, raw = self.build(proposal([group("Copies.", member("a:quote"), member("b:quote"), calls=["'x'"])]))
        doc = json.loads(raw)
        doc["claims"]["n"]["g1"]["a:quote"] = ["", False, "", [], {"7": None}]
        with self.assertRaisesRegex(ValueError, "invalid difference"):
            engine.decode(engine.wire(doc))


    def test_the_second_decoder_agrees_where_bases_and_removed_fields_are_used(self):
        rows = {f"m{i}:f": dict(fields={"path": "0", "encoding": "1='utf-8'", "errors": "2='strict'", "n": i} if i % 9 else
                                {"path": "0", "encoding": "1='utf-8'", "n": i}, span=[0, 1]) for i in range(40)}
        raw, receipt = engine.compress({f"m{i}": b"x" for i in range(40)}, rows, engine.accept(rows, [])[0],
                                       templates=engine.mined(rows))
        self.assertEqual(receipt["route"], "mined")
        self.assertEqual(second_decoder(raw)[0], {k: r["fields"] for k, r in rows.items()})

    def test_copies_are_one_witness(self):
        source = {"a": b"def f(s):\n    return s", "b": b"  def f(s):\n      return s", "c": b"def f(s): return s"}
        rows = {f"{n}:f": dict(fields={"s": "0"}, span=[2 * (n == "b"), len(source[n])]) for n in source}
        def made(*names):
            knowledge, _ = engine.accept(rows, proposal([group("Copies.", *(member(f"{n}:f") for n in names), calls=["'x'"])]),
                                         lambda calls: [["v", a] for _, a in calls])
            raw, receipt = engine.compress(source, rows, knowledge)
            return engine.Reader(raw), receipt
        reader, receipt = made("a", "b")
        self.assertEqual(reader.record("a:f")["notes"][0]["witnesses"][0], 1)
        self.assertGreater(receipt["observed_cells"]["shared_by_copies_only"], 0)
        self.assertTrue(reader.compare("a:f", "b:f")["copies"])
        reader, receipt = made("a", "b", "c")
        self.assertEqual(reader.record("a:f")["notes"][0]["witnesses"][0], 2)
        self.assertEqual(receipt["observed_cells"]["shared_by_copies_only"], 0)
        self.assertFalse(reader.compare("a:f", "c:f")["copies"])


class Frames(unittest.TestCase):
    def test_forms_translate_or_stay_undefined(self):
        carry = engine.frames.carry
        self.assertEqual(carry("b, a", "'x', [1]"), "[1], 'x'")
        self.assertEqual(carry("a, reverse=True", "[2]"), "[2], reverse=True")
        self.assertEqual((carry("bytes(a)", "'x'"), carry("text(a)", "b'x'")), ("b'x'", "'x'"))
        self.assertEqual(carry("", "'x', k=1"), "'x', k=1")
        for form, args in (("b", "1"), ("bytes(a)", "1"), ("text(a)", "b'\\xff'"), ("a", "1, k=2"), ("a", "open('x')"),
                           ("", "1) + g(2"), ("", "1)(2")):
            self.assertIsNone(carry(form, args), (form, args))
        for form in ("a.b", "open(a)", "a + b", "bytes(bytes(a))", "*a", "z", "a) + f(b"):
            self.assertFalse(engine.frames.usable(form), form)

    def test_shared_results_are_stored_once_and_departures_with_their_member(self):
        reader, receipt, journal = build(
            dict(p=lambda s: s.strip(), q=lambda s: s.strip(" "), r=lambda b: b.strip().decode()),
            groups=[group("Removes outer blanks.", member("p:f"), member("q:f"), member("r:f", form="bytes(a)"),
                          calls=["' a '", "'b '", "'\\tc'"])])
        self.assertEqual(receipt["observed_cells"], dict(base=8, delta=1, unknown=0, shared_by_copies_only=0, joint=0))
        self.assertGreater(receipt["saved_by_shared_results"], 0)
        self.assertIn(dict(found="exception", why="observed, not marked by the writer", item="q:f"), journal)
        note = reader.record("q:f")["notes"][0]
        self.assertEqual((note["standing"], note["departures"]), ("partial", [["'\\tc'", ["v", "'\\tc'"], ["v", "'c'"]]]))
        self.assertEqual(reader.returns("r:f", "b' a '"), dict(status="answered", value=["v", "'a'"]))
        self.assertEqual(reader.returns("r:f", "b'new'")["status"], "unknown")
        seen = reader.compare("r:f", "q:f")
        self.assertEqual((seen["value"], seen["diff"][0][:2]), ("partial", ["b'\\tc'", "'\\tc'"]))

    def test_a_missed_exception_is_found_by_search(self):
        reader, _, journal = build(dict(p=lambda s: s.lower(), q=lambda s: s.lower() if s else None),
                                   groups=[group("Lower-cases.", member("p:f"), member("q:f"), calls=["'A'"])],
                                   links=[link("same", "p:f", "q:f", "'A'")])
        self.assertEqual(reader.compare("p:f", "q:f")["value"], "partial")
        self.assertIn("''", [c[0] for c in reader.compare("p:f", "q:f")["diff"]])
        self.assertIn("proposed same, observed partial", [j["why"] for j in journal if "flagged" in j])

    def test_two_members_that_differ_are_both_reported(self):
        reader, receipt, _ = build(dict(p=lambda s: s + "/", q=lambda s: s + "?"),
                                   groups=[group("Marks a word.", member("p:f"), member("q:f"), calls=["'a'"])])
        note = reader.record("p:f")["notes"][0]
        self.assertEqual((note["standing"], note["departures"][0]), ("departs", ["'a'", ["v", "'a/'"], None]))
        self.assertEqual(receipt["found_exceptions"], 2)

    def test_only_a_real_interaction_is_kept_as_a_joint_table(self):
        functions = dict(x=lambda a, b: a ^ b, y=lambda a, b: a, z=lambda a, b: a and b)
        joints = [dict(f=f"{n}:f", form="", a=["True", "False"], b=["True", "False"], why="") for n in functions]
        reader, receipt, journal = build(functions, joints=joints)
        self.assertEqual((receipt["joints"], receipt["observed_cells"]["joint"]), (2, 8))
        self.assertEqual(build(functions, joints=joints * 3)[1]["joints"], 2)
        self.assertEqual([(j["why"], j["item"]["f"]) for j in journal], [("no interaction observed", "y:f")])
        self.assertEqual(reader.combined("x:f", a="True", b="False"),
                         dict(status="answered", value=[["v", "True"]], form=""))
        self.assertEqual(reader.combined("x:f", a="True")["status"], "unknown")
        self.assertEqual(len(reader.combined("x:f", a="True")["value"]), 2)

    def test_agreement_does_not_chain_across_different_inputs(self):
        functions = dict(p=lambda n: n, k=lambda n: min(n, 5), h=lambda n: min(n, 5) if n < 9 else 0)
        reader, _, _ = build(functions, links=[link("same", "p:f", "k:f", "2"), link("same", "k:f", "h:f", "7")])
        broken, = reader.knowledge["unresolved"]
        self.assertEqual((broken["claims"], sorted(broken["at"])),
                         (["h:f", "k:f", "p:f"], [["h:f", "7", ["v", "5"]], ["p:f", "7", ["v", "7"]]]))

    def test_round_trips_expose_a_map_that_drops_an_argument(self):
        functions = dict(p=lambda a, b: a, q=lambda a, b: a, r=lambda a: a)
        links = [link("same", "p:f", "q:f", "1, 2", "1, 3"), link("same", "q:f", "r:f", "1, 2", "1, 3", form="a"),
                 link("same", "p:f", "r:f", "1, 2", "1, 3", form="a")]
        _, receipt, _ = build(functions, links=links)
        self.assertEqual(receipt["cycles"]["triangles"], 1)
        self.assertLess(receipt["cycles"]["returned"], receipt["cycles"]["inputs"])


class Messy(unittest.TestCase):
    """A model's output can be malformed in any field. It may lose a proposal, but never a paid run."""
    ARGS = ["", "1", "'a'", "'a', 2", "[3, 1], 2", "b'x'", "b'\\xff'", "{1, 2}", "1e999", "9" * 5000, "x", "open('a')", "1, k=2",
            "k=1, k=2", "**{'a': 1}", "1) + g(2", "'\x00'", "'\ud800'", "(" * 300, "None", "True", "a", "#", "1,"]
    FORMS = ["", "a", "b, a", "a, k=1", "bytes(a)", "text(a)", "a, a", "a.b", "a +", "\x00", "bytes()", "bytes(a, k=1)", "9" * 5000,
             "\ud800"]
    TEXT = ["", " ", "ok", "Returns 3 items.", "\ud800 bad", "\n\"\\"]
    NAMES = ["p:f", "q:f", "r:f", "z:gone", "", ":", "\ud800"]

    def test_random_proposals_never_crash_and_comparison_is_symmetric(self):
        functions = dict(p=lambda *a, **k: a[0], q=lambda *a: a[0] or None, r=lambda a, b=2: (a, b))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for seed in range(300):
                rng = random.Random(seed)
                pick = rng.choice
                some = lambda make, most: [make() for _ in range(rng.randint(0, most))]
                args = lambda most=4: some(lambda: pick(self.ARGS), most)
                reader, _, _ = build(
                    functions,
                    groups=some(lambda: group(pick(self.TEXT), *some(lambda: member(
                        pick(self.NAMES), pick(self.TEXT), pick([True, False]), pick(self.ARGS), pick(self.FORMS)), 4),
                        calls=args()), 3),
                    links=some(lambda: link(pick(["same", "different"]), pick(self.NAMES), pick(self.NAMES), *args(),
                                            form=pick(self.FORMS)), 6),
                    joints=some(lambda: dict(f=pick(self.NAMES), form=pick(self.FORMS), a=args(), b=args(), why=""), 3))
                for f in reader.records:
                    for a in reader.observations(f):
                        self.assertEqual(reader.returns(f, a)["status"], "answered", (seed, f, a))
                    for h in reader.records:
                        self.assertEqual(reader.compare(f, h)["value"], reader.compare(h, f)["value"], (seed, f, h))


if __name__ == "__main__":
    unittest.main()
