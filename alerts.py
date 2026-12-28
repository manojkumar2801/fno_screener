"""Phone notifications: price alerts and the 4 PM journal reminder.

Runs after publish.py has uploaded the screener results. The repository is
public and so are its logs, so only counts are ever printed.
"""
import base64
import json
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

BASE = "https://pzdgakmefqhglggofzrj.supabase.co/rest/v1/"
CONTACT = "https://github.com"   # the signing standard needs a contact address
IST = timezone(timedelta(hours=5, minutes=30))
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com",
              ".push.apple.com", ".notify.windows.com")


class Database:
    def __init__(self, key):
        self.key = key

    def call(self, method, path, body=None, prefer="return=minimal"):
        req = urllib.request.Request(
            BASE + path, method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"apikey": self.key, "Content-Type": "application/json", "Prefer": prefer})
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read()
        return json.loads(text) if text else []


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def sender_key(db):
    """The private key that signs notifications; made once, on the first run."""
    have = db.call("GET", "push_private?id=eq.1&select=private_key")
    public = db.call("GET", "push_public?id=eq.1&select=public_key")
    if have and public:
        return have[0]["private_key"]
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    private = _b64(key.private_numbers().private_value.to_bytes(32, "big"))
    point = key.public_key().public_bytes(serialization.Encoding.X962,
                                          serialization.PublicFormat.UncompressedPoint)
    upsert = "resolution=merge-duplicates,return=minimal"
    db.call("POST", "push_private?on_conflict=id", {"id": 1, "private_key": private}, upsert)
    db.call("POST", "push_public?on_conflict=id", {"id": 1, "public_key": _b64(point)}, upsert)
    print("Notification keys created")
    return private


def allowed(endpoint):
    url = urllib.parse.urlsplit(endpoint)
    host = url.hostname or ""
    return url.scheme == "https" and any(
        host.endswith(h) if h.startswith(".") else host == h for h in PUSH_HOSTS)


def one(value):
    return urllib.parse.quote(str(value), safe="")


