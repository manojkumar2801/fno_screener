"""F&O symbol list: fno_symbols.csv, refreshed from NSE when asked."""
from __future__ import annotations

import csv
import io
import os
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILE = os.path.join(HERE, "fno_symbols.csv")
NSE_URL = "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv"
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}


def to_yahoo(symbol: str) -> str:
    return f"{symbol}.NS"


def parse_symbols(text: str) -> list[str]:
    """
    Reads a one-symbol-per-line file, or any CSV with a column whose header
    contains 'symbol' (works for NSE's MWPL and market-lot exports).
    """
    rows = [[c.strip() for c in row] for row in csv.reader(io.StringIO(text))]
    rows = [r for r in rows if any(r)]
    col, start = 0, 0
    for i, row in enumerate(rows[:10]):
        hits = [j for j, c in enumerate(row) if "symbol" in c.lower()]
        if hits:
            col, start = hits[0], i + 1
            break
    out = []
    for row in rows[start:]:
        s = row[col].upper() if col < len(row) else ""
        if s and " " not in s and s != "SYMBOL" and s not in INDICES and s not in out:
            out.append(s)
    return out


def _read(path: str) -> list[str]:
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        return parse_symbols(fh.read())


def _from_nse() -> list[str]:
    req = urllib.request.Request(NSE_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        symbols = parse_symbols(resp.read().decode("utf-8", "replace"))
    if len(symbols) < 100:
        raise ValueError("NSE file looks incomplete")
    return symbols


# Nifty 500: the list is downloaded on every run (it changes twice a year).
NIFTY500_URLS = [
    "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
    "https://niftyindices.com/IndexConstituent/ind_nifty500list.csv",
]
NIFTY500_CACHE = os.path.join(HERE, "cache", "nifty500.csv")
NIFTY500_FILE = os.path.join(HERE, "nifty500.csv")   # optional hand-uploaded copy


def parse_nifty500(text: str) -> dict[str, tuple[str, str]]:
    """{symbol: (company name, industry)} from NSE's index file."""
    out = {}
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        s = (row.get("Symbol") or "").strip().upper()
        if s and not s.startswith("DUMMY"):
            out[s] = ((row.get("Company Name") or "").strip(), (row.get("Industry") or "").strip())
    return out


def load_nifty500():
    """Returns ({symbol: (name, industry)}, source description)."""
    for url in NIFTY500_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                text = resp.read().decode("utf-8", "replace")
            found = parse_nifty500(text)
            if len(found) < 450:
                raise ValueError("list looks incomplete")
            os.makedirs(os.path.dirname(NIFTY500_CACHE), exist_ok=True)
            with open(NIFTY500_CACHE, "w", encoding="utf-8") as fh:
                fh.write(text)
            return found, "NSE Nifty 500 list"
        except Exception as e:
            print(f"  Nifty 500 download failed ({type(e).__name__})")
    for path in (NIFTY500_CACHE, NIFTY500_FILE):
        if os.path.exists(path):
            with open(path, encoding="utf-8-sig", errors="replace") as fh:
                found = parse_nifty500(fh.read())
            if found:
                return found, os.path.basename(path)
    raise SystemExit("No Nifty 500 list. Upload NSE's ind_nifty500list.csv to the repo as nifty500.csv")


def load_universe(symbols_file: str | None = None, refresh: bool = False):
    """Returns (symbols, source description)."""
    if symbols_file:
        return _read(symbols_file), symbols_file
    if refresh or not os.path.exists(DEFAULT_FILE):
        try:
            symbols = _from_nse()
            with open(DEFAULT_FILE, "w", encoding="utf-8") as fh:
                fh.write("SYMBOL\n" + "\n".join(symbols) + "\n")
            return symbols, "NSE (saved to fno_symbols.csv)"
        except Exception as e:
            print(f"  NSE download failed ({type(e).__name__}); using a local list")
    if os.path.exists(DEFAULT_FILE):
        return _read(DEFAULT_FILE), "fno_symbols.csv"
    return _read(os.path.join(HERE, "starter_symbols.csv")), "starter list (partial)"
