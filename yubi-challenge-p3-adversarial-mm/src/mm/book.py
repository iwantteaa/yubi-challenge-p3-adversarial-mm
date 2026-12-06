"""Limit order book with strict price-time priority.

Prices are integer ticks, quantities are integer lots. The book supports
resting limit orders, marketable limit orders (match then rest), market
orders, and cancels. Self-trade prevention: an incoming order never trades
against a resting order of the same owner; the resting order is cancelled
instead ("cancel resting" STP).
"""
from __future__ import annotations

from bisect import bisect_left, insort
from collections import deque
from dataclasses import dataclass

BUY = 1
SELL = -1


@dataclass(slots=True)
class Order:
    id: int
    owner: str
    side: int
    price: int
    qty: int


@dataclass(slots=True)
class Fill:
    maker: str
    taker: str
    price: int
    qty: int
    taker_side: int  # aggressor side (+1 buy, -1 sell)
    maker_order: int


class OrderBook:
    def __init__(self) -> None:
        self._levels: dict[int, dict[int, deque[Order]]] = {BUY: {}, SELL: {}}
        self._prices: dict[int, list[int]] = {BUY: [], SELL: []}  # ascending
        self.orders: dict[int, Order] = {}
        self._next_id = 1

    # ------------------------------------------------------------ queries
    def best(self, side: int) -> int | None:
        p = self._prices[side]
        if not p:
            return None
        return p[-1] if side == BUY else p[0]

    @property
    def best_bid(self) -> int | None:
        return self.best(BUY)

    @property
    def best_ask(self) -> int | None:
        return self.best(SELL)

    def mid(self) -> float | None:
        b, a = self.best(BUY), self.best(SELL)
        if b is None or a is None:
            return None
        return (a + b) / 2.0

    def depth(self, side: int, levels: int = 5) -> list[tuple[int, int]]:
        p = self._prices[side]
        seq = reversed(p) if side == BUY else iter(p)
        out = []
        lv = self._levels[side]
        for px in seq:
            out.append((px, sum(o.qty for o in lv[px])))
            if len(out) >= levels:
                break
        return out

    def would_cross(self, side: int, price: int) -> bool:
        opp = self.best(-side)
        if opp is None:
            return False
        return price >= opp if side == BUY else price <= opp

    # ------------------------------------------------------------ internals
    def _rest(self, o: Order) -> None:
        lv = self._levels[o.side]
        q = lv.get(o.price)
        if q is None:
            q = deque()
            lv[o.price] = q
            insort(self._prices[o.side], o.price)
        q.append(o)
        self.orders[o.id] = o

    def _drop_level(self, side: int, px: int) -> None:
        del self._levels[side][px]
        p = self._prices[side]
        del p[bisect_left(p, px)]

    def _match(self, owner: str, side: int, qty: int, limit_px: int | None):
        fills: list[Fill] = []
        opp = -side
        while qty > 0:
            px = self.best(opp)
            if px is None:
                break
            if limit_px is not None and (px > limit_px if side == BUY else px < limit_px):
                break
            q = self._levels[opp][px]
            while qty > 0 and q:
                o = q[0]
                if o.owner == owner:  # self-trade prevention: cancel resting
                    q.popleft()
                    del self.orders[o.id]
                    continue
                take = qty if qty < o.qty else o.qty
                o.qty -= take
                qty -= take
                fills.append(Fill(o.owner, owner, px, take, side, o.id))
                if o.qty == 0:
                    q.popleft()
                    del self.orders[o.id]
            if not q:
                self._drop_level(opp, px)
        return fills, qty

    # ------------------------------------------------------------ actions
    def limit(self, owner: str, side: int, price: int, qty: int) -> tuple[int | None, list[Fill]]:
        """Match the marketable part, rest the remainder. Returns (order_id|None, fills)."""
        if qty <= 0:
            raise ValueError("qty must be positive")
        fills, rem = self._match(owner, side, qty, price)
        oid = None
        if rem > 0:
            oid = self._next_id
            self._next_id += 1
            self._rest(Order(oid, owner, side, price, rem))
        return oid, fills

    def market(self, owner: str, side: int, qty: int) -> list[Fill]:
        if qty <= 0:
            return []
        fills, _ = self._match(owner, side, qty, None)
        return fills

    def cancel(self, oid: int) -> bool:
        o = self.orders.pop(oid, None)
        if o is None:
            return False
        q = self._levels[o.side][o.price]
        q.remove(o)
        if not q:
            self._drop_level(o.side, o.price)
        return True

    def check_integrity(self) -> None:
        """Debug invariant check: book never crossed, levels consistent."""
        b, a = self.best_bid, self.best_ask
        assert b is None or a is None or b < a, f"crossed book {b} >= {a}"
        n = 0
        for side in (BUY, SELL):
            assert self._prices[side] == sorted(self._levels[side].keys())
            for px, q in self._levels[side].items():
                assert q, "empty level left behind"
                for o in q:
                    assert o.qty > 0 and o.price == px and o.side == side
                    assert self.orders[o.id] is o
                    n += 1
        assert n == len(self.orders)
