"""Paradex 公共行情采集器。

  - GET /v1/markets/summary?market=ALL   一次返回全部市场（含期权和 PERP）

需过滤只要 PERP（Paradex 还有大量 BTC-USD-DDMMM-STRIKE-P/C 的期权）。
PERP symbol 形如 'BTC-USD-PERP'。
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

import httpx

from .base import BaseCollector, ExchangeFees, MarketSnapshot


class ParadexCollector(BaseCollector):
    name = "paradex"
    quote = "USDC"
    # Paradex 标准账户：maker 0.010% / taker 0.030%
    fees = ExchangeFees(maker_bps=1.0, taker_bps=3.0)

    BASE_URL = "https://api.prod.paradex.trade"

    def __init__(self, http_timeout: float = 8.0):
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=http_timeout,
            headers={"User-Agent": "arb-dashboard/0.1"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        resp = await self._client.get("/v1/markets/summary", params={"market": "ALL"})
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("results") or []

        out: List[MarketSnapshot] = []
        for m in results:
            sym = m.get("symbol") or ""
            if not sym.endswith("-PERP"):
                continue
            base = sym.split("-")[0]

            mark = _to_decimal(m.get("mark_price"))
            bid = _to_decimal(m.get("bid"))
            ask = _to_decimal(m.get("ask"))
            last = _to_decimal(m.get("last_traded_price"))
            funding_rate = _to_decimal(m.get("funding_rate"))
            volume_24h = _to_decimal(m.get("volume_24h"))
            oi = _to_decimal(m.get("open_interest"))

            out.append(MarketSnapshot(
                exchange=self.name,
                base_symbol=base.upper(),
                quote_symbol="USDC",
                raw_symbol=sym,
                bid=bid,
                ask=ask,
                last=last,
                mark=mark,
                funding_rate=funding_rate,
                funding_interval_sec=8 * 3600,    # Paradex 8 小时一次 funding
                open_interest=oi,
                volume_24h_quote=volume_24h,
            ))
        return out


def _to_decimal(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None
