# Tensoric Compression · Engine architecture

**Target design · 18 December 2026.** [Vision](VISION.md) defines the goal.
[System overview](system/OVERVIEW.md) describes the running code. [v0.3](V0.3.md)
defines the proposed interchange format. The existing [v0.2 codec](V0.2.md) remains frozen.

The engine takes an immutable collection of passages and writes a global context for questions
it has never seen. A large-context LLM discovers which local concepts correspond, writes the
common account and identifies what must remain local. The encoder has to demonstrate where
each assertion came from and recover each retained source's version. A reader can then ask
what follows in one framework, what transfers to another and where the evidence runs out.

**The unit of preservation is a distinction that changes an answer.** For example, two
studies may share a deadline and use different names. A third may reuse one of those names
for an entirely different outcome. A fourth may disagree only for the pilot cohort. The
engine must preserve all three relationships even when the shortest way to store two of
the records is an alias.

## 1 · System boundary

```mermaid
flowchart TD
    S["Immutable archive and source spans"] --> E["1 · LLM extracts local frames"]
    E --> X["2 · Sparse claims and dependencies"]
    X --> V["3 · Overlapping perspectives"]
    V --> T["4 · LLM proposes scoped translations"]
    T --> G["Check domains, evidence and counterexamples"]
    G --> B["5 · LLM writes a shared account and local differences"]
    S --> B
    B --> C["Compile complete alternatives and measure cost"]
    X --> C
    C --> D["6 · Decode, compare and check cycles"]
    D -->|failed distinction| C
    D -->|verified| Z["7 · Frozen global context"]
    Z --> R["Closed reader"]
    Q["Question"] --> R
    R --> A["Answer, scope, proofs and uncertainty"]
    R -->|explicit expansion| H["Retrieve cited evidence"]
    S --> H
    H --> Y["Expanded answer and additional cost"]
```

There are three boundaries.

- **Discovery.** The builder sees source material, the representational grammar and a budget.
  It gets no intended alignments, exception list, target questions or answer key. The LLM owns
  extraction, the proposed translations, the synthesized definitions, the choice of shared
  structure and the explanation of differences. Saving these decisions permits replay.
- **Compilation.** Deterministic code checks references and finite implications, materializes
  deltas, tries storage routes and prices the resulting artifact. It can disprove a proposed
  equivalence with a witness. Verifying a quotation's location alone cannot certify entailment.
- **Reading.** The closed reader receives the frozen bytes, the public grammar and a question.
  Archive access is a separate capability. The build journal, model transcripts, dictionaries,
  candidate lists and temporary indexes cannot supply missing facts at read time.

The first model layer spans extraction through synthesis. Its context limit is a parameter of
the **same model** at the calls that see the original material. The reader's context, the
builder's visible source window and the final artifact budget are distinct limits.

## 2 · Objects the engine preserves

For archive snapshot A, let K be the accepted, evidence-linked local knowledge extracted
from A. Keep K immutable while trying representations. Let R be the retained source set and
Kᵣ its projection, including the dependency closure of retained facts. Let Z be the artifact.

| Object | Content | Invariant |
|---|---|---|
| B | LLM-written common definitions, propositions and reusable templates | Every shared assertion has a scoped proof. A storage template can be a mosaic. |
| T | Partial translations between local predicates | Each direction has an explicit domain, image and evidence. |
| Δ | Per-source bindings, local values, amendments, exceptions and disagreements | Reconstruct the local interpretation even if a different source supplied the storage parent. |
| J | Relations whose answers depend on combinations | Preserve variable identities, argument order and admissible tuples. |
| U | Unknowns, alternative interpretations and unsupported translations | Keep the ambiguity, its reason and evidence. |
| P | Source identities, lineage, support and spans | Every proof terminates in retained original evidence. |

The first engineering contract is exact on Kᵣ. Define `expand` as resolving aliases, edits,
local bindings and evidence references while retaining scopes, joint constraints, conflicts
and unknowns. Then require

$$
\operatorname{expand}(\operatorname{decode}(Z)) = \operatorname{normalize}(K_R).
$$

Compare canonical records with stable source IDs. Derived cross-source links are checked
against their own accepted proposal records. Run this equality against the pre-compression
snapshot, never against a second expansion of the writer's output. Equality says nothing
about whether extraction missed something in A. Keep extraction uncertainty, deliberate
coverage limits and codec errors distinguishable.

