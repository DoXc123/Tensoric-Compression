# How much evidence survives compression?

**Decision for the competition.** Use this experiment as a control. A site-aware lookup rebuilt all 1,120 study decisions from 3,014,102 local tokens. It selected 118,508 tokens of evidence. Including the builder instructions brings that to **118,707 tokens**, within the 128K budget locally. The entire register can therefore be derived without a long-context model on this synthetic task. The [competition rubric](https://subq.ai/contextmax) asks what a small context with retrieval would miss.

[Offline measurements](distortion-preflight.json) · [Generator and scoring](protocol_audit.py) · [Comparison runner](distortion.py)

## What the smaller system can do

Imagine two trials that both require a morning visit. The first site calls its morning shift cedar. At the second site a cedar visit began at 14:15, so the morning shift must be maple. Matching the wrong shift can turn a pilot exception into an apparent agreement with the regular rule.

The 92,960 source records include a study registration, a routing record, a calibration observation and 80 candidate pilot reports per study. Six binary criteria define 64 populations. Sixteen populations per site have two conflicting reports. The site labels change independently. Conflicting deadlines require an unknown answer and both citations. Source IDs have no embedded meaning.

| Method before imposing the storage budget | Exact studies | Changed deadlines recovered | Conflicts recognized with evidence |
|---|---:|---:|---:|
| Follow routing IDs, rank by word overlap | 20 / 1,120 | 10 / 696 | 10 / 284 |
| Also translate common terminology | 553 / 1,120 | 312 / 696 | 175 / 284 |
| Also interpret each site's calibration | 1,120 / 1,120 | 696 / 696 | 284 / 284 |

All methods index the entire source. The calibrated control knows the synthetic vocabulary and how to interpret the time in the observation. It uses no test answers. Each study can be solved independently from at most **2,719** local source tokens, even if the system reads every candidate for that site. The selected evidence alone takes at most 137 tokens per study. That excludes the work of indexing and ranking. An experiment against the word-overlap method alone would overstate the case for long context.

## The measured rate–distortion curve

The table uses the calibrated control to isolate packing loss. The plain layout writes both deadlines. The Tensoric layout shares an identical deadline by omitting the pilot edit. A conflicting deadline remains an explicit null. Both formats pay for their header, study ID, routing ID, calibration ID and all supporting report IDs. A fixed ascending order of randomized study IDs admits only whole evidence chains. This tests one specific sharing rule.

![Closed register retention by budget](distortion.svg)

| Register cap | Full pairs of deadlines and citations, plain | Full pairs, Tensoric | Tensoric retained | Tensoric distortion |
|---:|---:|---:|---:|---:|
| 2,000 | 109 | 110 | 9.8% | 90.2% |
| 4,000 | 223 | 226 | 20.2% | 79.8% |
| 8,000 | 452 | 458 | 40.9% | 59.1% |
| 16,000 | 909 | 922 | 82.3% | 17.7% |
| 32,000 | 1,120 | 1,120 | 100% | 0% |

At 16K, sharing buys 13 additional complete studies. The Tensoric register retains 567 of 696 changes and 246 of 284 conflicts. Complete coverage costs **19,376 tokens** for Tensoric and **19,655** for plain. Most of the reduction comes from selecting evidence for a specific task. Neither register can reconstruct the original prose or answer arbitrary future questions.

For a fixed compressor and reader, let $B$ be the final token budget and $W$ the input cap at construction. Score one unit per registered study. A pass requires the regular and pilot thresholds, all supporting IDs, the outcome at a distinguishing time and a regular boundary control. Count absent chains and failed jobs as misses.

$$
\widehat D(B,W) = 1 - \frac{\text{complete studies recovered}}{\text{studies scheduled}}.
$$

This is an empirical loss for a specified task. The table varies $B$ with deterministic extraction. No Savant request was sent. It cannot estimate a width effect or an optimal rate–distortion function. Reopening the missing studies with calibrated lookup recovers full coverage for that method at an additional measured read cost. The JSON reports these costs separately. Reopening only applies to omissions, so a wrong stored claim can survive expansion.

## How to test width

The runner plans the same Savant 1.4 model, identical ordered source records and the same aggregate generation allowance of 98,304 tokens per arm. A public index regroups each site's evidence before either arm reads it. The wide arm receives one 3,014,301-token user prompt under a 3.2M input cap. The narrow arm receives 28 packets under 128K with a persistent merged evidence register. The relay checks whole requests including the system message. Local counts do not guarantee provider acceptance. The [Savant 1.4 specification](https://docs.subq.ai/using-the-api/models/) lists a 4M context window.

Savant selects the relevant sources before any probe appears. The same deterministic code resolves the deadlines, packs all five budgets and freezes the artifacts. The reader receives only a decoded register in the closed pass. The follow-up times are hidden, while the domain, criteria and requested evidence type are public. The program saves per-study passes, malformed response failures, local counts and provider receipts separately. A study-level difference between model arms would measure source selection under these conditions. The calibrated control still supplies an independent upper bound on this fixture.

### Reproduce offline

Use Python 3.12 and tiktoken 0.14.0 with the o200k_base cache. The wrapper uses the existing local installation when available. Run from the repository root.

```sh
sh competition/distortion.sh > /tmp/protocol-audit.json
cmp competition/distortion-preflight.json /tmp/protocol-audit.json
python3.12 -B -m competition.distortion_plot | cmp competition/distortion.svg -
python3.12 -B -m unittest discover -s tests -p test_protocol_audit.py
```

The optional model comparison is separate from the current queue. The runner accepts `--studies 96` for a smaller development plan. Explicit `--live` takes a new directory under `runs/` and sends metered requests. `--replay` verifies an existing run without sending requests. Use the same study count for replay. The offline result gives no reason to spend model calls trying to establish necessity on these templates.

## What would make a stronger demonstration?

Test a specific scientific question across independently written studies. For example, identify which apparently equivalent persistence measures disagree for a participant who returned after a setback but stopped pursuing the original goal. Include changes in measurement clocks, population, follow-up, instrument editions and conflicting interpretations. Have independent reviewers establish the supporting passages and distinguishing cases.

1. Give the builders the corpus before revealing the test episodes. Ask them to discover comparable definitions and exceptions without a supplied routing table or vocabulary. Give both arms the same source access and aggregate output allowance.
2. Let the 128K system build a persistent index, follow references, group likely matches and search again after questions arrive. Include a separate control supplied with the correct passages. Report actual processing, retrieval and generation costs.
3. At each budget compare paired complete-study passes, errors that falsely equate different definitions and cases where the evidence is insufficient. Report the two directions of disagreement and uncertainty across independent families. Keep failed responses separate from semantic errors.
4. For the demo, show an unseen case the wide builder preserved and the strongest smaller system lost. Show the decisive source passages and whether retrieval repairs the miss. If the smaller system ties, report the tie and any measured efficiency difference.
