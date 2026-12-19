"""Shared frames: one set of calls written once, and a partial map from it into each member's own arguments.

A frame call is a literal argument list such as "'a b', 2". Its positional values are named a, b, c ...
A form maps it into one member's vocabulary: "b, a" swaps, "a, indent=2" fixes an option, "bytes(a)" and
"text(a)" convert. An empty form passes the call unchanged. A form that does not apply is undefined, never guessed.
"""
import ast
from collections import Counter
import string

from compressor import wire

NAMES = "abcdef"
MARKS = [string.punctuation[i:i + 8] for i in range(0, 32, 8)]   # in parts, so one mark cannot hide another
CASTS = {"bytes": (str, str.encode), "text": (bytes, bytes.decode)}
BAD = (SyntaxError, ValueError, TypeError, KeyError, MemoryError, RecursionError)


def parse(args):
    call = ast.parse(f"f({args})", mode="eval").body
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or not all(k.arg for k in call.keywords):
        raise ValueError("not an argument list")
    return call.args, {k.arg: k.value for k in call.keywords}


def literals(args):
    """(positional values, keyword values), or None if this is not a literal argument list."""
    try:
        pos, named = parse(args)
        return [ast.literal_eval(n) for n in pos], {k: ast.literal_eval(n) for k, n in named.items()}
    except BAD:
        return None


def write(pos, named):
    return ", ".join([*map(repr, pos), *(f"{k}={v!r}" for k, v in named.items())])


def fill(node, values):
    if isinstance(node, ast.Name):
        return values[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in CASTS:
        (inner,), (kind, cast) = node.args, CASTS[node.func.id]
        value = fill(inner, values)
        if type(value) is not kind or node.keywords:
            raise ValueError("conversion does not apply")
        return cast(value)
    return ast.literal_eval(node)


def carry(form, args):
    """Translate one frame call into a member's own arguments. None where the map is undefined."""
    got = literals(args)
    if got is None:
        return None
    if not form:
        return args
    if got[1] or len(got[0]) > len(NAMES):   # named values have no letter, so only the empty form can pass them
        return None
    values = dict(zip(NAMES, got[0]))
    try:
        pos, named = parse(form)
        return write([fill(n, values) for n in pos], {k: fill(n, values) for k, n in named.items()})
    except BAD:
        return None


def usable(form):
    """Is this a form at all? Only letters, literals and the two conversions of a letter are allowed."""
    if not form:
        return True
    def fine(node):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in CASTS:
            return len(node.args) == 1 and not node.keywords and isinstance(node.args[0], ast.Name) and fine(node.args[0])
        if isinstance(node, ast.Name):
            return node.id in NAMES
        ast.literal_eval(node)
        return True
    try:
        pos, named = parse(form)
        return all(map(fine, [*pos, *named.values()]))
    except BAD:
        return False


# ------------------------------------------------------------------ searching for a separating input

def near(v):
    """Boundary neighbours of one value, chosen by type alone."""
    if type(v) is bool:
        return [not v]
    if type(v) in (int, float):
        return [type(v)(0), -v, v + 1]
    if type(v) is str:
        return ["", v.upper(), v + " ", *(v + m for m in MARKS)]
    if type(v) is bytes:
        return [b"", v.upper(), v + b" ", *(v + m.encode() for m in MARKS)]
    if type(v) in (list, tuple):
        return [v[:0], v[:1], v[::-1]] + [type(v)([w, *v[1:]]) for w in near(v[0])[-len(MARKS):]] if v else []
    return []


def variants(args):
    got = literals(args)
    if got is None:
        return []
    pos, named = got
    out = [write([*pos[:i], w, *pos[i + 1:]], named) for i, v in enumerate(pos) for w in near(v)]
    out += [write(pos, {**named, k: w}) for k, v in named.items() for w in near(v)]
    return [a for a in dict.fromkeys(out) if a != write(pos, named)]


def pattern(outcomes):
    """Which members behave alike on one call, whatever the results are."""
    first = {}
    return tuple(None if o is None else first.setdefault(wire(o), i) for i, o in enumerate(outcomes))


# ------------------------------------------------------------------ base + delta over the member x call table

def common(outcomes):
    """The result at least two members give, or None. Values win ties over errors."""
    count = Counter(wire(o) for o in outcomes if o is not None)
    kept = {wire(o): o for o in outcomes if o is not None}
    top = min(count, key=lambda k: (-count[k], kept[k][0] != "v", k), default=None)
    return kept[top] if top is not None and count[top] > 1 else None


def shared(rows):
    """For each call: the shared result, and whether members gave results without any two agreeing."""
    columns = list(zip(*rows))
    base = [common(c) for c in columns]
    return base, [b is None and sum(o is not None for o in c) > 1 for b, c in zip(base, columns)]


def roots(members, i, root):
    """Distinct origins behind the shared result of call i. Verbatim copies have one origin."""
    top = common([m["cells"][i] for m in members.values()])
    return {root.get(f, f) for f, m in members.items() if top is not None and m["cells"][i] == top}


def difference(base, cells):
    """Only the cells where a member departs from the base. None marks a cell that could not be observed."""
    return {str(i): o for i, (b, o) in enumerate(zip(base, cells, strict=True)) if o != b}


def restore(base, delta):
    cells = list(base)
    for i, o in delta.items():
        if not i.isdigit() or str(int(i)) != i or int(i) >= len(base) or cells[int(i)] == o:
            raise ValueError("invalid difference")
        cells[int(i)] = o
    return cells


def departures(base, split, cells):
    """Numbers of the calls where this member differs from the shared result, or where nobody agrees."""
    return [i for i, (b, s, o) in enumerate(zip(base, split, cells)) if o is not None and o != b and (s or b is not None)]


def standing(base, split, cells):
    """How a member relates to the others. Agreement needs an observed value, not a shared error."""
    agree = sum(o is not None and o == b and o[0] == "v" for b, o in zip(base, cells))
    depart = departures(base, split, cells)
    return "partial" if agree and depart else "follows" if agree else "departs" if depart else "untested"


def joint(rows):
    """Do two arguments act only together? True if some 2 x 2 block is not explained by either argument alone.

    Four different results, one argument alone, or no effect at all do not show an interaction.
    """
    plain = {(0, 0, 0, 0), (0, 0, 2, 2), (0, 1, 0, 1), (0, 1, 2, 3)}
    return any(pattern([rows[i][j], rows[i][l], rows[k][j], rows[k][l]]) not in plain
               for i in range(len(rows)) for k in range(i + 1, len(rows))
               for j in range(len(rows[0])) for l in range(j + 1, len(rows[0])))
