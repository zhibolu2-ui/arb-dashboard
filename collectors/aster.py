"""Aster (asterdex) 公共行情采集器。

Binance fork-style API，公共接口超简单：
  - GET /fapi/v1/exchangeInfo                所有 symbol 元数据
  - GET /fapi/v1/ticker/bookTicker           全部 symbol 的 bid/ask（一次返回）
  - GET /fapi/v1/premiumIndex                全部 symbol 的 mark/funding（一次返回）

所有接口都不需要 key。
"""
from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Dict, List, Optional

import httpx

from .base import BaseCollector, ExchangeFees, MarketSnapshot


class AsterCollector(BaseCollector):
    name = "aster"
    quote = "USDT"
    # Aster 标准账户：maker 0.020% / taker 0.050%
    fees = ExchangeFees(maker_bps=2.0, taker_bps=5.0)

    BASE_URL = "https://fapi.asterdex.com"

    def __init__(self, http_timeout: float = 8.0):
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=http_timeout,
            headers={"User-Agent": "arb-dashboard/0.1"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, **params) -> object:
        resp = await self._client.get(path, params=params or None)
        resp.raise_for_status()
        return resp.json()

    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        info, books, premiums = await asyncio.gather(
            self._get("/fapi/v1/exchangeInfo"),
            self._get("/fapi/v1/ticker/bookTicker"),
            self._get("/fapi/v1/premiumIndex"),
        )

        # 仅 PERPETUAL + TRADING
        perp_meta: Dict[str, dict] = {
            s["symbol"]: s for s in info.get("symbols", [])
            if s.get("contractType") == "PERPETUAL" and s.get("status") == "TRADING"
        }
        book_by_symbol: Dict[str, dict] = {b["symbol"]: b for b in books}
        prem_by_symbol: Dict[str, dict] = {p["symbol"]: p for p in premiums}

        out: List[MarketSnapshot] = []
        for sym, meta in perp_meta.items():
            base = meta.get("baseAsset") or sym.replace("USDT", "")
            quote = meta.get("quoteAsset") or "USDT"
            book = book_by_symbol.get(sym, {})
            prem = prem_by_symbol.get(sym, {})

            bid = _to_decimal(book.get("bidPrice"))
            ask = _to_decimal(book.get("askPrice"))
            mark = _to_decimal(prem.get("markPrice"))
            funding_rate = _to_decimal(prem.get("lastFundingRate"))

            out.append(MarketSnapshot(
                exchange=self.name,
                base_symbol=base.upper(),
                quote_symbol=quote,
                raw_symbol=sym,
                bid=bid,
                ask=ask,
                last=mark,            # Aster ticker 端点没有 lastPrice，先用 mark
                mark=mark,
                funding_rate=funding_rate,
                funding_interval_sec=8 * 3600,   # Aster 8 小时 funding
                next_funding_ts_ms=_to_int(prem.get("nextFundingTime")),
            ))
        return out


def _to_decimal(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def _to_int(v) -> Optional[int]:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except Exception:
        return None
