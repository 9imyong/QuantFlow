"""Single-owner, read-only Toss connection. No broker order methods."""

import json
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.views.decorators.cache import never_cache
from redis import Redis
from rest_framework.decorators import api_view
from rest_framework.response import Response

BASE = "https://openapi.tossinvest.com"
SYMBOL = re.compile(r"[A-Z0-9.-]{1,20}")


def fields(name):
    return dict(
        line.split("=", 1)
        for line in Path("/run/secrets", name).read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )


def owner(user):
    return (
        user.is_authenticated
        and bool(getattr(settings, "TOSS_ENABLED", False))
        and user.username == fields("logininfo")["loginid"].strip()
    )


@lru_cache(maxsize=1)
def token_store():
    return Redis.from_url(
        settings.CHANNEL_LAYERS["default"]["CONFIG"]["hosts"][0],
        decode_responses=True,
        socket_timeout=8,
    )


def token(expired=None):
    store = token_store()
    key = "toss:access"
    with store.lock(key + ":lock", timeout=20, blocking_timeout=10):
        current = store.get(key)
        if current and expired != current:
            return current
        keys = fields("toss")
        body = urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": keys["TOSS_CLIENT_ID"].strip(),
                "client_secret": keys["TOSS_CLIENT_SECRET"].strip(),
            }
        ).encode()
        with urlopen(BASE + "/oauth2/token", body, timeout=6) as response:
            result = json.load(response)
        store.setex(key, max(1, int(result["expires_in"]) - 60), result["access_token"])
        return result["access_token"]


def pace(resource):
    # Share read capacity across web, paper and live workers. Never replay writes.
    if resource == "accounts":
        group, ms = "account", 1050
    elif resource == "candles":
        group, ms = "chart", 55
    else:
        return
    store = token_store()
    key = "toss:read:" + group
    until = monotonic() + 5
    while not store.set(key, "1", px=ms, nx=True):
        if monotonic() >= until:
            raise TimeoutError("조회 빈도 초과")
        sleep(max(0.01, min(ms, store.pttl(key)) / 1000))


def read(resource, account=None, **params):
    if resource not in {
        "accounts",
        "holdings",
        "buying-power",
        "sellable-quantity",
        "exchange-rate",
        "prices",
        "candles",
        "stocks",
        "stocks/all",
        "rankings",
        "market-indicators/KOSPI/candles",
        "market-indicators/KOSDAQ/candles",
        "market-calendar/KR",
        "market-calendar/US",
        "orderbook",
        "trades",
        "transactions",
        "orders",
        "conditional-orders",
    } and not re.fullmatch(r"conditional-orders/[A-Za-z0-9_-]+", resource):
        raise ValueError
    url = BASE + "/api/v1/" + resource
    if params:
        url += "?" + urlencode(params)
    bearer = token()
    for attempt in range(2):
        pace(resource)
        headers = {"Authorization": "Bearer " + bearer}
        if account is not None:
            headers["X-Tossinvest-Account"] = str(account)
        try:
            with urlopen(Request(url, headers=headers), timeout=7) as response:
                return json.load(response)["result"]
        except HTTPError as exc:
            if attempt or exc.code != 401:
                raise
            bearer = token(bearer)


def portfolio(index):
    accounts = read("accounts")
    if not 0 <= index < len(accounts):
        return {"accounts": len(accounts)}
    seq = accounts[index]["accountSeq"]
    holdings = read("holdings", seq)
    cash = {}
    for currency in ("KRW", "USD"):
        try:
            cash[currency] = read("buying-power", seq, currency=currency)[
                "cashBuyingPower"
            ]
        except (OSError, KeyError, ValueError, TypeError):
            cash[currency] = None
    return {
        "accounts": len(accounts),
        "suffix": accounts[index]["accountNo"][-4:],
        "cash": cash,
        "value": holdings["marketValue"]["amount"],
        "profit": holdings["profitLoss"]["amount"],
        "items": [
            {
                "symbol": row["symbol"],
                "name": row["name"],
                "currency": row["currency"],
                "quantity": row["quantity"],
                "price": row["lastPrice"],
                "average": row["averagePurchasePrice"],
                "value": row["marketValue"]["amount"],
                "profit": row["profitLoss"]["amount"],
                "rate": row["profitLoss"]["rate"],
            }
            for row in holdings["items"]
        ],
    }


MARKETS = ("KOSPI", "KOSDAQ", "NASDAQ", "NYSE", "AMEX", "KR_ETC", "US_ETC")
_catalog_lock = Lock()


def instrument(symbol):
    key = "stock:" + symbol
    info = cache.get(key)
    if info is None:
        row = read("stocks", symbols=symbol)[0]
        info = {"symbol": symbol, "name": row["name"], "market": row["market"]}
        cache.set(key, info, 21600)
    return info


_next_listing = 0.0


