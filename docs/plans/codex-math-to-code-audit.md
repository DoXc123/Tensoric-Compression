# Audit · Codex reply on the math-to-code plan

**Audited:** `docs/plans/codex-math-to-code.md` §9 (Codex replies), 2026-12-18.
**By:** SubQ Savant 1.4, on branch `math-foldin-codex`.
**Verdict:** a strong design reply. Every quantitative claim I could reproduce is exact, and I found no
mathematical error in §9.8. The weaknesses are specification gaps that would block implementation, not
wrong conclusions.

## 1 · Method

I read the plan, then checked its claims against the code and fixtures rather than against the prose:

- `compressor.py`, `integrated.py`, `integrated_cases.py`, `examples/integrated.json`, `verify.sh`,
  `docs/V0.2.md`, `docs/FOUNDATIONS.md` §2–3.
- Ran the v0.2 layouts and scored all 1,635 oracle questions.
- Re-ran the §9.3 base probe: one extra parent `@` for each of the twelve (clock, hours, edge)
  combinations, cost-aware differential encoding, measuring the rules object, the base section and
  the support section separately.
- Re-implemented the §9.6 synthetic width experiment from its description (70 documents, ten planted
  events, seven 48-byte fields, non-overlapping windows, per-event mode with at least three
  observations, union merge, identical earlier-source options, prefix retention, 18-digit masks over
  all studies, `decode_rules` round trip). It reproduced every number in the table.
- Ran `python3 -B -S -m unittest discover -s tests -b` and `PYTHON=python3.12 sh verify.sh`.
- Checked the power-formula arithmetic and the §9.8 limits against `FOUNDATIONS.md`.

`python3` is 3.14.4 in this environment and `python3.12` is on `PATH`; both verify runs pass.

## 2 · Reproduced claims

| Claim in §9 | Result |
|---|---|
| 524 / 499 / 467 bytes for full / exact / differential, 1,635/1,635 answers | Verified on `examples/integrated.json`; matches `docs/V0.2.md` |
| Base probe: rules 154 → 129, base +42, support +38, 484 before support, 522 total | Verified for base `["return","setback",24,"<="]`; the arithmetic is 467 − 25 + 42 + 38 = 522 |
| §9.6 width table (7,971 / 7,082 / 22,611; 7,497 · 64; 7,023 · 58; 20,996 · 65) | Reproduced every entry exactly; the wide arm's rules round-trip through `decode_rules` |
| §9.2 probe table | B 96 regular yes / pilot no with proofs `[B]` / `[B,R]`; R's *stored* rule patches A while its semantic parent is B; A/D/E at 24 yes/no/yes; F 30 without notice unknown; K→B; X/Y opposite |
| Baseline 450 tests, 8 skipped | Verified |
| Power formula `(1.96+0.84)² = 7.84 ≈ 2.80²`; 32 pairs for 5/10 | Correct |

The base-probe decomposition also checks out under §9.4's byte-ownership rule: the 42 and 38 counts
include the member key, colon, value and preceding comma, and leave the braces in overhead.

## 3 · Findings

### High

**H1 · The v0.3 envelope is specified two incompatible ways.** §4 sketches
`{"v","base","support","rules","joint","unresolved"}` (dropping `layout`, `sources`, `terms`,
`amends`, `copies`, `ids`), while §9.1 says v0.3 keeps all the v0.2 source records and that a no-base
v0.3 message differs from v0.2 only in the version string. Pick one. The §9.1 version has the
stronger justification (byte comparison, `verify.sh`, incremental adoption), but it means
`unresolved` is an optional member of the v0.2 envelope, not a new envelope.

**H2 · Base IDs break the v0.2 ID-map validator.** `unpack` (`compressor.py:284-294`) requires
`set(rules) == set(terms) | set(amends)` and that the ID map covers every rule key. Bases in `rules`
violate both. §9.1 says "inconsistent ID maps" should be rejected, but the v0.3 validator must
explicitly exempt base IDs, require disjointness from source IDs, and keep the ID map source-only.
State that rule.

