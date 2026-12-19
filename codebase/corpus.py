"""Freeze the code corpus: the standard library's source, with planted changes nobody can know by heart.

  python3 -m codebase.corpus --build     copy the system library to runs/codebase/lib and plant the changes
  python3 -m codebase.corpus --verify    check that copy against codebase/manifest.json
"""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

import engine
from codebase import sandbox

HERE = Path(__file__).resolve().parent
RUN = HERE.parent / "runs" / "codebase"
LIB, MANIFEST = RUN / "lib", HERE / "manifest.json"
SKIP = {"test", "tests", "__pycache__", "site-packages", "dist-packages", "idlelib", "turtledemo", "tkinter",
        "ensurepip", "_pyrepl", "pydoc_data"}

# file, exact old text, new text. Each changes what a public function returns.
CHANGES = [
    ("html/__init__.py", "def escape(s, quote=True):", "def escape(s, quote=False):"),
    ("string/__init__.py", "return (sep or ' ').join(", "return (sep or '-').join("),
    ("xml/sax/saxutils.py", '    data = data.replace(">", "&gt;")\n    data = data.replace("<", "&lt;")\n    if entities',
     '    data = data.replace("<", "&lt;")\n    if entities'),
    ("xml/sax/saxutils.py", "'\\r': '&#13;', '\\t':'&#9;'}", "'\\r': '&#13;'}"),
    ("shlex.py", "        return \"''\"\n", "        return '\"\"'\n"),
    ("textwrap.py", "def wrap(text, width=70, **kwargs):", "def wrap(text, width=40, **kwargs):"),
    ("textwrap.py", "def fill(text, width=70, **kwargs):", "def fill(text, width=50, **kwargs):"),
    ("difflib.py", "def get_close_matches(word, possibilities, n=3, cutoff=0.6):",
     "def get_close_matches(word, possibilities, n=2, cutoff=0.6):"),
    ("statistics.py", "def median_grouped(data, interval=1.0):", "def median_grouped(data, interval=2.0):"),
    ("statistics.py", "def quantiles(data, *, n=4,", "def quantiles(data, *, n=5,"),
    ("calendar.py", "    y1 -= 1\n    y2 -= 1\n    return (y2//4", "    y1 -= 1\n    return (y2//4"),
    ("email/utils.py", "        if str.startswith('<') and str.endswith('>'):\n            return str[1:-1]\n    return str",
     "        if str.startswith('(') and str.endswith(')'):\n            return str[1:-1]\n    return str"),
    ("wsgiref/util.py", "in ('yes','on','1'):", "in ('yes','on'):"),
    ("http/cookiejar.py", '    if text[0] == "." or text[-1] == ".":\n        return False\n    return True',
     '    if text[0] == ".":\n        return False\n    return True'),
    ("urllib/parse.py", "def quote(string, safe='/',", "def quote(string, safe='/:',"),
    ("urllib/parse.py", "def parse_qsl(qs, keep_blank_values=False,", "def parse_qsl(qs, keep_blank_values=True,"),
    ("base64.py", "def b32decode(s, casefold=False,", "def b32decode(s, casefold=True,"),
]


def files(lib):
    for path in sorted(lib.rglob("*.py")):
        parts = path.relative_to(lib).parts
        if not any(p in SKIP or p.startswith("config-") for p in parts[:-1]) and not path.name.startswith("_sysconfigdata"):
            yield "/".join(parts), path


def module(rel):
    parts = rel[:-3].split("/")
    return ".".join(parts[:-1] if parts[-1] == "__init__" and len(parts) > 1 else parts)


def load(lib=LIB):
    """{module name: source bytes}, in reading order."""
    return {module(rel): path.read_bytes() for rel, path in files(lib)}


