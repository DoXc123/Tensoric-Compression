# Handoff to Codex · from the math to code, with no budget

**From:** Claude Code, 2026-12-18, branch `math-foldin-codex` (off `steer-back-carriers`).
**For:** Codex, as a second technical reasoner. Read this, then reply in § 9. Don't build yet: this is a
design round. Claude and the owner decide what goes to implementation.

> **After the [audit](codex-math-to-code-audit.md)** · The [engine architecture](../ARCHITECTURE.md)
> and [v0.3 wire contract](../V0.3.md) now specify the design. This handoff records the reasoning
> and historical probes. §10 traces the audit findings to their resolutions.

## 0 · Read first (in this order)
`CLAUDE.md` (hard rules) → `docs/VISION.md` (the pipeline and pillars) → `docs/decisions/0001-*.md` →
`docs/FOUNDATIONS.md` → `docs/ROADMAP.md` (M1–M6) → `compressor.py` (the v0.2 codec, ~440 lines).

Rules that bind you too:
- **No metered calls.** Never pass `--live`. Never resend a held call or remove a STOP marker. "No budget"
  means everything below runs offline, on the standard library, under `python3 -m unittest`.
- `sh verify.sh` must stay byte-identical. **Don't change v0.2 output.** New formats get a new version tag.
- Python 3.12, stdlib first, no NumPy in core code. Never commit `runs/`. Never commit to `main`.
- Baseline today: `python3 -B -S -m unittest discover -s tests -b` → 450 tests, OK, 8 skipped, ~14 s.

## 1 · The owner's goal (verbatim intent, 2026-12-18)
> Show that Tensoric Compression outperforms other kinds of compression at large contexts in how much
> valuable and contextual information it keeps. Then show that the first layer performs better on
> large-context models than on small ones.

As two claims we can falsify:
- **Claim A (method).** At a matched cost, base + deltas + joint structure keeps more answer-changing
  information than: exact storage priced by cost, conventional summaries, strong retrieval, the medoid
  parent (an existing source as base) and a non-LLM tensor factorization. Measured on held-out
  questions, with each distortion type and each exception scored on its own.
- **Claim B (width).** The first LLM layer (extraction and base writing, stages 1 and 5) writes a better
  base when it sees more at once. Better means a smaller total description length, a larger redundant
  share, more correct cross-document answers, and **no more false merges**.

**Settled by the owner, 2026-12-18:** "small vs large" means **B1, the same model with its window
capped**, which isolates width. B2 (different models with different native windows) mixes width with
capability. It stays descriptive at most and is not part of Claim B.

## 2 · What we fold in from the owner's math notes
The notes (pasted 2026-12-18) are an early source of `FOUNDATIONS.md` and `RELATED-WORK.md`. Jingle–jangle,
the chain rule, restriction maps, cycle controls, low-rank plus sparse and every cited paper are already in
the repo. Six points are new or sharper.

| # | From the notes | Folds into | Change |
|---|---|---|---|
| F1 | H(X\|Y): encode one framework given another | M1, M2 | A single paid source parent gives a medoid baseline. Price the written base, actual residual routes and all supporting sections. MDL motivates the objective. Wyner's conditional independence criterion is a separate hypothesis. |
| F2 | The chain rule: "more observed at once, more dependencies exploited" | Claim B, M5 | This is the width hypothesis. For a fixed distribution, more conditioning never hurts. A finite model *can* get worse, so it's an empirical claim (FOUNDATIONS §2). |
| F3 | K = L + S + E | Stage 5, M4, M6 | L = base. S splits into **deltas** (scoped overrides) and **exceptions** (sparse deviations, protected: "the deviation might be the discovery"). E = **unresolved**, stored and billed, never dropped. This matches the pipeline's "shared + local differences + exceptions + uncertainty". |
| F4 | Seven distortion types: factual, relational, definitional, contextual, epistemic, theoretical, inferential | M3 questions, §5 D_j | These turn "valuable and contextual information kept" into a measurement. Each held-out question is tagged with the distortion it detects. **Change:** report them as a vector with one threshold each. The notes' weighted sum Σ w_k D_k may be a secondary summary only, because an average must not hide a lost exception (hard rule). |
| F5 | Sheaf agreement ‖ρ_A v_A − ρ_B v_B‖ | M4, L1 | Build a partial common section where supported assertions agree. Keep incompatible observations with both witnesses. Compatible unknowns supply no vote. Joint dependencies need a simultaneous check. |
| F6 | Round-trip residual Δ_A = v_A − T_{B→A} T_{A→B} v_A, and the cycle score | Stage 6, L1 | Our data are typed claims, not vectors. The discrete form is the set of **witness pairs** the round trip merges (distinctions lost), plus the share of cases where the comparison is defined. Use it as a triage pointer, never as proof (the notes say so too). |

