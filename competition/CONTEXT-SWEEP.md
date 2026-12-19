# Context scaling and overflow

[Automation runbook](AUTOMATION.md) · [Engineering contracts](ENGINEERING.md) · [Frozen settings for development](pilot.example.json) · [Offline measurement code](context_scale.py)

## Handoff for the two active sessions

**Engineering, E2–E4.** Implement the scale path under the existing builder and provider interfaces. Accept a numeric input cap and use measured tokens for source boundaries, carry, prompt and final register. Keep event-count and byte-count tests labelled as fixtures. Return the ordered source IDs per packet, exact prompt hash, model requested and returned, usage, overflow reason, surviving evidence chains and decoded artifact. Test an oversized event, a missing amendment, provider/model mismatch and a narrow packet that would overflow with carry. Support the two representations before final synthesis for the overflow trial. Preserve the existing A–D endpoints.

**Automation, E7.** Read `comparison.context_sweep` and `pilot.target_unique_journal_tokens` for L4. Expand every measured history across all six caps and both codecs. Use the same frozen source bytes, candidate pairs and evidence probes across widths. Record the numeric width, source digest, stage and codec in durable keys. Reuse one extraction ledger per width for the two register layouts. Include widths in budget, resume, scoring and export. Distinguish mocks, measured local preflight and provider-confirmed calls. Do not book generated tokens or scheduler retries as source material. Keep the existing L0–L3 smoke runs small.

Use this plan for new runs. Finish or replay already frozen pilots under their original manifest digest. Do not resume a saved run with the new settings. The command below exercises only the offline scale fixture. It does not activate either live worker.

## Offline result

The largest high-overlap workload fits the 3.2M budget only after Tensoric sharing. It has **37,746 services and 75,492 distinct policy vectors**. Every preview is separated from its production rule by at least 3,999,970 local tokens. All 37,746 links cross packet boundaries even at 3.2M. Plain and Tensoric both reproduce all source bytes in both overlap conditions.

| Raw tokens | Shared production fields | Plain tokens | Tensoric tokens | Complete archives fitting 3.2M after reserve |
|---:|---:|---:|---:|---|
| 4,800,224 | 43/48 | 2,696,514 | 1,858,391 | Both |
| 4,800,224 | 12/48 | 2,696,348 | 2,696,349 | Both |
| 8,000,152 | 43/48 | 4,494,573 | 3,097,972 | Tensoric |
| 8,000,152 | 12/48 | 4,494,360 | 4,494,361 | Neither |

The high-overlap 8M case saves 31.1% against the plain archive. With the 32,000-token reserve, just 70,028 tokens remain under the local ceiling. Check provider usage and actual prompt overhead before claiming single-call feasibility on Savant. The low-overlap result is a useful failure case. The largest two profiles were regenerated and each complete JSONL file was independently tokenized to check the per-record sums.

### Against standard compressors

Measured on 19 December 2026 with [compressor_baselines.py](compressor_baselines.py) on the exported 8M files. The source and archive
hashes match the saved preflight. Every compressed file was unpacked and compared. Sizes are bytes, with gzip 9, bzip2 9,
Zstandard 19 with long-distance matching, and xz 9e. The last two use a 128 MiB window, larger than the input.

| Shared fields | Form | Readable | gzip | bzip2 | zstd | xz |
|---:|---|---:|---:|---:|---:|---:|
| 43/48 | Source | 15,890,567 | 3,786,524 | 3,795,446 | 2,210,512 | 2,089,996 |
| 43/48 | Plain | 8,313,373 | 2,430,111 | 2,407,733 | 2,093,349 | 1,890,740 |
| 43/48 | Tensoric | 5,936,400 | 2,311,136 | **1,814,786** | 2,043,921 | 1,859,816 |
| 12/48 | Source | 15,885,680 | 5,100,350 | 4,157,520 | 2,958,390 | 2,864,296 |
| 12/48 | Plain | 8,309,922 | 3,154,359 | 2,640,176 | 2,856,740 | 2,618,920 |
| 12/48 | Tensoric | 8,309,925 | 3,154,363 | 2,640,109 | 2,856,684 | 2,618,696 |

