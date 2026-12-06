"""Discrete-time market simulation.

Each step:
  1. fair value F moves (diffusion, regime, bursts, jumps)
  2. background LP re-quotes; noise, informed, burst, sniper, spoofer act
     -> they trade against whatever agent quotes are resting (stale by one step)
  3. agent equity is marked at F
  4. each agent (random order) goes through its RiskGateway: old quotes
     cancelled, observation built, new quotes validated and placed
Fully deterministic given (scenario, agents, seed, steps).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .agents.base import Observation
from .book import Fill, OrderBook
from .risk import RiskGateway, RiskLimits
from .scenario import FairValue, Scenario, build_participants


@dataclass
class AgentResult:
    name: str
    pnl: float
    equity: list[float]
    positions: list[int]
    fills: int
    volume: int
    breaches: int
    max_abs_position: int
    halted: bool
    halt_reason: str | None
    rejected: int
    trimmed: int
    errors: int


class Market:
    def __init__(self, scenario: Scenario, agents: dict, seed: int = 0, steps: int = 1500,
                 limits: RiskLimits | None = None, F0: float = 10000.0, check_book: bool = False) -> None:
        self.sc = scenario
        self.rng = random.Random(seed)
        self.book = OrderBook()
        self.F = F0
        self.t = 0
        self.steps = steps
        self.limits = limits or RiskLimits()
        self.check_book = check_book
        self.fv = FairValue(scenario)
        self.participants = build_participants(scenario, self.fv, F0)
        self.gateways = {n: RiskGateway(n, a, self.limits) for n, a in agents.items()}
        self.accounts: dict[str, list] = {}
        for n in list(self.gateways) + [p.name for p in self.participants]:
            self.accounts[n] = [0, 0.0]
        self.tape: dict[str, list] = {n: [] for n in self.gateways}
        self.own: dict[str, list] = {n: [] for n in self.gateways}
        self.equity: dict[str, list[float]] = {n: [] for n in self.gateways}
        self.positions: dict[str, list[int]] = {n: [] for n in self.gateways}
        self.fill_count = {n: 0 for n in self.gateways}
        self.volume = {n: 0 for n in self.gateways}
        self.breaches = {n: 0 for n in self.gateways}
        self.max_abs = {n: 0 for n in self.gateways}

    # ------------------------------------------------------------ plumbing
    def apply(self, fills: list[Fill]) -> None:
        acc, gws, maxp = self.accounts, self.gateways, self.limits.max_position
        for f in fills:
            s, px, q = f.taker_side, f.price, f.qty
            mk = acc.setdefault(f.maker, [0, 0.0])
            tk = acc.setdefault(f.taker, [0, 0.0])
            mk[0] -= s * q
            mk[1] += s * px * q
            tk[0] += s * q
            tk[1] -= s * px * q
            for n in self.tape:
                self.tape[n].append((px, q, s))
            for who, side in ((f.maker, -s), (f.taker, s)):
                if who in gws:
                    self.own[who].append((px, q, side))
                    self.fill_count[who] += 1
                    self.volume[who] += q
                    p = abs(acc[who][0])
                    if p > self.max_abs[who]:
                        self.max_abs[who] = p
                    if p > maxp:
                        self.breaches[who] += 1

    def ioc(self, owner: str, side: int, px: int, qty: int) -> None:
        oid, fills = self.book.limit(owner, side, px, qty)
        if fills:
            self.apply(fills)
        if oid is not None:
            self.book.cancel(oid)

    def drain(self, name: str) -> None:
        self.tape[name] = []
        self.own[name] = []

    def observe(self, name: str) -> Observation:
        b = self.book
        acct = self.accounts[name]
        obs = Observation(
            step=self.t, steps_total=self.steps,
            best_bid=b.best_bid, best_ask=b.best_ask, mid=b.mid(),
            bids=b.depth(1, 5), asks=b.depth(-1, 5),
            trades=self.tape[name], fills=self.own[name],
            position=acct[0], cash=acct[1], max_position=self.limits.max_position,
        )
        self.tape[name] = []
        self.own[name] = []
        return obs

    # ------------------------------------------------------------ loop
    def step(self) -> None:
        self.fv.update(self)
        for p in self.participants:
            p.act(self)
        for n in self.gateways:
            a = self.accounts[n]
            self.equity[n].append(a[1] + a[0] * self.F)
            self.positions[n].append(a[0])
        order = list(self.gateways.values())
        self.rng.shuffle(order)
        for gw in order:
            gw.step(self)
        if self.check_book:
            self.book.check_integrity()
        self.t += 1

    def run(self, progress=None) -> dict[str, AgentResult]:
        for i in range(self.steps):
            self.step()
            if progress and (i + 1) % 500 == 0:
                progress(self, i + 1)
        return self.results()

    def results(self) -> dict[str, AgentResult]:
        out = {}
        for n, gw in self.gateways.items():
            a = self.accounts[n]
            out[n] = AgentResult(
                name=n, pnl=a[1] + a[0] * self.F, equity=self.equity[n], positions=self.positions[n],
                fills=self.fill_count[n], volume=self.volume[n], breaches=self.breaches[n],
                max_abs_position=self.max_abs[n], halted=gw.halted, halt_reason=gw.halt_reason,
                rejected=gw.stats.rejected, trimmed=gw.stats.trimmed, errors=gw.stats.errors,
            )
        return out


def run_single(agent, scenario: Scenario, seed: int, steps: int, name: str = "agent",
               limits: RiskLimits | None = None) -> AgentResult:
    m = Market(scenario, {name: agent}, seed=seed, steps=steps, limits=limits)
    return m.run()[name]
