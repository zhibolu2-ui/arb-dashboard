"""跨所盘口价差套利计算。

对每个共同 base_symbol，把 N 个所两两组合：
   long_exchange.ask  vs  short_exchange.bid
   gross_spread_bps = (short_bid - long_ask) / mid * 10000
   net_bps          = gross_spread_bps - 来回手续费(假设 maker+taker 双开双平：4 边)
仅保留 net_bps > 阈值的信号，按 net_bps 降序。
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from typing import Dict, List, Optional

from ..collectors.base import ExchangeFees, MarketSnapshot, aggregate_by_symbol


@dataclass
class SpreadArbSignal:
    base_symbol: str
    long_exchange: str
    short_exchange: str

    long_ask: Decimal
    short_bid: Decimal
    mid: Decimal

    gross_spread_bps: float
    fee_bps: float
    net_bps: float

    long_24h_vol: Optional[Decimal] = None
    short_24h_vol: Optional[Decimal] = None

    @property
    def label(self) -> str:
        return f"{self.base_symbol}: 在 {self.long_exchange} 买 / 在 {self.short_exchange} 卖"


def _round_trip_fee_bps(fees_a: ExchangeFees, fees_b: ExchangeFees) -> float:
    """假设两边都吃单开仓 + 吃单平仓（最保守）。

    实操可以一边挂 maker，但 demo 用最保守估算确保安全。
    """
    return fees_a.taker_bps * 2 + fees_b.taker_bps * 2


def compute_spread_signals(
    snapshots: List[MarketSnapshot],
    fees_map: Dict[str, ExchangeFees],
    min_net_bps: float = 0.0,
    max_gross_bps: float = 500.0,        # 过滤明显的脏数据（>5%）
) -> List[SpreadArbSignal]:
    by_symbol = aggregate_by_symbol(snapshots)

    out: List[SpreadArbSignal] = []
    for base_symbol, by_ex in by_symbol.items():
        if len(by_ex) < 2:
            continue
        ex_names = list(by_ex.keys())
        for a, b in combinations(ex_names, 2):
            sa, sb = by_ex[a], by_ex[b]
            for long_ex, short_ex, long_snap, short_snap in (
                (a, b, sa, sb), (b, a, sb, sa),
            ):
                long_ask = long_snap.ask
                short_bid = short_snap.bid
                if long_ask is None or short_bid is None or long_ask <= 0 or short_bid <= 0:
                    continue
                # 同所或两个所价格差异 > 5x 几乎都是脏数据
                if max(long_ask, short_bid) / min(long_ask, short_bid) > Decimal("1.5"):
                    continue
                mid = (long_ask + short_bid) / Decimal(2)
                if mid <= 0:
                    continue
                gross_bps = float((short_bid - long_ask) / mid * Decimal(10000))
                if abs(gross_bps) > max_gross_bps:
                    continue
                fee_bps = _round_trip_fee_bps(
                    fees_map.get(long_ex, ExchangeFees(2, 5)),
                    fees_map.get(short_ex, ExchangeFees(2, 5)),
                )
                net_bps = gross_bps - fee_bps
                if net_bps < min_net_bps:
                    continue
                out.append(SpreadArbSignal(
                    base_symbol=base_symbol,
                    long_exchange=long_ex,
                    short_exchange=short_ex,
                    long_ask=long_ask,
                    short_bid=short_bid,
                    mid=mid,
                    gross_spread_bps=gross_bps,
                    fee_bps=fee_bps,
                    net_bps=net_bps,
                    long_24h_vol=long_snap.volume_24h_quote,
                    short_24h_vol=short_snap.volume_24h_quote,
                ))

    out.sort(key=lambda s: s.net_bps, reverse=True)
    return out
