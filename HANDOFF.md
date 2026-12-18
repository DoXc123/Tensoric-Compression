# Tensoric Compression handoff

18 December 2026 · [Start here](README.md) · [Interactive replay](demo.html) · [Source case](examples/integrated.json) · [Full evaluation](examples/integrated-results.json)

**Ready to demonstrate as a structured compression prototype.** It stores shared rules, local changes and source IDs. The input already specifies what each rule means. The reader needs only the JSON message and a question. Source quotations in the interface come from the separate fixture. The message cannot recreate the prose.

## One-minute demonstration

1. Open `demo.html` in a browser. This single file contains Python results for 264 events. For new input, run `python3 -B demo.py --serve` and open the printed loopback address. Each submission runs the codec and reader locally. Stop with Ctrl+C.
2. At hour 24, A says yes and D says no. Select D. It reuses A's definition with a strict boundary. **Drop D’s exception** makes both say yes. The smaller file now fails 24 checks across the full benchmark. Restore **Differential**.
3. At hour 96, select B and switch from regular to pilot. Bulletin R changes 168 hours to 72. Check both source IDs. Select **Download JSON** to save the exact compressed message.
4. In the local Python mode, enter return hour 47 and notice hour 23. F accepts the return. Move notice to 22 and F rejects it. Clear notice and the answer becomes unknown. The benchmark score stays fixed because these are additional queries.

## Evidence and limits

| Message on the six-study fixture | UTF-8 bytes | Correct answers |
|---|---:|---:|
| Full rules | 524 | 1,635 / 1,635 |
| Exact deduplication | 499 | 1,635 / 1,635 |
| Differential | 467 | 1,635 / 1,635 |
| Shared first rule | 467 | 1,635 / 1,635 |
| Intentionally broken merge | 452 | 1,611 / 1,635 |

Differential saves 32 bytes (6.4%) against exact deduplication here. The sizes exclude source text, the question and reader code. [All six valid layouts](docs/V0.2.md) tie on accuracy. The [independent answer key](integrated_cases.py) covers definitions, episodes, relationships, a copy and joint tables. These synthetic development checks do not establish a general compression advantage.

The [nine recorded Savant responses](examples/savant-replay/) let a recipient reproduce two separate experiments. Reading supplied differential rules scored 34/34. Direct chain reading scored 29/34. Extracting from synthetic prose before differential encoding scored 44/46, with two label errors. Those artifacts occupy 1,499 bytes plus 7,727 bytes of separate audit evidence. Revised instructions scored 29/29 on the two completed cases only. The third timed out. These are historical outputs scored again locally.

## Verify from a clean checkout

Use Linux or WSL with Python 3.12+ for the whole suite. The supervisor uses POSIX file locking. The codec and browser replay are independent of the supervisor.

```sh
sh verify.sh
python3 -B savant_reader.py --replay --dir examples/savant-replay
python3 -B savant_compressor.py --replay --dir examples/savant-replay
python3 -B savant_compressor.py --replay --dir examples/savant-replay --prompt label-guidance --case relay --case orchard
```

The [verification script](verify.sh) rebuilds the report, differential artifact and demo in a temporary directory, compares each byte for byte and runs the tests. The original suite had 440 tests. Eight new tests cover the demo and saved responses. Python 3.12.13 with the standard library runs 448 tests with eight optional skips. Python 3.14.4 with NumPy 2.4.6 runs all 448. For the latter environment use the following commands when package downloads are available.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install numpy==2.4.6
PYTHON=.venv/bin/python sh verify.sh
```

For a guaranteed standard-library run use `python3 -B -S -m unittest discover -s tests -b`. The separate token experiments use tiktoken 0.14.0. If installed, its optional checks may download tokenizer data on first use. Use an isolated environment or a warmed cache for offline work. The [CI workflow](.github/workflows/offline.yml) covers Python 3.12 and 3.14 when hosted on GitHub Actions.

## Width experiment

The [revision 3 protocol](competition/WIDTH-HARNESS.md) compares joint and split readings of ten papers at a fixed final budget. The public development run was in progress during packaging. The original and selected-passage controls passed 7/9 and 9/9 strict checks. Two editors had already returned invalid JSON (`CX-search` and `TY-notes`). There was no scored comparison at this checkpoint. The questions overlap and independent review of support and scope remains outstanding. Do not claim a wider-context advantage from the codec results.

On the original machine, inspect `runs/width-harness-v3-20261218/REPORT.md` and `status.json`. The detached service owns that run. It needs the original plan, parent receipts and source cache for replay. Leave existing stops and held calls intact. The [launch log](RESUME.md) records earlier runs and instructions for that environment.

## Repository audit

- The workspace had no Git history or remote. This local repository starts on `main`. The source ZIP and Git bundle contain the tracked project. Use `git clone Tensoric-Compression.bundle Tensoric-Compression` to restore history. The ZIP only needs extraction.
- The demo, examples, tests and selected synthetic model outputs travel together. The original `runs/` tree (about 726 MiB), environments, credentials, ledgers, holdouts and active services stay outside the transfer. Historical links into `runs/` require that original workspace.
- The [competition replay](competition/replay.html) also works offline. Its builder requires separate Divergence-Eye and my-app checkouts. It illustrates prior application experiments and cannot establish the effect of Tensoric on either application.
- Archived work orders describe earlier authorizations. No live provider calls are needed for this handoff. No project license or publication destination was supplied. Resolve those choices before public distribution. [Scientific source credits](competition/semantic/SOURCES.md) accompany the research materials.
