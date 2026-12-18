# Does a shorter translation path help?

[Tree sweep](../geometry.py) · [Transformer](../attention.py) · [Measurements](../examples/geometry.json) · [Multiple anchors](../examples/anchor-sweep.json)

## The graph and the geometry

An edge tells us that a relation is stored directly. Assign each edge a cost of one, and the shortest path gives a distance between concepts. A graph drawn in two different arrangements has the same distances under this rule. If translating units costs more than matching an exact alias, we could also use different positive edge weights. One-way implications require directional reasoning. They need not give a symmetric distance.

For this experiment each stored edge is a binary difference. On a tree, XOR along the unique path recovers the difference between its endpoints. This makes distance exactly the number of input bits in the corresponding parity expression. All 23 distinct eight-vertex tree shapes cost seven bits per case given a fixed shared schema. We trained a separate reader for each shape. Choosing a different tree *per case* would require transmitting or otherwise identifying the tree.

## Findings

Every tree determines all 28 pair comparisons exactly. We computed the correlation across 23 trees between each tree's mean distance over 28 pairs and its fraction of correct individual held-out answers.

| Reader | Pearson r, mean distance | Pearson r, diameter | Star accuracy | Chain accuracy |
|---|---:|---:|---:|---:|
| Feedforward | −0.843 | −0.817 | 99.93% | 81.15% |
| One-block Transformer | −0.986 | −0.948 | 95.15% | 74.41% |

The star minimized average distance at 1.75 links, against 3 for the chain. It gave the highest average accuracy for both readers. For the Transformer, the fraction of cases with **all 28 correct** was only 172/512 for the star and 0/512 for the chain. High individual accuracy can mask weak reconstruction of whole cases.

The feedforward model did better at four links than at three when pooled across shapes. Distance is a useful predictor here, not a complete explanation. Some longer trees also fit training examples less well. Graph properties covary, and performance at seven links comes from just the endpoints of the chain. These results concern synthetic binary differences. They do not measure Savant or any language model's context advantage.

### Design

- Attach leaves recursively and collapse trees with the same canonical code. Verify independently that each gives 128 distinct messages. The symbolic path rule is exact.
- Use the 128 distinct comparison patterns once each. Complementary inputs give identical messages and targets. Four seeds each use four disjoint test folds of 32 patterns, training on the other 96. This gives 512 held-out predictions per shape and reader across repeats. The trials reuse patterns.
- Randomly relabel vertices and reorder edges for each seed. Use paired splits across shapes and readers. This is a new run with different ordering and counting from the [first chain and star comparison](HIGHER-ORDER.md).
- Each reader sees seven binary values and predicts 28 differences. The Transformer uses eight-dimensional learned position-and-value embeddings, two attention heads, pre-normalization, residual paths, a 16-unit feedforward sublayer and a flattened linear readout. The feedforward baseline uses 64 hidden units. Both use full-batch Adam for 300 steps. Parameter counts differ. Model rankings are descriptive.
- For each tree the saved centers minimize maximum distance to a reference, breaking ties by total distance for one, two or four references. These optima are geometric. They do not establish which reference would maximize a reader's generalization.

## Multiple local anchors

In [the anchor sweep](../anchors.py), every additional absolute bit replaces a relative link. All eight original bits remain recoverable by a symbolic decoder. We tested the original 64-unit feedforward reader on full eight-bit reconstruction with complementary inputs grouped across folds. Counts include 256 held-out worlds repeated for four seeds.

| Code | Correct complete worlds |
|---|---:|
| One chain, first value anchored | 467/1,024 |
| One chain, centrally anchored | 1,002/1,024 |
| Two four-node chains, first value in each anchored | 1,024/1,024 |
| Two four-node chains, central value in each anchored | 1,024/1,024 |
| Two four-node stars joined through their hubs, one anchored hub | 1,024/1,024 |
| Separate stars with both hubs anchored | 1,024/1,024 |

The joined stars already reached the ceiling. Splitting them had no measured gain. These eight-bit controls test reorganization, with no savings in message length.

## Standalone pilot · Deferred

Retained for future baseline and replay work. The [integrated experiment](TENSORIC-PLAN.md) comes first. The commands below document existing capabilities.

The [pilot](../pilot.py) tests a prerequisite for the text trial. Can a reader turn shuffled study registrations, manuals and revisions into scoped, evidence-linked definitions before it sees the episodes? It retains distinct study IDs and source pointers and factors identical operational rules. Eight fictional targets share six rules. The reader receives only synthetic records.

The first arm follows explicit links to 24 relevant records. The second reads the complete shuffled archive of 96 records by default. Both are asked for the same fields. The local scorer checks each exact definition and its three references, then checks the hour before, at and after each deadline. Misses count against the denominator. The baseline has perfect source coverage by construction. A tie is plausible.

From the project directory, the default is an offline gold-answer self-test. Live mode requests two [Savant 1.4](https://docs.subq.ai/using-the-api/models/) extractions using the configured credential. It reuses matching records under the ignored `runs/pilot` directory. Replay checks the request fingerprint and scores the cached claims. A fresh directory is necessary for an independent repetition.

```sh
python3 -B pilot.py
python3 -B pilot.py --live
python3 -B pilot.py --replay
```

This small development pilot exercises the API and scoring path. It has no held-out scientific evidence. Increasing `--extra` adds synthetic background studies. Record actual input tokens from model usage before making scale claims. The main competition experiment should vary the compressor window on a common archive and test implicit links, conflicting evidence and independent anchors as described in the [protocol](PROTOCOL.md).

## Reproduce the local experiments

Python 3.14 with NumPy 2.4.6 was used for training. Run from the project directory. Fewer worker processes reduce peak CPU use.

```sh
python3 -B geometry.py --workers 4
python3 -B anchors.py > runs/anchors.json
python3 -B -m unittest discover -s tests
```
