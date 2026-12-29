from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException

from accounts import account_for
from audit import transition
from broker import Broker, Receipt
from instruments import SAMPLES
from notification import refresh
from portfolio import apply_fill
from risk import check

from .models import Account, Fill, Order


class Conflict(APIException):
    status_code = 409
    default_detail = "주문 상태 또는 요청 키 충돌"


def locked(user) -> Account:
    return Account.objects.select_for_update().get(pk=account_for(user).pk)


def settle(account: Account, order: Order, receipt: Receipt):
    """Caller holds the account lock within an atomic transaction."""
    if Fill.objects.filter(pk=receipt.key, order=order).exists():
        return
    filled = sum(f.quantity for f in order.fills.all()) + receipt.quantity
    if (
        not 0 < receipt.quantity
        or filled > order.quantity
        or receipt.price != SAMPLES[order.code][1]
    ):
        raise ValueError("잘못된 샘플 체결")
    fill = order.fills.create(
        key=receipt.key, quantity=receipt.quantity, price=receipt.price
    )
    transition(order, "FILLED" if filled == order.quantity else "PARTIAL")
    apply_fill(account, order, fill)


@transaction.atomic
def submit(user, data: dict, broker: Broker):
    account = locked(user)
    existing = account.orders.filter(key=data["key"]).first()
    if existing:
        if any(getattr(existing, k) != v for k, v in data.items()):
            raise Conflict()
        return existing, False
    order = Order(account=account, **data)
    order.reason = check(account, data)
    if order.reason:
        transition(order, "REJECTED")
    else:
        transition(order, "SUBMITTED")
        try:
            receipt = broker.submit(
                order.pk,
                order.code,
                order.side,
                order.quantity,
                order.limit,
                SAMPLES[order.code][1],
            )
        except (TimeoutError, ConnectionError):
            transition(order, "UNKNOWN")
        else:
            if receipt:
                settle(account, order, receipt)
            else:
                transition(order, "OPEN")
    refresh(account)
    return order, True


@transaction.atomic
def cancel(user, pk):
    account = locked(user)
    order = get_object_or_404(account.orders, pk=pk)
    if order.status not in ("PARTIAL", "OPEN"):
        raise Conflict()
    transition(order, "CANCELLED")
    refresh(account)
    return order


@transaction.atomic
def halt(user, value):
    account = locked(user)
    account.halted = value
    account.save(update_fields=["halted"])
    if value:
        account.plans.filter(status="RUNNING").update(status="STOPPED")
    refresh(account)
