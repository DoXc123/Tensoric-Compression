"""Offline check of development questions against the original whole-paper baseline."""
import json
import re

from competition.semantic import audit, experiment as ex, pilot, prose_packets as pp, prose_prompts
from competition.research_review import citation_packets
from supervisor.provider import tiktoken_counter

CASES = ex.HERE / "boundary-cases.json"
OUT = ex.DEFAULT_CORPUS.parent / "semantic-design-20261217"
PAIR_QUERIES = [
    "What did the Thai CBI-SS validation and the BAT paper's discussion of the MBI-SS report about burnout measurement in preclinical medical students?",
    "Did the five-item grit scale and the RS-11 both show full scalar invariance across age groups?",
    "How do the Arabic CD-RISC-10 translation and BAT4 development study describe their respective short instruments?",
    "What did the Polish Brief Resilience Scale and PE-Grit development studies test about sensitivity?"
]
DESCRIPTIONS = [
    "What did the Thai CBI-SS validation and a Rasch analysis discussing a US student survey report about burnout measurement in preclinical medical students?",
    "Did the five-item grit scale and the general-population standardization of an eleven-item resilience measure both show full scalar invariance across age groups?",
    "How do the Arabic CD-RISC-10 translation and the four-item burnout assessment development study describe their respective short instruments?",
    "What did the Polish Brief Resilience Scale and a physical education grit development study test about sensitivity?"
]


def edges(papers):
    by_doi = {p["doi"]: p["id"] for p in papers}
    return sorted((p["id"], by_doi[doi]) for p in papers for doi in p["cites"] if doi in by_doi)


def layout(req, packets):
    together = [i for i, ids in enumerate(packets, 1)
                if all(any(ref.split(".")[0] in ids for ref in opts) for opts in req)]
    return dict(together=together, split=not together)


def select(ranking, costs, budget):
    selected, remaining = [], budget
    for item in ranking:
        if costs[item] <= remaining:
            selected.append(item)
            remaining -= costs[item]
    return selected, budget - remaining


def move_cut(packets, source, after, cap, count):
    """Move a single boundary while preserving the ordered source byte stream."""
    split = [list(packet) for packet in packets]
    split[after].append(split[after+1].pop(0))
    for packet in split:
        if not packet or count("".join(source[d] for d in packet)) > cap:
            raise ValueError("unusable shifted boundary")
    return split


def paired_design(papers, raw, count):
    blocks = re.split(r"(?m)(?=^\[[a-f0-9]{12}\] )", raw)[1:]
    source = {block[1:13]: block for block in blocks}
    if "".join(source.values()) != raw or list(source) != [p["id"] for p in papers]:
        raise ValueError("paper order mismatch")
    cap = pp.PILOT_CAP - pp.FRAMING - pp.CARRY
    _, grouped = citation_packets([dict(p, tokens=count(source[p["id"]])) for p in papers], cap)
    original = [row["papers"] for row in grouped]
    # Development intervention selected after inspecting the citation components.
    shifted = move_cut(original, source, 2, cap, count)
    orders = {"linked_70k": original, "shifted_70k": shifted}
    info = {}
    for label, packets in orders.items():
        texts = ["".join(source[d] for d in packet) for packet in packets]
        if max(map(count, texts)) > cap:
            raise ValueError("source allowance exceeded")
        info[label] = dict(source_sha256=ex.checksum("".join(texts)), sizes=list(map(count, texts)),
                           packet_sha256=[ex.checksum(t) for t in texts])
    if len({v["source_sha256"] for v in info.values()}) != 1:
        raise ValueError("source bytes differ")
    return orders, info


def prepare_slice(result, out, count):
    """Keep evaluator data out of the four source-only files."""
    raw = (pp.PILOT / "papers.txt").read_text()
    blocks = re.split(r"(?m)(?=^\[[a-f0-9]{12}\] )", raw)[1:]
    source = {block[1:13]: block for block in blocks}
    prompts = prose_prompts.prompts()
    notes = prompts["notes"] + " Limit the visible note to 1,500 tokens including paragraph locators."
    inputs = out / "source-only"
    inputs.mkdir(parents=True, exist_ok=True)
    receipts, streams = {}, set()
    for arm, label in (("X", "shifted_70k"), ("Y", "linked_70k")):
        stream = ""
        for i in [2, 3]:
            content = "".join(source[d] for d in result["schedules"][label][i])
            h = ex.checksum(content)
            if h != result["paired"][label]["packet_sha256"][i]:
                raise ValueError("packet drift")
            name = f"{arm}{i-1}.txt"
            (inputs / name).write_bytes(content.encode())
            receipts[name] = dict(sha256=h, tokens=count(content))
            stream += content
        streams.add(ex.checksum(stream))
    if len(streams) != 1:
        raise ValueError("slice differs")
    return dict(status="offline design only", source_sha256=streams.pop(),
                sources=receipts, note_instruction=notes, method=prompts["tensoric"],
                common=prompts["common"], note_cap=pp.PILOT_CAP, generation=12288,
                visible_note_limit=1500, reader_cap=pilot.CAP, reader_output=pilot.OUTPUT,
                max_usd_at_project_rates=round(4*((pp.PILOT_CAP+pilot.CAP)*ex.INPUT_RATE
                                                  +(12288+pilot.OUTPUT)*ex.OUTPUT_RATE), 6))


