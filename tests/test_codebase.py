from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib import error

import engine
from codebase import corpus, questions, reach, sandbox, savant, trial
from codebase.savant import CallFailed, Savant

SNAPSHOT = {
    "html": b'def escape(s, quote=False):\n    """Escape text.\n\n    More words."""\n    if s is None:\n        raise ValueError("no")\n    return s\n\n'
            b'def _private(): pass\n',
    "web": b'class Page:\n    @property\n    def title(self):\n        return 1\n    def send(self, a, /, b=2, *rest, c, d="x", **more):\n'
           b'        def inner():\n            raise KeyError\n        yield a\n\nasync def quote(s): ...\n',
    "_hidden": b"def f(): pass\n",
}


def fake(body):
    """A stand-in for Savant: proposes one group and one link, and answers every question the same way."""
    system, names = body["messages"][0]["content"], body["response_format"]["json_schema"]["schema"]["properties"]
    if "joins" in names:
        out = dict(joins=[dict(meaning="Prepares text.", groups=["w1", "w2"])], links=[])
    elif "packages" in names:
        out = dict(package="html", groups=[dict(meaning="Prepares text.", calls=["'a'", "'b'"], members=[
                       dict(f="html:escape", form="", d="leaves quotes alone", x=True, call="'a'"),
                       dict(f="web:quote", form="", d="", x=False, call=""),
                       dict(f="web:made_up", form="", d="", x=False, call="")])], joints=[],
                   links=[dict(kind="same", left="html:escape", right="web:quote", form="", why="", calls=["'a'", "'b'"])])
        out = dict(packages=[out, dict(package="web", groups=[], joints=[], links=[])])
    else:
        assert "fall back on general knowledge" in system
        out = {k: dict(value="'a'", source="context") for k in names}
    return dict(content=json.dumps(out), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=5))


def witness(calls):
    return [["?", "not importable"] if f == "web:made_up" else ["v", args if f == "html:escape" or args == "'a'" else "'B'"] for f, args in calls]


ASKED = [dict(id="q1", kind="single", question="What does html.escape('a') return?", answer="'a'", original="'A'", changed=True, functions=["html:escape"]),
         dict(id="q2", kind="pair", question="Which?", answer="ab", original="ab", changed=False,
              functions=["html:escape", "web:quote"]),
         dict(id="q3", kind="find", question="Name one", answer="web:quote", original="web:quote", changed=False,
              functions=["html:escape"], target="html:escape", calls=["'a'"])]


class Corpus(unittest.TestCase):
    def test_facts_are_copied_from_the_code(self):
        rows = corpus.extract(SNAPSHOT)
        self.assertEqual(sorted(rows), ["html:escape", "web:Page.send", "web:Page.title", "web:quote"])
        self.assertEqual(rows["html:escape"]["fields"], {
            "p.s": "0", "p.quote": "1=False", "raises": "ValueError", "out": "value", "doc": "Escape text."})
        self.assertEqual(rows["web:Page.send"]["fields"], {
            "p.a": "0/", "p.b": "1=2", "p.rest": "*args", "p.c": "*", "p.d": "*='x'", "p.more": "**kwargs", "out": "yields"})
        self.assertEqual(rows["web:Page.title"]["fields"], {"kind": "property", "out": "value"})
        self.assertTrue(rows["web:quote"]["fields"]["async"])
        for key, row in rows.items():
            text = SNAPSHOT[key.partition(":")[0]][slice(*row["span"])]
            self.assertTrue(text.startswith((b"def ", b"async def ")), key)

    def test_questions_are_frozen(self):
        self.assertEqual(sha256(questions.FILE.read_bytes()).hexdigest(), questions.FROZEN)
        rows = json.loads(questions.FILE.read_text())
        self.assertEqual((len(rows), sum(q["changed"] for q in rows if q["kind"] == "single")), (52, 17))

    @unittest.skipUnless(corpus.LIB.exists() and sandbox.available(), "needs the built corpus and bubblewrap")
    def test_frozen_library_still_gives_the_frozen_answers(self):
        corpus.verify()
        calls = questions.SINGLE
        seen = sandbox.Witness(corpus.LIB)(calls)
        truth = [q["answer"] for q in json.loads(questions.FILE.read_text()) if q["kind"] == "single"]
        self.assertEqual([questions.result(o) for o in seen], truth)


    @unittest.skipUnless(corpus.LIB.exists() and sandbox.available(), "needs the built corpus and bubblewrap")
    def test_the_search_finds_real_differences_nobody_wrote_down(self):
        """A supplied proposal: it checks the engine on real code, not what a model would discover."""
        names = [f"{m}:{f}" for m in ("posixpath", "ntpath") for f in ("basename", "splitext")]
        rows = {n: dict(fields={"out": "value"}, span=[0, 1]) for n in names}
        knowledge, _ = engine.accept(rows, [dict(
            groups=[dict(meaning="Returns the last part of a path.", calls=["'a/b'"], members=[
                dict(f=n, form="", d="", x=False, call="") for n in names if "basename" in n])],
            links=[dict(kind="same", left=names[1], right=names[3], form="", why="", calls=["'a.b'"])])],
            sandbox.Witness(corpus.LIB))
        raw, receipt = engine.compress({m: b"x" for m in ("posixpath", "ntpath")}, rows, knowledge)
        reader = engine.Reader(raw)
        self.assertEqual([reader.compare(names[i], names[i + 2])["value"] for i in (0, 1)], ["partial", "partial"])
        self.assertEqual(receipt["found_exceptions"], 2)


