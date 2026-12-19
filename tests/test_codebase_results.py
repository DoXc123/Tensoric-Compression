"""The published results must recount, and the pages must quote them."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).parents[1]
ROWS = {"Keyword search (BM25)": "bm25", "Tensoric, 200K": "r1-200k", "Tensoric, 1M": "r1-1m",
        "Tensoric, whole": "r1-full", "Tensoric from a code outline": "linked", "The outline, no model": "outline"}


class PublishedResults(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/codebase-results.json").read_text())
        self.readme = (ROOT / "README.md").read_text()

    def cells(self, label):
        line = next(x for x in self.readme.splitlines() if x.startswith("| " + label))
        return [c.strip() for c in line.strip("|").split("|")[1:]]

    def test_readme_scores_match_the_per_question_record(self):
        for label, arm in ROWS.items():
            marks = [self.data["runs"][r]["right"][arm] for r in ("run1", "run2")]
            self.assertEqual({len(m) for m in marks}, {self.data["questions"]})
            self.assertEqual([int(re.sub(r"\D", "", c)) for c in self.cells(label)], [m.count("1") for m in marks], label)

    def test_findings_match_the_codebase_page(self):
        page = (ROOT / "docs/CODEBASE.md").read_text()
        runs = [self.data["runs"][r] for r in ("run1", "run2")]
        for size in ("200k", "1m", "full"):
            shared = [r["findings_names_repaired"][size]["shared"] for r in runs]
            cells = [f"{x['claimed']:,} → {x['confirmed']}" for x in shared]
            cells += [", ".join(str(x["across"]) for x in shared), ", ".join(f"{r['written_tokens'][size]:,}" for r in runs)]
            self.assertIn(f"| {size} | " + " | ".join(cells) + " |", page)

    def test_the_8m_numbers_match(self):
        scale = json.loads((ROOT / "examples/scale-8m-results.json").read_text())["profiles"]
        saved = json.loads((ROOT / "competition/context-preflight.json").read_text())["runs"]
        sweep = (ROOT / "competition/CONTEXT-SWEEP.md").read_text()
        for shared in (43, 12):
            row = scale[f"8000000-{shared}"]
            receipt = next(r for r in saved if r["target"] == 8_000_000 and r["shared_fields"] == shared)
            self.assertEqual(row["tokens"], dict(source=receipt["source_tokens"],
                                                 **{k: v["tokens"] for k, v in receipt["archives"].items()}))
            for form, sizes in row["bytes"].items():
                cells = " | ".join(f"{sizes[k]:,}" for k in ("readable", "gzip", "bzip2", "zstd", "xz"))
                self.assertIn(f"| {shared}/48 | {form.title()} | {cells} |", sweep.replace("**", ""))
        high = scale["8000000-43"]
        for n in (*high["tokens"].values(), high["bytes"]["tensoric"]["bzip2"], high["bytes"]["source"]["xz"]):
            self.assertIn(f"{n:,}", self.readme)
        self.assertEqual((high["live"]["tensoric"]["calls"], high["live"]["tensoric"]["correct"]), (1, 5))

    def test_the_connection_pilot_matches(self):
        pilot = json.loads((ROOT / "examples/connection-results.json").read_text())
        narrow, wide = pilot["right"]["T2"], pilot["right"]["X1"]
        asked = pilot["asked"]["cross_document"]
        self.assertTrue(all(w > n for n, w in zip(narrow["cross_document"], wide["cross_document"])))
        self.assertTrue(all(w < n for n, w in zip(pilot["artifact_bytes"]["T2"], pilot["artifact_bytes"]["X1"])))
        share = [100 * sum(r / a for r, a in zip(arm["cross_document"], asked)) / len(asked) for arm in (narrow, wide)]
        size = [sum(pilot["artifact_bytes"][a]) / len(asked) for a in ("T2", "X1")]
        kept = [sum(arm["protected_exceptions"]) for arm in (narrow, wide)]
        for page in (self.readme, (ROOT / "docs/PLAN.md").read_text()):
            for row in (f"{share[0]:.0f}% | **{share[1]:.0f}%**", f"{size[0]:,.0f} bytes | **{size[1]:,.0f} bytes**",
                        f"{kept[0]} of 18 | **{kept[1]} of 18**"):
                self.assertIn(row, page)

    def test_the_repaired_trial_matches(self):
        data = json.loads((ROOT / "examples/repaired-results.json").read_text())
        counts = {score: {arm: [s.count("1") for s in rows] for arm, rows in arms.items()} for score, arms in data["right"].items()}
        page = (ROOT / "docs/CODEBASE.md").read_text()
        plain = self.readme.replace("**", "")
        for arm, rows in counts["tolerant"].items():
            text = ", ".join(map(str, rows))
            self.assertIn(f"| {text} | {sum(rows) / 3:.1f} |", plain, arm)
            line = next(x for x in page.splitlines() if x.startswith(f"| `{arm}`") and x.count(",") >= 4)
            self.assertTrue(line.endswith(f"| {text} | {', '.join(map(str, counts['strict'][arm]))} |"), arm)
        wins = lambda c, a, b: all(x > y for x, y in zip(c[a], c[b]))
        for score, c in counts.items():
            self.assertEqual(data["passes"][score], {p: wins(c, *p.split(" vs ")) for p in data["passes"][score]})
            self.assertEqual([wins(c, "full-1", "bm25"), wins(c, "engine", "bm25"), wins(c, "engine", "lookup")], [False, True, False])


if __name__ == "__main__":
    unittest.main()
