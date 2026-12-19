# Width, matched · experiment design

Status: proposed. Harness: `codebase/width.py` (dry run only) plus `codebase.trial --matched`.
This tests whether a wider read discovers more true cross-window connections and writes a better
base, at the same cost. It is not evidence for or against Tensoric yet.

## Claims, measured separately

- **C1 · Discovery.** A wider read proposes more *true* connections whose members sit in different windows.
- **C2 · Base quality.** A wider view writes a shorter total description `L(base) + Σ L(delta | base)`
  with no more false merges, and a reader answers better at matched evidence.

Wider can win C1 and lose C2.

## Why the earlier runs cannot answer it

The v0.5 and combined runs let each arm write as much as it wanted. The 200K arm wrote 13× the
non-reasoning output of the full arm and named 692 functions against 74, so its larger raw counts are
confounded with effort. One build per arm, no repeats, and each arm chose its own discovery
candidates (KI-001).

An offline re-analysis (`runs/codebase/combined/reach-per-unit.json`) normalized the saved counts:

| Arm | across | per 1k written | per 1k non-reasoning | per function | per pair tried |
|---|---:|---:|---:|---:|---:|
| 200k | 37 | 0.081 | 0.458 | 0.054 | 0.017 |
| 1m | 14 | 0.093 | 0.438 | 0.049 | 0.012 |
| full | 1 | 0.034 | 0.164 | 0.014 | 0.003 |

The full arm is last under every denominator. 200k and 1m swap places with the denominator, which is
the sign that the denominator, not the width, drives the ordering. This is descriptive, not an estimate.

## Fixed protocol (from `docs/CAPACITY.md`)

One pass over the same ordered source bytes per arm, each source exactly once, whole packets only,
no overlap, no reopening during reconciliation. Same model, prompt grammar and extraction schema.
Report extraction calls, synthesis calls and reader calls separately.

## Arms

`W200k`, `W1m`, `Wfull`: same pipeline, only the input window differs. Baselines, run once:
`exact-dedup`, `medoid` (existing source as parent, no written base), `bm25-rag`, `summary` at the
artifact's token size.

## Lesson from the first live pilot (2026-12-19)

A hard per-call output cap truncates the model's reasoning before its answer. In one live repeat
nine calls returned `finish_reason=length`, with reasoning alone filling the cap (one 200k read used
29,999 of 30,000 tokens). The 200k and 1m builds were incomplete and the comparison was empty.
Spend was $0.93. Bounding *total* writer output by cutting calls is therefore rejected: it trades a
measurable confound for lost data. `width.Capped` stays available, but it is not the primary axis.

## Matching

The primary matched quantity is the **artifact**, the compressed context a reader actually sees:

- **Artifact tokens** (`o200k_base` of the final `.tensoric.json`) are compared per arm, and
  discovery is scored per artifact token as well as per written token (`width.summarize`).
- **Input** is already equal: one pass over the same ordered source bytes, about 2.6M tokens per arm.
- **Writer output is measured and reported, not hard-capped**, because the model's reasoning length
  is long and variable. Its cost is a separate column, not the quality denominator.
- **The same package order per paired repeat**, shuffled identically for every arm (`trial.ordered`).

If a soft ceiling is ever wanted, it must leave each call enough room to finish; the pilot shows
that an equal-share per call does not.

## Metrics

- **C1.** Confirmed cross-window shared pairs and exceptions, where a pair is *across* iff its
  members lie in different 200K windows of the reference split (`codebase/reach.py`). Strict
  confirmation: two distinct matching returns, no observed difference, copies excluded, pooled tests.
  Reported raw, per 1,000 written tokens and per 1,000 artifact tokens.
- **C2a.** Final artifact tokens (`o200k_base`), redundant share (members bound to base), false merges
  (claimed equal but separated by a witness).
- **C2b.** Held-out reader answers at matched evidence tokens, on target families disjoint from the
  discovery set. The existing `trial.numbers` reports questions, changed, find and across answers;
  matching reader evidence is the next build, not faked by truncation.

## Repeats and pass mark (pre-registered)

At least **six paired repeats**. Pass requires all three over repeats:

1. `Wfull` confirms more cross-window behaviour than `W200k` in 6/6 (sign-flip p = 0.0312) **at no
   larger artifact**, or a higher per-artifact-token rate, and
2. `Wfull` has no more false merges on average, and
3. `Wfull`'s reader is equal-or-better at matched tokens.

Anything less is reported as "not shown", not as a win or a loss.

## Controls

Same-width repeat for noise; a null corpus that fits every arm; order shuffles; reader questions
isolated per task to reduce batch effects.

## Kill criteria

- `Wfull` never beats `W200k` on C1 after matching in six repeats: the width premise is unsupported,
  and multi-window merge (L2) becomes the scale story.
- False merges rise with width: the base is over-merging, and exceptions come first.
- The reader gains nothing at matched tokens even where C1 improves: the artifact is not the bottleneck.

## Cost

The dry run is free. Live repeats need the owner's go and a cost estimate from the v0.5 ledger
(`python3 -m codebase.trial plan`). Each repeat reads about 2.6M input tokens per arm. With writer
output measured rather than capped, one repeat resembles the v0.5 run (about $1.4) plus reader calls.
