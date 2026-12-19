"""Export an offline 3D explorer for the synthetic v0.3 deadline control."""
import argparse
from collections import deque
from itertools import combinations
import json
from math import dist, sqrt
from pathlib import Path
from random import Random

from compressor import wire
import grounding
import planted
import semantic_codec
import transport


def graph_distances(size, links):
    neighbors = [set() for _ in range(size)]
    for link in links:
        if link["kind"] in {"equivalent", "jangle", "implication"}:
            a, b = link["a"], link["b"]
            neighbors[a].add(b)
            neighbors[b].add(a)

    distances = []
    for start in range(size):
        hops = {start: 0}
        queue = deque([start])
        while queue:
            node = queue.popleft()
            for neighbor in sorted(neighbors[node] - hops.keys()):
                hops[neighbor] = hops[node] + 1
                queue.append(neighbor)
        distances.append(hops)
    return distances


def fit_component(component, hops, dimensions):
    """Metric MDS by stress majorization with fixed, seeded restarts."""
    size = len(component)
    if size == 1:
        return [[0.0] * dimensions], 0.0, 0
    pairs = [(a, b, hops[component[a]][component[b]])
             for a, b in combinations(range(size), 2)]
    rng = Random(21)
    best = None
    denominator = sum(target ** 2 for _, _, target in pairs)
    for _ in range(8):
        points = [[rng.uniform(-1, 1) for _ in range(dimensions)] for _ in component]
        previous = float("inf")
        for _ in range(500):
            updated = [[0.0] * dimensions for _ in component]
            squared_error = 0.0
            for a, b, target in pairs:
                actual = dist(points[a], points[b])
                squared_error += (target - actual) ** 2
                factor = target / (size * max(actual, 1e-12))
                for axis in range(dimensions):
                    offset = factor * (points[a][axis] - points[b][axis])
                    updated[a][axis] += offset
                    updated[b][axis] -= offset
            if previous - squared_error <= 1e-12 * denominator:
                break
            previous, points = squared_error, updated
        squared_error = sum((target - dist(points[a], points[b])) ** 2 for a, b, target in pairs)
        if best is None or squared_error < best[1]:
            best = points, squared_error, denominator
    return best


def layout(hops):
    pending = set(range(len(hops)))
    components = []
    while pending:
        component = sorted(hops[min(pending)])
        components.append(component)
        pending.difference_update(component)

    points = [None] * len(hops)
    stress = {}
    for dimensions in (2, 3):
        error = scale = 0.0
        for index, component in enumerate(components):
            coordinates, residual, denominator = fit_component(component, hops, dimensions)
            error += residual
            scale += denominator
            if dimensions == 3:
                # The spacing between disconnected components is for navigation only.
                center = ((index % 4 - 1.5) * 3.0, (index // 4 - 1.5) * 2.45,
                          ((index * 5) % 7 - 3) * 0.48)
                for node, offset in zip(component, coordinates, strict=True):
                    points[node] = [a + b for a, b in zip(center, offset, strict=True)]
        stress[dimensions] = sqrt(error / scale) if scale else None
    return points, stress


def dataset(seed):
    documents = planted.generate(seed)["documents"]
    records = grounding.records_from_text(documents)
    artifact = semantic_codec.compress({"documents": documents}, records, [])
    decoded = grounding.verify_source(artifact, documents)
    claims = {cid: claim for cid, claim in decoded["claims"].items()
              if claim["body"]["key"].startswith(transport.PREFIX)
              and claim["source"] not in decoded.get("roots", {})}

    nodes = []
    for cid, claim in claims.items():
        source, start, end = decoded["evidence"][cid][0]
        body = claim["body"]
        nodes.append(dict(label=claim["local"], source=source, cohort=body["scope"]["cohort"],
                          span=[start, end], quote=documents[source].encode()[start:end].decode(),
                          hours=body["value"], exception=claim.get("exception", False)))

    maps = {(edge["from"], edge["to"]): edge for edge in decoded["maps"].values()}
    links = []
    for (a, (left_id, left)), (b, (right_id, right)) in combinations(enumerate(claims.items()), 2):
        left_body, right_body = left["body"], right["body"]
        same_label = left["local"] == right["local"]
        scope = semantic_codec.overlap(left_body["scope"], right_body["scope"])
        if scope is None:
            continue
        edge = maps.get((left_id, right_id)) or maps.get((right_id, left_id))
        if not edge and not same_label:
            continue
        relation, _, witness = transport.compare(left_body, right_body)
        if relation == "equivalent":
            kind = "equivalent" if same_label else "jangle"
        elif relation == "distinct":
            kind = "jingle"
        elif relation == "unresolved":
            kind = "unresolved"
        else:
            kind = "implication"
        links.append(dict(a=a, b=b, kind=kind, relation=relation, scope=scope["cohort"],
                          witness=witness))

    hops = graph_distances(len(nodes), links)
    points, stress = layout(hops)
    return dict(seed=seed, nodes=nodes, links=links, points=points, stress=stress, hops=hops,
                pair_count=sum(len(row) - 1 for row in hops) // 2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=5)
    parser.add_argument("--out", type=Path, default=Path("runs/visualizations/tensoric-network.html"))
    args = parser.parse_args()
    data = dataset(args.seed)
    template = Path(__file__).with_name("tensoric_network.template.html").read_text()
    encoded = wire(data).decode().replace("<", "\\u003c")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(template.replace("NETWORK_DATA", encoded), encoding="utf-8")
    print(json.dumps({key: data[key] for key in ("seed", "stress", "pair_count")}))
    print(args.out.resolve())


if __name__ == "__main__":
    main()
