# Research anchors

The combination is a proposal. These precedents identify what to borrow, what to compare against and which claims require new evidence. A systematic novelty review remains open.

See the [December literature check](SAVANT-FINDINGS.md#what-prior-work-already-establishes) for the direct Savant comparison, question-blind compression benchmarks and LLM-assisted data harmonization.

| Research | Relevance to Tensoric Compression |
|---|---|
| [Jingle and jangle fallacies in psychological measurement](https://pmc.ncbi.nlm.nih.gov/articles/PMC12089215/) | Separate shared names, operational definitions and observed relationships. |
| [Credé, Tynan and Harms on grit](https://pubmed.ncbi.nlm.nih.gov/27845531/) | Candidate real case. Compare perseverance and consistency of interest separately. Correlation with conscientiousness cannot establish identity. |
| [Incommensurability of scientific theories](https://plato.stanford.edu/entries/incommensurability/) | Preserve the possibility that no shared formulation captures both theories' commitments. |
| [MIT information theory notes](https://ocw.mit.edu/courses/6-441-information-theory-spring-2016/pages/lecture-notes/) and [The Information Bottleneck Method](https://arxiv.org/abs/physics/0004057) | Choose random variables, define relevant information and state the distortion criterion. The operational token budget is a separate measurement. |
| [RAPTOR](https://arxiv.org/html/2401.18059v1) and [GraphRAG](https://arxiv.org/abs/2404.16130) | Overlapping semantic clusters and summaries of connected entities are existing ways to reorganize a corpus. Compare deliberate measurement-based views against them. |
| [CoCoSum](https://aclanthology.org/2022.findings-acl.261/) and [DBCC](https://arxiv.org/abs/2606.28601) | Shared summaries and factored representations have precedents in review synthesis and database schemas. Test them on prose with local definitions and exceptions. |
| [VersionRAG](https://arxiv.org/html/2510.08109v2) | A change index is a strong baseline when a version lineage is available. |
| [RECOMP](https://arxiv.org/abs/2310.04408) and [LongSumEval](https://arxiv.org/abs/2604.25130) | Separate question-aware compression from question-blind preprocessing. Use feedback to diagnose omissions while keeping evaluation questions hidden. |
| [Tensor robust PCA](https://arxiv.org/abs/1708.04181) | Low-rank plus sparse decomposition motivates a later numerical experiment. Preserve and inspect exceptional entries. |
| [Vector diffusion maps](https://arxiv.org/abs/1102.0075) and [Knowledge Sheaves](https://proceedings.mlr.press/v206/gebhart23a.html) | Compare invertible coordinate changes with agreement on restricted domains. The binary experiment only uses the latter intuition. |

The decisive comparison is a controlled change in the amount of evidence visible during compression, with the same held-out questions, final representation budget and source archive. Report what remains recoverable before asking retrieval to help.
