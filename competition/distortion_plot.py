"""Render the competition control from its saved measurements, without dependencies."""
from pathlib import Path
import json

from competition.protocol_audit import CAPS


def render(report):
    result = report["results"]["calibrated"]
    n = result["uncapped"]["total"]
    if report["mode"] != "offline" or report["model_calls"]:
        raise ValueError("this figure describes the deterministic control")
    items = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 470" role="img" '
             'aria-labelledby="title description">',
             '<title id="title">Study decisions preserved at five register budgets</title>',
             '<desc id="description">Calibrated lookup supplies the evidence. Both layouts '
             'preserve all decisions at the largest budget. Values are listed below the figure.</desc>',
             '<rect width="920" height="470" fill="#f7f8f6" rx="14"/>',
             '<g font-family="system-ui,sans-serif" fill="#132c35">']
    def label(x, y, value, size=16, anchor="start", bold=400, color="#132c35"):
        items.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                     f'font-weight="{bold}" fill="{color}">{value}</text>')
    label(38, 45, "What survives a smaller register?", 28, bold=700)
    label(38, 76, f'{n:,} synthetic studies  ·  Exact decisions with complete citations  ·  No model calls')
    label(38, 119, "Token cap", 14, bold=600)
    label(151, 119, "Tensoric retention", 14, bold=600, color="#096453")
    label(758, 119, "Plain", 14, "end", 600)
    label(877, 119, "Tensoric", 14, "end", 600)
    for i, cap in enumerate(CAPS):
        y = 138 + 52*i
        plain, kept = (result["cells"][f"{layout}-{cap}"]["passed"]
                       for layout in ("plain", "tensoric"))
        label(38, y+21, f"{cap//1000}K", 17, bold=600)
        items.append(f'<rect x="151" y="{y}" width="448" height="28" fill="#dfe6e5"/>')
        items.append(f'<rect x="151" y="{y}" width="{448*kept/n:.2f}" height="28" fill="#107463"/>')
        label(664, y+20, f"{kept/n:.1%}", 16, "end", 600, "#096453")
        label(758, y+20, f"{plain:,}", 17, "end")
        label(877, y+20, f"{kept:,}", 17, "end", 600)
    label(38, 418, "Each study needs its regular rule, pilot exception or conflict, and every supporting source.", 16)
    label(38, 445, "Site-aware lookup selects the evidence before packing. Only the storage budget varies.", 15,
          color="#425d65")
    return "\n".join(items + ["</g></svg>"])


if __name__ == "__main__":
    print(render(json.loads(Path(__file__).with_name("distortion-preflight.json").read_bytes())))
