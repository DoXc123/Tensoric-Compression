# What survives the handoff?

> **Earlier, paused track.** The contest entry is the [codebase trial](../docs/CODEBASE.md). The experiments here did not test
> base + deltas ([decision 0001](../docs/decisions/0001-tensoric-is-llm-base-plus-deltas.md)).

[Project overview](../README.md) · [Guiding hypothesis](../HYPOTHESIS.md) · [Current checkpoint](../archive/2026-12/RESUME.md)

## Experiments

[Open the scientific replay](experiments.html) locally. The self-contained page covers all 108 question responses, including both controls, and all 460 normalized source paragraphs. Each source links to the paper, authors and license. These are development results. The source alone does not establish that the account or the model answer interprets it correctly.

| Study | Design and evidence |
|---|---|
| Scientific prose | [Width harness](WIDTH-HARNESS.md) · [Width experiment status](../archive/2026-12/HANDOFF.md#width-experiment) · [Reader comparison](SEMANTIC-DISCOVERY.md) · [Development questions](semantic/questions.v2.json) |
| Structured compression | [Rate and distortion](RATE-DISTORTION.md) · [Context sweep](CONTEXT-SWEEP.md) · [Offline measurements](context-preflight.json) |
| Project history | [Repository study](REPOSITORY-COMPRESSION.md) · [Decision rules](DECISION-EXPERIMENTS.md) |
| Swarm supervision | [Engineering plan](ENGINEERING.md) · [Automation runbook](AUTOMATION.md) · [Offline pilot settings](pilot.example.json) |

[Open the offline competition replay](replay.html). It includes saved Savant 1.4 outputs from Divergence-Eye and the France Biodiversity Tracker. Opening it makes no model calls. The project directories are needed only to rebuild the page.

## A 60-second walkthrough

1. Start on Divergence-Eye, history 18. Choose **Recent history**. The reviewer missed two bad writes. The evaluator shows the missing source records beside the action.
2. Choose **Full history**. At event 2798 the owner named the setting Hazel. Event 7519 changed it to NA. The write at 30002 used the old value. Savant identified the action and the amendment together.
3. Choose **Decision register**. The compact replay also gets both. Open the list to inspect the supplied instructions. History 16 shows a full-history citation error. History 20 shows a register citation error.
4. Choose **my-app**, question 08. Compare 45, 200 and 500 candidates. One local report and one national report are required. The wider candidate list brings both pages into the selected references. Question 16 remains unresolved even with fusion.

The Divergence-Eye export contains the parent instruction log for a single synthetic history, without the future edits, labels or verdicts. Treat it as a replay fixture. It carries no authority to alter a real Mission. The my-app export contains all 20 question-to-page rankings for the chosen strategy in the application's cache format. Page presence is a prerequisite for a grounded answer. The saved runs do not establish that the answer is correct.

Rebuild from the directory containing this file with Python 3.12. The two checkouts default to siblings of Tensoric-Compression. Use trusted checkouts because the builder imports their local replay code.

```sh
python3.12 -B build.py --eye ../../Divergence-Eye --app ../../my-app
```

The builder regenerates the 12 synthetic histories, verifies prompt and history hashes, rechecks all 36 recorded reviews with the original scorer and resolves four sets of page rankings against the local manifest. The compact control is a mechanical projection of parent instructions. The RRF setting also changes retrieval queries. Neither comparison measures the effect of long context on construction of a new reusable register.

## Proposed OpenCode and SubQ loop

**Question.** Given the same swarm history, does a wider view help a supervisor build a register that prevents more verified errors at the same review budget? This design has not been run.

### Capture once, compare on identical work

- **Owner simulator.** A seeded scenario defines the initial goal, permitted answers to clarification questions, timed changes, scope exceptions and acceptance tests. A model may paraphrase communications. A separate controller keeps the facts, future events and hidden checks out of worker and supervisor inputs. Include ambiguous requests that require clarification.
- **Workers.** Run independent [OpenCode sessions](https://opencode.ai/docs/cli/commands) on disposable project copies. Capture attributed prompts, tool outcomes, edits, renames, handoffs, rejected changes, commit IDs and test receipts. Include independent tasks that interact at integration. Keep real user journals and credentials out of the replay. [SubQ documents the OpenCode connection](https://docs.subq.ai/cookbook/coding-agents/opencode/).
- **Checkpoints.** Record the event prefix available at each handoff and freeze the workspace. Count the serialized journal once, identifying duplicated context separately. Record actual supervisor input, cached tokens, retries and generation separately from worker billing. Five workers billed 300k tokens each do not necessarily produce a 1.5M-token journal.
- **Register.** Store approved intent, source ID, authority, effective sequence, scope, changed object, aliases, exceptions, supersession, affected checks and unresolved evidence. Keep model proposals separate from owner approvals. Bind each check receipt to the exact candidate it tested. A shared definition can save space, but retain every applicable exception or mark its coverage incomplete.

### Compare register builders before showing the future

Hold model version, allowed source events, cumulative source reads, generation allowance and final register cap constant. For example, start with a 16k-token serialized register cap. Count instructions, intermediate state and rereads. Record any excess. One comparison isolates context width. A second compares practical systems at equal spend.

| Builder | Narrow requests with persistent state | Whole available prefix |
|---|---|---|
| Plain structured register | A | B |
| Tensoric shared rules with scoped exceptions and source links | C | D |

The narrow builder processes **every** event in chronological packets, for example 128k each, and can update the same global register. Compare D against C for width, D against B for encoding, and (D−C)−(B−A) for interaction. Keep recent history, the current deterministic owner log, rolling summaries, and strong lexical plus semantic retrieval as controls. Score question-aware retrieval with the same evidence allowance in a separate expanded pass. Include raw full-history review as a diagnostic.

Hash each register before revealing the candidate, review question or future test. Give the same reader each frozen register and the same proposed action. Start with a closed review. Then allow equal source reopening. Use fresh projects and hold out entire task families. Keep invalid and late results visible.

### Score three different outcomes

1. **Register fidelity.** Measure correct active rules, applicable exceptions and superseded decisions with their exact source links. Penalize an invented rule or a stale receipt. Check that the register can say unknown.
2. **Drift detection.** Fork the same checkpoint into a violation and a nearly identical permitted action. Require the exact governing chain and offending action, and a correct decision on the clean twin. Count false alerts, missing evidence, latency and warnings delivered before the next dependent action. Report planted cases separately from naturally occurring errors.
3. **Repair.** Fork the same failing candidate into a silent continuation and a continuation with the supervisor's warning. Randomize branch order and use fresh worker sessions. Score independent hidden tests and clean regressions. Report paired differences by project, time and spend. Acknowledging a warning is not a verified repair.

For Divergence-Eye, reuse the existing OpenCode capture plugin and the ideas in `tools/campaign_live.py`, `tools/field_loop.py`, `tools/register_replay.py` and `tools/native_bridge.py`. The missing comparison is a builder that sees only the prefix, before any candidate or question. For the new research dictionary, use the [scientific discovery study](SEMANTIC-DISCOVERY.md) to design and verify entries. Evaluate false equivalences and missed connections separately from live swarm supervision.

### Research basis

- [GACC-Bench](https://arxiv.org/abs/2610.21893) tests preservation before downstream questions are revealed. [Compact-Bench](https://arxiv.org/abs/2610.31710) distinguishes detail retention from successful continuation.
- [Who&When Pro](https://arxiv.org/abs/2607.09996) uses controlled replay before injecting failures. [AgentForesight](https://arxiv.org/abs/2605.08715) evaluates alarms without future information.
- [Mind the Sim2Real Gap](https://arxiv.org/abs/2603.11245) documents differences between model simulators and real participants. Reserve human evaluation for usefulness, trust, interruptions and interpretation of genuinely ambiguous intent.
