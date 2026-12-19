# Experimental designs · Tensoric Compression

**Proposed · 18 December 2026.** Only a small exploratory subset has run ([thin slice](THIN-SLICE.md#results)). Derived from the
[engine architecture](ARCHITECTURE.md), the [v0.3 contract](V0.3.md) and the revised
[design plan](plans/codex-math-to-code.md) with its [audit](plans/codex-math-to-code-audit.md).
Every metered experiment defaults to offline planning and needs the owner's go.

## 1 · What must be shown

The architecture's unit of preservation is **a distinction that changes an answer**. Every
experiment below scores the same thing: a **distinction pair**, two (source, scope, query)
readings whose true answers differ. A pair counts as preserved only when the reader answers
both sides correctly, with the right status (`answered`, `unknown`, `conflict`, `missing`,
`out_of_scope`). This is the §9.6 "complete pair" generalised to prose.

| Claim | Statement tested | Experiments |
|---|---|---|
| **I · Instrument** | The codec, meter, questions and witness checks measure what they claim, offline | E1–E5 |
| **S5 · Writer** | An LLM writing the base from local-vocabulary claims beats non-LLM bases on the same claims | E6 |
| **B1 · Width** | The same model, with its window capped, writes a worse first layer than with a wide window | E7 |
| **A1 · Method** | At matched reader cost, base + deltas preserves more distinction pairs than the comparators | E8 |
| **A2 · Scale** | A1's margin grows with corpus size | E8 |
| **T · Transfer** | The planted results hold descriptively on a real corpus | E9 |

Two facts from the plan shape every design.

1. **A lossless reader ties at every width.** The codec is exact on Kᵣ. Answers can differ
   only because extraction differs (K moves), because synthesis differs (B and T move) or
   because a cap forces retention. Each design says which of the three it varies.
2. **If the merger can recompute proposals from all claims, width disappears** (§9.6).
   So every width design fixes what the merger may see, and includes that recovery as a control.

## 2 · Shared apparatus

### 2.1 Planted corpus (M3)

A seeded generator writes families of documents with known ground truth, renders them as
prose (no LLM) and emits held-out questions. One family is one concept and its sources.

| Family type | What it plants | Distortion class it feeds |
|---|---|---|
| Shared (jangle) | One operational predicate under m different local labels | Definitional, factual |
| Jingle trap | One label naming two different predicates | Definitional |
| Scoped exception | An amendment that changes one cell (the pilot 72 h) | Contextual, protected exception |
| Contradiction | Two roots disagree on a cell | Epistemic |
| Explicit unknown | A source states it does not know | Epistemic |
| Partial implication | 24 h ⇒ 168 h, not the reverse | Inferential |
| Frame shift | A statement that holds only under its theory's assumption | Theoretical |
| Synergy | A joint outcome table (XOR over ordered arguments) | Relational |
| Lineage trap | A copy or derived document that must not count as a second root | Epistemic |
| Filler | Unrelated text that sets corpus size | none (scale only) |

Parameters: families F, sources per concept m, **cross-window distance d** (token distance
between documents of the same family), filler ratio, and rendering style (at least two
template grammars, so a builder cannot win by matching one template).

Placement matters. **Near** families keep all their documents inside the smallest window.
**Far** families spread them wider than every capped window. Near families are a
within-corpus control: width should not help them, and any drop there measures long-context
degradation rather than discovery.

Questions come from ground truth only. Each is tagged with one distortion class, cross- or
single-document, near or far, and expected status. Every protected exception has its own
question. Questions are never shown to a builder.

### 2.2 Fixed protocol for every experiment

- **Discovery boundary (pillar 3).** Builders get source text, the v0.3 grammar and a budget.
  No intended alignments, exception lists, target questions or answer keys. Designs that
  supply structure (oracle extraction) are labelled *machinery* and make no LLM claim.
- **Freeze before questions.** Write the cap, unit, retention policy and artifact hash to a
  manifest before any question is revealed. A later change voids the run (audit L3).
- **Retention under a cap.** Primary policy: keep whole dependency groups in stable document
  order until the cap (question-blind, arm-neutral, as in §9.6). Sensitivity policy:
  most-supported groups first. Report omissions separately from unknowns.
- **Reader.** For comparisons across methods, one LLM reader receives each artifact as its
  context and answers with structured output (KI-004): status, value, source IDs, spans. The
  deterministic closed reader is reported alongside for Tensoric arms.
- **Scoring.** Deterministic against the key. Evidence validity (do the cited spans support
  the answer?) is scored separately, with human adjudication for disputes (KI-003).
- **Costs, separately (hard rule).** Artifact bytes, artifact tokens, evidence tokens read,
  model input and output tokens for build and read, archive and index storage.
- **Statistics.** The unit is an independent corpus seed. Arms are paired on the same seed.
  Report paired differences with cluster-bootstrap 95% intervals (resample seeds, then
  families within a seed). Report every denominator and list every lost protected exception
  by name. No weighted average replaces the per-class vector (F4).
- **Development vs test.** Prompts, k and caps are tuned on development seeds only. Test
  seeds are fresh and drawn after the manifest is frozen. Sample size for a primary contrast:
  `n = max(20, ceil((2.80 · sd / Δmin)²))`, with sd from a pilot (§9.6).

## 3 · The ladder

| ID | Question | Stage | Claim | Mode | Needs |
|---|---|---|---|---|---|
| E1 | When does a written base pay for itself? | 5 | I | Offline | M1, M2 |
| E2 | Do the questions detect each distortion class? | 6–7 | I | Offline | M3, reader |
| E3 | Does each record type earn its bytes? | 5–7 | I | Offline | M3, reader |
| E4 | Are false merges caught, and are cycles honest? | 3–4, 6 | I | Offline | WP4 |
| E5 | Can the instrument see a width effect, and how noisy is it? | 1, 5 | I | Offline | E1–E4 |
| E6 | Does an LLM write a better base than non-LLM methods? | 3–5 | S5 | Replay or local model | E1–E4, writer seam |
| E7 | Does a wide first layer beat a capped one? | 1, 5 | B1 | **Live** | E5, E6 |
| E8 | Does Tensoric beat the comparators at matched cost? | all | A1, A2 | **Live** | E7 |
| E9 | Does it hold on real text? | all | T | **Live** | E8 |

## 4 · Designs

### E1 · The base pricing law (offline)

**Question.** Under which redundancy patterns does a written base reduce total length, and
does the encoder include it exactly then?

**Factors.** Sources n ∈ {4, 8, 16, 32, 64}. Pattern ∈ {repeats, one edit from an unseen
consensus, mosaic (each field shared by a different subset, no whole-rule witness), null}.
Field width ∈ {4, 48 bytes}. Fields ∈ {4, 8} (pinned at most eight, §9.6).

**Arms.** Literal, cost-aware exact, single medoid parent (each source tried as a paid root),
v0.2 differential, v0.3 with a mode-proposed base, v0.3 with greedy MDL, and v0.3 with
exhaustive search over the candidate set where n ≤ 8.

**Measures.** Whole-message bytes, KT ideal bits, tokens under a named local tokenizer,
whether a base was chosen, support validity, exact reconstruction, rank agreement between the
three units (Kendall τ, answering Codex Q4), and the greedy-to-exhaustive gap.

**Predictions.** A base is chosen for one-edit and mosaic patterns and never for repeats or
null, matching §3 of the plan. Mosaic bases carry zero joint witnesses and the reader never
cites them as a conjunction.

**Pass.** Zero reconstruction failures. v0.3 is never longer than v0.2 in any cell. No base
is selected where removing it is cheaper. The greedy gap is reported, not hidden.
**Cannot show.** Whether anything proposes good bases.

### E2 · Mutation test of the question set (offline)

**Question.** Does each distortion class have questions that fail when, and only when,
that class is damaged?

**Design.** On 30 planted seeds with oracle extraction, build the v0.3 artifact. Apply one
mutation at a time, at five random eligible sites per operator.

| Operator | Class |
|---|---|
| Change an observed value | Factual |
| Drop a factor argument, or swap argument order | Relational |
| Turn a partial map into `equivalent` | Definitional |
| Widen a scope dimension to unrestricted | Contextual |
| Replace `null` with a value, or delete a conflict | Epistemic |
| Move a claim to another frame | Theoretical |
| Alter a map image so a different conclusion follows | Inferential |
| Delete one protected exception | Exception |
| Count a copy as a second root | Lineage (validator should reject) |
| Change only a storage route | Null mutation |

**Measures.** A detection matrix, P(class j question fails | class i mutation), plus the
share caught by the validator before reading.

**Pass.** Every semantic mutation is caught by at least one question or by the validator.
Each exception deletion fails that exception's own question. Null mutations change zero
answers. Off-diagonal leakage is reported. Some is expected, because a factual change can
break an inference.

### E3 · Section knockout: the price of each pillar (offline)

**Question.** Which v0.3 sections preserve which distinctions, and at what byte cost?

**Design.** Same seeds and oracle artifacts as E2. Flatten one section at a time:
conflicts → keep the first side; unresolved → drop; scopes → `{}`; factors → marginals;
exceptions → drop; partial maps → `equivalent`; evidence → drop.

**Measures.** Bytes saved and distinction pairs lost, per class, per knockout. The result
is a table of bytes per preserved distinction for each pillar. It also gives a structure-free
"flattened extraction" reference for E8.

**Pass.** Each knockout saves bytes and loses pairs in its own class. A section whose
knockout loses nothing on any family is either dead weight in the grammar or a gap in the
questions. Either finding goes to KNOWN-ISSUES before E6.

### E4 · Witness search, false merges and cycles (offline)

**Question.** Does the alignment check accept true equivalences and reject planted false
ones, and do the cycle diagnostics pass FOUNDATIONS §3's three controls?

**Inputs.** Proposals are the true equivalences plus planted wrong ones: jingle pairs, pairs
that differ only at a boundary cell, only in the pilot cohort, only in clock or units, and
copies offered as a second root.

**Factors.** Witness location ∈ {singleton endpoint, interior, independently varying
dimension, cohort-only}. Check mode ∈ {exhaustive on a finite universe, heuristic boundary
search, label match only}. Label match is the negative control that proves the test has teeth.

**Measures.** False merges accepted, true equivalences proven, true equivalences left
unproved, conflicts recorded with both witnesses. For cycles: defined share, exact singleton
returns, lost witness pairs, and the three controls (inverse relabeling returns everything,
coordinate deletion yields a saved witness pair, a wrong permutation round-trips but fails
an independent anchor).

**Pass.** Exhaustive mode accepts zero false merges. Label-only mode accepts every jingle.
Heuristic recall is reported by witness location. A failed search leaves a proposal unproved,
never accepted.

### E5 · Simulated width with noise: sensitivity and power (offline)

**Question.** With a noisy extractor in place of an LLM, does the full pipeline detect a
planted width effect, show none in the null, and how variable is it?

This extends the deterministic §9.6 control, which the audit reproduced, from rules to
planted prose claims.

**Factors.** Windows k ∈ {1, 2, 5, 10, N}. Placement ∈ {near, far}. Noise ∈ {none, 10%
dropped claims, 2% wrong scopes, 2% wrong alignments}, keyed by seed and stable claim ID so
twins stay together across widths. Merger ∈ {union of window proposals, recompute from all
claims (recovery control)}. Corpus ∈ {planted, null}. 30 seeds.

**Measures.** Uncapped bytes, distinction pairs at two frozen caps, false merges, redundant
share (eligible claims bound to a validated base ÷ claims with an agreeing second root).

**Predictions.** The effect appears for far families only. Null artifacts are byte-identical
across k. The recovery merger removes the effect. Noise shrinks it without reversing it.

**Deliverable.** The sd of paired differences, which sets a lower bound on n for E7.
An LLM adds variance this cannot estimate.

### E6 · The writer test: LLM base against non-LLM bases (replay or local model)

**Question.** Given correct local claims in each source's own vocabulary, does an LLM write a
base that is cheaper and no less faithful than the best non-LLM base?

This isolates stage 5 (and the alignment in stages 3–4) from extraction. Oracle claims keep
their local labels. Jangle pairs are not normalised and no alignment is supplied, so the LLM
must discover which labels correspond. Pillar 3 holds for stages 3–5, not stage 1.

**Arms.** LLM writer (10 samples per corpus, saved for replay), mode base, greedy MDL,
greedy Boolean factorization over the label-keyed tensor (M6), medoid, no base. All arms
pass through the same validator, witness check and compiler.

**Measures.** Proposals accepted and rejected, with the reason (evidence, witness, scope);
bytes against the best non-LLM arm; jangle pairs found; jingle pairs refused; exceptions
preserved; **escaped false merges** (accepted by the validator but wrong against ground
truth, which reveals validator gaps).

**Predictions.** Label-keyed factorization proposes jingle merges, which the witness check
rejects, and misses jangle pairs. The LLM finds jangle pairs, so it opens bases the
factorization cannot see.

**Pass.** On jangle-rich seeds (≥ 20, paired), the LLM arm is strictly shorter than the best
non-LLM arm, with zero escaped false merges and no lost exception. On jangle-free seeds the
LLM gains nothing, which is a control. A local open-weight model on the RTX desktop makes
this free. Savant needs the owner's go.

### E7 · Claim B1: width of the first layer (live)

**Question.** Does the same model, reading wider windows, produce a first layer (extraction
plus base writing) that preserves more cross-document distinctions, at no more false merges?

**Arms.** Window caps are token caps, applied identically to extraction (k_E) and synthesis
(k_S), with contiguous non-overlapping windows in a seeded document order.

| Arm | k_E | k_S | Role |
|---|---|---|---|
| D1–D4 | C₀, 4C₀, 16C₀, full | same | Dose response (primary contrast D4 vs D1) |
| X1 | C₀ | full, over extracted claims only | Mechanism: does width help synthesis? |
| X2 | full | C₀ | Mechanism: does width help extraction? |

X1 works because extracted claims are far smaller than the originals, so a full synthesis
pass over claims fits where the originals would not.

**Fixed across arms.** Model and version, prompts, temperature, grammar, compiler and
retention. **Total output tokens per arm are equalised** (KI-002). The primary merge is
deterministic: union of claims and proposals, with support recomputed over all retained
claims but no new proposals. An LLM merge that may reopen originals (Architecture §8) is a
secondary arm and doubles as the recovery control.

**Corpus.** Planted, sized to fit the model's full window, with near and far families. A
null corpus with no cross-document families runs on a few seeds as a control.

**Primary endpoint.** Cross-document distinction pairs preserved at the frozen byte cap,
D4 minus D1, paired by seed, one-sided at α = 0.05 against a predeclared Δmin.
**Co-primary, non-inferiority.** False merges per artifact in D4 do not exceed D1 by more
than a predeclared margin. Claim B requires "no more false merges".

**Secondary.** Uncapped bytes, redundant share, the per-class vector, the named list of lost
exceptions, single-document accuracy (a control: width should not matter), extraction recall
against ground truth (to localise the effect), the dose-response slope over log cap, the
near/far interaction, and build cost.

**Reading the mechanism.** X1 ≈ D4 means width pays at synthesis. X2 ≈ D4 means it pays at
extraction. A near-family drop at D4 measures long-context degradation, reported separately.

**Size.** A pilot of 5 seeds per arm estimates sd, combined with E5. Test seeds are fresh,
n from the formula, at least 20 per arm. Price it with `supervisor/experiment/budget.py`
before asking the owner.

**Falsified if** the primary interval's upper bound falls below Δmin, or the co-primary
margin is exceeded.

### E8 · Claim A: method at matched cost, and the scale trend (live)

**Question.** At an equal reader budget, does Tensoric preserve more distinction pairs than
each comparator, and does its margin grow with corpus size?

Two comparison families keep storage assumptions honest.

| Family | Archive at read time? | Arms |
|---|---|---|
| **Closed** | No | Tensoric (k fixed from E7 development seeds), no-base ablation (v0.2 differential over the same K), medoid base, factorization base (M6), flattened extraction (E3), conventional summary (same model, same width), cost-aware exact storage of a document subset |
| **Open** | Yes | Tensoric with billed evidence expansion, BM25 retrieval, a stronger retriever if one is available locally |

**Factors.** Reader budget ∈ three levels, fixed as fractions of corpus tokens before the
run. Corpus size S ∈ two or three levels (for example about 100K and 1M tokens of planted
text, filler set by the generator). Thirty million tokens is L2 territory and out of scope,
so A2 is a trend, not proof at 30M+.

**Matched cost.** The unit is reader input tokens under one named tokenizer: artifact plus
any retrieved or expanded evidence. Build cost (Tensoric's is high, retrieval's is low) and
archive storage are reported separately and never folded into the match. Both views are
reported (audit L2): answers at equal cost, and the smallest budget that reaches a target
score.

**Primary endpoint.** Within each family, cross-document distinction pairs at the middle
budget, Tensoric minus the strongest comparator in that family. The strongest comparator is
named from development seeds before the test (summary in closed, BM25 in open is the
expectation). Holm correction across the remaining comparators.

**A2 endpoint.** The slope of the Tensoric margin over log S. Predicted positive.

**Ablations that answer specific doubts.** Tensoric minus no-base isolates the written base.
Tensoric minus flattened extraction isolates the structure. Tensoric minus summary isolates
the base-plus-delta form against free prose (decision 0001).

**Falsified if** the primary interval in a family excludes a positive margin, or the A2
slope's interval lies at or below zero.

### E9 · Real-corpus transfer (live, descriptive)

**Question.** Do the planted results hold on text nobody planted?

Use the ten-paper corpus (`competition/semantic/`) or the project-history study (L3).
Someone blind to the artifacts writes the questions and tags them by class. Support is
adjudicated by a human (KI-003). Run the E8 primary arms at one budget. With few independent
cases this is descriptive. It is not confirmatory (KI-001). Run it only after E7 and E8.

## 5 · Threats to validity

| Threat | Control |
|---|---|
| Builder pattern-matches the generator's templates | Two rendering grammars. Report results for each. E9 on real text |
| Split arms get more total output (KI-002) | Equal total output tokens in E7. Sweep the output budget as a sensitivity check |
| Question leakage into build | Questions are generated separately and revealed only after the manifest hash |
| Long-context degradation masks discovery | Near families measure it separately |
| Merger recovers width | Deterministic primary merge. Recovery arm reported |
| Retention policy favours one arm | Question-blind, arm-neutral primary policy, plus a sensitivity policy |
| Structured artifact gets a special reader | Same LLM reader for every arm in E8. Deterministic reader is secondary |
| Unit choice flips rankings | Bytes, tokens and KT bits, with rank agreement from E1 |
| A high average hides a lost exception | Per-class vector and the named list of lost exceptions in every report |
| Hand-supplied structure | Discovery boundary in §2.2. Oracle designs labelled machinery |

## 6 · Order and gates

```mermaid
flowchart LR
    E1["E1 pricing law"] --> E5
    E2["E2 mutation test"] --> E3["E3 knockout"]
    E3 --> E5["E5 simulated width"]
    E4["E4 witness and cycles"] --> E5
    E5 --> E6["E6 writer test"]
    E6 --> E7["E7 B1 width · live"]
    E7 --> E8["E8 A1/A2 method · live"]
    E8 --> E9["E9 real corpus · live"]
```

E1–E5 follow the engineering boundary already planned (meter, flat base codec, closed reader,
then M3 and WP4). Each gate is its pass list above. E6 is the first point where pillar 3 is
tested, and the first live spend if no local model is used.

## 7 · Decisions the owner needs to make

1. **Δmin** for E7 and E8, in distinction pairs per corpus or percentage points.
2. **The false-merge margin** for E7's non-inferiority test.
3. **Caps and budgets**: the E7 byte cap and the three E8 reader budgets.
4. **The live model**: Savant (metered) or a local open-weight model on the RTX desktop for
   E6 and the E7 pilot. Claim B1 needs one model throughout.
5. **The family list in §2.1**: it defines "valuable and contextual information", so it
   should be yours rather than the generator's.
6. **Whether the LLM merge arm** in E7 is primary, secondary or cut.
