"""Forward-only paper portfolio. Each position starts with one equal cash unit."""

from datetime import UTC, datetime
from math import isfinite

from core import health, intraday, protection, signals, toss
from execution.auto import fresh, session
from execution.models import RuleSet


def start(stocks, now, short=False, risk=None):
    return {
        "started": now.timestamp(),
        "weight": min(1 / len(stocks), risk["cap"] / 100)
        if risk
        else (0.1 if short else 1 / len(stocks)),
        "interval": "5m" if short else "1d",
        "active": True,
        "targets": stocks,
        "positions": {
            s["symbol"]: {
                "cash": 1,
                "units": 0,
                "peak": 1,
                "drawdown": 0,
                "gain": 0,
                "trades": 0,
                "note": "첫 시세 대기",
            }
            for s in stocks
        },
    }


def tick(portfolio, stock, rules):
    symbol = stock["symbol"]
    pos = portfolio["positions"][symbol]
    window = session(stock["currency"])
    if not window:
        pos["note"] = "정규장 대기"
        return
    day, previous, opening = window
    short = portfolio.get("interval") == "5m"
    if not short and pos.get("day") != day and not rules.get("risk"):
        rows = signals.series(stock, rules, previous)
        if len(rows) < 1 + 2 * max(c["period"] for c in rules["buy"] + rules["sell"]):
            raise ValueError
        pos.update(day=day, signal=signals.decision(rows, rules))
    quote = toss.read("prices", symbols=symbol)[0]
    price = float(quote["lastPrice"])
    if (
        quote["symbol"] != symbol
        or quote["currency"] != stock["currency"]
        or not isfinite(price)
        or price <= 0
    ):
        raise ValueError
    stamp = datetime.fromisoformat(quote["timestamp"]).timestamp()
    if stamp <= portfolio["started"]:
        pos["note"] = "시작 이후 시세 대기"
        return
    fresh(quote, opening)
    if stamp <= pos.get("at", 0):
        return
    if short:
        intraday.advance(pos, stock, rules, day, opening, stamp, price)
        return
    fee = float(rules["fee"]) / 100
    if rules.get("risk"):
        side = "HOLD"
        if pos.get("day") != day:
            try:
                rows = signals.series(stock, rules, previous)
                if len(rows) < 1 + 2 * max(
                    c["period"] for c in rules["buy"] + rules["sell"]
                ):
                    raise ValueError
                side = signals.daily_decision(rows, rules, day)
                pos.update(day=day, signal=side)
            except (
                ValueError,
                OSError,
                KeyError,
                TypeError,
                IndexError,
                ArithmeticError,
            ):
                pass
        protection.trade(pos, rules["risk"], side, price, stamp, fee, day)
        if pos.get("day") != day and not pos["units"]:
            pos["note"] = "일봉 확인 대기"
        return
    side = pos["signal"]
    if side == "BUY" and not pos["units"]:
        pos.update(
            units=pos["cash"] / (price * (1 + fee)), cash=0, trades=pos["trades"] + 1
        )
    elif side == "SELL" and pos["units"]:
        pos.update(
            cash=pos["units"] * price * (1 - fee), units=0, trades=pos["trades"] + 1
        )
    value = pos["cash"] + pos["units"] * price
    peak = max(value, pos["peak"])
    pos.update(
        peak=peak,
        gain=(value - 1) * 100,
        drawdown=max(pos["drawdown"], 100 * (1 - value / peak)),
        at=stamp,
        note="보유 중" if pos["units"] else "현금 대기",
    )


def cycle():
    for row in RuleSet.objects.filter(
        archived=False, paper__active=True, user__is_active=True
    ).select_related("user"):
        if not toss.owner(row.user):
            continue
        for stock in row.paper["targets"]:
            try:
                tick(row.paper, stock, row.rules)
            except Exception:  # noqa: BLE001
                row.paper["positions"][stock["symbol"]]["note"] = (
                    "시세 또는 봉 확인 대기"
                )
        stamps = [pos.get("at", 0) for pos in row.paper["positions"].values()]
        if stamps and min(stamps):
            health.observe(
                row.paper, datetime.fromtimestamp(max(stamps), UTC).date().isoformat()
            )
        RuleSet.objects.filter(
            pk=row.pk, revision=row.revision, paper__active=True
        ).update(paper=row.paper)
