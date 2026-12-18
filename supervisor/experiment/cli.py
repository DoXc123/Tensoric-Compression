"""Operator CLI for the experiment loop.

The command names follow ``competition/AUTOMATION.md`` section 10. Live
commands are deliberately absent: everything here replays or simulates, and
``replay`` refuses to run without ``--offline``.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .calibration import Calibration
from .manifest import load_manifest
from .runner import Experiment, RunInterrupted

DEFAULT_ROOT = "runs/experiment"


def _calibration_root(root, run_id):
    return Path(root) / run_id / "calibration.json"


def _open_run(root, run_id):
    """Open a calibration run when its marker exists, else a pilot run."""
    if _calibration_root(root, run_id).exists():
        return Calibration.load(root, run_id)
    return Experiment.load(root, run_id)


def _estimate_counter():
    from ..provider import approximate_counter, tiktoken_counter
    try:
        return tiktoken_counter()
    except ImportError:
        return approximate_counter


def _live_counter():
    from ..provider import tiktoken_counter
    try:
        counter = tiktoken_counter()
    except ImportError as exc:
        raise SystemExit(
            "live counting needs tiktoken; create the pinned environment from "
            "competition/PROVIDER-OVERNIGHT.md and warm its cache") from exc
    return counter


def _summary(report):
    metrics = report.get("metrics", {})
    return {
        "run_id": report.get("run_id"),
        "rubric": report.get("rubric"),
        "primary_paired_detection": metrics.get("primary_paired_detection"),
        "verified_repair": metrics.get("verified_repair"),
        "clean_regression": metrics.get("clean_regression"),
        "context": report.get("context"),
        "width_pairs": [
            {"codec": row.get("codec"), "from": row.get("width_a"),
             "to": row.get("width_b"), "point": row.get("point"),
             "interval": row.get("interval"), "pairs": row.get("pairs")}
            for row in report.get("width_pairs", [])
        ],
        "compression_groups": sorted(
            report.get("compression_before_synthesis", {}).get("groups", {})),
    }


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m supervisor.experiment",
        description="Offline supervisor experiment controller.")
    parser.add_argument("--root", default=DEFAULT_ROOT,
                        help="private run directory (default: runs/experiment)")
    commands = parser.add_subparsers(dest="command", required=True)

    plan = commands.add_parser("plan", help="freeze a manifest and create the job graph")
    plan.add_argument("--config", required=True)
    plan.add_argument("--context-sweep", action="store_true",
                      help="also schedule the L4 context matrix")

    estimate = commands.add_parser(
        "estimate",
        help="freeze and price the overnight provider calibration offline")
    estimate.add_argument("--run", help="expected run ID (derived from the fixture)")

    live = commands.add_parser(
        "live", help="run the approved overnight calibration queue")
    live.add_argument("--run", required=True)
    live.add_argument("--approve", required=True,
                      help="the frozen plan digest being approved")
    mode = live.add_mutually_exclusive_group(required=True)
    mode.add_argument("--canary", action="store_true",
                      help="run the first intact extraction, then pause")
    mode.add_argument("--continue", dest="continue_", action="store_true",
                      help="continue the same run, digest and budget")

    dry = commands.add_parser("dry-run", help="execute the offline mock pipeline")
    dry.add_argument("--run", required=True)
    dry.add_argument("--stop-after-jobs", type=int)
    dry.add_argument("--crash-after-calls", type=int)

    resume = commands.add_parser("resume", help="resume an interrupted or paused run")
    resume.add_argument("--run", required=True)
    resume.add_argument("--stop-after-jobs", type=int)
    resume.add_argument("--crash-after-calls", type=int)

    for name in ("status", "pause", "stop"):
        command = commands.add_parser(name)
        command.add_argument("--run", required=True)

    replay = commands.add_parser("replay", help="verify a run from saved files only")
    replay.add_argument("--run", required=True)
    replay.add_argument("--offline", action="store_true",
                        help="required: this build has no live replay")

    score = commands.add_parser("score", help="score frozen outputs blindly")
    score.add_argument("--run", required=True)

    export = commands.add_parser("export", help="write a sanitized demo export")
    export.add_argument("--run", required=True)
    export.add_argument("--redacted", action="store_true", default=True,
                        help="omit private labels and scores (default)")
    export.add_argument("--internal", dest="redacted", action="store_false",
                        help="include evaluator-only fields")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "plan":
        manifest = load_manifest(args.config)
        with Experiment(args.root, manifest) as experiment:
            run_id = experiment.plan(context_sweep=args.context_sweep)
            print(json.dumps({"run_id": run_id,
                              "context_sweep": bool(args.context_sweep)}, indent=2))
        return 0
    if args.command == "estimate":
        summary = Calibration.estimate(args.root, counter=_estimate_counter())
        if args.run and args.run != summary["run_id"]:
            raise SystemExit(f"the public fixture freezes as {summary['run_id']}")
        print(json.dumps(summary, indent=2))
        return 0
    if args.command == "live":
        from ..provider import savant_transport
        calibration = Calibration.load(args.root, args.run,
                                       counter=_live_counter(),
                                       transport=savant_transport)
        try:
            try:
                result = calibration.execute(
                    approve=args.approve, canary=args.canary,
                    continue_=args.continue_, live=True)
            except Exception as exc:  # noqa: BLE001 - operator-facing refusal
                print(json.dumps({"error": f"{type(exc).__name__}: {exc}",
                                  "status": calibration.status()}, indent=2))
                return 3
            print(json.dumps(result, indent=2))
            return 0
        finally:
            calibration.close()

    run = _open_run(args.root, args.run)
    with run as experiment:
        if isinstance(experiment, Calibration):
            if args.command in ("status", "pause", "stop"):
                if args.command == "pause":
                    experiment.pause()
                elif args.command == "stop":
                    experiment.stop()
                print(json.dumps(experiment.status(), indent=2))
                return 0
            if args.command == "replay":
                if not args.offline:
                    raise SystemExit("live replay is not available; pass --offline")
                print(json.dumps(experiment.replay(), indent=2))
                return 0
            raise SystemExit(
                f"{args.command} is not available for a calibration run")
        if args.command == "dry-run":
            try:
                done = experiment.execute(
                    crash_after_calls=args.crash_after_calls,
                    stop_after_jobs=args.stop_after_jobs)
            except RunInterrupted as exc:
                print(json.dumps({"interrupted": str(exc),
                                  "status": experiment.status()}, indent=2))
                return 3
            print(json.dumps({"jobs": done, "status": experiment.status()},
                             indent=2))
            return 0
        if args.command == "resume":
            try:
                result = experiment.resume(
                    crash_after_calls=args.crash_after_calls,
                    stop_after_jobs=args.stop_after_jobs)
            except RunInterrupted as exc:
                print(json.dumps({"interrupted": str(exc),
                                  "status": experiment.status()}, indent=2))
                return 3
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "status":
            print(json.dumps(experiment.status(), indent=2))
            return 0
        if args.command == "pause":
            experiment.pause()
            print(json.dumps(experiment.status(), indent=2))
            return 0
        if args.command == "stop":
            experiment.stop()
            print(json.dumps(experiment.status(), indent=2))
            return 0
        if args.command == "replay":
            if not args.offline:
                raise SystemExit("live replay is not available; pass --offline")
            print(json.dumps(experiment.replay(offline=True), indent=2))
            return 0
        if args.command == "score":
            print(json.dumps(_summary(experiment.score()), indent=2))
            return 0
        if args.command == "export":
            export = experiment.export(redacted=args.redacted)
            print(json.dumps({"run_id": export["run_id"],
                              "redacted": export["redacted"],
                              "episodes": len(export["episodes"]),
                              "widths": export["scale"]["context_widths"]},
                             indent=2))
            return 0
    return 2
