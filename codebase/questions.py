"""The questions. Answers come from running the code, never from the author or a model.

  python3 -m codebase.questions --freeze     run every call on the edited and the original library
"""
import argparse
import json
from pathlib import Path

from codebase import corpus, sandbox

FILE = Path(__file__).with_name("questions.json")
FROZEN = "79ce168017521ee3957f5176516d309e9bc93f1d6f1def30bc199362a1a79089"
TEXT = "'The quick brown fox jumps over the lazy dog near the river.'"

# What does this call return? The first 17 touch a planted change, the rest do not.
SINGLE = [
    ("html:escape", '"it\'s <b>"'), ("string:capwords", "'big red dog'"),
    ("xml.sax.saxutils:escape", "'a > b < c'"), ("xml.sax.saxutils:quoteattr", "'a\\tb'"),
    ("shlex:quote", "''"), ("textwrap:wrap", TEXT), ("textwrap:fill", TEXT),
    ("difflib:get_close_matches", "'appel', ['ape', 'apple', 'peach', 'appeal']"),
    ("statistics:median_grouped", "[1, 2, 2, 3, 4, 4, 4, 4, 4, 5]"), ("statistics:quantiles", "[10, 20, 30, 40, 50, 60, 70, 80, 90]"),
    ("calendar:leapdays", "2000, 2004"), ("email.utils:unquote", "'<ann@example.com>'"),
    ("wsgiref.util:guess_scheme", "{'HTTPS': '1'}"), ("http.cookiejar:is_HDN", "'example.com.'"),
    ("urllib.parse:quote", "'a:b c'"), ("urllib.parse:parse_qsl", "'a=&b=1'"), ("base64:b32decode", "'mzxw6==='"),
    ("statistics:median_low", "[1, 3, 5, 7]"), ("statistics:median_high", "[1, 3, 5, 7]"),
    ("email.utils:decode_rfc2231", "\"utf-8'en\""), ("urllib.request:parse_http_list", "'a, \"b, c\", d'"),
    ("http.cookiejar:liberal_is_HDN", "'10.0.0.1'"), ("base64:b16decode", "'ff'"),
    ("urllib.parse:quote_from_bytes", "b'a:b c'"), ("urllib.parse:parse_qs", "'a=&b=1'"),
    ("textwrap:indent", "'a\\n\\nb', '> '"), ("shlex:split", "\"a 'b c' # d\""),
    ("html:unescape", "'&lt;b&gt; &amp;amp;'"), ("glob:escape", "'a[1]*.txt'"),
]
# Which of these calls give the same result as the first one? Mostly from different modules.
PAIRS = [
    [("html:escape", '"it\'s <b"'), ("xml.sax.saxutils:escape", '"it\'s <b"'),
     ("xml.sax.saxutils:quoteattr", '"it\'s <b"'), ("html:unescape", '"it\'s &lt;b"')],
    [("html:escape", "'a > b'"), ("xml.sax.saxutils:escape", "'a > b'"), ("html:unescape", "'a &amp;gt; b'"),
     ("xml.sax.saxutils:unescape", "'a > b'")],
    [("urllib.parse:quote", "'a:b c'"), ("urllib.parse:quote_from_bytes", "b'a:b c'"),
     ("http.cookiejar:escape_path", "'a:b c'"), ("urllib.parse:quote_plus", "'a:b c'"),
     ("email.utils:encode_rfc2231", "'a:b c'")],
    [("urllib.parse:quote", "'a b/c'"), ("urllib.parse:quote_from_bytes", "b'a b/c'"),
     ("email.utils:encode_rfc2231", "'a b/c'"), ("urllib.parse:quote_plus", "'a b/c'")],
    [("shlex:quote", "''"), ("shlex:join", "['']"), ("xml.sax.saxutils:quoteattr", "''"),
     ("pprint:pformat", "''")],
    [("calendar:leapdays", "2000, 2004"), ("calendar:leapdays", "2000, 2005"), ("calendar:leapdays", "2001, 2009"),
     ("calendar:leapdays", "1999, 2003")],
    [("email.utils:unquote", "'<a>'"), ("html:unescape", "'&lt;a&gt;'"), ("email.utils:unquote", "'\"<a>\"'"),
     ("email.utils:unquote", "'(a)'")],
    [("http.cookiejar:is_HDN", "'example.com.'"), ("http.cookiejar:liberal_is_HDN", "'example.com.'"),
     ("http.cookiejar:is_HDN", "'.example.com'"), ("http.cookiejar:is_HDN", "''")],
    [("base64:b32decode", "'mzxw6==='"), ("base64:b32hexdecode", "'cpnmu==='"), ("base64:b16decode", "'666f6f'"),
     ("base64:b64decode", "'Zm9v'")],
    [("urllib.parse:parse_qsl", "'a='"), ("urllib.parse:parse_qsl", "'a=', True"),
     ("urllib.parse:parse_qsl", "'a'"), ("urllib.parse:parse_qsl", "'a=', False")],
    [("statistics:median_low", "[1, 2, 3, 4]"), ("statistics:median_high", "[1, 2, 3, 4]"),
     ("statistics:median_high", "[1, 2, 3]"), ("statistics:median_low", "[1, 2, 3]")],
    [("string:capwords", "'a b'"), ("string:capwords", "'a b', ' '"), ("string:capwords", "'a-b', '-'"),
     ("string:capwords", "'a  b'")],
    [("wsgiref.util:guess_scheme", "{'HTTPS': '1'}"), ("wsgiref.util:guess_scheme", "{'HTTPS': 'on'}"),
     ("wsgiref.util:guess_scheme", "{}"), ("wsgiref.util:guess_scheme", "{'HTTPS': 'off'}")],
]

