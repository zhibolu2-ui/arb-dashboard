"""统一的市场数据接口。

所有交易所采集器都吐 MarketSnapshot，引擎层不需要知道下游是 BP 还是 Lighter。
"""
from __future__ import annotations

import abc
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional


@dataclass(frozen=True)
class ExchangeFees:
    """单个交易所的费率档位（bps = 万分之一的百分比，即 1 bps = 0.01%）。"""
    maker_bps: float
    taker_bps: float

    def round_trip_taker_bps(self) -> float:
        """开+平 全 taker 的来回成本。"""
        return self.taker_bps * 2

    def round_trip_maker_bps(self) -> float:
        return self.maker_bps * 2


@dataclass
class MarketSnapshot:
    """单个交易所的某个永续合约在某一时刻的快照。"""

    exchange: str          # e.g. "backpack"
    base_symbol: str       # 标准化的基础符号 e.g. "BTC", "MEGA"
    quote_symbol: str      # e.g. "USDC", "USDT"
    raw_symbol: str        # 交易所原始 symbol e.g. "MEGA_USDC_PERP"

    bid: Optional[Decimal] = None
    ask: Optional[Decimal] = None
    last: Optional[Decimal] = None
    mark: Optional[Decimal] = None

    funding_rate: Optional[Decimal] = None        # 当期 funding（小数：0.0001 = 0.01%）
    funding_interval_sec: int = 3600              # funding 间隔（秒）
    next_funding_ts_ms: Optional[int] = None

    open_interest: Optional[Decimal] = None
    volume_24h_quote: Optional[Decimal] = None    # 以 quote（USDC/USDT）计

    timestamp_ms: int = field(default_factory=lambda: int(time.time() * 1000))

    @property
    def mid(self) -> Optional[Decimal]:
        if self.bid is not None and self.ask is not None:
            return (self.bid + self.ask) / Decimal(2)
        return self.mark or self.last

    @property
    def spread_bps(self) -> Optional[float]:
        """本所盘口价差（bps）。"""
        if self.bid and self.ask and self.mid and self.mid > 0:
            return float((self.ask - self.bid) / self.mid * Decimal(10000))
        return None

    @property
    def funding_apr(self) -> Optional[float]:
        """资金费率年化（小数，0.10 = 10%）。"""
        if self.funding_rate is None or self.funding_interval_sec <= 0:
            return None
        intervals_per_year = (365 * 24 * 3600) / self.funding_interval_sec
        return float(self.funding_rate) * intervals_per_year


class BaseCollector(abc.ABC):
    """每个交易所的公共数据采集器。"""

    name: str = "base"
    quote: str = "USDC"
    fees: ExchangeFees = ExchangeFees(maker_bps=2, taker_bps=5)

    @abc.abstractmethod
    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        """拉一次全部 perp 市场的快照。"""

    async def close(self) -> None:
        """子类如有 http session 需要清理可重写。"""
        return None


def normalize_base_symbol(raw: str) -> str:
    """把不同交易所的命名统一成 base symbol，方便跨所匹配。

    e.g. MEGA_USDC_PERP / MEGA-PERP / MEGAUSDT  → 'MEGA'
    """
    if not raw:
        return raw
    s = raw.upper().strip()
    for suffix in ("_USDC_PERP", "-PERP", "_PERP", "USDT", "USDC", "_USD_PERP"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
            break
    return s.strip("-_")


def aggregate_by_symbol(snapshots: List[MarketSnapshot]) -> Dict[str, Dict[str, MarketSnapshot]]:
    """把 snapshot 列表按 base_symbol → exchange → snapshot 重组，方便引擎匹配。"""
    out: Dict[str, Dict[str, MarketSnapshot]] = {}
    for snap in snapshots:
        out.setdefault(snap.base_symbol, {})[snap.exchange] = snap
    return out
