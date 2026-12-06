import math
import random

from mm.agents.base import BUY, SELL, MarketMaker, OrderRequest
from mm.book import OrderBook
from mm.engine import Market
from mm.risk import RiskGateway, RiskLimits
from mm.scenario import SCENARIOS


def _book():
    b = OrderBook()
    b.limit("lp", BUY, 95, 30)
    b.limit("lp", SELL, 105, 30)
    return b


def _gw():
    return RiskGateway("x", None, RiskLimits())


def test_worst_case_inventory_trim():
    gw = _gw()
    out = gw.validate([OrderRequest(BUY, 99, 20), OrderRequest(BUY, 98, 20), OrderRequest(SELL, 101, 5)], 35, _book())
    buys = sum(q for s, _, q in out if s == BUY)
    assert buys == 5  # 35 + 5 = 40 even if every bid fills
    assert gw.stats.trimmed >= 1


def test_rejects_malformed_orders():
    gw = _gw()
    bad = [OrderRequest(BUY, 99.5, 1), OrderRequest(BUY, 99, 0), OrderRequest(BUY, 99, -3),
           OrderRequest(2, 99, 1), OrderRequest(BUY, float("nan"), 1), OrderRequest(True, 99, 1),
           OrderRequest(BUY, 99, 10_000), "garbage", None]
    assert gw.validate(bad, 0, _book()) == []
    assert gw.stats.rejected == len(bad)


def test_rejects_non_list_and_too_many_orders():
    gw = _gw()
    assert gw.validate({"side": 1}, 0, _book()) == []
    assert gw.validate([OrderRequest(BUY, 99, 1)] * 11, 0, _book()) == []


def test_price_band_and_post_only():
    gw = _gw()
    out = gw.validate([OrderRequest(BUY, 40, 1), OrderRequest(BUY, 105, 1), OrderRequest(SELL, 95, 1)], 0, _book())
    assert out == []


def test_self_crossing_quotes_rejected():
    gw = _gw()
    assert gw.validate([OrderRequest(BUY, 101, 1), OrderRequest(SELL, 100, 1)], 0, _book()) == []


def test_tuple_orders_accepted():
    gw = _gw()
    assert gw.validate([(BUY, 99, 2), (SELL, 101, 2)], 0, _book()) == [(BUY, 99, 2), (SELL, 101, 2)]


class Crasher(MarketMaker):
    def on_step(self, obs):
        raise RuntimeError("boom")


class Loader(MarketMaker):
    """Tries to get as long as possible: huge bids every step."""

    def on_step(self, obs):
        return [OrderRequest(BUY, obs.best_ask - 1, 20), OrderRequest(BUY, obs.best_ask - 2, 20)]


def test_crashing_agent_is_halted_and_market_survives():
    m = Market(SCENARIOS["calm"], {"c": Crasher()}, seed=1, steps=200)
    r = m.run()["c"]
    assert r.halted and r.halt_reason == "errors" and r.errors == 5


def test_greedy_agent_never_exceeds_limit():
    m = Market(SCENARIOS["toxic_bursts"], {"l": Loader()}, seed=2, steps=800)
    r = m.run()["l"]
    assert r.breaches == 0 and r.max_abs_position <= 40


def test_kill_switch_unwinds_in_clips():
    lim = RiskLimits(max_drawdown=200.0, unwind_clip=5)
    m = Market(SCENARIOS["toxic_bursts"], {"l": Loader()}, seed=3, steps=1500, limits=lim)
    r = m.run()["l"]
    assert r.halted and r.halt_reason == "drawdown"
    k = m.gateways["l"].halt_step
    pos = r.positions[k + 1:]
    assert all(abs(b) <= abs(a) and abs(a) - abs(b) <= 5 for a, b in zip(pos, pos[1:]))
    assert pos[-1] == 0


class Hostile(MarketMaker):
    def __init__(self, seed):
        self.rng = random.Random(seed)

    def on_step(self, obs):
        r = self.rng
        roll = r.random()
        if roll < 0.05:
            raise ValueError("random crash")
        if roll < 0.1:
            return "not a list"
        mid = obs.mid or 10000
        junk = [r.choice([1.5, math.nan, None, "x", -1, 0, 10**9]), r.choice([BUY, SELL, 0, 7])]
        out = []
        for _ in range(r.randint(0, 12)):
            px = int(mid + r.randint(-60, 60)) if r.random() < 0.8 else r.choice(junk)
            out.append(OrderRequest(r.choice([BUY, SELL, BUY, SELL, 3]), px, r.choice([1, 5, 20, 21, 0, -2, 40])))
        return out


def test_fuzzed_hostile_agents_never_breach():
    for seed in range(6):
        sc = list(SCENARIOS.values())[seed % len(SCENARIOS)]
        agents = {f"h{i}": Hostile(seed * 10 + i) for i in range(3)}
        m = Market(sc, agents, seed=seed, steps=400, check_book=True)
        for r in m.run().values():
            assert r.breaches == 0 and r.max_abs_position <= 40