**H3 · Support semantics are underspecified.**
- *"Directly asserted" is ambiguous.* In the quoted example, B's stored rule is
  `["A",{"hours":168}]`, yet B counts in the event, clock and edge masks. Parent-patch inheritance
  must therefore count as assertion; only amendment/copy inheritance should not. Say so, otherwise
  support becomes route-dependent and contradicts §9.1's own invariance claim.
- *Per-field masks are a mosaic.* No single source need match the whole base. Codex flags the
  joint-witness check, but the format has no field to record it. Add a joint-witness count (or
  per-claim evidence IDs), or explicitly label the support as mosaic.
- *Amendment evidence has no home.* Codex says "track amendment evidence separately", but the
  support schema is studies-only.
- *Capped messages.* §9.6 computes masks over all 70 studies; §9.1 derives the hex width from the
  studies in the message. Recompute over retained sources. The wide arm always retains 70 in the
  table, so it does not bite there, but it is a latent inconsistency.

### Medium

**M1 · §9.2 is semantics, not an encoding.** It replaces the five overlapping labels with source,
claim key, scope, evidence IDs and value/unknown, but gives no wire shape. The WP1 envelope has no
section for assertions, protected exceptions or contradiction links. Without a minimal schema, the
authority probes cannot be implemented or tested. This is the one question (§8.2) that is answered
conceptually but not concretely.

**M2 · Meter grouping is internally inconsistent.** §9.4 puts `terms`, `amends` and `copies` in Δ,
but `support` and "evidence links" in P. `amends` is a parent+scope link, so by the same criterion it
belongs in P. As written, L(Δ|B) is inflated by source metadata. Separately, KT attribution in wire
order means L(B) pays for the first occurrence of every symbol B uses: per-section shares are
order-dependent even though the total is invariant. Keep the total as the contract and label
per-section shares with their order (or add a leave-one-out attribution).

**M3 · "Two independent agreeing sources" is not operationalized.** An amendment and its target, a
copy and its original, or two claims from one extraction are correlated. Without an independence
rule (for example, resolve to distinct original sources first), the false-merge guard can be
satisfied by two copies of one witness.

**M4 · The 8-field boundary matters.** `encode_cost_aware` silently falls back to
`encode_repeated_rules` when `len(fields) > 8` (`compressor.py:157`). WP6 uses exactly eight fields,
so its numbers are on the good path; any added field (scope, time, evidence) crosses the cutoff and
changes the experiment. Pin the field tuple or raise the cutoff.

### Low

**L1 · Tie ambiguity in the base probe.** Five of the twelve bases tie at 484 bytes: `setback 168<=`
with rules 128, and `setback 24<=`, `setback 72<=`, `notice 24<=`, `setback 24<` with rules 129–130.
The quoted 129/42/38 decomposition is one representative. Quote the tied set or a tie-break.

**L2 · Baseline budgets are not matched yet.** Boolean factorization and BM25 retrieval are
correctly listed as separate from the compressed artifact, but to be fair opponents they need the
same budget unit (bytes or tokens) and the same answer metric as the codec. "Separately billed" is
necessary, not sufficient.

**L3 · The width effect is cap-driven.** Uncapped, narrow and wide both score 10/10; the effect is
retention under a byte cap. Codex acknowledges this, but the report should always show cost at equal
answers and answers at equal bytes, and the cap should be frozen before questions are revealed (as a
test, not just a promise).

**L4 · Pilot size versus planning formula.** The pilot starts at 30 paired seeds, while the stated
5-point/10-point example needs 32. That is defensible if 30 is only for estimating the SD, but say
so. The `max(20, …)` floor is a guard, not a derived requirement.

## 4 · Recommendation

Adopt §9 as the design of record, with §9.7's ordering (meter → flat base/decoder → closed reader →
width controls). Before coding, pin three things in one short follow-up:

1. the v0.3 envelope, as a v0.2 superset;
2. the support record, with joint witnesses, amendment evidence and retained-source recomputation;
3. a minimal wire schema for §9.2's semantic records.

The rest is implementable as written.
