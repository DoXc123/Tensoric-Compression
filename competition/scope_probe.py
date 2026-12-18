"""Offline replay of packet selection and attribution on the December sweep."""
from collections import Counter
import json

from competition.position_probe import RUNS, STAGE
from supervisor.contracts import digest
from supervisor.experiment.opencode_live import load, parse_reply
from supervisor.experiment.scale_live import FIXTURES


def scopes(questions, n, start, end):
    """Use only the public query and the journal's production-then-preview order."""
    return {(service, check, scope): source
            for service, check in questions for scope in (0, 1)
            if start < (source := service + 1 + scope*n) <= end}


def classify(rows, allowed):
    for service, check, prod, preview, prod_ref, preview_ref in rows:
        for i, (value, ref) in enumerate(((prod, prod_ref), (preview, preview_ref))):
            if value is None and ref is None:
                continue
            key = service, check, i
            if ref is None:
                status = "uncited"
            elif key not in allowed or type(ref) is not int or ref != allowed[key]:
                status = "wrong_source"
            elif type(value) is not int:
                status = "missing_value"
            else:
                status = "attributed"
            yield key, status, value


def replay():
    previous = load(RUNS/"overnight-evaluation-20261217/results.json")
    failures = previous["citation_failures"]
    report = {}
    seen = set()
    for fixture in load(FIXTURES)["runs"]:
        profile = f'{fixture["target"]}-{fixture["shared_fields"]}'
        n = fixture["services"]
        gold = load(STAGE/"keys"/(profile+".json"))
        queries = [r[:2] for r in gold]
        expected = {(r[0], r[1], i): r[2+i] for r in gold for i in (0, 1)}
        for width, spec in fixture["widths"].items():
            summary = report.setdefault(width, Counter())
            completed = previous["profiles"][profile][width]["status"] == "scored"
            all_keys, recovered = [], {}
            start = 0
            for j, end in enumerate(spec["packet_ends"]):
                allowed = scopes(queries, n, start, end)
                summary["planned_packets"] += 1
                summary["selected_packets"] += bool(allowed)
                all_keys.extend(allowed)
                suffix = "" if width == "3200000" else "-"+width
                job = f"{profile}-raw{suffix}-{j}"
                if completed or job in failures:
                    receipt = load(STAGE/"calls"/job/"result.json")
                    if digest(receipt["response"]) != receipt["response_sha256"]:
                        raise ValueError(job)
                    rows = parse_reply(receipt["response"]["content"])["answers"]
                    if [a[:2] for a in rows] != queries:
                        raise ValueError(job)
                    if job in failures:
                        seen.add(job)
                        if failures[job] != dict(rows=rows, start_exclusive=start, end_inclusive=end):
                            raise ValueError(job)
                    for key, status, value in classify(rows, allowed):
                        if completed:
                            summary[status] += 1
                            if status == "attributed":
                                if key in recovered:
                                    raise ValueError("duplicate claim")
                                recovered[key] = value
                        elif status == "wrong_source":
                            summary["blocked_in_failed_packets"] += 1
                            summary["blocked_correct_value"] += value == expected[key]
                start = end
            if Counter(all_keys) != Counter(expected.keys()):
                raise ValueError("scope routing dropped or repeated a requested field")
            summary["scheduled_scopes"] += len(all_keys)
            if completed:
                summary["completed_profiles"] += 1
                exact = sum(all(recovered.get((s, k, i)) == expected[s, k, i]
                                for i in (0, 1)) for s, k in queries)
                if exact != previous["profiles"][profile][width]["correct"]:
                    raise ValueError("score changed")
                summary["exact_replayed"] += exact
    if seen != set(failures):
        raise ValueError("incomplete failure audit")
    return report


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2))
