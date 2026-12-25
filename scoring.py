"""Confluence scoring. Each check adds +1 (bullish), -1 (bearish) or 0."""
from __future__ import annotations

import pandas as pd

THRESHOLD = 5


def _sign(x) -> int | None:
    if pd.isna(x):
        return None
    return 1 if x > 0 else -1 if x < 0 else 0


def _label(x, bull: tuple, bear: tuple) -> int | None:
    if x == "NA":
        return None
    return 1 if x in bull else -1 if x in bear else 0


def confluence(r: dict):
    """Returns (net score, number of checks with data, detail text)."""
    cross_bull, cross_bear = ("BULL", "FRESH_BULL"), ("BEAR", "FRESH_BEAR")
    checks = {
        "VWAP": _sign(r.get("PCT_DIST_VWAP")),
        "EMA9_15M": _sign(r.get("PCT_DIFF_EMA9_15M")),
        "X75M": _label(r.get("EMA9_22_CROSS_75M", "NA"), cross_bull, cross_bear),
        "XD": _label(r.get("EMA9_28_CROSS_D", "NA"), cross_bull, cross_bear),
        "ORB": _label(r.get("ORB", "NA"), ("ABOVE",), ("BELOW",)),
        "DRB": _label(r.get("DRB", "NA"), ("ABOVE",), ("BELOW",)),
        "DMA200": _sign(r.get("PCT_DIFF_200DMA")),
        "DMA50": _sign(r.get("PCT_DIFF_50DMA")),
        "DMA20": _sign(r.get("PCT_DIFF_20DMA")),
        "RSI": _label(r.get("RSI_REGIME", "NA"), ("BULL_RANGE",), ("BEAR_RANGE",)),
    }
    have = {k: v for k, v in checks.items() if v is not None}
    detail = " ".join(f"{k}{'+' if v > 0 else '-' if v < 0 else '='}"
                      for k, v in have.items())
    return sum(have.values()), len(have), detail


def view(net: int, r: dict) -> str:
    if net >= THRESHOLD:
        return "BULLISH"
    if net <= -THRESHOLD:
        return "BEARISH"
    return "NEUTRAL"


def quality_note(r: dict) -> str:
    notes = []
    t, gap, vw, rs = (r.get("AVG_TURNOVER_CR"), r.get("GAP_PCT"),
                      r.get("PCT_DIST_VWAP"), r.get("RSI14"))
    if not pd.isna(t) and t < 100:
        notes.append("LOW_LIQUIDITY")
    if not pd.isna(gap) and abs(gap) >= 2:
        notes.append("BIG_GAP")
    if not pd.isna(vw) and abs(vw) >= 2:
        notes.append("EXTENDED_FROM_VWAP")
    if not pd.isna(rs) and rs >= 75:
        notes.append("RSI_HIGH")
    if not pd.isna(rs) and rs <= 25:
        notes.append("RSI_LOW")
    return "|".join(notes) or "OK"
