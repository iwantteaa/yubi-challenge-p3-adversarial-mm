"""Adaptive market maker.

Avellaneda-Stoikov quoting, plus three defences against adversarial flow:

1. Learned fair-value signals. Online (exponentially weighted) univariate
   regressions of the forward mid move over `h` steps on three features:
   displayed depth imbalance, last mid change, and last step's signed
   aggressive trade flow. A feature is only used when
   its learned coefficient is positive and its correlation is meaningful, so
   depth that does not actually predict price (e.g. spoofed depth) is ignored.
2. Adverse-selection pricing. Every own fill is marked out `h` steps later.
   An EWMA of the loss per lot ("toxicity") widens the half-spread. Toxicity
   decays every step so a quiet period cannot leave stale widening forever
   (this was a real bug, see tests/test_agent.py::test_toxicity_decays).
3. One-sided flow detection. If recent aggressive flow is overwhelmingly in
   one direction, the side being run over is pulled.
"""
from __future__ import annotations

import math
from collections import deque

from .base import BUY, SELL, MarketMaker, Observation, OrderRequest, imbalance


class _EwReg:
    """Exponentially weighted univariate regression y ~ beta * x."""

    __slots__ = ("lam", "n", "mx", "my", "sxx", "syy", "sxy")

    def __init__(self, lam: float) -> None:
        self.lam = lam
        self.n = 0
        self.mx = self.my = self.sxx = self.syy = self.sxy = 0.0

    def update(self, x: float, y: float) -> None:
        a = 1.0 - self.lam
        self.n += 1
        self.mx += a * (x - self.mx)
        self.my += a * (y - self.my)
        dx, dy = x - self.mx, y - self.my
        self.sxx = self.lam * self.sxx + a * dx * dx
        self.syy = self.lam * self.syy + a * dy * dy
        self.sxy = self.lam * self.sxy + a * dx * dy

    @property
    def beta(self) -> float:
        return self.sxy / self.sxx if self.sxx > 1e-12 else 0.0

    @property
    def corr(self) -> float:
        d = math.sqrt(self.sxx * self.syy)
        return self.sxy / d if d > 1e-12 else 0.0


class AdaptiveMM(MarketMaker):
    name = "adaptive"

    def __init__(self, gamma: float = 0.01, k: float = 1.5, tau: float = 50.0,
                 min_half: float = 2.0, size: int = 5, tox_coef: float = 1.0,
                 horizon: int = 5, pull_threshold: float = 0.6, tox_decay: float = 0.98,
                 warmup: int = 150, min_corr: float = 0.05, max_pred: float = 3.0) -> None:
        self.gamma, self.k, self.tau, self.min_half, self.size = gamma, k, tau, min_half, size
        self.tox_coef, self.h, self.pull_threshold = tox_coef, horizon, pull_threshold
        self.tox_decay, self.warmup, self.min_corr, self.max_pred = tox_decay, warmup, min_corr, max_pred

        self.last_mid: float | None = None
        self.sig2 = 1.0
        self.hist: deque[tuple[float, float, float, float]] = deque()  # (mid, imb, mom, flow) per step
        self.reg_imb = _EwReg(0.995)
        self.reg_mom = _EwReg(0.995)
        self.reg_flow = _EwReg(0.995)
        self.pending: deque[tuple[int, int, int, int]] = deque()  # (due step, px, side, qty)
        self.tox = 0.0
        self.flow = 0.0
        self.vflow = 1e-9
        # diagnostics
        self.pulled = 0

    # ------------------------------------------------------------------
    def signal_weights(self) -> tuple[float, float, float]:
        """Weights actually used for (depth imbalance, momentum, trade flow).

        A feature earns a weight only after warm-up and only if its learned
        relation to future price is positive and non-trivial."""
        def w(reg: _EwReg) -> float:
            if reg.n < self.warmup or reg.corr < self.min_corr:
                return 0.0
            return max(0.0, reg.beta)
        return w(self.reg_imb), w(self.reg_mom), w(self.reg_flow)

    def on_step(self, obs: Observation):
        mid = obs.mid
        if mid is None:
            return []
        t = obs.step

        # volatility
        dm = 0.0 if self.last_mid is None else mid - self.last_mid
        self.last_mid = mid
        self.sig2 = max(0.05, 0.97 * self.sig2 + 0.03 * dm * dm)

        # learn predictive features (y = forward mid change over h steps)
        imb = imbalance(obs)
        flow_now = float(sum(q * s for _, q, s in obs.trades))
        self.hist.append((mid, imb, dm, flow_now))
        if len(self.hist) > self.h:
            m0, x_imb, x_mom, x_flow = self.hist.popleft()
            y = mid - m0
            self.reg_imb.update(x_imb, y)
            self.reg_mom.update(x_mom, y)
            self.reg_flow.update(x_flow, y)
        w_imb, w_mom, w_flow = self.signal_weights()
        # the three features are correlated (they all react to the same news),
        # so scale the sum by 1/sqrt(active) to limit double counting
        active = (w_imb > 0) + (w_mom > 0) + (w_flow > 0)
        raw_pred = (w_imb * imb + w_mom * dm + w_flow * flow_now) / math.sqrt(max(1, active))
        pred = max(-self.max_pred, min(self.max_pred, raw_pred))

        # adverse selection: mark out own fills h steps later
        for px, qty, side in obs.fills:
            self.pending.append((t + self.h, px, side, qty))
        self.tox *= self.tox_decay
        while self.pending and self.pending[0][0] <= t:
            _, px, side, qty = self.pending.popleft()
            loss_per_lot = -side * (mid - px)
            a = min(1.0, 0.05 * qty)
            self.tox += a * (loss_per_lot - self.tox)

        # one-sided aggressive flow
        signed = flow_now
        total = sum(q for _, q, _ in obs.trades)
        self.flow = 0.8 * self.flow + 0.2 * signed
        self.vflow = 0.8 * self.vflow + 0.2 * total
        fimb = self.flow / (self.vflow + 1e-9) if self.vflow > 0.5 else 0.0

        # Avellaneda-Stoikov around the adjusted fair value
        g, s2, tau = self.gamma, self.sig2, self.tau
        q = obs.position
        r = mid + pred - q * g * s2 * tau
        half = max(self.min_half, g * s2 * tau / 2 + math.log(1 + g / self.k) / g)
        half += self.tox_coef * max(0.0, self.tox)
        bid, ask = math.floor(r - half), math.ceil(r + half)

        out = []
        quote_bid = not (fimb < -self.pull_threshold)
        quote_ask = not (fimb > self.pull_threshold)
        if not (quote_bid and quote_ask):
            self.pulled += 1
        if quote_bid:
            out.append(OrderRequest(BUY, bid, self.size))
        if quote_ask:
            out.append(OrderRequest(SELL, ask, self.size))
        return out
