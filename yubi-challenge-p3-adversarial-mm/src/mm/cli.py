"""Command line: python -m mm.cli {bench,tournament,run} ..."""
from __future__ import annotations

import argparse
import sys

from .agents import load_agent_class
from .bench import PROFILES, run_bench
from .engine import run_single
from .metrics import max_drawdown, sharpe
from .scenario import SCENARIOS
from .tournament import DEFAULT_AGENTS, run_tournament


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mm", description="Adversarial market-making simulator")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("bench", help="benchmark agents x scenarios x seeds and write a report")
    b.add_argument("--profile", choices=list(PROFILES), default="sample")
    b.add_argument("--out", default="results")
    b.add_argument("--steps", type=int)
    b.add_argument("--no-extras", action="store_true", help="skip ablation and robustness runs")

    t = sub.add_parser("tournament", help="all agents in one shared market")
    t.add_argument("--agents", default=DEFAULT_AGENTS,
                   help="comma list of built-ins and/or path/to/file.py:ClassName")
    t.add_argument("--rounds", type=int, default=6)
    t.add_argument("--steps", type=int, default=2000)
    t.add_argument("--seed", type=int, default=7000)
    t.add_argument("--live", action="store_true", help="print progress and leaderboard after every round")

    r = sub.add_parser("run", help="single run, prints a summary")
    r.add_argument("--agent", default="adaptive")
    r.add_argument("--scenario", choices=list(SCENARIOS), default="toxic_bursts")
    r.add_argument("--seed", type=int, default=1)
    r.add_argument("--steps", type=int, default=1500)

    sv = sub.add_parser("serve", help="serve the web front end (home, simulator, dashboard) on localhost")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--no-browser", action="store_true")

    a = p.parse_args(argv)
    if a.cmd == "serve":
        return serve(a.port, not a.no_browser)
    if a.cmd == "bench":
        res = run_bench(a.profile, a.out, steps=a.steps, extras=not a.no_extras)
        breaches = sum(x["breaches"] for x in res["runs"])
        return 1 if breaches else 0
    if a.cmd == "tournament":
        run_tournament(a.agents, rounds=a.rounds, steps=a.steps, seed=a.seed, live=a.live)
        return 0
    if a.cmd == "run":
        label, cls = load_agent_class(a.agent)
        res = run_single(cls(), SCENARIOS[a.scenario], a.seed, a.steps, name=label)
        print(f"{label} on {a.scenario} seed={a.seed}: PnL {res.pnl:,.0f}  maxDD {max_drawdown(res.equity):,.0f}  "
              f"Sharpe {sharpe(res.equity):.2f}  fills {res.fills}  max|pos| {res.max_abs_position}  "
              f"breaches {res.breaches}  halted {res.halted} ({res.halt_reason})")
        return 0
    return 2


def serve(port: int = 8000, open_browser: bool = True) -> int:
    """Static server rooted at the repo, so web/ can link to results/."""
    import functools
    import http.server
    import os
    import webbrowser

    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if not os.path.exists(os.path.join(root, "results", "dashboard.html")):
        print("note: results/dashboard.html not found yet; run `make bench` (or .\\run.ps1 bench) to generate it")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
    url = f"http://localhost:{port}/web/index.html"
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"serving {root} at {url}  (Ctrl+C to stop)")
        if open_browser:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
