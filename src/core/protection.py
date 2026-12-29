"""Price thresholds use observed prices, independently of backtest drawdown."""

from decimal import Decimal

from rest_framework import serializers as s


class Protection(s.Serializer):
    stop = s.DecimalField(max_digits=4, decimal_places=2, min_value=0, max_value=99)
    take = s.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=999)
    fraction = s.IntegerField(min_value=1, max_value=100)
    trail = s.DecimalField(max_digits=4, decimal_places=2, min_value=0, max_value=99)
    cooldown = s.IntegerField(min_value=0, max_value=43200)
    cap = s.IntegerField(min_value=1, max_value=100)


def trigger(config, entry, high, price, taken):
    stop, trail, take = (Decimal(str(config[k])) for k in ("stop", "trail", "take"))
    entry, high, price = (Decimal(str(x)) for x in (entry, high, price))
    if stop and price * 100 <= entry * (100 - stop):
        return "손절"
    if trail and price * 100 <= high * (100 - trail):
        return "추적 매도"
    if take and not taken and price * 100 >= entry * (100 + take):
        return "익절"
    return ""


def trade(pos, config, side, price, stamp, fee, day):
    """One unit represents the per-symbol allocation, with idle cash retained."""
    note = ""
    if pos["units"]:
        pos["high"] = max(pos["high"], price)
        reason = trigger(
            config, pos["entry"], pos["high"], price, pos.get("taken", False)
        )
        if reason or side == "SELL":
            fraction = config["fraction"] / 100 if reason == "익절" else 1
            sold = pos["units"] * fraction
            pos.update(
                cash=pos["cash"] + sold * price * (1 - fee),
                units=pos["units"] - sold,
                trades=pos["trades"] + 1,
                exitReason=reason or "전략 매도",
                taken=True,
                sold=day,
                resume=stamp + config["cooldown"] * 60,
            )
            note = pos["exitReason"] + (" · 잔여 보유" if pos["units"] else "")
    elif stamp < pos.get("resume", 0):
        note = "재매수 대기"
    elif side == "BUY":
        budget = min(pos["cash"], 1)
        pos.update(
            entry=price,
            high=price,
            taken=False,
            exitReason="",
            units=budget / (price * (1 + fee)),
            cash=pos["cash"] - budget,
            trades=pos["trades"] + 1,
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
