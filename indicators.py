"""Indicator calculations used by fno_screener.py."""
from __future__ import annotations

import numpy as np
import pandas as pd

OPEN_MIN = 9 * 60 + 15  # NSE session opens 09:15 IST


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = _wilder(d.clip(lower=0), n)
    down = _wilder(-d.clip(upper=0), n)
    out = 100 - 100 / (1 + up / down.replace(0, np.nan))
    return out.mask((down == 0) & (up > 0), 100.0)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"],
                    (df["High"] - pc).abs(),
                    (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return _wilder(tr, n)


def pct_diff(a, b) -> float:
    """Percent distance of a from b."""
    if pd.isna(a) or pd.isna(b) or b == 0:
        return np.nan
    return round((float(a) - float(b)) / float(b) * 100, 2)


def week52(daily: pd.DataFrame, sessions: int = 250):
    w = daily.tail(sessions)
    return float(w["High"].max()), float(w["Low"].min())


def ema_cross_state(close: pd.Series, fast: int, slow: int):
    """
    Returns (state, bars_since_cross).
    FRESH_BULL / FRESH_BEAR = crossed within the last 3 bars.
    bars = -1 when no cross is found in the available history.
    """
    close = close.dropna()
    if len(close) < slow + 1:
        return "NA", -1
    diff = (ema(close, fast) - ema(close, slow)).dropna()
    if diff.empty:
        return "NA", -1
    above = diff > 0
    now = bool(above.iloc[-1])
    other = np.flatnonzero(above.values != now)
    bars = int(len(above) - 2 - other[-1]) if other.size else -1
    side = "BULL" if now else "BEAR"
    return (f"FRESH_{side}" if 0 <= bars <= 3 else side), bars


def session_vwap(t: pd.DataFrame) -> float:
    vol = t["Volume"].fillna(0)
    if vol.sum() <= 0:
        return np.nan
    typical = (t["High"] + t["Low"] + t["Close"]) / 3
    return float((typical * vol).sum() / vol.sum())


def opening_range(t: pd.DataFrame, n_bars: int = 2):
    """High/low of 09:15-09:45 (first two 15-min bars)."""
    if len(t) < n_bars:
        return np.nan, np.nan
    first = t.iloc[:n_bars]
    return float(first["High"].max()), float(first["Low"].min())


def range_status(price, hi, lo) -> str:
    if pd.isna(price) or pd.isna(hi) or pd.isna(lo):
        return "NA"
    if price > hi:
        return "ABOVE"
    if price < lo:
        return "BELOW"
    return "INSIDE"


def slot_volume_baseline(d15: pd.DataFrame, n_bars: int, sessions: int = 20) -> float:
    """Average volume of the first n_bars over the last completed sessions."""
    today = pd.Timestamp.now(tz="Asia/Kolkata").date()
    totals = [g["Volume"].iloc[:n_bars].sum()
              for day, g in d15.groupby(d15.index.date)
              if day != today and len(g) >= n_bars]
    totals = [v for v in totals[-sessions:] if v > 0]
    return float(np.mean(totals)) if totals else np.nan


def slot_rvol(t: pd.DataFrame, base: float, n_bars: int) -> float:
    if pd.isna(base) or base <= 0 or len(t) < n_bars:
        return np.nan
    return round(float(t["Volume"].iloc[:n_bars].sum()) / base, 2)


def resample_to_75m(d15: pd.DataFrame) -> pd.DataFrame:
    """Five equal 75-min bars per session, anchored at 09:15."""
    idx = d15.index
    mins = idx.hour * 60 + idx.minute - OPEN_MIN
    keep = (mins >= 0) & (mins < 375)
    d = d15[keep]
    if d.empty:
        return d
    keys = [d.index.date, np.asarray(mins[keep]) // 75]
    out = d.groupby(keys).agg({"Open": "first", "High": "max", "Low": "min",
                               "Close": "last", "Volume": "sum"})
    return out.dropna(subset=["Close"])


def vdu_flag(daily: pd.DataFrame) -> int:
    """1 if the 5 sessions before the latest one averaged < 60% of the prior 50."""
    v = daily["Volume"].dropna()
    if len(v) < 56:
        return 0
    base = v.iloc[-56:-6].mean()
    return int(base > 0 and v.iloc[-6:-1].mean() < 0.6 * base)


def rsi_regime(r: pd.Series, lookback: int = 30) -> str:
    """Cardwell ranges: bull holds about 40-80, bear about 20-60."""
    w = r.dropna().tail(lookback)
    if len(w) < lookback:
        return "NA"
    if w.min() >= 40 and w.max() >= 60:
        return "BULL_RANGE"
    if w.max() <= 60 and w.min() <= 40:
        return "BEAR_RANGE"
    return "TRANSITION"


def rsi_slope(r: pd.Series, n: int = 3) -> float:
    r = r.dropna()
    if len(r) <= n:
        return np.nan
    return round(float(r.iloc[-1] - r.iloc[-1 - n]), 1)


def cardwell_reversal(close: pd.Series, r: pd.Series,
                      lookback: int = 60, recent: int = 15) -> str:
    """
    POSITIVE: price makes a higher low while RSI makes a lower low.
    NEGATIVE: price makes a lower high while RSI makes a higher high.
    Pivots need 2 bars on each side; the second must be recent.
    """
    df = pd.DataFrame({"c": close, "r": r}).dropna().tail(lookback)
    if len(df) < 20:
        return "NONE"
    v = df["r"].values
    c = df["c"].values

    def pivots(low: bool):
        pick = min if low else max
        return [i for i in range(2, len(v) - 2) if v[i] == pick(v[i - 2:i + 3])]

    found = []
    lows = pivots(True)
    if len(lows) >= 2:
        a, b = lows[-2], lows[-1]
        if b >= len(v) - recent and c[b] > c[a] and v[b] < v[a]:
            found.append((b, "POSITIVE"))
    highs = pivots(False)
    if len(highs) >= 2:
        a, b = highs[-2], highs[-1]
        if b >= len(v) - recent and c[b] < c[a] and v[b] > v[a]:
            found.append((b, "NEGATIVE"))
    return max(found)[1] if found else "NONE"


def avg_turnover_cr(daily: pd.DataFrame, n: int = 20) -> float:
    t = (daily["Close"] * daily["Volume"]).dropna().tail(n)
    return round(float(t.mean()) / 1e7, 1) if len(t) else np.nan
