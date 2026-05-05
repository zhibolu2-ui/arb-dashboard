"""资金费率套利计算。

经典玩法：
  - funding_rate > 0：多头付钱给空头 → 该所做空有 carry 收益
  - funding_rate < 0：空头付钱给多头 → 该所做多有 carry 收益

跨所对冲：
  - 在 funding 更负 / 更便宜的所做多
  - 在 funding 更正 / 更贵的所做空
  - 净 carry APR = short_apr - long_apr （short 收 funding，long 付 funding；都是从 long 视角）

为了简单：假设双边各持一手，funding 收益按平均仓位计。
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from typing import Dict, List, Optional

from ..collectors.base import ExchangeFees, MarketSnapshot, aggregate_by_symbol


@dataclass
class FundingArbSignal:
    base_symbol: str
    long_exchange: str           # 在这边做多（funding 偏负，能收钱）
    short_exchange: str          # 在这边做空（funding 偏正，能收钱）

    long_funding_apr: float      # 做多侧 funding 的年化（小数）
    short_funding_apr: float     # 做空侧 funding 的年化（小数）
    apr_diff: float              # short - long（>0 表示对冲整体收益年化为正）

    fee_bps_open_close: float    # 一来一回总费用（bps）
    breakeven_days: Optional[float]  # 多少天能赚回开仓+平仓的手续费
    long_mid: Optional[Decimal] = None
    short_mid: Optional[Decimal] = None

    @property
    def label(self) -> str:
        return f"{self.base_symbol}: 在 {self.long_exchange} 做多 + 在 {self.short_exchange} 做空"


def _round_trip_fee_bps(fees_a: ExchangeFees, fees_b: ExchangeFees) -> float:
    return fees_a.taker_bps * 2 + fees_b.taker_bps * 2


def compute_funding_signals(
    snapshots: List[MarketSnapshot],
    fees_map: Dict[str, ExchangeFees],
    min_apr_diff: float = 0.0,
    max_apr_diff: float = 5.0,           # 过滤超过 500% APR 差的脏数据
) -> List[FundingArbSignal]:
    by_symbol = aggregate_by_symbol(snapshots)

    out: List[FundingArbSignal] = []
    for base_symbol, by_ex in by_symbol.items():
        if len(by_ex) < 2:
            continue
        ex_names = list(by_ex.keys())
        for a, b in combinations(ex_names, 2):
            sa, sb = by_ex[a], by_ex[b]
            apr_a = sa.funding_apr
            apr_b = sb.funding_apr
            if apr_a is None or apr_b is None:
                continue

            # 选 long_ex = funding 更小的；short_ex = funding 更大的
            if apr_a <= apr_b:
                long_ex, short_ex, long_snap, short_snap = a, b, sa, sb
                long_apr, short_apr = apr_a, apr_b
            else:
                long_ex, short_ex, long_snap, short_snap = b, a, sb, sa
                long_apr, short_apr = apr_b, apr_a

            apr_diff = short_apr - long_apr
            if apr_diff < min_apr_diff or apr_diff > max_apr_diff:
                continue

            fee_bps = _round_trip_fee_bps(
                fees_map.get(long_ex, ExchangeFees(2, 5)),
                fees_map.get(short_ex, ExchangeFees(2, 5)),
            )

            # 把 fee_bps 转成回本天数：每天净收益 ≈ apr_diff/365（小数），
            # fee_bps/10000 是手续费占名义本金的比例
            if apr_diff > 0:
                fee_pct = fee_bps / 10000.0
                breakeven_days = fee_pct / (apr_diff / 365.0)
            else:
                breakeven_days = None

            out.append(FundingArbSignal(
                base_symbol=base_symbol,
                long_exchange=long_ex,
                short_exchange=short_ex,
                long_funding_apr=long_apr,
                short_funding_apr=short_apr,
                apr_diff=apr_diff,
                fee_bps_open_close=fee_bps,
                breakeven_days=breakeven_days,
                long_mid=long_snap.mid,
                short_mid=short_snap.mid,
            ))

    out.sort(key=lambda s: s.apr_diff, reverse=True)
    return out
