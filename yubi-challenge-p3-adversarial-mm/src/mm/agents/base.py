"""Agent interface.

An agent sees an Observation once per step (after its previous quotes have been
cancelled) and returns the full set of orders it wants resting: a list of
OrderRequest. Everything goes through the RiskGateway, which may trim or reject.
"""
from __future__ import annotations

from dataclasses import dataclass, field

BUY = 1
SELL = -1


@dataclass(slots=True)
class OrderRequest:
    side: int   # +1 bid, -1 ask
    price: int  # integer ticks
    qty: int    # integer lots


@dataclass(slots=True)
class Observation:
    step: int
    steps_total: int
    best_bid: int | None          # book excluding this agent's own orders
    best_ask: int | None
    mid: float | None
    bids: list[tuple[int, int]]   # top levels (price, qty), best first
    asks: list[tuple[int, int]]
    trades: list[tuple[int, int, int]] = field(default_factory=list)  # (px, qty, aggressor side) since last step
    fills: list[tuple[int, int, int]] = field(default_factory=list)   # own fills (px, qty, side for me)
    position: int = 0
    cash: float = 0.0
    max_position: int = 40


class MarketMaker:
    """Base class. Subclass and implement on_step."""

    name = "base"

    def on_step(self, obs: Observation) -> list[OrderRequest]:  # pragma: no cover
        raise NotImplementedError


def imbalance(obs: Observation, levels: int = 3) -> float:
    b = sum(q for _, q in obs.bids[:levels])
    a = sum(q for _, q in obs.asks[:levels])
    if a + b == 0:
        return 0.0
    return (b - a) / (b + a)
