import textwrap

import pytest

from mm.agents import load_agent_class, parse_spec
from mm.cli import main
from mm.tournament import build_lineup, run_tournament


def test_parse_spec_handles_windows_paths():
    """Regression: 'C:\\x\\a.py:Cls' used to be split at the drive colon."""
    assert parse_spec("adaptive") == ("adaptive", None)
    assert parse_spec("dir/a.py:Mine") == ("dir/a.py", "Mine")
    assert parse_spec(r"C:\x\a.py:Mine") == (r"C:\x\a.py", "Mine")


def test_external_agent_plugs_into_tournament(tmp_path, capsys):
    f = tmp_path / "my_agent.py"
    f.write_text(textwrap.dedent("""
        import math
        from mm.agents.base import MarketMaker, OrderRequest
        class Mine(MarketMaker):
            name = "mine"
            def on_step(self, obs):
                if obs.mid is None: return []
                return [OrderRequest(1, math.floor(obs.mid - 3), 2), OrderRequest(-1, math.ceil(obs.mid + 3), 2)]
    """))
    label, cls = load_agent_class(f"{f}:Mine")
    assert label == "mine"
    res = run_tournament(f"adaptive,{f}:Mine,fixed", rounds=2, steps=300)
    assert set(res["table"]) == {"adaptive", "mine", "fixed"}
    assert all(t["breaches"] == 0 for t in res["table"].values())
    assert main(["tournament", "--agents", f"fixed,{f}:Mine", "--rounds", "1", "--steps", "100"]) == 0


def test_duplicate_agents_get_unique_labels():
    labels = [n for n, _ in build_lineup("fixed,fixed,adaptive")]
    assert labels == ["fixed", "fixed#2", "adaptive"]


def test_unknown_agent_is_a_clear_error():
    with pytest.raises(ValueError):
        load_agent_class("nope")
