"""Live prose-pilot builders: wide versus 70K packets, Tensoric versus conventional.

Every request is one isolated, tool-disabled OpenCode session through the metered
campaign. Runs are sequential, never retried for accuracy, and an uncertain dispatch
is never resent. Free-text answers are wrapped in a small JSON envelope because the
campaign parses one JSON object per reply.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import threading

from competition.semantic import prose_packets as pp
from competition.semantic import prose_prompts as pr
from supervisor.experiment.opencode_live import Campaign, Invalid, MODEL, now, save
from supervisor.contracts import digest
from supervisor.provider import tiktoken_counter

BASE = Path(__file__).resolve().parents[2]
DEFAULT_ROOT = BASE / "runs/prose-pilot-live-20261217"
WIDE_CAP = 3_200_000
WIDE_OUTPUT = 24_576
FINAL_OUTPUT = 24_576


def envelope(kind):
    return ('Return JSON only: {"' + kind + '": "<your complete answer>"}. '
            "Do not add other keys or markdown.")


def source_text(corpus):
    return (corpus / "papers.txt").read_text()


def packet_texts(corpus, cap):
    folder = corpus / f"narrow-{cap//1000}k"
    report = json.loads((folder / "plan.json").read_bytes())
    return [(row["file"], (folder / row["file"]).read_text()) for row in report["packets"]]


def carry(notes, text, limit):
    keep, used = [], 0
    for note in reversed(notes):
        size = text(note)
        if used + size > limit:
            break
        keep.append(note)
        used += size
    return "\n\n".join(reversed(keep))


def parts(cap):
    rows = pr.prompts()
    split = pr.SETTINGS["notes_split"]["pilot" if cap == pp.PILOT_CAP else "large"]
    return rows, split


def build_prompt(common, specific, stage, source, kind, previous=""):
    return (common + "\n\n" + specific + "\n\n" + stage
            + "\n\nPrevious notes:\n" + (previous or "(none)")
            + "\n\nSource:\n" + source + "\n\n" + envelope(kind))


def run(root, corpus, cap, methods, live):
    text = tiktoken_counter()
    root = Path(root)
    rows, split = parts(cap)
    packets = packet_texts(corpus, cap)
    plan = {"model": MODEL, "task": "blind prose pilot builders", "stop_at_utc": None,
            "corpus_sha256": digest(source_text(corpus)),
            "cap": cap, "wide_cap": WIDE_CAP,
            "prompts": {name: digest(row) for name, row in rows.items()},
            "methods": list(methods), "notes_split": split}
    campaign = Campaign(root, plan, live=live)
    thread = threading.Thread(target=campaign.pulse, daemon=True)
    thread.start()
    saved, failures = {}, {}
    try:
        for method in methods:
            specific = rows["tensoric" if method == "tensoric" else "conventional"]
            wide_prompt = build_prompt(rows["common"], specific, "", source_text(corpus),
                                       "account")
            try:
                reply = campaign.call(method + "-wide", wide_prompt, WIDE_CAP, WIDE_OUTPUT)
                account = reply.get("account")
                if isinstance(account, str) and account.strip():
                    saved[method + "-wide"] = account
                    save(root / "artifacts" / (method + "-wide.json"),
                         {"method": method, "job": "wide", "value": account,
                          "tokens": text(account), "at": now()})
                else:
                    failures[method + "-wide"] = "missing account"
            except Invalid as exc:
                failures[method + "-wide"] = str(exc)
            notes = []
            for index, (name, block) in enumerate(packets):
                key = f"{method}-narrow-{index+1:02d}"
                prompt = build_prompt(rows["common"], specific, rows["notes"],
                                      f"packet {name}\n" + block, "notes",
                                      carry(notes, text, pr.SETTINGS["carry_max"]))
                try:
                    reply = campaign.call(key, prompt, cap, split[index])
                except Invalid as exc:
                    failures[key] = str(exc)
                    continue
                note = reply.get("notes")
                if not isinstance(note, str) or not note.strip():
                    failures[key] = "missing notes"
                    continue
                notes.append(note)
                saved[key] = note
                save(root / "artifacts" / (key + ".json"),
                     {"method": method, "job": "narrow", "value": note,
                      "tokens": text(note), "at": now()})
            key = method + "-final"
            final_prompt = (rows["final"] + "\n\nNotes:\n" + "\n\n".join(notes)
                            + "\n\n" + envelope("account"))
            try:
                reply = campaign.call(key, final_prompt, cap, FINAL_OUTPUT)
                account = reply.get("account")
                if not isinstance(account, str) or not account.strip():
                    failures[key] = "missing account"
                else:
                    saved[key] = account
                    over = text(account) > pr.SETTINGS["artifact_cap"]
                    save(root / "artifacts" / (key + ".json"),
                         {"method": method, "job": "final", "value": account,
                          "tokens": text(account), "over_artifact_cap": over, "at": now()})
                    if over:
                        failures[key] = "artifact over 16K cap"
            except Invalid as exc:
                failures[key] = str(exc)
    finally:
        campaign.finished.set()
        thread.join()
        campaign.lock.close()
    summary = {"at": now(), "root": str(root), "methods": list(methods),
               "saved": sorted(saved), "failures": failures,
               "narrow_packets": len(packets), "packet_cap": cap, "wide_cap": WIDE_CAP,
               "notes_split": split}
    save(root / "summary.json", summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--corpus", type=Path, default=pp.PILOT)
    parser.add_argument("--cap", type=int, default=pp.PILOT_CAP)
    parser.add_argument("--methods", nargs="+", default=["tensoric", "conventional"],
                        choices=["tensoric", "conventional"])
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args(argv)
    summary = run(args.root, args.corpus, args.cap, args.methods, live=not args.replay)
    print(json.dumps(summary, indent=2))
    return 0 if not summary["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
