"""SubQ Savant client: streamed, cached, logged. Nothing is sent unless live=True."""
from hashlib import sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
import threading
import time
from urllib import error, request

URL = "https://api.subq.ai/v1/chat/completions"
MODEL = "subq-savant-1.4"
USD_IN, USD_OUT = 0.10 / 1e6, 0.50 / 1e6  # assumed rates, for the spending cap only
CONCURRENT = 8                            # the Start plan allows 10 requests at once
SHARED_TOKENS = 2_700_000                 # what this project takes at once, and a minute, next to another job
MINUTE_TOKENS = 4_500_000                 # the Start plan allows 5M input tokens a minute, and 5M at once
BYTES_PER_TOKEN = 3.7                     # Savant counted 3.76 on the whole corpus. Lower keeps windows under their size
EFFORT = "high"                           # the pilot with "low" stopped after 3,500 tokens of answer
EXPECTED_OUTPUT = 100_000                 # reserved per call when the answer has no limit. A longer one can pass the cap
OTHER_JOBS = (b"tools.register_", b"slice_live.py", b"jingle.py")  # jobs that share the API key


class CallFailed(Exception):
    pass


def other_jobs():
    found = []
    for d in Path("/proc").glob("[0-9]*"):
        try:
            argv = (d / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if b"python" in argv[0] and any(j in a for a in argv[1:] for j in OTHER_JOBS):
            found.append(int(d.name))
    return found


def room_beside_others(every=10):
    """The small share while another job runs, the full one as soon as it has ended. Looked up every few seconds."""
    state = dict(at=float("-inf"), room=SHARED_TOKENS)

    def room():
        if time.monotonic() - state["at"] > every:
            state.update(at=time.monotonic(), room=SHARED_TOKENS if other_jobs() else MINUTE_TOKENS)
        return state["room"]
    return room


def api_key():
    value = os.getenv("SUBQ_API_KEY") or ""
    path = Path.home() / ".config/subq/key"
    if not value and path.is_file():
        value = path.read_text()
    if not value.strip():
        raise CallFailed("SubQ credential is missing")
    return value.strip()


def stream(body):
    req = request.Request(URL, data=json.dumps(body).encode(), headers={
        "Authorization": "Bearer " + api_key(), "Content-Type": "application/json",
        "Accept": "text/event-stream"})
    text, usage, finish = [], None, None
    with request.urlopen(req, timeout=1800) as response:
        try:
            for line in response:
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                chunk = json.loads(data)
                usage = chunk.get("usage") or usage
                for choice in chunk.get("choices") or ():
                    text.append((choice.get("delta") or {}).get("content") or "")
                    finish = choice.get("finish_reason") or finish
        except (OSError, ValueError, HTTPException) as exc:  # keep what already arrived
            finish = f"broken stream, {type(exc).__name__}"
    # One character can arrive as two halves in separate chunks. Join them, and replace a half left alone.
    whole = "".join(text).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return dict(content=whole, finish_reason=finish, usage=usage or {})


def parse(content):
    """JSON whose text can always be written back as UTF-8: a lone surrogate becomes '?'."""
    return json.loads(json.dumps(json.loads(content), ensure_ascii=False).encode("utf-8", "replace"))


class Savant:
    """Finished calls are read back from disk, so a rerun never pays twice.

    An answer that was cut off or malformed is saved as NAME.held.json and blocks that exact request.
    Sending it again is the owner's decision: move the held file away first.
    """

    def __init__(self, folder, live=False, cap_usd=None, transport=stream, room=None):
        self.folder, self.live, self.cap, self.transport, self.room = Path(folder), live, cap_usd, transport, room
        self.lock, self.window, self.held, self.active, self.open = threading.Condition(), [], 0.0, 0, 0
        (self.folder / "calls").mkdir(parents=True, exist_ok=True)

    def spent(self):
        path = self.folder / "ledger.jsonl"
        return sum(json.loads(r)["usd"] for r in path.read_text().splitlines()) if path.exists() else 0.0

    def log(self, **row):
        with self.lock, (self.folder / "ledger.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")

    def reserve(self, tokens, worst):
        with self.lock:
            while True:
                room = self.room() if callable(self.room) else self.room or MINUTE_TOKENS
                t = time.time()
                self.window = [(a, n) for a, n in self.window if t - a < 60]
                if (not self.window or sum(n for _, n in self.window) + tokens <= room) \
                        and (not self.active or self.active + tokens <= room) and self.open < CONCURRENT:
                    break
                self.lock.wait(timeout=2)
            if self.cap is not None and self.spent_unlocked() + self.held + worst > self.cap:
                raise CallFailed(f"spending cap of ${self.cap:.2f} would be exceeded")
            self.held += worst
            self.active += tokens
            self.open += 1
            self.window.append((time.time(), tokens))

    spent_unlocked = spent

    def written(self, prefix):
        """Tokens generated for one build, reasoning included."""
        rows = [json.loads(p.read_text()) for p in (self.folder / "calls").glob(prefix + "-*.json")]
        return sum((r.get("usage") or {}).get("completion_tokens", 0) for r in rows)

    def __call__(self, name, system, user, schema, max_tokens=None):
        """Without max_tokens the answer may use all the context that the input leaves."""
        body = dict(model=MODEL, reasoning_effort=EFFORT, stream=True,
                    stream_options={"include_usage": True},
                    messages=[dict(role="system", content=system), dict(role="user", content=user)],
                    response_format=dict(type="json_schema", json_schema=dict(name="out", strict=True, schema=schema)))
        if max_tokens:
            body["max_tokens"] = max_tokens
        fingerprint = sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        path = self.folder / "calls" / f"{name}-{fingerprint[:12]}.json"
        if path.exists():
            return parse(json.loads(path.read_text())["content"])
        held = path.with_suffix(".held.json")
        if held.exists():
            raise CallFailed(f"{name}: held, {json.loads(held.read_text())['problem']}. See {held.name}")
        if not self.live:
            raise CallFailed(f"{name}: not cached, and live calls are off")
        if (self.folder / "STOP").exists():
            raise CallFailed("STOP file present")
        tokens = int(len((system + user).encode()) / BYTES_PER_TOKEN)
        worst = tokens * USD_IN + (max_tokens or EXPECTED_OUTPUT) * USD_OUT
        for attempt in range(1, 4):
            self.reserve(tokens, worst)
            start, usage, problem, wait, result, sent = time.monotonic(), {}, None, 0, None, True
            try:
                result = self.transport(body)
                usage = result["usage"]
                if result["finish_reason"] != "stop":
                    problem = f"finish_reason={result['finish_reason']}"
                else:
                    value = parse(result["content"])
            except error.HTTPError as exc:
                problem, sent = f"HTTP {exc.code}: {exc.read(500).decode(errors='replace')}", False
                wait = {429: 300, 502: 30, 503: 30, 504: 30}.get(exc.code, 0)
            except error.URLError as exc:
                problem, sent = f"no connection: {exc.reason}"[:200], False
            except (OSError, ValueError, HTTPException) as exc:
                problem = f"{type(exc).__name__}: {exc}"[:200]
            finally:
                with self.lock:
                    self.held -= worst
                    self.active -= tokens
                    self.open -= 1
                    self.lock.notify_all()
            # Sent but no usage came back: count the worst case, so the cap stays safe.
            usd = (usage.get("prompt_tokens", 0) * USD_IN + usage.get("completion_tokens", 0) * USD_OUT
                   if usage or not sent else worst)
            self.log(name=name, attempt=attempt, ok=not problem, error=problem, usd=usd, usd_is_worst_case=sent and not usage,
                     seconds=round(time.monotonic() - start, 1), input=usage.get("prompt_tokens"),
                     output=usage.get("completion_tokens"),
                     reasoning=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"), at=time.strftime("%FT%TZ", time.gmtime()))
            if not problem:
                path.write_text(json.dumps(dict(name=name, sha256=fingerprint, **result), ensure_ascii=False))
                return value
            if sent:  # probably paid for: keep all of it, and never resend it silently
                held.write_text(json.dumps(dict(name=name, sha256=fingerprint, problem=problem, **(result or {})),
                                           ensure_ascii=False))
            if not wait or attempt == 3:
                break
            time.sleep(wait)
        raise CallFailed(f"{name}: held, {problem}. See {held.name}" if held.exists() else f"{name}: {problem}")
