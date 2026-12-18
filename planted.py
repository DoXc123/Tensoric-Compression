"""Seeded planted corpus for the thin-slice live experiments (docs/EXPERIMENTS.md §2.1).

Each concept is one operational measure: an event counted from an anchor, with a deadline
in hours. Several reports state it under different local labels (jangle). Some labels are
reused for different measures (jingle). Concepts carry a pilot-cohort exception, a
conflict, an explicit unknown or nothing special. Some reports are verbatim reprints
(lineage), and two reports state a joint (XOR / AND) rule. Concepts are placed so their
reports fall inside one 2-report window (near), one 8-report window (mid) or only the
full corpus (far). Questions are generated from ground truth only.
"""
import json
import random
import sys

SLOTS = 40
WINDOWS = (2, 8, SLOTS)
FILL = (24, 36)  # filler sentences per report; sets corpus size

EVENTS = {
    "task": {"desc": ["the participant picks the interrupted task back up",
                      "work on the dropped task restarts",
                      "the participant resumes the task they had abandoned"],
             "labels": ["return", "resumption", "task restart", "re-engagement"]},
    "goal": {"desc": ["the participant restates the original goal to their coach",
                      "the original goal is formally reaffirmed",
                      "the participant renews their commitment to the first goal"],
             "labels": ["recommitment", "goal renewal", "reaffirmation", "return"]},
    "clinic": {"desc": ["the participant attends the clinic in person",
                        "an in-person clinic visit takes place",
                        "the participant physically comes back to the clinic"],
               "labels": ["clinic visit", "return", "follow-up", "attendance"]},
    "diary": {"desc": ["the weekly diary is submitted",
                       "the participant hands in their weekly journal",
                       "a completed weekly diary reaches the study team"],
              "labels": ["diary submission", "journal return", "check-in", "weekly entry"]},
    "coach": {"desc": ["the participant replies to the coach's message",
                       "a reply to the coach arrives from the participant",
                       "the participant answers the coach's outreach"],
              "labels": ["coach contact", "check-in", "outreach reply", "follow-up"]},
    "walk": {"desc": ["the participant completes a walk of at least twenty minutes",
                      "a walk of twenty minutes or more is logged",
                      "the participant records a walk lasting at least twenty minutes"],
             "labels": ["activity restart", "walk resumption", "re-engagement", "step recovery"]},
}
ANCHORS = {
    "setback": ["a setback", "the reported lapse", "a slip"],
    "missed": ["a missed session", "a no-show", "a skipped appointment"],
    "enrol": ["enrolment", "the intake visit", "the baseline visit"],
}
HOURS = {24: ["24 hours", "one day", "a full day"], 48: ["48 hours", "two days"],
         72: ["72 hours", "three days"], 168: ["168 hours", "one week", "seven days"]}
TYPES = ("plain", "exception", "conflict", "unknown")
PLACES = ("near", "mid", "far")

SITES = ["Northgate", "Riverside", "Elm Park", "Harbourview", "Millbrook", "Stonebridge",
         "Westfield", "Ashford", "Kingsway", "Lakeside", "Fernhill", "Oakmere"]
FILLER = [
    "The {site} team enrolled {n} participants between {m1} and {m2}.",
    "Sessions at {site} lasted {mins} minutes and were led by {staff} trained facilitators.",
    "Reminder messages were sent {rem} hours before each scheduled session.",
    "Data were entered twice by independent clerks and reconciled weekly.",
    "The ethics board approved the protocol amendment in {m1}.",
    "Participants received a printed workbook of {pages} pages at the first visit.",
    "Attendance at the optional group evenings averaged {pct} percent.",
    "Facilitators met every {days} days to review fidelity checklists.",
    "The report uses the site's own vocabulary throughout, which other sites may not share.",
    "Questionnaires were scored by a staff member blind to cohort allocation.",
    "Transport vouchers worth {euros} euros were offered for in-person visits.",
    "A {n2}-person advisory panel of former participants reviewed the materials.",
    "Withdrawals were recorded with a reason code from a fixed list of {codes} codes.",
    "Weekend sessions were added after {m2} because of demand from working participants.",
    "Staff turnover at {site} was {pct} percent over the year, mostly among part-time coaches.",
    "The steering group asked for a second fidelity audit in {m2}, which found {codes} minor deviations.",
    "Participants could phone a help line staffed {days} hours a week by research assistants.",
    "Printed materials were translated into {staff} languages for the {site} catchment area.",
    "Of the {n} people screened, {n2} declined because of travel distance.",
    "Coaches logged each contact in a shared spreadsheet that was locked every {days} days.",
    "The {site} room used for sessions seated {n2} people and had step-free access.",
    "An external monitor visited {site} in {m1} and reviewed {pages} case files.",
    "Session handouts were revised after feedback from {n2} participants in {m1}.",
    "Text reminders were limited to {staff} per week to avoid message fatigue.",
    "Parking at {site} was free for participants during session hours.",
    "Facilitator notes were coded by two reviewers with {pct} percent initial agreement.",
]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def _filler(rng, site, count):
    out = []
    for template in [rng.choice(FILLER) for _ in range(count)]:
        out.append(template.format(
            site=site, n=rng.randint(40, 400), m1=rng.choice(MONTHS), m2=rng.choice(MONTHS),
            mins=rng.choice([30, 45, 60, 90]), staff=rng.randint(2, 9),
            rem=rng.choice([2, 6, 12, 36]), pages=rng.randint(20, 90),
            pct=rng.randint(20, 85), days=rng.choice([7, 10, 14]),
            euros=rng.choice([5, 10, 15]), n2=rng.randint(4, 12), codes=rng.randint(6, 15)))
    return out


