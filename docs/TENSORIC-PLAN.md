# Tensoric Compression · The first integrated experiment

16 December 2026 · Research plan · No live model results

[The v0.2 offline results](V0.2.md) cover sections 1–3 on a public development case. Sections 4–5 remain proposed work.

**Can we share a definition across studies, retain the smallest differences that change its interpretation, and reconstruct the right answer in each study's own terms?**

Start with a finite case where every answer can be checked. Introduce Savant when we can measure which part of the task it solves. Scale the archive only after we can explain a failure on one page.

## What we have and what we are postponing

The [existing pilot](../pilot.py) gives Savant either explicitly linked records or the whole collection. Python then shares identical event, deadline and boundary triples across studies and retains the three source IDs per study. A deterministic reader checks episodes near each deadline. This is a useful exact-deduplication baseline.

Both arms use the same representation. The linked arm can follow every relevant ID. Adding unrelated studies mostly tests retrieval and distraction. There is no comparison of perspectives, no encoding of partial differences and no search for a sufficient set of anchors. **The standalone live run is deferred.** Reuse the parser, source tracking and replay support when testing the method below.

## 1 · One case that exercises the theory

Start from the [invented study instructions](../examples/frames.json). Extend them with the following development cases. These are proposed examples, outside the held-out evaluation.

| Local measure | Operational meaning | What must survive |
|---|---|---|
| A · commitment | Return by hour 24 after a setback | Event, time origin and inclusive boundary |
| B · resumption | Return by hour 168 after the same setback | A later deadline and one-way implication |
| C · commitment | Retain the original goal | Same term as A, independent property |
| D · persistence | Return strictly before hour 24 | One boundary change |
| E · follow-through | Resume within one day after the setback, including the boundary | Different words for A under the same conditions |
| F · resumption | Return by hour 24 after notification | A different clock, sometimes unknown |

Preserve an immutable source span for every local rule. Add a revision overriding a deadline for one cohort only. Add a second source that copies the obsolete rule. Record the copying relationship so repetition cannot count as independent evidence.

**Witness episodes**

- Exactly 24 hours after the setback, A accepts and D rejects. E must agree with A.
- At hour 48 with the original goal retained, A rejects, B accepts and C accepts. If notification time is missing, F remains unresolved unless other evidence decides it.
- A return at hour 30 after a setback with notification at hour 10 fails A and satisfies F. Changing the goal alone must change C without changing the return measures.
- A cohort-specific amendment changes only the affected cohort. A copied earlier definition cannot undo it.

Use explicit three-valued predicates for yes, no and unknown. Enumerate time points before, on and after each threshold, both goal states, both cohorts and missing follow-up. Exclude impossible timelines. Keep generated answers and scoring code independent of the compressor.

## 2 · Build the representation offline

First provide the encoder with correct structured extractions. This isolates what the encoding loses. Later replace these inputs with Savant's extractions.

| Component | Operation | Failure to test |
|---|---|---|
| Overlapping Perspectives | Group the same source spans by local terminology, measured event, clock, cohort and revision history. Preserve stable IDs across views. | A and C merge by name, or A and E stay disconnected. |
| Differential Context Compression | Store a shared return rule once. B adds a deadline override, D changes the boundary and E points to A's normalized rule. Keep C separate. F needs its own time origin. | An exception vanishes or a shared definition is inherited outside its scope. |
| Geometry | Serialize the same facts as adjacent translations, a shared reference and several local references. Keep the references and links explicit. | A short route skips a necessary condition, or a long route compounds a decoding error. |
| Minimum semantic anchoring | Enumerate plausible meanings consistent with the retained record. Select original definitions or evidence spans that separate pairs requiring different answers. | A consistent renaming or scope reversal leaves the wrong interpretation intact. |
| Counterexample retrieval | For a proposed merge, search for a conflicting boundary, population, definition or revision. Record the witness or keep the relation unresolved. | A failed search is treated as proof of equivalence. |
| Higher-order structure | Include the [two archives](HIGHER-ORDER.md) with matching pairwise counts and opposite outcomes. Preserve a joint condition or stable row links. | The representation retains every marginal and loses the joint inference. |

A shared reference organizes comparisons. An anchor grounds an ambiguity in original evidence. A convenient central reference can be a poor anchor.

### Compression contract

The artifact contains shared rules, local identifiers, typed links with direction and scope, residuals, anchors, unresolved cases and provenance. The reader receives only the frozen artifact and the question in the closed test. Source IDs support auditing. Following an ID to recover original text belongs to the separate expanded test.