The conceptual decomposition is shared + local + exceptions + unresolved, with explicit
joint constraints. These are typed records. There is no assumed vector addition, numerical
rank, conditional independence given B or numerical estimate of partial information
decomposition. [Foundations](FOUNDATIONS.md) gives the underlying comparison domains.

## 3 · Stages 1–2 · Local knowledge and the sparse tensor

### Source identity and local extraction

Freeze the archive digest before chunking. A span is a stable source ID and a half-open
UTF-8 byte interval in its immutable text. A window is a view over spans. Reading a passage
in two windows never creates two sources. Preserve original IDs across edits by addressing
a revision with its archive digest. A copy points to its original. An amendment identifies
the authority it modifies and the precise domain in which it applies.

For every passage the LLM produces local definitions, observations, qualifiers, dependencies,
candidate exceptions and unresolved readings. A local definition includes its frame, local
term, operational predicate, units, clock, measurement method, population and validity
conditions where applicable. Keep the text location for each assertion. Keep labels separate
from operational definitions. Record an explicit unresolved item when the grammar cannot
represent an interpretation faithfully.

Reject malformed output, unknown source IDs and invalid spans before indexing. A failed
extraction leaves a visible gap in the build record. Never silently turn it into a negative
observation. Save the original proposal and the reason for every change in the build journal.

### Tensor coordinates

Use a sparse multimap backed by dictionaries. Each entry holds claim IDs, so simultaneous
contradictory claims survive insertion. A coordinate can be projected along any axis.

```text
X[concept, frame, time_cell, evidence, relationship] -> set of claim IDs
claim ID -> (local term, predicate, scope, value or unknown, proof, qualifiers)
relationship -> (kind, ordered argument IDs, admissible tuples, proof)
```

Initially `concept` is source-local. Alignment adds an index from qualified local concepts
to proposed shared concepts. It never erases a local key. A frame identifies the theory
or operational framework. A time cell includes its origin and boundary convention.
Evidence identifies the observation or passage, so two observations from the same
source can remain distinct. A unary assertion has a distinguished unary relationship.
When the data contain episodes, retain their IDs in the scope.

Distinguish out of domain, in domain but unobserved, explicit unknown, observed false and
observed true. Maintain the domain and observation masks independently of truth values.
A missing sparse key by itself cannot answer a question. Store an explicit scope or an
unresolved record whenever omitting that distinction would change an answer.

## 4 · Stages 3–4 · Discover overlaps and transport meaning

Build indexes by local term, operational definition, event, population, time, evidence,
dependency role and revision history. The same source can occur in many views. The LLM
compares original spans across views and proposes both same-name/different-definition
and different-name/same-definition pairs. A view proposes work. It grants no substitution.

For a proposed edge between frames f and g, specify the common domain S, the local
predicates and the two restrictions into a common vocabulary.

$$
V_f \xrightarrow{\rho_f} W_{fg} \xleftarrow{\rho_g} V_g,
\qquad T_{fg}:D_{fg}\subseteq V_f\to\mathcal P(V_g).
$$

A restriction projects or renames supported coordinates. A translation returns a set of
possible target values. Refine overlapping scopes into disjoint cells at every relevant
boundary, including singleton endpoints. Incompatible clocks, units or follow-up rules
need an evidenced conversion or an unresolved edge. Keep left and right implication,
equivalence, partial overlap, distinctness and unresolved separate.

**A running example.** For complete observations with the same clock, A means return by
hour 24 and B means return by hour 168. A positive in A maps to `{yes}` in B. A negative
maps to `{yes,no}`. Hour 48 disproves equivalence. If B's pilot amendment changes 168 to
72, recompute the relation on that cell. At hour 96 the regular and pilot answers differ.
A label match to C's goal-retention predicate supplies no time conversion at all.

### Agreement and disagreement

1. Restrict on the declared cells. For binary claims, represent known values by singleton
   sets and explicit unknown by `{0,1}`. Preserve the original observation status.
2. On independent cells, intersect the comparable sets. An empty intersection yields a
   conflict with both witnesses. A singleton yields a possible common value. Only explicit
   matching assertions support it. All unknown remains unknown.
3. For coupled predicates, join allowed tuples on their shared coordinates. Project only
   after checking simultaneous feasibility. Two local marginals can agree while the complete
   tuples disagree. If reasoning exceeds the available domain or resource bound, retain
   the factor and return unresolved.
