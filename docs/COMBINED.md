# What did the LLM discover, and could another LLM use it?

On 18 December 2026 we replayed one set of Savant 1.4 writers from the [Python trial](CODEBASE.md).
Each size read the same 526 edited modules, totaling 9,672,704 bytes. This test connects the LLM writers,
[two rounds of local discovery](V0.6.md), BM25 retrieval and fresh Savant readers.
The LLM proposes the shared behavior, candidate partners, exceptions and examples. Python runs the calls,
keeps observed results and counterexamples, compresses them and proposes further comparisons with BM25.
A separate LLM reader gets selected definitions and two input/output examples per question.
The sandbox grades the answer by execution.

## Saved writers

[combined.py](../codebase/combined.py) replays the original model replies including the two joins.
The original full-context run lost all its proposals to a name formatting mismatch. After each join we
resolve a dotted ID only when exactly one record matches. For each single nonempty list literal in a
group or link, we keep the original argument list and also test its unpacked form. A list can be a
legitimate single argument. Additional inputs are probes supplied by the harness. All arms get the same
treatment. These corrected numbers are a separate analysis from both v0.5 and the earlier name-only rescore.

| Writer | Source reads + joins | Input tokens | Written tokens excluding reasoning | Functions named | Pairs claimed shared | Confirmed shared | Shared across small windows |
|---|---:|---:|---:|---:|---:|---:|---:|
| 200K | 14 + 1 | 2,609,974 | 80,784 | 692 | 1,771 | 32 | 4 |
| 1M | 3 + 1 | 2,587,258 | 31,968 | 288 | 394 | 8 | 0 |
| Full | 1 + 0 | 2,577,841 | 6,081 | 74 | 58 | 1 | 0 |

Counts use the saved usage ledger, including joins. Width labels refer to approximate input targets.
The largest small read was 301,364 input tokens and the largest 1M read was 1,046,431. The model
could write as much as it chose. The 200K pipeline produced about 13 times the non-reasoning output
of the full pipeline. Only 44 functions were named by all three. Among pairs of those 44, each writer
had one confirmed shared pair. That is a descriptive check on a selected subset.

A shared claim comes from a pair in a group or a proposed agreement. We exclude verbatim copies,
pool observed inputs across the three builds before and after discovery, and require at least two
different shared return values and no observed difference. Both raising an error is uninformative.
This strict test confirmed 1.8%, 2.0% and 1.7% of the respective claims. The writers also explicitly
proposed differences, of which 75, 51 and 15 were confirmed. Each pair is counted once per category.
Across means the functions were in different windows of the original 200K split.

## Two rounds of local discovery

Each eligible function can propose three previously untried partners per round. After validating and
recompressing, the next round starts from the new representation. The same policy gives different amounts
of work because the seed artifacts cover different numbers of functions.

| Writer | Pairs tried | New comparisons retained | Shared on pooled tests | Partial with counterexamples | New across small windows |
|---|---:|---:|---:|---:|---:|
| 200K | 2,163 | 36 | 2 | 34 | 33 |
| 1M | 1,161 | 11 | 1 | 10 | 11 |
| Full | 330 | 1 | 0 | 1 | 1 |

A new comparison is new relative to that writer. A partial relation can still help a reader find an
exception. For example, the 200K pipeline connected `base64.standard_b64decode` with
`email.base64mime.decode` on all comparable inputs tested. A different pair, `operator.indexOf` and
`bisect.bisect_left`, shared some results but diverged on others. These observations cannot establish
equivalence on arbitrary inputs. Neither the output allowance consumed nor the number of local trials
was matched, and there is only one build per size. The observed counts cannot isolate a context effect.

## Fresh reader protocol

[reader_trial.py](../codebase/reader_trial.py) defines 16 hand-authored tasks. The 16 targets differ from
the targets of both v0.6 transfer sets. Some functions and relationships also occur in the v0.5 benchmark.
Three tasks ask for a partner matching both results. Thirteen ask for agreement on exactly one of two
calls, with the order varied. Each has a known partner checked by the sandbox. The reader never sees
the reference labels. We score any eligible candidate that works on the two inputs. Returning NONE
when the correct function was missing still counts as a failure of the pipeline.

