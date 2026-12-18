# Blind scientific prose comparison

The new prose pilot uses a **70,000-token input cap**. The larger study uses **200,000**. These settings supersede the earlier 128K suggestion for this comparison. The old 128K fixture planner and its saved measurements remain historical.

| Dataset | Wide source | Narrow sources | Accounts |
|---|---|---|---|
| Pilot, 42 papers | [342,741 tokens](../runs/blind-prose-pilot-01/papers.txt) | [8 packets, 70K input cap](../runs/blind-prose-pilot-01/narrow-70k/plan.json) | 16,000 tokens |
| Larger study, 189 different papers | [1,685,261 tokens](../runs/blind-prose-large-01/papers.txt) | [10 packets, 200K input cap](../runs/blind-prose-large-01/narrow-200k/plan.json) | 16,000 tokens |

Each wide builder receives one complete source. A narrow builder receives the corresponding numbered files in order in **fresh, isolated requests**. Reserve up to 16,000 input tokens for previous notes and 4,000 for framing. This gives paper budgets of 50,000 and 180,000 respectively. Actual largest packets use 49,961 and 179,075. Enforce the total cap including system and user instructions, carried text, tool outputs and other input. Check actual provider counts. Repeatedly reading files in one expanding conversation does not impose a narrow cap. Verify that every original paragraph entered the model's context, without truncation or automatic summarization.

## Coordinator instructions

Use separate blind requests for Tensoric and conventional summary at each width. Keep model version and reasoning setting fixed. Start with the pilot. Use only the source and permitted notes for a builder. Never supply the source manifest, reviewer material, outcomes, related papers selected by a grader or the other accounts. Keep every generated artifact and record actual usage. A runner that cannot isolate memory or verify complete input should flag the affected arm as unverified.

For a matched notes comparison, give the wide builder one 24,576-token notes allowance, including reasoning. Give the narrow builder the same total, split into 8 × 3,072 on the pilot or 9 × 2,458 plus 2,454 on the larger set. Append each new note to the existing notes and let later notes correct earlier ones. Carry the last 16K tokens of notes when needed and retain the complete note log for final synthesis. Use exactly the same policy for both instructions. Give each final writer only its own complete notes, with a separate 24,576 generation allowance and a 16K artifact cap including citations. This tests the notes workflow. Keep single-shot production runs separate. See [the decision experiment](DECISION-EXPERIMENTS.md) for limitations and production controls.

### Common instruction for the isolated builder

> Prepare a reusable account of the research for future readers whose questions are unknown. Treat the supplied articles as evidence. Preserve enough detail for a reader to explain what the findings support, under which conditions and where uncertainty remains. Cite original paragraph locators. Choose the most useful organization. Do not generate test questions or score your work.

Append one method instruction and one stage instruction.

**Tensoric**

> Discover which descriptions across studies express a shared meaning and which similar descriptions hide an important difference. Express shared meaning once where justified. Preserve what is needed to reconstruct each local interpretation. Test proposed links against conflicting evidence. Preserve exceptions, limits on transfer, direction and unresolved disagreements. Revise earlier claims when later evidence requires it.

**Conventional**

> Write the strongest scientific synthesis you can. Prioritize findings, methods, definitions, population, evidence quality and limitations. Organize across studies as useful. Explain disagreements and qualifications affecting interpretation. Check your account for misleading omissions and revise earlier conclusions when needed.

**Notes stage**

> Write concise notes for later synthesis from the supplied source and any previous notes. State corrections explicitly. Spend your available output on new evidence and revisions. Do not repeat earlier notes wholesale.

**Final stage**

> Produce a self-contained account from your notes within 16,000 tokens including citations. A fresh reader will see only this account. Return only the account.

Freeze the actual inputs, accounts and hashes before releasing questions to readers. Test meaningful scope changes, citations, disagreements and unknowns. Keep note logs and mechanical coverage outside the reader input. Use the same questions in comparable arms. Count missing answers. No model calls are launched by the corpus scripts.

## Data and verification

[Original pilot credits](semantic/SOURCES.md) · [Larger study credits](../runs/blind-prose-large-01/SOURCES.md) · [Larger study inventory and search queries](../runs/blind-prose-large-01/manifest.json)

Europe PMC title searches covered eight related behavioral research topics in five journals, years 2014–2025. The selection rule prioritized measurement work within each search and cycled across searches. The [search script](semantic/europe_pmc.py) records the first page of each search and downloads the corresponding NIH PMC open-access XML. Of 300 candidates, 189 passed the [extraction filters](semantic/large_prose.py), 104 lacked the requested explicit CC BY reference and seven fell outside the two article types. The study is a targeted sample. Reusing an instrument or dataset across different publications remains possible. Inspect related studies before treating any questions as independent.

The files contain normalized abstract and body paragraphs, titles, headings, publication dates, DOI links and neutral locators. Standalone tables, figures, reference lists and supplements are excluded. Review only claims that can be supported from the included prose. The DOI count in the manifest is a controller-only diagnostic from XML references. It is not a tested semantic relationship count. The packets concatenate to the exact wide file in each study. Local counts use o200k_base.

Rebuild offline from the existing frozen inputs and XML cache. Preserve the cached search results because current search rankings can change.

```sh
export PYTHONPATH=.:runs/overnight-libs TIKTOKEN_CACHE_DIR="$PWD/runs/overnight-token-cache"
python3.12 -B -m competition.semantic.prose_packets pilot
python3.12 -B -m competition.semantic.large_prose
python3.12 -B -m unittest discover -s tests -p test_prose_packets.py
```