def _positions(rng, place, used):
    """Slots for one concept's reports: inside a 2-window, an 8-window, or neither."""
    for _ in range(1000):
        if place == "near":
            j = rng.randrange(SLOTS // 2)
            pos = [2 * j, 2 * j + 1]
        elif place == "mid":
            b = rng.randrange(SLOTS // 8)
            pos = [8 * b + 2 * k for k in sorted(rng.sample(range(4), 3))]
            pos = [p + rng.randrange(2) for p in pos]
        else:
            p = rng.randrange(SLOTS - 26)
            pos = [p, p + 13, p + 26]
        if all(len(used.get(q, ())) < 2 for q in pos):
            return pos
    raise RuntimeError("could not place concept")


def window_of(pos, k):
    return pos // k


def generate(seed):
    rng = random.Random(seed)
    combos = [(e, a) for e in EVENTS for a in ANCHORS]
    rng.shuffle(combos)
    plan = [(PLACES[i // 4], TYPES[i % 4]) for i in range(12)]
    used = {}  # slot -> list of mention dicts
    concepts = []
    for cid, ((event, anchor), (place, kind)) in enumerate(zip(combos, plan)):
        pos = _positions(rng, place, used)
        regular = rng.choice(list(HOURS))
        labels = rng.sample(EVENTS[event]["labels"], len(pos))
        others = [h for h in HOURS if h != regular]
        special = rng.randrange(len(pos))
        sources = []
        for i, (p, label) in enumerate(zip(pos, labels)):
            if kind == "plain":
                pilot = ("same", regular)
            elif kind == "exception":
                pilot = ("value", rng.choice(others)) if i == special else ("none", None)
            elif kind == "conflict":
                if i == special:
                    pilot = ("value", rng.choice(others))
                elif i == (special + 1) % len(pos):
                    pilot = ("same", regular)
                else:
                    pilot = ("none", None)
            else:
                pilot = ("unknown", None) if i == special else ("none", None)
            m = {"concept": cid, "slot": p, "label": label, "pilot": pilot}
            used.setdefault(p, []).append(m)
            sources.append(m)
        concepts.append({"id": cid, "event": event, "anchor": anchor, "place": place,
                         "type": kind, "regular": regular, "sources": sources,
                         "special": special})
    names = [f"R{(seed * 7919 + i * 104729) % 9000 + 1000:04d}" for i in range(SLOTS)]
    assert len(set(names)) == SLOTS
    empty = [s for s in range(SLOTS) if s not in used]
    rng.shuffle(empty)
    # Reprints of three far or mid reports, placed in empty slots away from the original.
    copies = {}
    candidates = [m["slot"] for c in concepts if c["place"] != "near" for m in c["sources"]]
    rng.shuffle(candidates)
    for orig in candidates:
        if len(copies) == 3 or not empty:
            break
        if orig in copies.values():
            continue
        far = [s for s in empty if abs(s - orig) >= 8]
        if far:
            slot = far[0]
            empty.remove(slot)
            copies[slot] = orig
    # Two joint rules in otherwise empty reports.
    rules = []
    for slot, op in zip(empty[:2], ("xor", "and")):
        rules.append({"slot": slot, "op": op})
    texts = {}
    for s in range(SLOTS):
        if s in copies:
            continue
        site = SITES[s % len(SITES)]
        paras = [f"Report {names[s]} · {site} site, cohort follow-up summary."]
        body = _filler(rng, site, rng.randint(FILL[0], FILL[1]))
        cut = len(body) // 2
        paras.append(" ".join(body[:cut]))
        for m in used.get(s, ()):
            c = concepts[m["concept"]]
            paras.append(_mention(rng, c, m))
        for r in rules:
            if r["slot"] == s:
                paras.append(_rule_text(r))
        paras.append(" ".join(body[cut:]))
        texts[s] = "\n\n".join(paras)
    for slot, orig in copies.items():
        texts[slot] = (f"Report {names[slot]} · reprint. This report is a verbatim reprint of "
                       f"report {names[orig]}, reproduced for the regional bulletin.\n\n"
                       + texts[orig])
    documents = {names[s]: texts[s] for s in range(SLOTS)}
    order = [names[s] for s in range(SLOTS)]
    roots = {names[c]: names[o] for c, o in copies.items()}
    truth = {"concepts": [], "roots": roots, "rules": []}
    for c in concepts:
        srcs = []
        for m in c["sources"]:
            srcs.append({"doc": names[m["slot"]], "label": m["label"],
                         "pilot": list(m["pilot"]), "slot": m["slot"]})
            for cs, o in copies.items():
                if o == m["slot"]:
                    srcs.append({"doc": names[cs], "label": m["label"], "pilot": list(m["pilot"]),
                                 "slot": cs, "copy_of": names[o]})
        truth["concepts"].append({k: c[k] for k in ("id", "event", "anchor", "place", "type",
                                                    "regular")} | {"sources": srcs})
    for r in rules:
        truth["rules"].append({"doc": names[r["slot"]], "op": r["op"], "slot": r["slot"]})
    questions = _questions(rng, truth, names)
    return {"seed": seed, "order": order, "documents": documents, "truth": truth,
            "questions": questions, "windows": list(WINDOWS)}


def _mention(rng, c, m):
    ev = rng.choice(EVENTS[c["event"]]["desc"])
    an = rng.choice(ANCHORS[c["anchor"]])
    hrs = rng.choice(HOURS[c["regular"]])
    kind, value = m["pilot"]
    scope = "every cohort, including the pilot cohort" if kind == "same" else "the regular cohort"
    text = (f'In this report, "{m["label"]}" means that {ev}. It counts only when it happens no '
            f"later than {hrs} after {an}, and this deadline applies to {scope}.")
    if kind == "value":
        text += (f" For the pilot cohort only, the deadline is instead "
                 f"{rng.choice(HOURS[value])} after {an}.")
    elif kind == "unknown":
        text += " The deadline for the pilot cohort has not yet been determined."
    return text


RULE_INPUTS = ("received a reminder call", "attended the group evening")


def _rule_text(r):
    a, b = RULE_INPUTS
    if r["op"] == "xor":
        return (f"In this report a participant is flagged for review exactly when one, but not "
                f"both, of the following happened in the same week: they {a}, or they {b}.")
    return (f"In this report a participant is flagged for review only when both of the following "
            f"happened in the same week: they {a}, and they {b}.")


def _q(qid, text, status, value, cls, cross, place, **extra):
    return {"id": qid, "text": text, "status": status, "value": value, "class": cls,
            "cross": cross, "place": place, **extra}


def _questions(rng, truth, names):
    qs = []
    n = 0

    def add(*args, **kw):
        nonlocal n
        qs.append(_q(f"q{n:03d}", *args, **kw))
        n += 1

    concepts = truth["concepts"]
    for c in concepts:
        originals = [s for s in c["sources"] if "copy_of" not in s]
        place = c["place"]
        s0 = rng.choice(originals)
        add(f'In report {s0["doc"]}, what is the deadline in hours for "{s0["label"]}" in the '
            f"regular cohort?", "answered", str(c["regular"]), "factual", False, place,
            concept=c["id"])
        sp = _special(c, originals)
        kind, value = sp["pilot"]
        pilot_q = (f'In report {sp["doc"]}, what is the deadline in hours for "{sp["label"]}" '
                   f"in the pilot cohort?")
        if kind == "value":
            add(pilot_q, "answered", str(value), "contextual", False, place, concept=c["id"],
                exception=c["type"] == "exception")
        elif kind == "same":
            add(pilot_q, "answered", str(c["regular"]), "contextual", False, place,
                concept=c["id"])
        elif kind == "unknown":
            add(pilot_q, "unknown", None, "epistemic", False, place, concept=c["id"])
        a, b = rng.sample(originals, 2)
        add(f'Do "{a["label"]}" in report {a["doc"]} and "{b["label"]}" in report {b["doc"]} '
            f"denote the same operational measure (same event, counted from the same starting "
            f"point)? Answer yes or no.", "answered", "yes", "definitional", True, place,
            concept=c["id"])
        roots = len({s.get("copy_of", s["doc"]) for s in c["sources"]})
        add(f'How many independent original reports (a reprint does not count separately) '
            f'state a deadline for the measure that report {a["doc"]} calls "{a["label"]}"?',
            "answered", str(roots), "epistemic", True, place, concept=c["id"],
            lineage=any("copy_of" in s for s in c["sources"]))
        stated = {}
        for s in originals:
            k, v = s["pilot"]
            if k == "same":
                stated[s["doc"]] = c["regular"]
            elif k == "value":
                stated[s["doc"]] = v
        unknown = any(s["pilot"][0] == "unknown" for s in originals)
        gq = (f'Across the whole collection, what is the pilot-cohort deadline in hours for the '
              f'measure that report {b["doc"]} calls "{b["label"]}"?')
        if len(set(stated.values())) > 1:
            add(gq, "conflict", None, "epistemic", True, place, concept=c["id"])
        elif stated:
            add(gq, "answered", str(next(iter(stated.values()))), "contextual", True, place,
                concept=c["id"])
        elif unknown:
            add(gq, "unknown", None, "epistemic", True, place, concept=c["id"])
        t = rng.choice(originals)
        hour = c["regular"] if rng.random() < 0.5 else c["regular"] + rng.choice([6, 12, 20])
        ev = EVENTS[c["event"]]["desc"][0]
        an = ANCHORS[c["anchor"]][0]
        add(f'A regular-cohort participant: {ev} at hour {hour} after {an}. Does this count as '
            f'"{t["label"]}" under report {t["doc"]}? Answer yes or no.', "answered",
            "yes" if hour <= c["regular"] else "no", "inferential", False, place,
            concept=c["id"])
    # Near misses: same event, different anchor.  Jingle: same label, different event.
    pairs = []
    for i, c in enumerate(concepts):
        for d in concepts[i + 1:]:
            ci = [s for s in c["sources"] if "copy_of" not in s]
            di = [s for s in d["sources"] if "copy_of" not in s]
            for s in ci:
                for t in di:
                    if s["label"] == t["label"] and c["event"] != d["event"]:
                        pairs.append(("jingle", c, d, s, t))
            if c["event"] == d["event"]:
                pairs.append(("near-miss", c, d, rng.choice(ci), rng.choice(di)))
    rng.shuffle(pairs)
    seen = {"jingle": 0, "near-miss": 0}
    for kind, c, d, s, t in pairs:
        if seen[kind] >= 4:
            continue
        seen[kind] += 1
        place = "far" if "far" in (c["place"], d["place"]) else "mid"
        add(f'Do "{s["label"]}" in report {s["doc"]} and "{t["label"]}" in report {t["doc"]} '
            f"denote the same operational measure (same event, counted from the same starting "
            f"point)? Answer yes or no.", "answered", "no", "definitional", True, place,
            trap=kind, concept=[c["id"], d["id"]])
    a, b = RULE_INPUTS
    for r in truth["rules"]:
        for x, y in ((True, False), (True, True)):
            flagged = (x != y) if r["op"] == "xor" else (x and y)
            add(f"Under report {r['doc']}'s review rule, a participant {a if x else 'did not ' + _neg(a)} "
                f"and {b if y else 'did not ' + _neg(b)} in the same week. Are they flagged for "
                f"review? Answer yes or no.", "answered", "yes" if flagged else "no",
                "relational", False, "near")
    add('In report R0000, what is the deadline in hours for "return" in the regular cohort?',
        "missing", None, "epistemic", False, "near")
    return qs


def _neg(phrase):
    return phrase.replace("received", "receive").replace("attended", "attend")


def _special(c, originals):
    if c["type"] == "exception":
        return next(s for s in originals if s["pilot"][0] == "value")
    if c["type"] == "unknown":
        return next(s for s in originals if s["pilot"][0] == "unknown")
    if c["type"] == "conflict":
        return next(s for s in originals if s["pilot"][0] == "value")
    return originals[0]


if __name__ == "__main__":
    corpus = generate(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    chars = sum(len(t) for t in corpus["documents"].values())
    print(json.dumps({"documents": len(corpus["documents"]), "chars": chars,
                      "approx_tokens": chars // 4, "questions": len(corpus["questions"])}))
