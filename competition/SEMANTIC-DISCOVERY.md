# Which findings survive a change of measurement?

**17 December 2026 · [Reader pilot](../runs/semantic-pilot-v2-20261217/REPORT.md) · [Reproduction](../runs/semantic-pilot-v2-20261217/RESUME.md) · [Development questions v2](semantic/questions.v2.json)**

## Current decision and run order

**Latest follow-up** · [Candidate review](../runs/semantic-design-20261217/REPORT.md) and [two-packet experiment](SEMANTIC-BOUNDARY.md). Prioritize the one-call feasibility check on X1 before any wider development batch. The full width plan remains conditional.

The [two model reviews](../runs/semantic-reviews-20261217/REPORT.md) exposed two separate problems. Requiring an abstract can reject a more specific result. A compound prompt can hide an unanswered inference. Keep the original questions, keys and receipts available for replay. Use the v2 key for the reader pilot. The following order supersedes the earlier 113-call launch plan and its unequal generation allowances.

1. **Check the reader first.** Compare 120K whole-paper retrieval and selected passages on G3, G5 and G6. Use six fresh isolated calls with 8,192 output tokens each. The two arms share every question, including controls. Score the two directions of conversion separately. G5 separates the profile, prediction and response scale. G6 requires an explicit transfer list and limitations for all three pairs. Keep the provisional evidence screen separate from human judgments of scope and sufficiency.
2. **Apply the stop rule.** If the whole-paper reader answers correctly wherever the supplied passages suffice, keep that baseline. Investigate citation omissions separately. Spend the next research effort on a different public relationship where search actually fails, including a supported transfer with an exception. If both readers fail, inspect the task and evidence before scaling. Keep held-out material closed.
3. **Run a width diagnostic only for an audited failure or an explicit storage study.** The [conditional packet plan](../runs/semantic-pilot-v2-20261217/next-plan.json) uses the same 42 public papers at both widths. Sorting by opaque ID puts A, B and C in packets 3, 1 and 2. Original order places all three in packet 1. This order contrast was chosen on development data. Use one wide call versus four 128K packets and one reconciliation call. Allow 24,576 total generated tokens each, including reasoning, with 420K total input per builder including carry and reconciliation. Preflight actual prompts. Pack at 16K. For the three diagnostic groups this costs six builder calls plus six closed reader calls. Only repeat with adjacent papers if the dispersed comparison differs. No builder calls are authorized by the reader pilot.
4. **Defer expansion.** Before attributing a discovery gain, compare against real automatic grouping and whole-paper search. The old regrouped packet list duplicates the ordinary list. Postpone expanded reads, codec sweeps and larger archives until there is a specific difference to explain. Group IDs here all concern grit and cannot be treated as independent families.

The sections below describe the broader study design and original examples. The [work order](SAVANT-SEMANTIC-HANDOFF.md) records the initial implementation brief.

Give a researcher a long collection of independently written papers. They want to reuse a finding in a new setting. Can Savant discover which measurements are comparable, preserve the exception that changes the conclusion and show the passages that justify its decision? The researcher supplies their specific comparison **after** the archive is compressed.