class Reach(unittest.TestCase):
    """The stand-in functions live in modules a, b and c. A window holds a and b, or everything."""
    FUNCTIONS = {"a:f": str.strip, "b:f": str.strip, "c:f": str.strip, "c:g": lambda s: s.strip() if s != " x " else "odd",
                 "b:loose": lambda s: s.strip() if s != " y" else "no"}
    WINDOWS = {1: {"200k": dict(a=0, b=0, c=1), "1m": dict(a=0, b=0, c=0), "full": dict(a=0, b=0, c=0)}}

    def artifact(self, groups=(), links=()):
        rows = {f: dict(fields={"out": "value"}, span=[i, i + 1]) for i, f in enumerate(self.FUNCTIONS)}
        look = lambda calls: [["v", repr(self.FUNCTIONS[f](engine.frames.literals(a)[0][0]))] for f, a in calls]
        member = lambda f, x=False: dict(f=f, form="", d="", x=x, call="")
        knowledge, _ = engine.accept(rows, [dict(
            groups=[dict(meaning="Strips.", calls=list(calls), members=[member(*m) for m in members]) for calls, members in groups],
            links=[dict(kind=k, left=f, right=h, form="", why="", calls=c) for k, f, h, c in links])], look)
        return engine.compress({m: b"abcde" + m.encode() for m in "abc"}, rows, knowledge)[0]

    def test_findings_count_by_the_smallest_context_that_holds_them(self):
        wide = self.artifact([(("' x '", "'y '"), [("a:f",), ("b:f",), ("c:f",), ("c:g", True)])])
        small = self.artifact([(("' x '", "'y '"), [("a:f",), ("b:f",)])])
        got = reach.measure({(1, "full"): wide, (1, "200k"): small}, self.WINDOWS)
        self.assertEqual(got[1, "full"]["shared"], dict(claimed=6, confirmed=3, reach={"200k": 1, "1m": 2, "full": 0},
                                                        across=2, across_known=2))
        self.assertEqual((got[1, "200k"]["shared"]["across"], got[1, "200k"]["shared"]["across_known"]), (0, 2))
        self.assertEqual(got[1, "full"]["exceptions"]["confirmed"], 1)

    def test_another_runs_input_can_refute_a_weakly_tested_claim(self):
        weak = self.artifact(links=[("same", "c:f", "b:loose", ["'p'", "'q'"])])
        strong = self.artifact(links=[("different", "b:loose", "c:f", ["' y'"])])
        alone = reach.measure({(1, "full"): weak}, self.WINDOWS)
        both = reach.measure({(1, "full"): weak, (1, "200k"): strong}, self.WINDOWS)
        self.assertEqual((alone[1, "full"]["shared"]["across"], both[1, "full"]["shared"]["across"]), (1, 0))
        self.assertEqual(both[1, "200k"]["distinct"]["across"], 1)

    def test_agreeing_on_one_constant_result_is_not_a_finding(self):
        self.assertEqual(reach.judge({("1", "1"): (["v", "None"], ["v", "None"]), ("2", "2"): (["v", "None"], ["v", "None"])}), "untested")

    def test_paired_comparison(self):
        got = reach.paired({"full": dict.fromkeys(range(6), 3), "200k": {**dict.fromkeys(range(6), 1), 9: 5}})
        self.assertEqual(got, {"full - 200k": dict(repeats=6, mean=2.0, low=2, high=2, larger_wins=6, p=0.0312)})
        self.assertEqual(reach.paired({"full": {1: 2, 2: 1}, "1m": {1: 1, 2: 2}})["full - 1m"]["p"], 1.0)


