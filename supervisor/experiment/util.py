"""Small deterministic helpers shared by the experiment package.

Artifacts never contain wall-clock time: timestamps live only in the durable
store's metadata columns. A caller that needs a clock injects one, and tests
inject :class:`FixedClock`, so two runs over the same inputs produce the same
bytes.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from ..contracts import canonical_bytes, digest, sha256_hex


def utc_now():
    return datetime.now(timezone.utc)


def isoformat(moment):
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_utc(text):
    if text is None:
        return None
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class Clock:
    """Wall clock. Override in tests with :class:`FixedClock`."""

    def now(self):
        return utc_now()

    def iso(self):
        return isoformat(self.now())

    def after(self, seconds):
        return isoformat(self.now() + timedelta(seconds=seconds))


class FixedClock(Clock):
    """A clock that advances only when told to."""

    def __init__(self, start="2026-12-17T00:00:00Z"):
        self._moment = parse_utc(start)

    def now(self):
        return self._moment

    def advance(self, seconds):
        self._moment += timedelta(seconds=seconds)
        return self._moment


def short(value, length=12):
    """Short stable label for a digest or arbitrary value."""
    if not isinstance(value, str):
        value = digest(value)
    return value[:length]


def seeded_int(*parts):
    """A deterministic 64-bit seed derived from textual parts."""
    material = "\x1f".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(material).digest()[:8], "big")


def canonical_json(value):
    """Decode canonical bytes back into a fresh object."""
    return json.loads(canonical_bytes(value))


def file_sha256(path):
    hasher = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def bytes_sha256(data):
    return sha256_hex(data)
