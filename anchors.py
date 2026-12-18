"""Pay for extra anchors by deleting links. All layouts below cost eight bits."""
import json
from neural_decoder import SEEDS, evaluate, summary


def segments(k):
    """Split an ordered archive into k contiguous groups with sizes differing by at most 1."""
    groups = []
    for i in range(k):
        start, end = 8*i//k, 8*(i+1)//k
        groups.append(tuple(range(start, end)))
    return groups


def layouts():
    for k in (1, 2, 3, 4, 8):
        for style in (("center", "end") if k < 4 else ("center",)):
            roots, edges = [], []
            for group in segments(k):
                roots.append(group[(len(group) - 1)//2 if style == "center" else 0])
                edges.extend(zip(group, group[1:]))
            yield f"{style}_{k}", roots, edges
    # Compare one fixed hierarchical tree with and without a second absolute reference.
    branches = [(1, 0), (1, 2), (1, 3), (5, 4), (5, 6), (5, 7)]
    yield "hierarchy_1", [1], branches + [(1, 5)]
    yield "hierarchy_2", [1, 5], branches


def experiment():
    codes = {name: tuple([1 << root for root in roots] +
                         [(1 << a) | (1 << b) for a, b in edges])
             for name, roots, edges in layouts()}
    runs = evaluate(cases=codes)
    return {"codes": codes, "seeds": SEEDS, "runs": runs, "summary": summary(runs)}


if __name__ == "__main__":
    print(json.dumps(experiment()))
