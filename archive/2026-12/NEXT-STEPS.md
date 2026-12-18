# Next experiments for Tensoric Compression

**Competition priority** · [Long-context Tensoric compression](../competition/REPOSITORY-COMPRESSION.md) compares LLM-written relational compression with conventional LLM summaries over unstructured project history at 200K and 2M. The [scientific transfer plan](../competition/SEMANTIC-DISCOVERY.md) applies the question to independently written papers.

18 December 2026 · Stage 4 research plan

**Does a larger context window improve Tensoric compression?** Prioritize the [matched width experiment](CONTEXT-WIDTH.md). The structural and retrieval controls below help explain a result. They can proceed independently of the primary comparison.

**Before scaling.** Review the [revision 3 results](../runs/width-harness-v3-20261218/REPORT.md) for output length, valid JSON and complete pairs. Preserve failed arms. If a new calibration is needed, test final editing as well as drafting under the same cap across methods. Keep that calibration separate from the frozen run.

## What the last runs tell us

| Observation | Consequence for the next test |
|---|---|
| The [467-byte example](../examples/differential.json) uses four patches. The 27,000- and 81,000-record archives use zero. | Keep the small example as a positive control. Use both archives to catch savings that a better exact encoder can match. |
| In the [81,000-record archive](../runs/large-context/storage-b0d42232140857c3cf470c7057ffaac66d58ca5fce95d09bbe71eabea60f043f.json), writing `["goal"]` literally saves seven bytes over a reference. This accounts for all 62,993 bytes saved across 8,999 occurrences. | Let every encoder choose a literal whenever it costs less. |
| [Scoped retrieval](ROADMAP.md#held-out-authored-archive) passed 144/144 groups. An additional exact-ID lookup with known studies and copies excluded also passed every group. Each of the 96 gaps had just one remaining candidate. | Give the reader several plausible sources for the same study. |
| In the [latest deadline run](../runs/large-context/report-14d019192b7b01a3e2562ce3a173944d0c4b11c5641fbbf328aa0a800fca025e.json), Savant found all six bulletin IDs in the rules and got three pilot deadlines wrong. Prose scored 4/6 overall. | Compare the same retrieved evidence before and after local reference resolution. |

The encoder and exact-ID observations above come from follow-up diagnostics. Reproduce them in the benchmark before changing the implementation. Keep the existing runs as regression cases. Use fresh families for any new held-out claims.

## 1. Establish what differential encoding buys

**Completed on synthetic inputs.** [Phase 1B](PHASE-1B.md) isolates the gain from patching regular rules after charging for the value dictionary and pilot changes. Keep the complete mask baseline for future comparisons. The next open experiment is [retrieval with competing sources](#2-make-retrieval-choose-between-plausible-sources).

**First deliverable** — A replayable offline comparison using [compressor.py](../compressor.py), [storage_trial.py](../storage_trial.py) and [large_context.py](../large_context.py). Preserve the historical layouts and hashes by adding separate experimental variants.

1. Count literals, exact references and patches. Record bytes by category, maximum reference depth, identifier maps and provenance. Add a test that reconciles the counts with serialized size.
2. Compare full rules, exact deduplication that chooses the cheaper of a literal and a reference, and differential encoding that can also choose a patch. Run each with original IDs and compact internal IDs. Charge every layout for the mapping back to stable source IDs.
3. Keep the current fixtures. Add families with longer definitions covering event, time origin, boundary, population, exclusions and instrument version. Vary how many fields change, how often rules repeat and how frequently exceptions occur. Include unrelated rules and exact duplicates. Define each field's effect on answers in an independent evaluator before encoding it.
4. Decode each artifact and check every rule, source link and witness. Remove one meaningful patch and confirm the predicted answer changes while the unchanged control holds.

For the fixed-budget comparison, freeze a common source priority order on development data. Pack whole records with their dependencies, charge each shared dependency once and log omissions. Hide the questions until the artifacts have been saved and hashed.

**Decision** — Publish the range of rule lengths and overlap where patches reduce total size at identical correctness. If compact exact deduplication ties or wins, use it for the next reader trial. A smaller file alone supports a byte-saving claim. A context-saving claim requires measured model tokens.

## 2. Make retrieval choose between plausible sources

Extend [the retrieval benchmark](RETRIEVAL-PLAN.md) with a fresh development split and a sealed evaluation split. Keep the existing cap of 64 whitespace-delimited source tokens per question as a reference point. Use development data to choose and freeze a cap that lets the oracle read all required evidence, including conflicting passages.

For example, give one study a 24-hour base rule, an obsolete 48-hour pilot bulletin, a current 36-hour pilot bulletin and an archival copy. Ask about a return at hour 40. The pilot answer must change if the current deadline changes to 42. The regular answer must stay negative. In separate variants, remove the decisive evidence or add equally authoritative conflicting instructions and require a justified unknown.

Compare closed, document order, exact ID with known records excluded, lexical, scoped and oracle retrieval. Use the same candidate corpus, reader, cap and source orders. Hold the evidence verifier fixed during ranking comparisons. Test paraphrases separately so a parsing failure can be distinguished from a retrieval miss. Report controlled omissions and natural extraction errors separately.

**Decision** — Adopt scope ranking if it improves paired accuracy over the strongest simple lookup at equal read cost, or matches accuracy with fewer reads, without increasing wrong citations or false equivalences. Report how many gaps actually had competing candidates.

## 3. Test local reconstruction before model reasoning

Start with the three missed deadlines. For example, in question `q23` the base deadline is 50 hours and the bulletin resolves to 56. Confirm that local reconstruction returns both values and the bulletin ID. Use these examples for debugging only.

Freeze one question set and one selected source set per question. Compare retrieved prose, encoded rules with their dependencies, and locally resolved rules with original IDs, scope and supporting evidence. The resolver may expand references and apply edits. Leave the final comparison and episode judgment to Savant. Run the symbolic reader separately as a correctness check.

Use the same model, instructions, answer allowance and final input cap. Count all expanded text and record overflows. Repeat across fresh families and source orders, logging failed requests and retries separately. The [previous lookup result](LARGE-CONTEXT.md#what-changed-with-lookup) came from three families, with all six gains on relation questions.

**Decision** — Prefer the simplest presentation that preserves the most complete groups within budget. Track bulletin identification, deadline resolution and relation errors independently. Credit gains from local reconstruction to the reader pipeline.

## 4. Check transfer to scientific sources

Start with the [psychology candidates](ROADMAP.md#scientific-validation). Record the instrument, version, population, scoring direction, definitions and exact supporting passages. Have independent reviewers judge each proposed relationship and record disagreements before model evaluation. Include cases where the evidence leaves a translation unresolved.

Freeze the extraction prompt before opening the evaluation set. Compare reference claims with model-extracted claims through the same encoder and reader. Report unsupported merges, missed exceptions and citation errors. If performance falls, identify the first failing step before expanding the corpus.

## 5. Isolate context width and decide when to scale

The [108-record trial](LARGE-CONTEXT.md#extraction-across-windows) reached 396/396 in both arrangements with enough output allowance. Build the next trial around dependencies that cross a measured 128K boundary. Compare a short-window registry with a wider extraction request on the same ordered sources. Match aggregate reads, generation allowance, final artifact budget and downstream reader. Counterbalance which dependencies cross the boundary.

Follow the [window protocol](PROTOCOL.md#3--isolate-the-two-mechanisms) for 128K, 1M and larger windows. Move toward 4M, 20M and 30M source tokens when the next size tests a new dependency or practical constraint. If the short-window registry ties, retain it as the working baseline and record the cost difference.

## What counts as a win

Use [paired distinction accuracy](PROTOCOL.md#4--score-in-two-passes) as the primary outcome. Both twins, required evidence and an unchanged control must pass together. At each fixed final token budget, report the fraction of complete groups and the lowest measured budget that achieves the same quality. Count missing answers as misses. Report false equivalences, exception recall, justified unknowns and citation precision alongside accuracy.

Before each fresh evaluation, freeze corpus and code hashes, splits, ordering, budgets, repetitions, scoring and retry policy. Save per-family outcomes, paired differences and family-level bootstrap intervals. Keep closed and retrieval-assisted results separate. Record model tokens, evidence and index storage, local processing, latency and failed requests. Treat a result as inconclusive when the sample cannot distinguish the methods.
