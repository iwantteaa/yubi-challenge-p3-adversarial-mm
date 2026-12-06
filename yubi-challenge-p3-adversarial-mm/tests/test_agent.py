"""Behavioural tests for the adaptive agent. Simulation tests use seeds 301-304,
which were not used for tuning (tuning used seeds 1-5)."""
from mm.agents import AdaptiveMM, AvellanedaStoikovMM, FixedSpreadMM, MicropriceMM
from mm.agents.base import Observation
from mm.engine import Market, run_single
from mm.metrics import max_drawdown, mean
from mm.scenario import SCENARIOS

UNSEEN = [301, 302, 303, 304]


def _obs(step, mid=10000.0, fills=(), trades=()):
    return Observation(step=step, steps_total=1000, best_bid=int(mid) - 3, best_ask=int(mid) + 3, mid=mid,
                       bids=[(int(mid) - 3, 30)], asks=[(int(mid) + 3, 30)], trades=list(trades), fills=list(fills))


def test_adaptive_beats_naive_in_toxic_regimes_on_unseen_seeds():
    for sc in ("toxic_bursts", "regime_switch"):
        ad = [run_single(AdaptiveMM(), SCENARIOS[sc], s, 1500).pnl for s in UNSEEN]
        fx = [run_single(FixedSpreadMM(), SCENARIOS[sc], s, 1500).pnl for s in UNSEEN]
        asr = [run_single(AvellanedaStoikovMM(), SCENARIOS[sc], s, 1500).pnl for s in UNSEEN]
        assert all(a > f for a, f in zip(ad, fx)), sc
        assert mean(ad) > mean(asr), sc


def test_spoofer_hurts_microprice_but_not_adaptive():
    mp = mean(run_single(MicropriceMM(), SCENARIOS["spoofer"], s, 1500).pnl for s in UNSEEN)
    ad = mean(run_single(AdaptiveMM(), SCENARIOS["spoofer"], s, 1500).pnl for s in UNSEEN)
    calm = mean(run_single(AdaptiveMM(), SCENARIOS["calm"], s, 1500).pnl for s in UNSEEN)
    assert ad > 2 * mp
    assert ad > 0.85 * calm  # spoofing costs the adaptive agent little


def test_adaptive_learns_to_ignore_spoofed_depth():
    a = AdaptiveMM()
    Market(SCENARIOS["spoofer"], {"a": a}, seed=UNSEEN[0], steps=1500).run()
    w_imb, _, _ = a.signal_weights()
    assert w_imb == 0.0


def test_toxicity_decays_when_fills_stop():
    """Regression: toxicity used to stay frozen after a toxic episode, widening forever."""
    a = AdaptiveMM()
    a.on_step(_obs(0, fills=[(10002, 5, 1)] * 6))   # bought at 10002 ...
    for t in range(1, 7):
        a.on_step(_obs(t, mid=9990.0))                 # ... price fell: toxic
    high = a.tox
    assert high > 1.0
    for t in range(7, 300):
        a.on_step(_obs(t, mid=9990.0))
    assert a.tox < 0.05 * high


def test_pulls_side_under_one_sided_flow():
    a = AdaptiveMM()
    out = []
    for t in range(10):
        out = a.on_step(_obs(t, trades=[(10003, 3, 1)] * 4))  # aggressive buying only
    sides = {o.side for o in out}
    assert -1 not in sides and 1 in sides


def test_inventory_skews_quotes():
    a, b = AdaptiveMM(), AdaptiveMM()
    o_flat = a.on_step(_obs(0))
    long_obs = _obs(0)
    long_obs.position = 30
    o_long = b.on_step(long_obs)
    assert max(o.price for o in o_long) < max(o.price for o in o_flat)


def test_perturbed_regime_no_breach_no_halt():
    for s in UNSEEN[:2]:
        r = run_single(AdaptiveMM(), SCENARIOS["regime_switch"].perturbed(vol_mult=2.0, informed_mult=2.0), s, 1500)
        assert r.breaches == 0 and not r.halted
        assert max_drawdown(r.equity) < 2500