4. A shared assertion needs agreement from at least two distinct original source roots over
   its entire claimed scope. Collapse copies, revisions and repeated extractions first.
   Count this as provenance diversity. Statistical independence does not follow.
5. Search for a separating witness at boundaries and in independently varying dimensions.
   An exhaustive check on a declared finite universe or a predicate proof can establish
   equivalence there. An unsuccessful heuristic search leaves the proposal unproved.

The result is a **partial common section** over justified overlaps. A dispute elsewhere
stays visible. A template assembled from individually supported fields has no right to
assert their conjunction. The [wire contract](V0.3.md) makes these two cases distinguishable.

## 5 · Stage 5 · Write and compile the common account

### The LLM's output

Give the writer the local frames, original supporting passages, candidate correspondences,
counterexamples and surviving alternatives. Ask for an operational definition in the common
vocabulary, its scope, member claims, the mapping back to each local meaning, proposed
overrides, protected exceptions and dependencies. A shared proposition can use wording
that occurs in no source. A source may bind to several shared propositions.

Each proposed binding is a claim about a specific source. Materialize it in that source's
frame and compare it with K. If translation erases a distinction, add the residual that
restores it or leave the local assertion literal. If the writer discovers a new fact or
changes an interpretation, send it back through evidence review and version K before
compiling again. The writer cannot redefine its reconstruction target.

### Two distinct graphs

| Graph | Edge means | Permitted operation |
|---|---|---|
| Meaning and evidence | This assertion holds here, is supported by these spans, or follows under this scoped map | Infer only within an authorized domain. Retain all essential proof IDs. |
| Storage | Recover the child by reading this parent and applying these edits | Copy values. Never copy authority, scope of application or a vote. |

For instance, v0.2 stores R as a patch against A. R legally changes B for the pilot
cohort. The pilot proof is B and R even if the encoder chooses a synthesized template
tomorrow. A source alias can carry a distinct local term and its own evidence.

The semantic writer and storage search are separate interfaces. A replayed LLM output
can exercise the same compiler. A field mode, an existing source and a manually supplied
alignment exercise the machinery only. Record the writer identity, proposal hash and
accepted subset, including an empty subset. A fallback with no surviving synthesis must
be visible as such.

### Objective and selection

For fixed Kᵣ, choose the shortest admissible encoding under the selected unit u.

$$
L_u(Z)=L_u(H)+L_u(B)+L_u(T)+L_u(\Delta)+L_u(J)+L_u(U)+L_u(P).
$$

