# STATE — Tensoric Compression
<!-- cap 80 lines. /handoff rewrites this file; history → archive/. Git facts are derived, never typed. -->
**Updated:** 2026-12-18 · thin-slice-live

## Now
**A live Savant run is in flight**, started 2026-12-18 at 20:59 Berlin: Tensoric on a codebase at 200K, 1M and full
context, one run, high reasoning, no spending cap (owner's rulings). Read [CODEBASE](docs/CODEBASE.md) first. There are
no results until `runs/codebase/main/report.json` exists.

This is the contest entry for Best Coding Application. It closes 2026-12-19, 08:59 Berlin. Jingle Jangle and
Divergence-Eye are separate entries with their own sessions, and they share the Savant key.

## Next
1. When the run ends, read `runs/codebase/main/report.json` and compare the three sizes: findings across 200K windows,
   questions right, tokens written, and whether any build has a held read. Say what one run cannot show
   → [CODEBASE](docs/CODEBASE.md)
   - Caveat to report: windows are sized by bytes, so read `r1-200k-5` (character tables) had 301,364 input tokens and
     `r1-1m-1` had 1,046,431. Check every read's real size in `runs/codebase/main/ledger.jsonl`.
2. Write the contest README so that it leads with that result, then prepare the public repo → [README](README.md)
3. Decide with the owner whether to add repeats. Six are needed for the pass mark. Size windows by real tokens first
   → M7 in the [roadmap](docs/ROADMAP.md)

## Owner questions
- May the engine, the codebase trial and the earlier v0.3 work be committed? Most of it is untracked → `git status`
- Your foundations list says five but names four. What is the fifth? Candidates are MDL (two-part codes) and sheaf
  theory → `docs/VISION.md` § Mathematical foundations
- Which open-weight model on the RTX desktop should provide token probabilities for M2? → [roadmap](docs/ROADMAP.md)
- Register this repo in `~/projects/workspace/repos.json`, and add a remote? The contest needs a public repo.
- Move the root `.py` files into a package in one later refactor, or leave them flat?

## Live branches / WIP
- `thin-slice-live` — engine v0.5 and the codebase trial, largely uncommitted · no remote (run `git status`)
- The live run — check it with `pgrep -af "codebase.trial run"` and `cat runs/codebase/main/ledger.jsonl`. If it stopped
  before `report.json` exists, run `python3 -B -m codebase.trial run --live --beside` again. Finished reads are reused
  from disk and not paid for twice. Don't edit `codebase/` or the engine before it ends, or the saved reads may not match.
- The thin-slice seed campaign is paused at the owner's request by `runs/thin-slice/night/STOP`. Never remove it.
- `steer-back-carriers` — carriers, archive moves and the roadmap · contained in `thin-slice-live`

## Owed human passes
- Draft vision and decision 0001, since 2026-12-18
- Independent review of the v3 width accounts' scope and support (archived, low priority)
