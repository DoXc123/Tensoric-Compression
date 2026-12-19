# Earlier work

This is the project README as it stood before the codebase trial. It covers the v0.2 codec, the small
synthetic experiments and the paused ten-paper width study. Run every command from the repository root.
For the current state, start at the [README](../README.md).

> The width study below compared two prompts on free prose. It did not test a base plus deltas
> ([decision 0001](decisions/0001-tensoric-is-llm-base-plus-deltas.md)).

**[Explore the ten-paper experiment](../competition/experiments.html)** · [Try the structured codec](../demo.html) · [Handoff and audit](../archive/2026-12/HANDOFF.md) · [Codec and format](V0.2.md) · [Research hypothesis](../HYPOTHESIS.md) · [Competition replay](../competition/replay.html)

## Try the compressor

Open `demo.html` locally in a browser. It works offline as a single file. At hour 24, study A accepts a return and D rejects it. Choose **Drop D’s exception** to see how saving 15 more bytes changes the answer and breaks 24 checks. Choose **Differential** to restore the distinction. Select any study for the original wording and stored rule.

[![Tensoric showing the difference between study A and study D at hour 24](demo.png)](../demo.html)

**For a live demonstration**, run `python3 -B demo.py --serve` from the project root with Python 3.12+. Open the printed local URL. Enter any whole return and notification hours from 0 to 999999, or leave a field blank for missing data. Select **Compress and read**. Python rebuilds the artifacts and queries the closed reader. Press Ctrl+C in the terminal to stop.

You can also run the encoder and reader directly. Neither mode needs packages or an API key.

```sh
python3 -B integrated.py --out runs/demo
python3 -B integrated.py --read runs/demo/differential.json --question '{"type":"episode","id":"D","cohort":"regular","hour":24,"notice":0,"goal":true}'
python3 -B demo.py
```

The second command prints `"no"`. The last command rebuilds the interactive replay from the Python codec. The [six-study fixture](../examples/integrated.json) yields **467 bytes and 1,635/1,635 correct answers** with differential encoding, compared with 499 bytes for exact deduplication and 524 for full rules. The shared layout also achieves 467 bytes. These counts exclude source prose and code. Recovering arbitrary prose or discovering new relationships from it remains a research question.

Run `sh verify.sh` on Linux or WSL for the offline suite and byte comparisons. See the [handoff](../archive/2026-12/HANDOFF.md) for the recorded Savant trials, optional dependencies and limits.

## Explore the Tensoric Network in 3D

Run `python3.12 -B tensoric_network.py` and open the printed file in a browser. The explorer uses the verified v0.3 synthetic deadline control. Drag to orbit, scroll to zoom, and select a source-local term to see its scoped jingle and jangle pairs and their source passages.

The layout fits unweighted shortest-path distances within connected components. Equivalence and implication links each contribute one undirected hop for navigation. Pair evidence retains the original cohort and implication direction. Jingle and unresolved links are overlays. Spacing between disconnected components is arbitrary. The header compares normalized distance stress in two and three dimensions over the same connected pairs.

## Context width results · 18 December 2026

Open [the experiment showcase](../competition/experiments.html) locally to compare the recorded answers, sources and drafts. Start with **A recovered rule** to see how paragraph P097 changed the answer. Then inspect **A misleading pass** to see the same restriction slip through automated grading.

**Does a larger context window improve Tensoric Compression at a fixed output budget?** The [ten-paper harness](../competition/WIDTH-HARNESS.md) compares joint reading with two narrower reading schedules. Each draft gets two editors. One can reopen original paragraphs selected by the builder.

