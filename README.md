# Tensoric Compression

**A compression engine for codebases.** Savant 1.4 reads a whole codebase in one request and proposes what its functions have in
common. Code tests the proposals by running them, writes the shared part once, and keeps each difference and exception. A reader then works from
that map and the exact source it points to.

**With the same reading budget, the engine got 49 of 52 questions right on average. Keyword search got 37.** The engine was ahead in
all three repeats. One caveat up front: a plain lookup by function name, without Savant's findings, did about as well (48). So the application
works, but we haven't shown yet that Savant's wide read is what makes it work.

![Average right answers out of 52 at the same reading budget: the engine 49, name lookup only 48, BM25 keyword search 37, Savant's map alone 29](docs/engine.png)

**The bigger idea:** a model that can see more at once should find more of the meaning that connects a very large collection, and that
understanding should make better compression possible. The more a model understands, the less has to be written down.
**[Read the plan behind it →](docs/PLAN.md)**

Created by [DoXc123](https://github.com/DoXc123) for the SubQ ContextMax contest, Best Coding Application.

> ### Status: it works as an application, and the big claim is still open
> - **Shown:** the engine beats keyword search on our codebase questions, at the same reading budget.
> - **Shown:** the storage rule fits an 8M-token synthetic history into one 4M-window request, with every byte recoverable.
> - **Not shown:** that reading everything at once is what helps, or that any of this holds on other collections.
>
> We ran out of time, and would rather say so than oversell it. We want to keep going.

## How the engine works

| Step | Who does it | What happens |
|---|---|---|
| 1. **Copy the facts** | code | Parameters, defaults and errors of every public function. The model never rewrites a value |
| 2. **Read everything at once** | Savant | One request of 2,577,841 tokens: which functions belong together, how their arguments line up, what to test |
| 3. **Try to break it** | code | Every proposed call runs in a sandbox, plus boundary inputs. Claims that fail are kept as differences |
| 4. **Store base + differences** | code | The shared part once, then what each function changes. Every file is decoded and compared before it is accepted |
| 5. **Answer** | Savant | From the map, the source it points to, or both |

Python's standard library, 526 files and 9.7 MB, becomes a map of about 0.6 MB that covers 5,683 public functions. The map isn't a
copy of the source: it stores each function's exact position and a fingerprint of the files, so the original text can be
fetched and checked.

## Does it beat search?

Every approach got about 187,000 tokens to read, and the same 52 questions, three times in three different orders. We
[committed the pass rules](https://github.com/DoXc123/Tensoric-Compression/commit/c69d374) before the first call.

| The reader gets | Right of 52, three repeats | Average |
|---|---:|---:|
| **The engine:** named functions, Savant's findings, then search | **48, 50, 49** | **49.0** |
| Name lookup only: the same without Savant's findings | 48, 48, 49 | 48.3 |
| BM25 keyword search over the source | 33, 34, 43 | 36.7 |
| Savant's map alone, first full read | 27, 32, 28 | 29.0 |
| Savant's map alone, second full read | 23, 25, 29 | 25.7 |

| Question we set beforehand | Answer |
|---|---|
| Is the application better than plain keyword search? | **Yes,** in all three repeats |
| Can Savant's map replace reading the source? | **No.** BM25 beat both maps on average |
| Do Savant's findings add anything to name lookup? | **Not shown.** Ahead in one repeat, level in two |

**Why name lookup is so strong here:** every question names its function, and fetching that function whole beats fetching
text snippets. Savant's findings were also few. They cover 74 of 5,683 functions and filled 1.3% of what the reader saw. The fair
test for a wide read is questions that *don't* name the function, and that comes next.

**How we scored:** answers count if only the notation differs, such as `'c'` for `c`. We added that rule after seeing that the strict
grader punished quotation marks. Strict scores are mostly lower (engine 35, 49, 37; lookup 31, 36, 48; BM25 25, 24, 33), and all three
verdicts stay the same. The questions were also used in our earlier runs, so this is a first check, not a confirmation. Keyword search
did better in those runs, with the questions in their original order: 43 and 45 under the same rule, still below the engine.
[Every answer, question by question](examples/repaired-results.json) · [method](docs/CODEBASE.md#the-repaired-full-read-against-search)

## What a finding looks like

We hid 17 small edits in a copy of the library. In one of our smaller-window runs (200K tokens at a time), Savant grouped four functions as "choose a middle value from ordered numeric data":

| Input | Shared result | `median` | `median_low` | `median_high` | `median_grouped` |
|---|---|---|---|---|---|
| `[1, 3, 5]` | `3` | same | same | same | `3.0` |
| `[1, 3, 5, 7]` | `4.0` | same | **`3`** | **`5`** | same |
| `[1, 2, 2, 3, 3, 3, 4]` | `3` | same | same | same | **`2.33…`** |

The last cell is one of the hidden edits. The public library returns `2.67…`, so a reader relying on memory would get it
wrong. The stored difference keeps it.

## Capacity: how much fits in one request

A codebase bigger than the window needs the storage rule itself to be strong: **shared part once, then exact edits.** We measured
that rule alone, with a sister codec on a synthetic history of 8 million tokens. This is a capacity result. It shows how much fits
and that nothing is lost. It doesn't show that a model found the structure, because our code was told which records to compare.

The history holds 75,492 different sets of rules for 37,746 services. Neighbouring services share 43 of 48 values, and each
rule sits about 4 million tokens away from its amendment.

| Form | Tokens | Fits a 4M window | Savant's answers |
|---|---:|---|---|
| Raw history | 8,000,152 | no | 6 of 6, in 9 requests of up to 1M |
| Exact values plus edits | 4,494,573 | no | couldn't be sent |
| **Tensoric: shared rules plus edits** | **3,097,972** | **yes** | **5 of 6, in one request** |

The single request cost about $0.32 and took 4 minutes. The 9 raw requests cost about $0.84 and took 20 minutes in total. At
this ratio, a 4M window would hold roughly 10 million raw tokens.

**Against standard compressors,** in bytes:

| Form | Bytes | A model can read it directly |
|---|---:|---|
| Raw history | 15,890,567 | yes, if it fits |
| Raw history, zstd | 2,210,512 | no |
| Raw history, xz (best of four on the raw history) | 2,089,996 | no |
| **Tensoric** | **5,936,400** | **yes** |
| **Tensoric, then bzip2** | **1,814,786** | no |

Storing the shared structure first made the final file 13% smaller than the best standard compressor managed on the raw
history. The simpler exact format gets part of the way: with xz it takes 1,890,740 bytes, so Tensoric's own share is 4%.

**The limits matter as much as the result:**
- The data is synthetic, and our code was told which records to compare. No model discovered that structure.
- It depends on overlap. When neighbours share only 12 of 48 values, Tensoric saves nothing (4,494,361 tokens against 4,494,360).
- The one wrong answer was a value that Savant had to look up through the shared rule. Exact storage doesn't guarantee exact reading.
- If you already know which record you need, a lookup by ID is far cheaper: 6 of 6 with 1,190 tokens.

Details: [scale experiment](competition/CONTEXT-SWEEP.md) · [all the numbers](examples/scale-8m-results.json)

## Why it needs both a model and code

| | Deterministic | Conceptual |
|---|---|---|
| **What it is** | Values, limits, defaults, results. One wrong digit makes it false | What things mean, which ones are really the same, and where they only look alike |
| **Example** | "the limit for service 18,873 is 103 ms" | "these four functions all pick a middle value, but differ on even-length lists" |
| **How it's compressed** | By code, exactly. The model never rewrites a value | By the model, which sees far enough to connect distant parts |
| **How it's checked** | Decode it and compare every byte | Run the claim, look for counterexamples, keep the exceptions |
| **How far we got** | 8M tokens, synthetic | 2.6M tokens, real code, two runs |

Summaries blur the first kind. Zip-style compressors miss the second, and a model can't read their output without unpacking
it. Tensoric Compression stores both as **a shared base written once, plus what each source changes**, so a model can read
the compressed form directly.

## Earlier runs: does reading more at once help?

**We can't say yet.** Correct answers out of 52, from the map alone, in two runs of the same setup:

| Reader gets | Run 1 | Run 2 |
|---|---:|---:|
| Keyword search (BM25) over the source | **41** | **45** |
| Tensoric, 200K windows | 23 | 38 |
| Tensoric, 1M windows | 30 | 23 |
| Tensoric, whole library at once: **invalid** † | ~~25~~ | ~~21~~ |
| Tensoric from a code outline only | 26 | 28 |
| The outline, no model | 22 | 25 |
| Nothing (memory) | 18 | call didn't finish |

† **Invalid, don't compare this row.** The model wrote `ast.dump` where our engine expects `ast:dump`, so all its findings were dropped
before the reader saw them. The [repaired test](#does-it-beat-search) above replaces it.

- The same setup moved from 23 to 38 between runs. Our own pass mark, set beforehand, needs six runs. We have two.
- These runs used the strict grader described above, which lowers every row by a different amount. With other notation accepted, the
  200K row is 30 and 38, the 1M row 31 and 30, and keyword search 43 and 45.
- Keyword search won both runs. It does get to pick its passages after seeing the question.
- The model's findings don't make this file smaller yet. Most of it is copied facts, and counting repeats finds nearly
  all of that saving.

Method, findings and every limit: [the codebase trial](docs/CODEBASE.md) · [all the numbers](examples/codebase-results.json)

## First sign that seeing more helps

This is the heart of the vision, tested small. Savant extracted facts from 40 short reports, then looked for connections either
two reports at a time or across all 40. The facts were the same, and only the view changed. Over six separate collections:

| | Two reports at a time | All 40 at once |
|---|---:|---:|
| Questions that span documents, average right | 58% | **69%** |
| Average file size | 13,880 bytes | **11,259 bytes** |
| Protected exceptions kept | 17 of 18 | **18 of 18** |

**The wider view gave better answers in all six collections, from a smaller file in all six.** That is the idea in miniature: see
more, connect more, compress better.

It's an early sign, not proof. Each collection is only about 26,000 tokens and built from templates, and six of 60 planned ones
finished. Reading *everything* in one go, including the first extraction, did not show the same gain. Search was also better on
questions about a single document. [Full table and limits](docs/THIN-SLICE.md#results)

## What this could open up

Very large collections are often thousands of near-copies in which one small exception matters. That pattern is everywhere. If
the idea holds up on real data, a model could keep a whole collection in view instead of searching it piece by piece:

| Where | What is shared | The exception you can't afford to lose |
|---|---|---|
| **Huge codebases** | the same logic under different names, in many repositories | the one copy that handles an edge case differently |
| **Contracts and policies** | standard clauses across thousands of agreements | the customer whose deadline is 48 hours, not 72 |
| **Laws and standards** | the same rule across countries and editions | the amendment that changed one threshold |
| **Medical and scientific literature** | hundreds of studies of one effect | the same term measured differently, or the group it fails for |
| **Server and device fleets** | near-identical settings on thousands of machines | the one machine with a different limit |
| **Long-running AI agents** | months of instructions, decisions and handoffs | the later correction that overrides an early instruction |
| **Company knowledge** | the same process described by many teams | the two teams that use one word for different things |
| **Technical documentation** | manuals for many versions and variants | the part number that changed in one version |

Three things would become possible:
- **Questions about the whole collection,** such as "which of these 10,000 contracts break the pattern, and how?" Search finds
  passages that resemble a question. It struggles to show what is missing or different everywhere.
- **Compress once, ask many times.** The shared base is built before anyone knows the questions, then reused.
- **Windows that go further.** Any gain in compression multiplies with every future increase in context size.

These are goals, not results. So far we have tested synthetic service rules and one real codebase.

## How this project uses Savant

Savant 1.4 does the work that needs a long view. Ordinary code does everything that must be exact.

| Savant's job | Largest single request |
|---|---|
| **Reads the compressed 8M history** and answers questions from it | 3,117,462 input tokens |
| **Reads a whole codebase** and writes the shared base: which functions belong together and what to test | 2,577,841 input tokens |
| **Connects facts across a whole collection** in the pilot above, then answers from the result | 40 reports at once |

The first two depend on a window of millions of tokens. A 1M-token model can't take either one in a single request. For the 8M
history, even the compressed form needs more than 3M tokens. The request sizes come from Savant's own usage reports.

Claude and Codex helped write the code and documents. Third-party material: the optional `tiktoken` tokenizer, and the research
papers credited in [SOURCES.md](competition/semantic/SOURCES.md). The codebase trial reads Python's standard library, which isn't
included here.

## What we would do next

The [full plan](docs/PLAN.md) explains the reasoning, the design and six phases. Each has a pass mark and a reason to stop.
In short:

1. **Join the two halves.** Let the model find the shared structure in a real collection larger than its window, and let code
   store the exact values. This is the real test of the idea.
2. **Make the findings earn their place.** Ask questions that describe behaviour without naming a function, where lookup can't help.
3. **Run six or more paired repeats** with new file orders, compared at equal file size ([design](docs/plans/width-matched-design.md)).
4. **Go past 30 million tokens,** by reading in parts and connecting the compressed parts in one wide pass. That is the shape
   that worked best in the small pilot.
5. **Compare with strong alternatives** at the same cost: search, summaries and exact storage.

## Try it

You need Python 3.12 or newer on Linux or WSL. Nothing here needs a package, an API key or a network connection.

```sh
sh verify.sh                                                  # every offline check, under a minute
python3 -B -m unittest tests.test_context_scale               # exact recovery, and the saved 8M measurements
python3 -B -m unittest tests.test_engine tests.test_codebase  # the engine behind the codebase trial
python3 -B demo.py --serve                                    # interactive demo
```

You can also download [demo.html](demo.html) and open it in a browser. It shows the idea on six invented studies: drop one
15-byte exception and 24 answers break.

[![The demo: six studies, one of which rejects a return at hour 24](docs/demo.png)](demo.html)

To rebuild the full 8M history, see [Offline preflight](competition/CONTEXT-SWEEP.md#offline-preflight) (needs `tiktoken`). To
repeat the live trial, see [Run it](docs/CODEBASE.md#run-it) (needs a Savant key and Python 3.14.4's library files). Raw model
replies stay on the original machine, so links into `runs/` don't work in a fresh copy.

## Find your way around

| Read | For |
|---|---|
| **[docs/PLAN.md](docs/PLAN.md)** | **the reasoning, the design and the road from here** |
| [docs/VISION.md](docs/VISION.md) | the full idea and what would count as success |
| [competition/CONTEXT-SWEEP.md](competition/CONTEXT-SWEEP.md) | the 8M experiment |
| [docs/CODEBASE.md](docs/CODEBASE.md) | the codebase experiment |
| [docs/THIN-SLICE.md](docs/THIN-SLICE.md) | the small pilot on wider views |
| [docs/V0.6.md](docs/V0.6.md), [docs/COMBINED.md](docs/COMBINED.md) | follow-ups on retrieval and fresh readers |
| [docs/system/OVERVIEW.md](docs/system/OVERVIEW.md) | which code does what, and what is only theory |
| [docs/FOUNDATIONS.md](docs/FOUNDATIONS.md) | the mathematics behind it |
| [docs/ROADMAP.md](docs/ROADMAP.md), [docs/KNOWN-ISSUES.md](docs/KNOWN-ISSUES.md) | what is open, and known traps |
| [docs/EARLIER-WORK.md](docs/EARLIER-WORK.md), [competition/](competition/) | earlier codecs and the paused study on research papers |

## License

[MIT](LICENSE) © 2026 DoXc123. The quoted research papers in `competition/` keep their own licenses, listed next to each source.
