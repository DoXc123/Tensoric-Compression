# Does moving one packet boundary change what survives?

17 December 2026 · [Offline findings](../runs/semantic-design-20261217/REPORT.md) · [Frozen source packets](../runs/semantic-design-20261217/source-only) · [Input hashes and budgets](../runs/semantic-design-20261217/slice-plan.json)

**Update.** The [six-account pilot](../runs/recommendations-20261217/REPORT.md#next-controlled-tests) extends this proposal with conventional and joint-reading controls and a second comparison that reverses which schedule splits the evidence. Use its [runner](semantic/discovery_probe.py) and budget for the new pilot. The original eight-call proposal below remains a record of the narrower design.

The original proposal tests whether a narrow builder preserves a distinction when it has to carry evidence across one boundary. The 42-paper pilot already shows that whole-paper retrieval can find the proposed evidence. This exercise tests information loss during note writing. Its result cannot establish an advantage for a wide model or the Tensoric method.

## Controlled comparison

Group papers by public citation links, pack whole papers in the existing order of first component appearance and use packets 3 and 4 as a development slice. Start each schedule with empty memory. The two concatenations have the same bytes and paper order. X moves the Turkish adaptation to the end of the first packet. Y keeps it next to the original study in the second packet. Packet lengths change and may influence attention.

| Schedule | First packet | Second packet | L-SES papers | BAT studies |
|---|---:|---:|---|---|
| X | 48,271 | 38,495 | Split | Both in first |
| Y | 42,206 | 44,560 | Both in second | Both in first |

Use the [clinical-skills and burnout questions](semantic/boundary-cases.json) only for readers. The invariance group is a separate retrieval check outside the slice. Neither source order nor the intervention is blinded to the designer. Use neutral session identifiers and blind human grading to schedule. Keep the two question groups together in each reader call. Present only the question text, without keys, expected answers, method labels or evidence hints.

## Proposed sequence after separate authorization

1. **Check feasibility with X1.** One new isolated Savant 1.4 call on the largest packet of this comparison. Use the common, Tensoric and notes instructions in the slice plan. Cap the entire request at 70K input and 12,288 generated tokens including reasoning, with at most 1,500 visible note tokens counted locally. Estimated ceiling $0.013144. Keep the original STOP marker and use a new run directory. This is a new condition and cannot recover the seven failed notes.
2. **Stop immediately** on truncation, incomplete JSON, empty or overlength notes, unverifiable dispatch or invented locators. Require at least one valid local locator and 10% generation headroom for calibration. Save usage even on failure. Never retry for quality. If X1 passes, freeze it and reuse it. Check the same limits on Y1, Y2 and X2. The second call in each schedule sees only its packet and that schedule's complete first note. Allow citations to carried evidence. Concatenate both notes without editing. No final synthesis. Separate packet loss from later interpretation.
3. **Qualify the reader.** Use two fresh sessions with identical questions, one on the entire 86,766-token slice and one on the deduplicated proposed evidence clauses from both groups. If either cannot substantiate the focal result or handle the missing-response control, stop and inspect the key and reader. Two further readers get only the frozen X or Y notes. Each reader has 128K input and 8,192 generated tokens. Four notes and four readers cost at most **$0.12016** at project rates, counting X1 once. There is no live dispatch command for this design.
4. **Record each failure at the first missing step.** Check the raw passages, the two notes and then the closed answer. The focal comparison requires both whole-scale reliability estimates, correct form lengths, attribution and citations. Both estimates exceed .90 and only one exceeds .92. The original paper gives .931 for 12 items. The Turkish paper reports .91 and 14 items after starting with 15. Its split-half section refers to 15. Flag any unqualified conflation. The local BAT control must preserve the complete-response restriction and distinguish score conversion from cut-off development. Score each decision once. The two thresholds share the same facts and count as a single case for interpretation.

If both schedules pass, move on to a harder public case. If both lose the same fact, inspect note selection. If only one succeeds and the BAT control holds, replicate with a different case and reverse which schedule splits it. A failure on the local control makes the boundary attribution unclear. Retain all outcomes. Require a second method and matched generation before any method comparison.

The four source files are the only builder material apart from the fixed instructions and permitted carry. The supplied passages and the adjudication record are evaluator material. No held-out run, 200K expansion, or reuse of the direct wide account as a matched comparator.
