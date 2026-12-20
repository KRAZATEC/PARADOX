"""A standalone view of the paired comparisons, with no browser dependencies."""

from html import escape
from math import ceil
from typing import Any

from benchmarks.config import LABELS
from research.study import PROFILES

Row = dict[str, Any]
STYLE = """
:root{font:16px/1.55 system-ui;color:#e2eefb;background:#081321}
body{margin:3rem auto;padding:0 4%;max-width:1060px}
h1{font-size:clamp(2em,4vw,3.5em);letter-spacing:-.035em;line-height:1.1}
h2,summary{color:#59e4dc}section{margin:2rem 0;padding:1.3rem;background:#101e32;
border-radius:14px;overflow:auto}summary{cursor:pointer}p{max-width:80ch;color:#bfd2ea}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:.55rem;border-bottom:1px solid #30415a;white-space:nowrap}
th:first-child{text-align:left}thead{color:#b0c6dd;font-size:.85em}
.track{position:relative;width:35%;min-width:130px;background:linear-gradient(to right,
transparent 49.7%,#7891b0 49.7% 50.3%,transparent 50.3%)}
.track i,.track b{position:absolute;top:50%;background:#56e8e0;height:3px}
.track b{width:11px;height:11px;border-radius:50%;transform:translate(-50%,-40%)}
.axis{display:flex;justify-content:space-between}
strong{color:#ffc271}a{color:#8beaff;margin-right:1rem}
@media print{*{color:black!important}section{break-inside:avoid}}
"""


def chart(rows: list[Row], limit: int) -> str:
    body = ""
    for row in rows:
        start = 50 + 50 * row["lower"] / limit
        width = 50 * (row["upper"] - row["lower"]) / limit
        center = 50 + 50 * row["mean"] / limit
        body += f"""<tr><th>{escape(row["contrast"])}</th>
<td>{row["mean"]:+.2f}</td>
<td class="track"><i style="left:{start}%;width:{width}%"></i>
<b style="left:{center}%"></b></td>
<td>[{row["lower"]:+.2f}, {row["upper"]:+.2f}]</td>
<td>{row["positive"]} / {row["zero"]} / {row["negative"]}</td></tr>"""
    return f"""<table><thead><tr><th>Contrast</th><th>Units</th>
<th><div class="axis"><span>−{limit}</span><span>0</span><span>+{limit}</span></div></th>
<th>95% interval</th><th>More / equal / fewer</th></tr></thead>
<tbody>{body}</tbody></table>"""


def render(rows: list[Row], summaries: list[Row], paired: list[Row]) -> str:
    units = [r for r in paired if r["metric"] == "fulfilled_units"]
    limit = 1 + ceil(max(abs(r[k]) for r in units for k in ("lower", "upper")))
    blocks = ""
    for p in PROFILES:
        means = {(r["policy"], r["metric"]): r["mean"] for r in summaries if r["profile"] == p}
        unsafe = [r for r in rows if r["profile"] == p and r["unsafe"]]
        exceeded = sum(r["overallocated_units"] > 0 for r in unsafe)
        grid = ""
        for policy, label in LABELS.items():
            if policy == "B1":
                continue
            grid += f"<tr><th>{policy} · {escape(label)}</th>"
            for metric in (
                "fulfilled_units",
                "acceptance_ratio",
                "fairness",
                "messages",
                "recovery_ticks",
            ):
                v = means[policy, metric]
                grid += "<td>—</td>" if v is None else f"<td>{v:.3f}</td>"
            grid += "</tr>"
        blocks += f"""<section><h2>{p.title()}</h2>
{chart([r for r in units if r["profile"] == p], limit)}
<details open><summary>Policy means</summary><table><thead><tr><th>Policy</th>
<th>Units</th><th>Acceptance</th><th>Fairness</th><th>Messages</th>
<th>Recovery ticks</th></tr></thead><tbody>{grid}</tbody></table></details>
<p><strong>B1 · intentionally unsafe</strong> exceeded capacity on
{exceeded} of {len(unsafe)} traces. Excluded from comparisons.</p></section>"""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PARADOX · Paired admission study</title><style>{STYLE}</style>
<main>PARADOX　 /　 PHASE 11　 /　 SIMULATION
<h1>How did PARD affect admissions?</h1>
<p>Each dot shows the mean of B5 minus the named policy on the same 12 demand traces.
Right of zero favors PARD. Lines show 95% paired bootstrap intervals over seeds.
Each trace offers eight requests to three nodes sharing 12 seats.</p>
<a href="observations.csv">Raw metrics</a><a href="paired.csv">Paired differences</a>
<a href="verified.json">Run manifest</a>{blocks}
<p>All times are virtual. A dash means unavailable. Recovery uses tick 15 as a
reference even on the connected schedule. The 10,000 resamples describe sensitivity
to these demand draws. The schedules are fixed and the intervals are exploratory.</p>
</main></html>"""
