from instruments import SAMPLES

OPEN = ("OPEN", "PARTIAL", "UNKNOWN")


def check(account, request) -> str:
    if account.halted:
        return "긴급 중지 상태"
    if account.orders.filter(status="UNKNOWN").exists():
        return "미확인 주문 점검 필요"
    code = request["code"]
    price = SAMPLES[code][1]
    qty = request["quantity"]
    limit = request["limit"] or price
    if not price * 7 <= limit * 10 <= price * 13:
        return "샘플 가격 허용 범위 초과"
    if max(price, limit) * qty > 3000000:
        return "주문당 300만원 한도 초과"
    if account.orders.filter(code=code, status__in=OPEN).exists():
        return "같은 종목 미체결 주문 존재"
    if request["side"] == "SELL":
        if not account.positions.filter(code=code, quantity__gte=qty).exists():
            return "보유 수량 부족"
    elif qty * max(price, limit) > available(account):
        return "주문 가능 금액 부족"
    return ""


def available(account):
    reserved = 0
    for order in account.orders.filter(status__in=OPEN, side="BUY").prefetch_related(
        "fills"
    ):
        reserved += (order.quantity - sum(f.quantity for f in order.fills.all())) * (
            order.limit or SAMPLES[order.code][1]
        )
    return account.cash - reserved


def manual_check(order, quote, capacity):
    """Use decimal units of the broker-confirmed settlement currency."""
    from decimal import Decimal

    price = order.price
    if order.currency not in ("KRW", "USD") or price <= 0 or order.quantity < 1:
        return "가격 또는 수량을 확인하세요."
    digits = 0 if order.currency == "KRW" else (2 if price >= 1 else 4)
    if price != round(price, digits):
        return "원화는 정수, 달러는 1달러 미만 4자리, 그 외 2자리까지 입력하세요."
    if quote <= 0 or not quote * Decimal("0.7") <= price <= quote * Decimal("1.3"):
        return "지정가는 현재가의 ±30% 범위에서만 허용됩니다."
    if order.side == "BUY" and price * order.quantity > capacity:
        return "현금 매수 가능액을 초과했습니다."
    if order.side == "SELL" and order.quantity > capacity:
        return "매도 가능 수량을 초과했습니다."
    return ""


def protection_error(run, stock, quantity, trigger, price):
    from django.conf import settings
    from django.utils import timezone

    if (
        not settings.AUTO_ORDERS
        or not run.active
        or not run.protection_until
        or timezone.now() >= run.protection_until
        or not run.review_id
        or stock not in run.snapshot["targets"]
        or run.snapshot["limits"]["side"] != "BOTH"
        or not run.snapshot.get("replaceConfirmed")
        or not 0 < quantity <= run.snapshot["limits"]["quantity"]
        or not 0 < trigger < price
    ):
        return "보호 주문 권한 또는 가격 확인 필요"
    return ""


def exposure_error(policy, holdings, pending, symbol, amount, losses, peak):
    """Account currency amounts are provided by the broker, never converted at parity."""
    from decimal import Decimal

    values = {
        r["symbol"]: Decimal(r["marketValue"]["amount"]) for r in holdings["items"]
    }
    if any(v < 0 or not v.is_finite() for v in values.values()):
        return "보유액 확인 필요"
    symbols = set(values)
    total = sum(values.values()) + amount
    for row in pending:
        if row["side"] == "BUY":
            if not row.get("price") or not row.get("quantity"):
                return "미체결 매수 금액 확인 필요"
            total += Decimal(row["price"]) * Decimal(row["quantity"])
            symbols.add(row["symbol"])
    if (
        total > Decimal(str(policy["exposure"]))
        or len(symbols | {symbol}) > policy["positions"]
    ):
        return "계좌 노출 또는 종목 수 한도"
    if losses >= policy["consecutive"]:
        return "연속 손실 한도"
    if peak >= Decimal(str(policy["drawdown"])):
        return "계좌 낙폭 한도"
    return ""


def cancellation_error(order):
    from django.utils import timezone

    run = order.run
    if (
        not run
        or not run.active
        or not run.review_id
        or not run.snapshot.get("replaceConfirmed")
        or not run.protection_until
        or run.protection_until <= timezone.now()
        or order.status != "ACCEPTED"
        or order.purpose == "NATIVE"
        or order.symbol not in run.snapshot["symbols"]
        or order.account_seq != run.account_seq
    ):
        return "미체결 취소 권한 확인 필요"
    return ""
