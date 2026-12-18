# Roadmap · Tensoric Compression
<!-- cap 200 lines. The single home of build status: a milestone ships (/ship) → tick it.
Organised by the pipeline in docs/VISION.md. Earlier roadmap: archive/2026-12/ROADMAP-2026-12-18.md -->

## Done (structured foundations)
- [x] **F1 Stage 0 codec** · reference + XOR-residual columns, entropy counterexamples (`tensoric.py`, README)
- [x] **F2 v0.2 differential codec** · rules as literal or parent + patch, closed reader, 1,635/1,635 (`docs/V0.2.md`)
- [x] **F3 Synergy in miniature** · joint tables and pairwise XOR codes keep what totals lose (`docs/RELATIONAL-MODELS.md`, `docs/HIGHER-ORDER.md`)
- [x] **F4 Structured scale** · 8M → 3.1M tokens with exact reconstruction on aligned synthetic records (archived status report)
- [x] **F5 Scoped retrieval** · 1,584/1,584 on the held-out authored archive (`retrieval_archive.py`)
- [x] **F6 Width harness v3** · completed. Null and underpowered (KI-001, KI-002). Paused.

## Back on course: base + deltas (decision 0001)
- [ ] **M1 Synthesized base in the codec** · extend `compressor.py` so a message can carry a base that is
      no source's rule, with every source as a delta from it. Compare no base, medoid (existing source)
      and an LLM-written base on the v0.2 fixture and a larger synthetic set.
- [ ] **M2 Description-length meter** · measure L(base) + Σ L(delta_i | base) in tokens, and in bits via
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

## Later
- [ ] **L1 Conceptual transport and cycles** · partial maps between frameworks, cycle tests with the three
      controls in FOUNDATIONS §3. Candidate formalism: sheaves (gluing local spaces across overlaps).
- [ ] **L2 Beyond one window (30M+)** · group likely-related chunks so they share a window, then merge
      per-window bases and check that they agree.
- [ ] **L3 Real history** · the 200K versus 2M project-history study (`competition/REPOSITORY-COMPRESSION.md`),
      run on base + deltas.
- [ ] **L4 Applications** · Divergence-Eye and the research dictionary (`HYPOTHESIS.md`), kept as separate claims.
