# Handoff 2026-12-18 · thin-slice-live

> History, not a resume point. It shows the session as it stood at
> `1ec650e` (HEAD, no remote). The next session starts from `STATE.md` (`/resume`).

## Session log
- Set out to: continue Tensoric on a codebase, and make the engine match the owner's original idea.
- Got to:
  - Engine v0.5 (`engine.py`, `frames.py`): shared results once, departures per member, partial maps between argument
    frames, joint tables, counterexample search, chain and cycle checks, copies counted as one witness.
  - Context-size experiment (`codebase/trial.py`, `codebase/reach.py`): 200K, 1M and full windows, no output limit,
    findings across 200K windows confirmed by running the code. See `docs/CODEBASE.md`.
  - Owner's rulings: sizes 200K, 1M and full. High reasoning. No spending cap. One run instead of six.
  - Pilot 1 (full, low reasoning) finished and found little: `runs/codebase/pilot-1`.
  - Pilot 2 (full, medium reasoning) was stopped unfinished: `runs/codebase/pilot-2/NOTE.md`.
  - The one run started at 20:59 and was still going when this was written.
- Commits:
```
1ec650e Hold the research until the other live trial finishes (shared cap 0)
d07a3da Gate Savant calls by tokens and requests per minute too; lock the campaign
b01c500 Supervise by cron: one Sonnet pass every 15 minutes that resumes from checkins.md
57a0f5a Lock the campaign to one Savant slot at the owner's request
03b093a Key the reader schema by question ID so no question can be dropped
5fb83f2 Validate reader replies and retry degenerate ones; batch 10 questions
e040429 Supervise the live campaign with headless Sonnet and an adaptive Savant gate
4d4f92e Add the thin-slice live experiment: planted corpus, Savant pipeline, report and watcher
93db6aa Record the same-model width reading and add the Savant audit of Codex's reply
b07d9c5 Hand the math fold-in to Codex as an offline design round
0f22cb4 Steer the repo back to base-plus-delta Tensoric with carriers and a pipeline roadmap
```
- Uncommitted at handoff:
```
 M README.md
 M STATE.md
 M docs/ROADMAP.md
 M docs/THIN-SLICE.md
 M docs/plans/codex-math-to-code.md
 M docs/system/OVERVIEW.md
 M slice_supervise_once.sh
 M slice_supervise_prompt.md
?? archive/2026-12/STATE-2026-12-18-1842.md
?? base_codec.py
?? capacity_trial.py
?? claim_index.py
?? codebase/
?? docs/ARCHITECTURE.md
?? docs/CAPACITY.md
?? docs/CODEBASE.md
?? docs/LOSS-AUDIT.md
?? docs/V0.3.md
?? engine.py
?? examples/v03-documents.json
?? examples/v03-semantic.json
?? examples/v03-wide-control.json
?? factors.py
?? frames.py
?? grounding.py
?? meaning_trial.py
?? meter.py
?? semantic_codec.py
?? slice_audit.py
?? slice_replay.py
?? slice_supervise.py
?? tensoric_network.py
?? tensoric_network.template.html
?? tests/test_base_codec.py
?? tests/test_claim_index.py
?? tests/test_codebase.py
?? tests/test_engine.py
?? tests/test_meaning_engines.py
?? tests/test_semantic_codec.py
?? tests/test_slice_supervision.py
?? tests/test_wide_control.py
?? transport.py
```
- Traps hit (not yet written down anywhere):
  - Windows are sized by bytes. Character-table modules (`encodings.cp*`) are far denser in tokens, so read
    `r1-200k-5` had 301,364 input tokens by Savant's count, and `r1-1m-1` had 1,046,431.
  - Read `r1-200k-4` used 16,256 of its 16,412 output tokens on reasoning and reported no finding.
  - One run cannot meet the pass mark, which needs six.
- Next session is for: reading the result of the run, then the contest README.