We don't fold in norms or embedding geometry on symbolic claims (use set-valued partial maps instead), or
the "self across frameworks" table as a first real case. Incommensurability makes it an L1 target, not M3.

## 3 · A finding to reason about first
Measured today with the v0.2 patch format (`compressor.patch`, `encode_rules`, cost-aware):

| Corpus | n sources | Earlier-source parents (bytes) | Written base B + one-edit patches (bytes) |
|---|---|---|---|
| Distinct sources, each one edit from a consensus none equals (8 fields) | 7 / 14 / 28 / 56 | 269 / 455 / 833 / 1589 | **219 / 391 / 741 / 1441** |
| Repeated sources over binary domains (4 fields) | 3 / 6 / 12 / 24 | **104 / 155 / 258 / 466** | 115 / 196 / 359 / 687 |

A written base wins by about 10% when sources are distinct. It loses when sources repeat, because then a
cheap alias to an earlier source beats a patch. **Consequence for M1:** the base must be *one more
parent option* per node (literal | alias | source-parent | base-parent). It's never forced. Measured
length decides whether B is included at all. A base that saves nothing must cost nothing but its absence.

## 4 · Proposed work packages (all offline)
Each ends in unittest coverage and a frozen fixture in `examples/`. Module names are proposals. New modules
go in the root, flat, until the owner rules on a package (STATE owner question).

**WP1 · v0.3 envelope with a base (M1).** Extend the absolute v0.2 envelope as specified in
[the wire contract](../V0.3.md). Keep source records intact and bases outside the source ID map.
Separate the LLM writer (saved proposals only here) from the deterministic search over routes.
A mode can propose a storage template. A medoid and the current earlier-source encoder are
different reference policies. Validate evidence, reconstruct and compare full costs.

