"""Extended (x10) 公共行情采集器。

  - GET /api/v1/info/markets    一次返回全部市场（含 marketStats: bid/ask/mark/funding 等）
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

import httpx

from .base import BaseCollector, ExchangeFees, MarketSnapshot


class ExtendedCollector(BaseCollector):
    name = "extended"
    quote = "USD"
    # Extended 标准账户：maker 0.020% / taker 0.050%
    fees = ExchangeFees(maker_bps=2.0, taker_bps=5.0)

    BASE_URL = "https://api.starknet.extended.exchange"

    def __init__(self, http_timeout: float = 8.0):
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=http_timeout,
            headers={"User-Agent": "arb-dashboard/0.1"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        resp = await self._client.get("/api/v1/info/markets")
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("status") != "OK":
            return []
        markets = payload.get("data") or []

        out: List[MarketSnapshot] = []
        for m in markets:
            if m.get("status") != "ACTIVE":
                continue
            name = m.get("name") or ""        # e.g. "ENA-USD"
            base = (m.get("assetName") or name.split("-")[0]).upper()
            stats = m.get("marketStats") or {}

            bid = _to_decimal(stats.get("bidPrice"))
            ask = _to_decimal(stats.get("askPrice"))
            last = _to_decimal(stats.get("lastPrice"))
            mark = _to_decimal(stats.get("markPrice"))
            funding_rate = _to_decimal(stats.get("fundingRate"))
            volume = _to_decimal(stats.get("dailyVolume"))
            oi = _to_decimal(stats.get("openInterestBase"))
            next_funding = stats.get("nextFundingRate")  # 是 timestamp(ms)

            out.append(MarketSnapshot(
                exchange=self.name,
                base_symbol=base,
                quote_symbol="USD",
                raw_symbol=name,
                bid=bid,
                ask=ask,
                last=last,
                mark=mark,
                funding_rate=funding_rate,
                funding_interval_sec=3600,   # Extended 1 小时一次 funding
                next_funding_ts_ms=int(next_funding) if isinstance(next_funding, (int, float)) else None,
                open_interest=oi,
                volume_24h_quote=volume,
            ))
        return out


def _to_decimal(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None
