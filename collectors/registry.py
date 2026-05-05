"""采集器注册表。

把 ENABLED_EXCHANGES 环境变量解析成实际的 Collector 实例。
M2 阶段加新 exchange 只需要：
  1. 在 collectors/ 下加 xxx.py
  2. 在 _CLASSES 里登记
"""
from __future__ import annotations

import asyncio
import os
from typing import Dict, List, Type

from .apex import ApexCollector
from .aster import AsterCollector
from .backpack import BackpackCollector
from .base import BaseCollector, MarketSnapshot
from .extended import ExtendedCollector
from .hyperliquid import HyperliquidCollector
from .lighter import LighterCollector
from .paradex import ParadexCollector

_CLASSES: Dict[str, Type[BaseCollector]] = {
    BackpackCollector.name: BackpackCollector,
    LighterCollector.name: LighterCollector,
    HyperliquidCollector.name: HyperliquidCollector,
    AsterCollector.name: AsterCollector,
    ParadexCollector.name: ParadexCollector,
    ExtendedCollector.name: ExtendedCollector,
    ApexCollector.name: ApexCollector,
}


class CollectorRegistry:
    def __init__(self, names: List[str]):
        self.collectors: List[BaseCollector] = []
        for n in names:
            n = n.strip().lower()
            if not n:
                continue
            klass = _CLASSES.get(n)
            if klass is None:
                raise ValueError(f"未知 collector: {n}（已注册：{list(_CLASSES)}）")
            self.collectors.append(klass())

    @property
    def names(self) -> List[str]:
        return [c.name for c in self.collectors]

    @property
    def fees_map(self) -> Dict[str, "object"]:
        return {c.name: c.fees for c in self.collectors}

    async def fetch_all(self) -> List[MarketSnapshot]:
        results = await asyncio.gather(
            *[c.fetch_snapshots() for c in self.collectors],
            return_exceptions=True,
        )
        snaps: List[MarketSnapshot] = []
        for c, res in zip(self.collectors, results):
            if isinstance(res, Exception):
                print(f"[WARN] collector {c.name} 失败：{res}")
                continue
            snaps.extend(res)
        return snaps

    async def close(self) -> None:
        await asyncio.gather(*[c.close() for c in self.collectors], return_exceptions=True)


def get_default_registry() -> CollectorRegistry:
    raw = os.getenv("ENABLED_EXCHANGES", "backpack,lighter")
    names = [x for x in raw.split(",") if x.strip()]
    return CollectorRegistry(names)
