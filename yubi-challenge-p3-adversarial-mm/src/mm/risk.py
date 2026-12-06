"""Risk gateway: the only path from an agent to the market.

Guarantees, for ANY agent (buggy, malicious, crashing):

* Inventory: |position| <= max_position at all times. Enforced on the worst
  case: position + all resting bid qty <= max and position - all resting ask
  qty >= -max, so the limit holds even if every resting order fills.
* Order hygiene: only well-formed integer orders within size / price-band /
  count limits; post-only (never crosses the book); no self-crossing quotes.
* Drawdown kill-switch: once equity falls more than max_drawdown below its
  peak, the agent is halted, its orders are cancelled and its position is
  unwound with small market-order clips (no fire-sale of the whole position).
* Fault isolation: agent exceptions are caught; after repeated consecutive
  errors the agent is halted the same way.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .book import BUY, SELL

if TYPE_CHECKING:  # pragma: no cover
    from .engine import Market


@dataclass(slots=True)
class RiskLimits:
    max_position: int = 40
    max_order_qty: int = 20
    max_orders_per_step: int = 10
    price_band: int = 50
    max_drawdown: float = 2500.0
    unwind_clip: int = 5
    max_consecutive_errors: int = 5


def _is_int(x) -> bool:
    return type(x) is int  # rejects bool, float, NaN, str, numpy scalars


@dataclass
class GatewayStats:
    rejected: int = 0
    trimmed: int = 0
    errors: int = 0
    placed: int = 0
    last_error: str = ""


class RiskGateway:
    def __init__(self, name: str, agent, limits: RiskLimits | None = None) -> None:
        self.name = name
        self.agent = agent
        self.limits = limits or RiskLimits()
        self.live: list[int] = []
        self.halted = False
        self.halt_reason: str | None = None
        self.halt_step: int | None = None
        self.peak = 0.0
        self.consecutive_errors = 0
        self.stats = GatewayStats()

    # ------------------------------------------------------------------
    def halt(self, reason: str, step: int) -> None:
        if not self.halted:
            self.halted, self.halt_reason, self.halt_step = True, reason, step

    def validate(self, raw, position: int, book) -> list[tuple[int, int, int]]:
        """Return a list of (side, price, qty) that is safe to place."""
        L, st = self.limits, self.stats
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple)):
            st.rejected += 1
            return []
        if len(raw) > L.max_orders_per_step:
            st.rejected += len(raw)
            return []
        ref = book.mid()
        bids: list[list[int]] = []
        asks: list[list[int]] = []
        for r in raw:
            try:
                side, px, q = r.side, r.price, r.qty
            except AttributeError:
                try:
                    side, px, q = r
                except Exception:
                    st.rejected += 1
                    continue
            if not (_is_int(side) and side in (BUY, SELL) and _is_int(px) and _is_int(q)):
                st.rejected += 1
                continue
            if q <= 0 or q > L.max_order_qty or px <= 0:
                st.rejected += 1
                continue
            if ref is not None and abs(px - ref) > L.price_band:
                st.rejected += 1
                continue
            if book.would_cross(side, px):  # post-only
                st.rejected += 1
                continue
            (bids if side == BUY else asks).append([px, q])
        if bids and asks and max(b[0] for b in bids) >= min(a[0] for a in asks):
            st.rejected += len(bids) + len(asks)
            return []
        # worst-case inventory: trim so position stays within limits if everything fills
        out: list[tuple[int, int, int]] = []
        room = {BUY: L.max_position - position, SELL: L.max_position + position}
        for side, lst in ((BUY, sorted(bids, key=lambda x: -x[0])), (SELL, sorted(asks, key=lambda x: x[0]))):
            for px, q in lst:
                allowed = max(0, min(q, room[side]))
                if allowed < q:
                    st.trimmed += 1
                if allowed > 0:
                    out.append((side, px, allowed))
                    room[side] -= allowed
        return out

    def step(self, m: "Market") -> None:
        book = m.book
        acct = m.accounts[self.name]
        for oid in self.live:
            book.cancel(oid)
        self.live = []

        equity = acct[1] + acct[0] * m.F
        if equity > self.peak:
            self.peak = equity
        if not self.halted and self.peak - equity > self.limits.max_drawdown:
            self.halt("drawdown", m.t)

        if self.halted:
            m.drain(self.name)
            pos = acct[0]
            if pos:
                side = SELL if pos > 0 else BUY
                m.apply(book.market(self.name, side, min(self.limits.unwind_clip, abs(pos))))
            return

        obs = m.observe(self.name)
        try:
            raw = self.agent.on_step(obs)
            self.consecutive_errors = 0
        except Exception as e:  # fault isolation
            raw = None
            self.consecutive_errors += 1
            self.stats.errors += 1
            self.stats.last_error = repr(e)[:200]
            if self.consecutive_errors >= self.limits.max_consecutive_errors:
                self.halt("errors", m.t)
                return
        for side, px, q in self.validate(raw, acct[0], book):
            oid, fills = book.limit(self.name, side, px, q)
            if fills:  # cannot happen (post-only checked), but never silently drop fills
                m.apply(fills)
            if oid is not None:
                self.live.append(oid)
                self.stats.placed += 1
