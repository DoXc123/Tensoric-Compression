# Which distinctions survive, and can a reader recover them?

16 December 2026 · Finite experiments following the [relational models](RELATIONAL-MODELS.md)

[Exact solver](../higher_order.py) · [Exact counts](../examples/higher-order-results.json) · [Neural probe](../neural_decoder.py) · [Every training run](../examples/neural-results.json)

**Main finding.** Two seven-bit representations of eight binary observations preserve exactly the same 28 comparisons. A fitted XOR decoder recovered every comparison from either one. A small neural network trained separately on each representation recovered all 28 together in 6/1,024 held-out predictions from a chain and 996/1,024 from a shared reference. The decoder and the format both matter.

## 1 · Test the interaction before choosing a representation

Imagine two invented archives with three fields. Each row represents a study condition. The flags describe feedback, a task change and improvement. These are mathematical examples with no psychological claim.

| Feedback | Task changed | Improvement in archive A | Improvement in archive B |
|---:|---:|---:|---:|
| 0 | 0 | 0 | 1 |
| 0 | 1 | 1 | 0 |
| 1 | 0 | 1 | 0 |
| 1 | 1 | 0 | 1 |

Every one-field count and every two-field contingency table agrees. Yet the archives predict opposite outcomes for every combination of conditions. Saving all the pairwise **counts** destroys the distinction. Retaining row IDs across views would allow a join and preserve it.

We repeated this construction for even and odd parity. For eight fields the two archives have 128 rows apiece, no common row and identical frequency tables for all **254 nonempty proper subsets**. The saved JSON also counts the empty subset.

A second test asks for the parity of a uniformly random binary input. We enumerated every fixed subset of the input and used the best answer per observed pattern. For 3, 4, 6 and 8 bits, every proper subset gave zero mutual information and 50% best accuracy. The full set gave one bit and 100%. The control tasks behave differently.

| Target | Evidence visible | Best accuracy | Mutual information |
|---|---|---:|---:|
| Eight-bit parity | Any seven bits | 128/256 | 0 bits |
| Seven-bit majority | Any three bits | 96/128 | 0.244 bits |
| All eight bits true | No bits | 255/256 | 0 bits |

The last reader misses the sole positive example. This echoes the late-return failure in [Stage 0](../README.md).

**Boundary of the result.** Interaction order refers here to the observed raw variables. A streaming algorithm can compute parity with a one-bit running state. A chain of two-input XOR operations also suffices. The experiment rules out certain lossy summaries. It provides no lower bound on the size of a model's context window or the order of a tensor representation. These are mutual-information calculations on finite distributions, with no general partial information decomposition assumed.

## 2 · Find the smallest sufficient anchor set

An anchor reveals one trusted original coordinate. Given a retained message $M(w)$ and the required answer vector $F(w)$, find all pairs of worlds that share a message but require different answers. For each such pair, collect the coordinates on which they differ.

$$
D_{uv}=\{i:u_i\ne v_i\},\qquad M(u)=M(v),\quad F(u)\ne F(v).
$$

A fixed set $S$ of anchors is sufficient exactly when it intersects every such $D_{uv}$. A missed pair stays indistinguishable. Hitting every pair makes the answer unique within each augmented message. The solver tries all coordinate subsets by increasing size and returns every optimum. A separate test checks the result by directly constructing decoders.

| Retained message | Required answers | Smallest fixed set | Number of optimal sets |
|---|---|---:|---:|
| Seven adjacent differences on eight bits | Are the endpoints different? | 0 | 1 |
| Same seven differences | All eight original bits | 1 | 8 |
| Seven differences from one common reference | All eight bits | 1 | 8 |
| Two disjoint chains of four | All eight bits | 2 | 16 |
| One parity of all eight bits | All eight bits | 7 | 8 |
| Six overlapping triple parities on a ring | All six bits | 2 | 12 |
| Eight overlapping triple parities on a ring | All eight bits | 0 | 1 |

**Why do the triples differ?** Each message coordinate is the XOR of three consecutive bits with wraparound. If two inputs give the same message, their bitwise difference obeys $d_{i+2}=d_i\oplus d_{i+1}$. This implies $d_{i+3}=d_i$. Six positions admit four possible repeating patterns including zero. Eight positions force the pattern to be constant, and a constant satisfying the triple equation must be zero. The eight-triple code is an invertible recoding of eight bits. It saves no bits.

### Allow the anchor to depend on the retained context

In a separate 64-world test, two public mode bits specify which of four data bits was dropped. The other three data bits and the mode remain visible. Any globally fixed coordinate list must include all four possible omissions. Reading the mode and requesting just the omitted coordinate restores **64/64** worlds. One bit is necessary since each retained message fits two worlds.

The comparison counts trusted coordinate reads. It assumes a fixed routing rule, a known mode and noiseless random access. The five retained bits plus the recovered bit still cost six bits. A practical retrieval system must also count the cost of finding, verifying and transmitting the anchor.

## 3 · Test the reader separately

