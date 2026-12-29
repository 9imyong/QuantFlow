import json
import os
from http.client import HTTPSConnection
from statistics import linear_regression
from time import monotonic
from urllib.parse import urlsplit, urlunsplit

_sent = {}


def notify(kind):
    url = os.getenv("ALERT_WEBHOOK", "")
    if not url or monotonic() - _sent.get(kind, -3600) < 1800:
        return
    target = urlsplit(url)
    if target.scheme != "https" or not target.hostname:
        return
    conn = HTTPSConnection(target.hostname, target.port, timeout=4)
    try:
        conn.request(
            "POST",
            urlunsplit(("", "", target.path or "/", target.query, "")),
            json.dumps({"text": "QuantFlow · " + kind}),
            {"Content-Type": "application/json"},
        )
        if 200 <= conn.getresponse().status < 300:
            _sent[kind] = monotonic()
    finally:
        conn.close()


def observe(portfolio, day):
    positions = portfolio["positions"].values()
    if not positions or any(not p.get("at") for p in positions):
        return
    history = portfolio.setdefault("observations", {})
    history[day] = sum(p["gain"] for p in positions) * portfolio["weight"]
    dates = sorted(history)
    for d in dates[:-90]:
        del history[d]
    y = [history[d] for d in dates[-20:]]
    if len(y) < 20:
        return
    fit = linear_regression(range(20), y)
    portfolio["analysis"] = {
        "slope": round(fit.slope, 4),
        "declining": fit.slope < 0 and y[-1] < max(y) - 3,
    }
