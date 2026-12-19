# The plan behind Tensoric Compression

This page explains the bet, why we think it can work, what we already know, and how we would find out if we're wrong. Nothing
here is a promise of results. Each step says what would count as success and what would make us stop.

## 1 · The bet

> **See more → connect more → compress better.**
> A model that sees more of a collection at once finds more of the meaning that ties it together. What is understood as shared
> has to be written only once. So better understanding becomes better compression, and compression lets the model see even more.

Each arrow is a separate claim that can fail, so we test them one at a time.

| Claim | In plain words | Where it stands |
|---|---|---|
| **1. See more → connect more** | A wide view finds relationships between distant parts that narrow views miss | First signs at small scale. Open at large scale |
| **2. Connect more → compress better** | Those relationships make the stored form smaller, or more faithful at the same size | First signs at small scale. Measured at 8M tokens when the relationships are supplied |
| **3. Better than the alternatives** | At equal cost it keeps more than search, summaries or exact storage | On a codebase, the engine beats keyword search. A lookup by name does as well, so the credit isn't Savant's yet |

## 2 · Why it could work

**Large collections repeat ideas more than words.** Ordinary compressors remove repeated strings. They can't notice that two
teams describe one rule in different words, or that one word is used for two different rules. A language model can, if
both passages are in view.

**The cost can be counted.** Write the shared part `B` once, and for each source only what it changes, `Δ`:

$$
L(\text{collection}) = L(B) + \sum_i L(\Delta_i \mid B)
$$

A shared statement earns its place only if it saves more than it costs. So the model proposes, and the arithmetic decides.
This is the two-part code from information theory. It builds on Shannon's work, and [Foundations](FOUNDATIONS.md) has the details.

**The two kinds of information need different treatment.** This was the main design problem:

- **Deterministic** information (values, limits, results) must come back exactly. Code handles it and the model never rewrites it.
- **Conceptual** information (what something means, what is really the same) needs judgement. The model proposes it, and code
  tries to disprove it.

**Exceptions come first.** If 99 sources agree and one doesn't, the one is usually why somebody asks. So we count lost exceptions one
by one and never hide them in an average.

## 3 · How the system is designed

```mermaid
flowchart TD
    S["Huge collection"] --> A["1 · Read in parts: extract local facts"]
    A --> B["2 · Organize by concept, time, source and relationship"]
    B --> C["3 · One wide pass: find what is shared"]
    C --> D["4 · Translate between different vocabularies"]
    D --> E["5 · Write the base once, plus each difference"]
    E --> F["6 · Try to break it: decode, test, look for counterexamples"]
    F -->|a distinction was lost| E
    F --> G["7 · Compact context: answer, or fetch the source"]
```

| Stage | Built today | Still missing |
|---|---|---|
| 1 · Extract local facts | For code, and for short structured prose | Free prose at scale |
| 2 · Organize | A simple index, and function × call tables | Time and theory as their own dimensions |
| 3 · Find what is shared | By the model, on code and on small report collections | Evidence at large scale |
| 4 · Translate vocabularies | For function arguments and deadlines | General definitions |
| 5 · Base plus differences | Yes, with exact recovery | Choosing the best base automatically |
| 6 · Try to break it | Decoding, boundary inputs, chains of matches | Free-text claims |
| 7 · Answer or fetch | Yes, on synthetic data | Real collections |

The full technical design is in [Architecture](ARCHITECTURE.md). [System overview](system/OVERVIEW.md) maps each stage to code.

## 4 · What we already know

**Compression at 8M tokens works when the structure is known.** 8.0M tokens became 3.1M with every byte recoverable, and Savant read
them in one request with 5 of 6 answers right. A simpler exact format stayed too large for a 4M window.
[Details](../competition/CONTEXT-SWEEP.md)

**A wider view during the connecting step helped in a small pilot.** We took the same extracted facts from 40 short reports and let
the model look for connections either two reports at a time or across all 40. Over six separate collections:

| | Two reports at a time | All 40 at once |
|---|---:|---:|
| Questions that span documents, average right | 58% | **69%** |
| Same questions, collections where it was better | 0 of 6 | **6 of 6** |
| Average file size (smaller in all six) | 13,880 bytes | **11,259 bytes** |
| Protected exceptions kept | 17 of 18 | **18 of 18** |

