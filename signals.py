"""Daily-candle signals and index levels. Uses only the daily bars already fetched."""
from __future__ import annotations

import numpy as np
import pandas as pd

import indicators as ind

OHLC = ["Open", "High", "Low", "Close"]


def candle_pattern(d: pd.DataFrame) -> str:
    """Pattern of the latest daily candle, or an empty string."""
    if len(d) < 7:
        return ""
    o, h, l, c = (float(d[k].iloc[-1]) for k in OHLC)
    po, pc = float(d["Open"].iloc[-2]), float(d["Close"].iloc[-2])
    rng, body = h - l, abs(c - o)
    if rng <= 0:
        return ""
    if pc < po and c > o and o <= pc and c >= po and body > abs(pc - po):
        return "BULL_ENGULFING"
    if pc > po and c < o and o >= pc and c <= po and body > abs(pc - po):
        return "BEAR_ENGULFING"
    upper, lower = h - max(o, c), min(o, c) - l
    # direction of the five sessions before this candle
    move = float(d["Close"].iloc[-2]) - float(d["Close"].iloc[-7])
    if body > 0.1 * rng and lower >= 2 * body and upper <= 0.25 * rng and move < 0:
        return "HAMMER"
    if body > 0.1 * rng and upper >= 2 * body and lower <= 0.25 * rng and move > 0:
        return "SHOOTING_STAR"
    return "DOJI" if body <= 0.1 * rng else ""


def streak(close: pd.Series) -> int:
    """Number of consecutive up closes (positive) or down closes (negative)."""
    step = np.sign(close.diff().dropna().to_numpy())
    if not step.size or step[-1] == 0:
        return 0
    n = 0
    for s in step[::-1]:
        if s != step[-1]:
            break
        n += 1
    return int(n * step[-1])


def macd_state(close: pd.Series) -> str:
    """MACD 12/26/9. FRESH_ means it crossed within the last 3 sessions."""
    if len(close) < 40:
        return ""
    line = ind.ema(close, 12) - ind.ema(close, 26)
    diff = (line - ind.ema(line, 9)).dropna()
    above = diff.to_numpy() > 0
    other = np.flatnonzero(above != above[-1])
    bars = len(above) - 2 - other[-1] if other.size else -1
    side = "BULL" if above[-1] else "BEAR"
    return f"FRESH_{side}" if 0 <= bars <= 3 else side


def cpr(d: pd.DataFrame, day) -> tuple[float, float, float]:
    """(pivot, CPR top, CPR bottom) from the session before `day`."""
    before = d[[t.date() < day for t in d.index]] if day else d.iloc[:0]
    if before.empty:
        return np.nan, np.nan, np.nan
    h, l, c = (float(before[k].iloc[-1]) for k in ("High", "Low", "Close"))
    pivot, bc = (h + l + c) / 3, (h + l) / 2
    tc = 2 * pivot - bc
    return round(pivot, 2), round(max(tc, bc), 2), round(min(tc, bc), 2)


def daily_signals(daily: pd.DataFrame, price: float, day) -> dict:
    d = daily.dropna(subset=OHLC)
    out = {"PATTERN": "", "INSIDE_DAY": 0, "NR7": 0, "BRK20": "", "PULLBACK": "",
           "STREAK": 0, "SQUEEZE": 0, "MACD_CROSS": "",
           "PIVOT": np.nan, "CPR_TOP": np.nan, "CPR_BOT": np.nan}
    out["PIVOT"], out["CPR_TOP"], out["CPR_BOT"] = cpr(d, day)
    if len(d) < 30:
        return out
    close, high, low = d["Close"], d["High"], d["Low"]
    last = float(close.iloc[-1])

    out["PATTERN"] = candle_pattern(d)
    out["INSIDE_DAY"] = int(high.iloc[-1] <= high.iloc[-2] and low.iloc[-1] >= low.iloc[-2])
    ranges = (high - low).tail(7)
    out["NR7"] = int(ranges.iloc[-1] < ranges.iloc[:-1].min())

    top, bottom = float(high.iloc[-21:-1].max()), float(low.iloc[-21:-1].min())
    out["BRK20"] = "ABOVE" if last > top else "BELOW" if last < bottom else "INSIDE"

    out["STREAK"] = streak(close)
    out["MACD_CROSS"] = macd_state(close)

    # Bollinger band width, compared with the last six months
    width = (4 * close.rolling(20).std() / close.rolling(20).mean()).dropna().tail(126)
    if len(width) >= 60:
        out["SQUEEZE"] = int(width.iloc[-1] <= width.quantile(0.10))

    # Uptrend that has come back to its 20 or 50 day average
    if len(close) >= 200:
        m20, m50, m200 = (float(close.tail(n).mean()) for n in (20, 50, 200))
        came_down = float(high.tail(20).max()) >= last * 1.03
        if last > m200 and m50 > m200 and came_down:
            if abs(last / m20 - 1) <= 0.015:
                out["PULLBACK"] = "DMA20"
            elif abs(last / m50 - 1) <= 0.015:
                out["PULLBACK"] = "DMA50"
    return out


def _num(x):
    return None if x is None or pd.isna(x) else round(float(x), 2)


