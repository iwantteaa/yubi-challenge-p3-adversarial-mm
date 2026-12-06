"""Markdown report, SVG equity chart and HTML dashboard (no third-party dependencies)."""
from __future__ import annotations

import json
import os

from .metrics import mean, std

COLORS = {"fixed": "#9aa0a6", "microprice": "#e8a33d", "as_only": "#4c8bf5", "adaptive": "#1aa260",
          "penny": "#c2185b"}


def summarize(runs: list[dict]) -> dict:
    """{scenario: {agent: stats}}"""
    grouped: dict = {}
    for x in runs:
        grouped.setdefault(x["scenario"], {}).setdefault(x["agent"], []).append(x)
    res: dict = {}
    for sc, by in grouped.items():
        res[sc] = {}
        for ag, xs in by.items():
            res[sc][ag] = {
                "pnl": mean(x["pnl"] for x in xs), "pnl_std": std(x["pnl"] for x in xs),
                "max_dd": mean(x["max_dd"] for x in xs), "sharpe": mean(x["sharpe"] for x in xs),
                "halts": sum(x["halted"] for x in xs), "n": len(xs),
                "max_abs_position": max(x["max_abs_position"] for x in xs),
            }
    return res


def paired_wins(runs: list[dict], a: str, b: str) -> dict:
    """{scenario: (wins of a over b, pairs)} on identical seeds."""
    idx = {(x["scenario"], x["seed"], x["agent"]): x["pnl"] for x in runs}
    res: dict = {}
    for (sc, seed, ag), p in idx.items():
        if ag != a or (sc, seed, b) not in idx:
            continue
        w, n = res.get(sc, (0, 0))
        res[sc] = (w + (p > idx[(sc, seed, b)]), n + 1)
    return res


def _pct(a: float, b: float) -> str:
    if abs(b) < 1e-9:
        return "n/a"
    return f"{(a - b) / abs(b) * 100:+.0f}%"


def write_report(r: dict) -> str:
    runs, agents, scs = r["runs"], r["agents"], r["scenarios"]
    S = summarize(runs)
    L = []
    L.append("# Benchmark report: adversarial market making\n")
    L.append(f"Profile `{r['profile']}`: {len(r['seeds'])} seeds ({r['seeds'][0]}..{r['seeds'][-1]}), "
             f"{r['steps']} steps per run, {len(runs)} runs, {r['elapsed_s']} s.\n")
    L.append("PnL and drawdown are in tick x lot units, marked to the true fair value. "
             "Sharpe = mean/std of 100-step equity changes (not annualised). "
             "`halts` = runs in which the risk gateway's drawdown kill-switch fired.\n")

    L.append("## 1. Results by scenario (mean over seeds)\n")
    L.append("| scenario | agent | PnL | PnL std | max DD | Sharpe | halts |")
    L.append("|---|---|---:|---:|---:|---:|---:|")
    for sc in scs:
        best = max(agents, key=lambda a: S[sc][a]["pnl"])
        for a in agents:
            s = S[sc][a]
            name = f"**{a}**" if a == best else a
            L.append(f"| {sc} | {name} | {s['pnl']:,.0f} | {s['pnl_std']:,.0f} | {s['max_dd']:,.0f} | "
                     f"{s['sharpe']:.2f} | {s['halts']}/{s['n']} |")
    L.append("")

    L.append("## 2. Adaptive vs each baseline, paired on identical seeds\n")
    others = [a for a in agents if a != "adaptive"]
    L.append("| scenario | " + " | ".join(f"vs {o}: wins / PnL diff" for o in others) + " | DD vs as_only |")
    L.append("|---|" + "---|" * len(others) + "---|")
    tot = {o: [0, 0] for o in others}
    for sc in scs:
        cells = []
        for o in others:
            w, n = paired_wins(runs, "adaptive", o)[sc]
            tot[o][0] += w
            tot[o][1] += n
            cells.append(f"{w}/{n}, {_pct(S[sc]['adaptive']['pnl'], S[sc][o]['pnl'])}")
        dd = _pct(S[sc]["adaptive"]["max_dd"], S[sc]["as_only"]["max_dd"])
        L.append(f"| {sc} | " + " | ".join(cells) + f" | {dd} |")
    L.append("| **all** | " + " | ".join(f"**{tot[o][0]}/{tot[o][1]}**" for o in others) + " | |")
    L.append("")

    if r.get("ablation"):
        L.append("## 3. Ablation: what each defence buys (adaptive variants, same seeds)\n")
        variants = list(dict.fromkeys(x["variant"] for x in r["ablation"]))
        L.append("| variant | " + " | ".join(scs) + " |")
        L.append("|---|" + "---:|" * len(scs))
        for v in variants:
            row = {x["scenario"]: x for x in r["ablation"] if x["variant"] == v}
            L.append(f"| {v} | " + " | ".join(f"{row[s]['pnl']:,.0f} (DD {row[s]['max_dd']:,.0f})" for s in scs) + " |")
        L.append("")

    if r.get("robustness"):
        L.append("## 4. Robustness: perturbed regimes never seen in tuning\n")
        L.append("| perturbation | scenario | as_only PnL / DD | adaptive PnL / DD | breaches | halts |")
        L.append("|---|---|---:|---:|---:|---:|")
        rb = r["robustness"]
        for p in dict.fromkeys(x["perturbation"] for x in rb):
            for sc in scs:
                a = next(x for x in rb if x["perturbation"] == p and x["scenario"] == sc and x["agent"] == "as_only")
                b = next(x for x in rb if x["perturbation"] == p and x["scenario"] == sc and x["agent"] == "adaptive")
                L.append(f"| {p} | {sc} | {a['pnl']:,.0f} / {a['max_dd']:,.0f} | {b['pnl']:,.0f} / {b['max_dd']:,.0f} | "
                         f"{a['breaches'] + b['breaches']} | {a['halts'] + b['halts']} |")
        L.append("")

    L.append("## 5. Safety invariants\n")
    br = sum(x["breaches"] for x in runs) + sum(x["breaches"] for x in r.get("robustness", []))
    mx = max(x["max_abs_position"] for x in runs)
    rej = sum(x["rejected"] for x in runs)
    trim = sum(x["trimmed"] for x in runs)
    halts = sum(x["halted"] for x in runs)
    L.append(f"- Inventory-limit breaches: **{br}** (limit 40 lots, enforced on worst case incl. all resting orders)")
    L.append(f"- Largest |position| reached in any run: {mx} lots")
    L.append(f"- Orders rejected by the gateway: {rej}; orders trimmed to fit inventory headroom: {trim}")
    L.append(f"- Kill-switch halts (drawdown) in benchmark runs: {halts}, by agent: " +
             ", ".join(f"{a} {sum(x['halted'] for x in runs if x['agent'] == a)}" for a in agents))
    L.append("")
    L.append("Equity curves: see `equity.svg` (mean equity across seeds per scenario).\n")
    return "\n".join(L)


