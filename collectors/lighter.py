"""Lighter 公共行情采集器。

仅用 REST 公共接口（zk-rollup 节点）：
  - GET /api/v1/orderBookDetails       全部 perp 市场（含 last_trade_price/oi/24h 量）
  - GET /api/v1/orderBookOrders?market_id=X&limit=1   单市场顶档盘口
  - GET /api/v1/fundings?market_id=X&resolution=1h&...  funding 历史

为避免 167 个市场每次刷新都打满 N 次请求，
仅对 24h 成交量 top N 的市场补盘口和 funding。
"""
from __future__ import annotations

import asyncio
import time
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import httpx

from .base import BaseCollector, ExchangeFees, MarketSnapshot


class LighterCollector(BaseCollector):
    name = "lighter"
    quote = "USDC"
    fees = ExchangeFees(maker_bps=0.0, taker_bps=0.0)

    BASE_URL = "https://mainnet.zklighter.elliot.ai"

    def __init__(self, http_timeout: float = 8.0, fetch_top_n: int = 30):
        """fetch_top_n: 仅给 24h 量最大的 N 个市场补盘口和 funding。"""
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=http_timeout,
            headers={"User-Agent": "arb-dashboard/0.1"},
        )
        self.fetch_top_n = fetch_top_n

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, **params) -> dict:
        resp = await self._client.get(path, params=params or None)
        resp.raise_for_status()
        return resp.json()

    async def fetch_snapshots(self) -> List[MarketSnapshot]:
        details = await self._get("/api/v1/orderBookDetails")
        markets: List[dict] = details.get("order_book_details", [])
        markets = [m for m in markets if m.get("market_type") == "perp" and m.get("status") == "active"]

        sorted_markets = sorted(
            markets,
            key=lambda m: float(m.get("daily_quote_token_volume") or 0),
            reverse=True,
        )
        top = sorted_markets[: self.fetch_top_n]
        ids_top = [m["market_id"] for m in top]

        # 并发拉盘口和 funding
        ob_task = asyncio.gather(*[self._fetch_top_book(mid) for mid in ids_top], return_exceptions=True)
        fr_task = asyncio.gather(*[self._fetch_funding(mid) for mid in ids_top], return_exceptions=True)
        ob_results, fr_results = await asyncio.gather(ob_task, fr_task)

        bid_ask_by_id: Dict[int, Tuple[Optional[Decimal], Optional[Decimal]]] = {}
        for mid, res in zip(ids_top, ob_results):
            if isinstance(res, tuple):
                bid_ask_by_id[mid] = res

        funding_by_id: Dict[int, Decimal] = {}
        for mid, res in zip(ids_top, fr_results):
            if isinstance(res, Decimal):
                funding_by_id[mid] = res

        out: List[MarketSnapshot] = []
        for m in markets:
            mid_id = m["market_id"]
            base = m["symbol"]
            last = _to_decimal(m.get("last_trade_price"))
            volume = _to_decimal(m.get("daily_quote_token_volume"))
            oi_base = _to_decimal(m.get("open_interest"))
            funding_rate = funding_by_id.get(mid_id)
            bid, ask = bid_ask_by_id.get(mid_id, (None, None))

            out.append(MarketSnapshot(
                exchange=self.name,
                base_symbol=base.upper(),
                quote_symbol="USDC",
                raw_symbol=f"{base}-PERP",
                bid=bid,
                ask=ask,
                last=last,
                mark=last,
                funding_rate=funding_rate,
                funding_interval_sec=3600,
                open_interest=oi_base,
                volume_24h_quote=volume,
            ))

        return out

    async def _fetch_top_book(self, market_id: int) -> Tuple[Optional[Decimal], Optional[Decimal]]:
        try:
            data = await self._get("/api/v1/orderBookOrders", market_id=market_id, limit=1)
            asks = data.get("asks") or []
            bids = data.get("bids") or []
            best_ask = _to_decimal(asks[0]["price"]) if asks else None
            best_bid = _to_decimal(bids[0]["price"]) if bids else None
            return best_bid, best_ask
        except Exception:
            return None, None

    async def _fetch_funding(self, market_id: int) -> Optional[Decimal]:
        """拿最近一次的 funding rate。Lighter rate 字段是百分比形式（如 '0.0012' 表示 0.0012%）。"""
        try:
            now = int(time.time())
            data = await self._get(
                "/api/v1/fundings",
                market_id=market_id,
                resolution="1h",
                start_timestamp=now - 7200,  # 仅最近 2 小时，避免拉历史全量
                end_timestamp=now,
                count_back=1,
            )
            fundings = data.get("fundings") or []
            if not fundings:
                return None
            last = fundings[-1]
            rate_pct = _to_decimal(last.get("rate"))
            if rate_pct is None:
                return None
            # 把百分比转成小数：0.0012% -> 0.000012
            return rate_pct / Decimal(100)
        except Exception:
            return None


def _to_decimal(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None
