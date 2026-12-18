# OpenCode handoff for live Savant comparisons

> **Archived work order.** These instructions describe an earlier run. The [current handoff](../archive/2026-12/HANDOFF.md) is offline. This document grants no permission to start or resume paid calls.

## Operator instructions

Run and monitor the public development experiments from `<project-root>` in WSL. Use the existing run `runs/load-20261217.JM9vNyCl` and the executable `./competition/overnight.sh`. The original authorization covered one continuation through OpenCode with Savant 1.4. Never print credentials or send private project history. Leave the separate direct-provider queue in `runs/calibration` alone.

1. Run `./competition/overnight.sh verify`. Record the initial `completed_receipts`, `verified_settlements`, each stage's latest job and failures. At handoff the controller is stopped with **12 completed receipts, 3 verified settlements**, no active workers, no issues and no pending calls. Nine receipts predate the SQLite meter.
2. If the controller is already active, monitor it. For the paused handoff above, run **`./competition/overnight.sh resume --live` once**. This command checks receipts and clears the original operator stops. Never remove stops by hand. Respect any subsequent stop. If a worker is orphaned, a receipt is missing, verification fails or the inactive queue has pending requests, report the problem and leave it stopped. Do not start a second run.
3. Check `./competition/overnight.sh status` after 15 seconds and every 60 seconds during startup. Look for an active controller and changes in job, stream lines and progress time. Expected next jobs are `intact-D-0-closed` and `rename-and-revoke-41-3200000-extract-0`. A pending call is normal while its stage is active.
4. Run `./competition/overnight.sh verify` when a receipt lands. Confirm a **new real call** only when completed receipts and verified settlements both increase from baseline, with empty issues. For this handoff that means at least **13 and 4**. Report the stage, job, token deltas and counts. Check each running stage independently. A heartbeat or a replay of a cached result is insufficient.
5. Keep monitoring through completion. Poll status every five minutes after startup, verify each stage transition and investigate stalled progress. A single call can take up to 30 minutes. Use `journalctl --user -u tensoric-overnight-638b62a73814.service -n 40 --no-pager` for diagnostics. If there is a stale heartbeat, an unexplained exit, a call past its 30-minute limit plus two minutes of grace, or an integrity error, check again and report what happened. For unresolved dispatches or receipt mismatches, use `./competition/overnight.sh stop` to block new work, let active calls settle and verify again. Never resend an uncertain request. Never restart merely because a stream is quiet.
6. On completion, run `./competition/overnight.sh verify` and inspect the stage scores and `summary.json`. Report completed and failed jobs, missing results, actual usage and estimated cost. Compare matched twins for A–D and the controls below. Break out raw packet accuracy by size, width and overlap, plus archive accuracy, infeasible layouts and retrieval. Preserve wrong answers and partial groups. No automatic repeats.

## Comparison scope

- **Hazel calibration** covers a disposable OpenCode service handoff, intact and withheld evidence, two candidate actions, closed reviews and silent, A and D repair forks.
- **Development pilot** uses three families and two seeds. The [automation plan](AUTOMATION.md#5-make-the-comparison-fair) defines A as narrow plain, B as wide plain, C as narrow Tensoric and D as wide Tensoric. Use E for raw history and F for lexical retrieval as reporting labels for the existing controls. Recent history is an additional control. Keep closed and expanded review separate. The primary comparison is D minus C on complete cited twin groups. These are controlled development replays with tools disabled in the worker sessions. They do not measure autonomous swarm repair time.
- **Context sweep** starts in the calibration slot when that stage completes. Both overlap profiles use the same six history sizes of 300K, 1M, 2M, 3M, 4.8M and 8M. Read each raw history at 128K, 256K, 512K, 1M, 2M and 3.2M input caps, partitioning at record boundaries. Compare against direct plain and Tensoric archives where each fits within 3.2M, and an exact-ID retrieval control. The schedule has 764 raw packet calls, 21 fitting archive calls and 12 retrieval calls. Three full archives are locally infeasible. This measures structured direct reading. The six-width register construction study in [the scale protocol](CONTEXT-SWEEP.md) remains separate.

## Operations

The detached WSL user service survives closing a terminal. Keep the host awake and WSL running. OpenCode must remain available for interactive monitoring. A host shutdown or WSL restart stops the transient service. A confirmed 429 permits up to two retries. The local relay keeps the provider credential outside each isolated worker.

| Command | Effect |
|---|---|
| `./competition/overnight.sh status` | Read progress, token counts, approximate cost and review results offline. |
| `./competition/overnight.sh verify` | Check saved request and response hashes and cross-check metered receipts against settled SQLite usage. |
| `./competition/overnight.sh watch` | Show status every 30 seconds. Ctrl-C exits the viewer. |
| `./competition/overnight.sh resume --live` | Check and continue an explicitly paused run using the detached service. |
| `./competition/overnight.sh stop` | Block new dispatches and let active calls settle. Stops persist. |

## Evidence history

The direct connectivity check under `canary/` failed validation and is excluded from OpenCode scores. Original timed plans and early scores are in `before-extension/`. The first long narrow extraction repeated prior packet evidence in the second response. The continuation preserves the response and logs excluded carry citations before validating remaining claims. Treat these results as diagnostic. No replacement generation was requested for that failure.
