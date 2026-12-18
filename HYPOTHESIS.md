# Tensoric Compression · Guiding hypothesis

Research direction and submission decision · Updated 18 December 2026

> **Superseded framing.** The project direction now lives in [docs/VISION.md](docs/VISION.md) and [decision 0001](docs/decisions/0001-tensoric-is-llm-base-plus-deltas.md). This file records the width hypothesis and the submission plan as of 18 December 2026. The width question is now tested as "a wider view writes a better base".

**Primary research question.** When the same LLM compresses the same unstructured collection into the same space, does access to a larger context window let it preserve more of the relationships that determine correct answers to unseen questions?

The [context width research brief](docs/CONTEXT-WIDTH.md) defines the first comparison, the evidence needed for a funding proposal and the limits of the current results.

**When the same LLM can consider more original, unstructured material together, we expect it to identify underlying structure, disagreements and relationships more accurately than when it must work through smaller windows. Tensoric Compression aims to turn that ability into a new way to compress very large datasets.**

## What we want to demonstrate

Earlier work on spotting bugs and errors motivated this hypothesis. The next question is whether the model can use the same ability to decide what a future reader will need, before it knows the reader's questions.

A passage may seem redundant until a later discussion reveals that a similar phrase has a different meaning. A minor qualification may explain why two accounts disagree. Conversely, distant passages with different terminology may describe the same underlying process. Seeing the original detail together may let the model recognize these connections while it still has the evidence to revise its interpretation.

**In Tensoric Compression, the LLM discovers the relationships and writes the compression.** It decides what can be expressed once, which local meanings depend on that shared account, which exceptions must remain explicit and where the evidence leaves a disagreement unresolved. It preserves the sources needed to check those decisions. Supplying the model with the intended relationships would remove the capability we want to test.

For datasets larger than any one window, repeat this across overlapping parts of the corpus. Let the model compare accounts across boundaries, reopen the original passages behind ambiguous links and revise the compression. Measure what disappears at each pass, including disagreements that an apparently coherent global summary might conceal.

## How we will test it

Use the [unstructured project history experiment](competition/REPOSITORY-COMPRESSION.md). Compare Tensoric at 2M against Tensoric at 200K first. Include conventional LLM summaries at both widths to measure how much of any improvement is shared with summarization. Give each builder the same original material and final 16K budget. Include raw reading and strong retrieval workflows. Freeze each account before revealing the questions.

The primary test is whether a fresh reader can use the account to answer more unseen questions correctly, explain why the answer changes under a relevant condition and cite the evidence. Inspect paired cases for the structure, disagreement or relationship that made the difference. Credit a general benefit of width separately from any additional benefit of Tensoric compression. Report ties, losses, cost and uncertainty. The earlier [structured sweep](competition/context_scale.py) measured savings on already aligned records. An advantage on unstructured material remains to be demonstrated.

## Where we will use it

### Divergence-Eye · Live swarm supervision

Use Tensoric Compression to maintain a live account of the owner's intent, decisions, dependencies, worker commitments, tool calls, results and handoffs. Compare each new action against the relevant history across agents. Look for drift, misalignment with the goal, conflicting assumptions, wrong tool calls, errors and stale evidence.

An alert should identify the action, the governing instruction or dependency, the conflicting evidence and what would resolve the problem. Compare against Divergence-Eye's independent baseline. Measure missed errors, false alarms on legitimate actions, warning delivery before the next dependent action and independently verified repairs.

### Research dictionary · A new submission built with Divergence-Eye

Build a separate, searchable dictionary of meanings and relationships within a research field. Use Divergence-Eye to coordinate and supervise the build. Use Tensoric Compression to filter and connect the relevant research while preserving each author's definitions, qualifications and disagreements.

A researcher enters a word and chooses a field. Each entry answers four questions.

- What does this word mean in each study, and which definitions, measures and passages support each meaning?
- Which other words refer to the same or related constructs, and where do they overlap only partially?
- Under what conditions do the meanings align or diverge, such as population, instrument version, setting or time frame?
- Where do interpretations conflict or remain unresolved, and when would substituting one term for another change the conclusion?

The goal is to address the **jingle–jangle problem**. The same label can hide different constructs, and different labels can hide a shared construct. For example, a lookup for *persistence* might distinguish retaining a goal from resuming an activity after a setback. Someone who keeps the goal but never resumes separates the two meanings. This example illustrates the interface. Actual entries require evidence from the field.

Show corpus coverage and let readers follow each link to its sources. Evaluate both false mergers and missed connections against independent reviews. The [scientific discovery study](competition/SEMANTIC-DISCOVERY.md) supplies a starting point for the evidence and evaluation design.

## Submission decision

The three planned submissions are **Tensoric Compression**, **Divergence-Eye** and **the research dictionary**. The dictionary replaces **my-app** in the submission plan. Preserve my-app and its existing evidence as historical work. Keep each project's results and claims separate.
