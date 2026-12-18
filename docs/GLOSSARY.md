# Glossary · Tensoric Compression
<!-- cap ~120 lines. Claude appends `(proposed)` terms; only the owner removes the marker. -->

**Tensoric Compression** (proposed) · Base + deltas: an LLM writes a shared conceptual base, and each
source is stored as what it needs beyond that base. Together the two make up the compression.
*Not:* a prompt asking a model to "find shared meaning" in a free-prose summary. *See:* decision 0001.

**Base** (proposed) · The redundant information: shared structure written once, synthesized by an LLM
from many sources.
*Not:* one existing source picked as the parent. In the v0.2 codec that is the medoid baseline.

**Delta / residual** (proposed) · The unique information: what one source needs beyond the base, such as
overrides, exceptions, scope limits and contradictions.
*Not:* a lossy summary of the source.

**Synergistic information** (proposed) · Information that exists only jointly, such as the XOR or joint
outcome tables in `relational.py` and v0.2. It is kept as a dependency structure.
*Not:* something recoverable from per-variable totals or pairwise counts.

**Redundant / unique / synergistic** (proposed) · The three kinds of information in the vision. In the
literature this is Partial Information Decomposition (Williams & Beer, 2010).

**Overlapping perspectives** (proposed) · Viewing the same episode or concept through several frames
(term, observation, time window, source) to find which dimensions are shared.
*Not:* keyword matching. The same word can name different constructs.

**Conceptual transport** (proposed) · A partial map between two frameworks on their shared domain. It
is checked by cycles (A→B→C against A→C). *See:* `docs/FOUNDATIONS.md` §3. *Code:* none yet.

**Relational preservation** (proposed) · The quality criterion: the compressed form still supports
the inferences the original does.

**Jingle–jangle** (proposed) · Jingle: the same label for different constructs. Jangle: different
labels for the same construct.

**Witness / counterexample search** (proposed) · Before accepting an equivalence, search for an
episode that would separate the two meanings. An empty search proves nothing.

**Width** (proposed) · How much original material a builder sees in one request. In the harness,
W is a joint read, and X and Y are two-request cuts of the same papers.
*Not:* the size of the final account.

**Account** (proposed) · The frozen compressed text a fresh reader answers from.

**Savant** (proposed) · SubQ Savant 1.4, the hosted model the experiments use for building and reading.

**Structured codec / v0.2** (proposed) · `compressor.py`: rules stored as literals or as
parent + field patch, with a deterministic reader. Input structure is supplied, not discovered.