The [previous control](RATE-DISTORTION.md) selected every required record from 3.01M tokens with a 118,707-token prompt and a program that knew the vocabulary. The [competition criterion](https://subq.ai/contextmax) makes a strong short-context retrieval system the relevant comparison. Our first experiment therefore looks for a shortcut that would make a larger experiment unnecessary.

## First pilot · Three papers, six decisions

Use these as public development material. The examples below are provisional scoring expectations awaiting independent review. Keep the sources and questions out of the held-out set.

| Source and starting passage | Finding to preserve | Inference to challenge |
|---|---|---|
| A · [Schmidt et al., abstract and facet comparisons](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0228969) | In this analysis, perseverance had substantial overlap with BFI–2 Productiveness. | Treating consistency of interest as equally interchangeable, or converting individual scores between instruments. |
| B · [Bae et al., abstract and invariance analysis](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0296795) | The study examined the Korean Grit-S across gender and time in two school cohorts. | Extending that evidence to a different instrument or country without further validation. |
| C · [PE-Grit, factor structure and instrument development](https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2022.818749/full) | The physical education measure distinguishes academic and physical components, each covering interest and effort. | Substituting effort in physical practice for academic interest. |

Ask the following six questions of each frozen register. Require a decision, the narrowest justified scope and supporting passages. A claim can be supported, contradicted or unresolved by the supplied evidence.

1. Does A describe close empirical overlap between perseverance and Productiveness?
2. Does A draw the same conclusion for consistency of interest?
3. Does B examine stability of measurement across time within the sampled cohorts?
4. Does B establish that a Korean Grit-S score can be converted into a PE-Grit score from C?
5. Does C distinguish effort in physical practice from effort in coursework?
6. A student keeps training but loses interest in coursework. Which distinction in C must the register retain, and do A and B license a numerical prediction for this student?

**First deliverable.** Record each source edition, URL, section, span offsets, exact evidence, population, instrument version, scoring direction and limitations. Two reviewers independently mark the six decisions and allowed alternative passages before any model scoring. Record disagreements. An unresolved annotation dispute stays outside the primary score. A justified answer of “insufficient evidence” stays in it. The three papers test the evaluation method and supply one inspectable demo. Their size cannot establish a context advantage.

## Experiment sequence

| Experiment | Material and intervention | Decision |
|---|---|---|
| 1 · Can a cheap system solve it? | Start with A–C. Expand to six independent development families and approximately 250–350K relevant source tokens. Run title and citation links, lexical search, semantic search with reranking, and a persistent 128K registry. Give the reader the decisive passages separately. | If ordinary retrieval solves every case, keep it as a control. If even the supplied passages fail, fix the question, evidence or reader first. Advance only with audited failures that involve a missed relationship. |
| 2 · Does joint reading discover a connection? | On the same development archive, compare Savant 1.4 in one request against the same model reading every document through 128K requests. Repeat with the same evidence grouped nearby and dispersed across measured packet boundaries. | Inspect relations before packing. An advantage that disappears when evidence is adjacent suggests a discovery or integration problem. If automatic grouping also closes it, credit that smaller system. |
| 3 · Does the connection survive compression? | Freeze each builder's claims once. Pack the identical claims into plain and Tensoric registers at 2K, 4K, 8K, 16K and 32K. Test hidden questions, then permit equal evidence reopening. | Separate discovery gains from storage gains. Compare exact answers, false equivalences and the lowest tested budget reaching 90% complete groups. Mark a threshold unreached when appropriate. |
| 4 · Does the result transfer? | Freeze methods, then use 24 fresh independent families. Target approximately 1M relevant tokens first. Use a separate, larger archive approaching 3M only if it tests additional relationships or a new boundary. | Report all results, including ties and losses. A larger run is worthwhile only if both systems can finish under comparable budgets and the added sources are scientifically relevant. |

Run experiments 1–3 on development data before opening the held-out set. Capacity alone does not justify using the largest window. If independent annotation or fresh sources are unavailable in time, present a development case with its limitations. The existing [Savant queue](SAVANT-HANDOFF.md) remains separate.

### Pilot workload and stop rule

Six families with six groups each give **36 groups and 108 decisions** per system and reader condition. Start with one order, three builders and one 16K Tensoric register per builder. That yields 324 closed decisions. Batch the three decisions in a group together only if doing so cannot reveal the intended relationship. Save the original responses before any expanded pass. At 300K source tokens, a 96K source allowance per narrow packet would require at least four packets. Count reconciliation, reader calls and index preparation separately.

Do the full five-budget reader sweep on development data only if the first comparison reveals a genuine discovery or packing difference. Three builders, two codecs, five budgets and two reader conditions would produce **60 cells and 6,480 decisions** before repeats. Reuse identical decoded inputs by hash and report cache hits. Keep the 16K comparison primary even if another budget looks better. If time is short, favor a verified comparison including retrieval over extra budget points.

## Assemble a corpus where discovery matters

A family is a measurement problem with multiple independent papers. Keep related versions, translations, datasets and follow-up papers in the same split. Include scale development, applications, validation studies, corrections and competing interpretations. Preserve natural citations and headings. Supply opaque source IDs and the documents themselves. Keep reviewer judgments, family assignments, proposed aliases, relevant document pairs, questions and evidence keys out of both the compressor and search index.

Target six comparison groups per family. Include similar names with incompatible definitions, different terminology with supported overlap, directional transfer, a qualification in another document, conflicting findings under different conditions, and genuinely missing evidence. Require natural examples. Report unfilled categories instead of inventing relationships. Include both cases solvable within one packet and cases whose decisive evidence spans several.

For each group, reviewers prepare a base question, a twin changing one condition, and an unchanged control. For example, switch a claim from effort in physical training to academic interest while keeping the instrument and population fixed. Keep the question about the instrument's structure as the control. Record acceptable answers and citations, along with what evidence would change an unresolved answer. Changing the probe file must leave builder prompts and register hashes identical.

**The global test.** Ask the builder to discover the measurement families and record which claims transfer across studies, before any specific paper pair is named. Later ask for *all* justified transfers of a finding within a reviewed subcollection, with the strongest counterexample to each proposed broadening. Reviewers must first enumerate the eligible set in that subcollection. Score set precision and recall separately from the individual decisions. This checks for missing relationships that a reader could never know to request by ID.

## Matched comparisons

| System | Information and work allowed | What it measures |
|---|---|---|
| Wide Savant | One request over the complete ordered corpus under a 3.2M input cap, reserving room for instructions and output. Record actual provider usage. | Joint discovery |
| 128K Savant | Same model, prompt contract and ordered sources, read completely in packets. Persist claim IDs, aliases, open contradictions and evidence locators. Reconcile across packets. | Effect of width within the same model |
| 128K with regrouping | Build a searchable index over all papers. Combine lexical and semantic ranking, citation traversal, alias expansion and reranking. Group related passages before compression and revisit unresolved links. | Whether a practical smaller workflow removes the advantage |
| Search after questions | Start from the full corpus and the revealed question. Permit iterative search and reranking within the same answer budget. Also test a generous full 128K reader separately. | Whether a researcher could get the same answer without the register |
| Supplied evidence | Give the identical reader all adjudicated decisive passages in shuffled order. | Whether the remaining error lies in interpretation |

Use the same model for width comparisons. Add a separate native short-context model only for a deployment comparison, with its own results. Do not infer a model-size effect from changing an input cap.

**Budget proposal.** Start the development pilot with a 16K final register, a common 24,576-token aggregate builder generation allowance per system, and an 8K extra evidence allowance per group in the expanded pass. Calibrate output sufficiency on development data before freezing these settings. Keep the plain and Tensoric packers local. Charge all IDs, links, uncertainty and provenance needed by the reader. Measure external source and index storage separately. Use the same reader and answer allowance for a given test. Run the same retrieval policy on both registers, including apparently complete but questionable claims.

For the matched width comparison, count one full pass over unique sources, cap aggregate processing including repeated text, carry and reconciliation equally, and report actual usage. Separately let the strongest practical 128K system use extra reads and report its cost. Preflight packet counts, context headroom, output limits, latency and maximum spend before dispatch. Preserve timeouts, truncated answers, cap overruns and retries. No retries for accuracy.

## Scoring and interpretation

The primary result is the **difference in complete-group accuracy at 16K** between wide and 128K Savant with Tensoric packing. A group passes only when both decisions and the control are correct, every required claim has valid evidence and the scope is correct. Score missing groups as misses. Average within each family, then across families. Report raw paired wins and losses and a paired 95% bootstrap interval resampling whole families. Treat the six-family pilot as descriptive. Keep source orders and repetitions together within families.

Select the strongest practical short-context workflow on development data by complete-group accuracy, breaking ties by fewer false equivalences and then lower cost. Freeze it before evaluation. Report a second paired comparison against this workflow with its retrieval access intact. A competition claim about outperforming short-context retrieval requires the advantage to survive that comparison too.

At every budget report empirical distortion as one minus complete-group accuracy. Compare wide against narrow for each codec, then Tensoric against plain for each builder. Record relation recall before packing, retained exceptions, unsupported equivalences, justified unknowns, citation precision, latency and actual cost. Attribute losses to the first failing step by tracing evidence selection, interpretation, packing, reopening and final reading. Keep infrastructure failures visible separately.

| Observation | Supported conclusion |
|---|---|
| Wide wins before packing and after compression, while the strongest practical short system still misses audited cases | Evidence for joint discovery on this corpus. Require a positive held-out paired interval and no higher observed false-equivalence rate for a general performance claim within the benchmark. |
| Wide wins closed, but search repairs the gap | The wide register preserves more without reopening. Quantify the extra reads that close the gap. |
| Tensoric wins at both widths with identical input claims | Encoding improves retention. The evidence does not establish a need for a wide builder. |
| All systems tie, or a gap comes only from interrupted calls | Report efficiency or completion reliability separately. Avoid claiming superior semantic understanding. |
| The smaller system wins | Show the counterexample and retain that workflow for the task. |

## Competition demo and implementation order

1. **Offline first.** Build the source manifest and adjudication sheet for A–C. Verify span matching, probe isolation and the supplied-evidence reader. Audit the smaller system's best result.
2. **Smallest informative model run.** Build one development archive crossing 128K. Run the matched pair plus the regrouped baseline at 16K. Reuse those claims for the five storage budgets. Save prompts, receipts, hashes and per-group decisions for offline replay.
3. **Choose the demo transparently.** Show the aggregate table, then the first verified case by frozen ID where one system succeeds and the other fails. Show the reverse direction if present. Let the viewer inspect the deciding passage, change one condition and reopen evidence. If all tie, show the tie.
4. **Only then scale.** Freeze code, sources, splits, order seeds, budgets, repetition count, scoring, retrieval settings and retry policy. Keep the broader held-out study separate from a time-limited pilot.

Reuse the [provider verification](compare_widths.py), [compression protocol](../docs/PROTOCOL.md) and [budget accounting](distortion.py). The existing synthetic runner assumes routing IDs and a fixed glossary. A free-text relationship extractor, reader and independent evidence key are still needed for this plan.
