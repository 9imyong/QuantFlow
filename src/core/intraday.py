"""Five-minute close signals exclusively for forward simulation."""

from datetime import datetime
from math import isfinite

from django.core.cache import cache

from core import protection, signals, toss


def closes(symbol, opening, end, indicator=False):
    key = f"paper-bars:{symbol}:{indicator}:{opening}:{end}"
    data = cache.get(key)
    if data is not None:
        return data
    if indicator:
        response = toss.read(
            f"market-indicators/{symbol}/candles", interval="1m", count=200
        )
    else:
        response = toss.read("candles", symbol=symbol, interval="1m", count=200)
    data = {}
    for candle in response["candles"]:
        # Toss stock timestamps mark the end, index timestamps the start.
        stamp = int(datetime.fromisoformat(candle["timestamp"]).timestamp()) + (
            60 if indicator else 0
        )
        price = float(candle["closePrice"])
        if opening < stamp <= end and price > 0 and isfinite(price):
            bucket = opening + ((stamp - opening - 1) // 300 + 1) * 300
            if bucket not in data or stamp > data[bucket][0]:
                data[bucket] = (stamp, price)
    cache.set(key, data, 40)
    return data


def signal(stock, rules, opening, end):
    conditions = rules["buy"] + rules["sell"]
    need = max(
        c["period"]
        if c["metric"] == "trend"
        else c["period"]
        * (2 if c["metric"] in ("acceleration", "marketAcceleration") else 1)
        + 1
        for c in conditions
    )
    if end - opening < need * 300:
        return None
    prices = closes(stock["symbol"], opening, end)
    market = prices
    if any(c["metric"].startswith("market") for c in conditions):
        ref = signals.benchmark(stock)
        market = closes(ref, opening, end, ref != "SPY")
    rows = []
    for t in range(end - (need - 1) * 300, end + 1, 300):
        if t not in prices or t not in market:
            return None
        rows.append((t, None, prices[t][1], market[t][1]))
    return signals.decision(rows, rules)


def advance(pos, stock, rules, day, opening, stamp, price):
    start = int(opening.timestamp())
    end = start + int((stamp - start) // 300) * 300
    reason = ""
    if pos["units"] and not rules.get("risk"):
        pos["high"] = max(pos["high"], price)
        if price <= pos["entry"] * 0.97:
            reason = "손절"
        elif price <= pos["high"] * 0.97:
            reason = "추적 매도"
        elif price >= pos["entry"] * 1.08:
            reason = "익절"
    side = "HOLD"
    note = ""
    if reason:
        side = "SELL"
    elif not rules.get("risk") and pos.get("sold") == day:
        note = "당일 재진입 대기"
    elif end > pos.get("bar", 0):
        try:
            decision = signal(stock, rules, start, end)
        except (ValueError, KeyError, OSError, TypeError, ArithmeticError, IndexError):
            decision = None
        if decision is None:
            note = "완료된 5분봉 대기"
        else:
            pos.update(bar=end, signal=decision)
            side = decision
    fee = float(rules["fee"]) / 100
    if rules.get("risk"):
        protection.trade(pos, rules["risk"], side, price, stamp, fee, day)
        if note and not pos["units"] and pos["note"] == "현금 대기":
            pos["note"] = note
        return
    if side == "BUY" and not pos["units"]:
        budget = min(pos["cash"], 1)
        pos.update(
            entry=price,
            high=price,
            units=budget / (price * (1 + fee)),
            cash=pos["cash"] - budget,
            trades=pos["trades"] + 1,
        )
    elif side == "SELL" and pos["units"]:
        pos.update(
            cash=pos["cash"] + pos["units"] * price * (1 - fee),
            units=0,
            sold=day,
            trades=pos["trades"] + 1,
            exitReason=reason or "전략 매도",
        )
    value = pos["cash"] + pos["units"] * price
    peak = max(value, pos["peak"])
    pos.update(
        peak=peak,
        gain=(value - 1) * 100,
        drawdown=max(pos["drawdown"], 100 * (1 - value / peak)),
        at=stamp,
        note=note or ("보유 중" if pos["units"] else "현금 대기"),
    )
