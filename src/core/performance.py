"""Read-only matching of broker executions from a single authorized run."""

from decimal import Decimal

from core import toss


def realized(run):
    orders = list(run.orders.exclude(status="REJECTED").order_by("created"))
    if not orders:
        return {"message": "전송된 주문이 없습니다."}
    if any(o.status != "ACCEPTED" or not o.broker_id for o in orders):
        return {"message": "전송 결과 확인 중입니다."}
    fills = {}
    for status in ("CLOSED", "OPEN"):
        for row in toss.read("orders", run.account_seq, status=status, limit=100)[
            "orders"
        ]:
            fills[str(row["orderId"])] = row
    return match(orders, fills)


def match(orders, fills, summary=None):
    positions = {}
    gains = {}
    for o in orders:
        row = fills.pop(str(o.broker_id), None)
        if not row or (row["symbol"], row["currency"], row["side"]) != (
            o.symbol,
            o.currency,
            o.side,
        ):
            return {
                "message": "조회 범위에서 일부 주문을 확인할 수 없어 합산을 보류했습니다."
            }
        e = row["execution"]
        qty = Decimal(e["filledQuantity"])
        if not qty:
            continue
        if not 0 < qty <= o.quantity:
            raise ValueError
        if any(e.get(k) is None for k in ("filledAmount", "commission", "tax")):
            return {"message": "체결 금액 또는 비용 확인 대기 중입니다."}
        amount = Decimal(e["filledAmount"])
        cost = Decimal(e["commission"]) + Decimal(e["tax"])
        key = (o.symbol, o.currency)
        held, basis = positions.get(key, (Decimal(0), Decimal(0)))
        if summary is not None:
            item = summary.setdefault(
                o.currency,
                {"trades": 0, "realizedCost": 0, "peak": 0, "maxLoss": 0, "profit": 0},
            )
            item["trades"] += 1
        if o.side == "BUY":
            positions[key] = (held + qty, basis + amount + cost)
        else:
            if qty > held:
                return {
                    "message": "이전 보유분의 매입 원가가 없어 실현손익을 계산할 수 없습니다."
                }
            sold = basis * qty / held
            gains[o.currency] = gains.get(o.currency, 0) + amount - cost - sold
            if summary is not None:
                item["profit"] += amount - cost - sold
                item["realizedCost"] += sold
                item["peak"] = max(item["peak"], item["profit"])
                item["maxLoss"] = max(item["maxLoss"], item["peak"] - item["profit"])
            positions[key] = (held - qty, basis - sold)
    if not gains:
        return {"message": "이 실행에서 매수 후 매도까지 체결된 수량이 없습니다."}
    return {"gains": {k: str(v) for k, v in gains.items()}}


def cumulative(strategy):
    """Only sum reconciled realized fills, by currency and original run."""
    totals = {}
    metrics = {}
    for run in strategy.runs.order_by("created"):
        orders = list(run.orders.exclude(status="REJECTED").order_by("created"))
        fills = {}
        for o in orders:
            event = o.history.last()
            if not event or event.status not in {
                "FILLED",
                "CANCELED",
                "REJECTED",
                "REPLACED",
            }:
                return {"pending": True}
            fills[o.broker_id] = {
                "symbol": o.symbol,
                "side": o.side,
                "currency": o.currency,
                "execution": event.execution,
            }
        if not any(
            o.side == "SELL"
            and Decimal(fills[o.broker_id]["execution"]["filledQuantity"])
            for o in orders
        ):
            continue
        result = match(orders, fills, metrics)
        if "message" in result:
            return {"pending": True}
        for currency, value in result["gains"].items():
            totals[currency] = totals.get(currency, 0) + Decimal(value)
    return {
        "gains": {c: str(v) for c, v in totals.items()},
        "metrics": {
            c: {
                "trades": m["trades"],
                "realizedReturn": round(
                    float(m["profit"] / m["realizedCost"]) * 100, 2
                ),
                "maxLoss": str(m["maxLoss"]),
            }
            for c, m in metrics.items()
            if m["realizedCost"] > 0
        },
    }
