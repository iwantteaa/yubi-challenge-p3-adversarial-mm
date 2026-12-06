"""Baseline agents: fixed spread, naive microprice, plain Avellaneda-Stoikov, penny."""
from __future__ import annotations

import math

from .base import BUY, SELL, MarketMaker, Observation, OrderRequest, imbalance


class FixedSpreadMM(MarketMaker):
    """Quotes mid +/- a fixed half-spread. No inventory or toxicity awareness."""

    name = "fixed"

    def __init__(self, half: float = 2.0, size: int = 5) -> None:
        self.half, self.size = half, size

    def on_step(self, obs: Observation):
        if obs.mid is None:
            return []
        return [
            OrderRequest(BUY, math.floor(obs.mid - self.half), self.size),
            OrderRequest(SELL, math.ceil(obs.mid + self.half), self.size),
        ]


class MicropriceMM(MarketMaker):
    """Trusts displayed depth: shifts fair value toward the heavier side.

    This is the agent the spoofer is designed to exploit.
    """

    name = "microprice"

    def __init__(self, half: float = 2.0, size: int = 5, weight: float = 5.0, skew: float = 0.1) -> None:
        self.half, self.size, self.weight, self.skew = half, size, weight, skew

    def on_step(self, obs: Observation):
        if obs.mid is None:
            return []
        fair = obs.mid + self.weight * imbalance(obs) - self.skew * obs.position
        return [
            OrderRequest(BUY, math.floor(fair - self.half), self.size),
            OrderRequest(SELL, math.ceil(fair + self.half), self.size),
        ]


class AvellanedaStoikovMM(MarketMaker):
    """Plain Avellaneda-Stoikov (stationary-horizon form) on the observed mid.

    reservation r = s - q * gamma * sigma^2 * tau
    half-spread   = gamma*sigma^2*tau/2 + ln(1 + gamma/k)/gamma, floored at min_half
    """

    name = "as_only"

    def __init__(self, gamma: float = 0.01, k: float = 1.5, tau: float = 50.0,
                 min_half: float = 2.0, size: int = 5) -> None:
        self.gamma, self.k, self.tau, self.min_half, self.size = gamma, k, tau, min_half, size
        self.last_mid: float | None = None
        self.sig2 = 1.0

    def _update_vol(self, mid: float) -> None:
        if self.last_mid is not None:
            dm = mid - self.last_mid
            self.sig2 = 0.97 * self.sig2 + 0.03 * dm * dm
        self.last_mid = mid
        self.sig2 = max(self.sig2, 0.05)

    def quotes(self, fair: float, q: int, extra_half: float = 0.0) -> tuple[int, int]:
        g, s2, tau = self.gamma, self.sig2, self.tau
        r = fair - q * g * s2 * tau
        half = max(self.min_half, g * s2 * tau / 2 + math.log(1 + g / self.k) / g) + extra_half
        return math.floor(r - half), math.ceil(r + half)

    def on_step(self, obs: Observation):
        if obs.mid is None:
            return []
        self._update_vol(obs.mid)
        bid, ask = self.quotes(obs.mid, obs.position)
        return [OrderRequest(BUY, bid, self.size), OrderRequest(SELL, ask, self.size)]


class PennyMM(MarketMaker):
    """Improves the best quote by one tick on both sides. Queue-greedy, no risk model."""

    name = "penny"

    def __init__(self, size: int = 5) -> None:
        self.size = size

    def on_step(self, obs: Observation):
        if obs.best_bid is None or obs.best_ask is None:
            return []
        bid, ask = obs.best_bid + 1, obs.best_ask - 1
        if bid >= ask:
            bid, ask = obs.best_bid, obs.best_ask
        return [OrderRequest(BUY, bid, self.size), OrderRequest(SELL, ask, self.size)]
