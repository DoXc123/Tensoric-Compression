"""Read-only pilot inspection and offline proposal. Never dispatch or change the stopped run."""
import json
import re

from competition.semantic import prose_live as live, prose_packets as pp, prose_prompts as pr
from supervisor.contracts import digest
from supervisor.provider import tiktoken_counter


def inspect(root, corpus, count):
    def load(path):
        return json.loads(path.read_bytes())

    source = live.source_text(corpus)
    plan = load(root / "plan.json")
    if digest(source) != plan["corpus_sha256"]:
        raise ValueError("pilot source mismatch")
    calls = root / "calls"
    wide = calls / "tensoric-wide"
    request = load(wide / "body.json")["messages"][-1]["content"]
    artifact = load(root / "artifacts/tensoric-wide.json")
    account = artifact["value"]
    result = load(wide / "provider.json")
    if (source not in request or json.loads(result["content"])["account"] != account
            or count(account) != artifact["tokens"]):
        raise ValueError("wide input or artifact mismatch")
    # Only complete literal locators. Do not silently expand abbreviated citation ranges.
    valid = set(re.findall(r"(?m)^\[([a-f0-9]{12}\.\d+)\] ", source))
    refs = re.findall(r"\b[a-f0-9]{12}\.\d+\b", account)
    cited = {r.split(".")[0] for r in refs if r in valid}
    papers = {r.split(".")[0] for r in valid}
    notes = {}
    packets = live.packet_texts(corpus, plan["cap"])
    if "".join(text for _, text in packets) != source:
        raise ValueError("packet reconstruction failed")
    for n, (name, block) in enumerate(packets, 1):
        folder = calls / f"tensoric-narrow-{n:02d}"
        if not (folder / "provider.json").exists():
            notes[name] = dict(state="pending" if (folder / "pending.json").exists() else "no receipt")
            continue
        r = load(folder / "provider.json")
        usage = r["usage"]
        notes[name] = dict(state=r["finish_reason"], generated=usage["completion_tokens"],
                           reasoning=usage["completion_tokens_details"]["reasoning_tokens"],
                           visible_tokens=count(r["content"]), source_tokens=count(block))
    name, block = max(packets, key=lambda pair: count(pair[1]))
    rows = pr.prompts()
    stage = rows["notes"] + " Limit the visible note to 1,500 tokens including paragraph locators."
    prompt = live.build_prompt(rows["common"], rows["tensoric"], stage,
                               f"packet {name}\n" + block, "notes")
    reserved = max(count(prompt) + 1024, count(block) + pp.FRAMING) + pp.CARRY
    if reserved > pp.PILOT_CAP:
        raise ValueError("calibration would overflow")
    return dict(model=plan["model"], source_sha256=plan["corpus_sha256"],
                stopped=(root / "STOP").exists(), notes=notes,
                wide=dict(artifact_tokens=count(account), account_sha256=digest(account),
                          usage=result["usage"], full_source_in_request=True,
                          literal_references=len(refs), distinct_literal_references=len(set(refs)),
                          invalid_literal_references=sorted(set(refs) - valid),
                          papers=len(papers), papers_cited=len(cited), uncited=sorted(papers-cited)),
                proposed_calibration=dict(status="offline only, new condition, no retries",
                    packet=name, stage=stage, prompt_sha256=digest(prompt),
                    prompt_tokens=count(prompt), conservative_input_with_reserves=reserved,
                    cap=pp.PILOT_CAP, generation_cap=12288, visible_note_target=1500,
                    reasoning_included=True, max_usd_at_project_rates=0.013144))


if __name__ == "__main__":
    print(json.dumps(inspect(live.DEFAULT_ROOT, pp.PILOT, tiktoken_counter()), indent=2))
