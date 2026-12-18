# Mathematical foundations

**Preserve the distinctions that change an answer.** The unit of comparison is a claim in a particular framework, with a way to test when it holds. The name Tensoric Compression describes the research program. Stage 0 uses a finite binary table and a reference encoder. Tensor factorization and learned transport are experiments still to run.

## 1 · Local meanings and shared observations

Let $U$ be a set of possible episodes. A frame $f$ defines local predicates $p_{f,j}$ on a domain $U_f$. In the toy study each observed predicate yields 0 or 1. In prose we also need unknown values and a record of what is in scope. Missing evidence cannot be encoded as false.

For two predicates, specify a comparison domain $S$ inside the intersection of their domains. The domain fixes population, time origin, units, measurement method and follow-up. For binary predicates let $P$ and $Q$ be the subsets of $S$ satisfying each predicate.

| Relation | Requirement within the stated scope |
|---|---|
| Equivalent | $P=Q$ |
| Left strictly implies right | $P$ is a proper subset of $Q$ |
| Right strictly implies left | $Q$ is a proper subset of $P$ |
| Partial overlap | Shared positives and cases unique to each, with a justified common property |
| Distinct | Different operational properties without a justified translation, or disjoint meanings |
| Unresolved | Evidence or scope insufficient for one of these judgments |

The last three categories require interpretation. Two unrelated properties can co-occur. In the benchmark, independently varied attributes with distinct definitions are labeled distinct. Two partially intersecting ranges of one attribute are labeled partial overlap. Record this judgment with evidence.

In the running example, $P$ means return by 24 hours and $Q$ means return by 168 hours on the same clock. A 48-hour return disproves equivalence. Given the thresholds, the forward implication is valid even if the sample contains no late returns. On a sample with missing follow-up, a missing seven-day outcome is unknown. A search that finds no counterexample supplies no proof of equivalence.

## 2 · Two kinds of compression

**Storage.** A column of values can be encoded as a reference to an earlier column plus the positions where they differ. The exact definitions stay attached to their own fields. This works even if the correlation is accidental.

**Inference.** Reusing one definition to answer questions about another requires an independently supported relationship. A reference in a bitstream grants no permission to substitute one concept for another.

For balanced, independent return and goal flags, the empirical conditional entropy $H(\text{goal}\mid\text{early})$ is 1 bit per episode. In the confounded sample it is 0. The definitions are unchanged. This is a counterexample to identifying semantic equivalence from entropy alone.

The chain rule gives

$$
H(X_1,\ldots,X_m)=\sum_i H(X_i\mid X_1,\ldots,X_{i-1}).
$$

For a fixed distribution, extra conditioning variables cannot increase the average conditional entropy of a fixed target. The joint entropy is invariant to ordering. A longer prompt can still worsen an estimated model or consume more bits in metadata than it saves. Stage 0 estimates discrete entropy from observed counts and separately measures actual code length.

### Exact Stage 0 code

Both sides know the six ordered fields and the row convention. One 16-bit header records $n$, the number of episodes. Integers are unsigned, most significant bit first. A 0 tag signals a literal and a 1 tag signals a reference. Each column uses the shorter of the following permitted encodings. Ties favor a literal over a reference.

- Literal costs $1+n$ bits, a tag followed by the observations.
- Reference costs $1+3+\lceil\log_2(n+1)\rceil+k\max(1,\lceil\log_2 n\rceil)$ bits. Store a tag, earlier column index, number of changes and $k$ sorted zero-based row indices. Flip those binary positions on decode.

For 256 episodes the shared example uses three literal columns, two exact references, and a reference with four changes. The total is $16+3(257)+3(13)+4(8)=858$ bits. The decoder consumes the entire stream and needs neither the fixture nor the matching policy. The Python string displays logical bits and occupies more memory than a packed bitstream. This baseline uses a fixed field order. Other codes may be shorter.

## 3 · Transport across frames

Represent a frame as local observations $V_f$. For a justified overlap between frames $f$ and $g$, compare them in a shared domain $W_{fg}$ via two restriction maps.

$$
V_f \xrightarrow{\rho_f} W_{fg} \xleftarrow{\rho_g} V_g
$$

For example, B and C both restrict to the offered-bonus indicator. Other coordinates remain local. A and B have different time thresholds. With only A's binary flag we cannot recover all B values. We can return a set of possible values or store additional evidence.

| A reports | Possible B values | What resolves the uncertainty? |
|---|---|---|
| Returned by 24 hours | Yes | Common clock and complete observation |
| Did not return by 24 hours | Yes or no | A later return or complete seven-day follow-up |

This is a partial translation. For invertible, compatible changes of coordinates we can also test transport along a path. Compare a direct map $T_{AC}$ with $T_{BC}T_{AB}$ only where both routes are defined and use the same semantics. Report the fraction of cases on which comparison was possible.

Three controls prevent overinterpreting a cycle score.

1. An invertible relabeling followed by its inverse returns every value.
2. Dropping a coordinate can merge two distinguishable cases. Preserve a witness pair and the residual needed to tell them apart.
3. An incorrect permutation followed by its inverse also returns every value. Independent anchors must test the meaning of intermediate steps.

Parallel transport motivates these tests. Classical transport is invertible, and nontrivial holonomy can preserve all information. Neither continuity nor cycle consistency guarantees semantic fidelity. No smooth manifold is assumed here.

## 4 · From a table to tensors

Stage 0 can be indexed as episode × frame × local field. For real sources a candidate tensor is $X_{u,f,j,t}$ for episode, frame, aligned observation and time. Keep a mask for observed entries, evidence IDs, local definitions and explicit units. Unaligned fields remain local. A tensor product supplies coordinates. It does not supply compression.

A possible later model approximates observed entries by shared low-rank structure $L$ plus sparse corrections $S$. Score approximation error only on observed entries and measure generalization on a separate held-out set. Bill the factors, masks, residuals, scopes and identifiers. Keep corrections that change a conclusion. Test whether this representation beats a table with references before making it the default.

## 5 · Operational objective

For an archive $K$, produce a representation $Z=(B,T,\Delta,P)$ containing shared claims, scoped maps, differences and provenance. Choose a measured length unit and minimize

$$
L(B)+L(T)+L(\Delta)+L(P)
\quad\text{subject to}\quad D_j(K,Z)\leq \epsilon_j \quad\text{for each }j.
$$

Use a vector of constraints. An excellent mean score must not conceal the loss of every exception. In Stage 0 require exact cell recovery. In text experiments track definitions, implication direction, witnesses, unsupported equivalences, abstention and citation errors separately. Choose thresholds before testing. Use a token budget to measure practical cost. Estimate Shannon entropy separately.

A reader with source retrieval receives extra information. Measure the closed representation first. Then report expanded tokens, index size, source storage and recovered answers separately. The [protocol](PROTOCOL.md) gives the comparisons.
