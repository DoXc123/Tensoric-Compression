"""Run one library function on literal arguments and report what it did.

Each call gets its own process inside bubblewrap: no network, no home folder, no keys, read-only library.
A module is imported once per batch, and every call starts from a fork of that untouched state.
"""
import ast
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading

PYTHON = "/usr/bin/python3"
LONGEST = 400
RUNS = 3                         # a random function can repeat itself once by chance
CHUNK = 100                      # calls per sandbox
WORKERS = max(1, min(8, (os.cpu_count() or 2) // 2))

RUNNER = r'''
import ast, importlib, itertools, json, os, resource, select, signal, sys, time
def show(value):
    if hasattr(value, "__next__"):
        value = ("iterator", list(itertools.islice(value, 50)))
    if type(value) in (set, frozenset):
        return type(value).__name__ + "(" + repr(sorted(value, key=repr)) + ")"
    return repr(value)
def one(module, name, args):
    call = ast.parse("f(" + args + ")", mode="eval").body
    pos = [ast.literal_eval(a) for a in call.args]
    kw = {k.arg: ast.literal_eval(k.value) for k in call.keywords}
    try:
        f = module
        for part in name.split("."):
            f = getattr(f, part)
    except BaseException as e:
        return ["?", "not importable: " + type(e).__name__]
    if not callable(f) or isinstance(f, type):
        return ["?", "not a function"]
    try:
        result = show(f(*pos, **kw))
        # A call can act by changing its arguments. Without this, every such function would "agree" on None.
        before = [ast.literal_eval(a) for a in call.args]
        return ["v", result if before == pos else result + "; arguments now " + ", ".join(map(show, pos))]
    except Exception as e:
        return ["e", type(e).__name__]
def spawn(work, seconds):
    "Run work in its own process group. Whatever it leaves behind is killed, so nothing can hold the pipe open."
    r, w = os.pipe()
    pid = os.fork()
    if not pid:
        try:
            os.setsid()
            os.close(r)
            work(w)
        finally:
            os._exit(0)
    os.close(w)
    data, end = b"", time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0 and select.select([r], [], [], left)[0]:
        part = os.read(r, 65536)
        if not part:
            break
        data += part
    os.close(r)
    for kill in (os.killpg, os.kill):
        try:
            kill(pid, signal.SIGKILL)
        except OSError:
            pass
    os.waitpid(pid, 0)
    return data
def limit():
    resource.setrlimit(resource.RLIMIT_AS, (2**30, 2**30))
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    signal.alarm(6)
def send(fd, out):
    data = json.dumps(out).encode() + b"\n"
    while data:
        data = data[os.write(fd, data):]
def call(module, name, args, w):
    limit()
    try:
        out = one(module, name, args)
    except BaseException as e:
        out = ["?", "failed: " + type(e).__name__]
    send(w, out)
def batch(source, rows, w):
    "Import once, then give every call its own copy of that clean state."
    limit()
    try:
        module = importlib.import_module(source)
    except BaseException as e:
        for _ in rows:
            send(w, ["?", "not importable: " + type(e).__name__])
        return
    signal.alarm(0)
    for name, args in rows:
        data = spawn(lambda fd: call(module, name, args, fd), 8)
        send(w, json.loads(data) if data.endswith(b"\n") else ["?", "crashed or timed out"])
real = os.dup(1)
null = os.open(os.devnull, os.O_RDWR)
calls = json.load(sys.stdin)
for fd in (0, 1, 2):
    os.dup2(null, fd)
for source, rows in itertools.groupby(calls, key=lambda c: c[0]):
    rows = [c[1:] for c in rows]
    lines = spawn(lambda fd: batch(source, rows, fd), 10 + 8 * len(rows)).split(b"\n")[:-1]
    for i in range(len(rows)):
        os.write(real, (lines[i] if i < len(lines) else b'["?", "crashed or timed out"]') + b"\n")
'''


# Saved observations are only valid for the runner that made them.
VERSION = sha256(f"{RUNS} {LONGEST} {RUNNER}".encode()).hexdigest()[:8]


def usable(args):
    """Only literal arguments: the call text can never name or run anything else."""
    if len(args) > LONGEST or "\n" in args:
        return False
    try:
        call = ast.parse(f"f({args})", mode="eval").body
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
            return False
        for node in [*call.args, *(k.value for k in call.keywords)]:
            ast.literal_eval(node)
        return all(k.arg for k in call.keywords)
    except (SyntaxError, ValueError, TypeError, MemoryError, RecursionError):
        return False


def available():
    return bool(shutil.which("bwrap")) and Path(PYTHON).exists()


def library():
    """The folder the system Python loads its standard library from."""
    return Path(subprocess.run([PYTHON, "-I", "-c", "import os; print(os.path.dirname(os.__file__))"],
                               check=True, capture_output=True, text=True).stdout.strip())


def execute(calls, lib):
    command = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
               "--setenv", "PATH", "/usr/bin", "--setenv", "LC_ALL", "C.UTF-8", "--ro-bind", "/usr", "/usr",
               "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin",
               "--ro-bind", str(Path(lib).resolve()), str(library()), "--proc", "/proc", "--dev", "/dev",
               "--tmpfs", "/tmp", "--chdir", "/tmp", PYTHON, "-I", "-B", "-c", RUNNER]
    done = subprocess.run(command, input=json.dumps(calls), capture_output=True, text=True,
                          timeout=60 + 20 * len(calls))
    rows = [json.loads(line) for line in done.stdout.splitlines()]
    if done.returncode or len(rows) != len(calls):
        raise RuntimeError(f"sandbox failed ({len(rows)} of {len(calls)} calls): {done.stderr[-300:]}")
    return rows


class Witness:
    """Observe calls on one library tree. Run everything three times and refuse answers that change.

    With a store, every observation is kept on disk and reused, so a replay sees the same evidence. One store per library.
    """

    def __init__(self, lib, store=None):
        self.lib, self.seen, self.store, self.lock = Path(lib), {}, store and Path(store), threading.Lock()
        if self.store and self.store.exists():
            self.seen = {(f, a): out for f, a, out in map(json.loads, self.store.read_text().splitlines())}

    def __call__(self, asked):
        with self.lock:              # sizes are built side by side, but observed one after the other
            return self.observe(asked)

    def observe(self, asked):
        fresh = [k for k in dict.fromkeys(asked) if k not in self.seen]
        runnable = sorted((k for k in fresh if usable(k[1])), key=lambda k: k[0].partition(":")[0])  # one import per module
        for key in fresh:
            self.seen[key] = ["?", "arguments are not plain literals"]
        if runnable:
            calls = [[*f.split(":", 1), args] for f, args in runnable]
            parts = [calls[i:i + CHUNK] for i in range(0, len(calls), CHUNK)]
            with ThreadPoolExecutor(WORKERS) as pool:
                rows = list(pool.map(lambda part: execute(part, self.lib), parts * RUNS))
            runs = [[r for part in rows[i:i + len(parts)] for r in part] for i in range(0, len(rows), len(parts))]
            for key, a, *others in zip(runnable, *runs, strict=True):
                if any(a != b for b in others):
                    a = ["?", "changes from run to run"]
                elif a[0] == "v" and re.search(r"\bat 0x[0-9a-f]+", a[1]):
                    a = ["?", "returns an opaque object"]
                elif a[0] == "v" and len(a[1]) > LONGEST:
                    a = ["?", f"result longer than {LONGEST} characters"]
                self.seen[key] = a
        if self.store and fresh:
            with self.store.open("a") as f:
                f.writelines(json.dumps([*k, self.seen[k]]) + "\n" for k in fresh)
        return [self.seen[k] for k in asked]


if __name__ == "__main__":
    print(Witness(library())([tuple(sys.argv[1:3])])[0])
