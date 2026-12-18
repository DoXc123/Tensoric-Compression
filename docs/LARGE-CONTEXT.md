# Large-context reading and storage

17 December 2026

## What the archive measures

The scale trial generates synthetic study instructions, pilot amendments and archival copies from a fresh seed. The 27,000 source IDs cover 11,466 distinct passage texts. Related studies deliberately share language. The templates and repeated deadlines favor ordinary compression. The raw input contains all source IDs and prose in compact JSON. The Tensoric artifact contains the source digest, IDs, labels, scoped references and executable rules. Reproducing the original wording requires the source archive.

The generator supplies the interpretations used to build the large artifacts. Savant reads them or the prose on the same questions. A separate live experiment below measures extraction on 108 authored records. Neither run establishes a window advantage for extraction at millions of tokens.

## Storage

All sizes are bytes. Every lossless decoder reproduced its input byte for byte. The experiment used Python 3.14.4, gzip level 6, bzip2 level 9, xz preset 6 and Zstandard level 3. Sizes exclude shared code. [Storage measurements](../runs/large-context/storage-d9b174d7b6cada4e20b327693171a42a90770380b9bdef073467fe3face3a1f5.json)

| 27,000 records | Plain JSON | gzip | bzip2 | xz | Zstandard |
|---|---:|---:|---:|---:|---:|
| Original prose | 4,577,601 | 425,739 | 299,268 | 349,856 | 456,691 |
| Full rules | 1,912,412 | 526,845 | 425,256 | 320,668 | 428,906 |
| Exact deduplication | 1,667,297 | 520,104 | 425,074 | 302,632 | 415,696 |
| Differential rules | 1,646,304 | 518,855 | 425,981 | 316,476 | 415,084 |

For archival storage, bzip2 on original prose was smallest. For executable rules, exact deduplication plus xz was smallest. In readable JSON, differential rules saved 20,993 bytes relative to exact deduplication (1.26%). Most of the 64.0% byte reduction from the original prose came from representing selected facts as structured rules. Lossless file compression requires decompression before text inference.

On the 108 authored development records, the 21,121 bytes of original prose compressed to 2,598 bytes with bzip2. The live differential artifact used 6,988 bytes, or 1,856 with Zstandard. The separate evidence file used 31,965 bytes uncompressed, or 3,598 with bzip2. It contains quotes, offsets, extracted claims and hashes. [Development storage measurements](../runs/large-context/storage-03e03942801dd775256be279c13f42a2e073590f095eb00c499e83e1a8ada5f9.json)

The larger run used 81,000 IDs and 29,785 distinct passage texts. It extends the same seeded sequence, so the two sizes share records. Bzip2 compressed the 13,729,581-byte archive to 890,693 bytes (15.4×). The executable differential artifact used 4,937,896 bytes, or 952,936 with xz. Exact deduplication plus xz used 907,396 bytes. [81,000-record storage measurements](../runs/large-context/storage-b0d42232140857c3cf470c7057ffaac66d58ca5fce95d09bbe71eabea60f043f.json)

## Reading the large archive

The deterministic reader answered 99,000/99,000 checks and passed 9,000/9,000 paired groups on the 27,000 records. All three layouts decode to identical rules and provenance. The code checks this equality before selecting three families for Savant. The sample covers one scope-changing pair per family with controls. [All symbolic checks](../runs/large-context/all-checks.json)

Both Savant 1.4 arms used the same prompt instructions, question IDs and output limit within each comparison. Prompt counts include questions and instructions. At a 12,000-token output limit, both 36-question requests reached the cap during reasoning. Each produced zero answers. Raw prose used 1,109,824 input tokens and the differential artifact used 821,504. Missing answers count as misses. [First run](../runs/large-context/report-8c8f35cef408203f4a6bac08e9bd0463b7f7e714f6122e287a66cda24327af13.json)

A diagnostic follow-up asked for six triples of original deadline, pilot deadline and bulletin ID. It repeated the target IDs before the archive and allowed 20,000 generated tokens per arm. Raw prose scored 6/6 in 1,108,793 prompt tokens. Differential rules scored 5/6 in 820,473 prompt tokens. For question q11, Savant cited the right bulletin R7e89093ff80c and gave 42 hours. Its alias R017b1e761ccf resolves to 58 hours. The artifact preserved that deadline. The comparison has one sample per arm, and the task changed after the initial failures. [Deadline run](../runs/large-context/report-9ae7ff5fa0ff37ce58945639dfe6b41dac875616d80de186f2b8136dddb03da2.json)

