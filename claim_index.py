"""Sparse unary claim coordinates and overlapping views over expanded v0.3 records."""
from collections import defaultdict

from compressor import wire


class ClaimIndex:
    def __init__(self, doc):
        self.cells = defaultdict(set)
        self.views = defaultdict(set)
        for cid, c in doc["claims"].items():
            body = c["body"]
            concept = (c["source"], c["local"], body["key"])
            time = wire(body["scope"].get("time_cell"))
            evidence = tuple(tuple(span) for span in doc["evidence"][cid])
            self.cells[concept, c["frame"], time, evidence, "unary"].add(cid)
            for axis, value in (("predicate", body["key"]), ("frame", c["frame"]),
                                ("term", c["local"]), ("source", c["source"]),
                                ("root", doc.get("roots", {}).get(c["source"], c["source"]))):
                self.views[axis, value].add(cid)
            for span in evidence:
                self.views["evidence", span].add(cid)
            for dimension, values in body["scope"].items():
                for value in values:
                    self.views["scope", dimension, wire(value)].add(cid)

    def select(self, *coordinates):
        if not coordinates:
            raise ValueError("specify at least one view")
        return sorted(set.intersection(*(self.views.get(key, set()) for key in coordinates)))