For the finite case, construct all meaning assignments consistent with a candidate representation. For every pair requiring different allowed answers, list the candidate anchors that distinguish them. Find the cheapest set covering all such pairs by exhaustive search. Compare equal-cost anchors first, then use measured serialized length as cost. Count selected values, references, routing instructions and metadata. Report failure if no candidate can resolve a conflict. For prose, call the result a minimum only over the stated candidates and enumerated alternatives.

Keep admissible question **types** public. Hide concrete test episodes, answers and the identity of the changed rule. Derive candidate anchors from source ambiguity and development probes only. Never optimize a representation against held-out answers.

## 3 · Run the smallest decisive comparison

Use the same extracted facts, source references and deterministic reader. First compare each artifact at its natural size. Then repeat at fixed byte budgets chosen on development data. Record UTF-8 bytes for local tests and actual model tokens for model runs. Supply identical shared decoder conventions and disclose any per-corpus dictionary. An omitted or unanswerable required field counts as a miss unless the correct answer is unknown.

| Run | Change | What it tells us |
|---|---|---|
| Reference | Full local rules without sharing | Establish correct answers and raw size. |
| Baseline | Share exact duplicates only | Measure how far the current method gets. |
| Differential | Add scoped defaults and differences | Is there a size gain after paying for links and exceptions? |
| Geometry | Reorganize the same information as a chain, shared reference or local groups | Does organization affect decoding when information content is fixed? |
| Anchoring | Remove one distinguishing span, then restore a minimal set. Compare against identical-cost random and central selections. | Does the evidence resolve the specific ambiguity predicted by the solver? |
| Retrieval | Freeze first, then allow an equal expansion budget | Which errors can outside evidence repair? |

With correct inputs and an exact symbolic reader, equivalent layouts should agree. Treat any discrepancy as a representation or implementation defect. A difference in ease of reading requires a bounded reader. With gold inputs, grouping by perspective may have no effect. Use automatically proposed correspondences for the perspective comparison in the next phase.

**Ready for Savant when** the full-rule reader is correct on the finite cases, an intentionally wrong merge fails a known witness, the anchor removal produces the predicted ambiguity, and every size and score can be recomputed offline. A tie or loss against exact deduplication is a valid result. If references cost more than they save, examine the break-even point as genuinely related studies accumulate.

## 4 · Give Savant a specific job

Run one role at a time. Use the same model version, requests logged by hash, and identical downstream scoring. Keep the other side of the pipeline fixed.

Use Savant for bulk reading, straightforward extraction and comparison, including the first pass through a large corpus. Use the deterministic program to verify source spans, apply the encoding rules and score the resulting answers. A follow-up extraction pass should keep its own request and source provenance.

1. **Reader.** Supply verified, semantically equivalent compressed layouts. Ask the same unseen questions. Compare direct answers and explicit stepwise translation. This tests whether the [geometry finding](GEOMETRY.md) transfers from binary differences to prose.
2. **Compressor.** Give Savant source prose before questions. Require source-backed shared definitions, scoped exceptions, alternative interpretations and candidate anchors. Validate spans locally. Use the fixed program to reconstruct and score the resulting rules. This tests discovery independently of reader errors.
3. **Window experiment.** Only after both roles are measurable, compare narrow and wide Savant compression on the same archive with a fixed reader. Use the [paired protocol](PROTOCOL.md) for source order versus overlapping perspectives, independent versus shared representations, and a short-window registry with retrieval. Give controls the same opportunity to reread and challenge claims.

Record paired decisions, exact source support, false equivalences, exceptional cases preserved, justified unknowns, compressed length, raw evidence expansion, latency, failures and measured usage. Report wins, ties and regressions by family. A wider window earns credit only when its effect survives the matched comparison. A gain that appears only with expansion belongs to retrieval.

## 5 · Decide what to scale

- **Good representations, weak extraction.** Improve evidence discovery, scope handling and independent anchors before adding documents.
- **Good extraction, weak reading.** Shorten translation paths or add a stepwise reader. Test at the same final budget.
- **Smaller artifact, missing exceptions.** Restore the distinguishing evidence and recalculate size. Do not trade away rare cases silently.
- **Strong short-window tie.** Report the tie and test delayed relevance across genuine cross-document dependencies. Avoid padding the archive.
- **Credible gain.** Freeze fresh cases, proceed to independently reviewed psychology sources and then the [scale roadmap](ROADMAP.md).

The smallest useful competition demonstration would show a real Savant compression decision, the competing interpretation, a decisive source passage, the answer before and after restoring it, and an honest matched baseline. The scientific question stays useful even if the contest window closes first.