def send(db, key, sub, title, body, page="/", ttl=3600):
    """True if the push service accepted it. Drops subscriptions that expired."""
    from pywebpush import WebPushException, webpush
    if not allowed(sub["endpoint"]):
        return False
    try:
        webpush({"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
                json.dumps({"title": title, "body": body, "page": page}),
                vapid_private_key=key, vapid_claims={"sub": CONTACT}, ttl=ttl, timeout=20)
        return True
    except WebPushException as e:
        status = getattr(e.response, "status_code", None)
        if status in (404, 410):
            db.call("DELETE", "push_subscriptions?endpoint=eq." + one(sub["endpoint"]))
        print(f"  one notification failed (HTTP {status})")
    except Exception as e:
        print(f"  one notification failed ({type(e).__name__})")
    return False


def rupees(x):
    return "₹" + f"{x:,.2f}".rstrip("0").rstrip(".")


def reached(alert, price):
    """Which sides of a price alert the price has reached."""
    sides = []
    if alert.get("above") is not None and price >= float(alert["above"]):
        sides.append("above")
    if alert.get("below") is not None and price <= float(alert["below"]):
        sides.append("below")
    return sides


def price_alerts(db, key, subs, prices):
    by_user = {}
    for alert in db.call("GET", "price_alerts?select=*"):
        price = prices.get(alert["symbol"])
        sides = reached(alert, price) if price else []
        if sides and alert["user_id"] in subs:
            by_user.setdefault(alert["user_id"], []).append((alert, price, sides))
    sent = 0
    for user, hits in by_user.items():
        lines = [f"{a['symbol']} {'rose' if s == 'above' else 'fell'} to {rupees(float(a[s]))} (now {rupees(p)})"
                 for a, p, sides in hits for s in sides]
        ok = [send(db, key, sub, "Price alert", "\n".join(lines) + "\nPrices are about 15 min delayed.")
              for sub in subs[user]]
        if not any(ok):
            continue   # keep the alert and try again on the next run
        sent += len(lines)
        # each alert fires once
        for alert, _, sides in hits:
            row = f"price_alerts?user_id=eq.{alert['user_id']}&symbol=eq.{one(alert['symbol'])}"
            left = [s for s in ("above", "below") if alert.get(s) is not None and s not in sides]
            if left:
                db.call("PATCH", row, {s: None for s in sides})
            else:
                db.call("DELETE", row)
    return sent


def reminders(db, key, subs, now):
    """From 4 PM on a trading day, to anyone with no journal entry for today."""
    today = now.date().isoformat()
    if now.weekday() > 4 or not 16 <= now.hour < 20:
        return 0
    if db.call("GET", f"nse_holidays?day=eq.{today}&select=day"):
        return 0
    done = {r["user_id"] for r in db.call("GET", f"journal?trade_date=eq.{today}&select=user_id")}
    sent = 0
    for user, devices in subs.items():
        if user in done:
            continue
        for sub in devices:
            if sub.get("reminded") == today:
                continue
            if send(db, key, sub, "Add today’s earnings", "Market closed. Note today’s profit or loss in your journal.",
                    "/?open=journal", ttl=4 * 3600):
                db.call("PATCH", "push_subscriptions?endpoint=eq." + one(sub["endpoint"]), {"reminded": today})
                sent += 1
    return sent


def loss_message(limits, entries, today):
    """Warning text for the morning after a loss limit was reached, or None.

    entries: {date: profit or loss after charges} for one person, before today.
    """
    monday = today - timedelta(days=today.weekday())
    daily, weekly = limits.get("daily"), limits.get("weekly")
    recent = [d for d in entries if 0 < (today - d).days <= 4]
    if daily and recent:
        last = max(recent)
        if -entries[last] >= float(daily):
            return (f"On {last.day} {last:%b} you lost {rupees(-entries[last])}, "
                    f"over your daily limit of {rupees(float(daily))}. Go slow today.")
    if weekly:
        week = -sum(v for d, v in entries.items() if monday <= d < today)
        if week >= float(weekly):
            return (f"You are down {rupees(week)} this week, over your weekly limit of "
                    f"{rupees(float(weekly))}. Consider not trading today.")
    return None


def loss_warnings(db, key, subs, now):
    """Once, in the morning of a trading day."""
    today = now.date()
    if now.weekday() > 4 or not 9 <= now.hour < 11:
        return 0
    if db.call("GET", f"nse_holidays?day=eq.{today}&select=day"):
        return 0
    since = today - timedelta(days=7)
    sent = 0
    for limits in db.call("GET", "journal_limits?select=*"):
        user = limits["user_id"]
        if user not in subs:
            continue
        rows = db.call("GET", f"journal?user_id=eq.{user}&trade_date=gte.{since}&trade_date=lt.{today}"
                              "&select=trade_date,pnl,charges")
        entries = {date.fromisoformat(r["trade_date"]): float(r["pnl"]) - float(r["charges"]) for r in rows}
        text = loss_message(limits, entries, today)
        if not text:
            continue
        for sub in subs[user]:
            if sub.get("warned") != today.isoformat() and send(db, key, sub, "Loss limit reached", text,
                                                               "/?open=journal", ttl=4 * 3600):
                db.call("PATCH", "push_subscriptions?endpoint=eq." + one(sub["endpoint"]),
                        {"warned": today.isoformat()})
                sent += 1
    return sent


def intraday_prices(columns, rows, mode, market_day, now):
    """Latest price per stock, only when the run holds today's live data."""
    if mode != "FULL" or market_day != now.date().isoformat():
        return {}
    name, cmp_ = columns.index("STOCK"), columns.index("CMP")
    prices = {}
    for r in rows:
        try:
            prices[r[name]] = float(r[cmp_])
        except ValueError:
            pass
    return prices


def approved_subscriptions(db):
    members = db.call("GET", "members?or=(approved.is.true,is_admin.is.true)&select=user_id")
    approved = {m["user_id"] for m in members}
    subs = {}
    for sub in db.call("GET", "push_subscriptions?select=*"):
        if sub["user_id"] in approved:
            subs.setdefault(sub["user_id"], []).append(sub)
    return subs


def price_only(secret, columns, rows, mode, market_day, now=None, db=None):
    """Price alerts for stocks outside the F&O list (the Nifty 500 run)."""
    db = db or Database(secret)
    now = now or datetime.now(IST)
    prices = intraday_prices(columns, rows, mode, market_day, now)
    sent = price_alerts(db, sender_key(db), approved_subscriptions(db), prices) if prices else 0
    print(f"Notifications: {sent} price")


def run(secret, columns, rows, mode, market_day, now=None, db=None):
    db = db or Database(secret)
    now = now or datetime.now(IST)
    key = sender_key(db)
    subs = approved_subscriptions(db)

    # a first message to each new phone, so it is clear that alerts work
    welcomed = 0
    for devices in subs.values():
        for sub in devices:
            if not sub.get("welcomed") and send(db, key, sub, "Notifications are on",
                                                "You will get price alerts and the 4 PM journal reminder."):
                db.call("PATCH", "push_subscriptions?endpoint=eq." + one(sub["endpoint"]), {"welcomed": True})
                welcomed += 1

    prices = intraday_prices(columns, rows, mode, market_day, now)
    alerted = price_alerts(db, key, subs, prices) if prices else 0
    reminded = reminders(db, key, subs, now)
    warned = loss_warnings(db, key, subs, now)
    print(f"Notifications: {welcomed} welcome, {alerted} price, {reminded} reminder, {warned} limit")
