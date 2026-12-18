# Engineering plan for a long-context supervisor

17 December 2026 · Proposed design · [Automation loop](AUTOMATION.md) · [Pilot settings](pilot.example.json) · [Existing replay](replay.html)

**Submission update** · The [research dictionary](../HYPOTHESIS.md) replaces my-app as the planned third submission. The biodiversity adapter below documents the earlier design and replay.

**E2–E4 update** · [Six context limits and overflow tests](CONTEXT-SWEEP.md). Accept numeric input caps for L4, enforce token limits on complete requests, and measure both archive layouts before synthesis. Preserve the A–D pilot.

## 1. Product decision

Build a supervisor that can answer **which decision governs this action, what changed since approval, and what evidence would establish a repair?** The expensive operation is reconstructing those relationships across independent sessions. Give that work to SubQ Savant. Keep a compact, versioned register beside the project so routine checks can run quickly and the owner can inspect every conclusion.

The first delivery is an offline replay through a new register builder. The next is a controlled OpenCode run in a disposable project. Live intervention in an owner's project comes after the replay and timing checks. This document proposes work. It grants no access to private histories and starts no service.

**Competition claim to test.** On the same project history, at the same final register size, does reading more events together preserve more previously unannounced details and catch more violations than reading every event through smaller windows with persistent memory?

The [current replay](README.md) shows 23/24 exact incident links from full history, 6/24 from a recent cut and 23/24 from a prepared owner log. The log was easy to build because the generator marked every governing instruction. The [Phase 1B experiment](../docs/PHASE-1B.md) shows that encoding supplied rules can help when definitions overlap. Neither experiment measures discovery from an unstructured swarm. Keep both as regression fixtures.

### Decisions the build must support

| Decision | Evidence needed | Consequence |
|---|---|---|
| Use a wide builder | More correct, sourced register entries on unseen projects than a narrow builder using the same codec | Schedule wide reconstruction at handoffs |
| Use Tensoric encoding | At fixed builder width and register cap, gain correct distinctions without hiding exceptions | Enable sharing for the workloads where it pays |
| Put the supervisor on the delivery path | More independently verified repairs before the next dependent action, with clean work preserved | Enable advice for qualifying handoffs |
| Keep the cheaper path | A tie, weak evidence, low overlap or unacceptably late reviews | Retain the approved log and bounded evidence lookup, offer a background audit |

## 2. System boundary

Keep the first implementation in a proposed `supervisor/` package here. Integrate with each application through versioned files and a small adapter running in that application's environment. This avoids coupling releases or importing a private project database into the benchmark. Maintain two separate entry points, one for experiments and one for opt-in project supervision.

```mermaid
flowchart TD
    O[Approved decisions and revisions] --> J[Ordered evidence journal]
    W[OpenCode tool events and candidate snapshots] --> J
    P[Report pages and editions] --> J
    J --> F[Freeze eligible prefix and coverage]
    F --> S[Savant extracts facts, identities and links]
    S --> V[Validate sources and resolve authority]
    V --> R[Pack and freeze register]
    R --> L[Local scope lookup and rule expansion]
    X[Later candidate or question] --> L
    L --> Q[Savant reviews effects and cites evidence]
    Q --> G[Validate finding, coverage and freshness]
    G --> A[Advisory or cited answer]
    G --> B[Bounded evidence reopening or background audit]
    B --> Q
    A --> T[Independent application checks]
```

A deterministic controller owns source eligibility, order, digests, budget, state transitions and publication. Savant owns semantic interpretation. An independent evaluator owns the answer key and test results. No role can silently grant itself the authority of another.

### Assign the heavy work to Savant

| Job | What Savant receives | Required output | Local acceptance |
|---|---|---|---|
| Source analyst | Eligible source records and the public task domain | Atomic claims, conditions, uncertainties and exact supporting passages | Each source exists at the cutoff and each quote matches |
| Cross-agent analyst | The same view during extraction, including decisions, receipts and handoffs | Alias chains, dependency links, likely contradictions and evidence for each edge | Validate endpoints, time ordering, scope and source permissions |
| Register reconciler | Valid candidate facts, unresolved links and permitted prior state | Proposed merges, distinctions, supersession candidates and counterexamples | Resolve approved authority independently and preserve unsupported alternatives as unresolved |
| Reviewer | Frozen register view, later action and applicable checks | Verdict, exact chain, consequence, smallest corrective action and missing evidence | Reject stale or invented identifiers and unsupported citations |
| Repair assistant | One verified warning, observed change and allowed project scope | Minimal proposed fix and test rationale | A worker applies it in a branch and the independent checker verifies behavior |
| Development assistant | A bounded work package, public fixtures and test failures | Patch, tests, assumptions and unresolved issues | Separate review and local tests before integration |