## Outgoing STATE.md (verbatim)
# STATE · Tensoric Compression
<!-- cap 80 lines. /handoff rewrites this file; history → archive/. Git facts are derived, never typed. -->
**Updated:** 2026-12-18 · 19:50 Berlin · codebase trial

## Now
**Focus: Tensoric on a codebase.** Read [CODEBASE](docs/CODEBASE.md) first, then section 11 of the
[architecture](docs/ARCHITECTURE.md). Engine v0.5 (`engine.py`, `frames.py`) and the trial (`codebase/`) are built and tested offline
on Python's standard library: 2.4M tokens, 17 planted changes, 52 frozen questions. **One pilot read was sent on
18 December (`runs/codebase/pilot-1`). There are no results yet.** Cut-off answers are now kept and never resent silently. Verification ran 542 tests and the byte-identical legacy checks. Nothing of this is committed.
v0.5 stores behaviour itself as base + delta: shared results once, departures per member, partial maps, joint tables
and chain checks. Shared bases cut the copied facts by about 14%, and counting alone finds nearly all of that.

Contest entry for this repo: Best Coding Application. It closes 2026-12-19, 08:59 Berlin. Jingle Jangle
(`~/projects/jingle-jangle`) and Divergence-Eye are separate entries with their own sessions.

The thin-slice seed campaign is paused at the owner's request by `runs/thin-slice/night/STOP`. Seeds 1 and 3 to 7
finished. The earlier state is in `archive/2026-12/STATE-2026-12-18-1842.md`.

Offline v0.3 now covers byte and KT accounting, flat bases, local proofs, sparse claim views,
typed deadline maps, cycle diagnostics and bounded joint projection. v0.2 is unchanged.
The source-template control preserved 180/180 fully specified pilot deadlines. Five protected
questions are ambiguous by label alone. The cached audit flagged ten inherited hour mismatches.
See [architecture](docs/ARCHITECTURE.md), [loss audit](docs/LOSS-AUDIT.md) and [wire](docs/V0.3.md).
Verification ran 490 tests with 8 skips and byte-identical legacy examples and demo.

The [3D network explorer](runs/visualizations/tensoric-network.html) uses 41 source-local
terms from synthetic seed 5. Pair details show cohort, source text and evidence spans.
Both 2D and 3D fits had 0.94% distance stress over 36 connected pairs. Regenerate with
`python3.12 -B tensoric_network.py`. The core is ready for a bounded psychology pilot.
A field trial still needs a frozen real corpus and independently adjudicated held-out pairs.

## Next
0. Codebase trial, live: the owner approved one run at 200k, 1m and full with high reasoning and no spending cap
   (18 December). Results go to `runs/codebase/main/report.json`. One run describes, it does not prove.
   Then a README that leads with the result.
1. Calibrate a compact source-span output format. The 1M-scale control needed about 201k
   reference output tokens for full quotations against a provisional 32k allowance.
2. Freeze one corpus, cap the same model by tokens and partition once per arm. The offline
   799,797-token control took 5 vs 1 calls at 200k vs 1M. The 999,858-token control took 6 vs 2.
   No large live trial has been launched. Obtain owner approval before metered experiments.
3. Extend the planted source checks to general extraction, preserve local definitions where
   translations lack evidence, and disambiguate protected questions by event and clock.
   For the psychology pilot, score jingle/jangle proposals against held-out adjudication
   and evaluate how well the 3D view preserves graph distances.
4. Owner review of draft vision and decision 0001 remains open.

## Owner questions
- Your foundations list says five but names four. What is the fifth? Candidates are MDL (two-part
  codes) and sheaf theory → `docs/VISION.md` § Mathematical foundations
- Which open-weight model on the RTX desktop should provide token probabilities for M2?
- Register this repo in `~/projects/workspace/repos.json`, and add a remote?
- Move the root `.py` files into a package in one later refactor, or leave them flat?

## Live branches / WIP
- `steer-back-carriers` · carriers, archive moves and the new roadmap · not merged (no remote exists)

## Owed human passes
- Independent review of the v3 width accounts' scope and support (archived, low priority now)
