# Savant 1.4 continuation in OpenCode

> **Archived work order.** These instructions describe an earlier run. The [current handoff](../archive/2026-12/HANDOFF.md) is offline. This document grants no permission to start or resume paid calls.

Run and monitor the public synthetic Tensoric Compression experiments in `<project-root>` in WSL. This handoff supersedes the earlier instruction to resume the paused run. The controller has already resumed. Use Savant 1.4 only. Compare a 128,000-token input cap against a 3,200,000-token cap with identical questions, sources, reader and per-call output limits. Accept ties, losses and failures. The purpose is to measure any advantage from greater input width.

## 1. Check the existing service first

Run these commands from the repository root.

```sh
old=runs/load-20261217.JM9vNyCl
new=runs/widths-20261217
./competition/overnight.sh verify
./competition/continue_widths.sh status
```

Read the original queue's [checkpoint](../runs/load-20261217.JM9vNyCl/checkpoint.json), [dispatch review](../runs/load-20261217.JM9vNyCl/RECONCILIATION.md), [report](../runs/load-20261217.JM9vNyCl/REPORT.md) and [coverage](../runs/load-20261217.JM9vNyCl/METHODS.md). The old 12/3 baseline is historical. Record current receipt counts and jobs. If the archive continuation already exists, monitor or replay it. Never start a second copy.

- While the original controller is active, poll `./competition/overnight.sh status` every five minutes. Verify after transitions. The separate verification service also updates the report and checkpoint. A pending call is normal for an active worker.
- The one existing hold on `8000000-43-raw-128000-52` retains its uncertain reservation indefinitely. Leave its original evidence intact. Verified over-cap calls are settled failures. Never send these requests again, change a failed score, or fabricate an answer or charge.
- Respect operator stops. A new unresolved dispatch, inactive pending call, verification problem or unexplained exit requires investigation. On a new integrity problem, verify twice, block new work with `./competition/overnight.sh stop` and allow active calls to settle. Report the exact job. Never resume automatically. For diagnostics use `journalctl --user -u tensoric-overnight-638b62a73814 -n 40 --no-pager`.
- Never print credentials or send private history. Leave the unrelated direct calibration and sibling projects untouched. Only the isolated OpenCode relay dispatches benchmark calls.

## 2. Verify and start the missing archive comparisons

Once the original service exits, require `summary.json`, all stages complete or complete with failures, no active workers, no STOP, no pending calls and empty issues. Preserve partial groups. Reuse 21 whole-archive receipts. The three oversized wide archives require two calls each. Narrow arms require up to 424 calls. That is at most 430 new logical calls across 24 pairs, excluding bounded confirmed HTTP 429 retries. The preflight may take a few minutes.

```sh
./competition/overnight.sh verify
python3.12 -B "$old/make_report.py" >/dev/null
python3.12 -B -m unittest discover -s tests -p test_compare_widths.py
./competition/continue_widths.sh plan > "$old/continuation-plan.json"
cmp "$old/archive-plan.json" "$old/continuation-plan.json"
./competition/continue_widths.sh raw > "$old/paired-raw-final.json"
```

If any check fails, investigate before dispatch. If all pass and `runs/widths-20261217` does not exist, run **once**.

```sh
./competition/continue_widths.sh start --live
```

This launches the fixed user service with at most **four simultaneous SubQ benchmark calls**. It runs independent history/layout comparisons concurrently and reads each packet sequence in order. Keep other SubQ benchmark queues off. If the monitoring agent itself consumes a slot on the same four-request account, use the three-worker setting described below. Do not retry for accuracy or restart a quiet stream.

## 3. Monitor, verify and save

Check status after 15 seconds, every minute through startup and every five minutes afterward.

```sh
./competition/continue_widths.sh status
journalctl --user -u tensoric-widths-20261217 -n 20 --no-pager
```

Watch worker jobs, heartbeat, stream progress, saved arms, provider receipts and verified settlements. A call may take 30 minutes. Recheck a stale heartbeat, an unexplained exit or a call past 32 minutes. For an unresolved integrity problem, run `./competition/continue_widths.sh stop` and let pending calls finish. An interrupted dispatch halts admission across workers. Leave all ledgers, partial arms and stop markers intact. Do not clear stops, rerun a partial batch, or send an uncertain call again.

After normal completion, check the 48 arm snapshots, `comparison.json` and `checkpoint.json`. Run `./competition/continue_widths.sh replay` and require that the saved results reproduce offline. Record the final status and write `runs/widths-20261217/REPORT.md` and `runs/widths-20261217/RESUME.md`. Include the commands, paths, plan and comparison digests, remaining uncertainties, totals and next action. Link them at the top of the project RESUME.md without deleting history. For a halt, record the partial status and blocker instead. Tell the owner where to find the checkpoint.

### Reporting requirements

- Separate scheduled exact answers from accuracy on matched completions. Validate production and preview values and both citations. Show failed groups and missing answers. Report differences by layout, history size, overlap, packet count and largest provider input. Label actual one-call versus partitioned cases.
- Compare cumulative call seconds on completed pairs, calls, prompt tokens, cached tokens, completion tokens and estimated spend. Report reused receipts separately from incremental spend. Summed call seconds measure sequential work, not parallel wall time. Report the latter separately. The output cap is 24,576 per call, so total possible generation varies with packet count.
- Include all six original raw widths, both direct archive layouts, exact-ID retrieval, recent and lexical controls, the corrected closed and expanded twin scores, and the [lossless storage comparison](../runs/load-20261217.JM9vNyCl/storage.json). Keep the tasks and denominators separate. Exact-ID retrieval has ideal evidence. Dense RAG, overlapping sliding windows and small-versus-large model comparisons remain untested. File compression measures bytes after lossless coding. It does not reduce a restored prompt.
- Report the strongest supported result and the strongest counterexample. These histories share a seed and six probes per profile. No general accuracy or model-size claim follows.

## Implementation notes

The [runner](compare_widths.py) reduces the records sent in each request. It keeps whole records and dependent even/odd service pairs together, repeats the archive header and questions, and merges cited replies. The relay measures the full system and user input locally before dispatch and rejects reported cap overruns. [SubQ Chat Completions](https://docs.subq.ai/endpoints/chat-completions-api/#token-limits) uses `max_tokens` for generation. The original source history stays intact.

For an offline custom plan, use `./competition/compare_widths.sh --capped 64000 --wide 1000000 --layouts raw plain tensoric --sizes 300000`. Custom inputs range from 8,192 through 3,200,000. Do not launch an extra paid custom plan during this continuation. To reserve one of the four slots for an active Savant monitoring agent, use `WIDTH_WORKERS=3 ./competition/continue_widths.sh start --live` in place of the four-worker launch.