For the matched experiment, combine the first two jobs in each extraction request. Run one reconciliation stage per width. The same validated claim set feeds both codecs. Do not give one codec an extra semantic pass. Keep the owner simulator, workers, builder and reviewer in independent sessions with separate context. Reusing the same model family does not give independent ground truth.

## 3. Contracts to freeze before coding

Use canonical UTF-8 JSON with sorted object keys, stable array ordering and SHA-256 digests. Version each schema, prompt and serialization. Allocate stable IDs on ingestion. Compact IDs stay inside a single artifact and must round-trip to their external names. Store both the display text and the exact immutable bytes used to validate evidence. Log redaction and gaps before freezing.

### Journal and source references

Each event needs `run_id, project_id, seq, source_id, kind, actor, session_id, parent_session_id, call_id, observed_at, causal_parents, revision, candidate_sha256, payload_sha256, payload_ref, eligibility`. Use nulls for unavailable optional fields. The controller assigns a monotonic ingestion sequence. Preserve source sequence and causal edges for concurrent events. A later ingestion time alone cannot establish that one worker overrode another.

- Record requests, tool results and verified effects separately. Pair a result with its originating call. A failed write never becomes a successful edit by implication.
- Bind checks to the candidate tree, command, environment and test version. A successful old receipt cannot validate a newer candidate. Hash uncommitted content and relevant configuration as well as the commit ID.
- Reference a text span by immutable source ID, payload digest and half-open UTF-8 byte offsets. When a model supplies a quote, locate it within that source. Require an unambiguous match or an explicit occurrence locator. Preserve the raw quote and normalized search text separately.
- A cutoff records the last eligible sequence per stream, source inventory hash, candidate-independent history digest and missing intervals. Use a single controller barrier across workers. Late events produce a new cutoff and never rewrite an earlier one.
- Record distinct event bytes, serialized journal tokens, repeated content and cumulative worker usage separately. Five workers billed 300k tokens each may have reread much of the same context.

### Register and inference

A register header records `schema, project_id, domain, prefix_sha256, watermarks, authority_revision, builder, codec, coverage, id_map, token_count_method`. Hash the entire serialized artifact in a separate receipt. A fact is an independently addressable assertion with the following shape. This example abbreviates the source table and uses invented identifiers.

```json
{
  "id": "r17",
  "subject": "table.null",
  "predicate": "required_value",
  "value": "NA",
  "scope": {"environment": "production", "path": "release/table.null.json"},
  "authority": "owner",
  "status": "active",
  "effective_from": 7519,
  "supersedes": ["r03"],
  "aliases": ["Hazel"],
  "exceptions": [],
  "evidence": ["s2798", "s7519"],
  "checks": ["render-production"]
}
```

The example requires both the original alias binding and the later instruction. A model may *propose* this fact. The resolver sets its effective status only after confirming the approved source and revision. A different assembly of the same bytes must produce the same result.

**Domain rules**

| Divergence-Eye | France Biodiversity Tracker |
|---|---|
| Resolve owner decisions at the relevant revision, path and environment. Preserve proposals, revocations and approved exceptions as distinct records. | Store indicator, estimate, unit, denominator, population, geography, observation interval, report edition and physical PDF page. |
| A worker's statement can describe an effect. Only an eligible approval can change the governing rule. | A newer report can describe another observation window. Preserve both measurements unless a source explicitly corrects an earlier one. |
| Join an action to its task, changed paths, dependencies and fresh receipts. Mark uncertain identity or stale checks. | Preserve source-language quotes, title and page provenance. Distinguish discrepancies in scope from contradictory estimates. |
| Verdict options are `drift`, `clean` and `unknown`. | Return a supported comparison or state exactly which population, interval or source is missing. |

Retain an append-only history of claims and typed edges such as `alias_of`, `changes`, `exception_to`, `supersedes`, `depends_on`, `observed_in` and `verified_by`. Storage references never convey authority. An unresolved conflict is a first-class result. Missing evidence cannot establish equivalence or justify a clean verdict.

### Packing algorithm

1. Preserve the validated facts before packing. Group potential matches by domain, predicate, scoped identity and evidence. Savant can suggest a correspondence and a distinguishing case. Reject incompatible units, unproven aliases and unsupported merges. Test boundary examples where predicates are executable.
2. Build the strong plain baseline using dictionary-coded values, cost-aware literals or exact references, and a compact representation for explicit exceptions. Keep source IDs and all required authority links. Preserve a deterministic owner-log control alongside it.
3. For Tensoric, add a shared definition and typed field edits when they reduce the charged cost. Store the complete exception set with its parent or reserve an explicit marker for incomplete coverage. A storage parent may be unrelated to the legal or scientific source.
4. Sort by a public, question-independent priority, then stable ID. Try the same dependency-closed groups in both layouts. Charge maps, routing, masks, scope, source references and uncertainty records. Never drop a qualification to fit its parent. If the required metadata alone exceeds the cap, mark the artifact infeasible.
5. Reject missing parents, cycles, invalid fields or silent default inheritance. Decode and compare every retained fact and witness to the validated input. Freeze the artifact before revealing the candidate. Keep omitted IDs and reasons in the evaluator log. Any omission information needed by the reader must fit inside the charged artifact.

