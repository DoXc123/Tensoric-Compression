# What can survive a change of context?

Three finite experiments · 16 December 2026

[Run the models](../relational.py) · [Inspect all counts](../examples/relational-results.json) · [Read the tests](../tests/test_relational.py)

We varied names, answers and connections separately. All runs enumerate the specified finite spaces. They use no language model. Counts describe constructed worlds, including repeated questions on the same worlds. Treat them as exact counts under the assumptions below.

## Working theory

**Compress distinctions only when the intended questions cannot distinguish them. Keep enough anchors to recover what the comparisons leave open.**

For a finite set of worlds $W$ and a family of deterministic questions $Q$, let $F_Q(w)$ be the vector of all correct answers in world $w$. Define two worlds as equivalent when their answer vectors match.

$$
w \sim_Q w' \quad\Longleftrightarrow\quad F_Q(w)=F_Q(w').
$$

A fixed-length encoder that has to work before the specific question arrives needs at least

$$
\left\lceil\log_2 |\{F_Q(w) : w\in W\}|\right\rceil
$$

bits for zero error. If two answer vectors share a code, some question distinguishes them and forces an error. Conversely, an index into the distinct answer vectors suffices given a shared decoder. This counts the message only. In a real system, charge for the decoder, definitions, maps and evidence as well.

Three practical consequences follow.

1. Group information by which questions it can answer. New questions may split a previously valid group.
2. Seek evidence that **eliminates plausible alternative interpretations**. Two descriptions that leave the same ambiguity may add little.
3. Save anchors from a separate source when a whole group can be relabeled consistently. With fallible evidence, agreement alone cannot establish truth.

The finite result is exact. Its usefulness for open-ended science depends on whether the question family covers future distinctions, whether the records are reliable and whether the model discovers the right groups.

## 1 · Rename concepts or change a relationship?

Six concepts have two named directed relationships. Each arrow describes a successor. Each row wraps around.

```text
View A     0 → 1 → 2 → 3 → 4 → 5 → 0
View B     0 → 2 → 5 → 3 → 1 → 4 → 0
```

Hide the names by applying the same unknown permutation to both rows. A proposed dictionary must preserve every arrow of the corresponding type. We enumerate all 720 dictionaries.

| Evidence available | Exact result |
|---|---|
| A alone | Six valid dictionaries for every target. Any rotation works. |
| A repeated | The same six possibilities remain. |
| A and the displayed B | Unique correct dictionary on 720/720 renamings. |
| A unchanged, exchange two identities only in B | All 15 swaps rejected as impossible joint renamings for this example. |

To test dependence on the choice of B, we tried all 120 possible directed rings after fixing A. **108** left one possible dictionary, **6** left two, **4** left three and **2** left all six. This includes a repeated and a reversed A.

The extra view helps when it breaks a symmetry of the first. The solver knows which relationship type corresponds to which and assumes exact arrows. It has no access to the true permutation when matching. It is an exhaustive feasibility check, with no learned vocabulary or tolerance for noisy edges.

## 2 · Two bits for three observations

Take three independent fair binary observations A, B and C. Before hearing the question, send just two bits. A reader might ask whether A and B differ, B and C differ, or A and C differ. A fourth question asks for A itself.

For each of the 2,795 ways to divide eight worlds into at most four nonempty groups, we find the optimal answer per group and question by majority. Renaming the four message symbols changes nothing. The table shows every trade-off where no alternative lowers one error count without raising the other.

| Comparison errors / 24 | Errors reading A / 8 | Encoders up to symbol names |
|---:|---:|---:|
| 0 | 4 | 1 |
| 2 | 3 | 24 |
| 4 | 2 | 150 |
| 5 | 1 | 48 |
| 6 | 0 | 16 |

Keeping any two fixed raw flags answers **16/24** comparison questions correctly. Encoding $(A \oplus B, B \oplus C)$ answers **24/24**. The third difference is the XOR of those two bits. For the first comparison, either input alone carries zero mutual information about the answer. Together they carry one bit. This is a calculation for uniform XOR, without a general decomposition of information into unique, shared and synergistic terms.

The cost becomes visible in a pair of worlds.

