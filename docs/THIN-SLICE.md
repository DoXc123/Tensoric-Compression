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
See `runs/thin-slice/<campaign>/report.md`. A copy goes here once the campaign finishes.