With high overlap, the smallest Tensoric file is 13.2% below the smallest compressed source and 4.0% below the smallest plain file.
With low overlap it ties with plain. Plain and Tensoric both know the record schema, which the general compressors have to infer.

### Read live

On 17 December 2026 Savant 1.4 answered six questions per cell on the 8M history with 43 of 48 fields shared. One attempt each.
[Saved results](../examples/scale-8m-results.json)

| Reader gets | Requests | Right | Provider input tokens | Assumed cost | Summed time |
|---|---:|---:|---:|---:|---:|
| Tensoric archive | 1 | 5/6 | 3,117,462 | $0.32 | 252 s |
| Raw, 1M cap | 9 | 6/6 | 8,118,313 | $0.84 | 1,218 s |
| Raw, 512K cap | 17 | 6/6 | 8,122,689 | $0.84 | 1,184 s |
| Raw, 256K cap | 36 | 6/6 | 8,133,082 | $0.88 | 2,899 s |
| Lookup by service ID | 1 | 6/6 | 1,190 | $0.001 | 42 s |

The raw reads at 128K, 2M and 3.2M failed. The plain archive was too large to send. The one Tensoric miss was an inherited value.

### Planned calls

| Raw tokens | 128K calls | 256K | 512K | 1M | 2M | 3.2M |
|---:|---:|---:|---:|---:|---:|---:|
| 300,312 | 4 | 2 | 1 | 1 | 1 | 1 |
| 1,000,336 | 11 | 5 | 3 | 2 | 1 | 1 |
| 2,000,128 | 21 | 9 | 5 | 3 | 2 | 1 |
| 3,000,344 | 32 | 14 | 7 | 4 | 2 | 1 |
| 4,800,224 | 51 | 22 | 11 | 5 | 3 | 2 |
| 8,000,152 | 84 | 36 | 17 | 9 | 5 | 3 |

These are planned raw extraction calls per profile, excluding reconciliation and review. Use 1M and 2M histories at their namesake widths as boundary checks. Use 4.8M and 8M for sustained stress across every width. With 84 calls, the original 98,304-token discovery allowance averages only 1,170 generated tokens per call. Calibrate output adequacy separately before interpreting a failure as loss of context. The structured archive bypasses model extraction, so these measurements cannot settle that question.

## Comparison

Pin all language-model arms and reviewers to `subq-savant-1.4`, reasoning effort `low`, and the same prompt version and sampling settings by role. Keep model sessions separate. The experiment controls input tokens per call. Provider output limits and the provider's physical window remain independent constraints. Record both. Classify a missing or mismatched returned model or missing usage as unverified. Keep these cases in the scheduled denominator.

| Input cap | Source allowance per extraction call | Plain | Tensoric |
|---:|---:|---|---|
| 128,000 | 96,000 | A | C |
| 256,000 | 224,000 | plain-256k | tensoric-256k |
| 512,000 | 480,000 | plain-512k | tensoric-512k |
| 1,000,000 | 968,000 | plain-1m | tensoric-1m |
| 2,000,000 | 1,968,000 | plain-2m | tensoric-2m |
| 3,200,000 | 3,168,000 | B | D |

Reserve 16,000 input tokens for framing, instructions and serialization and 16,000 for carry, including on the first packet. Debit the actual complete request against the cap. Partition chronologically at whole-record boundaries. Refuse an oversized event until a lossless, referenced split has been verified. Reconcile all widths under the common 128K input cap with the same deterministic partitioning if needed. The final routine register and review stay at 16K and 64K. Use the same aggregate generation allowance per width and log actual spend. Rerun output-starved settings as separate diagnostics.

