"""Performance metrics."""
from __future__ import annotations

import math


def max_drawdown(equity: list[float]) -> float:
    peak, dd = 0.0, 0.0
    for e in equity:
        if e > peak:
            peak = e
        if peak - e > dd:
            dd = peak - e
    return dd


def sharpe(equity: list[float], block: int = 100) -> float:
    """Mean/std of equity changes over non-overlapping blocks (not annualised)."""
    pts = equity[::block]
    d = [b - a for a, b in zip(pts, pts[1:])]
    if len(d) < 2:
        return 0.0
    m = sum(d) / len(d)
    v = sum((x - m) ** 2 for x in d) / (len(d) - 1)
    return m / math.sqrt(v) if v > 0 else 0.0


def mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs) if xs else 0.0


def std(xs) -> float:
    xs = list(xs)
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def downsample(xs: list[float], n: int = 120) -> list[float]:
    if len(xs) <= n:
        return list(xs)
    step = (len(xs) - 1) / (n - 1)
    return [xs[round(i * step)] for i in range(n)]
