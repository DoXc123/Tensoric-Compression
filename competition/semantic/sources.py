"""Public development corpus. Download only when explicitly invoked with --fetch."""
from argparse import ArgumentParser
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree as ET
import time

CACHE = Path(__file__).resolve().parents[2] / "runs" / "semantic-sources"
PLOS = "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.{}&type=manuscript"
PILOT = {"A": "0228969", "B": "0296795", "C": "818749"}
CANDIDATES = {
    "grit": "0269448 0209319 0224814 0235396 0137501",
    "resilience": "0309197 0187954 0140322 0341581 0237038 0293079 0297913",
    "engagement": "0288012 0340391 0274229 0225770 0297508 0255191 0205828",
    "efficacy": "0275672 0297517 0322104 0209155 0333813 0215698 0323731",
    "delay": "0190806 0148054 0207912 0318845 0339965 0272987",
    "burnout": "0251257 0297843 0261887 0258100 0267175 0242241 0310281",
}


def url(code):
    if code == "818749":
        return "https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2022.818749/xml/nlm"
    return PLOS.format(code)


def candidates():
    yield from PILOT.items()
    for codes in CANDIDATES.values():
        for code in codes.split():
            yield code, code


def fetch():
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, code in candidates():
        path = CACHE / (name + ".xml")
        if path.exists():
            continue
        try:
            with urlopen(url(code), timeout=20) as response:
                data = response.read()
            article = ET.fromstring(data)
            if article.find("body") is None or not any(
                    e.text and e.text.endswith("." + code)
                    for e in article.findall("./front/article-meta/article-id")):
                raise ValueError("unexpected source")
            path.write_bytes(data)
            print(name, len(data), flush=True)
        except (OSError, ValueError, ET.ParseError) as exc:
            print(name, str(exc), flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", required=True)
    parser.parse_args()
    fetch()
