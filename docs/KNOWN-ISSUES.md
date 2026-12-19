# Known issues · Tensoric Compression
<!-- cap 150 lines. Found → add with the next KI-NNN id; fixed → delete in the fix commit (`fixes KI-NNN`). -->

### KI-001 · Width harness v3 cannot detect an effect  (since 2026-12-18)
Symptom: there are 9 overlapping questions from about 2 independent cases, with one build per arm.
Scores range from 1 to 5 out of 9, so differences of ±1 to 3 are noise. Where: `competition/semantic/width_harness.py`,
`examples/width-v3-summary.json`. Workaround: before claiming anything, repeat each arm 20 or more times
(a full run costs about $0.09) and report paired intervals.

### KI-002 · Split drafts give the editor more material than the joint read  (since 2026-12-18)
Symptom: the model writes about the same length per call. Tensoric W drafted 2,150 tokens and 109
citations, against 3,718/156 (X) and 3,051/149 (Y). Conventional: 2,142/43 against 3,140/153 and
3,123/155. The editors' accounts (2,030–3,089 tokens) never reached the 4,096 cap. This confound
favours split reading. Workaround: equalize draft length, or sweep the output budget.

### KI-003 · The strict evidence screen has a 7/9 ceiling on the originals  (since 2026-12-17)
Symptom: reading the original papers passes only 7/9 strict checks, because threshold answers lack
P243. The screen demands specific paragraph IDs and rejects valid alternative citations.
Workaround: grade whether the cited passage supports the claim, with human adjudication.

### KI-004 · Hand-parsed JSON fails under long generations  (since 2026-12-18)
Symptom: 2 of 12 v3 edits failed with invalid JSON (CX-search, TY-notes). In v2, reasoning used
16,153 of 16,384 generated tokens. Workaround: use structured or tool-call output, and give reasoning
its own budget.

### KI-005 · The prose experiments do not test Tensoric  (since 2026-12-18)
Symptom: the "Tensoric" and "conventional" builders differ by one prompt paragraph. Both write
free prose, with no base, no deltas and no codec. Results there say nothing about base + delta.
See decision 0001 and `docs/system/OVERVIEW.md`.

### KI-007 · The engine drops findings that use dotted names  (since 2026-12-18)
Symptom: Savant's full read wrote `ast.dump`, and `engine.accept` knows only `ast:dump`. Every finding of the full arm was
dropped in both live runs, so its scores don't measure the method. The other sizes lost a few. Where: `engine.py`,
`codebase/trial.py`. Workaround: `codebase/combined.py` `prepare()` repairs names that match exactly one record, for every size.
Reader answers with the repair: `codebase/repaired_trial.py`, 2026-12-19. `codebase/trial.py` itself still has no repair.

### KI-008 · The strict grader punishes notation  (since 2026-12-19)
Symptom: `trial.same` marks `'c'` wrong for `c`, and a string without its quotes wrong. Strict totals moved by up to 17 of 52 between
repeats. Scores of the two earlier runs are affected too. Workaround: `repaired_trial.notation`. Report both scores.

### KI-006 · Historical links into runs/ and the archive  (since 2026-12-18)
Symptom: many docs link to `runs/...`, which exists only on the original machine. Links to the old
HANDOFF, RESUME, STATUS and ROADMAP now point into `archive/2026-12/`. Files inside the archive keep
their original relative links, which may break. Workaround: grep the archive and don't edit it.