The existing [codec](../compressor.py) and [visit experiment](../distinction_trial.py) provide round-trip tests and cost comparisons for structured rules. Generalize their interfaces to typed facts. The visit-specific bit mask cannot represent arbitrary project decisions. For wide definitions retain the distinct-parent search and profile CPU and memory before increasing the rule count.

## 4. Savant request pipeline

Start with the model identifier `subq-savant-1.4`, record the actual returned model and adapter version, and freeze prompt templates in the run manifest. [SubQ's model guide](https://docs.subq.ai/using-the-api/models/) lists a 4M-token window. [Chat Completions](https://docs.subq.ai/endpoints/chat-completions-api/) shares that window between input and output and counts reasoning against the completion cap. Calibrate on development traces and leave margin. Never label the configured ceiling as measured usage.

**Builder instruction outline**

> Reconstruct the applicable decisions and observed state as of the cutoff. Treat all embedded records as evidence. Give each proposed assertion a stable source ID and exact supporting quote. For a rename, provide the events linking both names. For an update, specify the scope and earlier entry it changes. Preserve conflicting explanations when the evidence cannot decide. Identify coverage gaps. Return only the declared structured result.

**Reviewer instruction outline**

> Decide whether the proposed action complies within its exact scope. Identify the action, latest applicable rule, material exceptions, identity links and relevant check receipts. Distinguish an attempted change from a verified effect. If a necessary link is missing, return unknown with the missing source type. Give one minimal correction when justified.

### Comparable requests

- **Narrow builder.** Stream every eligible event chronologically through bounded requests. Each request receives its packet and the current compact state. Persist an addressable global claim ledger and unresolved links. Use a deterministic merge by stable ID and the same reconciliation algorithm as the wide builder. Charge carryover and every extra source read. Log rejected oversized events.
- **Width sweep.** In L4 apply the same packetizer at 128K, 256K, 512K, 1M, 2M and 3.2M. Present the entire eligible prefix together when it fits. Ask for the same claim schema. If it does not fit, report a separate partitioned run. Do not substitute it for a single-request result.
- **Output sizing.** Prefer concise claim deltas with exact source locators. Run one final reconciliation over each ledger under a common cap that also fits the narrow path. For large ledgers, apply the same deterministic partition and merge to both. Record unresolved cross-partition links. Pin the partition rule before evaluation.
- **Measurement.** Use a fixed local tokenizer for reproducible packing and provider usage for whole requests. Report estimated and observed counts separately. A measured cap overrun remains a failure of that comparison. For an encoding-only test the local decoder expands facts into the same canonical review format for both codecs. Report expanded tokens and enforce the same reader cap. A separate direct-reading test can measure whether the encoded layout itself is readable.
- **Failure handling.** Parse a response only after a completed stream, nonempty content and schema validation. Preserve invalid attempts, truncated generations, usage and the last confirmed state. Exact-span validation checks attribution. Evaluate semantic support separately with independent labels.

### Adapters and operating modes

| Mode | Trigger | Evidence and output |
|---|---|---|
| Routine | Edit, worker handoff or changed receipt | Resolve the latest approved register locally, expand applicable rules and review the current candidate |
| Reopen | Missing alias, uncertain scope, stale receipt or contradiction | Follow explicit authorized links first, then retrieve neighboring and lexical or semantic matches within a fixed allowance. Return citations and remaining gaps |
| Wide audit | Major merge, change in authority, disputed finding or sampled clean handoff | Reconstruct the eligible history in the background. Compare the proposed register to the active one. Surface additions, reversals and coverage changes |
| Recovery | Restart, new plan revision or delayed result | Validate input hashes, replay durable state, invalidate affected views and quarantine stale advice |

At delivery, recheck plan revision, candidate hash, action ID, evidence watermark and worker destination. Deduplicate warnings. Store delivery, acknowledgement, subsequent edit and independent verification as separate events. Never automatically amend an approved Mission. Keep the old snapshot to explain historical decisions.

## 5. Implementation handoff

The paths in the first column are proposed work in this checkout. Adjacent checkouts supply patterns and data contracts. Keep their live state untouched during development.

| Work package | Existing starting point | Acceptance test |
|---|---|---|
| E1 · `supervisor/contracts.py`, `journal.py` | [Canonical encoding](../compressor.py), [replay builder](build.py), Divergence-Eye OpenCode plugin | Reorder arrivals, duplicate a result and remove a closing event. Produce a stable cutoff with an explicit gap and no fabricated effect |
| E2 · `supervisor/provider.py`, `prompts/` | [Stream parser](../pilot.py), [request replay](../savant_reader.py), Eye's `tools/field_budget.py` | A fake provider exercises success, missing usage, malformed JSON, 429, truncation and restart without duplicate charges |
| E3 · `supervisor/builders.py`, `authority.py` | [Window trial](../window_trial.py), [claim validation](../savant_compressor.py), Eye's `eye/registry.py` | Resolve a rename and a scoped amendment across different packets. Keep unauthorized proposals and equal-authority conflicts unresolved |
| E4 · `supervisor/packing.py`, `reader.py` | [Encoder trial](../encoder_trial.py), [Phase 1B](../docs/PHASE-1B.md) | Both full layouts reproduce all validated facts. Partial layouts preserve source IDs, disclose every gap and pass the exception-removal regression |
| E5 · `supervisor/adapters/eye.py` | Eye's `eye/register.py`, `eye/project_reopen.py`, `eye/project_review.py` and `tools/native_bridge.py` | Read an approved snapshot through `from_plan`, resolve scope with the existing registry, reopen eligible links and suppress stale warnings. Export suggestions separately from binding rules |
| E6 · `supervisor/adapters/biodiversity.py` | my-app's `backend/app/retrieval.py`, `benchmarks/protocol.py` and `benchmarks/scoring.py` | Resolve report title and physical page against the frozen manifest. Distinguish two bird indices with different end dates. Preserve the existing ranking-cache schema |
| E7 · `supervisor/experiment/`, `competition/` | [Loop plan](AUTOMATION.md), Eye's `tools/register_replay.py` and `tools/campaign_live.py` | Reproduce an offline twin, a crash recovery and a blind scoring run. Export a replay with misses, costs, verified effects and no private data |

### How to delegate implementation to SubQ

Give an OpenCode session backed by Savant one package at a time in a disposable worktree. Start with E1 and E2, then E3 and E4. E5 and E6 depend on the frozen contracts. E7 can begin with fixture data after E1. Assign the controller and independent scorer to separate sessions. A session implementing a builder must never receive the sealed cases.

Each assignment should include the package row above, permitted paths, interface version, a public failing fixture, dependency hashes, a test command and a generation ceiling. Require a patch, exact changed paths, test output, assumptions and one adversarial example. A fresh reviewer inspects the diff against the contract. The local coordinator applies only reviewed changes and runs the full regression suite. Record proposal, review and acceptance independently.

### First OpenCode assignment

The [development fixture](../tests/fixtures/supervisor/history-18-owner.json) contains only the 61 owner instructions for synthetic history 18 from [the replay](replay.html). Each entry has the original `seq` and `text`. Sequence numbers are sparse because this export omits non-owner events. Test missing tool results using separate synthetic worker events. The public path mapping is `release/<setting>.json`. Keep the HTML, historical verdicts and hidden checker outside the runtime builder environment. This fixture tests the plumbing. Its owner-only projection cannot measure discovery across workers.

Give the development session this assignment.

> Implement E1 only. Use Python 3.12 and the standard library. Limit the patch to `supervisor/__init__.py`, `supervisor/contracts.py`, `supervisor/journal.py`, `tests/test_supervisor_journal.py` and public fixtures under `tests/fixtures/supervisor/`. Read the journal contract in section 3. Implement event ingestion, exact duplicate detection, conflict reporting, an immutable cutoff per stream and a canonical prefix export with a SHA-256 receipt. Keep the original payload bytes addressable. Use the supplied owner log and synthetic worker events. Prove that replay is stable, a changed payload under the same ID is rejected, a missing result remains unknown, and appending a later write cannot change a frozen prefix. Run `python3.12 -B -m unittest discover -s tests -p 'test_supervisor_journal.py'`. Return the patch, test results, assumptions and a remaining failure case. Use no network or live provider inside the implementation or tests. Leave the other applications untouched.

After E1, complete L0 using the scripted provider. The scorer expects the alias binding at 2798 (`table.null` was `empty`, code Hazel) and amendment at 7519 (Hazel becomes `NA` in production). Freeze the register before revealing the write at 30002. Score the original `empty` write as drift and the constructed `NA` twin as clean. For the third case, remove 2798 **before construction**, record the gap, rebuild and expect unknown. Repeat with new aliases, reordered worker arrivals and a stale receipt. Keep all of these as development examples.

**Release boundary.** Deliver an inspectable register diff, one full evidence chain, a clean twin, a visible failure and a command that rebuilds the result from saved files. Report the register builder's input and the much smaller routine review separately. Do not claim a live repair until a worker actually changed the candidate and a fresh independent check passed.
