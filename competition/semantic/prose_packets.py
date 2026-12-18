"""Plan whole-paper packets for the blind prose pilot and larger comparison."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from supervisor.provider import tiktoken_counter

ROOT = Path(__file__).resolve().parents[2] / "runs"
PILOT = ROOT / "blind-prose-pilot-01"
LARGE = ROOT / "blind-prose-large-01"
PILOT_CAP = 70_000
LARGE_CAP = 200_000
CARRY = 16_000
FRAMING = 4_000
PILOT_HASH = "456d70e388f5205c9a9d6211e41e2aa8c30827ccc081ed3882b02829ae420941"


def chunks(papers, count, limit):
    block = []
    used = 0
    for paper in papers:
        size = count(paper)
        if size > limit:
            raise ValueError(f"Oversize paper {paper[:14]}")
        if block and used + size > limit:
            yield block
            block, used = [], 0
        block.append(paper)
        used += size
    if block:
        yield block


def plan(root, cap, count):
    data = (root / "papers.txt").read_bytes()
    text = data.decode()
    digest = sha256(data).hexdigest()
    if root == PILOT and digest != PILOT_HASH:
        raise ValueError("pilot input changed")
    papers = re.split(r"(?m)(?=^\[[a-f0-9]{12}\] )", text)
    if papers[0]:
        raise ValueError("missing paper header")
    papers = papers[1:]
    ids = [p[1:13] for p in papers]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate paper")
    paragraphs = 0
    for paper, doc in zip(papers, ids):
        refs = re.findall(r'(?m)^\[([a-f0-9]{12}\.\d+)\] ', paper)
        if not refs or refs != [f"{doc}.{i:03d}" for i in range(len(refs))]:
            raise ValueError(f"paragraph IDs changed for {doc}")
        paragraphs += len(refs)
    destination = root / f"narrow-{cap//1000}k"
    destination.mkdir(exist_ok=True)
    records = []
    limit = cap - CARRY - FRAMING
    for index, batch in enumerate(chunks(papers, count, limit),1):
        block = "".join(batch)
        tokens = count(block)
        if tokens > limit:
            raise ValueError("request exceeds planned headroom")
        name = f"packet-{index:02d}.txt"
        raw = block.encode()
        (destination/name).write_bytes(raw)
        records.append(dict(file=name, source_tokens=tokens, documents=len(batch),
                            sha256=sha256(raw).hexdigest()))
    if b"".join((destination/r["file"]).read_bytes() for r in records) != data:
        raise ValueError("packet reconstruction failed")
    if len(list(destination.glob("packet-*.txt"))) != len(records):
        raise ValueError("unexpected extra packet")
    report = dict(source_sha256=digest, tokenizer="o200k_base", source_tokens=count(text),
                  papers=len(ids), paragraphs=paragraphs, input_cap=cap, carry_max=CARRY,
                  framing_reserve=FRAMING, source_max=limit, final_account_max=16000,
                  packet_count=len(records), packets=records)
    (destination/"plan.json").write_text(json.dumps(report,indent=2)+"\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", choices=["pilot", "large"])
    pilot = parser.parse_args().corpus == "pilot"
    print(json.dumps(plan(PILOT if pilot else LARGE, PILOT_CAP if pilot else LARGE_CAP,
                          tiktoken_counter()), indent=2))
