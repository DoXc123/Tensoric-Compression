"""Search Europe PMC and cache the corresponding NIH open-access XML. Run explicitly with --fetch."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
import json
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2] / "runs"
CACHE = ROOT / "epmc-behavior-01"
API = "https://www.ebi.ac.uk/europepmc/webservices/rest/"
TITLES = [
    'grit OR perseverance',
    'procrastination OR "self-regulated learning"',
    '"academic engagement" OR "student engagement" OR "work engagement" OR "learning engagement"',
    'burnout',
    '"self-efficacy"',
    'resilience',
    '"self-control" OR "self-regulation"',
    '"achievement motivation" OR "academic motivation" OR "intrinsic motivation" OR "goal orientation"',
]
EXCLUDE = re.compile(r'\b(protocol|erratum|retract\w*|corrigendum|correction|editorial|commentary|reply|withdrawn)\b',re.I)


def get(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=25) as response:
                return response.read()
        except OSError as exc:
            if attempt == 2 or getattr(exc, 'code', 0) in (400, 403, 404):
                raise
            sleep(3 * (attempt + 1))


def search(i, terms):
    query = (f'TITLE:({terms}) AND (JOURNAL:"PLoS One" OR JOURNAL:"Front Psychol" '
             'OR JOURNAL:"BMC Psychol" OR JOURNAL:"Front Public Health" OR JOURNAL:"BMC Med Educ") '
             'AND OPEN_ACCESS:y AND LANG:eng AND FIRST_PDATE:[2014-01-01 TO 2025-12-31]')
    file = CACHE / f"search-{i}.json"
    if not file.exists():
        data = get(API + 'search?' + urlencode(dict(query=query, format='json', pageSize=500)))
        json.loads(data)['resultList']
        file.write_bytes(data)
        sleep(0.5)
    result = json.loads(file.read_bytes())
    rows = []
    for r in result['resultList']['result']:
        if not re.fullmatch('PMC[0-9]+', r.get('pmcid','')) or not r.get('doi'):
            continue
        title = r.get('title','')
        if not title or EXCLUDE.search(title):
            continue
        if terms == 'resilience' and not re.search(
            'psych|student|academic|worker|mental|person|social|scale|resilience in|adolescen|burnout|teacher|nurs|well.being|self.efficacy', title, re.I):
            continue
        rows.append(r)
    # Favor instrument and measurement work, then retain Europe PMC relevance order.
    rows.sort(key=lambda r: not re.search(
        r'psychometric|invariance|scales?\b|validat|factor structure|reliability|questionnaire|inventory|measur',r['title'],re.I))
    print(terms, result['hitCount'], len(rows), flush=True)
    return rows


def xml_url(pmcid):
    return f"https://pmc-oa-opendata.s3.amazonaws.com/{pmcid}.1/{pmcid}.1.xml"


def download(row):
    pmcid = row["pmcid"]
    path = CACHE / f"{pmcid}.xml"
    try:
        if not path.exists():
            data = get(xml_url(pmcid))
            root = ET.fromstring(data)
            if root.find('body') is None:
                raise ValueError('missing body')
            path.write_bytes(data)
            sleep(0.25)
        return path.stat().st_size
    except (OSError, ValueError, ET.ParseError) as exc:
        print(pmcid, str(exc)[:100], flush=True)
        return 0


def fetch(limit):
    CACHE.mkdir(exist_ok=True)
    old = set(json.loads(p)['doi'].lower() for p in
              (ROOT / 'semantic-development/input/papers.jsonl').read_bytes().splitlines())
    queries = [search(i,t) for i,t in enumerate(TITLES)]
    selected = []
    for cycle in zip_longest(*queries):
        for row in cycle:
            if row and row['doi'].lower() not in old:
                old.add(row['doi'].lower())
                selected.append(row)
    selected = selected[:limit]
    (CACHE/'candidates.json').write_text(json.dumps(selected, indent=2))
    print('candidates',len(selected),flush=True)
    with ThreadPoolExecutor(3) as pool:
        for i, size in enumerate(pool.map(download, selected), 1):
            if i % 25 == 0:
                print(i,'attempted',len(list(CACHE.glob('PMC*.xml'))),'cached',flush=True)
    print('cached',len(list(CACHE.glob('PMC*.xml'))))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', required=True, action='store_true')
    parser.add_argument('--limit',type=int,default=300)
    fetch(parser.parse_args().limit)
