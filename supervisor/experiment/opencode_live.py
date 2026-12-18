"""One isolated OpenCode session per Savant job, with a single-use metered relay."""
from __future__ import annotations

import fcntl
import json
import os
import secrets
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib import request, error

from pilot import URL, key, stream_result
from supervisor.contracts import canonical_bytes, digest
from supervisor.provider import MODEL, RateLimit, request_tokens, tiktoken_counter
from .budget import Budget, BudgetCaps
from .metered import MeteredClient, TruncatedCompletion
from .persistence import Store
from .util import parse_utc

EXE = Path.home() / ".opencode/bin/opencode"
SESSION_SECONDS = 1800


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        fp.write(canonical_bytes(data))
    os.replace(fp.name, path)


def load(path):
    return json.loads(path.read_bytes())


class Halt(Exception):
    """Stop admitting requests."""


class Invalid(Exception):
    """A completed job did not produce usable evidence."""


def parse_reply(text):
    text = text.strip()
    if text.startswith(("```json\n", "```\n")) and text.endswith("```"):
        text = text.split("\n", 1)[1][:-3]
    data = json.loads(text)
    if not isinstance(data, dict):
        raise Invalid("expected JSON object")
    return data


def config(port, output):
    return {"providers": {"savantlab": {
        "name": "Savant", "env": ["LAB_SESSION_KEY"],
        "package": "@opencode/ai/providers/openai-compatible",
        "models": {MODEL: {"name": "Savant", "limit": {"context": 4000000,
                                                       "output": output}}},
        "settings": {"baseURL": f"http://127.0.0.1:{port}/v1", "encoding": "none",
                     "headerTimeout": SESSION_SECONDS * 1000, "chunkTimeout": SESSION_SECONDS * 1000},
        "body": {"reasoning_effort": "low"}}},
        "permission": {"*": "deny"}}


def run_session(prompt, session, output, dispatch, timeout):
    """OpenCode gets an ephemeral loopback token. Only the relay has a host key."""
    token = secrets.token_hex(32)
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (self.path != "/v1/chat/completions" or result
                    or self.headers.get("Authorization") != "Bearer " + token):
                self.send_error(403)
                return
            result["called"] = True
            try:
                raw = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                messages = raw["messages"]
                if (raw["model"] != MODEL or raw.get("tools") or
                        [m["role"] for m in messages] != ["system", "user"] or
                        messages[-1]["content"].strip() != prompt.strip()):
                    raise Invalid("unexpected OpenCode request, tools or prompt truncation")
                # Normalize session-specific paths before fingerprinting the actual request.
                messages[0]["content"] = messages[0]["content"].replace(work, "/workspace")
                body = {"messages": messages, "model": MODEL, "max_tokens": output,
                        "reasoning_effort": "low", "stream": True,
                        "stream_options": {"include_usage": True}}
                result["response"] = dispatch(body, self)
            except Exception as exc:
                result["error"] = exc
                if not self.wfile.closed:
                    try:
                        self.send_error(400)
                    except OSError:
                        pass

    with tempfile.TemporaryDirectory(prefix="lab-") as work, HTTPServer(
            ("127.0.0.1", 0), Handler) as server:
        save(Path(work) / "opencode.json", config(server.server_port, output))
        env = {"HOME": work, "PATH": "/usr/bin:/bin", "LAB_SESSION_KEY": token,
               "OPENCODE_DISABLE_MODELS_FETCH": "true", "TMPDIR": work}
        for name in ("DATA", "CONFIG", "CACHE", "STATE"):
            env[f"XDG_{name}_HOME"] = work + "/" + name.lower()
        argv = [str(EXE), "run", "--standalone", "--format", "json", "--title",
                "task", "--session", session, "--model", "savantlab/" + MODEL]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            proc = subprocess.run(argv, env=env, cwd=work, input=prompt, text=True,
                                  capture_output=True, timeout=timeout)
        finally:
            server.shutdown()
            thread.join()
    if "error" in result:
        raise result["error"]
    events = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    if proc.returncode or "response" not in result:
        raise Invalid(f"OpenCode exited {proc.returncode} before completion")
    texts = []
    for event in events:
        if event.get("sessionID") != session or event["type"] not in (
                "step_start", "step_finish", "text", "reasoning"):
            raise Invalid("unexpected OpenCode event")
        if event["type"] == "text":
            texts.append(event["part"]["text"])
    if (not events or events[-1]["type"] != "step_finish"
            or events[-1]["part"]["reason"] != "stop"
            or "".join(texts).strip() != result["response"]["content"].strip()):
        raise Invalid("OpenCode result differs from the completed stream")
    return {**result["response"], "events": [e for e in events if e["type"] != "reasoning"]}


