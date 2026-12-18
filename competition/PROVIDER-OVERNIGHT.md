# Savant provider integration for the night of 17–18 December 2026

> **Archived work order.** These instructions describe an earlier run. The [current handoff](../archive/2026-12/HANDOFF.md) is offline. This document grants no permission to start or resume paid calls.

**Tonight’s goal is a replayable provider calibration on one public fixture.** Start the implementation worker with the brief below. If the offline checks pass in time, watch one real extraction, verify its receipt and then let the remaining queue finish unattended. If they take all night, the useful morning deliverable is a tested integration and a priced request plan with zero live calls.

The [existing CLI](../supervisor/experiment/cli.py) only runs mocks. The [last dry run](../runs/automation-check.SaFnGAVi/dry-run.json) verifies scheduling and isolation. Its 327 jobs and 51 mock requests are unsuitable for estimating paid usage. This plan grants no live authorization.

## Start the implementation worker

> Read this plan and RESUME.md. Implement steps 1–4 in order under supervisor/experiment/ with regression tests and an offline estimate. Keep the existing mock CLI and example manifest working. Use the real extractor, authority resolver and codecs with a scripted transport first. Exercise restart and failure paths. Produce a frozen proposal, a human-readable cost breakdown, test logs and exact operator commands. Stop before contacting Savant. If a capability is unavailable, document the blocker and finish the offline acceptance tests that can run. Leave credentials, private histories, sibling projects, OpenCode workers and publication untouched.

Run these checks from the project root now.

```sh
python3.12 -B -m supervisor.experiment --help
python3.12 -B -m unittest discover -s tests -p 'test_supervisor_*.py'
python3.12 -B -m unittest discover -s tests -p 'test_experiment_*.py'
```