def build():
    if LIB.exists():
        raise SystemExit(f"{LIB} already exists")
    source = sandbox.library()
    shutil.copytree(source, LIB, ignore=shutil.ignore_patterns("test", "tests", "__pycache__", "config-*"))
    for rel, old, new in CHANGES:
        path = LIB / rel
        text = path.read_text()
        if text.count(old) != 1:
            raise SystemExit(f"{rel}: expected exactly one {old!r}, found {text.count(old)}")
        path.write_text(text.replace(old, new))
    if MANIFEST.exists():        # frozen: main() now checks this copy against it
        return
    snapshot = load(LIB)
    MANIFEST.write_text(json.dumps(dict(
        python=sys.version.split()[0], files=len(snapshot), bytes=sum(map(len, snapshot.values())),
        changes=len(CHANGES), digest=engine.digest(snapshot),
        sha256={k: sha256(v).hexdigest() for k, v in snapshot.items()}), indent=1) + "\n")


def verify():
    made, snapshot = json.loads(MANIFEST.read_text()), load(LIB)
    wrong = [k for k in made["sha256"].keys() | snapshot.keys()
             if k not in snapshot or sha256(snapshot[k]).hexdigest() != made["sha256"].get(k)]
    if wrong or engine.digest(snapshot) != made["digest"]:
        raise SystemExit(f"corpus differs from the manifest: {sorted(wrong)[:5]}")
    return made


# ------------------------------------------------------------------ facts that code can copy exactly

def own(node):
    """Walk a function's body without entering nested functions or classes."""
    todo = list(node.body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            todo.extend(ast.iter_child_nodes(n))


def facts(node, in_class):
    a, fields, marks = node.args, {}, {d.id for d in node.decorator_list if isinstance(d, ast.Name)}
    plain = a.posonlyargs + a.args
    first = len(plain) - len(a.defaults)
    skip = in_class and "staticmethod" not in marks and bool(plain)
    for i, p in enumerate(plain):
        if i == 0 and skip:
            continue
        kind = f"{i - skip}" + ("/" if i < len(a.posonlyargs) else "")
        fields["p." + p.arg] = kind + (f"={ast.unparse(a.defaults[i - first])}" if i >= first else "")
    for p, default in zip(a.kwonlyargs, a.kw_defaults):
        fields["p." + p.arg] = "*" + (f"={ast.unparse(default)}" if default else "")
    for p, stars in ((a.vararg, "*args"), (a.kwarg, "**kwargs")):
        if p:
            fields["p." + p.arg] = stars
    body = list(own(node))
    raised = {ast.unparse(n.exc.func if isinstance(n.exc, ast.Call) else n.exc)
              for n in body if isinstance(n, ast.Raise) and n.exc}
    if raised:
        fields["raises"] = ",".join(sorted(raised))
    if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in body):
        fields["out"] = "yields"
    elif any(isinstance(n, ast.Return) and n.value is not None for n in body):
        fields["out"] = "value"
    if isinstance(node, ast.AsyncFunctionDef):
        fields["async"] = True
    for mark in marks & {"property", "classmethod", "staticmethod"}:
        fields["kind"] = mark
    doc = (ast.get_docstring(node) or "").strip().split("\n\n")[0]
    if doc:
        fields["doc"] = " ".join(doc.split())[:160]
    return fields


def extract(snapshot):
    """One record per public function and method: signature, defaults, direct raises, first words of its docs."""
    records = {}
    for source, raw in snapshot.items():
        if any(p.startswith("_") for p in source.split(".")):
            continue
        starts = [0]
        for line in raw.splitlines(keepends=True):
            starts.append(starts[-1] + len(line))

        def walk(node, names):
            for c in node.body:
                if isinstance(c, ast.ClassDef) and not c.name.startswith("_"):
                    walk(c, [*names, c.name])
                elif isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) and not c.name.startswith("_"):
                    key, n = f"{source}:{'.'.join([*names, c.name])}", 2
                    while (key if n == 2 else f"{key}#{n - 1}") in records:
                        n += 1
                    records[key if n == 2 else f"{key}#{n - 1}"] = dict(
                        fields=facts(c, bool(names)),
                        span=[starts[c.lineno - 1] + c.col_offset, starts[c.end_lineno - 1] + c.end_col_offset])
        walk(ast.parse(raw), [])
    return records


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--build", action="store_true")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.build:
        build()
    if args.build or args.verify:
        made = verify()
        print({k: v for k, v in made.items() if k != "sha256"})


if __name__ == "__main__":
    main()