def metered_dispatch(folder, job, body, counter, cap, transport, wait, wall_seconds=SESSION_SECONDS):
    """Keep distinct comparison cells independent even when their prompts match."""
    with Store(folder / "attempts.sqlite3") as store:
        store.create_run(job, {"request": digest(body), "input_cap": cap}, "BUILDING")
        budget = Budget(store, job, BudgetCaps(max_concurrent=1), live=True, allow_live=True)
        client = MeteredClient(store, job, budget, transport, folder / "receipts",
                               counter=counter, max_retries=2, max_attempts_total=3,
                               sleep=wait, attempt_wall_seconds=wall_seconds)
        try:
            return client.complete(body, input_cap=cap)
        except (RateLimit, TruncatedCompletion) as exc:
            raise Invalid(type(exc).__name__) from exc


class Campaign:
    def __init__(self, root, plan, *, live=False):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = (self.root / "lock").open("a")
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.live = live
        self.deadline = (parse_utc(plan["stop_at_utc"]).timestamp()
                         if plan.get("stop_at_utc") else None)
        self.counter = tiktoken_counter()
        manifest = self.root / "plan.json"
        if manifest.exists() and load(manifest) != plan:
            raise Halt("frozen plan changed")
        if not manifest.exists():
            save(manifest, plan)
        self.state = {"pid": os.getpid(), "status": "starting", "plan_sha256": digest(plan)}
        self.finished = threading.Event()

    def update(self, **fields):
        self.state.update(fields, progress_at=now())
        self.heartbeat()

    def heartbeat(self):
        save(self.root / "status.json", {**self.state, "heartbeat": now()})

    def pulse(self):
        while not self.finished.wait(15):
            self.heartbeat()

    def check(self):
        if (self.root / "STOP").exists() or (self.root.parent / "STOP").exists():
            raise Halt("stop requested")
        if self.deadline is not None and self.deadline <= time.time():
            raise Halt("deadline")

    def call(self, job, prompt, cap, output):
        self.check()
        folder = self.root / "calls" / job
        identity = digest([job, prompt, cap, output, MODEL])
        session = "ses_" + digest([str(self.root), identity])[:26]
        receipt = folder / "result.json"
        if (folder / "hold.json").exists():
            pending = load(folder / "pending.json")
            hold = load(folder / "hold.json")
            if (hold.get("decision") != "abandon without retry" or hold.get("job") != job
                    or hold.get("pending_sha256") != digest(pending)
                    or pending.get("identity") != identity or receipt.exists()):
                raise Halt("hold mismatch " + job)
            raise Invalid("interrupted stream, usage uncertain, no retry: " + job)
        if receipt.exists():
            data = load(receipt)
            if data["identity"] != identity or digest(data["response"]) != data["response_sha256"]:
                raise Halt("receipt mismatch")
            return parse_reply(data["response"]["content"])
        if (folder / "failure.json").exists():
            raise Invalid(load(folder / "failure.json").get("error") or "previous failure")
        if (folder / "pending.json").exists():
            raise Halt("unresolved dispatch " + job)
        if not self.live:
            raise Halt("missing offline receipt " + job)
        self.update(job=job, session=session, status="starting OpenCode", started=now(), lines=0)
        start = time.monotonic()
        limit = SESSION_SECONDS if self.deadline is None else min(
            SESSION_SECONDS, int(self.deadline - time.time()))
        if limit < 60:
            raise Halt("deadline")

        def dispatch(body, handler):
            measured = request_tokens(body, self.counter)
            if measured > cap:
                raise Invalid("local cap exceeded")
            fingerprint = digest(body)
            record = {"identity": identity, "session": session, "request_sha256": fingerprint,
                      "measured_input": measured, "cap": cap, "max_output": output}
            save(folder / "body.json", body)
            attempt = 0

            def wait(delay):
                self.update(status="rate limited")
                retry_at = time.monotonic() + 60 * 2 ** (attempt - 1) + delay
                if retry_at - start > limit - 15:
                    raise Halt("insufficient retry time")
                while (remaining := retry_at - time.monotonic()) > 0:
                    self.check()
                    time.sleep(min(1, remaining))
                self.check()

            def transport(body):
                nonlocal attempt
                attempt += 1
                self.check()
                remaining = limit - (time.monotonic() - start)
                if remaining < 15:
                    raise Halt("insufficient dispatch time")
                req = request.Request(URL, data=canonical_bytes(body), headers={
                    "Authorization": "Bearer " + key(), "Content-Type": "application/json",
                    "Accept": "text/event-stream"})
                self.update(status="awaiting Savant", measured_input=measured, attempt=attempt)
                save(folder / "pending.json", {**record, "attempt": attempt, "time": now()})
                try:
                    stream = request.urlopen(req, timeout=remaining)
                except error.HTTPError as exc:
                    code = exc.code
                    exc.close()
                    os.replace(folder / "pending.json", folder / f"http-{code}-{attempt}.json")
                    if code == 429:
                        raise RateLimit() from None
                    raise Halt(f"HTTP {code}") from None
                with stream:
                    save(folder / "pending.json", {**load(folder / "pending.json"),
                         "provider_request_id": stream.headers.get("x-request-id")})
                    handler.send_response(200)
                    handler.send_header("Content-Type", "text/event-stream")
                    handler.end_headers()
                    def lines():
                        last = 0
                        for i, line in enumerate(stream):
                            if time.monotonic() - start > limit:
                                raise TimeoutError("stream deadline")
                            if time.monotonic() - last > 10:
                                self.update(status="streaming", lines=i+1)
                                last = time.monotonic()
                            handler.wfile.write(line)
                            yield line
                    raw = stream_result(lines(), None, None)
                    response = {**raw, **record, "seconds": round(time.monotonic()-start, 3),
                                "request_id": stream.headers.get("x-request-id"), "time": now()}
                    save(folder / "provider.json", response)
                    return {**response, "provider_request_id": response["request_id"]}

            metered_dispatch(folder, job, body, self.counter, cap, transport, wait, limit)
            return load(folder / "provider.json")

        try:
            response = run_session(prompt, session, output, dispatch, limit+30)
            usage = response.get("usage") or {}
            if not all(type(usage.get(k)) is int and usage[k] >= 0
                       for k in ("prompt_tokens", "completion_tokens")):
                raise Halt("missing usage")
            if response["model"] != MODEL:
                raise Halt("model mismatch")
            if usage["prompt_tokens"] > cap or usage["completion_tokens"] > output:
                raise Invalid("provider cap exceeded")
            save(receipt, {"identity": identity, "response": response,
                           "response_sha256": digest(response)})
            (folder / "pending.json").unlink()
            self.update(status="received", last_complete=job, last_usage=usage)
            return parse_reply(response["content"])
        except Exception as exc:
            if (folder / "pending.json").exists() and not (folder / "provider.json").exists():
                raise Halt("uncertain dispatch " + job + " " + type(exc).__name__) from exc
            if (folder / "provider.json").exists():
                (folder / "pending.json").unlink(missing_ok=True)
            save(folder / "failure.json", {"time": now(), "error": str(exc)[:240]})
            raise
