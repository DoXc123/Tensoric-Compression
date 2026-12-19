# Text and window comparisons · Proposed protocol

**Primary question.** At a fixed final context budget, can Savant preserve more distinctions between scientific frameworks when it compares more sources in the same compression request?

Use this protocol after the [integrated offline case](TENSORIC-PLAN.md) separates representation loss from extraction and reader errors. The [synthetic retrieval pilot](../archive/2026-12/ROADMAP-2026-12-18.md#build-and-test-retrieval) demonstrates the closed and expanded evaluations. The held-out split and model comparison are still pending. The numbers below are starting design choices. Freeze them or record changes before evaluation.

## 1 · Build the test material

Start with six development families and 24 fresh held-out families. A family consists of related study descriptions, a latent observation model and six pairs of local definitions covering both implication directions, equivalence, partial overlap, distinct properties and unresolved cases. Each pair gets an independent distinguishing question and a control question. Vary terminology independently of relationships. Give each family a near-identical twin in which a single condition changes. Keep both twins together when splitting, evaluating and resampling.

The synthetic archive workflow stages these 30 families for Savant authoring. Its partial overlap case reverses implication between the regular and pilot cohorts, which the v0.2 reader can represent as two scoped relations. Its exact scoring clauses constrain the authored prose. Use this archive to check the pipeline before testing freer prose and a measured context-width difference. [Archive workflow and status](EARLIER-WORK.md#archive-authoring-and-compression-readiness)

Example twin, using the public [practice sources](../examples/frames.json). Change B's seven days to 24 hours. An unchanged reader should now reverse its verdict on whether a 48-hour return counts in B. Keeping the same goal should still count in C. These example answers may be used for development only.

- Give the compressor ordinary source documents with stable IDs. Do not supply family labels, scoring predicates, witness rows, test questions, gold links or an answer key. Randomize opaque IDs and ordering. Never put evaluation files in the retrieval index.
- Generate gold using predicates over a finite universe with boundary cases, missing conditions, changed populations and independently varied attributes. Audit prose against those predicates. Keep true missing evidence separate from observed negatives.
- Include both within-window and cross-window evidence and counterbalance source positions. Record measured token distances. Keep the same files, document order within each arrangement and question set across comparable arms.
- Use new names and held-out paraphrase templates. Avoid filling a large corpus with duplicated padding. Record unique source tokens, duplicated tokens and how much is synthetic.

## 2 · Source-to-relation contract

The compressor emits a list of claims and candidate relations before questions are revealed. For each relation use source-qualified field IDs, a relation from the [foundations](FOUNDATIONS.md), the comparison scope and an exact supporting span from each source. Include a possible distinguishing episode when appropriate. The [practice labels](../examples/relations.json) are examples. The witness row is scorer-only. For real data, add source hashes and offsets and distinguish hypothetical examples from observed events.

Draft extraction prompt for development

> Read the study instructions. Identify local measurements that could be confused or compared. For each pair quote each source, state the common conditions and decide which directions of implication are justified. Give a case that separates the two measurements if one exists. If the source leaves a necessary condition open, mark the relation unresolved and name the missing condition. Preserve local names and differences.

Validate spans directly against the source. A valid quotation establishes location. Score entailment independently. Reversing the field order requires reversing any directional label. Missing predictions count as misses, including failed requests. Count invented links against precision. Report unresolved answers on answerable pairs separately from correct abstentions.

## 3 · Isolate the two mechanisms

First hold compressor window, input allowance, model, answer prompt and final budget constant. Run the four cells below.

| Arrangement | Independent summaries | Shared claims plus residuals |
|---|---|---|
| Source order, equal reread allowance | A | B |
| Source order plus comparison groups | C | D |

Compare B−A and D−C for differential compression. Compare C−A and D−B for the effect of perspectives. The interaction on a higher-is-better score is $(D-C)-(B-A)$. Use the same candidate extraction and evidence budget within each pair. Explicitly record if a method consumes less.

Then compare D with and without counterexample retrieval. Give the control the same search budget for supporting evidence. Finally repeat the best development configuration at 128K, 1M and up to 3.5M tokens per compression request. Freeze the choice before held-out evaluation. Include a 128K method sharing a global registry across windows, a hybrid lexical plus semantic retrieval baseline with alias expansion, and a reader supplied with gold passages to diagnose reasoning failures. For raw retrieval, use the same **answer** token budget and report its distinct preprocessing costs.

Allow the same aggregate source-token reads for the window comparison, including carryover, overlap and retries. Record any overage. Report requests, generated tokens, cache hits, latency and observed billing separately. Equal tokens do not imply equal compute. Pin the model version, log actual usage and verify every request fits.

Run the capped-window comparison with the same Savant version to estimate a width effect. Also run a shorter-window or lower-cost model with the same registry, document-order retrieval and evidence budget to measure a practical system comparison. Report cross-window and within-window outcomes separately. The [related-work findings](SAVANT-FINDINGS.md#what-prior-work-already-establishes) include a retrieval-assisted system that already beats native Savant on the team's 4M RULER sample.

## 4 · Score in two passes

1. **Closed.** Freeze and hash the compressed representation before exposing questions. The reader sees only this representation plus each question. Compare at the same final token cap. No raw search.
2. **Expanded.** Permit the same additional source-token allowance for each compressor. Report the improvement and where the decisive evidence came from. Score source-level retrieval separately from the reader's final answer.

Primary outcome is **paired distinction accuracy**. A twin pair passes when both answers are correct, both have the required supporting source IDs, and the unchanged control stays correct. A family score is its mean over pairs. Also report these counts.

| Measure | Denominator |
|---|---|
| False equivalence rate | All gold pairs that are not equivalent, including unknown cases |
| Exception recall | All gold exceptions, with an explicit count of lost witnesses |
| Relation accuracy | All labeled pairs, broken down by class and direction |
| Citation precision and coverage | Supported citations over supplied citations, and required spans recovered over required spans |
| Abstention | Correct abstentions on unresolved cases and unnecessary abstentions on answerable cases |
| Rate | Original source tokens divided by final representation tokens, including maps and references |
| Retrieval dependence | Closed failures corrected in the expanded pass, and closed successes lost |

Report raw per-family results and paired differences with family-level bootstrap intervals. With few families, treat intervals as descriptive. Keep negative outcomes. A window advantage requires better closed performance against the short-window registry at the same budget without an increase in false equivalence rate. If the effect appears only with expansion, attribute the improvement to the combined system. Check for ceiling effects with the gold reader.

## 5 · Estimate conceptual capacity later

For each number of frameworks $N$, evaluate local interpretation, transfer, disambiguation and abstention on a balanced set. Hold total source tokens fixed in one sweep. Hold tokens per framework fixed in another. Control overlap and vocabulary collisions. Report all curves and the largest tested contiguous range from the smallest $N$ meeting predeclared thresholds. If performance is nonmonotone, show it. This estimates capacity for the task distribution and reader settings tested.