At a 32,768-token output limit on the original 36 questions, prose scored 24/36. The first differential run ended with an empty answer. Savant reported a stop after 603 completion tokens. A separate differential retry scored 22/36 and used 22,277 completion tokens, including 21,756 reasoning tokens. The API reported 821,376 cached input tokens for that retry. Neither completed response passed a full paired group. [Higher-cap comparison](../runs/large-context/report-a4f4dd7fa92ae0ac9181cb7086a01058f051a6af5353f7d3f39ff4234f9a67b1.json) · [Differential retry](../runs/large-context/retry/report-011c32f9ed3057302522bfa7487594dd141b5bb669026f7f5c89ec7ee567f292.json)

## What changed with lookup

The same 36 questions and 12,000-token output cap worked better when the reader received only the relevant records. The local lookup scanned the complete inputs for literal IDs and links, including copies and amendments. It followed rule parents to keep the Tensoric subset decodable. This requires access to the questions. Input counts below measure the Savant prompt after that local scan. [Lookup results](../runs/large-context/report-9e18c48f50e86c23a2479588b5bff713e26e530b891b505e7aa4ad98a9498f8f.json)

| Selected input | Prompt tokens | Completion tokens | Answers | Complete paired groups |
|---|---:|---:|---:|---:|
| Prose | 2,587 | 4,562 | 30/36 | 0/3 |
| Differential rules | 2,464 | 3,925 | 36/36 | 3/3 |

Savant got every episode, definition and copy right in both runs. With prose it called all six relations distinct. With the executable rules it recovered the three equivalences and three one-way implications. Lookup accounts for most of the prompt reduction. The score difference comes from six related questions in three synthetic families.

## Extraction across windows

The development trial used a fixed sorted order and one read of each source per arm. Each extraction sees only its local source packet. A shared registry merges claims by ID, checks quote spans and resolves links before the evaluator opens the independent answer key. With a 20,000-token total generation allowance, the single request used 5,407 prompt tokens and 13,133 completion tokens. It recovered all 108 claims and passed 396/396 checks across 36 paired distinctions in each codec. The two half requests used 3,021 and 2,799 input tokens. The second exhausted its 10,000-token output allocation. The split produced no complete artifact and scored zero under the missing-answer rule. The failure measures the cost of the fixed per-request allowance. [20,000-token trial](../runs/window-trial/report-c9d524c42caf1fa56ac18fca3ca54c8cb2078d72afd12bf45e8766c7f06a836c.json)

With a 32,768-token total generation allowance, each arm extracted all 108 claims correctly and each layout scored 396/396. The two arms produced byte-identical differential artifacts and zero false equivalences. The registry preserved all 12 amendments whose parent study was in the other window, and all 12 local amendments. There were no naturally missed deadlines to repair. This sample reached a ceiling at a few thousand input tokens. A comparison of 128K, 1M and larger extraction windows remains open. [32,768-token trial](../runs/window-trial/report-07ab6576e98d588d8ed45ea2893d39d5cdcd4981df81815e9f1c1b93074fa125.json)

| Input arrangement | Total prompt tokens | Total completion tokens | Paired distinctions |
|---|---:|---:|---:|
| 108 records together | 5,407 | 14,654 | 36/36 |
| Two sets of 54 records | 5,820 | 20,426 | 36/36 |

## Replay

Run from the project directory with Python 3.12 or later. Python 3.14 adds the standard library Zstandard codec. The live reports use local caches. Replays of incomplete responses return a nonzero status and print the scored failures.

```sh
python3 -B storage_trial.py
python3 -B storage_trial.py --families 4500
python3.12 -B large_context.py --all-checks
python3.12 -B large_context.py --replay
python3.12 -B large_context.py --replay --max-tokens 32768
python3.12 -B large_context.py --replay --max-tokens 32768 --arm differential --out runs/large-context/retry
python3.12 -B large_context.py --replay --lookup
python3.12 -B large_context.py --replay --deadlines --max-tokens 20000
python3.12 -B window_trial.py --replay --corpus runs/savant-archive/corpus/development-*.json --reference runs/savant-archive/evaluation/development-*.json
python3.12 -B window_trial.py --replay --allowance 32768 --corpus runs/savant-archive/corpus/development-*.json --reference runs/savant-archive/evaluation/development-*.json
python3 -B storage_trial.py --corpus runs/savant-archive/corpus/development-*.json --artifacts runs/savant-compressor-artifacts/development/*
```