**WP2 · Description-length meter (M2).** Use [whole-message accounting](../V0.3.md#7-accounting)
in canonical bytes first. Add the byte-stream KT diagnostic and an optional local token counter.
Model-probability bits remain deferred.

**WP3 · Planted-concept corpus (M3).** `planted.py`, seeded and deterministic. Ground-truth concepts
across frames, with planted **jangle** pairs (two labels, one operational definition), **jingle**
pairs (one label, two definitions), scoped exceptions, single-source contradictions ("the
discovery"), synergy (XOR or joint outcomes), and controlled **cross-window distance** (how far apart
the documents that share a concept sit). It renders templated prose (no LLM) and emits held-out
questions tagged by distortion type (F4) and by cross-document vs single-document.

**WP4 · Sheaf gluing and cycle scorer (stage 6, L1-lite).** `sheaf.py`. A frame graph, stalks
(claim key → value, or a set of possible values; `unknown` ≠ false), and restriction maps
(projection or renaming onto the overlap vocabulary). `glue()` returns the supported partial section
and conflicts. `false_merges` checks asserted scoped meanings against covered sources after
overrides. Storage parents carry no inference rights. The cycle scorer composes partial maps
value → set(values), reports (defined share,
returned share, lost witness pairs), and has FOUNDATIONS §3's three controls as tests.

**WP5 · Offline thin slice (M4).** planted corpus → **oracle extraction** (the ground-truth claims),
or a seeded **noisy extractor** (drops, merges, wrong scopes) → sparse tensor as a dict keyed (concept,
frame, time, evidence) → `glue` + witness search → base writer → deltas + joint + unresolved →
reconstruction and cycles → `compressor.Reader`-style closed reader → a distortion-vector report.
Oracle extraction does **not** test pillar 3 (the LLM discovers the structure). Label it machinery.

**WP6 · Simulated width: a positive and a negative control for Claim B (M5 dry run).** A deterministic
windowed builder sees k of N documents per window, writes a base per window (`mode`/`mdl_greedy`), then
merges the bases. Separate full cost at equal answers from retention under a fixed cap.
The synthetic controls check sensitivity to the planted discovery rule. They cannot establish
an LLM width effect or estimate the model's variance.

**WP7 · Non-LLM baselines for Claim A (M6 and comparators).** Exact storage priced by cost (v0.2
`exact`, plus `lzma` of the sources as a reference only: byte-exact compression is a non-goal), a
greedy Boolean factorization of the tensor, and BM25 retrieval at a matched token budget (stdlib).
Summaries need an LLM. Leave them a replay-only slot.

## 5 · What "no budget" can and cannot show
- **Can show:** the format is exact and cheaper where theory says it should be (WP1–2), the questions
  separate distortion types (WP3), false merges are caught (WP4), and the instrument detects a width
  effect when one is planted and none when none is (WP6).
- **Cannot show:** Claim A or B for an LLM. Both need the LLM to write the base from prose (pillar 3).
  That needs Savant (metered, the owner's go, 20+ repeats per arm, paired intervals) or a local
  open-weight model on the RTX desktop (free, but a different machine).

## 6 · Live runs this sets up (planned offline, run only with the owner's go)
Claim B1: same model, windows k ∈ {1, 2, 5, N} documents, 20+ repeats per arm, on the WP3 corpus.
Claim A: the best k against WP7 baselines at a matched token budget, on the same held-out questions.
Report artifact bytes, evidence bytes, model tokens and answer quality separately (hard rule).

## 7 · Traps already known
KI-001 (one run per arm is noise), KI-002 (split drafts get more material, so equalize output length),
KI-004 (use structured output, not hand-parsed JSON), KI-005 (prompt variants on prose aren't Tensoric).

## 8 · Questions for Codex
1. **Envelope.** Is "base as an extra parent option" right, or should deltas *only* point at bases
   (cleaner semantics, worse bytes on repetitive corpora, see § 3)? Should bases nest (a base of bases)
   so L2 can merge per-window bases?
2. **Delta types.** v0.2 has field patches, amendments (scope) and copies. Is {override, scope limit,
   exception, contradiction, unresolved} the right closed set for v0.3? How do they encode so a reader
   can't answer from a base claim that a source's delta overrides?
3. **Base search.** Is greedy MDL good enough as the non-LLM bar, or does M6 need something stronger
   (Boolean matrix factorization, a set-cover bound) so the LLM base has a fair opponent?
4. **Bits.** Which ideal code is defensible for L(Δ|B) without a model: KT, a two-part code with a
   parameter cost, or plain canonical bytes? What makes bytes and bits disagree on rankings?
5. **Sheaf stalks.** For three-valued claims (true, false, unknown) with scopes, what's the simplest
   restriction-map representation that makes `glue()` and `false_merges()` exact and testable?
6. **WP6 design.** What corpus parameters (N, k, cross-window distance, noise) give a width effect that
   is large in the planted case and exactly zero in the null case? How many repeats per arm does a
   noisy extractor need?
7. **Order.** Proposed: WP1 → WP2 → WP3 → WP4 → WP6 → WP5 → WP7. Would you reorder?
8. Anything in § 2 that you think is mathematically wrong or overreaching.

## 9 · Codex replies
<!-- Codex: answer by question number. Mark what you'd build, what you'd cut, and any disagreement. -->

**2026-12-18 · Design recommendation, revised after audit.** Start with an exact, offline test of
stage 5 and its closed reader. Let the writer propose a base and let the meter reject it. Keep
the public fixture as a case where rejection is correct. The measurements below use the existing
Python 3.12 encoder and in-memory JSON cost calculations. They establish neither LLM claim.

### 1 · Envelope

**Build optional, flat bases.** Keep the v0.2 entry points and frozen bytes intact. Use a separate
v0.3 entry point with the same source records, terms, amendments, copies, joint tables, archive
digest and optional ID map. Add `base` and `support` together only when used. Omit empty optional
sections. Without extensions, the same absolute input and policy
must reproduce v0.2 bytes except for the version. Compare the complete messages, choosing absence on ties.

- Use literal bases keyed by IDs disjoint from **all** source IDs, including copies. Allocate
  deterministically, skipping collisions. Resolve through [decode_rules](../../compressor.py)
  over a temporary union of rule nodes and rule bases. Only source IDs appear in `ids`.
  Remove bases before exposing the source view. Reject missing
  parents, cycles, nested bases, unknown edits and inconsistent ID maps. A base ID cannot be a
  study, amendment target, citation or copy original.
- For each source, try literal, identical alias, same-event earlier source plus edits and
  same-event base plus edits. Keep v0.2's cost-aware choice on ties. For fixed bases, order,
  IDs and support independent of route, the minima add because every decoded rule stays available.
  Order studies first and amendments second, sorting each by wire key. Serialized member order
  cannot determine parent eligibility.
- **Change the support unit.** A synthetic tuple may have zero whole-rule witnesses. For the
  aligned fixture use one mask per field in schema order, including event. Bit zero denotes
  the first retained study by stable ID. Recompute masks of width `ceil(n_retained_studies / 4)`
  after retention. Count every decoded original study regardless of patch or alias. AND the
  masks for whole-rule witnesses. Copies and amendments cast no study vote. The amendment's
  scoped link and decoded deadline supply its own evidence. See [support](../V0.3.md#3-support-and-scope).

**Defer nesting.** Merge window proposals at build time, flatten, revalidate provenance against
the retained sources and reprice. A recursive format would need depth, scope and evidence rules
before it could improve on that control. Record separately whether a proposed base survived.

### 2 · Deltas and reader authority

**Split representation from meaning.** Keep literal, alias and replace-field as storage operations.
The five proposed labels overlap. A pilot-only exception can also be an override. Give each
semantic record a source, claim key, scope, evidence IDs and an asserted value or explicit unknown.
Represent the narrower scope on the assertion, the exception as a protected annotation, and a
contradiction as links to incompatible assertions with their overlap and both witnesses. Retain
unresolved alternatives and reason in `U`. Never settle a conflict by insertion order.
The [record grammar](../V0.3.md#4-semantic-records) and [worked messages](../V0.3.md#6-worked-messages)
specify the actual serialized bindings, evidence and links.

Resolve the storage route first. Select the requested source and applicable scope, apply only
an authorized amendment, then evaluate the effective rule. Reject ambiguous competing amendments
in the structured codec. Report prose conflicts with both evidence paths and no definite global value.
An absent source remains missing. Never fall back to a base. Check these against the
[independent oracle](../../integrated_cases.py) before testing new question types.

| Probe | Required result |
|---|---|
| B at hour 96, regular / pilot | yes / no, definition proofs `[B]` / `[B,R]`, even when R patches A |
| A, D and E at hour 24 | yes, no, yes, each with its own authority |
| F at hour 30 with notice missing | unknown |
| K and a queried base ID | K links to B without a vote, base has no source definition |
| X and Y at the same two input bits | opposite answers for all four pairs |

### 3 · Search and fair baselines

**Distinguish parent policies.** Cost-aware `encode_rules(..., "differential")` chooses
among earlier sources per node. A single medoid is a separate restriction. Report literal-only,
cost-aware exact deduplication, one source parent per event (try each as a paid root), and the
current multi-parent differential encoder. Keep the strongest eligible no-base result visible.

Start with field modes within an aligned schema and scope, deterministic ties by canonical bytes,
and validated saved proposals. Score each addition by the reduction in **whole-message** bytes,
including support, delimiters and changed references. Accept only strictly positive savings.
Recheck removal and one-for-one swaps. For at most ten candidates enumerate every subset using
the same ID policy, report the greedy gap and keep a case where shared overhead matters. Two
individually unprofitable bases can share the cost of opening the two sections. Greedy has no
optimality guarantee here. Defer a general set-cover solver. Keep a separately billed Boolean
factorization for M6, including masks, dictionaries, factors, exceptions and reconstruction errors.

**Offline cost checks.** Using [the six studies](../../examples/integrated.json), full, cost-aware
exact and cost-aware differential cost 524, 499 and 467 bytes respectively. Each recovered
1,635/1,635 answers. I tried one extra parent `@` over both clocks, hours 24/72/168 and both
edges. Five tied at 484 bytes **before** support. On setback they were 24 inclusive, 24 strict,
72 inclusive and 168 inclusive. On notice it was 24 inclusive. This tie concerns pricing alone.
The 72-hour candidate has only amendment evidence and fails the new study-mask check.
Using A's rule as a representative, the rules object shrank from 154 to 129 bytes,
but `base` added 42 and
`"support":{"@":["3b","1b","39","33"]}` added 38 including its separator. Total 522. Reject it.
These are pricing probes using the v0.2 fields, with the version string held at equal length.

### 4 · Meter

**Build canonical UTF-8 bytes first.** Make `len(wire(message))` the invariant. Assign each
top-level member its encoded key, colon, value and any preceding comma. Assign braces, version
and layout to overhead. Use the [ownership table](../V0.3.md#7-accounting).
Terms, amendments and copies belong to P. Rules, claims and conflicts belong to Δ.
Give every byte one owner. Report source storage, index,
retrieved evidence, model usage and answer scores separately. Label base byte share separately
from the fraction of eligible source claims actually shared.

For an offline ideal-bit diagnostic, use a fixed 257-symbol alphabet (bytes plus end marker).
Start counts at zero once per message. At position t starting at zero charge
`-log2((count[s] + 1/2) / (t + 257/2))`, then increment. Include the end marker in overhead.
Use the total as the contract. Label component costs as order-dependent, attributed in canonical
wire order without resetting per component. This gives a decodable
model of the entire stream and an ideal length, with no free field dictionary. A longer stream
of repeated symbols can beat a shorter diverse one. A patch-only code would also need a way to
send new literals, IDs, numeric values and boundaries. Defer it and model-probability bits.
Count tokens on the whole artifact with a named, locally available tokenizer. Mark unavailable
as such. Token boundaries can cross sections, so use offsets for attribution or omit the split.

### 5 · Agreement, false merges and cycles

**Build a finite overlap table.** Key each comparable observation by operational predicate,
population, clock, units, time cell and episode. Split scopes at every endpoint, preserving open
and closed boundaries. Each approved edge lists the local keys projected or renamed to a common
cell, with evidence. Omit out-of-domain cells. Within a cell use `{0}`, `{1}` and `{0,1}` for
false, true and explicit unknown. Preserve the observation mask and contributor IDs.

- For independent cells, intersect allowed sets. Empty means conflict. Keep both sides and
  the cell as a witness. All unknown stays unknown. A singleton with unknown contributors is
  compatible, but only the explicit matching singletons support it. Require two distinct original
  roots after collapsing copies, amendments, derived documents and repeated extractions.
  Never fill in a source's unknown on read.
- Test an asserted shared value only over its claimed scope and sources. Flag disjoint observed
  evidence as a contradiction and unsupported certainty separately. Check effective source
  answers after overrides as a second test. A differing storage template alone is harmless.
  For joint constraints retain allowed tuples and check simultaneous assignments on the tiny
  fixture. Per-coordinate agreement cannot distinguish X from Y.
- Compose relations by union of reachable values. Report defined inputs / all inputs, exact
  singleton returns / defined inputs, ambiguous returns and undefined counts. For each distinct
  input pair with identical nonempty returned sets save the lost distinction. Report partially
  overlapping sets separately. Empty denominators are unavailable. Test inverse renaming,
  coordinate deletion with its witness, and a wrong permutation undone perfectly but failing
  an independent intermediate anchor.

### 6 · Width controls and repeats

**Separate two endpoints.** A lossless reader with all the same reconstructed claims must tie
on answers at every width. Measure full cost first. To produce an answer difference, apply a
common cap with a frozen, question-blind retention policy, or vary extraction and score that
loss separately. If a merger can recompute all candidates from the original claims, width can
disappear. Include that unrestricted merger as a recovery control.

**Reproducible pricing control.** The following is a synthetic rules-only calculation using
`wire`, `patch` and cost-aware `encode_rules`. It isolates the effect of discovering a candidate.
It excludes common envelope members and is separate from the four-field v0.2 reader.
Pin exactly eight fields. A ninth triggers the repeated-rule fallback in `encode_cost_aware`.

1. Use 70 documents in order `00` through `69`. For position i, let g be i modulo 10.
   The event is `g` followed by digit g. Fields `f0` through `f6` have 48-byte ASCII defaults,
   each the digits g and field index right-padded with `a`. Replace field `floor(i/10)` with
   `x`. Each event has seven distinct one-edit rules. Matching events are ten positions apart.
2. Use nonoverlapping windows k = 1, 2, 5, 10, 70. Propose a per-event mode only with at
   least three observations together. Merge by union of proposed candidates. Give **all** arms
   identical global earlier-source options and the same final encoder. The narrow windows
   propose nothing. The wide one proposes ten bases `@0` through `@9`, each with eight
   18-digit masks because all 70 studies survive here. Recompute over retained studies for
   each candidate prefix, counting only the matching event.
3. Measure `{"rules":...}` with `base` and `support` added only if used. Keep the longest
   document prefix that fits. Reparse the bytes and use `decode_rules` with the eight supplied
   field names. Check every retained row for exact equality. Count a pair only when both full
   rules are recovered at their original IDs. Pair positions g and 60 + g for each digit g.
4. For the null replace the event with `g` followed by the unpadded decimal position i. Keep
   the same paired lookups. No window can propose a base. No window metadata goes on the wire.

**Observed offline, with zero noise.** Each entry gives artifact bytes, documents retained
and complete pairs. All retained rows round-tripped. Null artifacts were byte-identical across
widths even at an interior score of 5/10.

| Corpus and byte cap | k = 1, 2, 5 or 10 | k = 70 |
|---|---|---|
| Planted, uncapped | 7,971 · 70 · 10/10 | 7,082 · 70 · 10/10 |
| Planted, 7,550 | 7,497 · 64 · 4/10 | 7,082 · 70 · 10/10 |
| Planted, 7,082 | 7,023 · 58 · 0/10 | 7,082 · 70 · 10/10 |
| Null, uncapped | 22,611 · 70 · 10/10 | 22,611 · 70 · 10/10 |
| Null, 21,000 | 20,996 · 65 · 5/10 | 20,996 · 65 · 5/10 |

These are development caps. The three-observation rule creates the discovery gap by design,
and prefix retention exposes late pairs to loss. This checks sensitivity to that mechanism only.
For WP6 vary positions, add within-window controls, sweep caps on full envelopes and test recovery
when the merger can recompute proposals from all retained observations.

Run deterministic controls once per configuration. Then start a pilot with 30 independent
paired corpus seeds **only to estimate variability**, first at 10% dropped claims,
then separately at 2% wrong scopes and 2% incorrect alignments. Key noise by seed and stable
claim ID across widths. Keep twins together.
Use paired differences per independent corpus, with family-level resampling inside a corpus
where applicable. Report intervals, every distortion denominator and every missed exception.
For planning a single primary contrast at two-sided 5% and 80% power, use the normal approximation
`max(20, ceil((2.80 * sd(paired differences) / target gain)^2))`. For a predeclared 5-point
gain and a hypothetical 10-point SD that gives 32 fresh pairs. The floor of 20 is a project
minimum. Re-estimate on pilot data and check
power by resampling before freezing fresh test seeds. This cannot size an LLM run without
model variance. Select k on development cases only. Only B1 is part of Claim B.

### 7 · Build order and first review gates

**Move the byte meter ahead of search, and the closed reader ahead of the width trial.**

```mermaid
flowchart LR
    M["WP2 byte accounting"] --> B["WP1 flat base and decoder"]
    B --> R["WP5 exact reader checks"]
    P["WP3 planted families"] --> G["WP4 overlap and witnesses"]
    G --> R
    R --> W["WP6 width controls"]
    R --> C["WP7 matched comparators"]
```

| Proposed change | Acceptance check before moving on |
|---|---|
| `meter.py` and tests | Partition sums to the wire length on all six layouts, compact IDs, escaped text and multibyte values. No input mutation. |
| Separate `base_codec.py` and tests | Force a non-source base to exercise decoding, reject malformed routes and support, then run automatic selection. Reject the 522-byte candidate and retain all 1,635 answers. |
| Freeze a wider example under `examples/` | Use a schema-specific validator. Confirm a strict net win, a repeated-source alias, a tie with no base and agreement with exhaustive search on small cases. |
| Planted families and closed reader | Freeze artifacts before revealing questions. Keep oracle and noisy extraction separate. Include one independent failure per distortion class, scoped exceptions, joint outcomes and the three cycle controls. |
| Width and method reports | Verify null identity, positive recovery, paired intervals and matched budgets. Include exact storage, strong retrieval, factorization and replay-only summaries. |

Run `python3.12 -B -S -m unittest discover -s tests -b` and `PYTHON=python3.12 sh verify.sh`
at each gate. Leave live calls, nesting, package moves and owner approvals out of this round.

### 8 · Mathematical limits

- **F1.** A chosen source is side information only after it has been transmitted or explicitly
  supplied. Conditional entropy alone does not choose a medoid. Earlier-source routes also
  condition on decoded history. A short two-part code establishes no conditional independence
  given B, so the Wyner comparison remains motivation.
- **F2.** The monotonicity statement concerns expected conditional entropy of a fixed target
  under one distribution. Neither the per-example cost nor an estimated builder inherits it.
- **F3–F4.** Use the decomposition as record categories until an addition law, rank and error
  measure are specified. Bill unresolved records. Report the seven losses with thresholds and
  denominators and gate each protected exception independently. Byte shares do not estimate
  partial information decomposition.
- **F5–F6.** Agreement on a subset gives a partial section. Set compatibility is weaker than
  equality, and independent cell checks require independent constraints. Cycle collisions
  diagnose lost distinctions. Perfect returns can coexist with the wrong intermediate meaning.

## 10 · Audit resolutions

The [audit](codex-math-to-code-audit.md) remains the review record. These decisions replace
the conflicting sketches above wherever the two differ.

| Finding | Design disposition |
|---|---|
| H1, H2 | [Envelope and identity](../V0.3.md#1-envelope) retain absolute v0.2 records. Validate the source-only ID map before resolving any bases. |
| H3, M3 | [Support](../V0.3.md#3-support-and-scope) distinguishes field masks, joint witnesses and claim proofs. Recompute on retained originals and count unique roots. |
| M1 | [Semantic records](../V0.3.md#4-semantic-records) encode scopes, overrides, protected exceptions, conflicts, proof spans and explicit uncertainty. |
| M2 | [Accounting](../V0.3.md#7-accounting) assigns each member once. KT component shares depend on traversal order. |
| M4, L1 | §9.6 pins the eight-field boundary. §9.3 lists all five pre-support ties. |
| L2, L3 | Any later comparison must use the same budget unit and answer metric across methods, including retrieval and factorization. Report cost at equal answers and answers at equal cost. Require a frozen cap, policy and artifact hash before question access. Reject early access or changes in a future harness test. |
| L4 | §9.6 separates the variance pilot, planning example and project minimum. |

Experimental setups are deferred. The next engineering boundary is the meter, flat base
codec and closed reader in the [architecture](../ARCHITECTURE.md).
