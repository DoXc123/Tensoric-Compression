"""Offline stand-in for Savant, for dry runs and tests of slice_live.py. No network.

Extraction parses the planted mention template. Synthesis groups claims by their parsed
operational definition. The reader answers every question "missing". It exercises the
pipeline and its accounting only. It says nothing about the model.
"""
import json
import re

import planted

MENTION = re.compile(
    r'In this report, "(?P<label>[^"]+)" means that (?P<desc>[^.]+)\. It counts only when it '
    r"happens no later than (?P<hrs>[^,]+?) after (?P<anchor>[^,]+), and this deadline applies "
    r"to (?P<scope>[^.]+)\.(?P<rest>(?: For the pilot cohort only, the deadline is instead "
    r"(?P<phrs>.+?) after [^.]+\.)?(?: The deadline for the pilot cohort has not yet been "
    r"determined\.)?)")
REPORT = re.compile(r"=== Report (R\d{4}) ===\n")
REPRINT = re.compile(r"verbatim reprint of report (R\d{4})")


def hours(text):
    for h, forms in planted.HOURS.items():
        if text in forms:
            return h
    raise ValueError(text)


def event_of(desc):
    return next(e for e, v in planted.EVENTS.items() if desc in v["desc"])


def anchor_of(text):
    return next(a for a, v in planted.ANCHORS.items() if text in v)


class FakeSavant:
    def __init__(self):
        self.calls = 0

    def __call__(self, body):
        self.calls += 1
        system = body["messages"][0]["content"]
        user = body["messages"][1]["content"]
        if system.startswith("You are the extraction"):
            out = self.extract(user)
        elif system.startswith("You are the synthesis"):
            out = self.synthesize(json.loads(user))
        elif system.startswith("Answer each question"):
            ids = re.findall(r"^(q\d{3}):", user, re.M)
            out = {"answers": [{"id": i, "status": "missing", "value": ""} for i in ids]}
        else:
            return {"content": "A summary.", "finish_reason": "stop",
                    "usage": {"prompt_tokens": len(user) // 4, "completion_tokens": 3},
                    "model": body["model"]}
        content = json.dumps(out)
        return {"content": content, "finish_reason": "stop",
                "usage": {"prompt_tokens": len(user) // 4, "completion_tokens": len(content) // 4},
                "model": body["model"]}

    def extract(self, user):
        parts = REPORT.split(user)[1:]
        claims, reprints = [], []
        for doc, text in zip(parts[0::2], parts[1::2]):
            m = REPRINT.search(text)
            if m:
                reprints.append({"copy": doc, "original": m.group(1)})
            for m in MENTION.finditer(text):
                definition = f"{event_of(m['desc'])} after {anchor_of(m['anchor'])}"
                quote = m.group(0).split(". ")[0] + "."
                cohort = "all" if "every cohort" in m["scope"] else "regular"
                claims.append({"source": doc, "local_label": m["label"], "definition": definition,
                               "cohort": cohort, "hours": hours(m["hrs"]), "quote": quote})
                if m["phrs"]:
                    claims.append({"source": doc, "local_label": m["label"],
                                   "definition": definition, "cohort": "pilot",
                                   "hours": hours(m["phrs"]), "quote": quote})
                elif "not yet been determined" in (m["rest"] or ""):
                    claims.append({"source": doc, "local_label": m["label"],
                                   "definition": definition, "cohort": "pilot", "hours": -1,
                                   "quote": quote})
        return {"claims": claims, "reprints": reprints, "rules": []}

    def synthesize(self, payload):
        groups = {}
        for c in payload["claims"]:
            groups.setdefault(c["definition"], []).append(c)
        bases, bindings = [], []
        for i, (definition, members) in enumerate(sorted(groups.items())):
            roots = {payload["reprints"].get(c["source"], c["source"]) for c in members}
            if len(roots) < 2:
                continue
            first = members[0]
            bases.append({"id": f"b{i}", "key": definition, "definition": definition,
                          "cohort": first["cohort"], "hours": first["hours"]})
            for c in members:
                same = (c["cohort"], c["hours"]) == (first["cohort"], first["hours"])
                bindings.append({"claim": c["id"], "base": f"b{i}",
                                 "override_hours": -2 if same else c["hours"],
                                 "override_cohort": "none" if same else c["cohort"]})
        return {"bases": bases, "bindings": bindings, "conflicts": []}
