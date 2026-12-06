"""Benchmark harness: agents x scenarios x seeds, ablations, robustness, report."""
from __future__ import annotations

import json
import os
import time

from .agents import REGISTRY, AdaptiveMM
from .engine import run_single
from .metrics import downsample, max_drawdown, mean, sharpe, std
from .report import dashboard_html, equity_svg, write_report
from .scenario import SCENARIOS

PROFILES = {
    # dev seeds were used for tuning; sample/full seeds were never looked at while tuning
    "dev": {"seeds": list(range(1, 6)), "steps": 1500},
    "sample": {"seeds": list(range(1001, 1013)), "steps": 1500},
    "full": {"seeds": list(range(2001, 2041)), "steps": 5000},
}
BENCH_AGENTS = ["fixed", "microprice", "as_only", "adaptive"]
ABLATIONS = {
    "adaptive (full)": {},
    "- no quote pulling": {"pull_threshold": 99.0},
    "- no learned signals": {"warmup": 10**9},
    "- no toxicity widening": {"tox_coef": 0.0},
}
PERTURB = {"vol x1.5": {"vol_mult": 1.5}, "informed x2": {"informed_mult": 2.0}}


def _row(agent: str, scenario: str, seed: int, r) -> dict:
    return {
        "agent": agent, "scenario": scenario, "seed": seed, "pnl": round(r.pnl, 2),
        "max_dd": round(max_drawdown(r.equity), 2), "sharpe": round(sharpe(r.equity), 3),
        "fills": r.fills, "volume": r.volume, "breaches": r.breaches,
        "max_abs_position": r.max_abs_position, "halted": r.halted, "halt_reason": r.halt_reason,
        "rejected": r.rejected, "trimmed": r.trimmed, "errors": r.errors,
    }


def run_bench(profile: str = "sample", out: str = "results", seeds=None, steps=None,
              quiet: bool = False, extras: bool = True) -> dict:
    cfg = PROFILES[profile]
    seeds = seeds or cfg["seeds"]
    steps = steps or cfg["steps"]
    say = (lambda *a: None) if quiet else (lambda *a: print(*a, flush=True))
    t0 = time.time()
    runs, curves = [], {}
    say(f"benchmark profile={profile} seeds={seeds[0]}..{seeds[-1]} ({len(seeds)}) steps={steps}")
    for sc_name, sc in SCENARIOS.items():
        for agent in BENCH_AGENTS:
            eqs = []
            for seed in seeds:
                r = run_single(REGISTRY[agent](), sc, seed, steps, name=agent)
                runs.append(_row(agent, sc_name, seed, r))
                eqs.append(r.equity)
            curves.setdefault(sc_name, {})[agent] = downsample([mean(c) for c in zip(*eqs)])
        say(f"  {sc_name:<14} done ({time.time() - t0:5.1f}s)")

    ablation, robust = [], []
    if extras:
        for label, kw in ABLATIONS.items():
            for sc_name, sc in SCENARIOS.items():
                if not kw:  # reuse the main runs
                    pn = [x["pnl"] for x in runs if x["agent"] == "adaptive" and x["scenario"] == sc_name]
                    dd = [x["max_dd"] for x in runs if x["agent"] == "adaptive" and x["scenario"] == sc_name]
                else:
                    rs = [run_single(AdaptiveMM(**kw), sc, s, steps) for s in seeds]
                    pn, dd = [r.pnl for r in rs], [max_drawdown(r.equity) for r in rs]
                ablation.append({"variant": label, "scenario": sc_name, "pnl": mean(pn), "max_dd": mean(dd)})
        say(f"  ablations      done ({time.time() - t0:5.1f}s)")
        rseeds = seeds[: max(4, len(seeds) // 2)]
        for plabel, pkw in PERTURB.items():
            for sc_name, sc in SCENARIOS.items():
                psc = sc.perturbed(**pkw)
                for agent in ("as_only", "adaptive"):
                    rs = [run_single(REGISTRY[agent](), psc, s, steps, name=agent) for s in rseeds]
                    robust.append({"perturbation": plabel, "scenario": sc_name, "agent": agent,
                                   "pnl": mean(r.pnl for r in rs), "max_dd": mean(max_drawdown(r.equity) for r in rs),
                                   "breaches": sum(r.breaches for r in rs), "halts": sum(r.halted for r in rs)})
        say(f"  robustness     done ({time.time() - t0:5.1f}s)")

    result = {"profile": profile, "seeds": seeds, "steps": steps, "agents": BENCH_AGENTS,
              "scenarios": list(SCENARIOS), "runs": runs, "ablation": ablation, "robustness": robust,
              "curves": curves, "elapsed_s": round(time.time() - t0, 1)}
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "results.json"), "w") as f:
            json.dump(result, f, indent=1)
        with open(os.path.join(out, "equity.svg"), "w") as f:
            f.write(equity_svg(curves, steps))
        with open(os.path.join(out, "dashboard.html"), "w", encoding="utf-8") as f:
            f.write(dashboard_html(result))
        md = write_report(result)
        with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
            f.write(md)
        say("")
        say(md)
        say(f"wrote {out}/report.md, {out}/results.json, {out}/equity.svg, {out}/dashboard.html")
    total_breaches = sum(x["breaches"] for x in runs) + sum(x["breaches"] for x in robust)
    say(f"TOTAL inventory-limit breaches across {len(runs)} benchmark runs (+ robustness runs): {total_breaches}")
    return result

