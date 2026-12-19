"""Local BM25 ranking shared by passage retrieval and function discovery."""
from collections import Counter, defaultdict
from itertools import zip_longest
from math import log
import re


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


class Index:
    def __init__(self, documents):
        self.postings = defaultdict(list)
        self.lengths = []
        for i, text in enumerate(documents):
            counts = Counter(words(text))
            self.lengths.append(sum(counts.values()))
            for term, count in counts.items():
                self.postings[term].append((i, count))
        self.mean = sum(self.lengths) / max(1, len(self.lengths))

    def rank(self, query):
        scores = defaultdict(float)
        for term in sorted(set(words(query))):
            hits = self.postings.get(term, ())
            weight = log(1 + (len(self.lengths) - len(hits) + .5) / (len(hits) + .5))
            for i, n in hits:
                scores[i] += weight * n * 2.2 / (n + 1.2 * (.25 + .75 * self.lengths[i] / self.mean))
        return sorted(scores, key=lambda i: (-scores[i], i))


def interleave(rankings):
    """Take one result per query per round, counting a shared result once."""
    seen = set()
    for level in zip_longest(*rankings):
        for item in level:
            if item is not None and item not in seen:
                seen.add(item)
                yield item


def passages(snapshot, size):
    """Split after a complete line, counting characters as in the original trial. Spans are bytes."""
    for module, raw in snapshot.items():
        start = end = chars = 0
        for line in raw.decode().splitlines(keepends=True):
            end += len(line.encode())
            chars += len(line)
            if chars >= size:
                yield module, start, end
                start, chars = end, 0
        if raw[start:].decode().strip():
            yield module, start, end


def passage(snapshot, module, start, end):
    return f"\n[{module}]\n".encode() + snapshot[module][start:end]


class Passages:
    def __init__(self, snapshot, size=1500):
        self.snapshot = snapshot
        self.spans = list(passages(snapshot, size))
        self.index = Index(passage(snapshot, *span).decode() for span in self.spans)

    def select(self, queries, budget, exclude=(), expansions=()):
        """Skip source ranges already supplied as whole definitions."""
        supplied = defaultdict(list)
        for module, start, end in sorted(exclude):
            supplied[module].append((start, end))
        ranked = [self.index.rank(query) for query in queries]
        # All inferred searches share one turn so they cannot crowd out the user's queries.
        if expansions:
            ranked.append(interleave(self.index.rank(q) for q in dict.fromkeys(expansions)))
        chosen = {}
        for i in interleave(ranked):
            module, start, end = self.spans[i]
            parts = []
            for lo, hi in supplied[module]:
                if lo >= end:
                    break
                if lo > start:
                    parts.append((module, start, lo))
                start = max(start, hi)
            if start < end:
                parts.append((module, start, end))
            cost = sum(len(passage(self.snapshot, *s)) for s in parts)
            if cost > budget:
                break
            chosen[i] = parts
            budget -= cost
        spans = [s for i in sorted(chosen) for s in chosen[i]]
        return b"".join(passage(self.snapshot, *s) for s in spans).decode(), spans
