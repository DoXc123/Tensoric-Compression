---
owner-approved:
---
# Vision · Tensoric Compression

<!-- DRAFT, assembled on 2026-12-18 from the owner's own design notes (pasted in session) and
HYPOTHESIS.md. Owner only: edit, then set owner-approved to the date. Nothing here is new content. -->

## The goal
Show that a model which can see more at once finds more of the meaning that connects a very large collection, and that
this deeper understanding makes better compression possible. The more a model understands, the less has to be written down.

## In one sentence
LLMs discover the conceptual connections across very long contexts, and Tensoric Compression turns them
into a compact form: a shared base written once, local differences, exceptions and uncertainty. This
should conserve more information and context than other methods, with the gain growing as the
context window grows.

## For whom
Compression of really large databases and text collections (30M+ tokens), where readers later ask
questions nobody knew in advance.

## The pipeline (owner's original architecture)
1. **Large-context Savant** extracts local knowledge spaces from the raw collection.
2. **Tensor representation:** concepts × theories × time × evidence × relationships.
3. **Overlapping perspectives** discover the dimensions that sources share.
4. **Conceptual transport** learns partial transformations between frameworks.
5. **Differential compression:** shared structure + local differences + exceptions + uncertainty.
6. **Consistency tests:** reconstruction and cycles.
7. **Compressed global context**, then **contextualized retrieval**.

## The pillars (inviolable)
1. **Three kinds of information.** Redundant information is encoded once (the base). Unique
   information is encoded as residuals (the deltas). Synergistic information keeps its dependency
   structure. This forbids averaging joint relationships away into marginals.
2. **Relational preservation is the quality criterion.** The compressed form must keep the inferences
   the original supports. This forbids judging by size or summary fluency alone.
3. **The LLM discovers the structure.** Supplying the intended relationships removes the capability
   under test. This forbids hand-labelled structure in the experiments that make the claim.
4. **Evidence stays checkable.** Every shared claim and exception keeps its source.

## Mathematical foundations
Shannon information theory (redundancy and conditional information), rate–distortion theory
(acceptable loss), tensor decomposition (shared multidimensional structure) and parallel transport
(maps between conceptual frameworks). The owner's list names five foundations. The fifth is open.

## Non-goals
- Beating lossless compressors (zstd and similar) at byte-exact storage of raw text.
- A better prose summary that has no base-plus-delta structure.

## What success looks like (observable)
On held-out questions, base + deltas from a wide-context builder preserves more answer-changing
distinctions per token than the same pipeline with narrower windows, conventional summaries and
strong retrieval at matched cost. Report false merges, cost and uncertainty with it.

## Current horizon
Show both links of that chain on one real collection: a larger context finds more semantic and conceptual connections,
and those connections make the compressed form smaller or more faithful. It comes next because each half has only been
tried alone so far: exact compression at 8M synthetic tokens, and model-found structure on a 2.6M-token codebase.
