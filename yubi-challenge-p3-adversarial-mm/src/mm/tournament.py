"""Head-to-head tournament: all agents quote into ONE shared market per round.

Agents compete for the same noise flow and are exposed to the same
adversaries, so queue position and spread competition matter here in a way
they do not in the single-agent benchmark.
"""
from __future__ import annotations

from .agents import load_agent_class
from .engine import Market
from .metrics import max_drawdown
from .scenario import SCENARIOS

DEFAULT_AGENTS = "adaptive,as_only,microprice,fixed,penny"


def build_lineup(specs: str | list[str]) -> list[tuple[str, type]]:
    if isinstance(specs, str):
        specs = [s for s in specs.split(",") if s.strip()]
    lineup, seen = [], {}
    for spec in specs:
        label, cls = load_agent_class(spec)
        n = seen.get(label, 0)
        seen[label] = n + 1
        if n:
            label = f"{label}#{n + 1}"  # duplicate names get a suffix instead of overwriting
        lineup.append((label, cls))
    return lineup


def run_tournament(specs=DEFAULT_AGENTS, rounds: int = 6, steps: int = 2000, seed: int = 7000,
                   live: bool = False, scenarios: list[str] | None = None) -> dict:
    lineup = build_lineup(specs)
    sc_names = scenarios or list(SCENARIOS)
    table = {n: {"total": 0.0, "wins": 0, "worst": float("inf"), "dd": 0.0, "halts": 0, "breaches": 0, "rounds": []}
             for n, _ in lineup}
    say = print if live else (lambda *a, **k: None)
    say(f"Tournament: {len(lineup)} agents, {rounds} rounds x {steps} steps, shared market")
    for rnd in range(rounds):
        sc = SCENARIOS[sc_names[rnd % len(sc_names)]]
        agents = {n: cls() for n, cls in lineup}

        def prog(m, i):
            eq = {n: m.equity[n][-1] for n in agents}
            lead = max(eq, key=eq.get)
            say(f"    step {i:>5}: leader {lead} {eq[lead]:,.0f}")

        m = Market(sc, agents, seed=seed + rnd, steps=steps)
        res = m.run(progress=prog if live else None)
        winner = max(res, key=lambda n: res[n].pnl)
        for n, r in res.items():
            t = table[n]
            t["total"] += r.pnl
            t["worst"] = min(t["worst"], r.pnl)
            t["dd"] = max(t["dd"], max_drawdown(r.equity))
            t["halts"] += r.halted
            t["breaches"] += r.breaches
            t["rounds"].append(round(r.pnl, 1))
        table[winner]["wins"] += 1
        say(f"  round {rnd + 1} [{sc.name}] winner: {winner}  " +
            "  ".join(f"{n}={res[n].pnl:,.0f}" for n in res))
        if live:
            say(leaderboard(table, rnd + 1))
    board = leaderboard(table, rounds)
    if not live:
        print(board)
    return {"table": table, "board": board, "rounds": rounds, "steps": steps}


def leaderboard(table: dict, rounds_done: int) -> str:
    rows = sorted(table.items(), key=lambda kv: -kv[1]["total"])
    out = [f"\n  {'#':<3}{'agent':<22}{'mean PnL':>11}{'wins':>6}{'worst':>10}{'max DD':>9}{'halts':>6}{'breach':>7}"]
    for i, (n, t) in enumerate(rows, 1):
        out.append(f"  {i:<3}{n:<22}{t['total'] / rounds_done:>11,.0f}{t['wins']:>6}{t['worst']:>10,.0f}"
                   f"{t['dd']:>9,.0f}{t['halts']:>6}{t['breaches']:>7}")
    return "\n".join(out) + "\n"
