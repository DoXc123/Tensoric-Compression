"""Question-blind compression of synthetic multi-site study protocols."""
from __future__ import annotations

from collections import defaultdict
from itertools import product
import json
from random import Random
import re

from compressor import wire
from supervisor.contracts import sha256_hex

# Each criterion has two mutually exclusive values. The registration and site
# descriptions use different vocabulary and independent clause order.
CRITERIA = (
    (("first visit", "no earlier visit"), ("repeat visit", "visited before")),
    (("under 18", "age below eighteen"), ("at least 18", "eighteen or older")),
    (("off campus", "outside the campus"), ("on campus", "within campus grounds")),
    (("solo work", "working alone"), ("group work", "working in a team")),
    (("morning start", "began before noon"), ("later start", "began at noon or later")),
    (("unassisted", "without a hint"), ("assisted", "received a hint")),
)
HOURS = (12, 24, 36, 48, 60, 72)
CAPS = (2000, 4000, 8000, 16000, 32000)


def line(row):
    return wire(row).decode() + "\n"


def describe(bits, side, rng):
    terms = [axis[value][side] for axis, value in zip(CRITERIA, bits, strict=True)]
    rng.shuffle(terms)
    return ", ".join(terms)


def corpus(seed, studies):
    """Return public documents and a separate evaluator key. No probe selection here."""
    rng = Random(seed)
    ids = iter(rng.sample(range(100000, 1000000), studies * 85))
    scopes = list(product((0, 1), repeat=len(CRITERIA)))
    documents, routes, notes, reports, key = [], [], [], [], {}
    for _ in range(studies):
        charter, bridge, alias, site = [next(ids) for _ in range(4)]
        scope = rng.choice(scopes)
        base = rng.choice(HOURS)
        documents.append([charter, "study", alias, describe(scope, 0, rng), base])
        # Site labels have no universal meaning. A calibration visit anchors
        # the two local shifts. Its clock time is independent of the target.
        note = next(ids)
        first = rng.choice(("cedar", "maple"))
        second = "cedar" if first == "maple" else "maple"
        observed = rng.randrange(7, 18)
        tag = first if observed < 12 else second
        notes.append([note, "calibration", site,
                      f"A {tag} session began at {observed:02d}:{rng.randrange(60):02d} local time."])
        routes.append([bridge, "routing", alias, site])
        required = []
        # Conflict frequency and deadline distribution are the same for target
        # and distractor populations. Neither duplicates nor ties reveal the key.
        conflicts = rng.sample(scopes, 16)
        for candidate in scopes:
            hours = rng.choice(HOURS)
            values = [hours]
            if candidate in conflicts:
                values.append(rng.choice([h for h in HOURS if h != hours]))
            for value in values:
                ref = next(ids)
                words = describe(candidate, 1, rng)
                words = words.replace("began before noon", first)
                words = words.replace("began at noon or later", second)
                reports.append([ref, "pilot", site, words, value])
                if candidate == scope:
                    required.append(ref)
            if candidate == scope:
                active = None if len(values) > 1 else hours
        key[charter] = [bridge, note, sorted(required), base, active]
    for part in (documents, routes, notes, reports):
        rng.shuffle(part)
    # Keep each site ledger together. All three routing tables arrive first.
    reports.sort(key=lambda r: r[2])
    return documents + routes + notes + reports, key


def index(records):
    """Join only public routing IDs. Keep all competing scopes."""
    charters = {r[0]: r for r in records if r[1] == "study"}
    routes = {r[2]: r for r in records if r[1] == "routing"}
    notes = {r[2]: r for r in records if r[1] == "calibration"}
    candidates = defaultdict(list)
    for r in records:
        if r[1] == "pilot":
            candidates[r[2]].append(r)
    result = {}
    for k, study in charters.items():
        route = routes[study[2]]
        site = route[3]
        result[k] = (study, route, notes[site], candidates[site])
    return result


def retrieve(group, count, allowance, mode):
    """Read linked evidence in ranked order, charging the charter and route too."""
    study, route, note, reports = group
    aliases = {a: b for axis in CRITERIA for a, b in axis}
    query = study[3].split(", ")
    if mode not in ("lexical", "glossary", "calibrated"):
        raise ValueError("unknown retrieval mode")
    if mode == "calibrated":
        label, start = re.search(r"A (\w+) session began at (\d+)", note[3]).groups()
        other = "cedar" if label == "maple" else "maple"
        aliases["morning start"], aliases["later start"] = (
            (label, other) if int(start) < 12 else (other, label))
    if mode in ("glossary", "calibrated"):
        terms = {aliases.get(t, t) for t in query}
        def rank(r):
            return len(terms.intersection(r[3].split(", ")))
    else:
        words = set(re.findall(r"\w+", study[3]))
        def rank(r):
            return len(words.intersection(re.findall(r"\w+", r[3])))
    used = count(line(study)) + count(line(route)) + count(line(note))
    if used > allowance:
        return [], 0
    # Break ties by first population in source order. Retain all reports
    # for that population, including conflicts. Ranking sees the entire site.
    target = set(max(reports, key=rank)[3].split(", "))
    hits = []
    for row in reports:
        if set(row[3].split(", ")) != target:
            continue
        cost = count(line(row))
        if used + cost > allowance:
            return [], used
        used += cost
        hits.append(row[0])
    return sorted(hits), used


