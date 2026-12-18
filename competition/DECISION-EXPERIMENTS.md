# Experiments that could change the decision

17 December 2026 · Proposed design, no new model runs · [Evidence review](../docs/RESEARCH-REVIEW.md) · [Original repository proposal and prompts](REPOSITORY-COMPRESSION.md)

**Run the boundary experiment first.** A wider context can help only if something useful survives into the account. The cleanest test is to take the same two passages and change whether the smaller builder gets to see them together. Keep their wording, location in the full history and downstream questions fixed. Compare the gain to what a conventional summary gets from the same access.

The numbers below are proposed design choices. Publish the final manifest and timestamped analysis rules before model outputs are opened. Keep the 42-paper exercise and all public examples in development.

## 1. Qualify the task and reader

**Source.** Take a complete interval of public written project history under the [collection rules](REPOSITORY-COMPRESSION.md#1-start-with-one-real-projects-unstructured-history). Target 1.0–1.2M tokens for the pilot, with enough short thread boundaries for two valid packet schedules. Select on source availability and decision density before scoring. Preserve rejected proposals, dates, natural links and unresolved issues. Hash the text, source IDs, ordering and packet manifests. Index only public text. Test that replacing the entire question key leaves builder request hashes unchanged.

**Twelve development groups.** Recruit two reviewers who see the source but no system outputs. Each identifies decisions independently. Resolve disagreements and record exclusions before running builders. Predefine sufficient alternative evidence chains. For unresolved cases specify the search scope and missing fact. Ask a concrete base question, change one relevant condition for the twin, and change an irrelevant detail for the control. Require the control to preserve the base outcome. Track same-outcome reversals separately. Include at least one legitimate unknown and one misleading similarity. Use one decision thread per group where possible.

| Groups | Original evidence within 200K schedules A and B | Purpose |
|---|---|---|
| 3 | Together in A, split in B | Estimate loss from losing joint visibility |
| 3 | Split in A, together in B | Reverse the schedule to catch a generally better cut |
| 3 | Split in both, spanning more than one narrow request's usable space | Test cases that cannot be rescued by moving one cut |
| 3 | Together in both, including easy local facts | Detect generic degradation or reader failure |

Construct two question-blind schedules by targeting different packet lengths near natural thread breaks. For instance, for eight packets of about 140K, alternate 120K and 160K targets and reverse that pattern for B. Freeze actual cuts before assigning groups. Include headroom for prompts, memory and output. A case is split only if **no** accepted sufficient chain is jointly visible in any one packet. For a group use the evidence needed to answer the whole triplet, then log each question separately. Report unfilled cells. Do not fabricate examples or silently count a missing stratum as evidence. This deliberately enriched sample estimates a mechanism. A separate natural sample is needed for prevalence.

**Reader qualification.** In fresh sessions answer each of the 36 questions from (a) shuffled sufficient passages with plausible distractors and (b) the question alone. In a third diagnostic remove a decisive passage from every valid chain on answerable cases. The expected response changes to insufficient evidence unless an alternative chain remains. Keep unanswerable cases out of that diagnostic. Allow no external lookup. Compare semantic answers separately from citations, since a question-only reader cannot supply the source IDs. Check for question leakage, memorization and an incomplete key. If the supplied-evidence reader passes fewer than 10/12 complete groups, repair the reader or task on development data and version the whole set before interpreting compression. Retain all scheduled results.

**Grader qualification.** Blind two graders to arm, match and order. To pass, each response must give the correct disposition, controlling condition and reason, with citations that actually support each material claim. An unresolved answer must explain why. Use conjunctive requirements and alternative complete chains. Reject a correct label with bare citations, a right answer with a wrong scope, a fabricated source and a false universal rule. Accept a different valid chain after blind adjudication applied uniformly. Report first-pass agreement, disagreements and resolution. Score exhaustive sets with precision and recall over independently enumerated positives, plus false transfers. An empty positive set tests false positives only.

## 2. Compare six accounts on exactly the same history

Use the [common and method-specific instructions](REPOSITORY-COMPRESSION.md#2-run-the-four-essential-comparisons-first). Both builders are allowed to reconcile contradictions and cite sources. Give the summary instruction a comparable review checklist and length. Treat the method contrast as a test of these instructions and resulting accounts. A general claim about the mechanism needs the additional evidence below.

| Builder | Narrow A | Narrow B | Wide, same concatenated source |
|---|---|---|---|
| Conventional synthesis | C-A | C-B | C-W |
| Tensoric, discovering its own common meanings and local differences | T-A | T-B | T-W |

One wide build per method suffices for both schedules because the complete input never changes. Send no artificial packet markers to wide. Narrow reads every original once in order, chooses its persistent notes and reconciles them. Neither builder gets supplied links beyond the source's own cross-references. Fix model revision, reasoning setting, sampling, total generation ceiling, source access, failure rules and final 16,000-token cap including all citations. Interleave jobs by randomized block. Carry and notes count as work. No grader feedback to builders. No program normalizes meaning or trims the final account.

**Example feasible allocation to preflight.** For eight narrow packets allocate 3,072 generated tokens per packet, including reasoning, then 24,576 for synthesis. Wide gets 24,576 for notes then 24,576 for synthesis. Both total 49,152, with a final call that can in principle produce 16K. In both arms allow the final writer to see accumulated notes only in this matched diagnostic. Narrow sees earlier notes at each step. The wide notes call sees all originals. This isolates what survives the first pass under a common synthesis stage. Log visible note lengths, actual output headroom and repeated inputs. Match aggregate input ceilings including carry, keep unique exposure exact, and report actual spend. Cap each request at 200K or 2M with provider headroom. Recalculate for the actual packet count before freezing. Verify fit with actual provider counts before launch.

**Direct production check.** The notes stage can itself discard the advantage of an original passage. Repeat the main four cells on schedule A with original access during final writing. Wide can revisit the full history. Narrow can reread sequentially, search, revise notes and choose the final packet of evidence. Give both the same total reread and generation allowances, including intermediate revisions. Reserve final output explicitly. Compare these separately from the one-pass diagnostic. This is the end-to-end test of the original project proposal.

**Freeze each artifact before releasing questions.** Use a fresh reader per question, identical prompts and answer caps. Save closed answers before reopening. The six-account diagnostic takes 216 closed answers per build block, plus 72 qualification answers and the deletion checks. Start with one development block. Repeat on a second within-thread-preserving order and independent build draws before confirmation. Log all incomplete jobs. Do not retry for quality.

### Identify the mechanism

For each scheduled group, record 1 only when all three answers, explanations, scope and supporting evidence pass. A missing build fails its scheduled groups. Keep semantic-only, citation-only, false-merger and completion rates beside that strict score. Average repeated builds within the same decision thread. Report wins, ties and losses.

| Contrast | Interpretation |
|---|---|
| T-W minus mean(T-A, T-B) | Width benefit within Tensoric |
| T-W minus C-W | Added value of the relational instruction at equal width |
| Tensoric width gain minus conventional width gain | Whether width helps Tensoric more than conventional synthesis |
| Narrow together minus narrow split for the same six switchable groups, separately by method | Direct sensitivity to losing the simultaneous originals |

On the switchable groups, a mechanism-consistent pattern is that T-W recovers what T-split loses and T-together recovers it too. Inspect both directions. The choice of cut also changes neighboring material and note order. Reverse schedules and local controls help diagnose this. A width win alone cannot isolate the cause.

**Trace losses before naming them.** Blindly grade discovery notes and final accounts for each adjudicated relationship, scope, exception and source. Mark whether the originals were visible together, whether the notes recorded the link, whether the account kept it and whether the reader used it. Credit correct implicit paraphrases. If a reader can infer a missing link from retained facts, distinguish that from an explicit builder discovery. When the evidence is present but misread, compare a second fixed reader and a stepwise instruction on the same text. For a mechanism check, replace just the decisive qualification with a length-matched irrelevant statement and compare with removing an equally long irrelevant sentence. Keep these interventions separate from primary scores.

### Practical competitors and stopping rules

1. **Run strong alternatives on the same cases.** Before questions, include 200K with automatic regrouping by links, lexical and dense similarity, plus a persistent searchable register. After questions, compare whole-thread retrieval in original order and hybrid retrieval with reranking, query reformulation and link traversal. Include exact ID lookup where available. Add raw question-aware reading at both widths. Freeze the best practical short workflow on development by strict score, then fewer false mergers, then lower cost. No selecting the best system separately for each question.
2. **Measure recovery.** Give every frozen account a fresh expanded reader with up to 32K additional source tokens and the same search tools. Count repaired answers and newly wrong answers. Report input, output, cached tokens, indexing, storage, failures, elapsed time and total cost at 1, 10 and 100 questions. Report matched spending separately from equal caps. If retrieval closes the gap, price the avoided rereads. Claim only a closed-account benefit unless it survives the practical comparison.
3. **Choose whether to scale.** A pilot justifies more work if there are at least two independently adjudicated examples in different threads with a recovered relationship and no systematic false-merger problem. Publish every loss too. If the reader fails with evidence, fix interpretation first. If cheap regrouping ties, keep it. If both methods improve equally, credit width generally. If Tensoric wins equally at both widths, test the cheaper width. If both are at ceiling or floor, the pilot is uninformative. Revise on development only.
4. **Confirm on fresh histories.** Hold out entire projects and related threads. Include a natural sample drawn without looking at system failures. Freeze the primary 16K endpoint and the two primary contrasts, width within Tensoric and T-W versus C-W. Require both to clear zero for a joint claim, with paired 95% intervals and a predeclared useful effect target, proposed at five percentage points each. Report the interaction separately. Require no higher observed false-merger rate and report uncertainty on harm. A safety claim needs its own margin and sample size. Require superiority over the frozen practical system for a deployment claim.
5. **Size by independent variation.** Use pilot discordance and project variation to simulate paired outcomes and choose the number of projects and threads for at least 80% joint power before opening held-out results. As a scale check, if 30% of independent groups disagree, a 10-point paired effect needs roughly 230 groups for one contrast at two-sided 5% and 80% power, using `(1.96 + 0.84)^2 × (0.30 − 0.10²) / 0.10²`. A five-point effect needs about 933 under the same approximation. Clustering, two contrasts and repeated artifacts change those counts. The 12-group pilot is descriptive. With few projects show each separately and limit inference to those histories. With enough projects resample projects then threads, retaining all variants, schedules and draws together. Do not count three questions or repeated builds as independent observations. A wide interval crossing zero leaves the result undecided.

Only then vary final budgets at 4K, 8K and 32K where feasible. Report the smallest tested budget reaching the same fixed quality. Charge maps, citations and any reader-visible sidecar. A method that improves quality only by using more tokens has not established a compression benefit at equal rate.

## 3. Two inexpensive diagnostics

**Reader position versus inheritance.** Reuse the [structured generator](context_scale.py) at a size both archives fit. Use fresh seeds and rotate the same service pairs through early, middle and late positions by moving intact pairs, holding IDs stable with a verified test decoder. Within each placement, compare literal production, inherited production and explicit overrides, balanced for preview changes. Compare compressed input, the same data with references resolved, and ID lookup of the target pair. For a clean local intervention, materialize only the targeted inherited field while leaving the rest compressed, and add an equally sized irrelevant edit as control. Verify identical decoded values and citations before dispatch. Rotate question order separately. A middle penalty in both forms suggests position. A penalty confined to references suggests decoding difficulty. If deterministic expansion at lookup removes it, store compactly and show readers resolved rules.

**A real dictionary development case.** The original packet 1 contains [Schmidt et al.](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0228969) at `b2b8c341a4e8.028`. Packet 3 contains [Lechner et al.](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0224814) at `33e451019ff2.050`. The first measured perseverance and consistency with three items each. The second used four perseverance items and one consistency item in a single factor for Study 2.

- **Base** — Can a review code both analyses as including items from both facets? Yes, at the item-content level.
- **Twin** — Can it code both as giving the two facets equal item counts? No. Require both counts and the distinction between item composition and model structure.
- **Control** — If the review lists consistency first, does the base classification change? No.

The papers are directly connected. The [offline regrouping](../docs/research-audit.json) removes that boundary, making this a useful positive control. It cannot establish necessity. Before a scientific claim, independently adjudicate fresh cases with no direct citation, genuine directional differences, justified uncertainty and a nonempty transfer set. Measure false mergers and missed links across independent research families. Keep the public example out of confirmation.

## 4. Beyond one window and into applications

For a successful single-window method, concatenate independently reviewed history intervals beyond the wide cap. Compare disjoint summaries, overlapping summaries, and overlap plus source reopening and revision under equal aggregate read and output budgets. Move the same decisive links across seams. Save every pass and measure retained, lost, invented and repaired links, especially unresolved disagreements. A single-window win gives no evidence that recursive compression is stable.

For Divergence-Eye, first repair the stale-receipt citation instruction and run held-out positive and legitimate-action twins on identical histories. Freeze the history before the candidate. Compare the independent supervisor, supervisor plus retrieval and supervisor plus Tensoric with identical capture and delivery. Require different effective inputs for a storage comparison. Measure false alerts, missed errors, delivery before the next dependent action and independently verified repairs against silent randomized forks. Keep these outcomes separate from dictionary validity and repository accuracy.
