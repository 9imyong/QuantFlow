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