def resolve(groups, selections):
    """Only links observable in the sources are admissible. No access to gold."""
    claims = {}
    for study, ids in selections.items():
        charter, bridge, note, candidates = groups[study]
        pool = {r[0]: r for r in candidates}
        if not ids or len(ids) != len(set(ids)) or not set(ids) <= pool.keys():
            continue
        values = {pool[k][4] for k in ids}
        claims[study] = [bridge[0], note[0], sorted(ids), charter[4],
                         next(iter(values)) if len(values) == 1 else None]
    return claims


def pack(claims, cap, count, codec):
    """Question-independent prefix of complete evidence chains. Never trim a conflict."""
    if codec not in ("plain", "tensoric"):
        raise ValueError("unknown codec")
    header = line({"version": 1, "codec": codec, "unit": "hours", "event": "return",
                   "clock": "start", "edge": "<=", "conflict": None,
                   "columns": ["study", "route", "calibration", "reports", "regular", "pilot"]})
    used = count(header)
    if used > cap:
        raise ValueError("header exceeds cap")
    parts = [header]
    for k in sorted(claims):
        route, note, refs, base, pilot = claims[k]
        row = [k, route, note, refs, base, pilot]
        if codec == "tensoric" and base == pilot:
            row.pop()  # An absent edit inherits the regular threshold. Null never does.
        text = line(row)
        size = count(text)
        if used + size > cap:
            break
        parts.append(text)
        used += size
    artifact = "".join(parts)
    if count(artifact) != used:
        raise ValueError("non-additive tokenizer at record boundary")
    return artifact


def decode(artifact):
    header, *rows = map(json.loads, artifact.splitlines())
    out = {}
    for row in rows:
        if header["codec"] == "tensoric" and len(row) == 5:
            row.append(row[4])
        k, route, note, refs, base, pilot = row
        if k in out:
            raise ValueError("duplicate study")
        out[k] = [route, note, refs, base, pilot]
    return out


def probes(key, seed):
    """Release paired pilot and regular boundary cases only after freezing artifacts."""
    rng = Random(seed)
    for k in sorted(key):
        _, _, _, base, pilot = key[k]
        pivot = base if pilot is None else min(base, pilot)
        # One witness between thresholds plus a positive regular control.
        hour = pivot + rng.randint(1, abs(base - pilot) if pilot not in (base, None) else 1)
        yield k, (hour, base)


def answers(claim, times):
    _, _, _, base, pilot = claim
    return [(t <= base, None if pilot is None else t <= pilot) for t in times]


def grade(key, predictions, seed):
    passed, wrong_links, wrong_answers, false_equal, unknowns = [], 0, 0, 0, 0
    for k, times in probes(key, seed):
        expected, got = key[k], predictions.get(k)
        if got is None:
            continue
        if expected[3] != expected[4] and got[3] == got[4]:
            false_equal += 1
        if got[:3] != expected[:3]:
            wrong_links += 1
        elif answers(got, times) != answers(expected, times) or got[3:] != expected[3:]:
            wrong_answers += 1
        else:
            passed.append(k)
            unknowns += expected[4] is None
    good = set(passed)
    changes = {k for k, row in key.items() if row[4] not in (None, row[3])}
    return dict(total=len(key), passed=len(good), missing=len(key.keys() - predictions.keys()),
                wrong_links=wrong_links, wrong_answers=wrong_answers,
                false_equal=false_equal, conflicts=sum(v[4] is None for v in key.values()),
                conflicts_passed=unknowns, changes=len(changes), changes_passed=len(changes & good),
                distortion=1 - len(good) / len(key), passed_ids=passed)


def freeze(claims, count):
    result = {}
    for codec in ("plain", "tensoric"):
        for cap in CAPS:
            artifact = pack(claims, cap, count, codec)
            kept = sorted(claims)[:len(artifact.splitlines()) - 1]
            if decode(artifact) != {k: claims[k] for k in kept}:
                raise ValueError("round trip failed")
            result[f"{codec}-{cap}"] = (sha256_hex(artifact.encode()), artifact)
    return result