H is framing. For bytes, the [ownership table](V0.3.md#7-accounting) partitions every
byte exactly once. For nonadditive units use the full serialization as the objective.
A source delta may depend on already decoded sources as well as B. The shorthand
`L(Δᵢ | B)` must include its actual route and edits.

For any later lossy policy, minimize this length subject to a separate bound
`Dⱼ(K, Z) ≤ εⱼ` for each kind of distortion. The admissibility checks have distinct
objects to compare.

| Distortion | Distinction at risk |
|---|---|
| Factual | An observed value or endpoint changes. |
| Relational | A dependency, direction or argument disappears. |
| Definitional | Two local operational definitions become interchangeable. |
| Contextual | A qualification escapes its population, time or scope. |
| Epistemic | Unknown, contested or inferred material becomes asserted fact. |
| Theoretical | A statement changes framework or loses an assumption needed there. |
| Inferential | The reconstructed premises license a different conclusion. |

Keep a separate obligation for each protected exception. No aggregate score cancels
one of these obligations. During construction use only source-derived checks. A future
question can reveal an additional loss that was invisible to the compiler.

```text
freeze retained records and dependencies
validate candidate meanings against local records and evidence
compile a complete candidate with no optional templates
for each proposed change to the base set
    allocate IDs and regenerate support on the retained records
    choose legal storage routes and encode every required section
    decode and compare against the frozen target
    discard invalid candidates, then compare full costs
keep the shortest valid alternative, preferring fewer bases on ties
```

Compare equivalent semantic content. If a body is inlined, preserve the accepted
correspondence and its evidence. Never buy a cheaper message by silently deleting a
meaning, a protected exception, a proof or a dependency. A general semantic abstraction
may be required even when its optional storage template saves nothing.

For fixed IDs, fixed support and a fixed parent order, byte costs of independent rule
nodes can be minimized separately. Opening a base changes several nodes and has a fixed
cost. Use full re-encoding for additions, removals and swaps. Enumeration over a small
candidate set can certify that restricted optimum. Greedy search alone cannot. A token
counter can change its segmentation across boundaries, so byte-local choices confer no
token optimality.

An optional cap changes the retention problem. Freeze the cap, unit and retention policy
before access to questions. Retain complete dependency groups, including the source,
applicable amendments, protected differences, conflicting evidence and needed joint
arguments. Rebuild IDs, routes and support after each change. If a mandatory group cannot
fit, report infeasibility. Report omissions separately from unknown observations.

## 6 · Stage 6 · Verification and failure handling

| Check | Failure handling |
|---|---|
| Grammar, schema, identities, span bounds and archive binding | Reject malformed input. Validate the archive digest and text offsets when the archive is available. |
| Reconstructed records, including local labels, scope, proofs and joint tuples | Restore a literal or missing residual and reprice. Reject the candidate if equality still fails. |
| Claimed shared meaning contradicts a covered source | Split the scope, retain the counterexample and withdraw the unsupported binding. |
| Repeated source, copy or amendment counted as a second witness | Collapse lineage and recompute support. Demote unsupported shared assertions. |
| Unsupported conversion or inconsistent paths | Preserve local readings and mark transport unresolved. |
| Invalid final bytes, dangling dependency or missing protected record | Do not publish the artifact. Surface the offending IDs and reason. |

For a path, compose relations by union of reachable values. Track undefined branches
separately. A partially undefined path cannot yield a certain answer by dropping those
branches. For a round trip record the defined fraction, exact singleton returns among
defined inputs, ambiguous images and distinct input pairs with identical nonempty images.
Save a witness and the residual needed to separate each lost pair. Compare direct and
indirect paths only over common domains.

An inverse renaming should round-trip. Projection can merge a pair. A wrong permutation
and its inverse also round-trip, so check intermediate meanings against independent anchors.
A cycle is diagnostic. It cannot certify interpretation.

Retries must have a finite candidate set or explicit bound. A rejected optimization
falls back to the last verified representation if it fits. No automatic model retry is
implied. A build receipt binds the input digest, policy, model and replay identity, coverage,
artifact hash, measured costs and validation results. Anything needed for reading must
also be in the artifact.

## 7 · Stage 7 · Closed answers and contextualized retrieval

The reader resolves a source, local predicate and query scope before evaluating any
common structure. It applies scoped amendments, protected differences and unresolved
records, then uses only justified translations and joint constraints. For a finite
predicate, return a definite value only when every compatible interpretation agrees.

```text
Query  = (operation, source or source set, predicate or argument IDs, scope, inputs)
Answer = (status, value, effective scope, source IDs, evidence spans,
          applied claim and map IDs, alternatives or missing condition)
status = answered | unknown | conflict | missing | out_of_scope
```

A cross-source conflict does not erase the individual answers. A global question must
show both positions. A source that was omitted cannot inherit an answer from B. A copy
lookup reports lineage. The reader can explain why a condition changes an answer by
returning the effective rule and its witness. An optional language model can render this
proof in prose without supplying new premises.

The deterministic operations are definition lookup, evaluation of a known predicate,
scoped relation lookup, projection of admissible tuples and evidence lookup. A free-text
question may be translated into these operations, with ambiguous interpretations returned
to the caller. A novel string naming a predicate does not install an evaluator. The
reader can quote a definition it cannot execute and mark any unsupported inference unknown.

Expansion starts from a frozen closed result. Follow unresolved conditions, evidence IDs
and neighboring scoped relationships to select passages. Verify the archive digest and
span before use. Save the expanded answer alongside the closed one with extra evidence,
index and token costs. Stale or missing evidence leaves the closed answer intact.

## 8 · Collections beyond one context window

Partition the immutable snapshot into overlapping views with stable source coordinates.
Keep local accounts, anchor spans, open conflicts and candidate maps. Index by operational
features and relationships as well as terms. Reuse an identical claim ID for an overlapping
read of the same assertion. Competing extractions of that assertion remain alternatives.

A merge is another synthesis pass. The LLM sees neighboring accounts and can reopen
the original passages behind ambiguous links within its context allowance. Reconcile
scopes, compose only justified maps and recheck all affected local records. Preserve
cross-window dependencies and unresolved edges. Flatten the accepted result into one
base namespace. The decoder never needs a hierarchy of previous drafts.

When a source changes, invalidate its claims, all dependent supports and incident maps,
factors and bindings. Recompute the affected closure, reprice the artifact and publish
a new snapshot only after validation. If compact IDs or mask positions shift, regenerate
them globally. Raw text remains available for audit without becoming implicit reader state.

## 9 · Implementation boundaries

| Proposed interface | Responsibility | Existing seam |
|---|---|---|
| `extract(snapshot, view) → local records` | LLM or recorded response, schema and span checks | [savant_compressor.py](../savant_compressor.py) handles a limited extraction grammar |
| `index(records) → tensor, views` | Sparse coordinates, lineage and overlapping projections | [compressor.perspectives](../compressor.py) supplies structured views |
| `align(views, proposals) → maps, witnesses, open issues` | Restrictions, transport and compatibility | [integrated.py](../integrated.py) searches deadline counterexamples |
| `synthesize(records, maps, spans) → proposals` | LLM-written common definitions and scoped bindings | New writer boundary, saved responses usable offline |
| `compile(records, proposals, policy) → bytes, receipt` | v0.3 validator, optional flat bases, cost and coverage | [compressor.py](../compressor.py) provides wire, patch and rule primitives |
| `verify(bytes, target) → findings` | Independent expansion, exact reconstruction and consistency | [integrated_cases.py](../integrated_cases.py) supplies an independent structured oracle |
| `read(bytes, question) → answer` | Closed reasoning and evidence | [compressor.Reader](../compressor.py) handles v0.2 |
| `expand_evidence(answer, archive, allowance) → expanded answer` | Explicitly billed retrieval | [retrieval_archive.py](../retrieval_archive.py) provides a scoped retrieval precedent |

Implement the meter, flat base codec and closed reader before connecting discovery.
Keep the public Python 3.12 core offline and standard-library compatible. The
[handoff](plans/codex-math-to-code.md) and [audit](plans/codex-math-to-code-audit.md)
record design history. Experimental configurations and performance claims are separate.

## 10 · Meaning checks before publication

For each deadline, freeze the **event, clock origin, unit and endpoint convention** in the
operational key. Keep cohort, jurisdiction or time scope, value or unknown, authority,
local term and evidence alongside it. A base may compress this tuple. Its prose cannot
override a field. Render a deadline only after applying local edits. When a base embeds
a literal threshold or scope that conflicts with the effective record, restore the local
definition and reprice. If the source itself has two applicable meanings, return the
ambiguity and ask which event or clock was intended.

The [source control](../grounding.py) reconstructs the target from full template clauses
and checks it against the decoded artifact. This tests a bounded grammar. General prose
still requires independent evidence review before accepting a new operational key.
[Transport](../transport.py) checks directional images on the applicable scope, records
boundary witnesses and keeps undefined branches visible. A reversible but wrong permutation
requires an independent intermediate anchor. [Joint projection](../factors.py) preserves
argument order and joins compatible tuples before projection, returning unknown on budget
exhaustion. The [capacity results](CAPACITY.md) separate this machinery from model evidence.

## 11 · What v0.5 implements

[engine.py](../engine.py) and [frames.py](../frames.py) are the first general path through stages 2 to 7, for flat
records from any source with a witness that can observe them. The [codebase trial](CODEBASE.md) is the first use. It has
two exploratory live runs.

| Interface in section 9 | v0.5 | Still missing |
|---|---|---|
| `extract` | [codebase/corpus.py](../codebase/corpus.py) copies facts from code without a model | Prose extraction into the same records |
| `index` | A member × call table for each written frame | Frame, time and evidence axes |
| `align` | Forms map shared arguments into each member. Boundary search, chain closure and round trips test them | Scoped domains beyond "defined or not" |
| `synthesize` | Writer and join requests in [codebase/trial.py](../codebase/trial.py) | Enough repeated runs to compare context sizes |
| `compile` | Shared results once, departures per member, joint tables whole, then the cheapest record route | A proof of optimality, token costs |
| `verify` | Every candidate is decoded and compared with the frozen table and records. Tests add a second decoder that shares no code | Lineage of edited copies |
| `read`, `expand_evidence` | `Reader` answers `record`, `returns`, `compare` and `combined` from the artifact alone | Derivation across several frames |

This is section 4's common vocabulary W made concrete: the shared calls are W and each form is a map out of it, so n
members need n maps, not n² pairs. Meaning and storage stay separate graphs. The writer never supplies a result. v0.2 and
v0.3 messages are unchanged.
