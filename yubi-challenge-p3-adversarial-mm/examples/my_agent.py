"""Template for your own agent. Run it in the tournament with:

    python -m mm.cli tournament --agents adaptive,examples/my_agent.py:MyAgent,fixed --live
"""
import math

from mm.agents.base import BUY, SELL, MarketMaker, Observation, OrderRequest


class MyAgent(MarketMaker):
    name = "my_agent"

    def on_step(self, obs: Observation):
        if obs.mid is None:
            return []
        skew = -0.1 * obs.position          # lean against inventory
        fair = obs.mid + skew
        return [OrderRequest(BUY, math.floor(fair - 2.5), 4),
                OrderRequest(SELL, math.ceil(fair + 2.5), 4)]
