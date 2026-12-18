"""Small public development case. No source material or API key is required offline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from random import Random
import re
import sys
import time
from urllib import error, request

MODEL = "subq-savant-1.4"
URL = "https://api.subq.ai/v1/chat/completions"
FIELDS = ("study", "event", "hours", "inclusive", "register", "manual", "revision")
CODE = re.compile(r"\b[SMR][0-9A-F]{8}\b")


def layout(seed=43, extra=24):
    """Known answers live outside the article collection. Eight named studies are targets."""
    rng = Random(seed)
    used = set()

    def identifier(letter):
        while True:
            token = f"{letter}{rng.getrandbits(32):08X}"
            if token not in used:
                used.add(token)
                return token

    # Final measurement instructions. Some terms coincide while their meanings differ.
    rows = [
        ("commitment", "return", 24, True),
        ("resumption", "return", 168, True),
        ("commitment", "goal", 24, True),
        ("continuity", "goal", 24, True),
        ("persistence", "return", 24, False),
        ("follow-through", "return", 24, True),
        ("continuity", "goal", 72, False),
        ("resumption", "return", 72, False),
    ]
    limits = (6, 12, 24, 48, 72, 96, 168)
    sources, gold, targets = {}, [], {}
    for i in range(len(rows) + extra):
        if i < len(rows):
            label, event, hours, inclusive = rows[i]
        else:
            label = rng.choice(rows)[0]
            event = rng.choice(("return", "goal"))
            hours, inclusive = rng.choice(limits), bool(rng.getrandbits(1))
        study = identifier("S")
        register, manual, revision = (identifier(s) for s in "RMR")
        action = ("resumes the interrupted task" if event == "return"
                  else "reaffirms the original goal")
        when = "no later than" if inclusive else "strictly before"
        outdated = rng.choice([n for n in limits if n != hours])
        sources[register] = f'Study {study} calls its measure "{label}". Use manual {manual}.'
        sources[manual] = (f"Measure whether the participant {action} after a setback. "
                           f"The original window ended at hour {outdated}. Apply bulletin {revision}.")
        sources[revision] = (f"Replace the deadline. The event must occur {when} hour "
                             f"{hours} from the setback. All other terms remain unchanged.")
        if i < len(rows):
            targets[study] = label
            gold.append(dict(zip(FIELDS, (study, event, hours, inclusive, register, manual, revision))))
    keys = list(sources)
    rng.shuffle(keys)
    return targets, {key: sources[key] for key in keys}, gold


def linked(targets, sources):
    """Baseline follows literal identifiers from each study through to its bulletin."""
    keep = {key for key, text in sources.items() if set(CODE.findall(text)) & targets.keys()}
    todo = list(keep)
    while todo:
        for ref in CODE.findall(sources[todo.pop()]):
            if ref in sources and ref not in keep:
                keep.add(ref)
                todo.append(ref)
    return {key: value for key, value in sources.items() if key in keep}


def payload(targets, sources):
    properties = {k: {"type": "string"} for k in FIELDS}
    properties.update(event={"type": "string", "enum": ["goal", "return"]},
                      hours={"type": "integer"}, inclusive={"type": "boolean"})
    schema = {"type": "object", "additionalProperties": False, "required": ["claims"],
              "properties": {"claims": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False,
                  "required": list(FIELDS), "properties": properties}}}}
    prompt = (
        "Compress the protocols for the target studies before any episodes are revealed. "
        "Return one claim per target. Use study IDs. Follow the register to its manual and "
        "the manual to the revision. Cite all three record IDs. Apply the revised deadline "
        "in hours. Inclusive is true when the exact boundary qualifies. Event is return "
        "for resuming the interrupted task or goal for reaffirming the original goal. "
        "Ignore labels when they disagree with operational definitions.\nTargets "
        + json.dumps(targets) + "\nRecords\n"
        + "\n".join(f"[{k}] {v}" for k, v in sources.items()))
    return {"model": MODEL, "max_tokens": 4096, "reasoning_effort": "low",
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "protocols", "strict": True, "schema": schema}}}


def compress(claims):
    """Store each common predicate once while retaining local names and proof IDs."""
    rules, studies = [], {}
    for row in claims:
        rule = [row[k] for k in ("event", "hours", "inclusive")]
        if rule not in rules:
            rules.append(rule)
        studies[row["study"]] = [rules.index(rule), row["register"], row["manual"], row["revision"]]
    return {"rules": rules, "studies": studies}


def unpack(context):
    return [dict(zip(FIELDS, (study, *context["rules"][idx], *refs)))
            for study, (idx, *refs) in context["studies"].items()]


def score(claims, gold):
    """Use only the frozen claims for predictions. No runtime source lookups."""
    if not isinstance(claims, list):
        raise ValueError("invalid claims")
    expected = {r["study"] for r in gold}
    seen = set()
    for c in claims:
        if (not isinstance(c, dict) or set(c) != set(FIELDS)
                or any(type(c[k]) is not str for k in FIELDS if k not in ("hours", "inclusive"))
                or c["study"] not in expected or c["study"] in seen
                or type(c["hours"]) is not int or type(c["inclusive"]) is not bool
                or c["event"] not in ("return", "goal")):
            raise ValueError("invalid or duplicate claim")
        seen.add(c["study"])
    context = compress(claims)
    predictions = {c["study"]: c for c in unpack(context)}
    exact, passed, errors = 0, 0, []
    for truth in gold:
        candidate = predictions.get(truth["study"])
        if candidate == truth:
            exact += 1
        else:
            errors.append(truth["study"])
        if not candidate or any(candidate[k] != truth[k] for k in FIELDS[-3:]):
            continue
        for delta in (-1, 0, 1):
            # Only the target event occurs. The other event is absent.
            hour = truth["hours"] + delta
            expected_value = delta < 0 or (delta == 0 and truth["inclusive"])
            predicted = (candidate["event"] == truth["event"] and
                         (hour < candidate["hours"] or
                          (hour == candidate["hours"] and candidate["inclusive"])))
            passed += predicted == expected_value
    return {"exact_with_sources": exact, "studies": len(gold), "misses": errors,
            "correct_episodes_with_sources": passed, "episodes": len(gold)*3, "context": context}


def digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def key():
    value = os.getenv("SUBQ_API_KEY") or os.getenv("SAVANT_API_KEY")
    path = Path.home()/".config/subq/key"
    if not value and path.is_file():
        value = path.read_text()
    if not value or not value.strip():
        raise ValueError("SubQ credential is missing")
    return value.strip()


def stream_result(response, requested_model, progress):
    content = []
    model, usage, finish = requested_model, None, None
    first_chunk = True
    reasoning_started = False
    for line in response:
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            if finish is None:
                raise ValueError("Savant stream ended without a finish reason")
            return {"content": "".join(content), "finish_reason": finish,
                    "usage": usage, "model": model}
        chunk = json.loads(data)
        if first_chunk and progress is not None:
            progress("Received first data from Savant.")
        first_chunk = False
        model = chunk.get("model") or model
        usage = chunk.get("usage") or usage
        for choice in chunk.get("choices") or ():
            delta = choice.get("delta") or {}
            if not reasoning_started and (delta.get("reasoning") or delta.get("reasoning_content")):
                reasoning_started = True
                if progress is not None:
                    progress("Savant started reasoning.")
            if text := delta.get("content"):
                if not content and progress is not None:
                    progress("Savant started returning answer text.")
                content.append(text)
            if finish is None and choice.get("finish_reason") and progress is not None:
                progress("Received finish reason. Waiting for the stream to close.")
            finish = choice.get("finish_reason") or finish
    raise ValueError("Savant connection closed before the stream completed")


def complete(body, timeout=600, progress=None):
    """Send a Savant request and preserve its completion metadata."""
    headers = {"Authorization": "Bearer " + key(), "Content-Type": "application/json"}
    if body.get("stream"):
        headers["Accept"] = "text/event-stream"
    req = request.Request(URL, data=json.dumps(body).encode(), headers=headers)
    start = time.monotonic()
    with request.urlopen(req, timeout=timeout) as response:
        if progress is not None:
            progress("Received HTTP response headers.")
        if body.get("stream"):
            result = stream_result(response, body["model"], progress)
            return {**result, "seconds": round(time.monotonic() - start, 3)}
        result = json.load(response)
    choice = result["choices"][0]
    return {"content": choice["message"].get("content"), "finish_reason": choice["finish_reason"],
            "usage": result.get("usage"), "model": result["model"],
            "seconds": round(time.monotonic() - start, 3)}


def call(body):
    result = complete(body)
    if result.pop("finish_reason") != "stop":
        raise ValueError("incomplete generation")
    return {"claims": json.loads(result.pop("content"))["claims"], **result}


def run(args):
    targets, sources, gold = layout(args.seed, args.extra)
    for name, view in (("linked", linked(targets, sources)), ("whole", sources)):
        body = payload(targets, view)
        fingerprint = digest(body)
        path = args.dir / (name + "-" + fingerprint + ".json")
        if args.replay or (args.live and path.exists()):
            record = json.loads(path.read_text())
            if record["request_hash"] != fingerprint or record["arm"] != name:
                raise ValueError("record does not match request")
            mode = "replay"
        elif args.live:
            record = call(body)
            record.update(request_hash=fingerprint, arm=name)
            args.dir.mkdir(parents=True, exist_ok=True)
            with path.open("x") as f:
                json.dump(record, f, indent=2)
            mode = "live"
        else:
            mode = "gold self-test"
            record = {"claims": gold}
        scored = score(record["claims"], gold)
        print(json.dumps({"mode": mode, "arm": name, "records": len(view),
                          "request_sha256": fingerprint, "usage": record.get("usage"),
                          "prompt_characters": len(body["messages"][0]["content"]),
                          **scored}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="send two synthetic Savant requests")
    mode.add_argument("--replay", action="store_true")
    parser.add_argument("--seed", type=int, default=43)
    parser.add_argument("--extra", type=int, default=24, help="background studies")
    parser.add_argument("--dir", type=Path, default=Path("runs/pilot"))
    args = parser.parse_args()
    if not 0 <= args.extra <= 10000:
        parser.error("--extra must be between 0 and 10000")
    try:
        run(args)
    except error.HTTPError as e:
        sys.exit(f"SubQ HTTP {e.code}")
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        sys.exit(f"Pilot stopped ({type(e).__name__}): {e}")
