"""Whole-message byte ownership and one adaptive KT stream (v0.3 §7)."""
import json
from math import log2

from compressor import wire

GROUPS = {
    "H": ("v", "layout"), "B": ("base",), "T": ("maps",),
    "Δ": ("rules", "claims", "conflicts"), "J": ("joint", "factors"),
    "U": ("unresolved",),
    "P": ("sources", "ids", "terms", "documents", "roots", "amends", "copies",
          "support", "evidence"),
}
OWNER = {field: group for group, fields in GROUPS.items() for field in fields}


def canonical(message):
    """Reject duplicate keys at every depth, including inside patches."""
    def unique(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("duplicate key")
        return result

    def invalid(value):
        raise ValueError(f"nonfinite constant {value}")

    raw = message.encode() if isinstance(message, str) else message
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(doc, dict) or wire(doc) != raw:
        raise ValueError("expected canonical UTF-8 object")
    return doc


def measure(message, *, tokenizer=None, count_tokens=None):
    """count_tokens accepts the complete UTF-8 text. KT shares depend on wire order."""
    doc = canonical(message)
    if doc.keys() - OWNER.keys():
        raise ValueError("unassigned member")
    if (count_tokens is None) != (tokenizer is None):
        raise ValueError("supply both tokenizer name and counter")
    sizes = dict.fromkeys(GROUPS, 0)
    bits = dict.fromkeys(GROUPS, 0.0)
    seen = [0] * 257
    t = 0

    def charge(group, data):
        nonlocal t
        sizes[group] += len(data)
        for symbol in data:
            bits[group] += log2((t + 128.5) / (seen[symbol] + 0.5))
            seen[symbol] += 1
            t += 1

    charge("H", b"{")
    for index, key in enumerate(sorted(doc)):
        charge(OWNER[key], (b"," if index else b"") + wire(key) + b":" + wire(doc[key]))
    charge("H", b"}")
    bits["H"] += log2((t + 128.5) / 0.5)  # end marker
    raw = wire(doc)
    if t != len(raw):
        raise AssertionError("incomplete accounting")
    tokens = count_tokens(raw.decode()) if count_tokens is not None else None
    if count_tokens is not None and (not tokenizer or type(tokens) is not int or tokens < 0):
        raise ValueError("invalid token measurement")
    return {"bytes": t, "bytes_by_group": sizes, "kt_bits": sum(bits.values()),
            "kt_bits_by_group_wire_order": bits, "tokenizer": tokenizer,
            "tokens": tokens, "model_bits": None}
