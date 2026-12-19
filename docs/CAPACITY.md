# Context capacity and meaning preservation · 18 December 2026

## Owner's correction

Compare one pass over **the same ordered source bytes** at each context capacity. Each source
appears exactly once per capacity. Fill contiguous packets by tokens, leave room for the
prompt and generation, and never overlap raw passages or reopen them during reconciliation.
Report the number of extraction calls separately from total source passes, synthesis calls
and reader calls. Multiple reads of the same raw text inside an arm violate this protocol.

The existing [thin slice](THIN-SLICE.md) is a grouping experiment. Each 40-report collection
uses 20, 5 or 1 extraction calls at widths 2, 8 or 40. Measured prompt means over seeds
1, 3, 4 and 5 were 1,328, 4,358 and 20,519 tokens per call, including repeated instructions.
Each collection averaged 102,363 bytes of synthetic prose. All would fit either a 200k or
1M context in one call. The same model kept its native limit. Do not report a capacity effect
from these data. The 60 small collections together contain 2,400 reports and 6,125,290 bytes,
including 180 reprints. They are separate tasks.

## New offline capacity control

[capacity_trial.py](../capacity_trial.py) builds fresh synthetic prose, namespaces source IDs,
removes intentional reprints and shuffles once. Two nested prefixes use local o200k_base
counts including report headers. The per-call framing reserve is 2,048 tokens. For this
preflight, 32,000 tokens for generation including reasoning are shared proportionally
across each arm. These are engineering choices, pending calibration. Given N source tokens,
capacity C, framing F and total generation G, the packet allowance is floor((C−F)N/(N+G)).
Whole reports stay intact. The sum of allocated output limits equals G. The script checks
the full packet token count and source sequence, requires 95% fill in nonfinal packets,
and compares source and deterministic extraction hashes across caps.

| Source tokens | Reports | 200k calls | 400k calls | 1M calls | 1.1M calls |
|---:|---:|---:|---:|---:|---:|
| 799,797 | 1,581 | 5 | 3 | 1 | 1 |
| 999,858 | 1,977 | 6 | 3 | 2 | 1 |

If 200k and 1M mean usable source budgets after overhead, an exactly 1M-token stream
requires five calls and one call respectively, assuming exact splits. With total context
caps the table includes overhead. Every cell covers its corpus once. The control uses a
template parser. No large-context model was called. The counts measure how the input
would be packed. Local tokens and an imposed cap do not establish native model behavior.

**Output calibration blocks interpretation.** The 999,858-token prefix has 2,147 deadline
mentions. A sample serialization with full local clauses and no joint rules costs about
201k tokens before reasoning. The 32k budget is insufficient for this representation. It
is an example, not a lower bound. Before running live, measure a compact span-reference
schema, check the per-call output limit and reasoning usage, preserve complete proof spans
and compare coverage under an equal aggregate budget. Separate raw extraction from
synthesis over saved claims. Record provider usage and actual window violations. For the
first live comparison freeze a corpus that fits the wide arm with its reserves and splits
at the smaller capacity. Include a short corpus that fits both as a null control.

## Meaning protection and current evidence

[meaning_trial.py](../meaning_trial.py) runs two separate checks.

1. In four completed live seeds, the inherited prose in ten patched claims named a
   different hour count than the local value (seven X1 and three T8). This includes
   explicit unknowns with a concrete inherited deadline. For example X1 seed 1 c16
   stores 168 hours but inherits text saying 48 hours. These are diagnostic flags,
   not ten proven wrong answers. The audit checks numeric hour phrases in a subset
   of bindings. It cannot certify arbitrary paraphrases. Exact local fallback on X1
   cost 61,695 bytes versus 48,165 for the live artifacts across those seeds. It gives
   up shared links. Source, label, scope, value and overlapping quote matched 172/185,
   177/185 and 140/185 expected mentions at widths 2, 8 and 40.
2. On all 60 generated collections the source-template control validated 180/180
   protected deadlines with explicit operational keys, 480 joint rows, 2,762 directed maps
   and 2,187 each of regular and pilot lookups. The label alone was ambiguous in five
   protected questions on seeds 19, 28, 30 (twice) and 33. Seed 30 R3795 uses “follow-up”
   for both 72 hours after a missed session and 168 after a setback. Ask for the event
   and clock or abstain. Keep the official scores unchanged. This control uses the
   known source grammar and cannot establish learned discovery or arbitrary-text fidelity.

## Offline reproduction

```sh
PYTHON=python3.12 sh verify.sh
python3.12 -B -S meaning_trial.py
PYTHONPATH=runs/overnight-libs TIKTOKEN_CACHE_DIR="$PWD/runs/overnight-token-cache" python3.12 -B capacity_trial.py
```

Local receipts live in `runs/meaning/control.json` and `runs/capacity/control.json`.
The capacity command needs the cached Python 3.12 tokenizer. No credentials are needed.
