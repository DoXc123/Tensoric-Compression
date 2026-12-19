# Thin slice · live Savant experiments (exploratory)

**18–19 December 2026.** A deadline-driven subset of [EXPERIMENTS.md](EXPERIMENTS.md): E7
(width of the first layer) and a slim E8 (method at matched reader size). There is no win
condition. We report what happens. Code: `planted.py`, `slice_live.py`, `slice_report.py`.

## What runs

For each seed, `planted.py` writes 40 reports (about 26K tokens) with 12 planted measures
and 85 held-out questions. Then Savant 1.4 does all of the following.

1. **Extraction (stage 1).** Savant reads windows of 2, 8 or all 40 reports and writes local claims:
   label, operational definition, cohort, hours and a verbatim quote. The quote must resolve
   to a byte span in the report, or the claim is dropped.
2. **Base writing (stage 5).** Savant reads the extracted claims in windows of the same width and
   writes shared bases, bindings with overrides, and conflicts.
3. **Compile (deterministic).** The compiler repairs any binding that changes a claim's cohort
   or hours, and drops a base that lacks unedited bindings from two distinct reported roots.
   It also drops a base that does not make the whole artifact shorter. The live reconstruction
   check compares cohort and hours. Definition changes require separate review.
4. **Reading.** Savant answers the questions from each arm's context, 10 per call, with status
   and value. Scoring is deterministic against the planted key.

| Arm | What the reader gets |
|---|---|
| T2 · T8 · T40 | Tensoric artifact built at width 2, 8 or 40 reports (extraction and base writing) |
| X1 | Extraction at width 2, base writing at width 40 over those claims |
| NB | Extraction at width 40, no base (flat claims) |
| SUM | Savant's summary of the whole corpus, asked to fit the T40 artifact's size |
| BM25 | Retrieved passages, total size about the T40 artifact's |
| RAW | The corpus truncated to the T40 artifact's size |

## Skipped architecture
The thin slice leaves out the sparse tensor, overlap views, transport maps, witness search,
cycle checks, evidence expansion and LLM merging. False merges are counted against the
planted truth instead of being prevented. Unmapped labels can escape that check.

## Known limits
- The planted corpus uses templates. A builder can learn the template.
- The reader for every arm is Savant, and its errors add to every arm.
- BM25 contexts run somewhat larger than the matched size (reported per arm in prompt tokens).
- While another trial uses the API key, the campaign follows the owner's shared cap.
  At zero it waits. At one it makes one call at a time. It uses up to eight slots alone.

## Supervision

The existing quarter-hour cron entry invokes `slice_supervise_once.sh`. The host checks both
STOP markers, worker lock and slot use, refreshes the report and exception trace, and passes
the observations and eight prior check-ins to `gpt-6.2-sol` through stdin. Sol can tune
the solo cap and handle narrowly scoped Python bugs. The host can restart the existing
campaign when the worker is absent and the shared key is free. Three seed failures leave
that seed for review. A failed supervisor pass is recorded in `night/checkins.md`.

Run `/bin/sh slice_supervise_once.sh --inspect` for one read-only Sol assessment with
host-side report and journal updates. This calls Sol and cannot restart Savant. Local
offline audit commands and the initial findings are in the [exception audit](LOSS-AUDIT.md).

## Results
The campaign is paused. Six of 60 planned collections finished (seeds 1, 3, 4, 5, 6, 7). Seed 2 failed on output length. Portable counts:
[connection-results.json](../examples/connection-results.json). Values are the mean percentage right over collections.

| Arm | All | Cross-document | Far cross-document | Single-document | Protected exceptions | Reader tokens |
|---|---:|---:|---:|---:|---:|---:|
| T2 · all steps, 2 reports | 69.8 | 57.6 | 49.5 | 82.9 | 17/18 | 42,351 |
| T8 · all steps, 8 reports | 70.6 | 59.1 | 61.7 | 82.9 | 14/18 | 37,264 |
| T40 · all steps, 40 reports | 62.2 | 50.4 | 55.5 | 74.8 | 14/18 | 31,039 |
| **X1 · extract at 2, connect at 40** | 76.5 | 68.9 | 74.3 | 84.6 | 18/18 | 38,542 |
| NB · extract at 40, no base | 57.6 | 41.7 | 53.6 | 74.8 | 14/18 | 33,228 |
| SUM · summary | 57.1 | 43.2 | 51.6 | 72.0 | 15/18 | 25,750 |
| BM25 · search | 71.8 | 54.5 | 63.1 | 90.2 | 18/18 | 25,631 |

**Connecting with a wide view helped.** T2 and X1 share the same extracted claims. They differ only in how many reports the
base-writing step sees. For each collection, T2 → X1:

| Seed | 1 | 3 | 4 | 5 | 6 | 7 |
|---|---:|---:|---:|---:|---:|---:|
| Cross-document answers right, of 44 | 24 → 28 | 24 → 27 | 25 → 38 | 27 → 28 | 26 → 34 | 26 → 27 |
| Artifact bytes | 13,558 → 9,847 | 12,856 → 11,998 | 14,223 → 11,178 | 18,129 → 15,142 | 13,405 → 10,218 | 11,110 → 9,173 |
| Claims tied to a shared base | 4 → 36 | 3 → 14 | 14 → 45 | 18 → 49 | 8 → 36 | 2 → 20 |

Cross-document accuracy rose by 11.4 points on average (bootstrap interval 4.2 to 19.7), in 6 of 6 collections (sign-flip
p = 0.031). On far cross-document questions the gain was 24.8 points (11.5 to 37.2), with one tie.

**Read this with care.**
- It is one of many contrasts, with no correction for that. Nothing was declared a primary test for this campaign.
- T40 did not repeat the gain: 50.4 on cross-document questions. Its extraction of seed 4 returned no deadline claims, and
  results on the other five are mixed.
- X1 against BM25 gives +14.4 on cross-document questions (5 of 6 collections) and −5.7 on single-document questions. BM25's
  reader also had a third less text, so this isn't a matched comparison.
- Every collection fits in one small window. This varies how much the connecting step sees, not the model's capacity.
- The corpus is generated from templates.
