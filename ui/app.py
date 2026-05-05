"""Streamlit MVP 主程序。

跑：
    streamlit run arb_dashboard/ui/app.py

页面：
    - 概览：所有共同合约的关键数字
    - 价差套利：按净利 bps 排序
    - Funding 套利：按年化差排序
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import List

import pandas as pd
import streamlit as st

# 让脚本能直接 streamlit run（修复 import 路径）
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from arb_dashboard.collectors import MarketSnapshot, get_default_registry  # noqa: E402
from arb_dashboard.engine import (  # noqa: E402
    compute_funding_signals,
    compute_spread_signals,
)


st.set_page_config(
    page_title="跨所套利监控面板",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ============================================================
# 数据获取（带 30s 缓存避免每次刷新都 hit 交易所）
# ============================================================
@st.cache_resource
def _get_registry():
    # 默认启用全部已实现的采集器（用户可通过 ENABLED_EXCHANGES env 覆盖）
    if not os.getenv("ENABLED_EXCHANGES"):
        os.environ["ENABLED_EXCHANGES"] = "backpack,lighter,hyperliquid,aster,paradex,extended,apex"
    return get_default_registry()


@st.cache_data(ttl=30, show_spinner=False)
def fetch_data():
    registry = _get_registry()
    snapshots = asyncio.run(registry.fetch_all())
    fees_map = registry.fees_map
    return snapshots, fees_map, time.time()


# ============================================================
# Helper：把 dataclass 列表转成 dataframe
# ============================================================
def snapshots_to_df(snaps: List[MarketSnapshot]) -> pd.DataFrame:
    rows = []
    for s in snaps:
        rows.append({
            "交易所": s.exchange,
            "Symbol": s.base_symbol,
            "原始 symbol": s.raw_symbol,
            "买价": _fmt(s.bid),
            "卖价": _fmt(s.ask),
            "中间价": _fmt(s.mid),
            "标记价": _fmt(s.mark),
            "最近价": _fmt(s.last),
            "盘口价差(bps)": _round(s.spread_bps, 2),
            "Funding(每期)": _round(float(s.funding_rate) * 100 if s.funding_rate is not None else None, 5),
            "Funding APR(%)": _round((s.funding_apr or 0) * 100 if s.funding_apr is not None else None, 2),
            "24h成交(quote)": _fmt(s.volume_24h_quote),
        })
    return pd.DataFrame(rows)


def _fmt(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        return float(v)
    return v


def _round(v, n):
    if v is None:
        return None
    try:
        return round(v, n)
    except Exception:
        return None


# ============================================================
# Sidebar
# ============================================================
st.sidebar.title("📊 跨所套利监控")

if st.sidebar.button("🔄 立即刷新数据", use_container_width=True):
    fetch_data.clear()

st.sidebar.markdown("---")
st.sidebar.markdown("**套利阈值**")
spread_threshold = st.sidebar.slider("价差套利最小净利 (bps)", -10, 100,
                                     int(float(os.getenv("SPREAD_NET_BPS_MIN", "5"))), 1)
funding_threshold = st.sidebar.slider("Funding 套利最小年化差 (%)", -10, 200,
                                      int(float(os.getenv("FUNDING_APR_DIFF_MIN", "20"))), 1)

st.sidebar.markdown("---")
st.sidebar.markdown("**已启用交易所**")
registry = _get_registry()
for c in registry.collectors:
    st.sidebar.markdown(f"- `{c.name}` (maker {c.fees.maker_bps} bps / taker {c.fees.taker_bps} bps)")


# ============================================================
# Main
# ============================================================
with st.spinner("拉取行情中..."):
    try:
        snapshots, fees_map, fetched_at = fetch_data()
    except Exception as e:
        st.error(f"采集失败：{e}")
        st.stop()

st.caption(f"⏱ 数据时间：{datetime.fromtimestamp(fetched_at).strftime('%Y-%m-%d %H:%M:%S')} | "
           f"采集到 {len(snapshots)} 条快照")

tab_overview, tab_spread, tab_funding = st.tabs(["🌐 概览", "↔ 价差套利", "💰 Funding 套利"])

# ---------- 概览 ----------
with tab_overview:
    st.subheader("所有市场快照")

    df = snapshots_to_df(snapshots)
    if df.empty:
        st.warning("没有拉到任何数据")
    else:
        ex_filter = st.multiselect(
            "筛选交易所",
            options=sorted(df["交易所"].unique()),
            default=sorted(df["交易所"].unique()),
        )
        symbol_filter = st.text_input("Symbol 模糊搜索（如 BTC、MEGA）", "")
        df_show = df[df["交易所"].isin(ex_filter)]
        if symbol_filter:
            df_show = df_show[df_show["Symbol"].str.contains(symbol_filter.upper())]

        st.dataframe(
            df_show.sort_values("Symbol"),
            use_container_width=True,
            hide_index=True,
            height=600,
        )

        col1, col2, col3 = st.columns(3)
        col1.metric("总快照数", len(df))
        col2.metric("覆盖交易所", df["交易所"].nunique())
        col3.metric("覆盖 Symbol", df["Symbol"].nunique())

# ---------- 价差套利 ----------
with tab_spread:
    st.subheader("跨所价差套利信号（按净利 bps 排序）")
    st.caption("假设双边都吃单（taker 双开双平），最保守口径。挂 maker 实际收益更高。")

    sigs = compute_spread_signals(snapshots, fees_map, min_net_bps=float(spread_threshold))

    if not sigs:
        st.info(f"当前没有净利 ≥ {spread_threshold} bps 的价差机会。"
                "（可降低阈值或等待波动）")
    else:
        rows = []
        for s in sigs:
            rows.append({
                "Symbol": s.base_symbol,
                "做多所(买)": s.long_exchange,
                "做空所(卖)": s.short_exchange,
                "做多 ask": float(s.long_ask),
                "做空 bid": float(s.short_bid),
                "毛价差(bps)": round(s.gross_spread_bps, 2),
                "来回手续费(bps)": round(s.fee_bps, 2),
                "净利(bps)": round(s.net_bps, 2),
                "做多所24h量": float(s.long_24h_vol) if s.long_24h_vol else None,
                "做空所24h量": float(s.short_24h_vol) if s.short_24h_vol else None,
            })
        df_sig = pd.DataFrame(rows)
        st.dataframe(
            df_sig.style.background_gradient(subset=["净利(bps)"], cmap="RdYlGn"),
            use_container_width=True,
            hide_index=True,
            height=500,
        )
        st.success(f"共 {len(sigs)} 条信号 | 最高净利：{sigs[0].net_bps:.2f} bps（{sigs[0].label}）")

# ---------- Funding 套利 ----------
with tab_funding:
    st.subheader("资金费率套利信号（按年化差排序）")
    st.caption("在 funding 更低的所做多 + funding 更高的所做空，每小时 settle 时收/付 funding。")

    sigs = compute_funding_signals(snapshots, fees_map, min_apr_diff=funding_threshold / 100.0)

    if not sigs:
        st.info(f"当前没有 funding 年化差 ≥ {funding_threshold}% 的机会。")
    else:
        rows = []
        for s in sigs:
            rows.append({
                "Symbol": s.base_symbol,
                "做多所(收funding)": s.long_exchange,
                "做空所(收funding)": s.short_exchange,
                "做多 funding APR(%)": round(s.long_funding_apr * 100, 3),
                "做空 funding APR(%)": round(s.short_funding_apr * 100, 3),
                "年化差(%)": round(s.apr_diff * 100, 3),
                "来回手续费(bps)": round(s.fee_bps_open_close, 2),
                "回本天数": round(s.breakeven_days, 2) if s.breakeven_days else None,
            })
        df_sig = pd.DataFrame(rows)
        st.dataframe(
            df_sig.style.background_gradient(subset=["年化差(%)"], cmap="RdYlGn"),
            use_container_width=True,
            hide_index=True,
            height=500,
        )
        s = sigs[0]
        st.success(
            f"共 {len(sigs)} 条信号 | 最佳：{s.label} | 年化差 {s.apr_diff*100:.2f}% | "
            f"{s.breakeven_days:.1f} 天回本（如果年化差不变）"
            if s.breakeven_days else f"{len(sigs)} 条信号"
        )