class Sandbox(unittest.TestCase):
    def test_only_literal_arguments_are_accepted(self):
        for args in ("'a', key=[1, {'b': (2, None)}]", "-1", "b'x'"):
            self.assertTrue(sandbox.usable(args), args)
        for args in ("__import__('os').system('id')", "open('/etc/passwd')", "x", "*[1]", "**{'a': 1}", "1) + g(2",
                     "'a' * 10**9", "1\n"):
            self.assertFalse(sandbox.usable(args), args)

    @unittest.skipUnless(sandbox.available(), "needs bubblewrap")
    def test_calls_are_isolated_and_unstable_results_refused(self):
        home = repr(str(Path.home()))
        seen = sandbox.Witness(sandbox.library())([
            ("html:escape", "'<'"), ("os.path:exists", home), ("socket:create_connection", "('1.1.1.1', 53), 1"),
            ("shutil:copyfile", "'/usr/bin/env', '/usr/bin/env2'"), ("os:_exit", "0"), ("random:randbytes", "8"),
            ("os.path:exists", "'/etc/passwd'"), ("html:escape", "1"), ("nope:f", "1")])
        self.assertEqual(seen[0], ["v", "'&lt;'"])
        self.assertEqual(seen[1], ["v", "False"])
        self.assertEqual(seen[2][0], "e")
        self.assertEqual(seen[3], ["e", "OSError"])
        self.assertEqual([s[0] for s in seen[4:6]], ["?", "?"])
        self.assertEqual(seen[6], ["v", "False"])
        self.assertEqual(seen[7], ["e", "AttributeError"])
        self.assertEqual(seen[8][0], "?")

    @unittest.skipUnless(sandbox.available(), "needs bubblewrap")
    def test_a_call_that_changes_its_arguments_is_seen(self):
        seen = sandbox.Witness(sandbox.library())([("bisect:insort_left", "[1, 3], 2"), ("heapq:heapify", "[2, 1]"),
                                                   ("heapq:heapify", "[1, 2]"), ("bisect:bisect_left", "[1, 3], 2")])
        self.assertEqual(seen, [["v", "None; arguments now [1, 2, 3], 2"], ["v", "None; arguments now [1, 2]"], ["v", "None"], ["v", "1"]])

    @unittest.skipUnless(sandbox.available(), "needs bubblewrap")
    def test_saved_observations_are_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            store, calls = Path(folder) / "seen.jsonl", [("html:escape", "'<'"), ("html:escape", "x")]
            first = sandbox.Witness(sandbox.library(), store)(calls)
            with mock.patch.object(sandbox, "execute", side_effect=AssertionError("ran again")):
                self.assertEqual(sandbox.Witness(sandbox.library(), store)(calls), first)

    @unittest.skipUnless(sandbox.available(), "needs bubblewrap")
    def test_one_call_cannot_affect_another_or_hold_the_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            lib = Path(folder) / "lib"
            shutil.copytree(sandbox.library(), lib, ignore=shutil.ignore_patterns(
                "test", "tests", "site-packages", "dist-packages", "idlelib", "tkinter", "__pycache__"))
            (lib / "probe.py").write_text(
                "import os, time\nseen = []\ndef count(x):\n    seen.append(x)\n    return len(seen)\n"
                "def leave(x):\n    if not os.fork():\n        time.sleep(600)\n    return x\n")
            (lib / "broken.py").write_text("raise SystemExit\n")
            got = sandbox.Witness(lib)([("probe:count", "1"), ("probe:count", "2"), ("probe:leave", "3"),
                                        ("broken:f", "1"), ("probe:count", "4")])
        self.assertEqual(got, [["v", "1"], ["v", "1"], ["v", "3"], ["?", "not importable: SystemExit"], ["v", "1"]])


