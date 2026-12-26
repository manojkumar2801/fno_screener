"""Uploads the newest screener CSV to Supabase."""
import csv
import glob
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

URL = "https://pzdgakmefqhglggofzrj.supabase.co/rest/v1/screener_results?on_conflict=id"
KEY = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
if not KEY:
    sys.exit("SUPABASE_SECRET_KEY is not set")

files = glob.glob("output/screener_*.csv")
if not files:
    sys.exit("No screener output found")
path = max(files, key=os.path.getmtime)
with open(path, encoding="utf-8", newline="") as fh:
    data = list(csv.reader(fh))

# Don't overwrite good results with a throttled, half-empty run
if os.path.exists("fno_symbols.csv"):
    with open("fno_symbols.csv", encoding="utf-8-sig") as fh:
        expected = sum(1 for line in fh if line.strip()) - 1
    if len(data) - 1 < 0.7 * expected:
        sys.exit(f"Only {len(data) - 1} of {expected} stocks; not publishing")

market = None
if os.path.exists("output/market.json"):
    with open("output/market.json", encoding="utf-8") as fh:
        market = json.load(fh)

stats = None
if os.path.exists("output/stats.json"):
    with open("output/stats.json", encoding="utf-8") as fh:
        stats = json.load(fh)

body = {"id": 1, "stats": stats, "market": market, "file": os.path.basename(path), "columns": data[0], "rows": data[1:],
        "updated_at": datetime.now(timezone.utc).isoformat()}
# Headlines are extra: if the feeds fail, the last saved list stays
try:
    import news
    at = data[0].index("STOCK")
    headlines = news.latest([r[at] for r in data[1:]])
    if headlines:
        body["news"] = headlines
except Exception as e:
    print(f"News skipped ({type(e).__name__})")

req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
    "apikey": KEY, "Content-Type": "application/json",
    "Prefer": "resolution=merge-duplicates,return=minimal"})
with urllib.request.urlopen(req, timeout=60) as resp:
    print(f"Published {len(data) - 1} rows (HTTP {resp.status})")

# Phone notifications. A failure here must not fail the run.
try:
    import alerts
    mode = "FULL" if body["file"].endswith("_FULL.csv") else "DAILY_ONLY"
    day = next((m.get("date") for m in market or [] if m.get("name") == "Nifty 50"), None)
    alerts.run(KEY, data[0], data[1:], mode, day)
except Exception as e:
    print(f"Notifications skipped ({type(e).__name__})")
