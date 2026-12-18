"""Build the blind scientific comparison from a frozen Europe PMC search."""
from collections import Counter
import json
from random import Random
import re
from xml.etree import ElementTree as ET

from competition.semantic.europe_pmc import CACHE, ROOT, xml_url
from competition.semantic.prepare import checksum, clean, paragraphs, title_key
from competition.semantic.prose_packets import LARGE, LARGE_CAP, plan
from supervisor.provider import tiktoken_counter

TARGET = 1_715_000
SEED = 171226


def read_paper(row):
    pmcid = row["pmcid"]
    path = CACHE / (pmcid + ".xml")
    if not path.exists():
        return "missing XML"
    raw = path.read_bytes()
    article = ET.fromstring(raw)
    meta = article.find("front/article-meta")
    doi = row["doi"].lower()
    if meta.findtext("article-id[@pub-id-type='doi']", "").lower() != doi or (
            meta.findtext("article-id[@pub-id-type='pmcid']") != pmcid):
        raise ValueError(f"mismatched paper {pmcid}")
    license_url = meta.findtext("permissions/license/{*}license_ref", "")
    if not re.fullmatch(r"https?://creativecommons.org/licenses/by/[0-9.]+/", license_url):
        return "no explicit CC BY reference"
    if article.get("article-type") not in {"research-article", "review-article"}:
        return "article type"
    if article.find("front/article-meta/related-article[@related-article-type='retraction-in']") is not None:
        return "retraction"
    abstract, body = meta.find("abstract"), article.find("body")
    if abstract is None or body is None:
        return "missing abstract or body"
    title = clean(meta.find("title-group/article-title"))
    doc = checksum(doi.encode())[:12]
    lines = [f"[{doc}] {title}", row['firstPublicationDate'] + "   https://doi.org/" + doi, ""]
    content = []
    previous = None
    for part, label in ((abstract,"Abstract"), (body,"Body")):
        for trail, text in paragraphs(part,[label]):
            if trail != previous:
                lines.append(" / ".join(trail))
                previous = trail
            lines.extend([f"[{doc}.{len(content):03d}] {text}", ""])
            content.append(text)
    if len(content) < 10 or len(" ".join(content)) < 8000:
        return "short extraction"
    references = {e.text.strip().lower() for e in article.findall(".//ref//pub-id[@pub-id-type='doi']") if e.text}
    record = dict(id=doc, pmcid=pmcid, doi=doi, title=title, authors=row.get("authorString", ""),
                  journal=row["journalTitle"], date=row["firstPublicationDate"], license=license_url,
                  xml=xml_url(pmcid), xml_sha256=checksum(raw), paragraphs=len(content),
                  content_sha256=checksum("\n".join(content).encode()))
    return record, "\n".join(lines)+"\n", references


def build():
    count = tiktoken_counter()
    pilot = [json.loads(p) for p in (ROOT/"semantic-development/input/papers.jsonl").read_bytes().splitlines()]
    titles = {title_key(r["title"]) for r in pilot}
    dois = {r["doi"].lower() for r in pilot}
    hashes = {checksum("\n".join(r["paragraphs"]).encode()) for r in pilot}
    candidates = json.loads((CACHE/"candidates.json").read_bytes())
    selected, skipped, tokens = [], Counter(), 0
    for row in candidates:
        result = read_paper(row)
        if isinstance(result, str):
            skipped[result] += 1
            continue
        meta, text, refs = result
        key = title_key(meta["title"])
        if key in titles or meta["doi"] in dois or meta["content_sha256"] in hashes:
            skipped["duplicate"] += 1
            continue
        titles.add(key)
        dois.add(meta["doi"])
        hashes.add(meta["content_sha256"])
        meta["tokens"] = count(text)
        selected.append(result)
        tokens += meta["tokens"]
        if tokens >= TARGET:
            break
    print(len(selected), tokens, skipped, flush=True)
    if not 1_500_000 <= tokens <= 1_800_000:
        raise ValueError("outside size range")
    Random(SEED).shuffle(selected)
    LARGE.mkdir(exist_ok=True)
    data = "".join(p[1] for p in selected).encode()
    file = LARGE/"papers.txt"
    if file.exists() and file.read_bytes() != data:
        raise ValueError("refusing to alter a frozen corpus")
    file.write_bytes(data)
    report = plan(LARGE, LARGE_CAP, count)
    packet_dir = LARGE/"narrow-200k"
    packet_of = {}
    for ix, packet in enumerate(report["packets"]):
        text = (packet_dir/packet["file"]).read_text()
        for pid in re.findall(r"(?m)^\[([a-f0-9]{12})\] ",text):
            packet_of[pid] = ix
    items = [p[0] for p in selected]
    lookup = {p["doi"]:p["id"] for p in items}
    links = [(m["id"], lookup[d]) for m,_,refs in selected for d in refs if d in lookup and m["doi"] != d]
    stats = dict(seed=SEED, target=TARGET, source_sha256=checksum(data), papers=len(items),
                 source_tokens=report["source_tokens"], paragraphs=report["paragraphs"],
                 packets=report["packet_count"], matched_doi_links=len(links),
                 cross_packet_doi_links=sum(packet_of[i]!=packet_of[j] for i,j in links),
                 exclusions_before_cutoff=dict(skipped), journals=dict(Counter(p["journal"] for p in items)),
                 search_queries=[json.loads(path.read_bytes())["request"]["queryString"]
                                 for path in sorted(CACHE.glob("search-*.json"))])
    print(json.dumps({k:v for k,v in stats.items() if k != "search_queries"},indent=2))
    (LARGE/"manifest.json").write_text(json.dumps(dict(stats, documents=items),indent=2)+"\n")
    credits = ["# Scientific prose sources", "",
               "Selected using Europe PMC. Abstract and body paragraphs from NIH PMC open-access XML. "
               "Normalized whitespace, retained section headings, added locators and omitted non-prose material "
               "including standalone tables, figures, reference lists and supplements.", ""]
    for m in items:
        credits.append(f"- {m['id']} · {m['authors']} [{m['title']}](https://doi.org/{m['doi']}) "
                       f"· {m['journal']} · {m['date']} · [CC BY]({m['license']}) · "
                       f"[Europe PMC](https://europepmc.org/articles/{m['pmcid']})")
    (LARGE/"SOURCES.md").write_text("\n".join(credits)+"\n")


if __name__ == "__main__":
    build()