The exact solver determines whether recovery is possible. The neural probe asks whether a particular reader learns it from examples. We specified the encoders manually. The neural networks learned the decoders.

### A genuine seven-bit task

There are 256 worlds of eight bits. Inverting every bit leaves all 28 pair comparisons unchanged. There are exactly 128 distinct answer vectors, so seven fixed-length message bits are necessary and sufficient given the shared rules. We supply either of these codes.

- **Chain** stores whether consecutive observations differ, from A–B through G–H. Recovering A–H requires composing seven differences.
- **Star** stores A–B, A–C and so on through A–H. Recovering any comparison requires at most two differences. The value of A itself is absent. A shared point of comparison and an absolute anchor serve different purposes.

For both codes, the neural reader has seven inputs and 28 outputs. The seven directly stored comparisons are included in the score for each. The same test worlds and model initializations are used for each design.

| Reader and code | Correct individual comparisons | All 28 correct | All-correct counts by seed, each /256 |
|---|---:|---:|---|
| Neural, chain | 23,354/28,672 (81.45%) | 6/1,024 (0.59%) | 2, 2, 0, 2 |
| Neural, star | 28,644/28,672 (99.90%) | 996/1,024 (97.27%) | 248, 254, 242, 252 |
| Fitted XOR, either | 28,672/28,672 | 1,024/1,024 | 256, 256, 256, 256 |

The neural chain reader recovered all answers on 3,068/3,072 training presentations. Its main problem was generalizing to withheld comparison patterns. A joint score magnifies errors across multiple outputs, so report both columns. This comparison compresses eight raw bits to seven for a specific task. Full recovery of eight arbitrary bits still needs eight bits.

### Same length, different anchor locations

Now require all eight original bits. Append one anchor to the seven chain differences. Each of the eight placements is mathematically sufficient. A generic neural reader produces these held-out exact reconstruction rates.

| Anchor | Longest path from anchor | Correct / 1,024 | Exact recovery |
|---|---:|---:|---:|
| A | 7 | 467 | 45.61% |
| B | 6 | 538 | 52.54% |
| C | 5 | 884 | 86.33% |
| D | 4 | 1,002 | 97.85% |
| E | 4 | 985 | 96.19% |
| F | 5 | 934 | 91.21% |
| G | 6 | 563 | 54.98% |
| H | 7 | 438 | 42.77% |

The raw identity control and star with its hub value both reached 1,024/1,024. Cyclic triples reached 131/1,024 despite exact invertibility. Removing the anchor left two complementary worlds per input. The neural reader then scored 50% per bit and 4/1,024 complete worlds. The per-bit loss allows inconsistent combinations. Guessing one coherent orientation would yield 50% complete worlds on this balanced sample. The fitted XOR reader abstained on every unanchored bit. The JSON uses zero correct for these abstentions and null degrees.

**Check for training time.** On seed 13 we repeated four folds for three codes with 1,200 updates instead of 300. Exact held-out counts rose from 101 to 132 of 256 for A, from 252 to 256 for D and from 34 to 48 for cyclic triples. All reached perfect training recovery at 1,200 updates. This is a one-seed sensitivity check.

**Check for architecture.** A second neural reader got the chain order and an explicit decomposition into local transitions. It learned the next bit from the previous bit and the intervening difference, then reused the learned rule seven times from A. It recovered 1,024/1,024 held-out worlds. Training included all four local input patterns. This tests composition of a known local task on unseen sequences. It gives the model extra structural knowledge and local supervision.

### Reproducibility

Use Python 3.12+ from the project directory. The exact model uses the standard library. The neural run here used Python 3.14.4 and NumPy 2.4.6, with a single BLAS thread. Results can vary with numerical libraries.

```sh
python3 -B higher_order.py
python3 -B neural_decoder.py
python3 -B -m unittest discover -s tests -v
```

- Each of four seeds (13, 61, 127 and 211) partitions the 128 complementary pairs into four folds. Keep each pair together, so no compressed pattern appears on both sides within a fold. Fit on 192 worlds, evaluate on 64. Each world contributes four held-out predictions across repeats. The 1,024 predictions are dependent.
- Generic model uses signed binary inputs, one 64-unit ReLU layer, independent binary outputs, full-batch Adam, learning rate 0.01 and 300 updates. Initializations are paired across like-sized cases. Selection and sensitivity checks were exploratory.
- The fitted symbolic reader tests all subset XOR expressions against training labels, choosing a shortest exact fit for each output. Its hypothesis class includes the true inverse in every invertible case here. Neither model receives hidden test labels during fitting.
- These trials share rules across examples and exclude codebook and model sizes. No Savant request, text compression, real scientific measurement or long-window advantage is claimed.

## Consequence for Tensoric Compression

A minimum set only guarantees the answers are determined. When several sets or representations tie on size, compare the cost of actually decoding them. For the next text trial, hold source material and token budget fixed. Compare adjacent translations, a shared operational reference with local exceptions, and a reader that explicitly composes translations. Test both direct and multi-step questions, and keep an independently grounded question about each local definition.
