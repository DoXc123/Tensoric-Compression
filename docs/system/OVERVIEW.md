---
covers: ["*.py", "competition/**/*.py", "supervisor/**/*.py"]
verified: ac3198d
---
# Tensoric Compression · system overview
For the proposed engine, see the [technical architecture](../ARCHITECTURE.md) and
[v0.3 format](../V0.3.md). This page describes what runs today.
<!-- cap 150 lines; present tense. Status of each pipeline stage, and the code that implements it. -->

## What it does
Today the repository is a **structured base-plus-delta codec with a deterministic reader**, plus a
large body of offline-verified experiment tooling around Savant. It does not yet discover structure
from prose end to end. The table below maps the vision pipeline (`docs/VISION.md`) to the code.

| Stage | Status | Code | Evidence |
|---|---|---|---|
| 1 · Extract local knowledge spaces | Small, constrained | `savant_compressor.py`, `window_trial.py`, `savant_archive.py` | Predefined claims from short prose. 396/396 at 1 and 2 windows on 108 authored records |
| 2 · Tensor representation | Unary prototype | `claim_index.py` indexes scoped claims without overwriting contradictions | `tests/test_claim_index.py` |
| 3 · Overlapping perspectives | Supplied fields only | `compressor.perspectives()`, `integrated.py` proposals | Groups by given term, clock and cohort |
| 4 · Conceptual transport | Built for calls, offline | `frames.py` forms, `transport.py` for deadlines | `tests/test_engine.py` |
| 5 · Differential compression | **Built** | `compressor.py` (v0.2), `tensoric.py` (Stage 0) | 467 B vs 499 B exact dedup, 1,635/1,635 answers (`docs/V0.2.md`) |
| 5a · Synergy kept as structure | Toy proof | `relational.py`, `higher_order.py`, v0.2 `joint` tables | 24/24 vs 16/24 comparisons (`docs/RELATIONAL-MODELS.md`) |
| 6 · Consistency: reconstruction | Built | every codec test | Exact reconstruction throughout |
| 6 · Consistency: cycles | Built for linked records, offline | `engine.chains`, `engine.cycles` | `tests/test_engine.py` |
| 7 · Compressed global context | Structured only | `large_context.py`, `encoder_trial.py`, `storage_trial.py`, `competition/context_scale.py` | 8M → 3.1M tokens on aligned synthetic records, read live 5/6 (`competition/CONTEXT-SWEEP.md`) |
| 8 · Contextualized retrieval | Built (synthetic) | `retrieval_pilot.py`, `retrieval_archive.py` | Scoped retrieval 1,584/1,584 |

**The key gap.** The live `slice_live.py` uses LLM-written bases in a limited grammar.
The offline v0.3 engines (`base_codec.py`, `semantic_codec.py`, `meter.py`) validate supplied
candidates and recover local readings. Scoped alignment and joint semantic validation
still need to connect discovery to those engines. See the [loss audit](../LOSS-AUDIT.md).

**Engine v0.5.** `engine.py` with `frames.py` stores observed behaviour as shared results plus departures, and connects a writer's proposals to a checked codec for any flat records. `codebase/` applies
it to Python's standard library and checks proposals by running them in a sandbox. See
[CODEBASE](../CODEBASE.md#results) for the two live runs, which don't settle the context-size question. [v0.6](../V0.6.md) adds question-blind discovery,
per-round recompression and an offline execution-assisted retrieval test using the same codec.

## How it's built
- **Codec core (root, standard library).** `compressor.py` stores each rule as a literal or as
  parent + field patch, picks the cheapest per node, and builds a self-contained JSON message.
  `compressor.Reader` answers closed questions from the message alone. `integrated.py` runs the
  public six-study case. `integrated_cases.py` is the independent answer key. `demo.py` builds
  `demo.html` from `demo.template.html`.
- **Finite theory probes (root).** `tensoric.py` (Stage 0 bit columns and XOR residuals),
  `relational.py`, `higher_order.py`, `geometry.py`, `anchors.py`, `semantic_anchors.py`.
  `neural_decoder.py` and `attention.py` need NumPy.
- **Savant trials (root).** `savant_reader.py`, `savant_compressor.py`, `savant_archive.py`,
  `window_trial.py`, `large_context.py`, `wcag_pilot.py`. All are offline by default, with `--live`
  for metered calls and replay from saved streams.
- **Budget and encoder trials (root).** `budget_trial.py`, `distinction_trial.py`,
  `extended_trial.py`, `encoder_trial.py`, `storage_trial.py`, `retrieval_*.py`.
- **`supervisor/`** · Evidence journal, claim builders, packing, a provider boundary with a durable
  attempt ledger and replay, and `supervisor/experiment/` (scheduler, budget, recovery, metered
  calls). This is shared infrastructure for metered runs and for Divergence-Eye.
- **`competition/`** · The width and prose experiment track (paused). `competition/semantic/` holds
  the ten-paper width harness (`width_harness.py`), prose prompts (`prose_prompts.py` reads
  `competition/PROSE-PILOT.md`), corpus tools (`europe_pmc.py`, `sources.py`, `prepare.py`) and
  screening (`screen.py`, `register.py`). `competition/experiments.html` is the showcase of the run.
- **`examples/`** · Portable fixtures and frozen results. **`runs/`** · Local outputs, receipts and
  token caches. Git ignores it, and it exists only on the original machine.

## Run / test
- `sh verify.sh` rebuilds `examples/integrated-results.json`, `examples/differential.json` and
  `demo.html` in a temp directory, compares them byte for byte, then runs every test.
- `python3 -B -S -m unittest discover -s tests -b` runs with the standard library only. Optional
  NumPy and tiktoken tests skip.
- Live experiments need `SUBQ_API_KEY` (or `~/.config/subq/key`) and an explicit `--live`.

## Traps
- Moving a root `.py` file breaks imports in tests and in `competition/`. Do it as one refactor.
- `examples/*.json` and `demo.html` are byte-compared by `verify.sh`. Regenerate them, don't hand-edit.
- Replays that read `runs/` fail in a clean checkout. Their tests skip, and the portable tests use `examples/`.