def index_summary(name: str, daily: pd.DataFrame, d15, day, price: float,
                  change: float, levels: bool = True) -> dict:
    """Levels and trend for an index. India VIX passes levels=False."""
    out = {"name": name, "date": str(day), "price": _num(price), "chg": _num(change)}
    if not levels:
        return out
    d = daily.dropna(subset=OHLC)
    before = d[[t.date() < day for t in d.index]]
    if not before.empty:
        out["pdh"], out["pdl"] = _num(before["High"].iloc[-1]), _num(before["Low"].iloc[-1])
    out["pivot"], out["cpr_top"], out["cpr_bot"] = map(_num, cpr(d, day))
    if d15 is not None and not d15.empty:
        today = d15[[t.date() == day for t in d15.index]]
        if not today.empty:
            high, low = ind.opening_range(today)
            out["orb_high"], out["orb_low"] = _num(high), _num(low)
    close = d["Close"]
    if len(close) >= 30:
        out["trend"] = "UP" if ind.ema(close, 9).iloc[-1] > ind.ema(close, 21).iloc[-1] else "DOWN"
        out["rsi"] = _num(ind.rsi(close, 14).iloc[-1])
    return out


# ---- How past signals turned out ----------------------------------------
HORIZONS = (1, 5)
# (name, side) in the order shown on the page
TRACKED = [("Bullish engulfing", "BULL"), ("Hammer", "BULL"), ("20-day breakout", "BULL"),
           ("Fresh MACD bullish", "BULL"), ("Pullback in uptrend", "BULL"),
           ("Bearish engulfing", "BEAR"), ("Shooting star", "BEAR"),
           ("20-day breakdown", "BEAR"), ("Fresh MACD bearish", "BEAR")]


def signal_history(d: pd.DataFrame) -> pd.DataFrame:
    """True where each tracked signal was on at that day's close.

    Same rules as daily_signals, computed for every day at once. Each row uses
    only that day and earlier ones.
    """
    o, h, l, c = (d[k] for k in OHLC)
    po, pc = o.shift(1), c.shift(1)
    rng, body = h - l, (c - o).abs()
    live = rng > 0
    bull_eng = live & (pc < po) & (c > o) & (o <= pc) & (c >= po) & (body > (pc - po).abs())
    bear_eng = live & (pc > po) & (c < o) & (o >= pc) & (c <= po) & (body > (pc - po).abs())
    upper = h - np.maximum(o, c)
    lower = np.minimum(o, c) - l
    move = c.shift(1) - c.shift(6)
    other = live & ~bull_eng & ~bear_eng & (body > 0.1 * rng)
    hammer = other & (lower >= 2 * body) & (upper <= 0.25 * rng) & (move < 0)
    star = other & ~hammer & (upper >= 2 * body) & (lower <= 0.25 * rng) & (move > 0)

    brk_up = c > h.shift(1).rolling(20).max()
    brk_down = c < l.shift(1).rolling(20).min()

    line = ind.ema(c, 12) - ind.ema(c, 26)
    diff = line - ind.ema(line, 9)
    above = (diff > 0).astype(float).where(diff.notna())
    crossed = pd.Series(False, index=d.index)
    for k in range(1, 5):
        before = above.shift(k)
        crossed |= before.notna() & (before != above)

    m20, m50, m200 = (c.rolling(n).mean() for n in (20, 50, 200))
    came_down = h.rolling(20).max() >= c * 1.03
    near = ((c / m20 - 1).abs() <= 0.015) | ((c / m50 - 1).abs() <= 0.015)
    pullback = (c > m200) & (m50 > m200) & came_down & near

    values = [bull_eng, hammer, brk_up, crossed & (above == 1), pullback,
              bear_eng, star, brk_down, crossed & (above == 0)]
    return pd.DataFrame({name: v for (name, _), v in zip(TRACKED, values)})


def history_stats(frames: list, before=None) -> dict | None:
    """Across all stocks: how often the close moved the signal's way later.

    `base` is the share of all stocks that moved that way over the same days,
    so a rising or falling market does not flatter a signal. Only sessions
    before `before` are used. Nothing is saved between runs.
    """
    flags, moves = [], {n: [] for n in HORIZONS}
    for raw in frames:
        d = raw.dropna(subset=OHLC)
        if before is not None:
            d = d[[t.date() < before for t in d.index]]
        if len(d) < 60:
            continue
        d = d.set_axis(pd.Index([t.date() for t in d.index]))
        on = signal_history(d).iloc[40:]   # skip the warm-up sessions
        flags.append(on)
        for n in HORIZONS:
            later = d["Close"].shift(-n)
            moves[n].append((later / d["Close"] - 1).iloc[40:])
    if not flags:
        return None
    on = pd.concat(flags)
    rows = [{"name": name, "side": side} for name, side in TRACKED]
    for n in HORIZONS:
        move = pd.concat(moves[n])
        known = move.notna().to_numpy()
        move, hit_on = move[known], on[known]
        for side, won in (("BULL", move > 0), ("BEAR", move < 0)):
            same_day = won.groupby(level=0).transform("mean").to_numpy()
            win = won.to_numpy()
            for row in rows:
                if row["side"] != side:
                    continue
                mask = hit_on[row["name"]].to_numpy()
                count = int(mask.sum())
                row[f"n{n}"] = count
                row[f"hit{n}"] = _num(100 * win[mask].mean()) if count else None
                row[f"base{n}"] = _num(100 * same_day[mask].mean()) if count else None
    return {"from": str(min(on.index)), "to": str(max(on.index)),
            "stocks": len(flags), "rows": rows}
