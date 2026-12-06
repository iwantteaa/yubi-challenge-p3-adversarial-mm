from mm.agents import REGISTRY, AdaptiveMM, FixedSpreadMM
from mm.engine import Market, run_single
from mm.scenario import SCENARIOS


def test_deterministic_replay():
    a = run_single(AdaptiveMM(), SCENARIOS["regime_switch"], 42, 600)
    b = run_single(AdaptiveMM(), SCENARIOS["regime_switch"], 42, 600)
    assert a.equity == b.equity and a.pnl == b.pnl and a.fills == b.fills


def test_different_seeds_differ():
    a = run_single(AdaptiveMM(), SCENARIOS["calm"], 1, 400)
    b = run_single(AdaptiveMM(), SCENARIOS["calm"], 2, 400)
    assert a.equity != b.equity


def test_cash_and_inventory_are_conserved():
    agents = {n: REGISTRY[n]() for n in REGISTRY}
    m = Market(SCENARIOS["jumps"], agents, seed=5, steps=700, check_book=True)
    m.run()
    assert sum(a[0] for a in m.accounts.values()) == 0
    assert abs(sum(a[1] for a in m.accounts.values())) < 1e-6


def test_every_scenario_runs_for_every_agent():
    for sc in SCENARIOS.values():
        for name, cls in REGISTRY.items():
            r = run_single(cls(), sc, 9, 150, name=name)
            assert r.breaches == 0 and len(r.equity) == 150


def test_quotes_are_stale_for_one_step():
    """Participants act before agents requote, so the first step has no agent fills."""
    m = Market(SCENARIOS["calm"], {"f": FixedSpreadMM()}, seed=1, steps=1)
    r = m.run()["f"]
    assert r.fills == 0 and r.equity == [0.0]
