"""Daily signals shared by simulation and opt-in live evaluations."""

from datetime import date
from math import isfinite
from statistics import fmean

from django.core.cache import cache
from rest_framework import serializers as s

from core import protection, toss


class Condition(s.Serializer):
    metric = s.ChoiceField(
        choices=[
            "return",
            "acceleration",
            "trend",
            "marketReturn",
            "marketAcceleration",
            "rsi",
            "breakout",
        ]
    )
    period = s.IntegerField(min_value=2, max_value=35)
    op = s.ChoiceField(choices=["gt", "lt"])
    value = s.DecimalField(
        max_digits=7, decimal_places=3, min_value=-999, max_value=999
    )


class Rules(s.Serializer):
    model = s.ChoiceField(choices=["custom", "trend"], required=False)
    risk = protection.Protection(required=False)
    interval = s.ChoiceField(choices=["1d", "5m"], default="1d")

    def validate(self, attrs):
        if attrs.get("model") == "trend" and (
            attrs["interval"] != "1d" or not attrs.get("risk")
        ):
            raise s.ValidationError("ETF 추세는 위험 관리가 있는 일봉만 지원합니다.")
        if attrs["interval"] == "5m" and any(
            c["period"]
            * (2 if c["metric"].endswith(("Acceleration", "acceleration")) else 1)
            > 35
            for c in attrs["buy"] + attrs["sell"]
        ):
            raise s.ValidationError("5분봉 가속도는 17봉까지 가능합니다.")
        return attrs

    buy = Condition(many=True, allow_empty=False, max_length=6)
    sell = Condition(many=True, allow_empty=False, max_length=6)
    buyJoin = s.ChoiceField(choices=["all", "any"])
    sellJoin = s.ChoiceField(choices=["all", "any"])
    days = s.ChoiceField(choices=[30, 60, 120])
    fee = s.DecimalField(max_digits=4, decimal_places=2, min_value=0, max_value=10)
    target = s.DecimalField(max_digits=6, decimal_places=2, min_value=0, max_value=9999)
    loss = s.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)


def benchmark(stock):
    if stock["currency"] == "USD":
        return "SPY"
    return "KOSDAQ" if stock["market"] == "KOSDAQ" else "KOSPI"


def daily(symbol, indicator=False):
    key = f"daily:{indicator}:{symbol}"
    rows = cache.get(key)
    if rows is None:
        if indicator:
            data = toss.read(
                f"market-indicators/{symbol}/candles", interval="1d", count=200
            )
        else:
            data = toss.read(
                "candles", symbol=symbol, interval="1d", count=200, adjusted="true"
            )
        rows = {
            r["timestamp"][:10]: (float(r["openPrice"]), float(r["closePrice"]))
            for r in data["candles"]
        }
        if not rows or any(
            not isfinite(v) or v <= 0 for row in rows.values() for v in row
        ):
            raise ValueError
        cache.set(key, rows, 300)
    return rows


def series(stock, rules, asof=None):
    prices = daily(stock["symbol"])
    use_index = any(
        c["metric"].startswith("market") for c in rules["buy"] + rules["sell"]
    )
    ref = benchmark(stock)
    market = (
        daily(ref, ref != "SPY")
        if use_index and rules.get("model") != "trend"
        else prices
    )
    if rules.get("model") == "trend":
        page = toss.read(
            "candles", symbol=stock["symbol"], interval="1d", count=200, adjusted="true"
        )
        if page.get("nextBefore"):
            older = toss.read(
                "candles",
                symbol=stock["symbol"],
                interval="1d",
                count=200,
                adjusted="true",
                before=page["nextBefore"],
            )
            prices = {
                **{
                    r["timestamp"][:10]: (float(r["openPrice"]), float(r["closePrice"]))
                    for r in older["candles"]
                },
                **prices,
            }
        market = prices
    dates = sorted(prices)
    if asof:
        dates = [d for d in dates if d <= asof]
        if not dates or dates[-1] != asof:
            raise ValueError
    else:
        dates = dates[:-1]
    if not dates or dates[-1] not in market:
        raise ValueError
    dates = [d for d in dates if d in market]
    return [(d, *prices[d], market[d][1]) for d in dates]


