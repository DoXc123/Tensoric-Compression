# Does wider context still help when a model can reopen evidence?

18 December 2026 · [Research question](../docs/CONTEXT-WIDTH.md) · [Final results and limits](../archive/2026-12/HANDOFF.md#width-experiment) · [Recorded summary](../examples/width-v3-summary.json) · [Implementation](semantic/width_harness.py)

**Hypothesis.** When two distant passages qualify each other, a wide builder may notice their relationship before losing a decisive detail. A small-window builder might recover that detail by asking to revisit the originals. Test where each mechanism helps by keeping the original material, reader and final space fixed.

## Revision 3

**Completed with two failed edits.** Ten of the twelve accounts reached readers. Neither complete comparison favored wider access. The [results table](../archive/2026-12/HANDOFF.md#width-experiment) distinguishes failed edits from scored accounts. The plan and raw receipts remain in the original workspace.

[Revision 2](../runs/width-harness-v2-20261218/REPORT.md) stopped on the first edit. Reasoning consumed 16,153 of 16,384 generated tokens, leaving only 231 for the response. No account reached a reader.

All twelve editors now have **32,768 generated tokens** for reasoning and JSON together. Each final account can use **4,096 visible tokens** including citations and paragraph separators. The instruction asks for brief planning and about 1,500 words without prescribing a paragraph count. The comparison uses the same ten verified drafts, six sets of search results and two reader controls. It carries forward no earlier edited accounts. Because both the prompt and allowances changed, compare methods and widths within this revision only.

If a provider truncation matches the receipt and settled usage, the affected edit or reading fails without a score or retry. Unverified spending or mismatched records still halt the run.

## Revision 2

The [first harness](../runs/width-harness-20261218/REPORT.md) stopped after 28 calls. It produced all ten drafts but only five usable edited accounts. Six edits exceeded 3,000 tokens. One failed JSON parsing because of a literal newline in a quoted string. None of the edited accounts received a reader score. The first run's results and [archived implementation](../runs/checkpoints/tensoric-width-v1-stopped-2026-12-18.tar.gz) remain available.

The original reader gave all four correct numbers and added a count explanation. The evaluator compared entire dictionaries and rejected it. Revision 2 compares each requested numeric field exactly. It rejects missing, nonnumeric or incorrect values and allows additional fields. Replaying both controls preserved every verdict and citation decision. Originals qualified at 7/9 strict checks and selected passages at 9/9. Both threshold answers on originals still lack P243. These checks are provisional.

The controller verifies the parent plan, input prompts, receipts, settlements, draft metadata and regenerated search results. Revision 2 reused ten drafts and two qualification responses. It scheduled **all twelve editors afresh** under the same revised instruction, including the five previously successful conditions. No reader answers or feedback enter editor prompts. Each revision 2 editor was asked for 12–16 short paragraphs, about 800 words total. Each paragraph is a separate JSON string. Joining them with blank lines counts against the same 3,000-token cap including citations. No text is cut or silently repaired. Invalid outputs remain failures.

## The public development experiment

The [earlier calibration](../runs/recommendations-20261217/discovery/status.json) stopped at its first request. The note reached 1,716 visible tokens against a 1,500 limit despite adequate reasoning headroom. It earns no comparison score. This separate experiment gives the model working memory and a dedicated editing pass. Neither the old note nor the 42-paper account enters this comparison.

| Factor | Conditions |
|---|---|
| Builder | Strong conventional synthesis (C) and Tensoric (T) with the same common instructions |
| Original access | Joint read (W) under 128K, or two sequential requests under 70K with either cut X or Y |
| Final editor | Draft and planned searches alone (notes), or that same material plus retrieved paragraphs (search) |
| Reader | Fresh isolated session, identical nine questions, frozen account only, no source access |

The ten papers have 460 paragraphs. Short paragraph codes reduce the source from 86,766 to 83,095 local tokens and map back to the full citations. All arms use the same text and order. The caps describe input per request. A larger nominal cap does not imply the model saw that many tokens.

1. **Draft before questions.** The joint model receives 24,576 generated tokens including reasoning, up to 6,000 visible working tokens and up to six searches. Each narrow call has half those allowances. Only its own first note carries into the second call. Both narrow cuts read every paper once.
2. **Ask for evidence.** The builder proposes search terms for potential omissions. A local BM25 index ranks all paragraphs for each query. Alternate through rankings, deduplicate and fit whole paragraphs into 8,000 tokens. The model cannot access files, answers, network tools or other accounts. This is one batch of requests before evaluation. A relationship omitted from both notes and queries can still be lost.
3. **Branch the same draft twice.** Both editors receive identical instructions, draft and search terms, up to 32,768 generated tokens and a 4,096-token final account including citations. Only the search editor gets extra evidence. This controls for a second writing pass and the reminder supplied by the search terms. The extra read has a cost. Record provider usage and actual lengths.
4. **Freeze before evaluating.** Verify the two saved reader controls before editing. Save hashes and anonymous accounts before any account readers run. Both must give all four numeric facts and pass the six designated verdict, visible citation, scope and rationale checks. The stronger evidence screen is reported separately. Read each eligible account once in a fresh session. Count absent results as failures in scheduled comparisons.
5. **Inspect the mechanism.** Independently grade the anonymous notes and accounts before viewing reader results. Trace the decisive sentence through originals, notes, search terms, retrieved evidence, final account and answer. Label explicit discovery, reconstructable facts, omission and false merger separately. A paragraph code proves availability only. The supervisor's numerical report is a development screen.

## What to compare

For each case use a pass indicator for each condition. Retain the individual scores as well as these paired differences. Average the two narrow cuts within the same case.

| Contrast | Interpretation |
|---|---|
| T-W minus mean(T-X, T-Y), notes editor | Primary measure of wider access during construction |
| Same contrast, search editor | Residual width benefit with evidence reopening |
| Search minus notes within each shared draft | Effect of returning evidence at the same final output limit |
| Tensoric width gain minus conventional width gain | Whether Tensoric benefits more from width |
| Together minus split within narrow accounts | Whether losing joint access predicts the loss |

**Specific prediction.** X splits the clinical-skills papers but keeps the Turkish adaptation and BAT4 together. Y reverses these pairings. Check the different item histories in the first case and distinct limits on gender comparability in the second. The complete-response restriction for burnout conversion stays local in both cuts. A general decline in this control weakens a boundary explanation.

A strong example would show a real qualification retained in W and the together cut, omitted in the split cut and recovered only when the search editor receives the decisive source. Check whether a second revision introduced a new error elsewhere. If both methods improve equally, credit width generally. If search rescues narrow results, compare its cost with wider access. If no case is recoverable, inspect whether the builder knew what to search for.

These cases share papers. The nine decisions include overlapping thresholds and controls. The number of independent cases is too small for a general performance claim. The first-pass workflow also changes the number of calls, carry and per-call allocation. Record failed builds, actual usage and complete-pair results separately. Keep the 200K versus 2M real-history comparison as the main study. Repeat across independent threads, orders and builds with blinded human grading, a fixed 16K account and strong retrieval controls. See [decision rules](DECISION-EXPERIMENTS.md).

## Autonomous supervision

The now-completed run used the detached user service `tensoric-width-harness-v3-20261218.service`. SubQ Savant 1.4 reviews the corrected controls, the first two edits, all frozen accounts and the final results in separate metered sessions. It can stop admission, and the controller enforces the limits regardless of its advice. It receives operational counts and aggregate screens. It never writes prompts, changes scores or feeds evaluation information to a builder. The controller checks hashes, usage, settlements and visible IDs, saves partial outcomes and writes the report at each stage. Both controls must qualify and at least one of the first two edits must pass. The controller can record individual failures and continue with usable arms. There is no automatic restart or quality retry.

Revision 3 allows up to 28 new calls, including four supervisor decisions, twelve editors and up to twelve readers. The estimated maximum is $0.308352 at project rates. Reused calls incurred their costs in the earlier run. The service finished on 18 December 2026.

From the original project directory, read the final status.

```sh
cat runs/width-harness-v3-20261218/REPORT.md
cat runs/width-harness-v3-20261218/status.json
```

Full replay uses the original local receipts and token cache. The unit tests also run in a clean checkout.

```sh
export PYTHONPATH=.:runs/overnight-libs TIKTOKEN_CACHE_DIR="$PWD/runs/overnight-token-cache"
python3.12 -B -m unittest discover -s tests -p test_width_harness.py
python3.12 -B -m competition.semantic.width_harness --replay
```
