"""Bounded joins of scoped, ordered relations. Values retain their JSON types."""
import json

from base_codec import require
from compressor import wire


def project(factors, target, given, limit=10000):
    """Join before projection. A resource limit leaves the answer unknown."""
    require(type(limit) is int and limit > 0, "positive join limit required")
    assignments = [{k: wire(v) for k, v in given.items()}]
    work = 0
    for factor in factors:
        next_rows = []
        for row in factor["rows"]:
            values = dict(zip(factor["args"], map(wire, row), strict=True))
            for current in assignments:
                work += 1
                if work > limit:
                    return "unknown", []
                if all(k not in current or current[k] == v for k, v in values.items()):
                    next_rows.append({**current, **values})
        if not next_rows:
            return "conflict", []
        assignments = next_rows
    results = sorted({row[target] for row in assignments})
    return ("answered" if len(results) == 1 else "unknown"), [json.loads(v) for v in results]