That is the whole chain in miniature: a wider view, more connections, better answers and a smaller file. It is an early sign and
not proof. The collections are tiny (about 26,000 tokens) and built from templates, six of 60 planned ones finished, and this
is one of several comparisons we looked at. [Full table and limits](THIN-SLICE.md#results)

**Reading everything at once isn't automatically better.** In the same pilot, *extracting* facts from all 40 reports in one go was
less dependable. It found nearly everything in five collections and no deadline facts at all in the sixth. That shaped the design above: **read
carefully in parts, then connect in one wide pass.**

**On a real codebase the engine beats keyword search, but we can't credit the wide read yet.** At the same reading budget it got 49 of 52
right on average against 37. A lookup by function name, without a model, got 48. Two earlier runs varied too much to rank
context sizes. [Details](CODEBASE.md#the-repaired-full-read-against-search)

## 5 · The road from here

Each phase answers one question. We only move on when it passes.

### Phase 1 · Make the instrument trustworthy
- **Done:** the whole-library findings lost to a name mismatch are repaired and measured.
- **Do:** ask questions that don't name the function, so that lookup can't answer them. Equalize how much each setup writes. Check that the
  questions really detect each kind of loss, by damaging the file on purpose.
- **Pass:** every deliberate damage is caught by a question or by the checker.
- **Stop if:** results vary so much that no affordable number of runs could show a difference.

### Phase 2 · Claim 1: does seeing more connect more?
- **Do:** the same model, text and effort, with only the width of view changed. At least six paired runs on code and
  20 on planted collections, with a new order each time.
- **Pass:** the widest view confirms more links between distant parts, with no more false ones.
- **Stop if:** the widest view never wins once the output is matched. Then large windows aren't the lever, and we say so.

### Phase 3 · Claim 2: do those connections compress?
- **Do:** compare the model's base with no base, with the best existing source used as a base, and with a purely mathematical
  factorization of the same facts.
- **Pass:** the model's base gives a smaller file than all three, and no protected exception is lost.
- **Stop if:** the mathematical baseline does as well. Then the language model isn't needed for this step.

### Phase 4 · Claim 3: is it better than what exists?
- **Do:** at equal reading cost, compare with strong search, ordinary summaries and exact storage, at growing collection sizes.
- **Pass:** it keeps more answer-changing distinctions than the strongest rival, and the lead grows with size.
- **Stop if:** search wins at every size, even on questions about the whole collection.

### Phase 5 · Past 30 million tokens
- **Do:** read about ten parts of 3M tokens each, compress every part, then connect all the compressed parts in a single wide pass.
  The aim is a final form of about 3M tokens, or 10 to 1, that one model can hold.
- **Why we think it's possible:** it has the same shape as the pilot setup that worked best, only larger.
- **Pass:** links between different parts survive, and parts that disagree stay visibly in disagreement.
- **Stop if:** connections are lost each time parts are merged.

### Phase 6 · Real collections
- **Do:** one large codebase or project history, and one body of research or policy documents, with questions written and
  judged by people who haven't seen the compressed file.

The detailed protocols, sample sizes and statistics are in [Experiments](EXPERIMENTS.md) and the
[matched width design](plans/width-matched-design.md).

## 6 · How we keep ourselves honest

- **The model gets no hints.** It never sees the intended connections, the questions or the answers.
- **Pass marks are set before the run.** We didn't reach the one for the codebase trial, and we report it that way.
- **Everything the reader needs is counted:** file size, evidence, tokens and cost, each on its own.
- **A match is never called proven** because we failed to find a difference. It's "the same on what we tested".
- **Losses are published:** search beating us, low-overlap data that saves nothing, and runs that failed.

## 7 · What could go wrong

| Risk | What we do about it |
|---|---|
| Real data overlaps less than our synthetic data | Phase 3 uses real collections, and we report the share that is actually shared |
| The model merges things that only look alike | Every match is attacked with counterexamples, and false merges are a stop signal |
| Reading through a shared rule causes mistakes, as in our one wrong 8M answer | Compare with writing out the rules, and let code resolve exact values |
| Building costs more than it saves | Build cost is reported separately, with how many questions it takes to pay off |
| The model already knows the data from training | Hidden edits in the source, as in the codebase trial |

## 8 · What would help most

1. **Repeated runs at full window size.** One run proves little. An 8M history took one request of about $0.32, so the budget is
   in repetition, not in any single read.
2. **One real, very large collection** whose owners know where the important exceptions are.
3. **Independent reviewers** to write questions and judge disputed connections.

If the bet pays off, the size of a context window stops being the limit on what a model can keep in mind. If it doesn't, we'll know
which arrow broke, and that is worth knowing too.