Each retriever can supply up to eight whole non-copy functions in another module, capped at 2,048
o200k_base evidence tokens per task. The supplied functions are sorted by ID to hide ranking. The
reader sees one batch of 16 tasks, with separate candidate lists. Only answers on that task's list
can earn credit. Actual token use differs. These are selection questions with known target outputs,
so the test measures finding and recognizing connections. It does not measure free-form coding.

- The name control uses whole-function BM25 with the target name as query. Guidance adds up to three
  tested neighbors as space permits. This is the v0.6 ranking with a token cap.
- The expanded control fills remaining space with a second BM25 query using the target's documentation
  and parameters. Guidance puts the tested neighbors ahead of that second query. The expanded control
  was planned first. After inspecting its offline coverage we included the name control to check whether
  broader lexical retrieval already covered the useful partners.
- For each policy we compare BM25 alone with each writer's seed and round-2 artifact. Identical batches
  share one response. Fourteen comparisons required seven distinct requests. A difference in a batch
  can affect responses to unchanged questions. The two sets of rows are paired diagnostics, not repeats.

## Live results

Each cell gives correct answers out of 16, followed in parentheses by correct exceptions out of 13.

| Evidence | Name search | Expanded search |
|---|---:|---:|
| BM25 alone | 6 (6) | 11 (8) |
| 200K seed | 6 (6) | 11 (8) |
| 200K after two rounds | 8 (6) | 10 (7) |
| 1M seed | 6 (6) | 11 (8) |
| 1M after two rounds | 6 (6) | 11 (8) |
| Full seed | 6 (6) | 11 (8) |
| Full after two rounds | 6 (6) | 10 (7) |

**Where guidance helped.** Name search had a valid answer in six packets. With the 200K artifact after
two rounds it had nine. Savant found all three additions, using `email.base64mime.decode` for two
Base64 questions and `bisect.bisect_left` for `operator.indexOf`. It also declined the unchanged
`html.escape` packet that it answered correctly in the baseline batch. Total name-search evidence rose
from 10,868 to 11,519 local tokens.

**The stronger baseline already retrieved all three.** All expanded variants provided valid candidates
for the same 11 questions. Savant answered all 11 in the baseline and 1M batches. The 200K and full
post-discovery variants produced the same batch, which was sent once. Savant declined
`http.cookiejar.escape_path` although the candidates for that task were identical to the baseline.
The change elsewhere in the batch was one candidate substitution on `json.dumps`. There is no basis
for attributing the missed answer to a loss of retrieval coverage. Total expanded evidence was
22,113 local tokens for BM25 alone and 21,574 for those two post-discovery variants.

All five expanded-search misses without a valid candidate had reference partners that fit individually.
Their BM25 ranks using descriptions among eligible functions in other modules were 21 for
`subprocess.list2cmdline`, 34 for `json.loads`, 46 for `textwrap.dedent`, 202 for
`urllib.parse.quote_plus` and 439 for `urllib.request.url2pathname`. A useful next test would ask
a writer to propose non-lexical relationships directly, then score new cases rather than tune on these.

**Scope.** No improvement over the stronger baseline was shown. The smaller-window pipeline covered
more functions and furnished more useful partners for name search in this run. To isolate width, use the
same source order per paired repeat, match total writer output and execution budgets, and give both
sizes the same opportunity for a synthesis pass. Count distinct confirmed cross-window relationships
and correct answers separately. Repeat with new orders and isolate reader questions to reduce batch effects.

## Cost and replay

Seven successful fresh reads used 123,778 billed input tokens and 89,210 output tokens including
88,186 reasoning tokens. At the repository's assumed rates the total was $0.0569828 against the
$0.50 estimated cap. There were no held calls. The earlier writer spend is separate.
The saved writer outputs, observations and reader responses are local under `runs/codebase/`.

```sh
python3 -B -m codebase.combined
PYTHONPATH=runs/overnight-libs TIKTOKEN_CACHE_DIR=runs/overnight-token-cache python3.12 -B -m codebase.reader_trial
```

These commands use cached model calls only. The reader needs the cached tokenizer and both steps use
the local sandbox for uncached observations. Inspect `combined/writers.json` for pairs and artifacts,
`combined/readers/report.json` for candidates, valid partners and answers, and
`combined/readers/ledger.jsonl` for provider usage. The 200K and full post-discovery expanded rows
share a prompt ID. The original v0.5 and v0.6 artifacts remain intact.
