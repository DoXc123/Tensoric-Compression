# Phase 1B · How many distinctions fit?

17 December 2026 · [Trial code](../distinction_trial.py) · [Results by family](../runs/distinction-trial/distinctions-168d0789a6d2d65cdaee8f5e9c39ad0225d1a5b2cb9fd3c07c6f050bdd556387.json) · [Analysis](../distinction_summary.py)

**Keep the pilot changes together with each study.** At half the token allowance, storing all changes for admitted studies preserved 72.53% of exceptions. Spreading the same allowance across more studies and filling in changes afterward preserved only 25.35%.

Sharing regular rules across studies also helped when those rules had high overlap. At the 90% overlap setting, the complete shared representation passed 86.15% of visit groups, compared with 69.88% for exact regular rules with the same pilot encoding. At 25% overlap the scores were 69.94% and 69.92%. These are deterministic results on synthetic schedules with known source links.

## What we measured

The original seven-field trial has 960 rules about population, exclusion, instrument and other conditions. A new comparison counts both UTF-8 bytes and tokens of the JSON, including the value dictionary, source identifiers and any ID map. The original seed produced the following results. The outer JSON object adds a few bytes to the earlier standalone rule sizes.

| Original seven-field example | Bytes | Tokens |
|---|---:|---:|
| Cost-aware exact | 47,702 | 16,632 |
| Differential | 40,167 | 15,098 |
| Differential with compact IDs | 36,260 | 13,433 |
| Dictionary exact | 30,780 | 16,611 |
| Dictionary differential | 30,780 | 16,611 |

The smallest artifact by bytes tied between two layouts. Compact differential used the fewest tokens across all three seeds. The encoder chooses references by serialized byte cost. The trial measures the resulting token count separately.

The width experiment uses a separate task so each added field has a testable interpretation. A rule contains one return event and 6, 11, 23 or 47 visit deadlines. Each family has two studies. For each study a base source defines regular deadlines and a pilot source changes some of them. A visit passes when the reader returns both deadlines, both decisions at one hour past the earlier deadline, the correct source IDs and a positive regular-cohort decision exactly at its deadline. Missing answers fail. An omitted pilot change stays unknown.

The development grid crosses four widths, two dictionary sizes (4 or 32 possible deadlines), two targets for overlap between regular schedules (25% or 90%), two targets for pilot exceptions (5% or 40%) and three seeds. Each of the 96 combinations has 24 families. Counts round to whole visits. With six deadlines the low exception setting gives zero changes. The report records realized counts. The same seed and family position recur across settings.

All layouts pay for their dictionary, both stable source IDs, layout tag, width and any references or masks. Source positions serve as compact internal IDs. The order is fixed before scoring. Each cap uses 25%, 50% or 75% of that cell's full dictionary-exact size, measured separately in bytes and tokens. The test packs prefixes of the study list. Each study carries its own pilot source and any earlier dependencies.

| Layout | Regular rule | Pilot rule |
|---|---|---|
| Exact | Literal or exact reference | Literal or exact reference |
| Differential | May also patch an earlier rule | May also patch an earlier rule |
| Mask | Literal or exact reference | Bit mask of changed visits and all replacement values |
| Shared | May also patch an earlier regular rule | Same mask and all replacement values |
| Selective | Same as shared | Reserve masks first, then add replacement values in visit order, one per study per round |

The mask baseline isolates the benefit of sharing regular rules once a simple pilot-specific encoding is available. The comparison with selective packing changes only which studies and edits fit. The latter policy prioritizes coverage of base rules. It is one possible policy for partial records.

## Results

All four complete layouts reconstructed every visit and required source link at full size. The totals below pool the 96 cells. At each cap there are 100,224 visit groups, including 21,888 changed deadlines. Wider schedules therefore carry more weight. Every measured artifact fit its cap. No arm silently treated an omitted change as equivalent to the regular rule.

| Layout | Full bytes | Full tokens | Groups at half bytes | Groups at half tokens | Exceptions at half tokens |
|---|---:|---:|---:|---:|---:|
| Exact | 669,697 | 503,096 | 47.84% | 47.87% | 47.90% |
| Differential | 549,362 | 387,172 | 63.26% | 67.97% | 55.80% |
| Mask | 522,156 | 364,044 | 64.61% | 69.90% | 64.49% |
| Shared | 486,884 | 327,596 | 70.71% | 78.04% | 72.53% |
| Selective | Same as shared | Same as shared | 64.66% | 73.16% | 25.35% |

The shared layout saved **10.01% of tokens relative to mask** at full fidelity and 34.88% relative to exact. At the half-token cap, sharing added 8,158 successful groups over mask, or 8.14 percentage points. A descriptive 95% paired bootstrap interval spans +5.81 to +10.58 points. The analysis resamples 72 seed/family clusters 2,000 times, keeping both studies, all visits and all factor settings together. Family position also determines packing priority, so these intervals reflect the tested order and generator.

| Fields | Full token savings of shared over exact | Added groups over mask at half tokens |
|---|---:|---:|
| 7 | 9.28% | +1.56 points |
| 12 | 28.80% | +5.73 points |
| 24 | 36.73% | +9.55 points |
| 48 | 40.85% | +8.85 points |

At the half-token cap, the added coverage over mask was +8.20 points with four possible deadlines and +8.08 with 32. The difference between the two overlap settings was much larger. The generator supplies the correspondences, the fields are repeated visits and the two studies in each family are adjacent. A fresh test should randomize placement and hold out heterogeneous source definitions before drawing conclusions about scientific transfer.

Token counts use the local `o200k_base` tokenizer on the exact artifact JSON. They exclude prompts, questions, shared decoder code, model inference and any external archive. These runs made no Savant requests. Savant token usage and reasoning accuracy on these layouts remain unmeasured.

## Replay

From the repository root, the saved report can be summarized using the standard library. The command below selects the recorded run by its hash prefix.

```sh
python3 -B distinction_summary.py runs/distinction-trial/distinctions-168d0789*.json
python3 -B -m unittest discover -s tests
```

To regenerate the report with the measured tokenizer, use Python 3.12 and tiktoken 0.14.0. The first tokenizer load may download the vocabulary. The runner writes a content-addressed report. The output directory is ignored by Git.

```sh
uv run --no-project --python 3.12 --with tiktoken==0.14.0 python -B distinction_trial.py
python3 -B budget_trial.py --compact
```

The [corrected compact budget run](../runs/budget-trial/budget-63493c42ffcb40d0d12a93fbfda9b84b410905610e18af814653729df9c6d76d.json) restores external IDs only for scoring. Compact exact and compact differential both passed 132, 420 and 786 of 1,200 groups across the original byte caps. The original compact bytes and hashes determine the budget. The patch-removal regression now deletes a real cost-aware edit before decoding and checks an unaffected parent.
