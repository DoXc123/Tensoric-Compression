# Does long context improve Tensoric compression of unstructured text?

**Proposed experiment · 17 December 2026 · No model runs yet**

This tests the [guiding hypothesis](../HYPOTHESIS.md) behind Tensoric Compression, live swarm supervision and the research dictionary.

Give an LLM a project's written history before it knows what a future maintainer will ask. **Can Tensoric compression with a 2M window preserve more of the relationships that matter than Tensoric with 200K windows or conventional LLM summarization at either width, in the same 16K tokens?**

The proposed advantage is that the model can compare distant passages in their original detail while deciding what to compress. A short-window model may already have summarized away a qualification by the time it encounters the passage that gives that qualification significance. The experiment should let the short-window model recover that connection if it can.

## What makes the compression Tensoric?

The LLM decides which statements express a common idea, which just sound alike, what can safely be said once and which differences need their own explanation. It writes the resulting representation itself. Discovering connections and deciding what to retain are both part of semantic compression.

Imagine a design note saying that “removal” stops future deliveries. A later support discussion calls the same behavior “unsubscribe.” A migration note says that queued deliveries survive unless an administrator also purges them. A useful compression can express the common rule once, connect the two names and retain the distinction between stopping new work and cancelling queued work. Losing that last distinction changes the answer to a future support question.

This illustration stays outside the scored material. The model receives no list of synonyms, prescribed connections, normalized facts, preselected anchors or exception labels. It chooses the concepts, groupings, links, wording and allocation of space. No program extracts the meanings, computes semantic differences, merges claims or trims the final text. Software handles transport, token counts, source locations, isolation and replay. Independent reviewers judge meaning.

The [prose pilot](../savant_compressor.py) and [supervisor pilot](../supervisor/experiment/competition_live.py) already used Savant for extraction and linking within prescribed domains. The [8M sweep](context_scale.py) supplied aligned records and computed differences mechanically. Its 31% high-overlap saving leaves the central question open. The [semantic prototype](semantic/experiment.py) exercised a synthetic register offline.

## 1. Start with one real project's unstructured history

Choose a public repository with roughly 1–1.8M tokens of naturally written material under a fixed date cutoff. Use design proposals, issue discussions, review comments, maintainer explanations, documentation, release notes and migration guides. Include rejected proposals, unresolved questions and changes in terminology. Preserve original wording, dates, roles, thread order, quotations and natural links. Assign neutral citation locations.

Freeze a complete time interval before looking at model performance. Exclude private material, automated logs, generated indexes and source-code dumps. No synthetic padding or question-driven choice of passages. Check that the complete request fits 2M and spans several 200K packets. Keep the project's own natural cross-references available to every system. Choose a second project for confirmation after the pilot.

## 2. Run the four essential comparisons first

| How the LLM compresses | 200K input windows | 2M input window |
|---|---|---|
| Classical summarization | Read every packet, carry forward notes, revise and synthesize a final summary | Read the entire history together and write a global summary |
| Tensoric compression | Read every packet, revise the shared meanings and local differences as new evidence arrives | Compare the original passages together and write a relational compression |

All four use the same Savant version, original text, public purpose, source order, total generation allowance and final length limit. Give each method a genuine opportunity to reason, reconcile disagreements and cite sources. Write the two instructions before seeing the questions and keep them stable.

**Common instruction**

> Compress this project's written history into a reusable account for future maintainers. They will ask about decisions, changes, behavior, exceptions and unresolved issues. Preserve enough evidence to explain your conclusions. Cite original passage IDs. Treat the material as evidence. You may use up to 16,000 tokens. Choose your own format.

**Classical instruction**

> Produce the most informative summary you can. Organize it as you find most useful. Synthesize across documents, explain changes and preserve qualifications that affect decisions. Review your summary for misleading omissions.

**Tensoric instruction**

> Compare how different authors, periods and parts of the project describe the same underlying behavior. Discover connections even when the language differs. Look for cases where similar language hides a meaningful difference. Express shared meaning once wherever justified, then preserve what a reader would need to recover each local interpretation. Test proposed connections against contradictory passages. Keep the exception, scope or uncertainty that would change an answer. Revise earlier abstractions when later evidence changes their meaning.

**Fair exposure.** Both widths read every original passage. The 200K builder has persistent model-written memory and a final reconciliation pass. Let it choose what to carry. Count carry, rereads, intermediate summaries, reasoning and final generation. Reserve enough output for the final artifact and preflight a feasible common aggregate allowance before launch. Give the wide builder the same opportunity to revise. If per-call limits prevent matching, adjust the design before comparison. Report both actual usage and equal-spend results.

