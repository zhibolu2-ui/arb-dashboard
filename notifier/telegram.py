"""Telegram Bot 告警。

环境变量：
  TG_BOT_TOKEN   从 @BotFather 拿到
  TG_CHAT_ID     可以是群 id（负数）或用户 id；用 @userinfobot 拿到
"""
from __future__ import annotations

import os
from typing import Iterable, List, Optional

import httpx

from ..engine.funding_arb import FundingArbSignal
from ..engine.spread_arb import SpreadArbSignal


class TelegramNotifier:
    def __init__(self, token: Optional[str] = None, chat_id: Optional[str] = None,
                 timeout: float = 8.0):
        self.token = (token or os.getenv("TG_BOT_TOKEN") or "").strip()
        self.chat_id = (chat_id or os.getenv("TG_CHAT_ID") or "").strip()
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def send_text(self, text: str, parse_mode: str = "Markdown") -> bool:
        if not self.enabled:
            return False
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        try:
            resp = httpx.post(
                url,
                data={
                    "chat_id": self.chat_id,
                    "text": text[:4096],
                    "parse_mode": parse_mode,
                    "disable_web_page_preview": "true",
                },
                timeout=self.timeout,
            )
            return resp.status_code == 200
        except Exception:
            return False


def send_spread_alert(signals: List[SpreadArbSignal], threshold_bps: float,
                      max_lines: int = 10) -> bool:
    """把价差套利信号推到 Telegram。"""
    notifier = TelegramNotifier()
    if not notifier.enabled or not signals:
        return False
    lines = [f"*📈 价差套利信号*  阈值净利 ≥ {threshold_bps:.1f} bps"]
    for s in signals[:max_lines]:
        lines.append(
            f"`{s.base_symbol}` {s.long_exchange}→{s.short_exchange}  "
            f"net=*{s.net_bps:+.2f}bps* (gross={s.gross_spread_bps:+.2f}, fee={s.fee_bps:.1f})"
        )
    return notifier.send_text("\n".join(lines))


def send_funding_alert(signals: List[FundingArbSignal], threshold_apr_pct: float,
                       max_lines: int = 10) -> bool:
    """把 Funding 套利信号推到 Telegram。"""
    notifier = TelegramNotifier()
    if not notifier.enabled or not signals:
        return False
    lines = [f"*💰 Funding 套利信号*  阈值年化差 ≥ {threshold_apr_pct:.1f}%"]
    for s in signals[:max_lines]:
        be = f"{s.breakeven_days:.1f}d 回本" if s.breakeven_days else "—"
        lines.append(
            f"`{s.base_symbol}` 多 {s.long_exchange}({s.long_funding_apr*100:+.2f}%) "
            f"/ 空 {s.short_exchange}({s.short_funding_apr*100:+.2f}%)  "
            f"diff=*{s.apr_diff*100:+.2f}%*  {be}"
        )
    return notifier.send_text("\n".join(lines))


def alert_signals(spread_signals: Iterable[SpreadArbSignal],
                  funding_signals: Iterable[FundingArbSignal],
                  spread_threshold_bps: float = 10.0,
                  funding_threshold_apr: float = 0.50) -> dict:
    """一次性发送两类告警，返回各自是否成功。"""
    spread_signals = list(spread_signals)
    funding_signals = list(funding_signals)
    return {
        "spread_sent": send_spread_alert(spread_signals, spread_threshold_bps),
        "funding_sent": send_funding_alert(funding_signals, funding_threshold_apr * 100),
    }
