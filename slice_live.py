#!/usr/bin/env python3
"""Thin-slice live experiments: Savant extraction -> Savant-written base -> compile -> reader.

Runs E7 (width of the first layer) and a slim E8 (method at matched reader size) on the
planted corpus. See docs/EXPERIMENTS.md and docs/THIN-SLICE.md. Every Savant call is cached
under the campaign folder, so a rerun resumes and replays finished calls without spending.

  python3 slice_live.py run --campaign runs/thin-slice/NAME --seeds 1-30 --live
  python3 slice_live.py run --campaign runs/thin-slice/dry --seeds 1-2 --dry
  python3 slice_live.py status --campaign runs/thin-slice/NAME
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import planted  # noqa: E402

MODEL = "subq-savant-1.4"
USD_IN, USD_OUT = 0.10 / 1e6, 0.50 / 1e6  # project rates, as in width_harness.py
NARROW, MID = 2, 8
BATCH = 10
ARMS = ("T2", "T8", "T40", "X1", "NB", "SUM", "BM25", "RAW")
_lock = threading.Lock()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# ---------------------------------------------------------------- Savant calls

class CallFailed(Exception):
    pass


def live_transport(body):
    from pilot import complete
    return complete(body, timeout=1200)


DEFAULT_LIMITS = {
    "max_concurrent": 8,      # ceiling when this campaign has the key to itself
    "shared_cap": 3,          # ceiling while another live Savant job is running
    "minute_tokens_shared": 400_000,   # our input-token budget per minute beside the other trial
    "minute_tokens_alone": 4_000_000,  # SubQ allows ~5M input tokens a minute per key
    "minute_requests_shared": 40,      # the other trial plans for 200 of SubQ's 250 a minute
    "minute_requests_alone": 200,
    "pause_seconds": 300,     # every worker waits this long after an HTTP 429
    "recover_seconds": 1200,  # one penalty step is forgiven after this long without a 429
    "others": {"pidfiles": ["~/eye-live/lifecycle2.pid"],
               "patterns": ["register_lifecycle_trial"]},
}


class Gate:
    """Adaptive, process-wide limit on concurrent Savant calls.

    The key serves about 10 concurrent requests. Another live trial (Divergence-Eye,
    ~/eye-live) uses up to 6 and halts on its second HTTP 429. While it (or any job listed in
    limits.json "others") is alive, this campaign stays at shared_cap. When it ends, the cap
    rises to max_concurrent. Every 429 pauses all workers and lowers the cap by one; quiet
    time restores it. limits.json is re-read every 15 s, so the supervisor can retune it live.
    """

    def __init__(self, limits_path=None, log=None, fixed=None):
        self.limits_path = Path(limits_path) if limits_path else None
        self.log = log or (lambda *a, **k: None)
        self.fixed = fixed
        self.cond = threading.Condition()
        self.running = 0
        self.paused_until = 0.0
        self.penalty = 0
        self.last_429 = 0.0
        self.checked = 0.0
        self.target = fixed or 1
        self.window = []  # (time, estimated input tokens) of calls started in the last minute
        self.shared = True
        self.limits = dict(DEFAULT_LIMITS)
        self.refresh(force=True)

    def _others_alive(self):
        alive = []
        for pf in self.limits.get("others", {}).get("pidfiles", []):
            try:
                pid = int(Path(os.path.expanduser(pf)).read_text().strip())
                os.kill(pid, 0)
                alive.append(pf)
            except (OSError, ValueError):
                pass
        for pat in self.limits.get("others", {}).get("patterns", []):
            for d in Path("/proc").iterdir():
                if not d.name.isdigit() or int(d.name) == os.getpid():
                    continue
                try:
                    if pat.encode() in (d / "cmdline").read_bytes():
                        alive.append(pat)
                        break
                except OSError:
                    pass
        return alive

    def refresh(self, force=False):
        now_t = time.time()
        if not force and now_t - self.checked < 15:
            return
        self.checked = now_t
        if self.fixed:
            return
        if self.limits_path and self.limits_path.exists():
            try:
                self.limits = {**DEFAULT_LIMITS, **json.loads(self.limits_path.read_text())}
            except (OSError, ValueError) as exc:
                self.log("limits_error", error=str(exc)[:200])
        if self.penalty and now_t - self.last_429 > self.limits["recover_seconds"]:
            self.penalty -= 1
            self.last_429 = now_t
        others = self._others_alive()
        self.shared = bool(others)
        cap = self.limits["shared_cap"] if others else self.limits["max_concurrent"]
        target = 0 if int(cap) <= 0 else max(1, int(cap) - self.penalty)  # 0 = wait entirely
        if target != self.target:
            self.log("gate", target=target, previous=self.target, others=others,
                     penalty=self.penalty)
            self.target = target
            with self.cond:
                self.cond.notify_all()

    def _flow_ok(self, tokens):
        if self.fixed:
            return True
        t = time.time()
        self.window = [(a, b) for a, b in self.window if t - a < 60]
        mode = "shared" if self.shared else "alone"
        used = sum(b for _, b in self.window)
        return (len(self.window) < self.limits[f"minute_requests_{mode}"]
                and (used + tokens <= self.limits[f"minute_tokens_{mode}"] or not self.window))

    def acquire(self, tokens=0):
        with self.cond:
            while True:
                self.refresh()
                if (time.time() >= self.paused_until and self.running < self.target
                        and self._flow_ok(tokens)):
                    self.running += 1
                    self.window.append((time.time(), tokens))
                    return
                self.cond.wait(timeout=5)

    def release(self):
        with self.cond:
            self.running -= 1
            self.cond.notify_all()

    def throttle(self):
        with self.cond:
            self.paused_until = time.time() + self.limits["pause_seconds"]
            self.penalty += 1
            self.last_429 = time.time()
        self.checked = 0
        self.refresh(force=True)

    @property
    def pause(self):
        return self.limits["pause_seconds"]


GATE = Gate(fixed=2)


class Caller:
    """Cached, retried, logged Savant calls. A finished call is never sent again."""

    def __init__(self, folder, transport, log):
        self.folder = Path(folder)
        self.transport = transport
        self.log = log

    def __call__(self, name, body, retries=3, validate=None):
        """validate(result) raises ValueError for an unusable reply; it is retried, and the
        last reply is kept (marked valid=False) if every attempt is unusable."""
        path = self.folder / "calls" / f"{name}.json"
        if path.exists():
            saved = json.loads(path.read_text())
            if saved.get("ok") and saved.get("request") == body:
                if validate is None or saved.get("valid", True) is False:
                    return saved["result"]
                try:
                    validate(saved["result"])
                    return saved["result"]
                except ValueError:
                    path.rename(path.with_suffix(".invalid.json"))
            elif saved.get("ok"):
                path.rename(path.with_suffix(".stale.json"))
        path.parent.mkdir(parents=True, exist_ok=True)
        last = None
        attempt = 0
        throttled = 0
        while attempt < retries:
            attempt += 1
            if (self.folder.parent / "STOP").exists():
                raise CallFailed("STOP marker present")
            start = time.monotonic()
            try:
                GATE.acquire(len(json.dumps(body["messages"])) // 3)
                try:
                    result = self.transport(body)
                finally:
                    GATE.release()
                if result.get("finish_reason") != "stop":
                    raise CallFailed(f"finish_reason={result.get('finish_reason')}")
                if body.get("response_format"):
                    json.loads(result["content"])
                valid = True
                if validate is not None:
                    try:
                        validate(result)
                    except ValueError as bad:
                        if attempt < retries:
                            raise CallFailed(f"invalid reply: {bad}")
                        valid = False
                        self.log("invalid_kept", name=name, error=str(bad)[:300])
                usage = result.get("usage") or {}
                rec = {"ok": True, "valid": valid, "name": name, "attempts": attempt,
                       "at": now(), "request": body, "result": result}
                path.write_text(json.dumps(rec, ensure_ascii=False))
                self.log("call", name=name, attempt=attempt,
                         seconds=round(time.monotonic() - start, 1),
                         prompt_tokens=usage.get("prompt_tokens"),
                         completion_tokens=usage.get("completion_tokens"))
                return result
            except Exception as exc:  # noqa: BLE001 - logged and retried
                last = exc
                code = getattr(exc, "code", None)
                if code == 429 and throttled < 40:
                    # Pause every worker; a rate limit does not use up an attempt.
                    throttled += 1
                    attempt -= 1
                    GATE.throttle()
                    self.log("throttled", name=name, code=code, n=throttled,
                             pause_seconds=GATE.pause)
                    continue
                if code in (502, 503, 504) and throttled < 40:
                    throttled += 1
                    attempt -= 1
                    self.log("gateway", name=name, code=code, n=throttled)
                    time.sleep(30 + random.uniform(0, 10))
                    continue
                self.log("call_error", name=name, attempt=attempt,
                         error=f"{type(exc).__name__}: {exc}"[:500])
                if isinstance(exc, CallFailed) and "STOP" in str(exc):
                    raise
                if attempt < retries and "invalid reply" not in str(exc):
                    time.sleep(min(120, 15 * attempt * attempt))
        (self.folder / "calls" / f"{name}.error.json").write_text(json.dumps(
            {"name": name, "at": now(), "error": f"{type(last).__name__}: {last}",
             "request": body}, ensure_ascii=False))
        raise CallFailed(f"{name}: {type(last).__name__}: {last}")


def body(system, user, schema=None, name="out", max_tokens=32000):
    b = {"model": MODEL, "max_tokens": max_tokens, "reasoning_effort": "low",
         "stream": True, "stream_options": {"include_usage": True},
         "messages": [{"role": "system", "content": system},
                      {"role": "user", "content": user}]}
    if schema:
        b["response_format"] = {"type": "json_schema", "json_schema": {
            "name": name, "strict": True, "schema": schema}}
    return b


def obj(props, required=None):
    return {"type": "object", "additionalProperties": False,
            "required": required or list(props), "properties": props}


S = {"type": "string"}
I = {"type": "integer"}
COHORT = {"type": "string", "enum": ["all", "regular", "pilot"]}

EXTRACT_SCHEMA = obj({
    "claims": {"type": "array", "items": obj({
        "source": S, "local_label": S, "definition": S, "cohort": COHORT, "hours": I,
        "quote": S})},
    "reprints": {"type": "array", "items": obj({"copy": S, "original": S})},
    "rules": {"type": "array", "items": obj({
        "source": S, "outcome": S, "inputs": {"type": "array", "items": S},
        "rows": {"type": "array", "items": obj({
            "inputs": {"type": "array", "items": {"type": "boolean"}},
            "outcome": {"type": "boolean"}})}})},
})

EXTRACT_SYSTEM = """You are the extraction stage of a compression engine. Read the reports and record every deadline definition as local claims, in each report's own terms. Do not merge or compare across reports.

