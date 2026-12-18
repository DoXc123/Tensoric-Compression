"""Rebuild a deterministic public paper collection independently of evaluation data."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from xml.etree import ElementTree as ET

from competition.semantic.sources import CACHE, PILOT, CANDIDATES, url
from compressor import wire
from supervisor.provider import tiktoken_counter

HERE = Path(__file__).parent
OUTPUT = CACHE.parent / "semantic-development"
LOCK = HERE / "corpus-lock.json"


def checksum(blob):
    return sha256(blob).hexdigest()


def clean(element):
    return " ".join("".join(element.itertext()).split())


def title_key(text):
    return "".join(c for c in text.casefold() if c.isalnum())


def paragraphs(section, trail):
    for child in section:
        if child.tag == "p" and clean(child):
            yield trail, clean(child)
        if child.tag == "sec":
            heading = child.find("title")
            yield from paragraphs(child, trail + ([clean(heading)] if heading is not None else []))


def extract(name, code, count):
    xml = (CACHE / f"{name}.xml").read_bytes()
    root = ET.fromstring(xml)
    meta = root.find("front/article-meta")
    doi = meta.findtext("article-id[@pub-id-type='doi']")
    if not doi.endswith("." + code):
        raise ValueError(f"{name} DOI mismatch")
    license_url = meta.find("permissions/license").get("{http://www.w3.org/1999/xlink}href", "")
    if "creativecommons.org/licenses/by/" not in license_url:
        raise ValueError(f"review license for {doi}")
    doc = checksum(doi.encode())[:12]
    title = clean(meta.find("title-group/article-title"))
    authors = [((a.findtext("given-names") or "") + " " + a.findtext("surname")).strip()
               for a in meta.findall("contrib-group/contrib[@contrib-type='author']/name")]
    date = meta.find("pub-date[@pub-type='epub']")
    published = "-".join(date.findtext(f).zfill(2) for f in ("year", "month", "day"))
    spans, content = [], bytearray()
    for part, label in [(meta.find("abstract"), "Abstract"), (root.find("body"), "Body")]:
        for section, text in paragraphs(part, [label]):
            start = len(content)
            content.extend(text.encode())
            spans.append(dict(id=f"{doc}.{len(spans):03d}", section=section,
                              start=start, end=len(content), text=text))
            content.extend(b"\n")
    references = [el.text.strip() for el in root.findall(".//ref//pub-id[@pub-id-type='doi']")
                  if el.text]
    record = dict(id=doc, title=title, doi=doi, published=published, cites=references, spans=spans,
                  ref_titles=[title_key(clean(el)) for el in root.findall(".//ref//article-title")])
    item = dict(id=doc, title=title, doi=doi, published=published, authors=authors,
                license=license_url, xml_url=url(code), xml_sha256=checksum(xml),
                text_sha256=checksum(content), paragraphs=len(spans),
                text_tokens=count(content.decode()))
    return item, record, bytes(content)


def build(out, count, inventory=None):
    lock = inventory if inventory is not None else json.loads(LOCK.read_bytes())
    grouped = {code: topic for topic, ids in CANDIDATES.items() for code in ids.split()}
    order = list(lock["documents"])
    Random(lock["seed"]).shuffle(order)
    source = bytearray()
    compact = bytearray()
    titles = {}
    for name in order:
        root = ET.parse(CACHE / f"{name}.xml")
        title = clean(root.find("front/article-meta/title-group/article-title"))
        titles[title_key(title)] = root.findtext("front/article-meta/article-id[@pub-id-type='doi']")
    inputs = out / "input"
    inputs.mkdir(parents=True, exist_ok=True)
    evidence = out / "text"
    evidence.mkdir(exist_ok=True)
    manifest = {}
    for name in order:
        item, record, text = extract(name, PILOT.get(name, name), count)
        if item["xml_sha256"] != lock["documents"][name]:
            raise ValueError(f"{name} source changed, preserve prior snapshot and review edition")
        links = set(titles.values()).intersection(record["cites"])
        links.update(titles[k] for k in record.pop("ref_titles") if k in titles)
        record["cites"] = sorted(links - {record["doi"]})
        # Repeated headings are represented once, with zero-based paragraph positions.
        headings = {i: row["section"] for i, row in enumerate(record["spans"])
                    if i == 0 or row["section"] != record["spans"][i-1]["section"]}
        minimal = {k:v for k,v in record.items() if k != "spans"}
        minimal.update(sections=headings, paragraphs=[r["text"] for r in record["spans"]])
        data = wire(minimal) + b"\n"
        compact.extend(data)
        item["serialized_tokens"] = count(data.decode())
        manifest[name] = dict(item, candidate_topic=grouped.get(name, "grit"))
        source.extend(wire(record) + b"\n")
        (evidence / (item["id"] + ".txt")).write_bytes(text)
    if len({r["id"] for r in manifest.values()}) != len(order):
        raise ValueError("duplicate document")
    (inputs / "papers.jsonl").write_bytes(compact)
    (out / "spans.jsonl").write_bytes(source)
    result = dict(schema="semantic-collection/v1", model_calls=0,
                  paper_count=len(order), input_sha256=checksum(compact), spans_sha256=checksum(source),
                  tokenizer="o200k_base", serialized_tokens=count(compact.decode()),
                  text_tokens=sum(r["text_tokens"] for r in manifest.values()),
                  documents=manifest)
    (out / "manifest.json").write_bytes(wire(result))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    result = build(args.out, tiktoken_counter())
    print(json.dumps({k:v for k,v in result.items() if k != "documents"}, indent=2))