def search(query):
    global _next_listing
    needle = "".join(query.upper().split())
    if not 1 <= len(needle) <= 40:
        return {"items": [], "missing": []}
    matches = []
    missing = []
    for market in MARKETS:
        key = "listed:" + market
        with _catalog_lock:
            rows = cache.get(key)
            if rows is None:
                # STOCK_ALL allows one request per second across all markets.
                sleep(max(0, _next_listing - monotonic()))
                try:
                    rows = [
                        (r["symbol"], r["name"])
                        for r in read("stocks/all", market=market)
                    ]
                except (OSError, ValueError, TypeError, KeyError):
                    missing.append(market)
                    continue
                finally:
                    _next_listing = monotonic() + 1.05
                cache.set(key, rows, 86400)
        for code, name in rows:
            title = "".join(name.upper().split())
            if needle in code or needle in title:
                rank = (
                    0
                    if needle in (code, title)
                    else 1
                    if code.startswith(needle) or title.startswith(needle)
                    else 2
                )
                matches.append((rank, len(title), code, name, market))
    return {
        "items": [
            {"symbol": c, "name": n, "market": m}
            for _, _, c, n, m in sorted(matches)[:20]
        ],
        "missing": missing,
    }


def history(index, section):
    accounts = read("accounts")
    if not 0 <= index < len(accounts):
        return []
    seq = accounts[index]["accountSeq"]
    if section == "TRADES":
        rows = read("transactions", seq, transactionTypes="BUY,SELL", limit=100)[
            "transactions"
        ]
        fields = (
            "transactionType",
            "transactionTime",
            "settled",
            "symbol",
            "currency",
            "filledPrice",
            "quantity",
            "amount",
            "assetClass",
        )
    else:
        rows = read("orders", seq, status=section, limit=100)["orders"]
        fields = (
            "side",
            "orderedAt",
            "status",
            "symbol",
            "currency",
            "price",
            "quantity",
            "orderAmount",
        )
    codes = list(
        dict.fromkeys(
            r["symbol"]
            for r in rows
            if r.get("symbol") and SYMBOL.fullmatch(r["symbol"])
        )
    )
    names = {}
    if codes:
        try:
            names = {
                r["symbol"]: r["name"]
                for r in read("stocks", symbols=",".join(codes[:200]))
            }
        except (OSError, KeyError, ValueError, TypeError):
            pass
    return [
        {**{key: row.get(key) for key in fields}, "name": names.get(row.get("symbol"))}
        for row in rows
    ]


RANKINGS = {
    "amount": ("MARKET_TRADING_AMOUNT", "realtime"),
    "volume": ("MARKET_TRADING_VOLUME", "realtime"),
    "up": ("TOP_GAINERS", "1d"),
    "down": ("TOP_LOSERS", "1d"),
}


def ranking(country, sort):
    key = f"ranking:{country}:{sort}"
    result = cache.get(key)
    if result is not None:
        return result
    category, duration = RANKINGS[sort]
    result = read(
        "rankings", marketCountry=country, type=category, duration=duration, count=10
    )
    rows = result["rankings"]
    codes = [row["symbol"] for row in rows]
    names = cache.get_many(["rankname:" + code for code in codes])
    missing = [code for code in codes if "rankname:" + code not in names]
    if missing:
        try:
            stocks = read("stocks", symbols=",".join(missing))
            fresh = {"rankname:" + row["symbol"]: row["name"] for row in stocks}
            cache.set_many(fresh, 86400)
            names.update(fresh)
        except (OSError, KeyError, ValueError, TypeError):
            pass
    for row in rows:
        row["name"] = names.get("rankname:" + row["symbol"], row["symbol"])
    cache.set(key, result, 10)
    return result


@never_cache
@api_view(["GET"])
def snapshot(request, kind):
    if not owner(request.user):
        return Response(status=403)
    symbol = request.GET.get("symbol", "005930")
    if not SYMBOL.fullmatch(symbol):
        return Response(status=400)
    try:
        if kind == "exchange-rate":
            source = request.GET.get("from")
            if source not in ("KRW", "USD"):
                return Response(status=400)
            target = "USD" if source == "KRW" else "KRW"
            quote = read("exchange-rate", baseCurrency=target, quoteCurrency=source)
            if quote["baseCurrency"] != target or quote["quoteCurrency"] != source:
                raise ValueError
            return Response({k: quote[k] for k in ("rate", "validFrom", "validUntil")})
        if kind == "ranking":
            country = request.GET.get("country", "KR")
            sort = request.GET.get("sort", "amount")
            if country not in ("KR", "US") or sort not in RANKINGS:
                return Response(status=400)
            return Response(ranking(country, sort))
        if kind == "history":
            section = request.GET.get("section", "TRADES")
            if section not in ("TRADES", "CLOSED", "OPEN"):
                return Response(status=400)
            return Response(history(int(request.GET.get("index", "0")), section))
        if kind == "book":
            return Response(read("orderbook", symbol=symbol))
        if kind == "trades":
            return Response(read("trades", symbol=symbol, count=10))
        if kind == "stock":
            return Response(instrument(symbol))
        if kind == "search":
            return Response(search(request.GET.get("q", "")))
        if kind == "portfolio":
            return Response(portfolio(int(request.GET.get("index", "0"))))
        if kind == "quote":
            return Response(read("prices", symbols=symbol)[0])
        if kind == "chart":
            return Response(
                read("candles", symbol=symbol, interval="1m", count=120)["candles"]
            )
        return Response(status=404)
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return Response({"detail": "토스증권 조회 실패"}, status=503)
