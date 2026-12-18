# What Tensoric has demonstrated

17 December 2026 · [Guiding hypothesis](../HYPOTHESIS.md) · [Decision experiments](../competition/DECISION-EXPERIMENTS.md) · [New offline results](research-audit.json)

**Continue the research, but spend the next model budget on one controlled test of discovery.** I would use exact lookup for known IDs today. For reusable accounts of unfamiliar prose, I would fund a comparison with an excellent summary and retrieval. I would not yet make either application depend on a wide Tensoric builder.

The best working hypothesis is narrower than “more context improves understanding.” When a later passage changes the meaning of an earlier one, having both originals available *while deciding what to keep* may preserve a qualification that even a good rolling account discards. That is valuable if a fresh reader can use it later without merging distinct cases. A wider window can also bury the passage or make a compact answer harder to decode.

## Where the evidence stands

| Claim | Best evidence and strongest limitation | Judgment |
|---|---|---|
| Sharing repeated structure buys capacity | On the [8M structured history](../runs/evaluation-20261217/EVALUATION.md), 43 of 48 fields shared gave 4,494,573 → 3,097,972 local archive tokens with exact reconstruction. With 12 shared, the differential archive cost one extra token. Neighbors and field alignment were supplied. | Strong within this generator. No general 31% saving. |
| A fixed budget can preserve more important exceptions | In [Phase 1B](PHASE-1B.md), at half the exact token budget, shared versus mask retained 78.04% versus 69.90% of groups. At low overlap the gap was 0.02 points. Keeping complete changes versus spreading partial records retained 72.53% versus 25.35% of exceptions. | Useful design result. Allocation matters at least as much as representation in this test. |
| Incremental value over simpler codecs | [Cost-aware exact matched differential](../archive/2026-12/RESUME.md#17-december-encoder-comparison) on both 27K and 81K original-ID archives. The [calibrated synthetic test](../competition/RATE-DISTORTION.md) gained 13 complete studies at 16K, 922 versus 909. [WCAG](SAVANT-FINDINGS.md#real-source-pilot) saved 21.6% over exact on the artifact alone and 3.4% including evidence. | Depends on the baseline and overhead. Charge everything the reader needs. Distinguish storage bytes, prompt tokens and task accuracy. |
| A model can extract or use some distinctions | [WCAG](SAVANT-FINDINGS.md#real-source-pilot) reproduced 3 curated profiles and 21/21 checks for every codec. The [small chain trial](../runs/savant-reader-first-live-replay.json) went from 29/34 direct to 34/34 stepwise. [Selected structured rules](LARGE-CONTEXT.md#what-changed-with-lookup) beat selected prose 36/36 to 30/36 on three synthetic families. | Encouraging for retrieval plus explicit rules. Supplied interpretations, narrow domains and single runs limit transfer. |
| Width improves discovery | At sufficient output allowance [one versus two extraction windows](LARGE-CONTEXT.md#extraction-across-windows) tied at 396/396 with identical artifacts. Raw 128K and 3.2M tied at 18/18 on the three mutually completed profiles. The [six-profile audit](../runs/evaluation-20261217/EVALUATION.md) found 36/36 scheduled at both 256K and 512K, and 24/36 at 3.2M with two failed profiles. | No clean positive evidence. Failures affect service reliability. Completed comparisons are selected and near ceiling. Raw questions were visible from the outset. |
| Wide relational compression beats equally wide summarization on new questions | The [repository experiment](../competition/REPOSITORY-COMPRESSION.md) specifies that contrast. No scored comparison of those builders on real histories was found. | **Open.** This is the central missing result. |
| Supervision and the dictionary work end to end | [Closed supervision](../runs/evaluation-20261217/EVALUATION.md) passed 6/48 scheduled reviews, with 16 unavailable, 21 citation-only failures and 5 wrong verdicts. Plain and Tensoric produced identical decoded prompts in all 32 matched closed and expanded pairs. Five of six [repair forks](../runs/load-20261217.JM9vNyCl/REPORT.md) failed. The [semantic register](../runs/semantic-offline-20261217/REPORT.md) was a fixture. | Weak operational evidence for supervision. Scientific accuracy and repair benefit remain unmeasured. |

The original [finite models](RELATIONAL-MODELS.md) and [decoder experiments](HIGHER-ORDER.md) explain why this distinction matters. A code can preserve comparisons while discarding absolute values. Two codes can also preserve identical information while a particular reader succeeds on only one. Neither observation establishes that a model can *find* safe equivalences in prose.

## What changed on inspection

### The larger archives expose a reader problem

I reproduced the [frozen six-profile audit](../runs/evaluation-20261217/results.json) and separately replayed the saved direct reads below, including the later 4.8M profile. I regenerated the raw sources, decoded each archive byte for byte, selected retrieval rows using only public service IDs, and checked the request bodies, receipts and scores. The original freeze stays intact. The continuing raw queue is outside the added comparison.

| High-overlap source | Plain exact | Tensoric exact | ID lookup exact | Provider input, plain / Tensoric / lookup |
|---|---:|---:|---:|---|
| 4.8M | 6/6 | 4/6 | 6/6 | 2,697,130 / 1,870,334 / 1,190 |
| 8M | Infeasible at 3.2M | 5/6 | 6/6 | — / 3,117,462 / 1,190 |

The later profile changes the matched archive tally from 24/24 each to **30/30 plain and 28/30 Tensoric** across five profiles. Local 4.8M archive savings were 31.1%. The Tensoric call took 167.4 seconds against 150.5 for plain and generated 9,628 versus 5,629 tokens. Lookup still needs the indexed source. These are individual calls, with repeated services and a common generator seed.

All three Tensoric misses in the table involved **two middle services, inherited production values and correct source IDs**. Service 11,327 inherited limits 107 and 33. The reader gave 238 and 159. Service 18,873 inherited 103 and the reader gave 152. The [generator](../supervisor/experiment/scale_live.py) always probes odd services near the start, middle and end. Position, example difficulty and inheritance are confounded. This pattern motivates a controlled test, with no causal conclusion yet. [Lost in the Middle](https://aclanthology.org/2024.tacl-1.9/) gives independent reason to vary position.

### The planned scientific test can pass without demonstrating discovery

I used the [18 provisional decisions](../competition/semantic/questions.json), distinct from the original six-question coverage file. These are **passage availability** results. None measures whether a reader can explain a finding.

| Offline selection | Decisions with all required passage sets |
|---|---:|
| First narrow packet, 91,950 planned source tokens | 18/18 |
| Question-blind abstracts, 14,925 tokens | 13/18 |
| Question-aware paragraph BM25, 8K / 120K | 12/18 and 14/18 |
| Question-aware whole papers by best paragraph, 120K | 15/18 |
| Same whole-paper search with the three paper titles supplied for G6, post hoc | 18/18 |

All three whole-paper misses were G6. Its questions reference a reviewed set or letters A–C, while the public papers use opaque IDs. Naming that set repaired all three coverage failures. Supply the same scope to every reader and search engine at question time. The six labeled families reuse three papers. They cannot serve as six independent replications.

Four problems need resolving before interpreting a live comparison.

1. **The zero cross-packet count is a bookkeeping error.** [Preparation](../competition/semantic/prepare.py) writes target DOIs. The [planner](../competition/semantic/experiment.py) looks them up as document IDs. Resolving them gives 11 directed citations, five crossing packets. A question-blind grouping of connected papers puts all 11 within packets using four packets under 96K each. The provisional key still fits in the first packet either way. A citation across a boundary is only a candidate for a test.
2. **The saved regrouping arm passes papers in the original order.** Its packet manifests are identical. The new offline grouping is a working comparison for this corpus. Its effect on answers is unknown.
3. **The output budgets differ.** Wide can emit 24,576 tokens total. Narrow has 32,768 across five calls but only 6,556 on the last one. Regrouped has 5,463 on the last call. If the final call must write a 16K account it cannot use the advertised space. If code concatenates and packs intermediate claims, that evaluates a different compressor. Keep the two studies separate.
4. **The [scorer](../competition/semantic/register.py) checks verdicts and required IDs.** Feeding it correct labels and citations from the key passed 6/6 groups with zero explanations, scope statements or transfer lists. This is a scorer check with privileged access. It cannot establish quality. G3 reverses an unsupported conversion and leaves the verdict unchanged. G5 needs separate credit for dimensions and uncertainty. G6 needs an enumerated set with positive examples to measure recall. Use these as development controls until reviewed.

The [offline audit](../competition/research_review.py) leaves the historical runner and reports untouched. The saved plan still has these issues. A clean replay certifies reproducibility of the recorded behavior.

## What is worth claiming

A goal, hidden questions and fixed reader already appear in [GACC-Bench](https://arxiv.org/abs/2610.21893). [GraphRAG](https://arxiv.org/abs/2404.16130) builds reusable relationships and community summaries. [Document-order retrieval](https://aclanthology.org/2025.emnlp-main.1656/) has matched more complex retrieval approaches on multiple QA benchmarks. These precedents set the comparison standard. They do not predict Savant's result here.

The interesting contribution would be showing **which specific, source-backed distinctions survive joint reading, how many fit, and when retrieval cannot recover the loss at comparable cost**. I expect the strongest near-term system to combine retrieval with short, explicit accounts of shared rules and exceptions. My confidence in a general advantage from width alone is low. A reproducible advantage on dispersed, weakly linked decisions would change that assessment.

## Reproduce from the project root

The local run directories, Python 3.12 and cached tokenizer are required. The audit reads saved calls only. All coverage budgets are local estimates.

```sh
export PYTHONPATH=.:runs/overnight-libs TIKTOKEN_CACHE_DIR="$PWD/runs/overnight-token-cache" PYTHONHASHSEED=0
python3.12 -B runs/evaluation-20261217/audit.py | cmp - runs/evaluation-20261217/results.json
python3.12 -B -m competition.research_review | cmp - docs/research-audit.json
python3.12 -B -m unittest discover -s tests -p 'test_research_review.py'
```
