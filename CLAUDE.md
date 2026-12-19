# Tensoric Compression

@docs/VISION.md
@docs/GLOSSARY.md

A research prototype for LLM-driven conceptual compression of very large text collections:
a shared base plus per-source deltas, typed as redundant, unique and synergistic information.
Shape: research codebase (Python standard library, offline tests, metered model experiments).

## Where things are
| Path | What | Read when |
|---|---|---|
| STATE.md | now / next / questions | session start (/resume) |
| docs/system/OVERVIEW.md | which code implements which pipeline stage, and what is only theory | session start |
| docs/ROADMAP.md | the pipeline milestones and their build status | planning, shipping |
| docs/FOUNDATIONS.md | the math (entropy, transport, tensors, objective) | touching the codec or its theory |
| docs/decisions/INDEX.md | rulings | before reopening a settled question |
| docs/KNOWN-ISSUES.md | live warnings and experiment traps | before debugging or rerunning an experiment |
| docs/CODEBASE.md, codebase/ | the contest entry: engine v0.5 on real code, results and limits | working on the codebase trial |
| competition/ | the paused width and prose experiment track | only when reviving it |
| archive/ | history, old handoffs and status reports | grep only, when unsure, never at start |

## Hard rules
- **Steer by the pipeline.** Judge new work by which stage of the pipeline in `docs/VISION.md` it
  builds or tests. A prompt variant on free prose does not count as Tensoric (see decision 0001).
- **The base must be written, not picked.** A Tensoric base is synthesized by an LLM from many
  sources. Using an existing source as the parent is the baseline, not the method.
- **Count everything the reader needs.** Report artifact bytes, evidence bytes, model tokens and
  answer quality separately. Compare against cost-aware exact storage and strong retrieval.
- **Exceptions are scored on their own.** A high average must never hide a lost exception.
- **Plan offline, run live only with the owner's go.** Every metered script defaults to offline
  planning. Never resend a held call or remove a STOP marker.
- **Use enough repeats.** A width or method comparison needs repeated runs and paired
  uncertainty. One run per arm is a smoke test (see KI-001).
- `runs/` is local and git-ignored (about 726 MiB). Never commit it. Portable fixtures go in `examples/`.
- `competition/PROSE-PILOT.md` is read by code (`prose_prompts.py`). Its quoted blocks are prompts.

## Commands
- test: `sh verify.sh` (rebuilds the codec artifacts and demo byte for byte, then runs every test)
- quick: `python3 -B -S -m unittest discover -s tests -b`
- demo: `python3 -B demo.py --serve`, or open `demo.html`
