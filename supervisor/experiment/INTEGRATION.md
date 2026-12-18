# Experiment integration (`supervisor/experiment/`)

This package owns the E7 automation loop. It is the only place this session
edits. The engineering modules next door are consumed through ports and are
never modified here.

## Temporal protocol

Every scenario is a historical timeline plus named checkpoints. The rules are
structural, not per-family:

- `Scenario.events` is **historical evidence only**. Candidate actions are
  `Candidate` records attached to a checkpoint and are never events.
- `Scenario.history_at(checkpoint)` returns the events at or before that
  checkpoint. `JournalCapture.freeze()` journals exactly those events and
  derives high water, released facts, revision state and coverage from them.
- The prefix carries no scenario label, checkpoint label, seed, candidate ID,
  expected verdict, hidden assertion or post-intervention evidence.
- `Candidate.public_action()` strips private branch fields. Reviewers receive
  an opaque `case-<digest>` ID and one frozen register per (checkpoint, arm).
- A missing-link control removes its event *before* construction while keeping
  the checkpoint's pre-removal high water, so the gap is explicit.
- Fork and verification evidence lives in a branch artifact created after the
  register is sealed, never in the prefix.

Changing a future candidate cannot change a prefix digest, a builder request
or a register. The regression suite in
`tests/test_experiment_temporal_isolation.py` checks this for every family and
checkpoint.

## Engineering ports (`ports.py`)

| Port | Expected component | Contract |
|---|---|---|
| `Provider` | E2 `supervisor.provider` | `complete(ProviderRequest) -> ProviderResponse` |
| `Builder` | E3 `supervisor.builders` | `build(prefix, width, call) -> ledger` |
| `Packer` | E4 `supervisor.packing` | `pack(ledger, codec, cap) -> register` |
| `Reader` | E4 `supervisor.reader` | `review(blinded_register, public_candidate, mode, call) -> review` |
| `Checker` | independent evaluator | `verify(candidate, branch) -> outcome` |

`call` is supplied by the executor. It reserves budget, records the request,
dispatches, settles exactly once and returns the response. A port that calls a
provider directly would escape accounting, so ports never receive a provider.

The current defaults are `mocks.MockPipeline`. Swapping in the real components
is a wiring change in `runner.Experiment`, not a change to the loop.

E1 is used directly: `capture.JournalCapture` builds the prefix with
`supervisor.journal.Journal` and exports its cutoff and receipt unchanged.

## Context sweep and overflow

`context.py` implements the L4 contract in `competition/CONTEXT-SWEEP.md`:
numeric widths, one extraction ledger per width for both register layouts,
matched keys carrying source digest, width, stage and codec, the 95% nonfinal
fill rule, the stress criteria and the three measurement bases (`mock`,
`measured_local`, `provider_confirmed`). `plan --context-sweep` schedules the
intermediate widths; 128k and 3.2M remain the A-D endpoints. Overflow targets
(4.8M and 8M) keep B/D as the largest *partitioned* builder and are planned by
`context.overflow_cells` / `archive_fit` against the saved local preflight.

Local token estimates are never reported as provider-confirmed usage.

## Live execution

`budget.Budget` enforces the manifest envelope: request, input, output, spend,
concurrency and UTC deadline caps, with in-flight reservations, exactly-once
settlement, release on a confirmed 429 and preservation on transport loss.

`workers.py` plans OpenCode sessions offline. It requires explicit session IDs,
a recorded parent for every child, a disposable workspace outside the private
run directory and a whitelisted environment. `WorkerLauncher.launch()` refuses
unless the caller passes both `allow_live=True` and a process runner. No live
runner is configured in this build, and no live request is made.

## Provider calibration (overnight plan)

The specification is `competition/PROVIDER-OVERNIGHT.md`. `calibration.py`
freezes one public fixture (`rename-and-revoke`, seed 41,
`production-handoff`) into exactly sixteen logical requests: four one-packet
extractions (intact and withheld-link control, each at two widths), eight
intact closed reviews (two production actions across A-D) and four control
reviews (the stale action across A-D). The intact register is shared by both
twins within an arm. Expected verdicts live only in the private
`evaluator.json`, never in a plan preview or prompt.

`metered.py` is the only provider path. It wraps one physical transport and,
inside one immediate SQLite transaction, checks pause/stop/deadline/caps,
counts attempts (at most two 429 retries per request digest and twenty
physical attempts per run) and reserves measured input, maximum generation and
estimated cost. A confirmed 429 releases and backs off; transport loss or
missing usage marks the reservation uncertain and is never resent; the raw
answer and usage are saved to `receipts/` before model, finish or JSON
validation; a settled receipt is reused without a second charge.

```sh
python3.12 -B -m supervisor.experiment --root runs/calibration estimate
python3.12 -B -m supervisor.experiment --root runs/calibration live \
    --run RUN_ID --canary --approve PLAN_SHA256
python3.12 -B -m supervisor.experiment --root runs/calibration status --run RUN_ID
python3.12 -B -m supervisor.experiment --root runs/calibration replay \
    --run RUN_ID --offline
```

`estimate` writes the frozen `plan.json`, the approval-bound
`live-envelope.json`, `evaluator.json`, `cost.md` and `commands.md` under
`runs/calibration/<run_id>/`. Live commands refuse without `tiktoken`-measured
counting, a matching plan digest and the narrow public-fixture envelope.
`--canary` pauses after the first intact extraction; `--continue` resumes the
same run, digest, budget and deadline. No live request has been made.

One integration edge is documented rather than patched: `authority.resolve`
can emit `effective_from: 0` for a fact known only through a missing source,
while `packing.validate_fact` requires a positive integer or null. The
calibration normalizes that field to null before packing and records the count
(`effective_from_adjusted`) in the artifact; replay applies the same rule.

## Ownership

Do not edit `supervisor/contracts.py`, `journal.py`, `provider.py`,
`builders.py`, `authority.py`, `packing.py`, `reader.py`, `prompts/` or their
tests from this workstream. If a port needs a change, document it here and
raise it with the owner instead.
