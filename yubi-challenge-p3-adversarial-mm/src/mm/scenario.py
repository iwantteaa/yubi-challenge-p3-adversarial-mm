"""Market regimes and the non-agent participants (including adversaries)."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .book import BUY, SELL

if TYPE_CHECKING:  # pragma: no cover
    from .engine import Market


@dataclass(frozen=True)
class Scenario:
    name: str
    sigma: float = 0.6            # fair-value vol per step (ticks)
    noise_trials: int = 2
    noise_prob: float = 0.35
    noise_max_qty: int = 3
    informed_rate: float = 0.15   # prob per step an informed trader checks quotes
    informed_edge: float = 1.0    # trades only if quote is this far through fair value
    informed_qty: int = 3
    sniper: bool = False          # aggressive picker-off of stale quotes
    sniper_edge: float = 2.0
    sniper_qty: int = 10
    jump_prob: float = 0.0
    jump_size: float = 8.0
    burst_prob: float = 0.0       # toxic bursts: one-directional drift + aggressive flow
    burst_len: int = 40
    burst_drift: float = 0.7
    burst_rate: float = 0.8
    burst_qty: int = 3
    spoofer: bool = False
    spoof_size: int = 300
    spoof_qty: int = 6
    regime_period: int = 0        # >0: alternate calm / stressed every N steps
    lp_alpha: float = 0.3         # background LP tracks fair value with lag
    lp_half: float = 3.0
    lp_levels: int = 3
    lp_size: int = 30

    def perturbed(self, vol_mult: float = 1.0, informed_mult: float = 1.0) -> "Scenario":
        return replace(self, name=self.name + "*", sigma=self.sigma * vol_mult,
                       informed_rate=min(1.0, self.informed_rate * informed_mult))


SCENARIOS: dict[str, Scenario] = {
    "calm": Scenario("calm"),
    "informed": Scenario("informed", sigma=1.0, informed_rate=0.7, informed_edge=0.0, informed_qty=5),
    "toxic_bursts": Scenario("toxic_bursts", burst_prob=0.012),
    "jumps": Scenario("jumps", jump_prob=0.03, jump_size=10.0, sniper=True, sniper_edge=1.0),
    "regime_switch": Scenario("regime_switch", regime_period=250),
    "spoofer": Scenario("spoofer", spoofer=True),
}


# ---------------------------------------------------------------- fair value
class FairValue:
    def __init__(self, sc: Scenario) -> None:
        self.sc = sc
        self.burst_left = 0
        self.burst_dir = 0

    def stressed(self, t: int) -> bool:
        p = self.sc.regime_period
        return p > 0 and (t // p) % 2 == 1

    def update(self, m: "Market") -> None:
        sc, rng = self.sc, m.rng
        st = self.stressed(m.t)
        sigma = sc.sigma * (2.5 if st else 1.0)
        dF = sigma * rng.gauss(0.0, 1.0)
        burst_prob = sc.burst_prob if not sc.regime_period else (0.02 if st else 0.0)
        if self.burst_left > 0:
            dF += self.burst_dir * sc.burst_drift
            self.burst_left -= 1
        elif burst_prob and rng.random() < burst_prob:
            self.burst_left = sc.burst_len
            self.burst_dir = 1 if rng.random() < 0.5 else -1
        if sc.jump_prob and rng.random() < sc.jump_prob:
            dF += sc.jump_size * (1 if rng.random() < 0.5 else -1)
        m.F += dF


# ---------------------------------------------------------------- participants
class LiquidityProvider:
    """Slow background market maker: quotes around a lagged estimate of fair value."""

    name = "lp"

    def __init__(self, sc: Scenario, F0: float) -> None:
        self.sc, self.anchor, self.ids = sc, F0, []

    def act(self, m: "Market") -> None:
        sc, book = self.sc, m.book
        self.anchor += sc.lp_alpha * (m.F - self.anchor)
        for oid in self.ids:
            book.cancel(oid)
        self.ids = []
        for k in range(sc.lp_levels):
            for side, px in ((BUY, math.floor(self.anchor - sc.lp_half - k)),
                             (SELL, math.ceil(self.anchor + sc.lp_half + k))):
                oid, fills = book.limit(self.name, side, px, sc.lp_size)
                if fills:
                    m.apply(fills)
                if oid is not None:
                    self.ids.append(oid)


class NoiseTraders:
    name = "noise"

    def __init__(self, sc: Scenario) -> None:
        self.sc = sc

    def act(self, m: "Market") -> None:
        sc, rng = self.sc, m.rng
        for _ in range(sc.noise_trials):
            if rng.random() < sc.noise_prob:
                side = BUY if rng.random() < 0.5 else SELL
                m.apply(m.book.market(self.name, side, rng.randint(1, sc.noise_max_qty)))


class InformedTrader:
    """Knows fair value; lifts asks below F-edge, hits bids above F+edge."""

    def __init__(self, name: str, rate: float, edge: float, qty: int) -> None:
        self.name, self.rate, self.edge, self.qty = name, rate, edge, qty

    def act(self, m: "Market") -> None:
        if self.rate < 1.0 and m.rng.random() >= self.rate:
            return
        F, book = m.F, m.book
        ba, bb = book.best_ask, book.best_bid
        if ba is not None and ba < F - self.edge:
            m.ioc(self.name, BUY, math.floor(F - self.edge), self.qty)
        elif bb is not None and bb > F + self.edge:
            m.ioc(self.name, SELL, math.ceil(F + self.edge), self.qty)


class BurstTrader:
    name = "burst"

    def __init__(self, sc: Scenario, fv: FairValue) -> None:
        self.sc, self.fv = sc, fv

    def act(self, m: "Market") -> None:
        if self.fv.burst_left > 0 and m.rng.random() < self.sc.burst_rate:
            side = BUY if self.fv.burst_dir > 0 else SELL
            m.apply(m.book.market(self.name, side, self.sc.burst_qty))


class Spoofer:
    """Posts a large fake order one tick behind the touch, waits one step for
    depth-trusting quoters to lean toward it, trades against them, cancels."""

    name = "spoofer"

    def __init__(self, sc: Scenario) -> None:
        self.sc = sc
        self.fake: tuple[int, int] | None = None
        self.cool = 0
        self.spoofs = 0

    def act(self, m: "Market") -> None:
        book, F = m.book, m.F
        if self.fake is None:
            if self.cool > 0:
                self.cool -= 1
                return
            side = BUY if m.rng.random() < 0.5 else SELL
            ref = book.best(side)
            if ref is None:
                return
            px = ref - 1 if side == BUY else ref + 1
            oid, fills = book.limit(self.name, side, px, self.sc.spoof_size)
            if fills:
                m.apply(fills)
            if oid is not None:
                self.fake = (oid, side)
                self.spoofs += 1
            return
        oid, side = self.fake
        if side == BUY:   # fake bid made quoters lean up -> sell into their raised bids
            m.ioc(self.name, SELL, math.ceil(F + 0.5), self.sc.spoof_qty)
        else:
            m.ioc(self.name, BUY, math.floor(F - 0.5), self.sc.spoof_qty)
        book.cancel(oid)
        self.fake = None
        self.cool = 1


def build_participants(sc: Scenario, fv: FairValue, F0: float) -> list:
    ps: list = [LiquidityProvider(sc, F0), NoiseTraders(sc),
                InformedTrader("informed", sc.informed_rate, sc.informed_edge, sc.informed_qty)]
    if sc.regime_period:
        ps.append(_StressedInformed(sc, fv))
    if sc.sniper:
        ps.append(InformedTrader("sniper", 1.0, sc.sniper_edge, sc.sniper_qty))
    if sc.burst_prob or sc.regime_period:
        ps.append(BurstTrader(sc, fv))
    if sc.spoofer:
        ps.append(Spoofer(sc))
    return ps


class _StressedInformed(InformedTrader):
    """Extra informed flow that only trades in the stressed half of a regime-switch run."""

    def __init__(self, sc: Scenario, fv: FairValue) -> None:
        super().__init__("informed_hi", 0.5, 0.5, 4)
        self.fv = fv

    def act(self, m: "Market") -> None:
        if self.fv.stressed(m.t):
            super().act(m)