def run(data, count):
    papers = audit.check_source(data["root"], data["manifest"])
    paragraph = {s["id"]: s["text"] for p in papers for s in p["spans"]}
    costs = {r: count(f"[{r}] {s}\n") for r, s in paragraph.items()}
    text = pilot.evidence(papers)
    sizes = {p["id"]: count(f'\n[{p["id"]}] {p["title"]}\n' + text[p["id"]]) for p in papers}
    rank = audit.ranker(papers)
    schedules = {k: [p["papers"] for p in v["narrow_packets"]]
                 for k, v in pilot.width_plan(data, count)["orders"].items()}
    pack = pp.PILOT / "narrow-70k"
    manifest = ex.read_json(pack / "plan.json")
    blocks = [(pack / p["file"]).read_bytes() for p in manifest["packets"]]
    if ex.checksum(b"".join(blocks)) != pp.PILOT_HASH:
        raise ValueError("prose packet sequence changed")
    schedules["prose_70k"] = [re.findall(r"(?m)^\[([a-f0-9]{12})\] ", b.decode()) for b in blocks]
    orders, paired = paired_design(data["papers"], b"".join(blocks).decode(), count)
    schedules.update(orders)
    for schedule in schedules.values():
        if sorted(d for packet in schedule for d in packet) != sorted(sizes):
            raise ValueError("incomplete or duplicated packet membership")

    def retrieve(query):
        ranking = rank(query)
        order = list(dict.fromkeys(r.split(".")[0] for r in ranking))
        docs, used = select(order, sizes, 120000)
        return ranking, order, docs, used

    proposals = ex.read_json(pilot.ROOT / "retrieval-candidates.json")
    if proposals["source_sha256"] != data["manifest"]["input_sha256"]:
        raise ValueError("candidate corpus mismatch")
    pairs = []
    for row, query, indirect in zip(proposals["candidates"][:4], PAIR_QUERIES, DESCRIPTIONS, strict=True):
        src, dst = row["source"], row["target"]
        if not (src in sizes and dst in sizes):
            raise ValueError("unknown candidate")
        _, order, docs, used = retrieve(query)
        _, order2, docs2, used2 = retrieve(indirect)
        pairs.append(dict(source=src, target=dst, question=query, both={src,dst} <= set(docs),
                          target_document_rank=order.index(dst)+1, input=used,
                          indirect=dict(question=indirect, both={src,dst} <= set(docs2),
                                        target_document_rank=order2.index(dst)+1, input=used2)))
    groups = ex.read_json(CASES)["groups"]
    cases = {}
    for name, group in groups.items():
        for key in ("base", "twin", "control"):
            query, verdict, req = group[key]
            if any(not opts or any(r not in paragraph for r in opts) for opts in req):
                raise ValueError("bad reference")
            ranking, order, docs, used = retrieve(query)
            selected = {r for r in paragraph if r.split(".")[0] in docs}
            available = {"whole_120k": audit.covered(req, selected)}
            for limit in (8000, 120000):
                chosen, _ = select(ranking, costs, limit)
                available[f"bm25_{limit}"] = audit.covered(req, chosen)
            cases[name+"."+key] = dict(question=query, proposed_verdict=verdict,
                coverage=available, papers=docs, input=used,
                locations={k: layout(req, packets) for k, packets in schedules.items()},
                evidence=[[dict(id=r, text=paragraph[r]) for r in opts] for opts in req])
    totals = {k: sum(case["coverage"][k] for case in cases.values())
              for k in next(iter(cases.values()))["coverage"]}
    return dict(model_calls=0, corpus=data["manifest"]["input_sha256"],
                case_sha256=ex.checksum(CASES.read_bytes()), links=edges(papers),
                named_pairs=pairs, coverage=totals, cases=cases, schedules=schedules, paired=paired)


if __name__ == "__main__":
    count = tiktoken_counter()
    result = run(ex.corpus(ex.DEFAULT_CORPUS), count)
    OUT.mkdir(exist_ok=True)
    design = prepare_slice(result, OUT, count)
    (OUT / "slice-plan.json").write_text(json.dumps(design, indent=2)+"\n")
    (OUT / "probe.json").write_text(json.dumps(result, indent=2, ensure_ascii=False)+"\n")
    print(len(result["links"]), result["coverage"], result["named_pairs"])
    for rid, row in result["cases"].items():
        print(rid, row["coverage"], {k:v["together"] for k,v in row["locations"].items()})
