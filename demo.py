"""Build the portable browser demo from the real v0.2 codec and public fixture."""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from compressor import Reader, sources
from integrated import CASE, freeze
from integrated_cases import COHORTS, STUDIES, episodes, questions, score

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "demo.template.html"
OUTPUT = ROOT / "demo.html"


def build_data(times=None):
    case = json.loads(CASE.read_bytes())
    layouts, *_, wrong = freeze(case)
    messages = {name: layouts[name] for name in ("full", "exact", "differential")}
    messages["merged"] = wrong
    tests = list(questions())
    grid = list(episodes())
    if times is not None:
        grid = [dict(hour=times[0], notice=times[1], goal=goal, cohort=cohort)
                for cohort in COHORTS for goal in (True, False, None)]
    results = {}
    for name, message in messages.items():
        reader = Reader(message)
        definitions = {
            cohort: {key: reader.answer(dict(type="definition", id=key, cohort=cohort))
                     for key in STUDIES}
            for cohort in COHORTS
        }
        answers = [[reader.answer(dict(type="episode", id=key, **episode)) for key in STUDIES]
                   for episode in grid]
        results[name] = dict(message=message.decode(), size=len(message),
                             score=score(reader.answer, tests)["all"],
                             definitions=definitions, answers=answers)
    return dict(studies=list(STUDIES), sources=sources(case), episodes=grid,
                layouts=results, live=times is not None)


def render(times=None):
    payload = json.dumps(build_data(times), ensure_ascii=False, separators=(",", ":"))
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("/*RESULTS*/", payload.replace("<", r"\u003c"))


def parse_times(query):
    if not query:
        return 24, 0
    fields = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
    if set(fields) != {"hour", "notice"}:
        raise ValueError
    hour, notice = (int(fields[name][0]) if fields[name][0] else None
                    for name in ("hour", "notice"))
    if any(v is not None and not 0 <= v <= 999999 for v in (hour, notice)):
        raise ValueError
    if hour is not None and notice is not None and notice > hour:
        raise ValueError
    return hour, notice


class DemoHandler(BaseHTTPRequestHandler):
    """Only serve the generated example, never the surrounding working tree."""

    def do_GET(self):
        try:
            url = urlsplit(self.path)
            if url.path != "/":
                self.send_error(404)
                return
            times = parse_times(url.query)
        except ValueError:
            self.send_error(400, "Invalid times. Use whole hours and notify before or at return.")
            return
        page = render(times).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)


def serve():
    with HTTPServer(("127.0.0.1", 0), DemoHandler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, default=OUTPUT)
    mode.add_argument("--serve", action="store_true", help="run a local interactive Python demo")
    args = parser.parse_args()
    if args.serve:
        serve()
    else:
        args.out.write_bytes(render().encode())
        print(args.out.resolve().as_uri())
