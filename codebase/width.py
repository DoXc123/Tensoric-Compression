"""Matched-output width comparison. Offline: this module never sends a request.

The v0.5/combined runs let each width write as much as it wanted, so a narrower
arm wrote far more and looked more productive (KI-001). Here every arm gets the
same total output-token budget, the same package order per repeat, and the same
cross-window definition. A dry run prints the plan and sends nothing.

  python3 -m codebase.width plan --total 120000 --repeats 6
"""
import argparse
from collections import defaultdict
import threading

from codebase import reach
from codebase.savant import BYTES_PER_TOKEN, CallFailed


def allocate(weights, total):
    """Split an integer budget in proportion to weights, by largest remainder.

    Returns one nonnegative integer per weight, summing exactly to total.
    """
    if total < 0:
        raise ValueError("a budget is not negative")
    if not weights:
        return []
    weights = [max(0, w) for w in weights]
    size = sum(weights)
    if size == 0:
        weights, size = [1] * len(weights), len(weights)
    exact = [total * w / size for w in weights]
    shares = [int(x) for x in exact]
    order = sorted(range(len(weights)), key=lambda i: (-(exact[i] - shares[i]), i))
    for i in order[: total - sum(shares)]:
        shares[i] += 1
    return shares


class Capped:
    """A call wrapper that cannot let one build write more than `total` completion tokens.

    Each call reserves its cap before it runs, so concurrent reads share the
    budget. After the call the unused part returns to the pool. `written` must
    report the tokens one finished call used (Savant does, reasoning included).
    """

    def __init__(self, call, total, share=None):
        self.call, self.left, self.share = call, total, share
        self.spent = 0
        self.lock = threading.Lock()

    def written(self, prefix):
        return self.call.written(prefix)

    def __call__(self, name, system, user, schema, max_tokens=None):
        with self.lock:
            if self.left <= 0:
                raise CallFailed(f"{name}: matched output budget is used up")
            allowed = min(self.left, max_tokens or self.share or self.left)
            self.left -= allowed
        try:
            value = self.call(name, system, user, schema, max_tokens=allowed)
        except BaseException:
            with self.lock:
                self.left += allowed
            raise
        used = self.written(name)
        with self.lock:
            # The inner call is asked for at most `allowed`; if it overspends anyway
            # the pool stays empty rather than negative, and `spent` records the truth.
            self.left = max(0, self.left + allowed - used)
            self.spent += used
        return value


def plan(snapshot, total, repeats=1):
    """The matched plan for every repeat and size. Sends nothing.

    Every size reads the same ordered modules exactly once; only the split differs.
    The output budget is per arm, split over its calls in proportion to input bytes.
    """
    from codebase import trial

    rows = {}
    for repeat in range(1, repeats + 1):
        order = trial.ordered(snapshot, repeat)
        for size, parts in trial.windows(order).items():
            assert [m for part in parts for m in part] == list(order), "every size must cover the same order once"
            texts = [trial.source_text(order, part) for part in parts]
            caps = allocate([len(t.encode()) for t in texts], total)
            rows[repeat, size] = dict(
                calls=len(parts),
                input_tokens=round(sum(len((trial.WRITE_SYSTEM + t).encode()) for t in texts) / BYTES_PER_TOKEN),
                output_caps=caps,
                output_total=sum(caps),
            )
    return rows


def sender(call, matched, calls):
    """The call to build one arm with: the plain call, or a per-arm matched cap sharing it over `calls` requests."""
    if matched is None:
        return call
    return Capped(call, matched, share=max(1, matched // max(1, calls)))


def normalize(connections, written):
    """Confirmed cross-window pairs per 1,000 written tokens for one arm."""
    across = sum(row["across"] for row in connections.values())
    return dict(across=across, written=written, per_1k=round(across / (written / 1000), 4) if written else None)


def across_of(reach):
    """Cross-window findings in one reach row: shared, distinct and exceptions, summed."""
    return sum((reach.get(kind) or {}).get("across", 0) for kind in ("shared", "distinct", "exceptions"))


def rate(across, unit):
    """Findings per 1,000 units, or None when the unit is missing."""
    return round(across / (unit / 1000), 4) if unit else None


def summarize(runs, count=None):
    """Per-arm rates by written tokens and by artifact tokens.

    runs: {name: run row} from a trial report. count: optional artifact-bytes to token
    counter; without one, artifact tokens are estimated at four bytes each.
    The artifact is what a reader sees, so its rate is the product-relevant one.
    """
    out = {}
    for name, run in runs.items():
        receipt, reach = run.get("receipt") or {}, run.get("reach") or {}
        across = across_of(reach)
        written = receipt.get("written")
        size = receipt.get("bytes") or 0
        artifact = count(size) if count else size / 4
        out[name] = dict(size=run.get("size"), across=across, written=written,
                         artifact_bytes=size, artifact_tokens=round(artifact),
                         per_1k_written=rate(across, written), per_1k_artifact=rate(across, artifact))
    return out


def paired(values):
    """Larger-minus-smaller width differences. values: {size: {repeat: number}}."""
    return reach.paired(values)


def show(rows):
    for (repeat, size), row in sorted(rows.items()):
        print(f"repeat {repeat} {size:5} {row['calls']:3} call(s)  input {row['input_tokens']:>9,}  "
              f"output caps {row['output_caps']}  total {row['output_total']:,}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("mode", choices=["plan"])
    p.add_argument("--total", type=int, default=120_000, help="matched output tokens per arm per repeat")
    p.add_argument("--repeats", type=int, default=1)
    args = p.parse_args()
    from codebase import corpus

    corpus.verify()
    show(plan(corpus.load(), args.total, args.repeats))
    print("Nothing was sent.")


if __name__ == "__main__":
    main()
