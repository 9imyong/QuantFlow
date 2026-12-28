from execution.models import Order

TRANSITIONS = {
    "": {"REJECTED", "SUBMITTED"},
    "SUBMITTED": {"UNKNOWN", "OPEN", "PARTIAL", "FILLED"},
    "OPEN": {"CANCELLED", "FILLED", "PARTIAL"},
    "PARTIAL": {"CANCELLED", "FILLED", "PARTIAL"},
}


def transition(order: Order, status: str):
    if status not in TRANSITIONS.get(order.status, set()):
        raise ValueError("허용되지 않은 주문 상태 변경")
    order.status = status
    order.save()
    order.events.create(status=status)