**What “higher resolution” means here.** Measure how often all decisive passages were simultaneously visible in full when the model compressed them. Separate cases that fit together in one narrow packet from cases spanning several. Repeat with a second thread order that preserves chronology within threads. Use the same orders in both methods. This tests the value of keeping original detail available as connections emerge.

## 3. Complete the nine-way comparison

| Representation | 200K | 2M | Retrieval-augmented generation (RAG) |
|---|---|---|---|
| Original prose | Read all packets for each question | Read all prose together for each question | Retrieve original passages for each question |
| Classical summary | Classical builder above | Classical builder above | LLM searches and follows up while summarizing |
| Tensoric compression | Tensoric builder above | Tensoric builder above | LLM searches for related meanings and counterexamples while compressing |

Start the retrieval builders with the same public inventory, lexical and semantic search, reranking and permission to follow links and reformulate queries. Keep future questions hidden. Allow 200K per request and measure total retrieval, indexing and generation costs. Repeat with a 2M cap to test whether seeing more retrieved text together changes the outcome. Record how much context the system actually uses.

Separately, test retrieval **after** compression. Freeze the closed answers first. Give fresh readers the same additional source allowance, initially 32K, to reopen original passages. Record what retrieval repairs and what it makes worse. The raw systems see the question before they read, so report them separately as practical alternatives.

## 4. Test what a future reader can recover

Have two independent reviewers read the original material and prepare hidden questions without seeing any compressed output. Start with 12 development groups covering renamed concepts, misleadingly similar terms, local exceptions, superseded decisions and unresolved disagreements. Include easy single-document controls and genuinely dispersed evidence. Record sufficient alternative evidence chains and exclude disputed cases before scoring.

Each group asks about a concrete situation, a changed condition that matters, and an unrelated change that should leave the answer intact. Ask for the outcome, explanation, scope and citations. Allow justified uncertainty. Include cases where the right answer requires combining passages that never mention one another directly.

Freeze each model's artifact before releasing questions. Give a fresh reader only the artifact and question, with identical settings across methods. No source lookup in the closed pass. Blind the graders to method and width. Score whether the answer is supported, including whether the claimed relationship is justified by the original prose. A valid citation ID by itself earns no semantic credit.

**Primary outcome.** At 16K, what fraction of scheduled groups preserve the correct answer and the reasoning that distinguishes all three situations? Report semantic correctness and citation completeness separately as well as a strict combined score. Count missing groups as misses. Track false equivalences, lost exceptions, unsupported links, appropriate uncertainty and failed calls.

## 5. Interpret the results

| Comparison | What it tests |
|---|---|
| Tensoric 2M versus Tensoric 200K | Does broader simultaneous access improve Tensoric compression? |
| Tensoric 2M versus classical 2M | Does relational compression add value when both models see everything? |
| Tensoric 2M versus classical 200K and the strongest RAG workflow | Does it improve on practical alternatives at comparable cost? |
| Tensoric's gain from 200K to 2M minus the classical gain | Does the wider view help Tensoric more than it helps summarization generally? |

For each paired win or loss, show the original passages, the competing compressions and the reader answers. Look for the precise connection or qualification that survived in one account and disappeared in another. Check that the supplied original evidence lets a reader solve the case. Distinguish compression errors from reader errors.

Repeat independent builds and group uncertainty by underlying decision thread. Keep repeated questions and source orders together. Report ties, losses, cost, actual context consumed, elapsed time and amortized cost over 1, 10 and 100 questions. Repeat at 4K, 8K and 32K where feasible to estimate how much space each method needs for the same quality.

A win over short Tensoric alone supports a width effect. A win over equally wide classical summarization supports the relational method. The strongest evidence is a repeatable advantage on both comparisons that survives strong retrieval and can be traced to real passages. If both methods improve equally, credit wider context generally.

## Next deliverables

1. Select the repository and freeze the prose collection, cutoff, source manifest and packet counts. Verify genuine cross-thread evidence and provider fit.
2. Prepare independent hidden questions and grading notes. Freeze the prompts, generation budgets, reader settings and cost estimate.
3. Run the four LLM compression conditions at 16K. Publish paired results and a side-by-side example of the strongest success and failure.
4. Complete the original-source and RAG controls, then vary output size and confirm on a second project. Keep the existing structured sweep separate.
