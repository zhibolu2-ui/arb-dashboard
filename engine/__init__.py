"""套利计算引擎。"""
from .spread_arb import SpreadArbSignal, compute_spread_signals
from .funding_arb import FundingArbSignal, compute_funding_signals

__all__ = [
    "SpreadArbSignal",
    "compute_spread_signals",
    "FundingArbSignal",
    "compute_funding_signals",
]
