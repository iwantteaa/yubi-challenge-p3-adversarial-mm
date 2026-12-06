"""Agent registry and external-agent loader."""
from __future__ import annotations

import importlib.util
import inspect
import os

from .adaptive import AdaptiveMM
from .base import BUY, SELL, MarketMaker, Observation, OrderRequest
from .baselines import AvellanedaStoikovMM, FixedSpreadMM, MicropriceMM, PennyMM

REGISTRY: dict[str, type[MarketMaker]] = {
    "fixed": FixedSpreadMM,
    "microprice": MicropriceMM,
    "as_only": AvellanedaStoikovMM,
    "adaptive": AdaptiveMM,
    "penny": PennyMM,
}


def parse_spec(spec: str) -> tuple[str, str | None]:
    """Split an agent spec into (path_or_name, class_name).

    'adaptive'                  -> ('adaptive', None)
    'my_agent.py:Mine'          -> ('my_agent.py', 'Mine')
    'C:\\x\\my_agent.py:Mine'    -> ('C:\\x\\my_agent.py', 'Mine')   (Windows drive colon kept)
    'my_agent.py'               -> ('my_agent.py', None)  (first MarketMaker subclass in file)
    """
    spec = spec.strip()
    if ".py:" in spec:
        path, cls = spec.rsplit(":", 1)
        return path, cls or None
    return spec, None


def load_agent_class(spec: str) -> tuple[str, type[MarketMaker]]:
    target, cls_name = parse_spec(spec)
    if target in REGISTRY and cls_name is None:
        return target, REGISTRY[target]
    if not target.endswith(".py"):
        raise ValueError(f"unknown agent '{spec}'. Built-ins: {', '.join(REGISTRY)}; or use path/to/file.py:ClassName")
    if not os.path.isfile(target):
        raise FileNotFoundError(target)
    mod_name = "ext_" + os.path.splitext(os.path.basename(target))[0]
    s = importlib.util.spec_from_file_location(mod_name, target)
    mod = importlib.util.module_from_spec(s)
    assert s.loader is not None
    s.loader.exec_module(mod)
    if cls_name:
        cls = getattr(mod, cls_name, None)
        if cls is None:
            raise ValueError(f"{target} has no class {cls_name}")
    else:
        cands = [c for _, c in inspect.getmembers(mod, inspect.isclass)
                 if issubclass(c, MarketMaker) and c is not MarketMaker and c.__module__ == mod.__name__]
        if not cands:
            raise ValueError(f"{target} defines no MarketMaker subclass")
        cls = cands[0]
    label = getattr(cls, "name", None)
    if not label or label == "base":
        label = cls.__name__
    return label, cls


__all__ = ["REGISTRY", "load_agent_class", "parse_spec", "MarketMaker", "Observation",
           "OrderRequest", "BUY", "SELL", "AdaptiveMM", "AvellanedaStoikovMM",
           "FixedSpreadMM", "MicropriceMM", "PennyMM"]
