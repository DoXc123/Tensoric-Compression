# Retrieval on the authored archive

The next experiment measures which missing rules a reader can recover from cited passages under a fixed read budget. The offline pilot already recovers one omitted deadline using supplied scope labels. The archive trial will derive search cues from the documents and the frozen artifact, then measure whether the gain survives changes in source order. [Offline pilot](../archive/2026-12/ROADMAP-2026-12-18.md#build-and-test-retrieval)

The staged development split contains 72 base studies, 24 scoped bulletins and 12 copies. The held-out split contains 288 base studies, 96 scoped bulletins and 48 copies. Every bulletin has a definition check that requires its source ID. [Archive workflow](EARLIER-WORK.md#archive-authoring-and-compression-readiness)

Run the controlled development benchmark with the staged clauses, a cached authoring batch, or the full authored development corpus. The benchmark masks each amendment deadline and uses the clause pattern to verify its study, cohort and authority. The model was asked to keep those clauses verbatim. See the [checkpoint](../archive/2026-12/RESUME.md#17-december-continuation) for scores.

```sh
python3.12 -B retrieval_archive.py
python3.12 -B retrieval_archive.py --batch development-01
python3.12 -B savant_archive.py --replay --split heldout --retry-max-tokens 16384
python3.12 -B retrieval_archive.py --heldout --corpus runs/savant-archive/corpus/heldout-*.json
```

## What goes into the index

Use the authored corpus JSON as input. Begin with one record per passage so a dated rule, cohort and qualification can travel together. Store the source ID, verbatim text, source and corpus hashes, original document position, and half-open character offsets. Later passage splitting should retain the same provenance. Build two lookups over these records.

- Exact ID and reference lookup, including base study IDs mentioned inside bulletins and copies. Treat authority and scope extracted from titles or text as search cues until the passage supports them.
- SQLite FTS5 lexical search over record text. Expand a measure query with aliases already present in the frozen artifact or explicitly named in the source. Save the tokenizer configuration and index size. Python 3.12 in this workspace has FTS5 available.

The authoring cards, family assignments, reference claims, questions and answers stay in the evaluator. The initial archive has scoped bulletins and copies, with no explicit numbered editions. Test edition rejection on the existing retrieval packet and add an authored edition case before drawing conclusions about versioned archives.

## What the reader can recover

1. Freeze the compressed artifact, including provenance and any known coverage gaps, before exposing questions. The closed reader uses only that artifact and the question. For the controlled test, mask the deadline value in each eligible bulletin while preserving the base rule and the fact that pilot coverage is incomplete. Keep the bulletin's ID and span in the evaluator. Mask both twins the same way. Recovery must discover the bulletin by the study ID or source text.
2. Ask the reader to name the missing field, target study and cohort. The first implementation recovers only the v0.2 deadline field. Missing observations such as an unrecorded return time stay missing. A relation with a decisive missing field stays unresolved while the reader searches.
3. Retrieve candidate records by exact study reference and lexical or alias match. Give priority to apparent scope and include plausible competing records when the budget allows. Verify that the passage names the right study, applies to the queried cohort, and has authority to establish or amend the rule. A copy can corroborate an original without supplying an amendment.
4. Attach the exact supporting span and source ID. Preserve the base rule's other fields when applying a deadline-only change. Expose the result to the same deterministic rule evaluator in each arm. Keep recovered facts local to the current question and record whether a read repaired or regressed the answer.
5. If evidence is insufficient or equally authoritative claims conflict, return unknown with a reason. An exhausted budget leaves the gap open. A regular-cohort base rule can still answer a regular-cohort question while the pilot rule remains incomplete.

Run the controlled omission experiment first. Then run the same harness on frozen Savant extractions and report their naturally missed fields separately. Extract the development split first and check the authored language for conflicting instructions before evaluating the held-out split.

## Matched comparisons

| Arm | Evidence access |
|---|---|
| Closed | Frozen artifact only |
| Document order | Same eligible ID and alias matches, read in archived order |
| Lexical | Exact ID matches and FTS5 ranking, with the same authority checks at reading time |
| Scoped | Lexical and exact ID search with scope cues and priority for possible conflicting or superseding clauses |
| Oracle | Decisive passages supplied by the evaluator and charged to the same read cap |

Use the same archived records, questions, reader, frozen artifact and additional read cap for all expanded arms. Keep query-time answer data out of every retriever except the oracle. Counterbalance early and late source positions with two seeded record orders. Keep the fixed document order identical across arms within each run.

On the development split, run 0, 64, 128 and 256 whitespace-delimited source tokens per question. Choose the smallest cap whose oracle can read all required passages for the designed recoverable cases. Record any cases where the cap prevents even the oracle from seeing the evidence. Freeze the cap, segmentation and ranking before held-out evaluation. Continue to report source bytes and whitespace counts for local runs. When a model receives the passages, also report its measured prompt and completion tokens. Count all text actually read, including rejected passages and rereads. Record index construction and index size as separate preprocessing costs.

## Evaluation and implementation order

- Score both twins and the unchanged control together, with required supporting source IDs. Report paired accuracy, decisive passages reached, citation precision, wrong-scope reads and citations, false equivalences, valid abstentions, and recovered or regressed answers with their extra reads. Separate budget exhaustion, retrieval misses, and cases where the decisive passage reached the reader but the answer still failed. [Paired protocol](PROTOCOL.md#4--score-in-two-passes)
- Add controls for a copy before the current bulletin, a bulletin for the wrong cohort or study, two conflicting authoritative clauses, and a missing bulletin. For the missing-bulletin condition, freeze a separate corpus variant with its own hash and question key. Each arm uses the same variant. Keep the existing missing-observation controls.
- First connect the current pilot's scope checks and exact-span output to v0.2 deadline bulletins. Exercise lookup, applicability and budget behavior on the current fixture and staged reference data. Next, run the developed retrieval policy on the authored development split. Only then freeze a run manifest and open the held-out evaluation.
- Add semantic ranking after the ID and lexical baselines run. Freeze the embedder and account for its indexing reads before comparing it. Use a context-width sweep once the measured archive spans the chosen windows. Until then a smaller cap can test the runner and cross-window accounting. [Window protocol](PROTOCOL.md#3--isolate-the-two-mechanisms)
