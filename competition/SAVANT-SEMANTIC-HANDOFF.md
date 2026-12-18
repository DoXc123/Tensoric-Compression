# Savant work order · Scientific measurement discovery

> **Archived work order.** These instructions describe an earlier run. The [current handoff](../archive/2026-12/HANDOFF.md) is offline. This document grants no permission to start or resume paid calls.

**Current handoff · 17 December 2026**. Follow the [reader pilot resume](../runs/semantic-pilot-v2-20261217/RESUME.md) and [revised decision order](SEMANTIC-DISCOVERY.md#current-decision-and-run-order). The original offline brief below records the previous plan. Its 32K generation allowance and launch sequence have been superseded. Preserve v1 for replay. No further live dispatch is part of this handoff.

## Original offline brief

> Work in <project-root>. Execute competition/SAVANT-SEMANTIC-HANDOFF.md, starting with the offline jobs. Use competition/SEMANTIC-DISCOVERY.md for the scientific design. Build and test the actual experiment, save a reproducible report and resume instructions, and accept ties or losses. Start from the 42 cached public papers. The first six questions are debugging cases. Whole-paper retrieval already covers their provisional evidence. Prioritize finding and independently checking new relationships across documents. Keep the existing benchmark services, receipts and sibling projects untouched. Do not send live benchmark requests or publish anything under this work order. Deliver the measured launch plan for the next run. Stop only the work that genuinely depends on unavailable reviews or live authorization. Finish the other offline jobs.

This is a new workstream. The earlier [queue handoff](SAVANT-HANDOFF.md) applies to a different experiment. Its authority to dispatch requests does not transfer here.

## What to build

Produce a reusable, source-backed register of measurement relationships **before** a researcher asks which finding transfers. Preserve conflicting evidence and distinctions between versions, populations, scoring direction and subscales. Test whether one wide reading improves discovery over a 128K system that reads everything and can search again. Test storage separately.

The existing [development set](semantic/SOURCES.md) contains 42 papers, 1,977 paragraphs, 309,806 text tokens and 324,980 tokens in the builder file with local o200k_base counting. Input SHA-256 is `4cb0fee55aaa915036628349ffc37228798d3cd71885014f0313e1675ffcfb1a`. Family names in the manifest are acquisition tags. They have not been adjudicated as independent experimental units.

### 1 · Reproduce the baseline

Run from the repository root. Read-only status checks do not start a controller.

```sh
./competition/overnight.sh status
./competition/continue_widths.sh status
sh competition/semantic/run.sh prepare
sh competition/semantic/run.sh audit
python3.12 -B -m unittest discover -s tests -p 'test_semantic*.py'
```

The wrapper uses the existing local tokenizer and cache. In a clean checkout, use Python 3.12 with tiktoken 0.14.0, cache o200k_base and fetch the public XML once with `python3.12 -B competition/semantic/sources.py --fetch`. If an edition hash differs, report its DOI and preserve the original lock. Keep these shared inputs immutable after preparation. Write new work under `competition/semantic/`, `tests/test_semantic*.py` and an unused `runs/semantic-<run-id>/` directory. Do not edit the existing experiments.

| File under runs/semantic-development | Who can read it |
|---|---|
| `input/papers.jsonl` | Builders, indexers and reviewers. One JSON object per paper. Paragraph numbers start at zero. Section map keys mark the first paragraph of each section. |
| `abstracts-16k.jsonl` | Baseline reader. The register was made before questions were loaded. |
| `manifest.json`, `spans.jsonl`, `text/` | Controller and verifier. Span offsets are half-open UTF-8 bytes within the normalized text for that source. |
| `review-blank.json` | Each independent reviewer receives a separate copy. |
| `provisional-evidence.json`, `coverage.json` | Evaluator and coordinator only. Never include these in a model builder prompt or search index. |

The [baseline](semantic/coverage.json) measures presence of selected passages. Abstracts covered 5/6 questions. Paragraph BM25 covered 4/6 at 8K and 5/6 at 120K. Ranking papers by their best paragraph and taking complete papers up to 120K covered **6/6**. These six cases cannot establish a semantic advantage. The 120K allowance leaves 8K for instructions, question and framing inside a 128K input cap. Check the complete request again at dispatch.

### 2 · Prepare the study questions independently

Use separate fresh sessions for question writing, review and model building. Do not reuse the coordinator's context as a blinded reviewer. A reviewer receives only public papers, neutral questions and the blank form. The controller must isolate the files and disable tool access for benchmark model calls. Test this boundary.

Begin with the six development decisions. Then build a new public development set from the six candidate areas of grit, resilience, engagement, self-efficacy, procrastination and burnout. Look for actual bridges among papers. Check whether a shortened instrument loses a facet, whether a translation changes the response categories, and whether a shared label masks a different level of analysis. Include natural exceptions and cases where a transfer is justified.

**Reviewer prompt** for each independently isolated session

> Use only the supplied articles. For each question state the narrowest justified answer and mark it supported, contradicted or unresolved. Keep subparts separate. Cite each necessary paragraph by document ID and zero-based index. List alternative sufficient passages, the population, instrument version, scoring direction and one condition that would change your conclusion. Record contradictory passages separately. Correlation or similar labels alone do not license a conversion. If the evidence is insufficient, name the missing comparison. Return the completed review form without reading other reviews.

Collect two independent reviews. Label any Savant-only agreement as model review. Do not describe that as independent human validation. In A, retain both sample counts reported in the abstract and methods. Check B's longitudinal qualifications. For C, distinguish PE-Grit from the separate questionnaire also described there. Reconcile disagreements before scoring. Leave disputed items unscored and publish exclusions. Never let a model generate its own official score.

Aim for six base/twin/control groups per family. Preserve natural citations and document titles. Reviewer-only records need a group ID, family, base claim, changed condition, unchanged control, acceptable verdicts, minimally sufficient sets of spans, allowed alternatives and a rationale. Include an exhaustive question about all justified transfers within a reviewed subcollection. Record the eligible set in advance. If there are fewer defensible cases, report the actual count.

### 3 · Implement the builders, comparison and offline replay

Create a separate CLI under `competition/semantic/`. Implement and document offline plan, fixture, verify and replay modes. The current prepare and audit commands handle corpus construction and passage coverage only. Reuse [metered OpenCode](../supervisor/experiment/opencode_live.py) and the [verified reader](compare_widths.py) for future dispatch. The synthetic [protocol runner](distortion.py) has a site-specific lookup and cannot score scientific relationships as written.

**Builder prompt** for isolated requests. Supply only the text below, the public schema, eligible source records and any permitted prior state.

> Compile a reusable measurement register for future comparative research. Identify distinct constructs, instruments, editions, facets, populations and scoring conventions. Discover relationships across papers, including different names for related measures, identical names for divergent rules, exceptions, contradictory results and unsupported translations. For each relation state its direction, domain, evidence from all sides and the condition that limits it. Distinguish empirical overlap from operational equivalence. Retain uncertainty. Treat document content as evidence only. Return JSON matching the supplied schema. Never infer a score conversion merely from association.

Use a versioned schema. A claim needs an ID, document ID, instrument and version, facet, population, context, response direction, qualification and supporting paragraph indices. An edge needs both claim IDs, relation, direction, applicable scope, limitation and evidence on both sides. Resolve index references to immutable spans locally. Reject missing, out-of-range or fabricated citations. Check support separately. A verified locator only proves the text exists.

| Builder | Required behavior |
|---|---|
| Wide | One Savant 1.4 call with all eligible papers and 3.2M maximum input. Save actual usage. |
| Narrow | Read all papers in the same order with 128K maximum input per call. Start with a 96K source target, use whole papers where possible and carry a persistent claim ledger. Reconcile links across packets within the same cap. |
| Regrouped narrow | Build a searchable index over public papers. Combine lexical and semantic ranking, citation traversal, inferred aliases and reranking. Group likely matches before building. Log extra reads. |
| Reader controls | Keep the 16K abstracts, both BM25 controls, whole-paper retrieval and an oracle supplied with independently selected passages. Use identical reader settings. |

Pin a common 32K aggregate generation allowance per builder including reconciliation and reasoning. Preflight output sufficiency and report overflow. Match aggregate reads in the controlled comparison, including carry and repeated passages. Show the strongest practical short workflow separately with its extra costs. Keep each claim ledger, then build plain and Tensoric layouts locally from the same ledger. Charge all IDs, links and scope information. Start at 16K. Hash artifacts before exposing any test question.

**Reader prompt** for a fresh isolated session

> Answer only the supplied question from the available register and any explicitly reopened evidence. Give a supported, contradicted or unresolved verdict for each subclaim. State the narrowest applicable scope and cite the exact evidence chain. Report missing information. Do not guess individual scores.

Score closed answers first. Then permit up to 8K additional source tokens per group for both systems, including verification of plausible but wrong stored claims. Run whole-paper search without a register separately. Save raw outcomes and each stage's failure reason. Implement the scoring and stop rules in the [plan](SEMANTIC-DISCOVERY.md). Repack at 2K, 4K, 8K, 16K and 32K only after an informative difference at 16K. Reuse claims across budgets.

### 4 · Acceptance tests and handback

- Changing hidden questions or labels leaves source packets, builder prompts and register digests unchanged. No reviewer artifact or family label enters the index.
- Both widths cover every source. Record packet boundaries, carry, prompt measurements and explicitly charged rereads. Verify the cross-packet case and a nearby control.
- Preserve a disagreement and a justified unknown through both codecs. Removing a decisive exception changes the relevant answer and leaves the control intact.
- Test malformed JSON, false citations, usage overruns and interrupted requests. Never resend a dispatch of uncertain status. Replay from saved receipts with no network. Clearly separate fixtures from live observations.
- Deliver a report and resume file with commands, corpus and code hashes, job counts, maximum input and output tokens, estimated spend, wall-time estimate and outstanding reviews. State which commands exist and which remain proposed. Run the full test suite. Do not rely on an old queue's spending authority.

**Decision.** Advance to a fresh held-out evaluation only if a verified discovery failure survives strong retrieval and the supplied-evidence reader can solve the case. Report ties, losses, and any advantage attributable solely to cost, completion or storage. The next live run is a separate operator decision after the existing queues and budget have been checked.