**This run found no consistent benefit from wider context.** Ten of twelve edits were usable. The two complete comparisons favored split reading on the strict evidence screen. The two incomplete comparisons each lost one split edit to invalid JSON. The best edited account passed 5/9 checks, compared with 7/9 on originals and 9/9 on selected passages. The questions overlap and independent review is pending. See the [score table and limits](../archive/2026-12/HANDOFF.md#width-experiment), [frozen summary](../examples/width-v3-summary.json) and [research brief](CONTEXT-WIDTH.md).

## Where to start

| Goal | Entry point |
|---|---|
| Understand the target engine | [Technical architecture](ARCHITECTURE.md) and [proposed v0.3 wire format](V0.3.md) |
| Try a small example | [One episode](#start-with-one-episode) and [offline commands](#reproduce-stage-0) |
| Inspect the compressor | [Codec](../compressor.py), [integrated example](../integrated.py) and [protocol](PROTOCOL.md) |
| Follow the scientific study | [Width and evidence experiment](../competition/WIDTH-HARNESS.md), [reader pilot](../competition/SEMANTIC-DISCOVERY.md) and [decision rules](../competition/DECISION-EXPERIMENTS.md) |
| Explore the competition work | [Experiment index](../competition/README.md), [supervisor](../supervisor/experiment/INTEGRATION.md) and [project history proposal](../competition/REPOSITORY-COMPRESSION.md) |
| Explore the theory | [Foundations](FOUNDATIONS.md), [related work](RELATED-WORK.md) and [roadmap](ROADMAP.md) |

Run commands from the repository root. The small examples use Python 3.12+ and the standard library. See the [research review](RESEARCH-REVIEW.md) and [historical checkpoints](../archive/2026-12/RESUME.md) for earlier work. The [examples](../examples/) directory contains portable fixtures. Local reports, receipts and token caches live under `runs/`, which Git ignores. Replays that use those files require the corresponding local run.

## Start with one episode

Someone returns to a task after 48 hours and keeps their original goal. Three invented studies describe the same episode.

| Study | Local term | What the study measures | Result |
|---|---|---|---|
| A | commitment | Returned within 24 hours | No |
| B | resumption | Returned within seven days | Yes |
| C | commitment | Retained the original goal | Yes |

A keyword match would group A and C. A comparison of observation windows links A and B. The direction matters. A positive in A implies a positive in B under the same conditions. The reverse fails on this episode. C measures a separate property.

**Overlapping Perspectives** brings the same episode into view by term, observation, time window and source. **Differential Context Compression** encodes repeated observations once and keeps the differences. Before accepting a proposed equivalence, search for an episode that would change the answer. Preserve its evidence.

## Reproduce Stage 0

```sh
python3 -B tensoric.py
python3 -B relational.py
python3 -B -m unittest discover -s tests -p 'test_tensoric.py' -v
```

[Three invented study instructions](../examples/frames.json) and [four manually labeled relationships](../examples/relations.json) illustrate the data contract. The tests check quote locations and witness outcomes. The encoder receives the field definitions directly. It does not infer them from prose.

### What the experiment found

Each row below represents 256 episodes × 6 binary observations. Every encoder reconstructed all 1,536 cells exactly. Lengths count logical payload bits under a shared six-field schema.

| Sample | Independent columns | Match labels | Match observation families | Try every prior column |
|---|---:|---:|---:|---:|
| Shared observations | 1,558 | 1,558 | 858 | 858 |
| Independent random bits | 1,558 | 1,558 | 1,558 | 1,558 |
| Confounded sample | 1,558 | 1,314 | 858 | 614 |

The 858-bit encoding saves 44.9% of the shared sample. Omitting its corrections still gives **99.74% cell accuracy and 0/4 late returns**. Inspect rows 38, 39, 103 and 143. This is why the benchmark scores exceptions separately.

The unrestricted encoder ties or beats the guided encoder on these data. In the confounded sample, returning early happens to coincide with keeping the goal. Reusing the bits is safe for these rows. Declaring the definitions equivalent would make a false prediction on a new episode. A short encoding alone cannot validate a scientific interpretation.

These are deliberately constructed examples. Sizes exclude shared instructions, model weights, source text and code. No text compression ratio, scientific validity or advantage from a larger context window follows from this result.

## Phase 1B · Distinctions under a fixed token budget

The [96-cell synthetic trial](PHASE-1B.md) measured how many regular and pilot deadlines survived when the artifact had to fit in half the tokens of dictionary-coded exact deduplication. Sharing regular rules and keeping complete pilot changes preserved 78.04% of visit groups. Exact regular rules with the same pilot encoding preserved 69.90%. Most of the gain came from studies with high overlap. The trial uses local `o200k_base` counts and a deterministic reader.

## Large context and storage comparisons

The [scale trial](LARGE-CONTEXT.md) compares raw text, Tensoric rules and ordinary lossless compression. It includes the measured Savant prompts, accuracy, failed requests and offline replay commands.

## v0.2 · First integrated mathematical compressor

[Experiment and results](V0.2.md) · [Source case](../examples/integrated.json) · [467-byte artifact](../examples/differential.json) · [Reproducible counts](../examples/integrated-results.json)

Six invented studies share rules while keeping their own terminology, clocks, exceptions and source IDs. The differential representation recovered **1,635/1,635** development answers in **467 bytes**. Full rules used 524 bytes and exact deduplication used 499. Dropping one boundary edit made every hour-24 answer for D wrong.

Run the integrated example offline.

```sh
python3 -B integrated.py --out runs/v02
python3 -B integrated.py --read examples/differential.json --question '{"type":"definition","id":"B","cohort":"pilot"}'
python3 -B -m unittest discover -s tests -p test_integrated.py -v
```

B's pilot deadline is 72 hours. Its evidence is B plus bulletin R. The copied old rule K has no authority to undo the change. The closed reader uses only the saved file and the question.

These are structured inputs with supplied interpretations. The [integrated plan](TENSORIC-PLAN.md) separates testing the representation from having Savant read it and then extract it from prose.

## Offline retrieval pilot

The [retrieval pilot](../retrieval_pilot.py) freezes a differential artifact with a missing pilot-cohort deadline. It compares the closed reader, scope-aware retrieval, document-order retrieval and an oracle given the decisive passage. At 13 additional whitespace-delimited source tokens per question, the scoped reader recovered five answers with the exact source span and preserved all three expected unknowns. The document-order baseline recovered none at that budget.

```sh
python3.12 -B retrieval_pilot.py --out runs/retrieval-pilot
```

The report includes the artifact and source hashes, answer citations, extra reads and wrong-scope counts. See the [fixture, results and limits](../archive/2026-12/ROADMAP-2026-12-18.md#build-and-test-retrieval).

## Archive authoring and compression readiness

The v0.2 codec and deterministic reader are ready for a controlled archive trial. With reference claims for the new synthetic archive design, all three codecs passed 1,980 checks across 180 paired distinctions. On the held-out split, differential used 27,395 artifact bytes and exact deduplication used 27,724, before source evidence. The split extraction runner merges claims by source ID and resolves references after all windows return. It divides the generation allowance between requests and records observed input tokens.

The archive authoring runner prepares Savant requests for 540 synthetic records across six development and 24 held-out families. Savant gets opaque source IDs and scoring clauses to embed in original prose. The evaluator's questions, answers and family assignments stay outside the authoring requests and the published corpus. The validator checks the required clauses verbatim. The surrounding prose still needs an independent check for contradictions before evaluation. [Archive runner](../savant_archive.py)

```sh
python3.12 -B savant_archive.py
```

Archive replay requires the original run cache. For paid authoring, use `python3.12 -B savant_archive.py --live`. The development split passed live authoring and replay. Each completed split produces a corpus JSON for `savant_compressor.py --input` and a separate evaluation JSON for `savant_archive.py --score ARTIFACT --reference EVALUATION`.

## Higher-order information, anchors and neural reconstruction

[Latest experiments and results](HIGHER-ORDER.md) · [Exact counts](../examples/higher-order-results.json) · [Neural runs](../examples/neural-results.json)

Two seven-bit codes preserve all comparisons between eight observations. The same neural architecture recovered every comparison together on 0.59% of held-out predictions from a chain and 97.27% from a shared reference. A fitted XOR decoder reached 100% on both. This separates what the code preserves from what a particular reader learns.

Run `python3 -B higher_order.py` for the exact tests. The optional `python3 -B neural_decoder.py` experiment requires NumPy. Its saved results include every fold.

## What survives a change of context?

[See the three relational models](RELATIONAL-MODELS.md) or inspect the [reproducible counts](../examples/relational-results.json). Two bits preserve all comparisons among three binary flags. The best decoder then gets an individual flag right only half the time. This gives a precise reason to retain local definitions alongside translations.

## Savant reader trial

The [reader trial](../savant_reader.py) holds extraction fixed on [two fresh synthetic cases](../savant_cases.py). It asks the same 34 questions with full, differential and chained layouts. A fourth arm uses the exact same chained artifacts and asks Savant to write out the effective rules before answering. The symbolic reader verifies every layout against the answer key before any request is sent.

```sh
python3.12 -B savant_reader.py
python3.12 -B savant_reader.py --replay --dir examples/savant-replay
```

The default verifies the cases against supplied answers. The replay scores the included model responses offline. Adding `--live` sends up to four sequential streaming requests to [Savant 1.4](https://docs.subq.ai/using-the-api/models/) using `SUBQ_API_KEY`, `SAVANT_API_KEY` or `~/.config/subq/key`. Use `--live --arm full-direct` for one request. The default wait limit is 600 seconds per request, configurable with `--timeout`. While waiting, the runner prints progress to stderr every 30 seconds. The JSON report goes to stdout and includes per-case and per-question-family scores, artifact bytes, maximum reference depth, latency and reported token usage. The runner saves completed streams under `runs/savant-reader` for offline replay. Choose a fresh `--dir` for an independent live repeat.

## Savant from source prose

[The extraction runner](../savant_compressor.py) gives Savant [source records](../examples/savant-prose.json) before the deterministic reader sees any questions. It checks each quote against its source ID, converts supported claims to the v0.2 input format and builds full, exact-deduplication and differential artifacts from the same claims. An unresolved record blocks artifact output.

```sh
python3.12 -B savant_compressor.py
python3.12 -B savant_compressor.py --replay --dir examples/savant-replay --out runs/savant-compressor-artifacts
python3.12 -B savant_compressor.py --replay --dir examples/savant-replay --prompt label-guidance --case relay --case orchard
```

For a paid extraction, use `python3.12 -B savant_compressor.py --live --out runs/savant-compressor-artifacts`. For another project, pass `--input FILE` with a JSON object mapping case names to objects of the form `{"source-id": "record text"}`. The current codec covers the study rules, scoped amendments, copies and binary joint tables described in [v0.2](V0.2.md). Use `--out` to save the artifacts and their evidence sidecar. Quote validation checks attribution. The built-in benchmark also checks extracted facts and closed-reader answers against its supplied reference. The report counts artifact and evidence bytes separately. Use `--case` to run a subset of cases and `--max-tokens` to cap Savant's reasoning and response tokens per request.
