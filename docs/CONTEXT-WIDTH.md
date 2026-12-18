# Does a larger context window improve Tensoric Compression?

Research and funding brief · 18 December 2026 · Development pilot and proposed main study

**Can a model keep more of what matters in 16,000 tokens if it can see a million tokens of original material at once?** A qualification may look incidental until a distant passage changes its meaning. We will test whether reading both originals together helps the model preserve that qualification before it knows what a future reader will ask.

## What we have already built

On an [8M-token synthetic history](../runs/overnight-evaluation-20261217/REPORT.md), sharing aligned fields reduced a high-overlap archive from 4.49M to 3.10M tokens with exact reconstruction. A model then answered five of six probes in one request. The relationships were supplied. On [108 authored records](LARGE-CONTEXT.md#extraction-across-windows), one and two extraction windows tied at 396/396 once both had enough output. A larger window has yet to show a reliable benefit for discovering relationships in unfamiliar prose.

## The first result to pursue

Use the same model revision, reasoning settings and original text at both widths. Let every builder read all sources in order. The smaller-window builder carries notes forward and can reconcile them. Give both builders equal total generation allowances including reasoning and a common final account limit including citations. Check that each can actually finish. Freeze the accounts before revealing questions. Keep the reader, its context and grading fixed.

| Study | Smaller window | Larger window | What it can tell us |
|---|---|---|---|
| [Ten-paper harness](../competition/WIDTH-HARNESS.md) | Two requests capped at 70K each, two possible cuts | One 128K request holding all 83,095 tokens using compact paragraph codes | Whether a specific distinction survives a split under a 4,096-token final account limit |
| [Main project-history study](../competition/REPOSITORY-COMPRESSION.md) | 200K requests with persistent notes | 2M request covering the same 1–1.2M-token pilot history | Whether wider access improves unseen answers from a 16K account |

**Primary measure.** Report the percentage-point difference in complete groups passed by wide and narrow Tensoric. Average the two predetermined narrow schedules within each decision thread. A group passes only when a fresh reader answers the original case, a consequential change and an unrelated control correctly, explains the scope and cites supporting passages. Count failed groups as misses. Show completion, false mergers, cost and results on jointly completed cases separately.

**Most informative example.** Show an original qualification, the distant passage that makes it decisive and both frozen accounts. Check whether moving the packet boundary restores the lost fact. If the fact survives in both accounts and only the reader fails, investigate reading. If a builder runs out of output, record a feasibility failure. Neither alone demonstrates better discovery.

**Controls.** Run conventional synthesis at both widths. A similar gain for both methods supports a general width benefit. A larger gain for Tensoric would motivate testing whether the method uses extra context more effectively. Compare against strong retrieval at matched cost before recommending deployment. Replicate with other models after measuring the effect within each model.

## What funding would make possible

The original calibration exceeded the note limit. In the first harness, all ten drafts passed, five of twelve edits fit the format and budget, and a scoring error stopped qualification. [Revision 2](../competition/WIDTH-HARNESS.md#revision-2) passed the corrected controls but stopped when the first editor exhausted its generation budget. The two new calls cost about $0.00885 at project rates. [Revision 3](../competition/WIDTH-HARNESS.md#revision-3) gives every editor 32,768 tokens for reasoning and generation combined, with a 4,096-token limit on the final account. Compare only within this revision. Both focal comparisons share a paper. This development study can demonstrate feasibility and surface failures. It cannot estimate a general effect.

The main resources needed are independent review, additional project histories and repeated model runs. Start with 12 development groups. Use their disagreements to size confirmation on fresh projects, then report paired uncertainty by project and thread. The [proposed useful gain](../competition/DECISION-EXPERIMENTS.md) is five percentage points. Freeze the decision rule before confirmation. A second model and an intermediate width can test transfer and whether gains level off.

**Deliverable.** Publish a reproducible comparison, paired examples of successes and failures, and the cost per correctly preserved decision. A credible null result would identify when a smaller window is sufficient and where to direct future compute.
