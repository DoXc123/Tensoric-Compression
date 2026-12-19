# STATE — Tensoric Compression
<!-- cap 80 lines. /handoff rewrites this file; history → archive/. Git facts are derived, never typed. -->
**Updated:** 2026-12-19 · thin-slice-live

## Now
**The repo is being prepared as the contest entry for Best Coding Application** (closes 2026-12-19, 08:59 Berlin). Jingle
Jangle and Divergence-Eye are separate entries with their own sessions, and they share the Savant key.
- **Owner's framing, 2026-12-19:** we pursue the idea and say openly that the time wasn't enough to test it fully.
  The 8M compression is the headline and the reason for the idea: can a 4M-window model plus compression handle huge collections
  better than known methods? The challenge is separating **conceptual** from **deterministic** information.
  The [README](README.md) follows that, with use cases labelled as goals. The old README is now [EARLIER-WORK](docs/EARLIER-WORK.md).
- **First sign for the vision:** in the thin slice, connecting across all 40 reports beat 2 at a time on cross-document questions in
  6 of 6 collections, with smaller files → [results](docs/THIN-SLICE.md#results). Small, templated, exploratory.
- **Judge-facing plan** → [PLAN](docs/PLAN.md).
- **8M result** re-created on 2026-12-19 with matching hashes, plus new compressor baselines →
  [scale experiment](competition/CONTEXT-SWEEP.md#against-standard-compressors). Structure was supplied, data synthetic.
- **Two complete live runs** of the [codebase trial](docs/CODEBASE.md#results). Right of 52, run 1 / run 2: BM25 41 / 45,
  200K 23 / 38, 1M 30 / 23, full 25 / 21. No claim about context size is supported.
- **Repaired full read, 15 paid readers on 2026-12-19** (about $0.48), right of 52 with notation forgiven: engine 48, 50, 49 · name lookup
  48, 48, 49 · BM25 33, 34, 43 · map alone 27, 32, 28 and 23, 25, 29. The engine beats BM25. The map alone doesn't, and the findings add
  nothing measurable over lookup → [details](docs/CODEBASE.md#the-repaired-full-read-against-search). The old full rows are invalid (KI-007).
- **Presentation, owner's direction 2026-12-19:** lead with the codebase engine as one application. The 8M read is the capacity result.
- Run 2 (`runs/codebase/artifact-r1`) finished 02:13 with its `memory` call held. The capped run `matched-r1` is incomplete.
- Follow-ups: [COMBINED](docs/COMBINED.md) (live readers, no gain over expanded BM25) and [v0.6](docs/V0.6.md) (offline).

## Next
0. Join the halves (M9): model-found structure on a real collection larger than the window, exact values stored by code.
1. Questions that describe behaviour without naming a function, since lookup answers the named ones. Grade with notation forgiven (KI-008).
2. Six paired repeats with shuffled order, scored per artifact token → [matched design](docs/plans/width-matched-design.md).
   Check real read sizes in the ledgers: windows are cut by bytes, so `r1-200k-5` had 301,364 input tokens.
3. Fresh question families about links between distant files, separate from the discovery set.

## Owner questions
- Your foundations list says five but names four. What is the fifth? Candidates are MDL (two-part codes) and sheaf
  theory → `docs/VISION.md` § Mathematical foundations
- Which open-weight model on the RTX desktop should provide token probabilities for M2? → [roadmap](docs/ROADMAP.md)
- Register this repo in `~/projects/workspace/repos.json`?
- Move the root `.py` files into a package in one later refactor, or leave them flat?

## Live branches / WIP
- `thin-slice-live` — engine v0.5, the codebase trial and the contest README · landed on `main` for the public repo (MIT)
- The thin-slice seed campaign is paused at the owner's request by `runs/thin-slice/night/STOP`. Never remove it.
- `steer-back-carriers` — carriers, archive moves and the roadmap · contained in `thin-slice-live`

## Owed human passes
- Draft vision and decision 0001, since 2026-12-18
- Independent review of the v3 width accounts' scope and support (archived, low priority)