For each report and each measure it defines:
- Write one claim for the cohort scope stated: cohort "all" when the report says the deadline applies to every cohort including the pilot cohort, "regular" when it says it applies to the regular cohort.
- Write an additional claim with cohort "pilot" when the report gives a different pilot-cohort deadline, or says the pilot-cohort deadline is undetermined (then hours = -1).
- local_label: the report's own term, exactly as written, without quotation marks.
- definition: the operational meaning: which event, counted from which starting point. Be precise and literal.
- hours: the deadline in hours (1 day = 24 hours, one week = 168 hours).
- quote: the exact sentence from the report that states this deadline, copied verbatim.

Reprints: if a report says it is a reprint of another report, add it to reprints, and still extract its claims with the reprint as source.
Rules: if a report defines a rule whose outcome depends jointly on several conditions, record the outcome, the input conditions in order, and every row of the truth table.
Ignore logistics numbers that are not deadline definitions. Output JSON only."""

SYNTH_SCHEMA = obj({
    "bases": {"type": "array", "items": obj({
        "id": S, "key": S, "definition": S, "cohort": COHORT, "hours": I})},
    "bindings": {"type": "array", "items": obj({
        "claim": S, "base": S, "override_hours": I,
        "override_cohort": {"type": "string", "enum": ["none", "all", "regular", "pilot"]}})},
    "conflicts": {"type": "array", "items": obj({"left": S, "right": S, "cohort": S})},
})

SYNTH_SYSTEM = """You are the synthesis stage of a Tensoric compression engine. You receive local claims extracted from several reports. Each claim has an ID, its report, the report's local label, an operational definition, a cohort ("all" covers both regular and pilot) and a deadline in hours (-1 means the report says it is undetermined). Reprints of other reports are listed; a reprint is not an independent report.

