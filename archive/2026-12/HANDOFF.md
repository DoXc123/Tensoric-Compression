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

The [verification script](verify.sh) rebuilds the report, differential artifact and demo in a temporary directory, compares each byte for byte and runs the tests. The original suite had 440 tests. Ten new tests cover the demo, saved responses and width scores. Python 3.12.13 with the standard library runs 450 tests with eight optional skips. Python 3.14.4 with NumPy 2.4.6 runs all 450. For the latter environment use the following commands when package downloads are available.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install numpy==2.4.6
PYTHON=.venv/bin/python sh verify.sh
```

For a guaranteed standard-library run use `python3 -B -S -m unittest discover -s tests -b`. The separate token experiments use tiktoken 0.14.0. If installed, its optional checks may download tokenizer data on first use. Use an isolated environment or a warmed cache for offline work. The [CI workflow](.github/workflows/offline.yml) covers Python 3.12 and 3.14 when hosted on GitHub Actions.

## Width experiment

Open [competition/experiments.html](competition/experiments.html) in a browser, or share its single-file copy `Tensoric-Experiments.html`. **Evidence trails** follows four decisions through the draft, search results, edited account and answer. **All 108 answers** includes the controls. Click any score and then any paragraph code to audit it. **Study design** covers the protocol, earlier failures and source credits.

**The final run did not show a benefit from wider context.** Revision 3 finished at 02:16:37 UTC on 18 December with two invalid JSON edits. The offline replay reproduced the saved results. The [ten-paper protocol](competition/WIDTH-HARNESS.md) set a 4,096-token limit for each edited account. The same reader answered nine overlapping questions from each account. Reading the originals passed 7/9 strict checks. Selected source passages passed 9/9. Across ten usable compressed accounts the range was 1–5/9.

| Strict evidence checks out of nine | Joint read W | Split X | Split Y | Scheduled W minus mean of X and Y |
|---|---:|---:|---:|---:|
| Tensoric, notes | 3 | 4 | Failed | +1.0, incomplete |
| Tensoric, reopened evidence | 2 | 3 | 3 | −1.0 |
| Conventional, notes | 1 | 3 | 5 | −3.0 |
| Conventional, reopened evidence | 3 | Failed | 3 | +1.5, incomplete |

The planned calculation counts missing responses as zero. Both positive differences therefore include a failed split edit. The two complete rows favor split reading on this sample. Of four drafts with both editors available, reopening improved one and reduced three scores. Independent review of scope and support is pending. These results cannot establish a general winner.

The [saved summary](examples/width-v3-summary.json) includes decision checks, editor sizes, failures, contrasts and usage. The portable suite recalculates totals and scheduled differences. Full replay also verifies frozen material and receipts on the original machine using the [replay command](competition/WIDTH-HARNESS.md#autonomous-supervision). The 26 new receipts account for 129,316 input and 152,560 generated tokens, an estimated $0.08850 at project rates. Earlier drafts and controls were reused. The [historical log](RESUME.md) records previous runs. Leave prior stops and held calls intact.

## Repository audit

- The workspace had no Git history or remote. This local repository starts on `main`. The source ZIP and Git bundle contain the tracked project. Use `git clone Tensoric-Compression.bundle Tensoric-Compression` to restore history. The ZIP only needs extraction.
- The demo, examples, tests and selected synthetic model outputs travel together. The original `runs/` tree (about 726 MiB), environments, credentials, ledgers, holdouts and active services stay outside the transfer. Historical links into `runs/` require that original workspace.
- The [competition replay](competition/replay.html) also works offline. Its builder requires separate Divergence-Eye and my-app checkouts. It illustrates prior application experiments and cannot establish the effect of Tensoric on either application.
- Archived work orders describe earlier authorizations. No live provider calls are needed for this handoff. No project license or publication destination was supplied. Resolve those choices before public distribution. [Scientific source credits](competition/semantic/SOURCES.md) accompany the research materials.
