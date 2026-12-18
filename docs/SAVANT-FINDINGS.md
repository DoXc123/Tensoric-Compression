# Savant and evidence-preserving compression

16 December 2026

## Research question

Can Savant 1.4 use a wider view of an archive during compression to preserve more source-backed distinctions than a short-window system can at the same final representation budget? The application is compiling many versions of related rules and measurements into an artifact that can answer questions written later. Savant has a documented 4M-token context window. That figure describes per-request capacity. The experiment measures what survives compression. [Savant model documentation](https://docs.subq.ai/using-the-api/models/)

Keep one copy of a shared rule and retain each source's differences, scope and evidence. A distinguishing case is an input on which two apparently similar rules give different answers. For example, a 3:1 ratio passes WCAG's minimum contrast criterion for large text and fails its enhanced criterion at the same size. Two rules can also agree at one ratio and diverge elsewhere. Source IDs remain attached to their own rules even when the rules share storage. A reader should return unknown when decisive evidence is missing. [WCAG 2.2 minimum contrast](https://www.w3.org/TR/2024/REC-WCAG22-20241212/#contrast-minimum), [enhanced contrast](https://www.w3.org/TR/2024/REC-WCAG22-20241212/#contrast-enhanced)

## What prior work already establishes

| Work | What it establishes for this project |
|---|---|
| Iluvatar Labs, December 2026 | The competing system's team reports 98.46% for its retrieval-assisted Actuator stack versus 92.31% for native Savant on a 65-item 4M RULER sample. It also reports 67/72 versus 60/72 on a 3.85M-token fiction test with both models using its retrieval client. Model and inference settings vary. This is system-level evidence against a general Savant advantage. The tasks score answers with questions available and omit our reusable rule artifact. [Benchmark report and settings](https://iluvatarlabs.com/blog/2026/12/simple-open-retrieval-beats-subq-savant/) |
| GACC-Bench, October 2026 preprint | The benchmark gives compressors a goal and budget, withholds specific questions, then uses a fixed reader. Across 2,571 questions, the authors report a substantial gap to full context even for their best compressor. This closely anticipates the evaluation design. Our candidate contribution is measuring source-backed executable distinctions and scoped exceptions under a controlled window change. [GACC-Bench](https://arxiv.org/abs/2610.21893) |
| Maelstrom and LLM-assisted consortium harmonization | Operational definitions and harmonization are established practices. An eight-project GPT-4o study reports 86.7% mean item-pair semantic mapping accuracy without human review and 95.9% with review, under its own denominator. It pairs data-dictionary mapping with independent review and identifies omitted mappings as a recurring error. [Maelstrom guidelines](https://academic.oup.com/ije/article/46/1/103/2617181), [JMIR AI validation study](https://ai.jmir.org/2026/1/e93996) |
| Ontology alignment and AgentMap | Aligning concepts by equivalence and one-way subsumption is already a research task. Our finite rule queries add concrete cases where an otherwise plausible mapping changes the answer. [AgentMap](https://arxiv.org/abs/2607.27130), [LLMs as ontology-alignment oracles](https://arxiv.org/abs/2508.08500) |
| Long context, retrieval and recursive reading | LOFT benchmarks long-context retrieval and reasoning at up to million-token scales. Controlled comparisons find task-dependent differences. Document-order retrieval is a strong baseline, and recursive workflows can process corpora beyond the underlying model's native window. [LOFT](https://arxiv.org/abs/2406.13121), [Long Context vs. RAG](https://arxiv.org/abs/2501.01880), [Stronger RAG baselines](https://aclanthology.org/2025.emnlp-main.1656/), [Recursive Language Models](https://arxiv.org/abs/2512.24601) |
| Evidence retention and diagnostic baselines | WhenLoss uses oracle evidence and stored versus retrieved memory to locate failures. A December preprint separately scores surviving evidence and final answers at similar savings. Both support tracing individual missing exceptions through the pipeline. [WhenLoss](https://arxiv.org/abs/2605.24579), [Evidence-Retention Benchmark](https://arxiv.org/abs/2612.22551) |

This targeted search found precedents for the principal components and direct evidence against general Savant superiority. It did not find an evaluation that combines a Savant width sweep, a question-blind executable rule artifact, independently checked scope changes, and a matched retrieval baseline. That combination defines the empirical question.

## Prediction and interpretation

- **Within a source or with reliable cross-references**, expect short-window retrieval to tie or win on accuracy per dollar or per second. It can select most of the relevant evidence without reading the whole archive into every request.
- **Across distant sources with different terminology and missing links**, expect the clearest potential gain from Savant's wider view. The specific prediction is higher paired distinction accuracy on these cases at equal final artifact budget, with false equivalence held at or below the short-window baseline. Distractors and excessive input can also erase a gain. Treat the size of the effect as unknown.
- **Where repeated rules are genuinely similar**, expect differential encoding to save space with a fixed set of extracted claims. Evidence can cost more than the rules. Count required evidence and any retrieval reads when evaluating the end-to-end benefit.

A wide win over both narrow Savant and a shorter-window retrieval system would support use of wider context during archive compilation. A win over narrow Savant alone would show a width effect within Savant while leaving the deployment choice open. If both systems tie after receiving the decisive passages, the bottleneck is finding or preserving those passages. If both fail with decisive passages supplied, inspect extraction or the representation. A tie or loss against retrieval directs the application toward structured retrieval and verified residuals.

Use the [paired protocol](PROTOCOL.md) for the decisive run. Compare Savant capped at 128K per request with Savant at 1M and up to 3.5M source tokens in a request. Include a shorter-window model with document-order hybrid retrieval, alias expansion and a registry shared across windows. Give each system the same archive, source-read allowance and final artifact budget, then measure actual usage, latency and cost. The primary metric requires both versions of a scope-changing case, the unchanged control and the necessary citations. Report separate results for within-window and cross-window cases. Test exact and differential encoding from the same claims and use an oracle evidence arm for diagnosis. For the retrieval system, also report its question-aware results with separately counted reads.

## Real-source pilot

The [source packet](../examples/wcag-contrast-sources.json) contains three curated paraphrases of published W3C criteria. Two editions have identical minimum text thresholds and exemptions on this slice. The enhanced criterion changes both thresholds. The data also test unknown text size and unknown measured contrast. The example uses given text categories and contrast ratios, so it covers the threshold decision only. We checked the [reference answers](../examples/wcag-contrast-reference.json) against the published criteria before attempting the model call. No second annotator has checked them. [WCAG 2.1 text contrast](https://www.w3.org/TR/2024/REC-WCAG21-20241212/#contrast-minimum), [WCAG 2.2 text contrast](https://www.w3.org/TR/2024/REC-WCAG22-20241212/#contrast-minimum), [W3C guidance on unrounded ratios](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum)

| Encoding | Offline answers with reference extraction | Artifact bytes | Artifact plus evidence bytes |
|---|---:|---:|---:|
| Full | 21/21 | 406 | 2,040 |
| Exact deduplication | 21/21 | 310 | 1,944 |
| Differential | 21/21 | 243 | 1,877 |

Differential saved 67 artifact bytes versus exact deduplication, or 21.6%. With the identical 1,634-byte evidence sidecar, the saving was 3.4%. All layouts returned both required unknowns and all five tested exemptions. Deliberately substituting the minimum rule for the enhanced rule reduced the score to 17/21, including two false equivalences. The differential artifact alone answered the illustrative 3:1 large-text question from each rule. These results validate an encoding of supplied profiles. Quote matching verifies attribution to the curated packet. The packet is hand-selected and measures neither discovery in raw documents nor a context-width effect.

The [live extraction](../runs/wcag-pilot/continuation/live-report.json) completed on 17 December in 60.8 seconds and used 2,699 tokens. All three profiles matched and all three layouts reproduced the offline scores and sizes. The utility sends only source prose and the extraction instructions. The reference stays on disk and the same deterministic reader scores the cached result. The request reserved up to 2,500 generated tokens. A completed call can be replayed offline.

```sh
python3.12 -B wcag_pilot.py --out runs/wcag-pilot/oracle
python3.12 -B wcag_pilot.py --live --timeout 180 --out runs/wcag-pilot/live
python3.12 -B wcag_pilot.py --replay --out runs/wcag-pilot/live
```

The frozen reference SHA-256 is `5a47dd31486b3d7b2073ce9252122b4d1ca9275a5f2b3b74642a547a1f4417ad`. See the [scale trial](LARGE-CONTEXT.md) for the separate synthetic comparison.
