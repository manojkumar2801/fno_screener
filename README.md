# NSE F&O Screener

Needs Python 3.10 or newer and an internet connection.

## Easiest (Windows)
Unzip, then double-click `run.bat`. Refresh the browser if it opens before the server is up.

## VS Code
1. File > Open Folder > `fno_screener` (install the Python extension)
2. Terminal: `python -m venv .venv`, `.venv\Scripts\activate`, `pip install -r requirements.txt`
3. Select the `.venv` interpreter, press F5, open http://localhost:3001

## Visual Studio (Python development workload)
1. Double-click `fno_screener.sln`
2. In Solution Explorer: right-click Python Environments > Add Environment >
   Virtual environment, using `requirements.txt`
3. Press F5, then open http://localhost:3001

## First run
Set Limit = 10 to test quickly. Then set it back to 0.

## Symbol list
Tick "Refresh symbol list" to pull from NSE. If NSE blocks it, save your MWPL CSV
export in this folder as `fno_symbols.csv`. `starter_symbols.csv` is only a
partial fallback.

## Note
`indicators.py`, `scoring.py` and `universe.py` were written to fit
`fno_screener.py`. If you have your original versions, replace these files.

- FRESH_BULL / FRESH_BEAR: EMA cross within the last 3 bars
- VDU_FLAG: previous 5 sessions averaged under 60% of the 50 before them
- CHECKS_ALIGNED: number of checks that had data (out of 10)
- VIEW: BULLISH at +5 or more, BEARISH at -5 or less
- QUALITY_NOTE: LOW_LIQUIDITY under Rs 100 cr, BIG_GAP / EXTENDED_FROM_VWAP at 2%