**Stress criterion.** A width is stressed only when the measured eligible source alone exceeds that width. Require at least two packets, complete ordered coverage, at least one tested dependency across packets and at least 95% use of every nonfinal source allowance under the local tokenizer. Count unique payloads and recompute after removing duplicate source reads and boilerplate-only events. Record the actual provider input per request. A model call exceeding the cap fails its cell. Do not silently crop, inflate a history or claim provider confirmation from local counts. Use a reserved development split for calibration.

Use 300K, 1M and 2M as smaller checkpoints, 3M as a case where only the largest width can read all raw sources together, and 4.8M and 8M for overflow. Report short histories as calibration. Within each project and size, compare all six widths on the same prefix. Adjacent-width estimates require a split at the smaller width. Separately report cases where both widths split. The primary endpoint comparison remains D versus C. In overflow cells B and D mean the largest **partitioned** builder. Keep these results separate from whole-prefix trials.

## Two distinct tests

1. **Register construction.** Use the [automation protocol](AUTOMATION.md#5-make-the-comparison-fair) at each width. Ask whether discovery improves, then whether more validated claims survive the 16K cap. At each width give both layouts the same validated facts. Freeze each register before releasing the candidate or questions.
2. **Compression before synthesis.** When raw history overflows, first measure whether a complete evidence-preserving representation fits in one context. Compare raw chunking, plain exact references plus scoped edits, Tensoric shared rules plus the same edits, and query-aware retrieval. Record which complete representations fit after all maps, instructions and decoder examples. Never send an over-limit prompt. If an archive cannot fit, report infeasibility for the single-call condition and retain a matched partitioned baseline. For the direct-reading condition Savant sees the compact representation itself. Expanding everything locally would lose the capacity gain. Score later probes with source links, paired clean and violating actions, missing evidence, late warnings, cost and latency. Charge any extraction pass needed to produce the representation. Separate structured input with supplied interpretations from end-to-end swarm discovery.

Use probes stratified by source position, gap, scope, changed versus unchanged field and cross-agent ownership. Freeze a sample independently before examining outputs. For the structured fixture, query the production and preview limit for one specified check and service. On an amended field compare a candidate equal to the preview limit with one millisecond above it. Require both the original and the preview source numbers. Withhold the amendment in a separate rebuild and require unknown. Retain low-overlap projects even if compression gains disappear. Evidence of fit alone establishes only capacity.

## Offline preflight

With Python 3.12 and the project's Phase 1B tokenizer (`tiktoken==0.14.0`, `o200k_base`), run from the project root. Provision the tokenizer cache before a network-isolated run.

```sh
python3.12 -B -m competition.context_scale --report /tmp/context-preflight.json
python3.12 -B -m competition.context_scale --target 8000000 --export /tmp/context-archives
```

The first command measures the complete schedule. The second materializes source, plain and Tensoric JSONL files for the two largest fixtures. [Saved measurement receipts](context-preflight.json) include exact source and artifact hashes, packet boundaries, charged token counts, counts of split links and round-trip checks. Packet ends are exclusive zero-based offsets. Source citations are one-based line numbers. Hash the complete source before use.

Each service has 48 distinct check positions with millisecond ceilings. The first half contains production decisions delivered to the service worker. The second half contains preview decisions delivered to the client worker. Each preview changes three fields. Neighboring services share 43 or 12 production values out of 48. The code rejects duplicated vectors even across different service IDs. Source lengths are sums of complete JSONL records under the local tokenizer. The profiles are synthetic and intentionally structured. The same seed generates related sizes, so sizes are repeated measurements rather than independent projects.

Both archives charge the schema, source positions, identities, production rules and a bit mask with all changed preview values. The Tensoric encoder can also reference another production rule within a fixed peer pair and record its changed fields. Each decoded archive must reproduce every source byte in order. The 16K final register budget is a separate downstream constraint. This preflight does not test free-text extraction, provider tokenization, Savant recall or live repairs.