def measure(c, prices, market):
    metric, n = c["metric"], c["period"]
    a = market if metric.startswith("market") else prices
    if metric == "trend":
        return (a[-1] / fmean(a[-n:]) - 1) * 100
    if metric == "breakout":
        return (a[-1] / max(a[-n - 1 : -1]) - 1) * 100
    if metric == "rsi":
        changes = [a[i] - a[i - 1] for i in range(-n, 0)]
        total = sum(map(abs, changes))
        return 100 * sum(max(0, v) for v in changes) / total if total else 50
    recent = a[-1] / a[-n - 1] - 1
    if metric in ("acceleration", "marketAcceleration"):
        recent -= a[-n - 1] / a[-2 * n - 1] - 1
    return recent * 100


def decision(rows, rules):
    closes = [r[2] for r in rows]
    market = [r[3] for r in rows]
    flags = {}
    for side in ("buy", "sell"):
        checks = []
        for c in rules[side]:
            v = measure(c, closes, market)
            target = float(c["value"])
            checks.append(v > target if c["op"] == "gt" else v < target)
        flags[side] = (all if rules[side + "Join"] == "all" else any)(checks)
    if flags["buy"] == flags["sell"]:
        return "HOLD"
    return "BUY" if flags["buy"] else "SELL"


def daily_decision(rows, rules, day):
    if rules.get("model") != "trend":
        return decision(rows, rules)
    if len(rows) < 200:
        raise ValueError("200일 이동평균 자료 부족")
    if rows[-1][0][:7] == day[:7]:
        return "HOLD"
    return trend([r[2] for r in rows[-200:]])


def trend(closes, band=0.02):
    ma = fmean(closes)
    return (
        "BUY"
        if closes[-1] > ma * (1 + band)
        else "SELL"
        if closes[-1] < ma * (1 - band)
        else "HOLD"
    )


def simulate(stock, rules):
    rows = series(stock, rules)
    days = rules["days"]
    warmup = (
        max(
            c["period"]
            * (2 if c["metric"] in ("acceleration", "marketAcceleration") else 1)
            for c in rules["buy"] + rules["sell"]
        )
        + 1
    )
    if rules.get("model") == "trend":
        warmup = 200
    if len(rows) < warmup + days:
        raise ValueError
    fee = float(rules["fee"]) / 100
    cash, shares, high, loss, trades = 1, 0, 1, 0, 0
    pos = {"cash": 1, "units": 0, "peak": 1, "drawdown": 0, "trades": 0}
    for i in range(len(rows) - days, len(rows)):
        signal = daily_decision(rows[:i], rules, rows[i][0])
        _, price, close, _ = rows[i]
        if rules.get("risk"):
            day = rows[i][0]
            stamp = date.fromisoformat(day).toordinal() * 86400
            protection.trade(pos, rules["risk"], signal, price, stamp, fee, day)
            protection.trade(
                pos, rules["risk"], "HOLD", close, stamp + 6.5 * 3600, fee, day
            )
            cash, shares, trades = pos["cash"], pos["units"], pos["trades"]
        elif signal == "BUY" and not shares:
            shares = cash / (price * (1 + fee))
            cash = 0
            trades += 1
        elif signal == "SELL" and shares:
            cash = shares * price * (1 - fee)
            shares = 0
            trades += 1
        equity = cash + shares * close * (1 - fee)
        high = max(high, equity)
        loss = max(loss, 1 - equity / high)
    gain = round((equity - 1) * 100, 6)
    drawdown = round(loss * 100, 6)
    return {
        "start": rows[-days][0],
        "end": rows[-1][0],
        "signal": decision(rows, rules) if rules.get("model") != "trend" else signal,
        "gain": gain,
        "drawdown": drawdown,
        "trades": trades,
        "eligible": trades > 0
        and gain > 0
        and gain >= float(rules["target"])
        and drawdown <= float(rules["loss"]),
    }