| World | A differs from B | B differs from C | A differs from C | A |
|---|---|---|---|---|
| 001 | No | Yes | Yes | 0 |
| 110 | No | Yes | Yes | 1 |

Every world shares its comparison code with its bitwise complement. Even the best decoder can recover A only half the time from the perfect comparison code. Saving A as an anchor resolves the ambiguity. The four distinct comparison vectors expand to eight vectors, requiring three bits for exact answers.

**Connection to the first experiment.** Renaming by a rotation can preserve a ring. Inverting every flag preserves every difference. Whether to preserve the hidden orientation depends on whether any valid question can see it.

## 3 · Translate among six measurement scales

Imagine six fictional scales measuring a single binary property. Each uses either the original coding or the reverse. For each observed pair we learn whether the scales agree in orientation. This is deliberately easier than real psychometrics. All maps here are invertible. Partial implications such as “within 24 hours” implying “within seven days” require the different treatment in [Foundations](FOUNDATIONS.md).

The fitted model assigns a bit $s_i$ to each scale. A pair reports $s_i \oplus s_j$. Fixing the first bit to zero removes the global flip, leaving 32 distinct relative worlds. The fitter sees only the training pairs and observed comparison bits. It minimizes disagreements across these 32 possibilities and answers a new question only when **every** minimizing assignment agrees. The number of corrupted observations is hidden from the fitter.

### Same six observations, different overlaps

```text
Two triangles      0—1—2—0       3—4—5—3
One ring           0—1—2—3—4—5—0
```

We hold out the same seven pairs absent from both designs. They all span the two triangles. This deliberately measures transfer across groups. It says nothing about typical accuracy on within-group questions.

| Training arrangement | Flipped observations | Correct | Wrong | Abstained |
|---|---:|---:|---:|---:|
| Two triangles | 0 | 0 | 0 | 224 |
| One ring | 0 | 224 | 0 | 0 |
| One ring | 1 | 0 | 0 | 1,344 |
| One ring | 2 | 1,472 | 1,888 | 0 |

The disconnected observations allow a free flip of either group. A connection removes the relative ambiguity. On a ring, a single false observation breaks consistency without identifying the culprit. Two errors cancel around the loop. The model then accepts a completely consistent assignment that is often wrong.

### Equal budget for checking errors

Use 12 observation slots in either design. Repeat every ring pair twice, or compare 12 different pairs. Reserve the same three opposite pairs for testing in both cases. Enumerate all 32 worlds and every pair of corrupted slots, giving $32\times66\times3=6,336$ test answers per design. Every placement receives equal weight.

| Twelve observations | Correct | Wrong | Abstained | Correct fraction of all trials |
|---|---:|---:|---:|---:|
| Six ring pairs twice | 2,304 | 0 | 4,032 | 36.4% |
| Twelve distinct pairs | 5,184 | 0 | 1,152 | 81.8% |

Both designs recover every tested answer with zero or one error. With two errors, both are correct on every question they answer. The difference is how often the evidence resolves the question. The distinct comparisons rule out more competing explanations under this error model. This follow-up uses a different probe set from the six-observation experiment.

### A systematic error that passes every check

In the distinct-pair design, reverse **all four** observations involving one scale, simulating a shared coding mistake. Try every scale in each of the 32 worlds. In all 192 cases, the model finds a unique perfect fit to the supplied observations. It gets **192/192 affected test answers wrong** and **384/384 unaffected answers right**.

There is an exact reason. The corrupted data equal the clean observations of a different world with that one scale reversed. Every additional comparison generated by that same faulty source can continue to agree. Check the original scoring key or an independently observed case. An anchor on an unrelated scale alone may leave the faulty scale unidentified.

## Implication for the next text experiment

Use the [existing text protocol](PROTOCOL.md) with three additions.

- Reserve a question about a local definition alongside each cross-framework comparison. A high transfer score can hide lost local meaning.
- At a matched read budget, compare repeating one arrangement with retrieving passages that distinguish two surviving interpretations. Include a short-window reader that carries candidate maps across calls.
- Include copied errors that agree across sources and an independently sourced correction. Track false certainty, abstention and source ancestry separately.

The important open question for Savant is whether a wider window helps discover these distinguishing cases in prose. The finite solvers already combine their evidence globally, so none of these numbers measures a context-window advantage.
