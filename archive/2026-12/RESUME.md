# Tensoric Compression · Competition checkpoint, 18 December 2026

[Project overview](README.md) · [Experiment index](competition/README.md) · [Verify the saved state](#verify-the-saved-state)

> **Historical log.** Start with the [repository handoff](HANDOFF.md). Links under `runs/` refer to the original experiment machine. The launch status below records a specific moment in time.

## Current status

**18 December · Revision 3 finished at 02:16:37 UTC (03:16 Berlin).** Offline replay matched the [final summary](examples/width-v3-summary.json). Ten edited accounts reached readers. CX-search and TY-notes failed JSON parsing. The two complete width comparisons favored split reading in this small development screen. See the [handoff and limitations](HANDOFF.md#width-experiment). No rerun is required.

## Launch checkpoint

**18 December · Revision 3 launched at 01:44:29 UTC (02:44 Berlin).** SubQ Savant 1.4 approved qualification and the first editor started at 01:44:35 UTC. See the [supervisor report](runs/width-harness-v3-20261218/REPORT.md), [live status](runs/width-harness-v3-20261218/status.json) and [frozen plan](runs/width-harness-v3-20261218/plan.json). The detached service `tensoric-width-harness-v3-20261218.service` manages the public development run. Leave the host awake. The width question was still open at handoff.

The [revised protocol](competition/WIDTH-HARNESS.md#revision-3) keeps ten drafts and two controls. All twelve editors receive 32,768 generated tokens including reasoning, with 4,096 visible tokens for each final account. The cost ceiling at project rates is $0.308352 for up to 28 new calls including supervision. A verified truncation is a failed response and receives no score. The offline suite ran 440 tests with eight skips and no failures.

The [revision 3 launch archive](runs/checkpoints/tensoric-width-v3-launch-2026-12-18.tar.gz) and [checksum](runs/checkpoints/tensoric-width-v3-launch-2026-12-18.tar.gz.sha256) save changed source files, tests, documentation and the frozen plan alongside the earlier snapshot. Live results stay in the run directory.

## Earlier harness runs

**18 December · Revision 2 stopped at 01:18:32 UTC (02:18 Berlin).** SubQ approved both replayed controls and started the first editor, `edit-TX-notes`. The editor exhausted all 16,384 generated tokens, including 16,153 reasoning tokens. No complete revision 2 account reached a reader. There is no width result. The controller released its lock and no requests are pending. No restart was attempted.

The [controller report](runs/width-harness-v2-20261218/REPORT.md) flags an unverified request or settlement. The [failure receipt](runs/width-harness-v2-20261218/calls/edit-TX-notes/failure.json) records truncation. The metered receipt agrees with the provider and the ledger records a truncated request with a settled reservation for 4,433 input and 16,384 generated tokens. The revision 2 verifier required completed status and a response hash. The two new calls together cost about $0.00885 at project rates. Keep the failed edit separate from a completed account.

The [revision 2 snapshot](runs/checkpoints/tensoric-width-v2-stopped-2026-12-18.tar.gz) and [checksum](runs/checkpoints/tensoric-width-v2-stopped-2026-12-18.tar.gz.sha256) preserve code, documentation, tests, both harness runs and selected prior evidence. To verify, run `sha256sum -c tensoric-width-v2-stopped-2026-12-18.tar.gz.sha256` from `runs/checkpoints`. The [protocol](competition/WIDTH-HARNESS.md) and [summary](runs/width-harness-v2-20261218/summary.json) are preserved. Keep the structured position pilot paused, the scientific holdout closed and the old STOP in place.

The [first harness](runs/width-harness-20261218/REPORT.md) stopped at qualification after 28 calls, about $0.17334. Five of twelve edits passed. Six exceeded the cap and one returned invalid JSON. Its reader on originals gave the correct numbers alongside an explanation that the old evaluator rejected. The corrected check preserves the two missing P243 citations. Both controls now qualify, with 7/9 and 9/9 strict checks. No previous edits enter the new comparison.

Revision 2 verifies and reuses the ten draft calls, their search results and two reader controls. It applies the same shorter paragraph format to all twelve editors with a 3,000-token hard limit. Up to 28 new calls cost an estimated $0.210048 at project rates. The suite ran 438 tests with eight skips and no failures. The [stopped v1 archive](runs/checkpoints/tensoric-width-v1-stopped-2026-12-18.tar.gz) preserves the old code and results with a [checksum](runs/checkpoints/tensoric-width-v1-stopped-2026-12-18.tar.gz.sha256).

**Saved state.** The [22-receipt snapshot](runs/checkpoints/tensoric-harness-2026-12-18-r22.tar.gz) and [SHA-256 checksum](runs/checkpoints/tensoric-harness-2026-12-18-r22.tar.gz.sha256) include the current source, tests, documentation, selected earlier evidence, stopped calibration and settled harness calls through this checkpoint. The archive excludes unfinished jobs and installed dependencies. Verify from `runs/checkpoints` with `sha256sum -c tensoric-harness-2026-12-18-r22.tar.gz.sha256`. Restore separately for inspection. Full harness replay requires a completed run. The offline suite ran 434 tests with eight skips and no failures.

The [funding brief](docs/CONTEXT-WIDTH.md), [research assessment](docs/STATUS-2026-12-18.md) and [eight-page PDF](runs/checkpoints/Tensoric-Research-Status-2026-12-18.pdf) describe the pre-run evidence.

The earlier [pre-pilot snapshot](runs/checkpoints/tensoric-prepilot-2026-12-18.tar.gz) and [checksum](runs/checkpoints/tensoric-prepilot-2026-12-18.tar.gz.sha256) preserve code, tests, documentation, selected evidence and the inputs for the five recommendation checks. Full raw queue receipts and installed dependencies stay in the original workspace. Verify from `runs/checkpoints` with `sha256sum -c tensoric-prepilot-2026-12-18.tar.gz.sha256`. Restore into a separate directory to keep the original run intact.

The [recommendation tests](runs/recommendations-20261217/REPORT.md) replay packet routing, trace archive errors to their source records and inspect the frozen prose account. The original plans remain on disk for comparison.

| Workstream | Latest evidence | Next step |
|---|---|---|
| Scientific reading | The [six-call pilot](runs/semantic-pilot-v2-20261217/REPORT.md) gave both readers 9/9 provisional verdicts and 7/9 evidence checks. | Review the [citation questions](runs/semantic-design-20261217/REPORT.md) before primary scoring. |
| Prose compression | Seven [narrow notes](runs/semantic-pilot-v2-20261217/prose-preflight.json) exhausted generation before returning text. The direct wide account is preserved. | Leave the STOP marker in place. Review editor length and JSON failures before interpreting the [paired comparison](competition/WIDTH-HARNESS.md). |
| Structured sweep | The [final evaluation](runs/overnight-evaluation-20261217/REPORT.md) covers 12 profiles. Raw 256K and service-ID lookup each scored 72/72. The [queue](runs/load-20261217.JM9vNyCl/summary.json) finished with failures at 21:35 UTC. Two 8M requests remain held. | Investigate the settlement and incomplete receipt warnings for `4800000-43-raw-0` before the [paired continuation](competition/SAVANT-HANDOFF.md). Do not resend held calls. |
| Project history | The [proposed comparison](competition/REPOSITORY-COMPRESSION.md) covers conventional and Tensoric compression at 200K and 2M. | Keep this study separate from the structured sweep. |

Check the local controllers without launching a run. Verification reports outstanding issues and can exit nonzero.

```sh
./competition/overnight.sh status
./competition/continue_widths.sh status
./competition/overnight.sh verify
```

## Historical checkpoints

The results and test counts below describe individual runs. The [final overnight summary](runs/load-20261217.JM9vNyCl/summary.json) supersedes the earlier [dispatch review](runs/load-20261217.JM9vNyCl/RECONCILIATION.md) for queue status.

The [paired replay](runs/load-20261217.JM9vNyCl/paired-raw.json) compared the same Savant 1.4 model at 128K and 3.2M. On three completed comparisons, both scored 18/18. The wide arm used 3 calls and 186.922 cumulative seconds. The narrow arm used 40 calls and 1,397.7 seconds. A fourth narrow group returned an empty answer. See [method coverage](runs/load-20261217.JM9vNyCl/METHODS.md) for limitations. The [archive plan](runs/load-20261217.JM9vNyCl/archive-plan.json) describes the separate continuation. All 387 [tests](runs/load-20261217.JM9vNyCl/continuation-tests.log) passed.

**Automation E7 passed offline verification.** The worker finished the checkpoint rewrite. The [runner](supervisor/experiment/runner.py) passes the checkpoint ID to capture. Changing future actions across all five fixture families preserved builder request bytes and frozen register hashes, including after a restart. The reviewer now counts only revisions in the eligible history.

The first full example run exposed duplicate review IDs across seeds and missing-link controls. The fix scopes review IDs and repair branches to their scenario and checkpoint, links each verification outcome to its own blind case, and keeps closed and expanded comparisons distinct. Use a fresh run directory for new plans because older plans store the previous IDs.

The [fresh example run](runs/automation-check.SaFnGAVi/dry-run.json) completed 327 mock jobs with zero failures or skips. SQLite held 192 distinct reviews and 192 corresponding scores. [Offline replay](runs/automation-check.SaFnGAVi/replay.json) verified 15 prefixes with no missing responses or outbound calls. [All 311 tests](runs/automation-check.SaFnGAVi/tests.log) passed with Python 3.14 and NumPy, including 129 experiment tests. This run exercised the two L3 widths with mocks. It supplies no evidence of Savant accuracy, live repairs or provider-confirmed context capacity.

## Evidence and parallel work

The [local capacity trial](competition/context-preflight.json) used 128K, 256K, 512K, 1M, 2M and 3.2M input caps and histories through 8M. At 8,000,152 source tokens with high overlap, Tensoric took 3,097,972 tokens and plain took 4,494,573. With low overlap both exceeded 4.49M. Both decoded exactly. Provider-confirmed fit, blind recall, drift detection and timely repair remain open.

Keep the three submissions separate. Establish an independent Divergence-Eye baseline for capture, detection and timely delivery so the contribution of Tensoric can be measured. Preserve my-app's historical evidence and replay fixtures. The dictionary is a new project.

The local working snapshot and checksum are in `runs/checkpoints/tensoric-competition-2026-12-17.tar.gz` and its `.sha256` sidecar. This is a work-in-progress backup.

## Earlier research

**Paused research** — Preserve the original held-out archive for regression checks. When returning to the [Phase 1B results](docs/PHASE-1B.md) and [competing-source retrieval comparison](docs/NEXT-STEPS.md#2-make-retrieval-choose-between-plausible-sources), include the exact-ID baseline with known records excluded.

Phase 1B tested 7, 12, 24 and 48 fields at fixed byte and token caps. At half the dictionary-exact token budget, sharing regular rules and retaining all pilot changes for each admitted study recovered 78.04% of visit groups and 72.53% of exceptions. Reserving space for more base rules and adding changes afterward recovered 73.16% of groups and 25.35% of exceptions. The complete mask baseline recovered 69.90% of groups and 64.49% of exceptions. These figures use local tokenization and synthetic visit schedules. Compact ID scoring and the cost-aware patch-removal test are fixed.

Updated 17 December 2026. The integrated offline experiment is complete. Start with [the results](docs/V0.2.md), [the experiment plan](docs/TENSORIC-PLAN.md) and [the roadmap](docs/ROADMAP.md).

The six layouts each recovered all 1,635 development answers. Differential and shared used 467 bytes, exact deduplication 499 and full rules 524. The minimum explicit anchors were D's boundary, F's clock and R's cohort. Their relative message cost 516 bytes. Keep the 467-byte direct encoding as a comparison.

The [first live Savant reader trial](runs/savant-reader-first-live-replay.json) completed on 16 December 2026. Savant scored 34/34 with the full rules, 34/34 with differential compression, 29/34 with the chain, and 34/34 when asked to resolve the chain step by step. The five direct-chain misses stemmed from two missed scoped amendments. The stepwise response also recovered all 18 requested definitions. These are single runs on two synthetic cases with supplied interpretations. Requests overlapped and elapsed times ranged from 113 to 327 seconds. The default live wait limit is now 600 seconds. See the [run and replay commands](README.md#savant-reader-trial).

The [source-prose baseline](runs/savant-compressor-baseline-replay.json) used Savant to extract 28 records. All operational rules, scopes, copy links and archive values matched the reference. Seven measure labels differed and caused two wrong definition answers, for 44/46 closed answers across all three encodings. Differential artifacts used 1,499 bytes versus 1,565 for exact deduplication. The quotes and other audit data add 7,727 bytes in separate evidence files. [Revised label instructions](runs/savant-compressor-label-guidance-partial-replay.json) scored 29/29 answers on the two completed cases, including all 12 on Orchard, which was added after the prompt was frozen. The revised Kiln requests timed out. The baseline remains the default. Completed and capped source-extraction calls reported 18,824 Savant tokens. The timeouts returned no usage figures.

**Stage 4 of 7 is underway.** See the [large-context results and replay commands](docs/LARGE-CONTEXT.md) and [roadmap](docs/ROADMAP.md). The archive design covers 540 synthetic records and all three layouts passed 1,980 reference checks. [Archive workflow](README.md#archive-authoring-and-compression-readiness)

## 17 December automation loop (E7)

The offline automation infrastructure now lives in `supervisor/experiment/` and is documented in its `INTEGRATION.md`: scenario generation with checkpoints, the simulated owner, the durable SQLite scheduler, budget reservations, blind scoring, recovery policy, the L4 context planner and an OpenCode worker launch-table planner. The CLI is `python3.12 -B -m supervisor.experiment`.

A temporal-leakage audit found that candidate actions were part of the historical timeline, so a register could see the future candidate. It is corrected: `Scenario.events` is history only, candidates attach to checkpoints, each prefix is frozen from `history_at(checkpoint)`, and high water, released facts and coverage come from that history. Reviewers get opaque `case-<digest>` IDs. The mandatory regressions are in `tests/test_experiment_temporal_isolation.py`; changing a production candidate from `empty` to `NA` now leaves the rename prefix SHA-256 identical, while changing historical evidence changes it.

Verification: the full suite passes (308 tests; 126 in `test_experiment_*.py`). No live request was made and no live calibration was started. Next: implement the declared retrieval controls, wire the owner simulator into the timeline, connect the real E2-E4 ports, then prepare the guarded live-calibration estimate.

## 17 December continuation

Live Savant WCAG extraction matched all three reference profiles. All three codec layouts scored 21/21, and the differential artifact used 243 bytes versus 310 for exact deduplication. The request completed in 60.8 seconds and reported 2,699 tokens. [Live WCAG report](runs/wcag-pilot/continuation/live-report.json)

The controlled deadline-omission test ran at 0, 64, 128 and 256 additional whitespace-delimited source tokens per question. At 64 tokens on the full authored development split, scoped lookup and the oracle scored 396/396 with sources in both source orders. Lexical lookup scored 366/396 in each order and needed 128 tokens for 396/396. Document order scored 327/396 and 336/396 at 64 tokens. The closed reader scored 324/396. All arms preserved the 24 expected unknowns. On the staged clauses, lexical and scoped lookup both scored 396/396 at 64 tokens. Savant received the scoring clauses during authoring. Retrieval verifies those clauses from verbatim text. [Full authored development report](runs/retrieval-archive/report-d3cd300747a5d7097d48718aa3aa261032deeb12b22a59c9d758b3913fe07b66.json) · [Staged report](runs/retrieval-archive/report-e035dd4b28594e067600c8f1c87147ae16c7d238ad015386991f6044e8ba42c6.json) · [First-batch report](runs/retrieval-archive/report-86f338c566c9f9c3c8b1c65fa50a3ac783a1d33b27fa8703219f215c4b0b4f28.json)

Both development authoring batches completed, with 15,615 Savant tokens reported in total. The second batch succeeded after earlier HTTP 429 responses. All 108 records preserved the required clauses. Review of the surrounding prose found no conflicting scoring instructions. All three codec layouts passed 396/396 checks with reference claims. [Archive report](runs/savant-archive/reports/live-e25942d11c00aaea30d4d2ed214fd7e354abbad93c4b608509c17e1510452fb5.json) · [Authored development corpus](runs/savant-archive/corpus/development-68791efc4332861c9a23710c8193a711ed9731465a8b5ef60cf6363b90d81ea6.json) · [Retrieval plan](docs/RETRIEVAL-PLAN.md)

## 17 December encoder comparison

The first next-steps deliverable is complete: a replayable comparison of full rules, cost-aware exact deduplication, and differential encoding that may also choose a patch, with original and compact internal IDs. Historical layout outputs are unchanged. `encoder_trial.py`, `extended_trial.py` and `budget_trial.py` hold the three runs; all 82 tests pass (8 skipped).

On the 27,000- and 81,000-record archives the historical differential encoding uses zero patches. The 9,000 `["goal"]` literals save seven bytes each over a 13-character reference, accounting for all 62,993 bytes of its lead. Cost-aware exact deduplication therefore ties differential exactly at 1,646,304 and 4,937,896 bytes. With compact IDs (and their maps charged) exact uses 1,347,360 / 4,080,119 bytes and differential 1,346,851 / 4,079,552, a 509/567-byte difference.

A seven-field trial (event, clock, hours, edge, population, exclusion, instrument) with an independent evaluator put exact-cost at 47,692 bytes and differential at 40,157. Patches paid only when one or two fields changed, at 40–50-byte rules. At a fixed 164,630-byte budget, full rules kept 1,549 studies and answered 990/13,200 sampled checks; exact and differential kept about 1,780 and answered 1,122. Cost-aware exact deduplication is the working baseline; differential stays as a regression case.

Reports: `runs/encoder-trial/encoder-10744e7b3a801f4906b67695a60dc8b8db0e4f134d121bba4d8fd026820b34c2.json` · `runs/extended-trial/extended-fef0416c77367a618b99b5444ea4991f816b1eb55493bc74ffee1a8ec4484e7b.json` · `runs/budget-trial/budget-525b8f205ec2c01a62fd8d5b6f07316113dedd0fd505d75b0552c6e05fc304ed.json`

```sh
python3.12 -B encoder_trial.py
python3.12 -B extended_trial.py
python3.12 -B budget_trial.py
```

## Verify the saved state

Run from the project directory. The integrated experiment uses Python 3.12+ and the standard library. The full suite also exercises optional NumPy experiments.

```sh
python3 -B integrated.py --out runs/replay-v02
cmp runs/replay-v02/report.json examples/integrated-results.json
cmp runs/replay-v02/differential.json examples/differential.json
python3.12 -B savant_reader.py --replay
python3.12 -B savant_compressor.py --replay
python3.12 -B savant_compressor.py --replay --prompt label-guidance --case relay --case orchard
python3.12 -B wcag_pilot.py
python3.12 -B retrieval_pilot.py --out runs/retrieval-pilot
python3.12 -B retrieval_archive.py
python3.12 -B retrieval_archive.py --batch development-01
python3.12 -B retrieval_archive.py --corpus runs/savant-archive/corpus/development-68791efc4332861c9a23710c8193a711ed9731465a8b5ef60cf6363b90d81ea6.json
python3 -B -m unittest discover -s tests
```

The original messages and report are in `runs/v02/`. The benchmark is in `integrated.py`, the codec in `compressor.py`, the anchor search in `semantic_anchors.py` and the independent oracle in `integrated_cases.py`.

The [portable checkpoint](runs/checkpoints/tensoric-2026-12-16.tar.gz) contains the project source, tests, examples, reports, and the synthetic Savant responses needed for replay. Its [SHA-256 checksum](runs/checkpoints/tensoric-2026-12-16.tar.gz.sha256) is stored alongside it.

## 17 December semantic discovery

The [offline plan](runs/semantic-offline-20261217/REPORT.md) and [model reviews](runs/semantic-reviews-20261217/REPORT.md) preserve v1. The [v2 replay instructions](runs/semantic-pilot-v2-20261217/RESUME.md) reproduce the reader comparison. See the [revised plan](competition/SEMANTIC-DISCOVERY.md) for the change from the original 113-call proposal.
