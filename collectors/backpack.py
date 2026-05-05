"""Backpack 公共行情采集器。

仅使用公开 REST 接口，不需要 API Key：
  - GET /api/v1/markets         市场元数据
  - GET /api/v1/tickers         24h 行情（拿 lastPrice / 24h 量）
  - GET /api/v1/markPrices      标记价 + 当前 funding + 下次结算时间
  - GET /api/v1/depth?symbol=X  单市场盘口（top of book），仅对量 top N 个市场拉
"""
from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import httpx

from .base import BaseCollector, ExchangeFees, MarketSnapshot, normalize_base_symbol


class BackpackCollector(BaseCollector):
    name = "backpack"
    quote = "USDC"
    fees = ExchangeFees(maker_bps=2.0, taker_bps=5.0)

    BASE_URL = "https://api.backpack.exchange"

    def __init__(self, http_timeout: float = 8.0, fetch_top_n_orderbook: int = 30):
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=http_timeout,
            headers={"User-Agent": "arb-dashboard/0.1"},
        )
        self.fetch_top_n_orderbook = fetch_top_n_orderbook

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, **params) -> object:
        resp = await self._client.get(path, params=params or None)
        resp.raise_for_status()
        return resp.json()

    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        markets, tickers, mark_prices = await asyncio.gather(
            self._get("/api/v1/markets"),
            self._get("/api/v1/tickers"),
            self._get("/api/v1/markPrices"),
        )

        perp_markets = [m for m in markets if m.get("marketType") == "PERP"]
        ticker_by_symbol: Dict[str, dict] = {t["symbol"]: t for t in tickers}
        mp_by_symbol: Dict[str, dict] = {m["symbol"]: m for m in mark_prices}

        # 选 top N 24h 量的 perp 拉盘口
        with_volume = []
        for m in perp_markets:
            sym = m["symbol"]
            tk = ticker_by_symbol.get(sym, {})
            vol = _to_decimal(tk.get("quoteVolume")) or Decimal(0)
            with_volume.append((sym, vol))
        with_volume.sort(key=lambda x: x[1], reverse=True)
        top_symbols = [s for s, _ in with_volume[: self.fetch_top_n_orderbook]]

        depth_results = await asyncio.gather(
            *[self._fetch_top_book(s) for s in top_symbols],
            return_exceptions=True,
        )
        bid_ask_by_symbol: Dict[str, Tuple[Optional[Decimal], Optional[Decimal]]] = {}
        for sym, res in zip(top_symbols, depth_results):
            if isinstance(res, tuple):
                bid_ask_by_symbol[sym] = res

        out: List[MarketSnapshot] = []
        for m in perp_markets:
            sym = m["symbol"]
            base = m.get("baseSymbol") or normalize_base_symbol(sym)
            quote = m.get("quoteSymbol") or "USDC"
            mp = mp_by_symbol.get(sym, {})
            tk = ticker_by_symbol.get(sym, {})

            funding_rate = _to_decimal(mp.get("fundingRate"))
            mark = _to_decimal(mp.get("markPrice"))
            last = _to_decimal(tk.get("lastPrice"))
            volume = _to_decimal(tk.get("quoteVolume"))
            bid, ask = bid_ask_by_symbol.get(sym, (None, None))

            funding_interval_sec = int(int(m.get("fundingInterval", 3600000)) / 1000) or 3600

            out.append(MarketSnapshot(
                exchange=self.name,
                base_symbol=base,
                quote_symbol=quote,
                raw_symbol=sym,
                bid=bid,
                ask=ask,
                last=last,
                mark=mark,
                funding_rate=funding_rate,
                funding_interval_sec=funding_interval_sec,
                next_funding_ts_ms=_to_int(mp.get("nextFundingTimestamp")),
                volume_24h_quote=volume,
            ))

        return out

    async def _fetch_top_book(self, symbol: str) -> Tuple[Optional[Decimal], Optional[Decimal]]:
        try:
            d = await self._get("/api/v1/depth", symbol=symbol)
            bids = d.get("bids") or []
            asks = d.get("asks") or []
            best_bid = _to_decimal(bids[-1][0]) if bids else None  # bids 是升序
            best_ask = _to_decimal(asks[0][0]) if asks else None
            return best_bid, best_ask
        except Exception:
            return None, None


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