class Client(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder, self.sent = Path(self.tmp.name), 0

    def ask(self, reply):
        def transport(body):
            self.sent += 1
            if isinstance(reply, Exception):
                raise reply
            return reply
        return Savant(self.folder, live=True, transport=transport)("wide", "s", "u", {}, 100)

    def ledger(self):
        return [json.loads(r) for r in (self.folder / "ledger.jsonl").read_text().splitlines()]

    def test_a_cut_off_answer_is_kept_and_never_resent(self):
        usage = dict(prompt_tokens=10, completion_tokens=100, completion_tokens_details=dict(reasoning_tokens=90))
        cut = dict(content='{"groups": [', finish_reason="length", usage=usage)
        with self.assertRaisesRegex(CallFailed, "finish_reason=length"):
            self.ask(cut)
        held, = (self.folder / "calls").glob("*.held.json")
        self.assertEqual(json.loads(held.read_text())["content"], cut["content"])
        self.assertEqual(self.ledger()[0]["reasoning"], 90)
        with self.assertRaisesRegex(CallFailed, "held, finish_reason=length"):
            self.ask(dict(content="{}", finish_reason="stop", usage=usage))
        self.assertEqual(self.sent, 1)
        held.unlink()
        self.assertEqual(self.ask(dict(content="{}", finish_reason="stop", usage=usage)), {})

    def test_a_half_character_cannot_cost_a_paid_answer(self):
        reply = dict(content='{"d": "bad \\ud800 text"}', finish_reason="stop", usage={})
        self.assertEqual(self.ask(reply), {"d": "bad ? text"})
        self.assertEqual(self.ask(reply), {"d": "bad ? text"})      # and again from disk
        self.assertEqual(self.sent, 1)

    def test_a_lost_answer_counts_at_its_worst_case(self):
        with self.assertRaises(CallFailed):
            self.ask(TimeoutError("read"))
        row, = self.ledger()
        self.assertTrue(row["usd_is_worst_case"] and row["usd"] > 0)

    def test_a_refused_request_says_why_and_is_not_held(self):
        refusal = error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b"prompt too long"))
        self.addCleanup(refusal.close)
        with self.assertRaisesRegex(CallFailed, "HTTP 400: prompt too long"):
            self.ask(refusal)
        self.assertEqual(self.ledger()[0]["usd"], 0)
        self.assertEqual(list((self.folder / "calls").iterdir()), [])

    def test_no_cap_unless_one_is_given(self):
        (self.folder / "ledger.jsonl").write_text(json.dumps(dict(usd=1e6)) + "\n")
        reply = dict(content="{}", finish_reason="stop", usage={})
        self.assertEqual(self.ask(reply), {})
        with self.assertRaisesRegex(CallFailed, "spending cap"):
            Savant(self.folder, live=True, cap_usd=1, transport=lambda body: reply)("other", "s", "u", {})

    def test_the_share_grows_when_the_other_job_ends(self):
        with mock.patch.object(savant, "other_jobs", side_effect=[[7], []]):
            room = savant.room_beside_others(every=-1)
            self.assertEqual((room(), room()), (savant.SHARED_TOKENS, savant.MINUTE_TOKENS))

    def test_a_shared_key_keeps_the_input_in_flight_small(self):
        lock, now, most = threading.Lock(), [0], [0]

        def transport(body):
            size = len("".join(m["content"] for m in body["messages"])) / savant.BYTES_PER_TOKEN
            with lock:
                now[0] += size
                most[0] = max(most[0], now[0])
            time.sleep(.05)
            with lock:
                now[0] -= size
            return dict(content="{}", finish_reason="stop", usage={})
        client = Savant(self.folder, live=True, transport=transport, room=250)
        with mock.patch.object(savant, "MINUTE_TOKENS", 1), mock.patch.object(savant.time, "time", iter(range(0, 10**6, 100)).__next__), \
                ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda i: client(f"c{i}", "s", str(i) * 370, {}), range(6)))
        self.assertLessEqual(most[0], 250)

    def test_a_broken_stream_keeps_what_arrived(self):
        class Broken(io.BytesIO):
            def __iter__(self):
                yield b'data: {"choices": [{"delta": {"content": "half"}}]}\n'
                raise ConnectionResetError
        with mock.patch.object(savant, "api_key", lambda: "k"), \
                mock.patch.object(savant.request, "urlopen", lambda *a, **k: Broken()):
            got = savant.stream({})
        self.assertEqual((got["content"], got["finish_reason"]), ("half", "broken stream, ConnectionResetError"))