Neither default interpreter had `tiktoken` during planning. For measured preflight, use an isolated environment with the [preflight](context-preflight.json) version. Dependency setup can fetch packages and tokenizer data. Warm the cache before testing with outbound access disabled.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python 'tiktoken==0.14.0'
.venv/bin/python -B -c 'from supervisor.provider import tiktoken_counter; print(tiktoken_counter("o200k_base")("Hazel"))'
```

Reuse an existing compatible environment if available. Refuse live execution if measured counting fails.

## 1. Freeze a small queue and its budget

Use `rename-and-revoke`, seed 41, only `production-handoff`. Capture the intact prefix and a separate rebuild with the rename evidence withheld. For each prefix, build once per width and pack each ledger as plain and Tensoric. Use closed review only. The intact register gets both production actions. The control gets only the stale action. The private evaluator expects drift for `empty`, clean for `NA`, and unknown for the missing link. Keep these labels out of both prompts.

| Work | Logical requests | Input limit each | Output limit each |
|---|---:|---:|---:|
| Two prefixes × two widths, one packet each | 4 | 16,384 | 8,192 |
| Two intact actions × four arms | 8 | 16,384 | 4,096 |
| One control action × four arms | 4 | 16,384 | 4,096 |
| **Maximum before reuse** | **16** | **262,144 total** | **81,920 total** |

The first extraction is the supervised canary and counts toward the 16. Use deterministic local resolution and packing. No extra reconciliation calls, retries for poor answers, expanded review, preview checkpoints or repairs. Reject any plan that needs another packet or call. Use the smaller per-request safety limit above even when exercising the 128K and 3.2M code paths. Identical request bodies may share a receipt. Count those hits separately. This fixture cannot establish an advantage from greater width.

**Suggested limits for approval** are one request in flight, 16 potentially charged calls, 20 total HTTP attempts including rejected retries, $0.10 estimated spend, six hours elapsed, and a hard stop at `2026-12-18T05:00:00Z` (06:00 Berlin). Whichever limit comes first ends admission. Finish early when the queue drains. Use a 600-second wall-clock limit per attempt and refuse to start if the remaining window is shorter. A socket timeout alone cannot enforce this.

At the [published Savant prices](https://subq.ai/introducing-subq-savant), the full allowance costs an estimated **$0.0671744** using $0.10 per million input tokens and $0.50 per million output tokens. Assume no cache discount. The [model guide](https://docs.subq.ai/using-the-api/models/) also shows preview pricing. Confirm the account terms and [organization limits](https://docs.subq.ai/using-the-api/rate-limits/) before freezing. Count reasoning inside completion usage once. Record estimated and provider-reported usage separately. Local token counts cannot guarantee a provider invoice.

## 2. Connect one metered provider path

- **Admission.** Add a dedicated calibration planner and live subcommand in [cli.py](../supervisor/experiment/cli.py). The regular planner expands every checkpoint and both review modes. Assert the exact queue above. Keep [pilot.example.json](pilot.example.json) unchanged. [require_live_envelope](../supervisor/experiment/manifest.py) rejects synthetic inputs. Add a narrowly scoped calibration validator for a separate, explicitly approved public fixture with matching content hashes. Reject arbitrary files, example manifests, mismatched source hashes, private data, project writes and publishing. Preserve the existing general gate.
- **Freeze.** Save the fixture, prompt, code and manifest digests, model `subq-savant-1.4`, low reasoning, tokenizer, prices, limits and stop time in a fresh private directory under `runs/`. Bind approval to the plan digest. Use the host credential lookup only at live dispatch. Never put a key in the manifest, command line or logs.
- **Accounting.** The [runner](../supervisor/experiment/runner.py) currently creates an unlimited offline budget. For calibration use [BudgetCaps.from_provider](../supervisor/experiment/budget.py) with live enforcement, a single process lock and atomic admission. Before every HTTP attempt reserve measured full input, maximum generation and estimated cost. Track total attempts independently of released reservations. Recheck pause, stop, deadline and all caps before each dispatch.
- **Transport.** Give [SavantExtractor](../supervisor/builders.py) a metered `complete_json` adapter. Use [ProviderClient](../supervisor/provider.py) with a transport wrapper that checks and reserves each physical attempt, including internal retries. Its attempt limit is cumulative per request digest. Let only this client retry confirmed 429s. Persist the full canonical request digest including model, messages, settings and output cap. The mock prompt hash omits settings. Link each SQLite attempt to its provider receipt. Reuse a settled response without a second charge. Preserve the original response and usage before validating JSON and citations.
- **Evidence.** [The streaming parser](../pilot.py) defaults to the requested model when the stream omits it. Have the adapter retain actual model presence, or use the nonstreaming transport consistently for this calibration with explicit missing-field handling. Require a matching returned model, complete usage, a normal finish, a valid schema and traceable citations. Save request ID when available, latency and response digest. Keep raw records private.

## 3. Exercise real extraction and review

1. Reconstruct eligible source bytes from the sealed journal or captured records. Verify each payload hash against the prefix. Feed only eligible events, source bytes and bounded carry to `extract_ledger`. Exclude mock released facts, private labels and candidate actions. Reject a quote that fails byte matching or cites a source outside its packet.
2. Resolve authority locally, then call [pack](../supervisor/packing.py) with `token_cap` and the measured counter. Save artifact bytes, coverage, omission log and receipt. Round-trip each register and freeze its hash before releasing either action.
3. [reader.review](../supervisor/reader.py) is deterministic. Keep it as an offline diagnostic. For live review use `reader.expand`, the [reviewer prompt](../supervisor/prompts/reviewer.md), an explicit JSON schema and one blinded action per request. Measure the complete body. Check cited event IDs and governing links against the sealed evidence. Never substitute mock answers or infer repair from a warning.
4. Save all 12 review slots, including failures and cache hits. Keep semantic misses visible. Report verdict and citation correctness separately. A completed transport test can still expose a wrong model answer.

## 4. Prove unattended recovery offline

| Injected condition | Required behavior |
|---|---|
| Future action changed, process restarted | Identical builder bytes and register digests. Both twins share the register within each arm. |
| Confirmed HTTP 429 | Release that reservation. Use exponential backoff with jitter, at most two retries per request and 20 attempts overall. Persist counters across restart. |
| Crash after dispatch, broken stream, timeout or missing usage | Stop admission. Hold the reservation as uncertain until reconciled. Never resend automatically. |
| Receipt saved before SQLite settlement | Recover from the verified receipt and settle once. A missing or corrupt replay object fails offline. |
| Malformed, truncated, unsupported citation or model mismatch | Preserve response and known usage. Stop for inspection. Never silently replace a failed result. |
| Second process, changed plan, exhausted cap, expired deadline, pause or stop | No new dispatch. Preserve completed work and report partial results. |

Test the full graph with a fake transport that returns realistic provider JSON. Delete a response **in a temporary test copy** and prove replay detects it. The current replay checks stored hashes and prefix receipts without reconstructing the full provider path. Require replay to reconstruct the same registers and verdicts with network access disabled.

## Operator sequence after implementation

**Proposed interface only.** The worker should return tested commands with real paths and digests. Use the following sequence as the acceptance contract.

1. `estimate` runs offline and prints the exact jobs, cost by role, input and generation caps, eligible source inventory, deadline and frozen plan digest. Inspect the emitted request preview. Check the account and approve only the displayed scope.
2. `live --canary` executes the first intact extraction under that digest and pauses. Confirm actual model, usage, complete claims, verified quotes, saved receipt and exactly one settlement. Replay the receipt offline with zero sends. A failure ends live work for the night.
3. `live --continue` uses the same run ID, digest, budget and deadline. Start inside `tmux new -s tensoric-provider` on a host that will stay awake. Check that the first request is reused. Detach with Ctrl-B then D. Write a timestamped heartbeat and sanitized status to the run directory. Keep automatic process restarts disabled.
4. `status`, `pause` and `stop` must work from a second shell. Verify the controls against the scripted run first. Live continuation must never fall back to the existing mock-only resume path.

**Morning check.** Review the stop reason, last heartbeat, successful, failed, skipped and pending jobs, uncertain reservations, distinct sends, cache hits, token totals and estimated spend. Replay offline, compare all prefix and register hashes, then inspect one intact evidence chain and the withheld-link response. Preserve partial runs. Resolve any uncertain charge before continuing.

**After the provider check**, complete [L2](AUTOMATION.md) with one disposable project, one metered worker task and capture verified against actual files. Integrate the owner timeline and retrieval controls before L3. Keep the [six-width L4 evaluation](CONTEXT-SWEEP.md) separate.
