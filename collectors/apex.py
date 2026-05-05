"""Apex Pro 公共行情采集器。

  - GET /api/v3/symbols                          拿全部 perpetual 元数据（contractConfig.perpetualContract）
  - GET /api/v3/ticker?symbol=BTCUSDT            单个 perp 的 24h ticker（含 funding/mark/last 等）
                                                  注意 symbol 用 crossSymbolName 'BTCUSDT'，不是 'BTC-USDT'

为避免 135 个 ticker 串行慢，全部并发拉。
"""
from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import httpx

from .base import BaseCollector, ExchangeFees, MarketSnapshot


class ApexCollector(BaseCollector):
    name = "apex"
    quote = "USDT"
    # Apex Pro 标准账户：maker 0.020% / taker 0.050%
    fees = ExchangeFees(maker_bps=2.0, taker_bps=5.0)

    BASE_URL = "https://pro.apex.exchange"

    def __init__(self, http_timeout: float = 12.0, concurrency: int = 30):
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=http_timeout,
            headers={"User-Agent": "arb-dashboard/0.1"},
        )
        self._sem = asyncio.Semaphore(concurrency)

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, **params) -> object:
        async with self._sem:
            resp = await self._client.get(path, params=params or None)
            resp.raise_for_status()
            return resp.json()

    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        symbols_resp = await self._get("/api/v3/symbols")
        contracts: List[dict] = (
            (symbols_resp.get("data") or {})
            .get("contractConfig", {})
            .get("perpetualContract") or []
        )
        # 仅启用交易的
        contracts = [c for c in contracts if c.get("enableTrade") and c.get("enableOpenPosition")]

        # 准备 (cross_symbol_name, base_symbol, dash_symbol) 三元组
        meta: Dict[str, Tuple[str, str]] = {}
        for c in contracts:
            cross_name = c.get("crossSymbolName")  # e.g. 'BTCUSDT'
            dash_sym = c.get("symbol")             # e.g. 'BTC-USDT'
            base = c.get("baseTokenId") or (dash_sym.split("-")[0] if dash_sym else "")
            if not cross_name or not base:
                continue
            meta[cross_name] = (base.upper(), dash_sym or cross_name)

        # 并发拉 ticker
        tasks = [self._fetch_ticker(s) for s in meta.keys()]
        ticker_results = await asyncio.gather(*tasks, return_exceptions=True)

        out: List[MarketSnapshot] = []
        for cross_name, res in zip(meta.keys(), ticker_results):
            base, dash_sym = meta[cross_name]
            if isinstance(res, Exception) or not res:
                continue
            t = res

            mark = _to_decimal(t.get("markPrice"))
            last = _to_decimal(t.get("lastPrice"))
            funding_rate = _to_decimal(t.get("fundingRate"))
            oi = _to_decimal(t.get("openInterest"))
            vol_quote = _to_decimal(t.get("turnover24h"))

            out.append(MarketSnapshot(
                exchange=self.name,
                base_symbol=base,
                quote_symbol="USDT",
                raw_symbol=dash_sym,
                bid=last,    # Apex ticker 端点没有 bid/ask，用 last 兜底
                ask=last,
                last=last,
                mark=mark,
                funding_rate=funding_rate,
                funding_interval_sec=8 * 3600,    # Apex 8 小时一次 funding
                open_interest=oi,
                volume_24h_quote=vol_quote,
            ))
        return out

    async def _fetch_ticker(self, cross_symbol: str) -> Optional[dict]:
        try:
            r = await self._get("/api/v3/ticker", symbol=cross_symbol)
            data = r.get("data") if isinstance(r, dict) else None
            if isinstance(data, list) and data:
                return data[0]
            return None
        except Exception:
            return None


def _to_decimal(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None
