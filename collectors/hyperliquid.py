"""Hyperliquid 公共行情采集器。

只用一个 POST 接口就能拿到全部 230+ 永续的 mark/mid/funding/oi/24h 量：
  POST https://api.hyperliquid.xyz/info  body={"type":"metaAndAssetCtxs"}

返回值结构（顺序对齐）：
  [{universe: [{name, szDecimals, maxLeverage, ...}, ...]},
   [{funding, openInterest, prevDayPx, dayNtlVlm, premium,
     oraclePx, markPx, midPx, impactPxs, dayBaseVlm}, ...]]
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

import httpx

from .base import BaseCollector, ExchangeFees, MarketSnapshot


class HyperliquidCollector(BaseCollector):
    name = "hyperliquid"
    quote = "USDC"
    # Hyperliquid 标准账户：maker 0.015% / taker 0.045%
    fees = ExchangeFees(maker_bps=1.5, taker_bps=4.5)

    BASE_URL = "https://api.hyperliquid.xyz"

    def __init__(self, http_timeout: float = 8.0):
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=http_timeout,
            headers={"User-Agent": "arb-dashboard/0.1"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        resp = await self._client.post("/info", json={"type": "metaAndAssetCtxs"})
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, list) or len(payload) < 2:
            return []

        universe = (payload[0] or {}).get("universe", []) or []
        ctxs = payload[1] or []

        out: List[MarketSnapshot] = []
        for meta, ctx in zip(universe, ctxs):
            name = (meta.get("name") or "").upper()
            if not name or ctx is None:
                continue
            mark = _to_decimal(ctx.get("markPx"))
            mid = _to_decimal(ctx.get("midPx"))
            impact = ctx.get("impactPxs") or []
            bid = _to_decimal(impact[0]) if len(impact) >= 2 else None
            ask = _to_decimal(impact[1]) if len(impact) >= 2 else None
            funding_rate = _to_decimal(ctx.get("funding"))   # 已经是小数（每小时）
            volume_quote = _to_decimal(ctx.get("dayNtlVlm"))
            oi = _to_decimal(ctx.get("openInterest"))

            out.append(MarketSnapshot(
                exchange=self.name,
                base_symbol=name,
                quote_symbol="USDC",
                raw_symbol=name,
                bid=bid,
                ask=ask,
                last=mid,
                mark=mark,
                funding_rate=funding_rate,
                funding_interval_sec=3600,   # Hyperliquid 1 小时 funding
                open_interest=oi,
                volume_24h_quote=volume_quote,
            ))
        return out


def _to_decimal(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None
