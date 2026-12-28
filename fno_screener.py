#!/usr/bin/env python3
"""
fno_screener.py
===============
NSE F&O universe screener for intraday, option buying and swing trading.

    python fno_screener.py                 # normal run
    python fno_screener.py --help          # all options

Design notes worth knowing before you rely on it:

  * yfinance NSE intraday data runs roughly 15 minutes delayed. Run at ~09:50
    to get a clean, complete 09:15-09:45 window. Running at 09:45 will usually
    hand you bars as of 09:30.

  * Only TWO network fetches happen per run: daily bars and 15-min bars.
    75-min bars are RESAMPLED from the 15-min data rather than fetched,
    because 375 minutes does not divide by 60 and Yahoo's hourly series ends
    each session with a malformed 15-minute stub.

  * Slot-volume baselines are cached and refreshed weekly. That is what takes
    a 208-stock run from minutes to seconds.

Not investment advice. Every column is a candidate generator; entry, stop and
position size remain your decision.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import warnings
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

try:
    import yfinance as yf
except ImportError:
    sys.exit("yfinance not installed.  Run:  pip install -r requirements.txt")

import indicators as ind
import scoring
import signals
import universe as uni

IST = "Asia/Kolkata"
CACHE_DIR = "cache"
OUT_DIR = "output"

# Final CSV column order — matches your spec, in your sequence
COLUMNS = [
    "S_NO", "STOCK", "CMP", "DAY_CHG_PCT", "VS_NIFTY_PCT",
    "EMA9_15M", "PCT_DIFF_EMA9_15M",
    "VWAP", "PCT_DIST_VWAP",
    "EMA9_22_CROSS_75M", "BARS_SINCE_CROSS_75M",
    "EMA9_28_CROSS_D", "BARS_SINCE_CROSS_D",
    "ORB", "ORB_HIGH", "ORB_LOW",
    "DRB", "PDH", "PDL",
    "DMA200", "PCT_DIFF_200DMA",
    "DMA50", "PCT_DIFF_50DMA",
    "DMA20", "PCT_DIFF_20DMA",
    "RVOL_SLOT_15M", "RVOL_SLOT_30M", "VDU_FLAG",
    "RSI14", "RSI_REGIME", "RSI_SLOPE_3", "CARDWELL_REVERSAL",
    "WK52_HIGH", "PCT_FROM_52W_HIGH", "WK52_LOW", "PCT_FROM_52W_LOW",
    "ATR_PCT", "AVG_TURNOVER_CR", "GAP_PCT",
    "CONFLUENCE", "CHECKS_ALIGNED", "VIEW", "QUALITY_NOTE",
    "CONFLUENCE_DETAIL",
    "PATTERN", "INSIDE_DAY", "NR7", "BRK20", "PULLBACK", "STREAK", "SQUEEZE",
    "MACD_CROSS", "PIVOT", "CPR_TOP", "CPR_BOT",
    "INDUSTRY",
]


# ==========================================================================
# Fetching
# ==========================================================================

def _batch_download(tickers: list[str], period: str, interval: str,
                    chunk: int = 40, retries: int = 2) -> dict[str, pd.DataFrame]:
    """
    Chunked batch download. Yahoo throttles and silently drops symbols on very
    large single requests, so we go in blocks with retries and stitch together.
    """
    out: dict[str, pd.DataFrame] = {}
    blocks = [tickers[i:i + chunk] for i in range(0, len(tickers), chunk)]

    for bi, block in enumerate(blocks, 1):
        print(f"    block {bi}/{len(blocks)} ({len(block)} symbols) ...",
              end=" ", flush=True)
        df = None
        for attempt in range(retries + 1):
            try:
                df = yf.download(
                    tickers=block, period=period, interval=interval,
                    group_by="ticker", auto_adjust=False, actions=False,
                    progress=False, threads=True, timeout=30,
                )
                break
            except Exception as e:
                if attempt == retries:
                    print(f"failed ({type(e).__name__})")
                    df = None
                else:
                    time.sleep(2 + attempt * 2)

        if df is None or df.empty:
            print("empty")
            continue

        got = 0
        for t in block:
            try:
                sub = df[t] if isinstance(df.columns, pd.MultiIndex) else df
                sub = sub[["Open", "High", "Low", "Close", "Volume"]].dropna(how="all")
                if sub.empty:
                    continue
                if isinstance(sub.index, pd.DatetimeIndex) and sub.index.tz is not None:
                    sub.index = sub.index.tz_convert(IST)
                out[t] = sub.sort_index()
                got += 1
            except Exception:
                continue
        print(f"ok ({got})")
        time.sleep(0.6)

    return out


def _cache_path(name: str) -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, name)


def _cache_age_days(path: str) -> float:
    if not os.path.exists(path):
        return 1e9
    return (time.time() - os.path.getmtime(path)) / 86400


def load_slot_baselines(tickers: list[str], refresh: bool,
                        max_age_days: float = 7.0) -> pd.DataFrame:
    """
    Per-stock average volume in the first 15 and first 30 minutes, measured
    over the last 20 completed sessions.

    Cached weekly. Rebuilding requires 60 days of 15-min data for the whole
    universe, which is the slow part of the job — doing it on every run would
    make a 09:50 screen useless.
    """
    # CSV rather than Parquet: this table is ~208 rows x 2 cols, so the format
    # buys nothing, and avoiding pyarrow keeps the Windows install to two
    # packages instead of three.
    path = _cache_path("slot_baselines.csv")
    if not refresh and _cache_age_days(path) <= max_age_days:
        try:
            df = pd.read_csv(path, index_col=0)
            missing = set(tickers) - set(df.index)
            if len(missing) <= len(tickers) * 0.05:
                print(f"  [cache] slot baselines loaded ({len(df)} symbols, "
                      f"age {_cache_age_days(path):.1f}d)")
                return df
            print(f"  [cache] {len(missing)} symbols missing — rebuilding")
        except Exception:
            pass

    print("  [cache] rebuilding slot volume baselines (60d of 15m data)")
    print("          one-off cost, refreshed weekly after this")
    data = _batch_download(tickers, period="60d", interval="15m")

    rows = {}
    for t, d in data.items():
        rows[t] = {
            "base_15m": ind.slot_volume_baseline(d, n_bars=1, sessions=20),
            "base_30m": ind.slot_volume_baseline(d, n_bars=2, sessions=20),
        }
    df = pd.DataFrame.from_dict(rows, orient="index")
    if not df.empty:
        df.index.name = "ticker"
        df.to_csv(path)
        print(f"  [cache] baselines written for {len(df)} symbols")
    return df


def fill_missing_close(daily_data: dict, d15_data: dict) -> None:
    """
    Yahoo sometimes sends a daily bar with no closing price, usually the latest
    session for some hours after the market shuts. Take the close from that
    day's 15-min bars; drop the bar if there are none. A blank close would
    otherwise blank the price and every moving average.
    """
    for t, daily in daily_data.items():
        blank = daily["Close"].isna()
        if not blank.any():
            continue
        daily = daily.copy()
        d15 = d15_data.get(t)
        if d15 is not None and not d15.empty:
            for stamp in daily.index[blank]:
                bars = d15[[x.date() == stamp.date() for x in d15.index]].dropna(subset=["Close"])
                if bars.empty:
                    continue
                daily.loc[stamp, ["Open", "High", "Low", "Close", "Volume"]] = [
                    bars["Open"].iloc[0], bars["High"].max(), bars["Low"].min(),
                    bars["Close"].iloc[-1], bars["Volume"].sum()]
        daily_data[t] = daily.dropna(subset=["Close"])


def day_change(daily: pd.DataFrame, d15: pd.DataFrame | None):
    """(session date, latest price, % change from the previous session close)."""
    if daily is None or daily.empty:
        return None, np.nan, np.nan
    close = daily["Close"].dropna()
    if close.empty:
        return None, np.nan, np.nan
    day, last = close.index[-1].date(), float(close.iloc[-1])
    if d15 is not None and not d15.empty:
        c15 = d15["Close"].dropna()
        if not c15.empty and c15.index[-1].date() >= day:
            day, last = c15.index[-1].date(), float(c15.iloc[-1])
    before = close[[t.date() < day for t in close.index]]
    prev = float(before.iloc[-1]) if not before.empty else np.nan
    return day, last, ind.pct_diff(last, prev)


# ==========================================================================
# Per-symbol metric build
# ==========================================================================

def build_row(sym: str, daily: pd.DataFrame, d15: pd.DataFrame,
              base15: float, base30: float,
              intraday_ok: bool) -> dict | None:
    """Compute every column for one symbol. Returns None if unusable."""
    if daily is None or len(daily) < 60:
        return None

    r: dict = {"STOCK": sym}

    # ---- Daily layer ----------------------------------------------------
    close_d = daily["Close"]
    ltp_daily = float(close_d.iloc[-1])

    dma20 = ind.sma(close_d, 20)
    dma50 = ind.sma(close_d, 50)
    dma200 = ind.sma(close_d, 200)

    atr_s = ind.atr(daily, 14)
    atr_v = float(atr_s.iloc[-1]) if not atr_s.dropna().empty else np.nan

    rsi_s = ind.rsi(close_d, 14)

    hi52, lo52 = ind.week52(daily, 250)

    # EMA9 / EMA28 crossover on the DAILY timeframe. Same helper as the 75m
    # cross, so the state labels and bar counting match that column exactly.
    # Works in daily-only mode too, since it needs no intraday data.
    xd_state, xd_bars = ind.ema_cross_state(close_d, 9, 28)

    # Gap: today's open vs yesterday's close. Tells you whether to trust ORB
    # and the 15m EMA at all today.
    gap = np.nan
    if len(daily) >= 2:
        gap = ind.pct_diff(float(daily["Open"].iloc[-1]),
                           float(close_d.iloc[-2]))

    # Previous day's range for DRB. If today's session is present in the daily
    # series, "previous" is the second-to-last row.
    if len(daily) >= 2:
        pdh, pdl = float(daily["High"].iloc[-2]), float(daily["Low"].iloc[-2])
    else:
        pdh = pdl = np.nan

    # ---- Intraday layer -------------------------------------------------
    cmp_ = ltp_daily
    ema9_15 = vwap = np.nan
    orb_h = orb_l = np.nan
    x75_state, x75_bars = "NA", -1
    rv15 = rv30 = np.nan

    if intraday_ok and d15 is not None and not d15.empty:
        # EMA9 on 15m, computed CONTINUOUSLY across sessions. Continuous is
        # right for trend, but it carries overnight gaps into the average —
        # which is exactly why GAP_PCT sits next to it in the output.
        e9 = ind.ema(d15["Close"], 9)
        if not e9.dropna().empty:
            ema9_15 = float(e9.iloc[-1])

        # Today's session slice
        dates = pd.Series(d15.index.date, index=d15.index)
        today = dates.iloc[-1]
        t15 = d15[dates == today]

        if not t15.empty:
            cmp_ = float(t15["Close"].iloc[-1])
            vwap = ind.session_vwap(t15)
            orb_h, orb_l = ind.opening_range(t15)
            rv15 = ind.slot_rvol(t15, base15, 1)
            rv30 = ind.slot_rvol(t15, base30, 2)

        d75 = ind.resample_to_75m(d15)
        if not d75.empty:
            x75_state, x75_bars = ind.ema_cross_state(d75["Close"], 9, 22)

    # ---- Assemble -------------------------------------------------------
    r.update({
        "CMP": round(cmp_, 2),
        "DAY_CHG_PCT": day_change(daily, d15 if intraday_ok else None)[2],
        "_DAY": day_change(daily, d15 if intraday_ok else None)[0],
        "EMA9_15M": round(ema9_15, 2) if not pd.isna(ema9_15) else np.nan,
        "PCT_DIFF_EMA9_15M": ind.pct_diff(cmp_, ema9_15),
        "VWAP": round(vwap, 2) if not pd.isna(vwap) else np.nan,
        "PCT_DIST_VWAP": ind.pct_diff(cmp_, vwap),
        "EMA9_22_CROSS_75M": x75_state,
        "BARS_SINCE_CROSS_75M": x75_bars,
        "EMA9_28_CROSS_D": xd_state,
        "BARS_SINCE_CROSS_D": xd_bars,
        "ORB": ind.range_status(cmp_, orb_h, orb_l),
        "ORB_HIGH": round(orb_h, 2) if not pd.isna(orb_h) else np.nan,
        "ORB_LOW": round(orb_l, 2) if not pd.isna(orb_l) else np.nan,
        "DRB": ind.range_status(cmp_, pdh, pdl),
        "PDH": round(pdh, 2) if not pd.isna(pdh) else np.nan,
        "PDL": round(pdl, 2) if not pd.isna(pdl) else np.nan,
        "DMA200": round(float(dma200.iloc[-1]), 2) if not pd.isna(dma200.iloc[-1]) else np.nan,
        "PCT_DIFF_200DMA": ind.pct_diff(cmp_, dma200.iloc[-1]),
        "DMA50": round(float(dma50.iloc[-1]), 2) if not pd.isna(dma50.iloc[-1]) else np.nan,
        "PCT_DIFF_50DMA": ind.pct_diff(cmp_, dma50.iloc[-1]),
        "DMA20": round(float(dma20.iloc[-1]), 2) if not pd.isna(dma20.iloc[-1]) else np.nan,
        "PCT_DIFF_20DMA": ind.pct_diff(cmp_, dma20.iloc[-1]),
        "RVOL_SLOT_15M": rv15,
        "RVOL_SLOT_30M": rv30,
        "VDU_FLAG": ind.vdu_flag(daily),
        "RSI14": round(float(rsi_s.iloc[-1]), 1) if not rsi_s.dropna().empty else np.nan,
        "RSI_REGIME": ind.rsi_regime(rsi_s, 30),
        "RSI_SLOPE_3": ind.rsi_slope(rsi_s, 3),
        "CARDWELL_REVERSAL": ind.cardwell_reversal(close_d, rsi_s),
        "WK52_HIGH": round(hi52, 2) if not pd.isna(hi52) else np.nan,
        "PCT_FROM_52W_HIGH": ind.pct_diff(cmp_, hi52),
        "WK52_LOW": round(lo52, 2) if not pd.isna(lo52) else np.nan,
        "PCT_FROM_52W_LOW": ind.pct_diff(cmp_, lo52),
        "ATR_PCT": round(atr_v / cmp_ * 100, 2) if (not pd.isna(atr_v) and cmp_) else np.nan,
        "AVG_TURNOVER_CR": ind.avg_turnover_cr(daily),
        "GAP_PCT": gap,
    })

    r.update(signals.daily_signals(daily, cmp_, r["_DAY"]))

    net, avail, detail = scoring.confluence(r)
    r["CONFLUENCE"] = net
    r["CHECKS_ALIGNED"] = avail
    r["VIEW"] = scoring.view(net, r)
    r["QUALITY_NOTE"] = scoring.quality_note(r)
    r["CONFLUENCE_DETAIL"] = detail
    return r


# ==========================================================================
# Main
# ==========================================================================

def main() -> int:
    p = argparse.ArgumentParser(
        description="NSE F&O screener -> CSV",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples
  python fno_screener.py                        run with defaults
  python fno_screener.py --daily-only           skip intraday (pre-market / weekend)
  python fno_screener.py --refresh-universe     re-pull the F&O list from NSE into fno_symbols.csv
  python fno_screener.py --refresh-cache        rebuild slot volume baselines
  python fno_screener.py --min-turnover 100     drop names under Rs 100 cr/day
  python fno_screener.py --shortlist-only       write only the confluence hits
  python fno_screener.py --symbols-file my.csv  use your own symbol list
""")
    p.add_argument("--daily-only", action="store_true",
                   help="skip intraday columns (pre-market, weekends, holidays)")
    p.add_argument("--refresh-universe", action="store_true",
                   help="re-fetch the F&O symbol list from NSE")
    p.add_argument("--refresh-cache", action="store_true",
                   help="force rebuild of slot volume baselines")
    p.add_argument("--symbols-file", type=str, default=None,
                   help="CSV file with one symbol per line")
    p.add_argument("--nifty500", action="store_true",
                   help="screen the Nifty 500 instead of the F&O list")
    p.add_argument("--min-turnover", type=float, default=0.0,
                   help="drop symbols below this 20d avg turnover (Rs crore)")
    p.add_argument("--min-confluence", type=int, default=5,
                   help="abs(confluence) threshold for the shortlist (default 5)")
    p.add_argument("--shortlist-only", action="store_true",
                   help="write only the shortlist file")
    p.add_argument("--out-dir", type=str, default=OUT_DIR)
    p.add_argument("--limit", type=int, default=0,
                   help="only process the first N symbols (for testing)")
    p.add_argument("--force-intraday", action="store_true",
                   help="attempt intraday columns even on a weekend/pre-market")
    args = p.parse_args()

    t0 = time.time()
    now = datetime.now()

    print("=" * 66)
    print(f"  NSE F&O SCREENER   {now:%d-%b-%Y %H:%M:%S}")
    print("=" * 66)

    # ---- Universe -------------------------------------------------------
    industry = {}
    if args.nifty500:
        listed, src = uni.load_nifty500()
        symbols = list(listed)
        industry = {s: v[1] for s, v in listed.items()}
    else:
        symbols, src = uni.load_universe(args.symbols_file, args.refresh_universe)
    if args.limit:
        symbols = symbols[:args.limit]
    tickers = [uni.to_yahoo(s) for s in symbols]
    print(f"\n[1/5] Universe: {len(symbols)} symbols  ({src})")

    # ---- Mode -----------------------------------------------------------
    intraday_ok = not args.daily_only
    if intraday_ok and not args.force_intraday:
        if now.weekday() >= 5:
            print("      weekend detected -> daily-only mode "
                  "(override with --force-intraday)")
            intraday_ok = False
        elif now.hour < 9:
            print("      pre-market -> daily-only mode "
                  "(override with --force-intraday)")
            intraday_ok = False

    mode = "FULL" if intraday_ok else "DAILY_ONLY"
    print(f"      mode: {mode}")
    if intraday_ok and (now.hour, now.minute) < (9, 50):
        print("      NOTE: yfinance runs ~15 min delayed. Before 09:50 the")
        print("            09:15-09:45 window may be incomplete.")

    # ---- Baselines ------------------------------------------------------
    print("\n[2/5] Slot volume baselines")
    if intraday_ok:
        base = load_slot_baselines(tickers, args.refresh_cache)
    else:
        base = pd.DataFrame(columns=["base_15m", "base_30m"])
        print("      skipped (daily-only mode)")

    # ---- Daily data -----------------------------------------------------
    print("\n[3/5] Daily bars (1y)")
    daily_data = _batch_download(tickers, period="1y", interval="1d")
    print(f"      retrieved {len(daily_data)}/{len(tickers)}")

    # ---- Intraday data --------------------------------------------------
    d15_data: dict[str, pd.DataFrame] = {}
    if intraday_ok:
        print("\n[4/5] 15-min bars (30d)")
        d15_data = _batch_download(tickers, period="30d", interval="15m")
        print(f"      retrieved {len(d15_data)}/{len(tickers)}")
    else:
        print("\n[4/5] Intraday fetch skipped")

    # ---- Indices (relative strength and the index strip) ----------------
    indices = [("^NSEI", "Nifty 50", True), ("^NSEBANK", "Bank Nifty", True),
               ("^INDIAVIX", "India VIX", False)]
    codes = [c for c, _, _ in indices]
    i_daily = _batch_download(codes, period="6mo", interval="1d")
    i_15 = _batch_download(codes, period="5d", interval="15m") if intraday_ok else {}
    fill_missing_close(daily_data, d15_data)
    fill_missing_close(i_daily, i_15)
    market, nifty_day, nifty_chg = [], None, np.nan
    for code, name, levels in indices:
        day, price, chg = day_change(i_daily.get(code), i_15.get(code))
        if day is None:
            continue
        if code == "^NSEI":
            nifty_day, nifty_chg = day, chg
        try:
            market.append(signals.index_summary(
                name, i_daily[code], i_15.get(code), day, price, chg, levels))
        except Exception as e:
            print(f"      {name} skipped ({type(e).__name__})")

    # ---- Build ----------------------------------------------------------
    print("\n[5/5] Computing metrics")
    rows, failed = [], []
    for sym, tk in zip(symbols, tickers):
        try:
            b15 = float(base.loc[tk, "base_15m"]) if tk in base.index else np.nan
            b30 = float(base.loc[tk, "base_30m"]) if tk in base.index else np.nan
            row = build_row(sym, daily_data.get(tk), d15_data.get(tk),
                            b15, b30, intraday_ok)
            if row:
                if sym in industry:
                    row["INDUSTRY"] = industry[sym]
                rows.append(row)
            else:
                failed.append(sym)
        except Exception as e:
            failed.append(f"{sym}({type(e).__name__})")

    if not rows:
        print("\nNo usable rows. Check your internet connection and symbol list.")
        return 1

    df = pd.DataFrame(rows)
    # Stock's day change minus Nifty's, only when both are for the same session
    df["VS_NIFTY_PCT"] = (df["DAY_CHG_PCT"] - nifty_chg).where(df["_DAY"] == nifty_day).round(2)

    if args.min_turnover > 0:
        before = len(df)
        df = df[df["AVG_TURNOVER_CR"].fillna(0) >= args.min_turnover]
        print(f"      turnover filter: {before} -> {len(df)}")

    # Rank by conviction, then by participation
    df = df.sort_values(
        ["CONFLUENCE", "RVOL_SLOT_30M"],
        ascending=[False, False], na_position="last"
    ).reset_index(drop=True)
    df.insert(0, "S_NO", range(1, len(df) + 1))
    df = df.reindex(columns=[c for c in COLUMNS if c in df.columns])

    # ---- Write ----------------------------------------------------------
    os.makedirs(args.out_dir, exist_ok=True)
    stamp = now.strftime("%Y%m%d_%H%M")
    main_path = os.path.join(args.out_dir, f"screener_{stamp}_{mode}.csv")
    short_path = os.path.join(args.out_dir, f"shortlist_{stamp}_{mode}.csv")

    if not args.shortlist_only:
        df.to_csv(main_path, index=False)
    with open(os.path.join(args.out_dir, "market.json"), "w", encoding="utf-8") as fh:
        json.dump(market, fh)
    # How past daily signals turned out, recomputed each run from the 1y bars
    try:
        stats = signals.history_stats(list(daily_data.values()), before=nifty_day)
    except Exception as e:
        stats = None
        print(f"      success rates skipped ({type(e).__name__})")
    with open(os.path.join(args.out_dir, "stats.json"), "w", encoding="utf-8") as fh:
        json.dump(stats, fh)

    short = df[df["CONFLUENCE"].abs() >= args.min_confluence].copy()
    short.to_csv(short_path, index=False)

    # ---- Summary --------------------------------------------------------
    el = time.time() - t0
    print("\n" + "=" * 66)
    print(f"  DONE in {el:.0f}s   |   {len(df)} symbols processed")
    if failed:
        skip_path = os.path.join(args.out_dir, f"skipped_{stamp}_{mode}.txt")
        with open(skip_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(failed))
        print(f"  skipped {len(failed)} (no usable Yahoo data): {', '.join(failed)}")
        print(f"  list saved -> {skip_path}")
        print("  Newly listed or renamed stocks often show up here. Re-run once;")
        print("  if the same names persist, check their Yahoo ticker (SYMBOL.NS).")
    print("-" * 66)
    if not args.shortlist_only:
        print(f"  full     -> {main_path}")
    print(f"  shortlist-> {short_path}   ({len(short)} rows)")

    bull = (df["VIEW"] == "BULLISH").sum()
    bear = (df["VIEW"] == "BEARISH").sum()
    print("-" * 66)
    print(f"  VIEW: {bull} bullish | {bear} bearish | "
          f"{len(df) - bull - bear} neutral")

    if intraday_ok and "RVOL_SLOT_30M" in df.columns:
        hot = df[(df["RVOL_SLOT_30M"] >= 3.0) & (df["VDU_FLAG"] == 1)]
        if not hot.empty:
            print(f"\n  VDU + RVOL>3 (coiled and releasing): "
                  f"{', '.join(hot['STOCK'].head(10))}")

    print("=" * 66)
    print("  Candidate generator only. Not investment advice.")
    return 0


if __name__ == "__main__":
    sys.exit(main())