1. Write a shared base. Create one base entry for each operational measure (the same event, counted from the same starting point) that claims from at least two different original reports state. Give it a precise common key in your own words, a common operational definition, and the cohort and hours that most of its claims share.
2. Bind claims to bases. A claim with exactly the base's meaning, cohort and hours binds with override_hours = -2 and override_cohort = "none". A claim about the same measure with different hours or cohort binds with overrides that restore its own values (override_hours = its hours, which may be -1; override_cohort = its cohort, or "none" if equal).
3. Never bind claims whose operational meanings differ, even if they share a label. Different events or different starting points are different measures. Claims with no partner stay unbound: leave them out of bindings.
4. Record conflicts: pairs of claims from different original reports about the same measure that state different known hours for an overlapping cohort.
Output JSON only."""

ANSWER = obj({"status": {"type": "string", "enum": ["answered", "unknown", "conflict", "missing"]},
              "value": S})


def read_schema(batch):
    """One required property per question ID, so structured decoding cannot drop a question."""
    return obj({q["id"]: ANSWER for q in batch})


def read_answers(result):
    return [{"id": k, **v} for k, v in parse(result).items()]

READ_SYSTEM = """Answer each question using ONLY the context provided. Do not guess from general knowledge.
Status:
- "answered": the context determines the answer; give it in value.
- "unknown": the relevant report explicitly says the value is undetermined.
- "conflict": reports in the collection state incompatible values, so there is no single answer.
- "missing": the context does not contain the information.
Value format: deadlines as an integer number of hours only (for example 72), yes/no questions as yes or no, counts as an integer. Use an empty string when status is not "answered".
Return one JSON object keyed by question ID. Output JSON only."""

ARTIFACT_GRAMMAR = """The context is a Tensoric v0.3-lite artifact (JSON), the compressed form of a collection of reports.
- base: shared measures written once: key, definition, cohort, hours.
- claims: each report's local claims. "source" is the report, "local" is the report's own label. "body" is either a base ID (the claim states exactly that base), [baseID, {fields}] (the base with those fields replaced), or a literal {definition, cohort, hours}.
- cohort "all" covers both the regular and the pilot cohort. hours null means the report says it is undetermined.
- Claims bound to the same base ID denote the same operational measure, whatever their local labels.
- roots: reprint -> original report. A reprint is not an independent report.
- conflicts: [claimA, claimB, cohort] pairs of claims that state incompatible values.
- factors: joint rules: ordered inputs and every row of the truth table.
- evidence: byte spans into the archive (the archive is not available here).
- A report with no claim for a label or cohort does not state it."""


def parse(result):
    return json.loads(result["content"])


def docs_block(corpus, ids):
    return "\n\n".join(f"=== Report {d} ===\n{corpus['documents'][d]}" for d in ids)


def windows(order, k):
    return [order[i:i + k] for i in range(0, len(order), k)]


# ---------------------------------------------------------------- compile

def norm(text):
    return re.sub(r"\s+", " ", text.replace("\u201c", '"').replace("\u201d", '"')
                  .replace("\u2019", "'")).strip()


def locate(doc, quote):
    """Byte span of a verbatim quote in the document, tolerating whitespace and quote marks."""
    raw = doc.encode()
    q = quote.strip().strip('"').strip()
    if not q:
        return None
    i = doc.find(q)
    if i >= 0:
        return [len(doc[:i].encode()), len(doc[:i + len(q)].encode())]
    pattern = r"\s+".join(re.escape(w) for w in norm(q).split(" "))
    pattern = pattern.replace('"', '["\u201c\u201d]')
    m = re.search(pattern, doc)
    if m:
        return [len(doc[:m.start()].encode()), len(doc[:m.end()].encode())]
    del raw
    return None


def gather_extractions(results):
    """Merge per-window extraction outputs into one claim table with stable IDs."""
    claims, reprints, rules = [], {}, []
    for w, out in results:
        for c in out.get("claims", []):
            claims.append({**c, "wid": f"w{w}"})
        for r in out.get("reprints", []):
            reprints[r["copy"]] = r["original"]
        for r in out.get("rules", []):
            rules.append(r)
    for i, c in enumerate(claims):
        c["id"] = f"c{i}"
    return claims, reprints, rules


def verify_claims(corpus, claims):
    kept, dropped = [], []
    for c in claims:
        doc = corpus["documents"].get(c["source"])
        span = locate(doc, c["quote"]) if doc else None
        if span is None:
            dropped.append(c["id"])
        else:
            kept.append({**c, "span": span})
    return kept, dropped


def root_of(reprints, source):
    return reprints.get(source, source)


def literal(c):
    return {"definition": c["definition"], "cohort": c["cohort"],
            "hours": None if c["hours"] < 0 else c["hours"]}


def serialize(claims, reprints, rules, bases, bind, conflicts):
    """bases: id -> body; bind: claim id -> (base id, edits dict)."""
    support = {b: sorted((cid for cid, (bb, e) in bind.items() if bb == b and not e),
                         key=lambda x: int(x[1:])) for b in bases}
    art = {"v": "0.3-lite", "documents": sorted({c["source"] for c in claims}),
           "roots": dict(sorted(reprints.items())), "claims": {}, "evidence": {},
           "conflicts": conflicts, "factors": {}}
    if bases:
        art["base"] = bases
        art["support"] = support
    for c in claims:
        if c["id"] in bind:
            b, edits = bind[c["id"]]
            bodyv = b if not edits else [b, edits]
        else:
            bodyv = literal(c)
        art["claims"][c["id"]] = {"source": c["source"], "local": c["local_label"], "body": bodyv}
        art["evidence"][c["id"]] = [[c["source"], *c["span"]]]
    for i, r in enumerate(rules):
        art["factors"][f"f{i}"] = {"source": r["source"], "outcome": r["outcome"],
                                   "inputs": r["inputs"],
                                   "rows": [[*row["inputs"], row["outcome"]] for row in r["rows"]]}
    return art


def compile_artifact(claims, reprints, rules, syntheses):
    """Validate proposals, repair residuals, enforce support, price bases. Return artifact, stats."""
    stats = {"claims": len(claims), "proposed_bases": 0, "unknown_refs": 0, "repairs": 0,
             "unsupported_bases": 0, "priced_out_bases": 0}
    by_id = {c["id"]: c for c in claims}
    bases, bind, conflicts = {}, {}, []
    n = 0
    for out in syntheses:
        local = {}
        for b in out.get("bases", []):
            stats["proposed_bases"] += 1
            bid = f"@{n}"
            n += 1
            local[b["id"]] = bid
            bases[bid] = {"key": b["key"], "definition": b["definition"], "cohort": b["cohort"],
                          "hours": None if b["hours"] < 0 else b["hours"]}
        for bd in out.get("bindings", []):
            cid, bid = bd["claim"], local.get(bd["base"])
            if cid not in by_id or bid is None or cid in bind:
                stats["unknown_refs"] += 1
                continue
            edits = {}
            if bd["override_hours"] != -2:
                edits["hours"] = None if bd["override_hours"] < 0 else bd["override_hours"]
            if bd["override_cohort"] != "none":
                edits["cohort"] = bd["override_cohort"]
            bind[cid] = (bid, edits)
        for cf in out.get("conflicts", []):
            if cf["left"] in by_id and cf["right"] in by_id:
                conflicts.append([cf["left"], cf["right"], cf["cohort"]])
    # Residual repair: the reconstructed claim must equal the extracted claim.
    for cid, (bid, edits) in list(bind.items()):
        c, b = by_id[cid], bases[bid]
        want = literal(c)
        fixed = dict(edits)
        for f in ("cohort", "hours"):
            eff = fixed.get(f, b[f])
            if eff != want[f]:
                fixed[f] = want[f]
            elif f in fixed and b[f] == want[f]:
                del fixed[f]
        if fixed != edits:
            stats["repairs"] += 1
        bind[cid] = (bid, fixed)
    # Support: a base needs exact, unedited claims from two distinct original roots.
    for bid in list(bases):
        sup = [cid for cid, (b, e) in bind.items() if b == bid and not e]
        roots = {root_of(reprints, by_id[cid]["source"]) for cid in sup}
        if len(roots) < 2:
            stats["unsupported_bases"] += 1
            del bases[bid]
            for cid in [cid for cid, (b, _) in bind.items() if b == bid]:
                del bind[cid]
    pre_pricing_bound = set(bind)
    # Pricing: keep a base only if the complete artifact is shorter with it.
    changed = True
    while changed:
        changed = False
        size = len(wire(serialize(claims, reprints, rules, bases, bind, conflicts)).encode())
        for bid in list(bases):
            trial_b = {k: v for k, v in bases.items() if k != bid}
            trial_bind = {k: v for k, v in bind.items() if v[0] != bid}
            t = len(wire(serialize(claims, reprints, rules, trial_b, trial_bind, conflicts)).encode())
            if t <= size:
                bases, bind, size, changed = trial_b, trial_bind, t, True
                stats["priced_out_bases"] += 1
    art = serialize(claims, reprints, rules, bases, bind, conflicts)
    # Reconstruction check against the extracted claims.
    for c in claims:
        bodyv = art["claims"][c["id"]]["body"]
        if isinstance(bodyv, str):
            eff = dict(art["base"][bodyv])
        elif isinstance(bodyv, list):
            eff = {**art["base"][bodyv[0]], **bodyv[1]}
        else:
            eff = bodyv
        if (eff["cohort"], eff["hours"]) != (literal(c)["cohort"], literal(c)["hours"]):
            raise AssertionError(f"reconstruction failed for {c['id']}")
    stats["bases"] = len(bases)
    stats["bound"] = len(bind)
    stats["bound_before_pricing"] = len(pre_pricing_bound)
    stats["bytes"] = len(wire(art).encode())
    return art, stats, pre_pricing_bound


# ---------------------------------------------------------------- ground-truth checks

def truth_index(corpus):
    idx = {}
    for c in corpus["truth"]["concepts"]:
        for s in c["sources"]:
            idx[(s["doc"], norm(s["label"]).lower())] = c["id"]
    return idx


def truth_checks(corpus, claims, art, bound_before):
    idx = truth_index(corpus)
    concepts = {c["id"]: c for c in corpus["truth"]["concepts"]}
    cmap = {c["id"]: idx.get((c["source"], norm(c["local_label"]).strip('"').lower()))
            for c in claims}
    false_merges, merge_detail = 0, []
    for bid in art.get("base", {}):
        members = [cid for cid, v in art["claims"].items()
                   if (v["body"] == bid or (isinstance(v["body"], list) and v["body"][0] == bid))]
        ids = {cmap[m] for m in members if cmap.get(m) is not None}
        if len(ids) > 1:
            false_merges += 1
            merge_detail.append({"base": bid, "concepts": sorted(ids)})
    multi = {cid for cid, c in concepts.items()
             if len({s.get("copy_of", s["doc"]) for s in c["sources"]}) >= 2}
    eligible = [c["id"] for c in claims if cmap.get(c["id"]) in multi]
    bound_now = {cid for cid, v in art["claims"].items() if not isinstance(v["body"], dict)}
    # Extraction recall against the planted mentions.
    expected = []
    for c in corpus["truth"]["concepts"]:
        for s in c["sources"]:
            kind, val = s["pilot"]
            expected.append((s["doc"], c["id"], "all" if kind == "same" else "regular",
                             c["regular"]))
            if kind == "value":
                expected.append((s["doc"], c["id"], "pilot", val))
            elif kind == "unknown":
                expected.append((s["doc"], c["id"], "pilot", -1))
    got = {(c["source"], cmap.get(c["id"]), c["cohort"], c["hours"]) for c in claims}
    hit = sum(1 for e in expected if e in got)
    return {"false_merges": false_merges, "false_merge_detail": merge_detail,
            "unmapped_claims": sum(1 for v in cmap.values() if v is None),
            "redundant_share": round(len([e for e in eligible if e in bound_now]) /
                                     len(eligible), 4) if eligible else None,
            "redundant_share_before_pricing": round(
                len([e for e in eligible if e in bound_before]) / len(eligible), 4)
            if eligible else None,
            "extraction_recall": round(hit / len(expected), 4),
            "extraction_expected": len(expected), "extraction_hit": hit}


# ---------------------------------------------------------------- baselines

def bm25_contexts(corpus, batches, budget_chars):
    paras = []
    for d in corpus["order"]:
        for p in corpus["documents"][d].split("\n\n"):
            if len(p) <= 600:
                paras.append((d, p))
                continue
            chunk = ""
            for sentence in re.split(r"(?<=\.) ", p):
                chunk = (chunk + " " + sentence).strip()
                if len(chunk) >= 300:
                    paras.append((d, chunk))
                    chunk = ""
            if chunk:
                paras.append((d, chunk))
    tok = lambda t: re.findall(r"[a-z0-9]+", t.lower())  # noqa: E731
    docs = [tok(d + " " + p) for d, p in paras]
    avg = sum(map(len, docs)) / len(docs)
    df = {}
    for d in docs:
        for w in set(d):
            df[w] = df.get(w, 0) + 1
    N = len(docs)

    def score(q, d):
        tf = {}
        for w in d:
            tf[w] = tf.get(w, 0) + 1
        s = 0.0
        for w in set(q):
            if w in tf:
                idf = math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * tf[w] * 2.5 / (tf[w] + 1.5 * (0.25 + 0.75 * len(d) / avg))
        return s

    out = []
    for batch in batches:
        per_q = budget_chars // max(1, len(batch))
        chosen = []
        for q in batch:
            qt = tok(q["text"])
            ranked = sorted(range(N), key=lambda i: -score(qt, docs[i]))
            used = 0
            for i in ranked:
                if used >= per_q:
                    break
                if i in chosen:
                    continue
                chosen.append(i)
                used += len(paras[i][1])
        chosen.sort()
        out.append("\n\n".join(f"[Report {paras[i][0]}] {paras[i][1]}" for i in chosen))
    return out


def raw_prefix(corpus, budget_chars):
    text = docs_block(corpus, corpus["order"])
    return text[:budget_chars]


# ---------------------------------------------------------------- scoring

def norm_value(v):
    v = (v or "").strip().lower().rstrip(".")
    m = re.search(r"-?\d+", v)
    if m and not v.startswith(("yes", "no")):
        return m.group(0)
    if v.startswith("yes"):
        return "yes"
    if v.startswith("no"):
        return "no"
    return v


def score_answers(questions, answers):
    got = {a["id"]: a for a in answers}
    rows = []
    for q in questions:
        a = got.get(q["id"])
        ok = False
        if a:
            if a["status"] == q["status"]:
                ok = q["status"] != "answered" or norm_value(a["value"]) == norm_value(q["value"])
        rows.append({"id": q["id"], "ok": ok, "class": q["class"], "cross": q["cross"],
                     "place": q["place"], "exception": bool(q.get("exception")),
                     "trap": q.get("trap"), "lineage": bool(q.get("lineage")),
                     "expected": [q["status"], q["value"]],
                     "got": [a["status"], a["value"]] if a else None})
    return rows


# ---------------------------------------------------------------- one seed

def run_seed(seed, root, call, workers=8, log=print):
    folder = Path(root) / f"seed-{seed:03d}"
    folder.mkdir(parents=True, exist_ok=True)
    corpus = planted.generate(seed)
    (folder / "corpus.json").write_text(json.dumps(corpus, ensure_ascii=False))
    order = corpus["order"]
    pool = ThreadPoolExecutor(workers)

    def stage(label):
        log("stage", seed=seed, stage=label)

    # Stage 1: extraction at each width.
    stage("extract")
    jobs = {}
    for k in (NARROW, MID, len(order)):
        for w, ids in enumerate(windows(order, k)):
            name = f"extract-k{k}-w{w:02d}"
            jobs[(k, w)] = pool.submit(call, name, body(
                EXTRACT_SYSTEM, docs_block(corpus, ids), EXTRACT_SCHEMA, "extraction"))
    ext = {}
    for (k, w), fut in jobs.items():
        ext.setdefault(k, []).append((w, parse(fut.result())))
    built = {}
    for k in ext:
        claims, reprints, rules = gather_extractions(sorted(ext[k]))
        claims, dropped = verify_claims(corpus, claims)
        built[k] = {"claims": claims, "reprints": reprints, "rules": rules, "dropped": dropped}

    # Stage 5: synthesis. T2/T8/T40 synthesize within their own windows; X1 synthesizes the
    # narrow extraction in one full-width pass.
    stage("synthesize")
    plans = {"T2": (NARROW, NARROW), "T8": (MID, MID), "T40": (len(order), len(order)),
             "X1": (NARROW, len(order))}
    sjobs = {}
    for arm, (ke, ks) in plans.items():
        b = built[ke]
        for w, ids in enumerate(windows(order, ks)):
            sub = [c for c in b["claims"] if c["source"] in ids]
            if len(sub) < 2:
                continue
            payload = {"reprints": {c: o for c, o in b["reprints"].items() if c in ids},
                       "claims": [{k2: c[k2] for k2 in ("id", "source", "local_label",
                                                         "definition", "cohort", "hours")}
                                  for c in sub]}
            name = f"synth-{arm}-k{ks}-w{w:02d}"
            sjobs.setdefault(arm, []).append(pool.submit(call, name, body(
                SYNTH_SYSTEM, wire(payload), SYNTH_SCHEMA, "synthesis")))
    artifacts, build_stats = {}, {}
    for arm, (ke, ks) in plans.items():
        b = built[ke]
        outs = [parse(f.result()) for f in sjobs.get(arm, [])]
        art, st, before = compile_artifact(b["claims"], b["reprints"], b["rules"], outs)
        st.update(truth_checks(corpus, b["claims"], art, before))
        st["dropped_quotes"] = len(b["dropped"])
        artifacts[arm], build_stats[arm] = art, st
    b = built[len(order)]
    art, st, before = compile_artifact(b["claims"], b["reprints"], b["rules"], [])
    st.update(truth_checks(corpus, b["claims"], art, before))
    st["dropped_quotes"] = len(b["dropped"])
    artifacts["NB"], build_stats["NB"] = art, st

    # Matched reader size: the full-width Tensoric artifact's characters.
    budget = len(wire(artifacts["T40"]))
    questions = corpus["questions"]
    batches = [questions[i:i + BATCH] for i in range(0, len(questions), BATCH)]
    stage("summary")
    words = max(150, budget // 6)
    summ = call("summary-full", body(
        "You compress document collections for later question answering.",
        f"Write a summary of the following collection for a reader who will later answer "
        f"questions nobody knows in advance, using only your summary. Keep every distinction "
        f"that could change an answer. Use at most {words} words.\n\n"
        + docs_block(corpus, order), max_tokens=32000))
    contexts = {}
    for arm in ("T2", "T8", "T40", "X1", "NB"):
        contexts[arm] = [ARTIFACT_GRAMMAR + "\n\nArtifact:\n" + wire(artifacts[arm])] * len(batches)
    contexts["SUM"] = ["The context is a summary of a collection of reports.\n\n"
                       + summ["content"]] * len(batches)
    contexts["BM25"] = ["The context is passages retrieved from a collection of reports.\n\n" + c
                        for c in bm25_contexts(corpus, batches, budget)]
    contexts["RAW"] = ["The context is the beginning of a collection of reports, cut off at a "
                       "size limit.\n\n" + raw_prefix(corpus, budget)] * len(batches)
    for arm, art in artifacts.items():
        (folder / f"artifact-{arm}.json").write_text(wire(art))

    stage("read")

    def answers_ok(batch):
        ids = {q["id"] for q in batch}

        def check(result):
            got = read_answers(result)
            seen = [a["id"] for a in got]
            if sorted(seen) != sorted(ids):
                raise ValueError(f"answered {len(seen)} ids for {len(ids)} questions")
            for a in got:
                if a["status"] == "answered" and not re.search(r"[A-Za-z0-9]", a["value"] or ""):
                    raise ValueError(f"empty value for {a['id']}")
        return check

    rjobs = {}
    for arm in ARMS:
        for i, batch in enumerate(batches):
            qtext = "\n".join(f"{q['id']}: {q['text']}" for q in batch)
            rjobs[(arm, i)] = pool.submit(call, f"read-{arm}-b{i}", body(
                READ_SYSTEM, contexts[arm][i] + "\n\nQuestions:\n" + qtext, read_schema(batch),
                "answers", max_tokens=16000), validate=answers_ok(batch))
    results = {}
    for arm in ARMS:
        answers, prompt_tokens, chars = [], 0, 0
        for i, batch in enumerate(batches):
            r = rjobs[(arm, i)].result()
            answers += read_answers(r)
            prompt_tokens += (r.get("usage") or {}).get("prompt_tokens") or 0
            chars += len(contexts[arm][i])
        rows = score_answers(questions, answers)
        results[arm] = {"rows": rows, "reader_prompt_tokens": prompt_tokens,
                        "context_chars": chars, "build": build_stats.get(arm)}
    pool.shutdown()
    usage = cost_of(folder)
    out = {"seed": seed, "budget_chars": budget, "arms": results, "usage": usage, "at": now()}
    (folder / "result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    log("seed_done", seed=seed, usd=usage["usd"],
        acc={a: round(sum(r["ok"] for r in v["rows"]) / len(v["rows"]), 3)
             for a, v in results.items()})
    return out


def cost_of(folder):
    pin = pout = n = 0
    for p in (Path(folder) / "calls").glob("*.json"):
        if p.name.endswith(".error.json"):
            continue
        u = (json.loads(p.read_text()).get("result") or {}).get("usage") or {}
        pin += u.get("prompt_tokens") or 0
        pout += u.get("completion_tokens") or 0
        n += 1
    return {"calls": n, "prompt_tokens": pin, "completion_tokens": pout,
            "usd": round(pin * USD_IN + pout * USD_OUT, 4)}


# ---------------------------------------------------------------- campaign

def parse_seeds(text):
    seeds = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            seeds += range(int(a), int(b) + 1)
        else:
            seeds.append(int(part))
    return seeds


def campaign(args):
    root = Path(args.campaign).resolve()
    root.mkdir(parents=True, exist_ok=True)
    import fcntl
    lock = (root / "lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another process is already running this campaign", file=sys.stderr)
        return
    logf = (root / "log.jsonl").open("a")
    status = {"pid": os.getpid(), "started": now(), "mode": "live" if args.live else "dry",
              "seeds": args.seeds, "done": [], "failed": {}, "current": None}

    def log(event, **kw):
        rec = {"at": now(), "event": event, **kw}
        with _lock:
            logf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            logf.flush()
            if event == "stage":
                status["current"] = {"seed": kw["seed"], "stage": kw["stage"], "at": rec["at"]}
                save_status()
        if not args.quiet:
            print(json.dumps(rec, ensure_ascii=False), flush=True)

    def save_status():
        tmp = root / "status.json.tmp"
        tmp.write_text(json.dumps(status, indent=1))
        tmp.replace(root / "status.json")

    global GATE
    limits = root.parent / "limits.json"
    if not limits.exists():
        limits.write_text(json.dumps(DEFAULT_LIMITS, indent=1))
    GATE = Gate(limits, log=log) if args.live else Gate(fixed=args.workers)
    if args.live:
        transport = live_transport
    else:
        from slice_fake import FakeSavant
        transport = FakeSavant()
    save_status()
    for seed in parse_seeds(args.seeds):
        if (root / "STOP").exists():
            log("stopped", reason="STOP marker")
            break
        if (root / f"seed-{seed:03d}" / "result.json").exists():
            status["done"].append(seed)
            continue
        seed_folder = root / f"seed-{seed:03d}"
        call = Caller(seed_folder, transport, log)
        try:
            run_seed(seed, root, call, workers=args.workers, log=log)
            status["done"].append(seed)
            status["failed"].pop(str(seed), None)
        except Exception as exc:  # noqa: BLE001 - a failed seed must not stop the night
            status["failed"][str(seed)] = f"{type(exc).__name__}: {exc}"[:500]
            log("seed_failed", seed=seed, error=f"{type(exc).__name__}: {exc}"[:500],
                trace=traceback.format_exc()[-2000:])
        status["usd"] = sum(cost_of(p)["usd"] for p in root.glob("seed-*"))
        save_status()
    status["current"] = None
    status["finished"] = now()
    save_status()
    log("campaign_done", done=len(status["done"]), failed=len(status["failed"]))


def show_status(args):
    root = Path(args.campaign)
    print((root / "status.json").read_text())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--campaign", required=True)
    r.add_argument("--seeds", default="1-2")
    r.add_argument("--workers", type=int, default=8,
                   help="thread pool size; live concurrency is set by the adaptive Gate")
    r.add_argument("--quiet", action="store_true")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--live", action="store_true", help="send metered Savant calls")
    g.add_argument("--dry", action="store_true", help="use the offline fake Savant")
    s = sub.add_parser("status")
    s.add_argument("--campaign", required=True)
    args = p.parse_args(argv)
    if args.cmd == "run":
        campaign(args)
    else:
        show_status(args)


if __name__ == "__main__":
    main()