# Name another function that behaves the same here. The partner proves that an answer exists. Any other that fits counts.
FIND = [
    ("inspect:cleandoc", "textwrap:dedent", ["'  a\\n  b'", "'x\\ny'"]),
    ("pprint:saferepr", "reprlib:repr", ["[1, 2]", "{'a': 'b'}"]),
    ("ast:literal_eval", "json:loads", ["'[1, 2]'", "'{\"a\": 3}'"]),
    ("urllib.parse:unquote", "urllib.request:url2pathname", ["'/a%20b'", "'/x%2By'"]),
    ("http.cookiejar:escape_path", "urllib.parse:quote", ["'/a b'", "'/x/y?z'"]),
    ("email.utils:encode_rfc2231", "urllib.parse:quote_plus", ["'a/b'", "'x:y'"]),
    ("email.utils:unquote", "http.cookiejar:strip_quotes", ["'\"a b\"'", "'x'"]),
    ("shlex:join", "subprocess:list2cmdline", ["['ls', '-l']", "['a', 'b', 'c']"]),
    ("json:dumps", "json.encoder:py_encode_basestring", ["'ab'", "'a\"b'"]),
    ("bisect:bisect_left", "operator:indexOf", ["[1, 2, 3], 2", "[4, 5, 6], 6"]),
]


def call(f, args):
    return f"{f.replace(':', '.')}({args})"


def result(outcome):
    if outcome[0] == "?":
        raise SystemExit(f"not a usable question: {outcome[1]}")
    return outcome[1] if outcome[0] == "v" else "raises " + outcome[1]


def found(q, value, records, witness):
    """Grade a find question by running whatever public function was named, as long as its module is in the library.

    A function made by assignment has no record of its own, such as reprlib:repr, but it still counts.
    """
    key = value.strip().strip("`'\"").removesuffix("()")
    if ":" not in key:
        key = ":".join(key.rpartition(".")[::2])
    module, _, name = key.partition(":")
    if module not in {k.partition(":")[0] for k in records} or module == q["target"].split(":")[0] \
            or not all(p.isidentifier() and not p.startswith("_") for p in name.split(".")) \
            or name.split(".")[-1] == q["target"].split(":")[1]:
        return False
    return witness([(key, a) for a in q["calls"]]) == witness([(q["target"], a) for a in q["calls"]])


def freeze():
    if FILE.exists():
        raise SystemExit("The questions are frozen.")
    asked = list(dict.fromkeys(SINGLE + [c for row in PAIRS for c in row]
                               + [(f, a) for x, y, calls in FIND for f in (x, y) for a in calls]))
    now = dict(zip(asked, sandbox.Witness(corpus.LIB)(asked)))
    before = dict(zip(asked, sandbox.Witness(sandbox.library())(asked)))
    out = []
    for c in SINGLE:
        out.append(dict(kind="single", question=f"What does {call(*c)} return?", answer=result(now[c]),
                        original=result(before[c]), functions=[c[0]]))
    for first, *rest in PAIRS:
        letters = "abcd"[:len(rest)]
        listed = "; ".join(f"({n}) {call(*c)}" for n, c in zip(letters, rest))
        same = lambda seen: "".join(n for n, c in zip(letters, rest) if seen[c] == seen[first]) or "none"
        out.append(dict(kind="pair", question=f"Which of these calls give exactly the same result as "
                        f"{call(*first)}? {listed}. Answer with the letters, or none.", answer=same(now),
                        original=same(before), functions=sorted({c[0] for c in (first, *rest)})))
    for target, partner, calls in FIND:
        if [now[target, a] for a in calls] != [now[partner, a] for a in calls] or any(now[target, a][0] != "v" for a in calls):
            raise SystemExit(f"{partner} does not match {target}")
        listed = " and ".join(call(target, a) for a in calls)
        out.append(dict(kind="find", question=f"Name one public function with a different name, in a different module, that "
                        f"returns the same results as {listed} when given the same arguments. Answer as module:function.",
                        answer=partner, original=partner, functions=[target], target=target, calls=calls))
    for i, q in enumerate(out, 1):
        q.update(id=f"q{i:02}", changed=q["answer"] != q["original"])
    FILE.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--freeze", action="store_true")
    if p.parse_args().freeze:
        for q in freeze():
            print(q["id"], "CHANGED" if q["changed"] else "       ", q["answer"][:70], "|", q["original"][:70], "|", q["functions"][0])
