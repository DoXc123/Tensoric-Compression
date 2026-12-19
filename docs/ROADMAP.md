# Roadmap · Tensoric Compression
<!-- cap 200 lines. The single home of build status: a milestone ships (/ship) → tick it.
Organised by the pipeline in docs/VISION.md. Earlier roadmap: archive/2026-12/ROADMAP-2026-12-18.md -->

## Done (structured foundations)
- [x] **F1 Stage 0 codec** · reference + XOR-residual columns, entropy counterexamples (`tensoric.py`, README)
- [x] **F2 v0.2 differential codec** · rules as literal or parent + patch, closed reader, 1,635/1,635 (`docs/V0.2.md`)
- [x] **F3 Synergy in miniature** · joint tables and pairwise XOR codes keep what totals lose (`docs/RELATIONAL-MODELS.md`, `docs/HIGHER-ORDER.md`)
- [x] **F4 Structured scale** · 8M → 3.1M tokens with exact reconstruction on aligned synthetic records, read live in one request, 5/6 ([scale experiment](../competition/CONTEXT-SWEEP.md#read-live))
- [x] **F5 Scoped retrieval** · 1,584/1,584 on the held-out authored archive (`retrieval_archive.py`)
- [x] **F6 Width harness v3** · completed. Null and underpowered (KI-001, KI-002). Paused.

## Back on course: base + deltas (decision 0001)
The [plan](PLAN.md) gives the reasoning and the order of the phases.
See the [technical architecture](ARCHITECTURE.md) and [proposed wire contract](V0.3.md).
The [implementation and exception audit](LOSS-AUDIT.md) covers the first M1/M2 engines,
the planted corpus and the partial M4 replay. Automatic discovery and model bits remain open.

- [ ] **M1 Synthesized base in the codec** · add a v0.3 encoder and closed decoder alongside v0.2.
      Accept a written base that matches no single source. Preserve each local meaning and choose
      storage routes by full cost, with aliases, source parents and literals still available.
- [ ] **M2 Description-length meter** · account for the entire message in bytes first, then tokens and bits via
      token probabilities from an open-weight model on the RTX desktop. Report alongside reader accuracy.
- [ ] **M3 Planted-concept corpus** · a synthetic prose corpus with known shared concepts and
      jingle–jangle pairs planted at controlled distances, plus held-out questions split into
      cross-document and single-document.
- [ ] **M4 End-to-end thin slice** · all stages at small scale: extract typed claims → sparse tensor →
      aligned concepts (counterexample check) → base + deltas + joint relations → reconstruction and
      cycle checks → reader. Report the share of content in base, deltas and synergy.
- [ ] **M5 Width as base quality** · build the base from a wide view and from split views, with 20+ repeats.
      Prediction: wider gives a smaller total description length and a larger redundant share, with no
      more false merges.
- [ ] **M6 Tensor factorization baseline** · a non-LLM decomposition of the extracted tensor proposes the base.
      The LLM-written base must beat it.

- [ ] **M7 Codebase trial** · engine v0.5 at 200K, 1M and full windows on 2.4M tokens of real code with planted changes, proposals checked by
      execution. Two live runs completed, both with the full arm's findings lost (KI-007). Repaired, the engine beats BM25 but not name lookup. The context-size question is open and
      needs six repeats. See [CODEBASE](CODEBASE.md#results).
- [ ] **M8 Discovery-driven retrieval** · [v0.6 offline results](V0.6.md) and [live reader pilot](COMBINED.md).
      No gain over expanded BM25 in the pilot. Repeat across disjoint target families with matched
      writer output, synthesis passes and execution budgets.

- [ ] **M9 Join the two halves** · the model finds the shared structure in a real collection larger than its window, and code
      stores the exact values. F4 supplied the structure, and M7 found it at 2.6M tokens. Compare with search, summaries and exact
      storage at matched cost.

## Later
- [ ] **L1 Conceptual transport and cycles** · partial maps between frameworks, cycle tests with the three
      controls in FOUNDATIONS §3. Candidate formalism: sheaves (gluing local spaces across overlaps).
- [ ] **L2 Beyond one window (30M+)** · group likely-related chunks so they share a window, then merge
      per-window bases and check that they agree.
- [ ] **L3 Real history** · the 200K versus 2M project-history study (`competition/REPOSITORY-COMPRESSION.md`),
      run on base + deltas.
- [ ] **L4 Applications** · Divergence-Eye and the research dictionary (`HYPOTHESIS.md`), kept as separate claims.
