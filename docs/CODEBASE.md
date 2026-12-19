# Tensoric on a codebase · engine v0.5

**19 December 2026 · two complete live runs, not enough to answer the question.** Time ran out before the six
repeats our pass mark needs. See [Results](#results), and [v0.6](V0.6.md) for the follow-up experiment.

**Question.** Does one wide read of a codebase find shared behaviour and exceptions that small windows miss?
Code suits the question because a claim about it can be checked by running it.

## How it works
1. **Code copies the facts.** [corpus.py](../codebase/corpus.py) extracts every public function's parameters, defaults,
   directly raised errors and first words of documentation. The model never writes these values.
2. **Savant writes shared frames.** A frame is one meaning, a few calls that show it, and its members. Each member has a
   *form*, the partial map from the shared arguments to its own: `b, a` swaps two, `bytes(a)` converts. Savant also
   proposes pairs to compare and results that depend on two arguments together. It never states a result.
3. **The sandbox observes.** [sandbox.py](../codebase/sandbox.py) runs every shared call on every member, with literal
   arguments only and without network, home folder or keys. Code also tries boundary inputs near the written ones.
4. **The engine stores base + delta.** [engine.py](../engine.py) writes each common result once and keeps only the calls
   where a member departs. Every candidate message is decoded and must return the frozen table and records exactly.
5. **A fresh reader answers** from the artifact alone.

## How it maps to the vision
| Vision | In v0.5 | Still open |
|---|---|---|
| Redundant: the base | Savant's meaning and calls, with the results at least two members share | Verbatim copies share storage but count as one witness. Edited copies are not recognised |
| Unique: the deltas | Departures per member, found by running, marked by the writer or not | Differences in prose are unchecked unless a call shows them |
| Synergistic | A table over two arguments, kept only if neither explains the result alone | Two arguments, not three or more |
| Tensor | Member × shared call → result, per frame | Time and theory have no axis in code |
| Conceptual transport | Forms, checked by running. Undefined stays undefined | Forms cover order, options and text or bytes, not other rewrites |
| Counterexamples | Up to 20 boundary inputs per frame or pair. Those that split members in a new way are kept | A search. Finding nothing proves nothing |
| Cycles | If f agrees with k and k with h, f is run against h. Round trips are reported | Links only, at most 500 chains |
| Uncertainty | Unobserved cells, broken chains and lent numbers stay marked | No probabilities |

"Agrees" always means agrees on the tested inputs. It is never proof of equivalence. Two calls that both raise the same
error count as untested in a pair. With only two members that differ, there is no shared result and both are reported.
Malformed model output can lose a proposal but not the run: 4,000 random malformed proposals were tried without a crash.
A mechanical proposal of 200 groups and 826 members took 12,611 distinct calls. Run twice each, they took 74 seconds. Each now runs three times.
Most stored bytes are still the copied facts, and counting alone finds nearly all of that saving.

## The corpus and questions
Python 3.14's standard library without its tests: 526 files, 9.7 MB, about 2.4M tokens at 4 bytes a token, 5,683 public
functions. Savant has probably seen this library in training, so **17 changes are planted** in a copy. There are
52 questions, and every answer is settled by running the edited copy.

- **29 single:** what does this call return? 17 touch a planted change.
- **13 pair:** which of these calls agree? 11 have a different answer in the original library.
- **10 find:** name a differently named function in another module that behaves the same. Any function that fits counts.

A reader that answers from memory gets the 28 changed answers wrong, and the report counts how often. The single and
pair questions name their functions, so keyword search finds the source for 40 of those 42. They test whether exceptions
survive. Only the find questions test whether links are discovered, and memory can help there, so compare with that arm.

## The experiment: does a larger context help?
The same model, Savant 1.4, reads the same code in three window sizes. Only the window changes.

| Size | Reads in one repeat | Then |
|---|---|---|
| 200k | 13 reads of at most 200K input tokens | a join over the written accounts |
| 1m | 3 reads of at most 1M | a join over the written accounts |
| full | 1 read of about 2.5M | nothing to join |

Savant does the reading, writing, joining and answering. Everything between is plain code. Answers have no length limit,
so every size writes as much as it wants. The report shows how much each wrote. The owner chose **one run** per size,
before any result was seen. A second followed on 19 December. More repeats are possible: each shuffles the order of the packages, the same way for every size.

**What is measured** ([reach.py](../codebase/reach.py)). A finding counts as *across* when its functions lie in different
200K windows of that repeat. It must be claimed by the model and confirmed by running:
- **shared:** no tested input separates the two, and they agree on at least two different results. Copies do not count.
- **exceptions:** a member the model marked, seen to depart from a result its partners share.
- **distinct:** a pair said to differ, with an input that separates it.

All sizes and repeats are judged on their pooled inputs, so weak tests cannot make a claim look good.

**Pass mark for a claim, set before any read:** in six repeats, full confirms more shared behaviour across 200K windows than 200k
does (p = 0.031), and on average no smaller share of its claims is confirmed. Exceptions and questions are reported next to
it. **One run cannot meet it.** It shows what happened once, and no p-value
applies. A gain that grows from 200k to 1m to full supports the claim about context size. Anything less is reported as it is.

**Baselines,** run once: `linked` (one read of an outline that code extracted, without bodies), `outline` (no model),
`bm25` (passages chosen after seeing the questions) and `memory` (nothing). BM25 should do well on the single questions.

**Limits.** Small windows get a second look in the join, which sees the accounts and not the code. They may also write
more in total. One run cannot separate an effect from chance, such as a lucky split or a lucky answer. "200K" is counted at 3.7 bytes a token (Savant counted 3.76 on the whole corpus), and Savant's
own count is recorded. The questions and the changes have one author, Claude, and are about small text and number
functions. Functions implemented in C at run time can differ from the source text. A rebuild needs the same Python 3.14.4
package files.

**Pilot, 18 December 2026, not part of the results.** One full read of 2,577,712 tokens with an earlier prompt and low
reasoning gave a valid answer of 20,834 tokens, 17,307 of them reasoning. It named 55 of 5,683 functions and confirmed 4
shared behaviours, 11 differences and 1 exception. No shared behaviour crossed a 200K window. After it, every size got the
same new prompt (one entry per package) and, on the owner's
ruling, high reasoning. A second pilot read with medium reasoning was stopped unfinished (`runs/codebase/pilot-2`). Also, calls that change their arguments are now observed. The
questions and the pass mark did not change.

## Results
Two complete runs, on 18 and 19 December 2026. All 18 source reads and the outline read were identical requests in both,
in the same file order. The differences between runs are therefore mostly model variation. Portable copy, with one digit per question:
[codebase-results.json](../examples/codebase-results.json).

| Right, of 52 | Run 1 | Run 2 |
|---|---:|---:|
| `bm25` | 41 | 45 |
| 200k | 23 | 38 |
| 1m | 30 | 23 |
| full: **invalid,** all findings lost, see below | ~~25~~ | ~~21~~ |
| `linked` | 26 | 28 |
| `outline` | 22 | 25 |
| `memory` | 18 | held, no answer |

**The full arm was not measured.** In both runs it wrote `ast.dump`, the engine accepts only `ast:dump`, and every finding was
dropped (KI-007). Its reader saw an artifact without findings, the same one both times. That identical request got 25 right
and then 21, with 6 of 52 answers changing.

Findings after one offline name repair, the same rule for every size. No model was called and the reader scores above are unchanged:

| Size | Shared: claimed → confirmed, run 1 | Run 2 | Confirmed across 200K windows | Written tokens |
|---|---:|---:|---:|---:|
| 200k | 1,771 → 31 | 1,725 → 15 | 4, 2 | 458,798, 394,084 |
| 1m | 394 → 7 | 472 → 3 | 0, 0 | 150,742, 113,263 |
| full | 58 → 1 | 3 → 2 | 0, 0 | 29,436, 16,455 |

In run 2 the full read also proposed three confirmed *differences* across 200K windows, and the smaller sizes proposed none.
That is too few to mean anything. Smaller windows wrote far more, so these counts mix effort with context size.
[COMBINED](COMBINED.md) reports 32, 8 and 1 for run 1 because it also repaired argument lists and ran more probes.

Run 1 made 28 calls for about $1.42 at assumed rates. Run 2 finished 27 for about $1.32, after retries for rate limits, and
its `memory` call timed out. A run with capped output (`matched-r1`, about $0.93) is incomplete and gives no result:
nine calls hit the cap. The [matched design](plans/width-matched-design.md) explains what replaces it.

### The repaired full read against search
On 19 December 2026 we repaired both saved full reads with the rule in [combined.py](../codebase/combined.py), which fixes names and
argument lists, and paid only for new readers: 15 calls, about $0.48 at assumed rates. The design and pass rules are in
[repaired_trial.py](../codebase/repaired_trial.py) and were committed before the first call (`c69d374`). Each arm read between 183,457
and 189,148 input tokens as counted by Savant. Three repeats shuffled the order of the questions, the same way for every arm.

| Right of 52 | Tolerant, repeats 1 to 3 | Strict, repeats 1 to 3 |
|---|---:|---:|
| `full-1`, the repaired map alone | 27, 32, 28 | 27, 30, 28 |
| `full-2`, the repaired map alone | 23, 25, 29 | 19, 25, 28 |
| `bm25` | 33, 34, 43 | 25, 24, 33 |
| `lookup`, whole named functions, then BM25 | 48, 48, 49 | 31, 36, 48 |
| `engine`, lookup plus the findings of full read 1 | 48, 50, 49 | 35, 49, 37 |

An arm passes if it is ahead in every repeat. The verdicts are the same under both scores:
1. The map alone against BM25: **fails** for both reads.
2. The engine against BM25: **passes.**
3. The engine against lookup: **fails.** Nothing here shows that Savant's findings add to the answers.

**Limits.** The strict grader marked `'c'` wrong for `c`, and `raises binascii.Error` wrong for `raises Error`. A reader keeps one notation
for a whole reply, so strict totals jumped by up to 17. The tolerant rule was written after seeing the answers and applied to every
arm. The questions were reused from the earlier runs, and all 52 name their function, which favours lookup: it
supplied the whole source for all 52 questions, and BM25 for 39. The engine uses full read 1 because read 2 named only 18 functions
against 74. Findings took 9,601 of the engine's 718,595 bytes. Three repeats of one batch measure reader variation, not new writers,
questions or codebases. BM25 got 43 and 45 in the earlier runs under the tolerant rule, with the questions in their original order. Portable copy: [repaired-results.json](../examples/repaired-results.json).

## Run it
```sh
python3 -m codebase.corpus --build     # rebuild runs/codebase/lib and check it against the manifest
python3 -m codebase.corpus --verify
python3 -m codebase.trial plan                   # sends nothing
python3 -m codebase.trial run --live --only full # the owner's go first
python3 -m codebase.trial run --live             # one run, no spending cap
```
An answer that is cut off or malformed is saved as `runs/codebase/main/calls/NAME.held.json` and blocks that exact
request. Resending it is the owner's decision. A build with a held read is left out of the paired comparison. Observations
are saved, so a replay sees the same evidence and pays for nothing. **Known risk:** an earlier 3.2M-token read spent all
24,576 allowed tokens on reasoning. There is no limit now, but run the full read alone first.

Tests: `python3 -B -m unittest tests.test_engine tests.test_codebase`