def equity_svg(curves: dict, steps: int) -> str:
    scs = list(curves)
    cols, W, H, pad = 3, 330, 210, 34
    rows = (len(scs) + cols - 1) // cols
    tw, th = cols * W, rows * H + 40
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{tw}" height="{th}" viewBox="0 0 {tw} {th}" '
           f'font-family="Helvetica,Arial,sans-serif" font-size="11">',
           f'<rect width="{tw}" height="{th}" fill="#ffffff"/>']
    agents = list(next(iter(curves.values())).keys())
    for i, a in enumerate(agents):
        x = 12 + i * 120
        out.append(f'<rect x="{x}" y="12" width="14" height="4" fill="{COLORS.get(a, "#000")}"/>'
                   f'<text x="{x + 20}" y="18">{a}</text>')
    for k, sc in enumerate(scs):
        ox, oy = (k % cols) * W, 40 + (k // cols) * H
        series = curves[sc]
        lo = min(min(v) for v in series.values())
        hi = max(max(v) for v in series.values())
        lo, hi = min(lo, 0.0), max(hi, 1.0)
        pw, ph = W - pad - 12, H - pad - 22

        def X(i, n):
            return ox + pad + pw * i / max(1, n - 1)

        def Y(v):
            return oy + 18 + ph * (1 - (v - lo) / (hi - lo))
        out.append(f'<text x="{ox + pad}" y="{oy + 12}" font-weight="bold">{sc}</text>')
        out.append(f'<rect x="{ox + pad}" y="{oy + 18}" width="{pw}" height="{ph}" fill="none" stroke="#ddd"/>')
        out.append(f'<line x1="{ox + pad}" x2="{ox + pad + pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="#bbb" stroke-dasharray="3,3"/>')
        out.append(f'<text x="{ox + pad - 4}" y="{oy + 22}" text-anchor="end">{hi:,.0f}</text>')
        out.append(f'<text x="{ox + pad - 4}" y="{oy + 18 + ph}" text-anchor="end">{lo:,.0f}</text>')
        out.append(f'<text x="{ox + pad + pw}" y="{oy + 18 + ph + 12}" text-anchor="end">step {steps}</text>')
        for a, v in series.items():
            pts = " ".join(f"{X(i, len(v)):.1f},{Y(y):.1f}" for i, y in enumerate(v))
            w = 2.2 if a == "adaptive" else 1.3
            out.append(f'<polyline fill="none" stroke="{COLORS.get(a, "#000")}" stroke-width="{w}" points="{pts}"/>')
    out.append("</svg>")
    return "\n".join(out)


def dashboard_html(result: dict) -> str:
    """Self-contained interactive dashboard: the results are embedded, so it opens by double-click."""
    tpl_path = os.path.join(os.path.dirname(__file__), "dashboard_template.html")
    with open(tpl_path, encoding="utf-8") as f:
        tpl = f.read()
    data = json.dumps(result, separators=(",", ":")).replace("</", "<\\/")
    return tpl.replace("/*__DATA__*/null", data)
