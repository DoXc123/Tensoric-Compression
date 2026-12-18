# Roadmap

18 December 2026 · Research sequence and evidence requirements

## Current direction

The [pre-run assessment](STATUS-2026-12-18.md) covers the structured sweep and early science pilots. In the [SubQ harness](../competition/WIDTH-HARNESS.md), drafting passed but final account length and formatting limited the comparison. See the [revision history](../RESUME.md#current-status) and [revision 3 report](../runs/width-harness-v3-20261218/REPORT.md). The central width question remains open.

**First priority for funding evidence.** [Measure the effect of context width](CONTEXT-WIDTH.md) on Tensoric compression with the same model, corpus and final token budget. Use the small science pilot for feasibility, then measure the 200K versus 2M comparison on real history. Keep the structured position diagnostic secondary. The position pilot remains paused.

1. **Tensoric Compression.** Run the [unstructured history comparison](../competition/REPOSITORY-COMPRESSION.md). Test whether a wider view lets an LLM preserve structure, disagreements and conditional relationships in less space. Scale beyond one window and measure the losses when accounts are combined.
2. **Divergence-Eye.** Integrate the compression into live swarm supervision. Compare drift, misalignment, tool-call errors and other failures against the independent baseline, including false alerts and time to intervention.
3. **Research dictionary.** Use Divergence-Eye to build the new submission replacing my-app. Start with a single field and let researchers trace a word to its distinct meanings and related terms, the conditions under which they coincide or disagree, and the original evidence. Test both sides of the jingle–jangle problem.

## Earlier experiments

**Stage 4 is underway.** The [Phase 1B comparison](PHASE-1B.md) measured differential encoding under fixed byte and token budgets. Follow the [next experiments](NEXT-STEPS.md) to test competing amendments and measure local reference resolution. The full window-width experiment still needs matched source and final token budgets on large, independently scored extractions. [Scale results and replay](LARGE-CONTEXT.md)

## Live WCAG pilot

Savant matched all three profiles and all three source quotes. Full, exact and differential artifacts each passed 21/21 checks. The request used 549 prompt tokens and 2,150 completion tokens. [Pilot](SAVANT-FINDINGS.md#real-source-pilot) · [Live report](../runs/wcag-pilot/continuation/live-report.json)

## Build and test retrieval

The [offline run](../runs/retrieval-pilot/report.json) uses a frozen [synthetic packet](../examples/retrieval-sources.json), [retained profiles](../examples/retrieval-profiles.json) and [answer key](../examples/retrieval-reference.json). The closed artifact carries the study and cohort IDs, edition and aliases. Its pilot deadline for F is missing. An obsolete edition and the regular cohort both give 24 hours. Passage D5 gives 48 hours for the current pilot cohort. Study M's current supplement supplies no deadline.

The reader requests the missing deadline when a question depends on it. Scoped retrieval uses the study, edition and cohort and prioritizes the measure's aliases. The document-order baseline takes an ID or alias match in packet order. The same reader checks scope, parses the fixed deadline sentence form and attaches the exact supporting span. Each expanded arm gets the same cap of 13 whitespace-delimited source tokens per question. Index metadata is supplied and measured separately at 931 bytes.

| Reader | Correct with sources | Answers recovered | Expected unknowns | Wrong-scope passages read | Extra source tokens |
|---|---:|---:|---:|---:|---:|
| Closed | 5/10 | 0 | 3/3 | 0 | 0 |
| Scoped retrieval | 10/10 | 5 | 3/3 | 0 | 91 |
| Document order | 5/10 | 0 | 3/3 | 7 | 91 |
| Oracle passage | 10/10 | 5 | 3/3 | 0 | 65 |

No arm cited a wrong-scope passage or concluded false equivalence. With a 141-token allowance per question, document order also scored 10/10. The packet order, scope labels and 13-token allowance were chosen for this development case. It measures the effect of supplied scope and aliases with a deterministic reader. The [held-out window comparison](PROTOCOL.md#3--isolate-the-two-mechanisms) still needs an archive and live model runs. The [WCAG offline check](SAVANT-FINDINGS.md#real-source-pilot) produced the identical saved report.

The authored development split selected a 64-token cap for whole-record retrieval. The held-out manifest fixes the order seed, ranking implementation and cap. The staged clauses yielded 1,584/1,584 with both lexical and scoped lookup in each order. [Frozen settings](../runs/retrieval-archive/heldout-manifest.json) · [Staged results](../runs/retrieval-archive/report-1939e8e42bbe5b0f20707bb016db6a6023b2e78086c1adc8e7d529f66c5ba30e.json) · [Retrieval plan](RETRIEVAL-PLAN.md)

### Held-out authored archive

The 432 held-out records cover 24 families. The benchmark masks each pilot deadline before questions are shown. At the frozen cap of 64 additional whitespace-delimited tokens per question, the reader must locate a bulletin, verify its study and cohort, and cite the source. All five arms preserved 96 expected unknowns in each order. The author was given the exact scoring clauses to preserve. The reader uses that clause pattern to verify authority and scope. [Held-out results](../runs/retrieval-archive/report-b553ff3c48d438e3b3a6df1dff6ad240a811969e7aea48ff4eb31af1f6e5cdc4.json)

| Reader | Shuffled | Reversed | Paired groups in each order |
|---|---:|---:|---:|
| Closed | 1,296/1,584 | 1,296/1,584 | 96/144 |
| Document order | 1,302/1,584 | 1,296/1,584 | 96/144 |
| Lexical | 1,452/1,584 | 1,452/1,584 | 122/144 |
| Scoped | 1,584/1,584 | 1,584/1,584 | 144/144 |
| Oracle | 1,584/1,584 | 1,584/1,584 | 144/144 |

Batch three exhausted its first 8,192-token authoring allowance. A single retry with 16,384 tokens completed. The authoring retry option changed the archive script after the retrieval manifest was saved. The evaluation key, ranking, reader, segmentation and cap match the original run. Replaying the staged clauses reproduced the frozen result byte for byte. All nine completed or capped authoring requests reported 83,467 tokens in total. [Authoring replay](../runs/savant-archive/reports/replay-a73d1a402fa84c8c0d0c3e50ea2319e18c49bfbb4c29e560d428f9e969282c48.json)

## What we have established locally

| Evidence | What it supports | Open question |
|---|---|---|
| [Integrated v0.2](V0.2.md) | Six layouts preserve every development answer. Differential rules use 32 fewer bytes than exact deduplication. | How much does factoring save on related prose? |
| [Live Savant reader trial](../RESUME.md) | Savant answered all 34 questions from differential artifacts. Stepwise translation recovered five chain answers lost in the direct trial. | Does the pattern replicate with more cases and repeated requests? |
| [Live source extraction](../README.md#savant-from-source-prose) | Savant emits normalized claims with quotes. One fixed codec compares full, exact and differential storage, and a deterministic reader checks the answers. | Can the extractor preserve genuine ambiguities and conflicting source authority? |
| [Binary encoder](../README.md) | Repeated measurements can share storage while rare exceptions require explicit corrections. | Does factoring prose still save space once we count links and evidence? |
| [Relational models](RELATIONAL-MODELS.md) | Complementary views can break symmetries. A consistent but wrong interpretation can survive every internal check. | Which independently sourced observations resolve semantic ambiguity? |
| [Higher-order tests](HIGHER-ORDER.md) | Pairwise counts can erase a joint effect. Required anchors depend on the questions. | Can a compressor recognize which joint facts to retain before seeing the questions? |
| [Geometry sweep](GEOMETRY.md) | Across 23 synthetic trees, shorter paths predicted better decoding by two small neural readers. | Does this survive partial, directed relationships in scientific language? |

## Research sequence

| Stage | Status | Decision before proceeding |
|---|---|---|
| 1 · Integrated offline test | Development milestone complete. All six layouts scored 1,635/1,635. | Verify that removing an anchor creates the predicted ambiguity. |
| 2 · Savant as reader | Initial live trial complete. Differential scored 34/34. The chain scored 29/34 directly and 34/34 stepwise. | Use the observed amendment misses when designing larger reader trials. |
| 3 · Savant as compressor | The live WCAG check scored 21/21 and the 108-record development extraction scored 396/396. | Test source-backed sharing and disagreements on independently checked prose. Compare against exact deduplication and full rules at matched answer quality. |
| 4 · Isolate context width | [Structured reading](../runs/overnight-evaluation-20261217/REPORT.md) complete through 8M source tokens. The blind builder comparison remains open. | Does a wider view improve held-out answers at matched budgets? |
| 5 · Validate on science | [Public reader pilot](../runs/semantic-pilot-v2-20261217/REPORT.md) complete. All ten [harness drafts](../competition/WIDTH-HARNESS.md) passed validation. Final account failures limit interpretation. | Check which findings survive a change of instrument or population and independently grade the evidence. |
| 6 · Increase corpus size | [Larger prose collection](../competition/PROSE-PILOT.md) prepared. Multi-pass work remains open. | Advance when the next size tests a new dependency or practical constraint. |
| 7 · Generalize | Planned. Replicate on independent corpora, frameworks and readers. | Identify which parts of the method transfer and where they fail. |

[The integrated plan](TENSORIC-PLAN.md) defines stages 1–3. [The experimental protocol](PROTOCOL.md) specifies how to isolate the effects of perspective, representation and window size. A negative result can redirect the next stage.

## Scientific validation

Start with perseverance of effort, consistency of interest and conscientiousness. Candidate reading includes the [facet-level comparison with BFI–2](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0228969), [Grit-S in Korean adolescents](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0296795) and [the physical education measure](https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2022.818749/full). These are candidates, with no extraction or independent adjudication yet.

For each study record the construct, instrument and version, scoring direction, population, context, outcome, scope and exact supporting section. Verify permissions, keep source editions fixed and have relation judgments checked independently. Ask which findings survive a change of instrument or population. Preserve uncertainty when reported evidence cannot support a translation. Correlation alone cannot establish equivalence.

## Scaling the archive

For 30M original tokens, an illustrative first pass has ten groups of about 3M source tokens. Reserve room for instructions, source IDs, counterexamples and generation. Use actual request counts and the [Savant model limits](https://docs.subq.ai/using-the-api/models/). A second complete view would raise the original-text reads alone to 60M. Record all repeated reads.

Try a **3M-token final representation** for both 20M and 30M. That corresponds to 6.67× and 10× respectively, before expansion. A global pass compares the remaining links, preserving disagreements between groups. Report any material removed to fit. If a global pass cannot fit, partition it and record that it did not see the entire representation.

At each size count unique source tokens, actual per-request input, repeated reads, output, cached input, final artifact including anchors and provenance, and extra retrieved text. Track errors by stage, cost and elapsed time. Use measured organization [rate limits](https://docs.subq.ai/using-the-api/rate-limits/) and the [model window](https://docs.subq.ai/using-the-api/models/) for feasibility. Larger sizes are targets, with no spending commitment.

## Optional competition release

The [official rules](https://subq.ai/contextmax/rules) give the closing time as 18 December 2026 at 11:59 p.m. Pacific, equivalent to **19 December at 08:59 in Berlin**. Use the strongest completed, verified demonstration that makes meaningful use of Savant for the core long-context work. A standalone connection test or synthetic neural result cannot establish that contribution.

Show a shared term, two operational definitions and one episode where they disagree. Let the viewer remove the relevant difference, inspect the original passage, restore the answer and compare the short-window baseline. Show the largest measured request and any failure. Include an offline replay.

If entering, verify eligibility, licensing, credits and publication rights. Prepare a distinct public repository documenting Savant's role, a demo or screenshots, a separate public X post with the repository link, @subquadratic, #BuiltWithSavant and #contest, and the [entry form](https://subq.ai/contextmax). Both submission steps are manual. If the necessary evidence is unavailable, continue the research without a competition claim.

## Research path beyond the entry

| Question | Experiment | Reason to proceed |
|---|---|---|
| Does compression improve smoothly with window size? | Sweep window and output budgets, plot the lowest measured rate meeting each distortion target. | Gains replicate on fresh source families after accounting for repeated reads. |
| Does multilinear structure help? | Compare a masked low-rank tensor plus residuals against a sparse table and a simple reference encoder. | Total encoding length including factors falls at matched exception recall. |
| Where does translation break down? | Compare direct and composed maps on the same supported domain. Test a valid permutation, a lossy projection and a wrong but invertible mapping. | Disagreement predicts independently verified mistakes beyond simpler checks. |
| How many frameworks remain usable? | Increase the number of frameworks at fixed total budget, then repeat at fixed material per framework. | The capacity estimate survives changes in distractors, source order and terminology. |
| Can it transfer to philosophy? | Compare one precisely defined claim across two authors and a third interpretation. Preserve each author's argument, assumptions, objections and source edition. | Readers can recover local commitments without forcing a common interpretation. |

Defer training new models, building a general ontology and implementing continuous differential geometry until the measured failure of a simpler representation motivates them.
