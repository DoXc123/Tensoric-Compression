# Where a protected exception can disappear

**18 December 2026 · exploratory snapshot.** Four completed seeds (1, 3, 4, 5), 85 questions
per seed, three protected local pilot deadlines per seed. The live thin slice and the
offline v0.3 engines use different representations. Live scores remain frozen. An exception
is scored individually even if another answer about the same source is correct.

## Evidence from the overnight run

| Live arm | Protected correct | First missing in extraction | Wrong despite value in artifact |
|---|---:|---:|---:|
| T2 | 11/12 | 0 | 1 |
| T8 | 11/12 | 1 | 0 |
| T40 | 9/12 | 3 | 0 |
| X1 | 12/12 | 0 | 0 |
| NB | 8/12 | 3 | 1 |

T40 and NB share an extraction. T2 and X1 share another. Seven failed arm answers
therefore trace to **four missing pilot values across two extraction runs**. No protected
value in these five arms first vanished at quote checking or compilation. The other
three arms have no claim trace. SUM retained 9/12 answers, BM25 12/12 and RAW 0/12.

- Seed 4, T40 and NB, q007, q031, q055. Savant returned a valid JSON object containing
  two joint rules and **zero** of 45 expected deadline claims. The 506-character T40
  artifact also set the size target for the baselines. This affected both accuracy
  and comparisons at that budget. T8 missed R4882's 48-hour pilot value on q055.
- Seed 3, T2, q055. R2673 claim c9 retained the 72-hour pilot deadline for “return”.
  The reader emitted an explanation of a formatting error in the value field.
- Seed 5, NB, q007. R9549 claim c35 retained 24 hours. The reader put a batch of
  answers into a single answer field. A correct number embedded in that text still fails.
- X1 preserved 12/12 answers, but 144 extracted definitions differ textually after
  base expansion. This counts changed wording, including possible valid paraphrases.
  It cannot certify or refute equivalence. The other counts are T2 37, T8 64 and T40 68.

## What to check at each boundary

| Boundary | Risk in the running engines | Check or remaining work |
|---|---|---|
| Source → extraction | A valid array can omit whole reports. A single value can be normalized to the wrong unit or cohort. | Record actual source and window coverage, including windows with zero claims. Flag unexplained gaps for evidence review. Never use held-out questions or truth to select retries. |
| Extraction → evidence | `verify_claims` checks that the quote occurs. A quote can refer to the wrong clause or the wrong local term. | The audit separates a missing quote from a missing extraction. v0.3 verifies digest, byte bounds and UTF-8 boundaries. Entailment and attribution still need source review. |
| Index → alignment | A single value per coordinate overwrites contradictions. A term match can collapse different clocks and events. | `claim_index.py` retains sets of IDs and separate local terms, predicates, frames, evidence and scopes. A shared view grants no translation. Joint coordinates, domain masks and transport proofs remain open. |
| Synthesis → storage | `compile_artifact` repairs hours and cohort only. Bound claims can inherit a different definition. Copies and unknown values can inflate apparent support. | v0.3 compares the entire expanded target and prices all required evidence. Semantic support requires complete known bodies from two roots. A structured mosaic has no authority over a local answer. |
| Retention → verification | Dropping a source can leave a stale vote, dangling edit or unsupported amendment. | Recompute structured masks and IDs for retained studies. Compare pilot proofs as well as values. Return infeasible if the fixed records exceed the cap. No automatic semantic retention policy yet. |
| Artifact → answer | A reader can ignore a correct exception or return malformed text. A free-text answer can conflate missing, unknown, conflict and out of scope. | The closed reader resolves the requested cell first. For future live runs validate one answer per typed field and report model and deterministic reads separately. |
| Evaluation | Only three local pilot questions per seed carry the protected flag. Cross-document implications, confusions and contradictions can still fail. | Keep individual failure records and add independent probes for exception consequences, unknowns, conflict, lineage and joint dependencies before claiming full protection. |

## Offline reproduction

From the repository root, with local cached calls available, run

```sh
python3.12 -B slice_audit.py runs/thin-slice/night
python3.12 -B slice_replay.py runs/thin-slice/night
```

The audit emits `exceptions.md` and `exceptions.json` with per-claim changes and per-question
outcomes. The replay writes `unary-replay.json`. It freezes all quote-verified deadlines,
protects **every** pilot claim before scoring and asks the closed reader about the original
source, local term and pilot cohort. It uses no synthesized base or joint factors. At width
2 it recovered 12/12, at width 8 it recovered 11/12, and at width 40 it recovered 9/9 on
three seeds and rejected one empty extraction. Counting the rejected seed as uncovered
gives 9/12. The two reader mistakes disappeared on these lookups. The four extraction gaps
remain. These are replay diagnostics on the same saved data, with no matched-cost claim.

## Scope of the first implementation

- [meter.py](../meter.py) partitions canonical bytes and charges one KT stream with
  an end marker. A named local token counter can be supplied. Model bits are unavailable.
- [base_codec.py](../base_codec.py) supports the absolute structured envelope. It enumerates
  up to twelve distinct supported proposals, tries literals, earlier sources and flat
  templates, then verifies each full decode. A forced set exercises decoder behavior.
  The six-study example costs 467 bytes without a base and 522 with the forced A template.
  Both retain 1,635/1,635 answers. The separate eight-field rules-only control measured
  7,082 bytes with ten mosaic templates versus 7,971 without them.
- [semantic_codec.py](../semantic_codec.py) handles the finite prose example, typed scopes,
  local replacements, proofs, conflict and unknown records. It rejects mixed envelopes,
  compact prose IDs and unsupported relations. The follow-up adds typed deadline maps and finite factors. It expects frozen literal records, with any necessary
  conflict links supplied. It cannot certify that an extractor found all protected facts.
  The schema-specific deadline evaluator is limited to the public predicate in the example.
- [Follow-up controls](CAPACITY.md) add source coverage, directed maps, joint rows and cycle
  checks. The new modules leave v0.2 and the active experiment protocol unchanged.
