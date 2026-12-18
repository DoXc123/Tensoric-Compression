---
id: 0001
date: 2026-12-18
status: proposed
superseded_by:
area: method
---
# Tensoric Compression means an LLM-written base plus per-source deltas

## Ruling
Tensoric Compression is the pair of an **LLM-synthesized shared base** (the redundant information) and
**per-source deltas** against it (the unique information), with joint dependency structures kept for
synergistic information. Work on the method follows the owner's pipeline in `docs/VISION.md`.

## Why
The owner stated this on 2026-12-18 as the original idea. An audit that day found the repo had
drifted from it. The codec only ever uses an existing source as the parent. The prose width
experiments compare two prompt paragraphs with no base or deltas at all (KI-005). Their null result
therefore says nothing about the method.

## Applies to / consequences
- A new experiment states which pipeline stage it tests. Prompt-only variants on free prose are not
  evidence for or against Tensoric.
- Existing-source parents (medoid), no base, and a non-LLM tensor factorization are the baselines
  for a synthesized base.
- The width claim is tested as "a wider view writes a better base", measured by total description
  length L(base) + Σ L(delta | base) and by reader accuracy on held-out questions.