class Trial(unittest.TestCase):
    def go(self, folder, **kw):
        records = corpus.extract(SNAPSHOT)
        with mock.patch.object(trial, "SIZES", {"200k": 1, "1m": 10**6, "full": None}):   # one module a window, then all
            return trial.run(Savant(folder, **kw), SNAPSHOT, records, ASKED, witness, repeats=2)

    def test_every_size_is_built_checked_scored_and_compared(self):
        with tempfile.TemporaryDirectory() as folder:
            report = self.go(folder, live=True, transport=fake)
            replay = self.go(folder)
        self.assertEqual(json.loads(json.dumps(replay)), json.loads(json.dumps(report)))
        names = [f"r{r}-{size}" for r in (1, 2) for size in trial.SIZES]
        self.assertEqual(sorted(report["scores"]), sorted([*names, "bm25", "linked", "memory", "outline"]))
        self.assertEqual((report["runs"]["r1-200k"]["receipt"]["reads"], report["runs"]["r1-full"]["receipt"]["reads"]), (3, 1))
        self.assertEqual((report["runs"]["r1-200k"]["receipt"]["written"], report["runs"]["r1-full"]["receipt"]["written"]), (20, 5))
        self.assertEqual(report["comparison"]["tokens written"]["full - 200k"]["mean"], -15)
        self.assertEqual(report["comparison"]["left_out"], [])
        self.assertEqual(report["runs"]["r1-200k"]["receipt"]["links"], {"partial": 1})
        for made in [report["baselines"]["linked"], *(report["runs"][n]["receipt"] for n in names if "200k" not in n)]:
            self.assertEqual((made["protected"], made["links"]), (1, {"partial": 1}))
            self.assertEqual(made["observed_cells"]["base"], 2)
            self.assertEqual(made["journal"], {
                "member: unknown record": 1, "link: proposed same, observed partial": 1,
                "exception: observed, not marked by the writer": 1})
        for arm in ("bm25", "outline"):
            self.assertLessEqual(report["scores"][arm]["bytes"], max(report["scores"][f"r1-{s}"]["bytes"] for s in trial.SIZES))
        full = report["scores"]["r1-full"]
        self.assertEqual((full["changed_single"], full["unchanged"], full["find"]), ("1/1", "0/1", "0/1"))

    def test_all_sizes_and_the_outline_read_at_the_same_time(self):
        together = threading.Barrier(6)          # 3 small windows, 1m, full and the outline

        def transport(body):
            if "packages" in body["response_format"]["json_schema"]["schema"]["properties"]:
                together.wait(20)                # breaks unless all six are in flight at once
            return fake(body)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(trial, "SIZES", {"200k": 1, "1m": 10**6, "full": None}):
            report = trial.run(Savant(folder, live=True, transport=transport), SNAPSHOT, corpus.extract(SNAPSHOT), ASKED, witness, repeats=1)
        self.assertEqual((report["comparison"]["left_out"], len(report["scores"])), ([], 7))

    def test_a_build_with_a_failed_read_is_left_out_of_the_comparison(self):
        def flaky(body):
            made = fake(body)
            if body["messages"][1]["content"].count("### MODULE") == 1 and "MODULE web" in body["messages"][1]["content"]:
                made["finish_reason"] = "length"
            return made
        with tempfile.TemporaryDirectory() as folder:
            report = self.go(folder, live=True, transport=flaky)
        self.assertEqual(report["comparison"]["left_out"], ["r1-200k", "r2-200k"])
        self.assertEqual(list(report["comparison"]["questions right"]), ["full - 1m"])

    def test_answers_have_no_limit_and_every_size_reads_everything_once(self):
        bodies = []
        with tempfile.TemporaryDirectory() as folder:
            self.go(folder, live=True, transport=lambda body: bodies.append(body) or fake(body))
        self.assertTrue(all("max_tokens" not in b for b in bodies))
        for repeat in (1, 2):
            order = trial.ordered(SNAPSHOT, repeat)
            for parts in trial.windows(order).values():
                self.assertEqual([n for p in parts for n in p], list(order))
        many = {f"{p}.{i}": b"" for p in "abcdefgh" for i in range(3)}
        mixed = list(trial.ordered(many, 2))
        self.assertEqual(sorted(mixed), sorted(many))
        self.assertNotEqual(mixed, list(many))
        self.assertTrue(all(len({n[0] for n in mixed[i:i + 3]}) == 1 for i in range(0, 24, 3)))   # packages stay whole

    def test_offline_by_default(self):
        def never(body):
            raise AssertionError("sent a request")
        with tempfile.TemporaryDirectory() as folder:
            report = self.go(folder, transport=never)
        self.assertEqual(report["scores"], {})
        self.assertIn("live calls are off", report["runs"]["r1-full"]["receipt"]["failed"]["r1-full-1"])

    def test_small_windows_cover_every_module_once_and_join_without_loss(self):
        self.assertEqual([n for part in trial.split(SNAPSHOT, 150) for n in part], list(SNAPSHOT))
        records, calls = corpus.extract(SNAPSHOT), []

        def call(name, *rest):
            calls.append(name)
            return json.loads(fake(dict(messages=[dict(content=rest[0])], response_format=dict(
                json_schema=dict(schema=rest[2]))))["content"])
        requests = [(f"narrow-{i}", trial.WRITE_SYSTEM, "") for i in (1, 2)]
        raw, receipt = trial.build(call, "narrow", requests, SNAPSHOT, records, witness, [])
        self.assertEqual(calls[-1], "narrow-join")
        self.assertEqual((receipt["groups"], receipt["protected"]), (1, 1))
        self.assertEqual(engine.Reader(raw).record("html:escape")["notes"][0]["difference"], "leaves quotes alone")

    def test_a_found_function_is_graded_by_running_it(self):
        records = corpus.extract(SNAPSHOT)
        found = lambda value, calls: questions.found(dict(target="html:escape", calls=calls), value, records, witness)
        self.assertTrue(found("web:quote", ["'a'"]))
        self.assertTrue(found("web.quote()", ["'a'"]))
        self.assertFalse(found("web:quote", ["'a'", "'b'"]))      # differs on one input
        self.assertFalse(found("html:escape", ["'a'"]))           # the target itself
        self.assertFalse(found("web:made_up", ["'a'"]))
        self.assertTrue(found("web:alias", ["'a'"]))              # no record, but it runs and fits
        for name in ("builtins:repr", "web:_private", "web:", "web"):
            self.assertFalse(found(name, ["'a'"]), name)

    @unittest.skipUnless(corpus.LIB.exists() and sandbox.available(), "needs the built corpus and bubblewrap")
    def test_every_frozen_answer_passes_its_own_grading(self):
        records, look = corpus.extract(corpus.load()), sandbox.Witness(corpus.LIB)
        for q in json.loads(questions.FILE.read_text()):
            right = questions.found(q, q["answer"], records, look) if q["kind"] == "find" else trial.same(q["answer"], q["answer"])
            self.assertTrue(right, q["id"])

    def test_grading_is_by_value(self):
        for truth, value in (("'a'", '"a"'), ("[1, 2]", "[1,2]"), ("ab", "a, b"), ("ab", "(a)(b)"),
                             ("none", "None"), ("raises Error", "raises Error")):
            self.assertTrue(trial.same(truth, value), (truth, value))
        for truth, value in (("2", "2.0"), ("True", "1"), ("'a'", "a b"), ("ab", "abc"), ("ab", ""), ("raises Error", "Error")):
            self.assertFalse(trial.same(truth, value), (truth, value))


if __name__ == "__main__":
    unittest.main()
