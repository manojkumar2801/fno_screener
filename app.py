"""Local web page for the screener:  python app.py  ->  http://localhost:3001"""
from __future__ import annotations

import csv
import glob
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
PORT = 3001
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}

state = {"running": False, "log": "", "code": None}
lock = threading.Lock()


def run_screener(opts: dict):
    cmd = [sys.executable, "-u", "fno_screener.py"]
    if opts.get("daily_only"):
        cmd.append("--daily-only")
    if opts.get("refresh_universe"):
        cmd.append("--refresh-universe")
    if int(opts.get("limit") or 0) > 0:
        cmd += ["--limit", str(int(opts["limit"]))]
    if float(opts.get("min_turnover") or 0) > 0:
        cmd += ["--min-turnover", str(float(opts["min_turnover"]))]
    try:
        p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace",
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        for ch in iter(lambda: p.stdout.read(1), ""):
            state["log"] += ch
        state["code"] = p.wait()
    except Exception as e:
        state["log"] += f"\n{type(e).__name__}: {e}"
        state["code"] = 1
    finally:
        state["running"] = False


def latest_csv() -> str | None:
    files = glob.glob(os.path.join(OUT, "screener_*.csv"))
    return max(files, key=os.path.getmtime) if files else None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body: bytes, ctype: str, code: int = 200, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, obj, code: int = 200):
        self.send(json.dumps(obj).encode(), "application/json", code)

    def do_GET(self):
        if self.headers.get("Host") not in HOSTS:
            return self.send_json({"error": "forbidden"}, 403)
        path = self.path.split("?")[0]
        if path == "/":
            with open(os.path.join(HERE, "index.html"), "rb") as fh:
                return self.send(fh.read(), "text/html; charset=utf-8")
        if path == "/api/status":
            return self.send_json(state)
        f = latest_csv()
        if path == "/api/results":
            if not f:
                return self.send_json({"file": None, "columns": [], "rows": []})
            with open(f, encoding="utf-8", newline="") as fh:
                data = list(csv.reader(fh))
            return self.send_json({"file": os.path.basename(f),
                                   "columns": data[0], "rows": data[1:]})
        if path == "/download" and f:
            with open(f, "rb") as fh:
                return self.send(fh.read(), "text/csv", extra={
                    "Content-Disposition": f'attachment; filename="{os.path.basename(f)}"'})
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        # The custom header stops other websites from triggering a run.
        if (self.headers.get("Host") not in HOSTS
                or self.headers.get("X-Screener") != "1" or self.path != "/api/run"):
            return self.send_json({"error": "forbidden"}, 403)
        n = int(self.headers.get("Content-Length") or 0)
        opts = json.loads(self.rfile.read(n) or b"{}")
        with lock:
            if state["running"]:
                return self.send_json({"error": "already running"}, 409)
            state.update(running=True, log="", code=None)
        threading.Thread(target=run_screener, args=(opts,), daemon=True).start()
        self.send_json({"ok": True})


if __name__ == "__main__":
    print(f"Screener UI -> http://localhost:{PORT}   (Ctrl+C to stop)")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
