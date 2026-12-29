"""Owner-confirmed, single-attempt Toss limit orders, isolated from mock plans."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from http.client import HTTPSConnection

from django.conf import settings
from django.contrib.auth.models import User
from django.db import close_old_connections, transaction
from django.utils import timezone

from core import toss
from risk import manual_check

from .models import AutoRun, ManualOrder

consumer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="manual-orders")
LIFETIME = timedelta(seconds=60)
UNRESOLVED = ("QUEUED", "SENDING", "UNKNOWN")


class Blocked(Exception):
    pass


class Waiting(Blocked):
    """A normal strategy state which does not halt new entries."""


def account(index):
    accounts = toss.read("accounts")
    if not 0 <= index < len(accounts) or accounts[index]["accountType"] != "BROKERAGE":
        raise Blocked("종합매매 계좌를 확인하세요.")
    return accounts[index]


def available(seq, symbol, side, currency):
    if side == "BUY":
        power = toss.read("buying-power", seq, currency=currency)
        if power["currency"] != currency:
            raise Blocked("계좌 통화가 일치하지 않습니다.")
        capacity = Decimal(power["cashBuyingPower"])
    else:
        capacity = Decimal(
            toss.read("sellable-quantity", seq, symbol=symbol)["sellableQuantity"]
        )
    if not capacity.is_finite() or capacity < 0:
        raise Blocked("주문 가능 정보를 확인하세요.")
    return capacity


def size(index, suffix, symbol, side, currency, price, percent):
    acc = account(index)
    if acc["accountNo"][-4:] != suffix:
        raise Blocked("계좌가 변경되었습니다. 새로고침하세요.")
    digits = 0 if currency == "KRW" else (2 if price >= 1 else 4)
    if price <= 0 or price != round(price, digits):
        raise Blocked("지정가와 소수 자릿수를 확인하세요.")
    capacity = available(acc["accountSeq"], symbol, side, currency)
    unit = price if side == "BUY" else Decimal(1)
    quantity = min(1000000, int((capacity * percent) // (100 * unit)))
    return {
        "quantity": quantity,
        "capacity": str(capacity),
        "total": str(price * quantity),
    }


def inspect(order):
    quote = toss.read("prices", symbols=order.symbol)[0]
    if quote["symbol"] != order.symbol or quote["currency"] != order.currency:
        raise Blocked("주문 종목과 시세 정보가 일치하지 않습니다.")
    capacity = available(order.account_seq, order.symbol, order.side, order.currency)
    error = manual_check(order, Decimal(quote["lastPrice"]), capacity)
    if error:
        raise Blocked(error)
    pending = toss.read("orders", order.account_seq, status="OPEN", symbol=order.symbol)
    if pending["orders"]:
        raise Blocked("동일 종목에 진행 중인 주문이 있습니다. 거래 내역을 확인하세요.")
    return str(capacity), quote


def lock_owner(user, account_seq=None, symbol=None, protective=False, exclude=None):
    User.objects.select_for_update().get(pk=user.pk)
    pending = ManualOrder.objects.filter(user=user, status__in=UNRESOLVED)
    if exclude:
        pending = pending.exclude(pk=exclude)
    if account_seq is not None:
        pending = pending.filter(account_seq=account_seq)
    if protective:
        pending = pending.filter(symbol=symbol)
    if pending.exists():
        raise Blocked(
            "이전 주문 전송 중이거나 결과가 미확인입니다. 토스 주문 내역을 확인하세요."
        )


def preview(user, index, suffix, symbol, side, quantity, price):
    acc = account(index)
    if acc["accountNo"][-4:] != suffix:
        raise Blocked("계좌가 변경되었습니다. 새로고침하세요.")
    stock = toss.read("stocks", symbols=symbol)[0]
    if stock["symbol"] != symbol or stock["status"] != "ACTIVE":
        raise Blocked("거래 가능한 종목이 아닙니다.")
    order = ManualOrder(
        user=user,
        account_seq=acc["accountSeq"],
        suffix=acc["accountNo"][-4:],
        name=stock["name"],
        symbol=symbol,
        side=side,
        quantity=quantity,
        price=price,
        currency=stock["currency"],
    )
    capacity, _ = inspect(order)
    with transaction.atomic():
        lock_owner(user)
        ManualOrder.objects.filter(user=user, status="PREVIEW").update(status="EXPIRED")
        order.save()
    return order, capacity


@transaction.atomic
def confirm(user, pk):
    lock_owner(user)
    order = ManualOrder.objects.select_for_update().get(pk=pk, user=user)
    if order.status != "PREVIEW" or timezone.now() >= order.created + LIFETIME:
        raise Blocked("만료되었거나 이미 처리된 주문입니다. 거래 내역을 확인하세요.")
    for run in AutoRun.objects.filter(active=True, account_seq=order.account_seq):
        if order.symbol in run.snapshot["symbols"]:
            raise Blocked("이 종목의 자동 실행을 중지한 후 주문하세요.")
    from .models import ProtectiveOrder

    if (
        ProtectiveOrder.objects.filter(
            run__account_seq=order.account_seq, symbol=order.symbol
        )
        .exclude(status__in=["TRIGGERED", "CANCELED", "EXPIRED"])
        .exists()
    ):
        raise Blocked("기존 보호 주문을 먼저 확인하세요.")
    order.status = "QUEUED"
    order.save(update_fields=["status", "updated"])
    # Only a newly committed confirmation can schedule this request.
    transaction.on_commit(lambda: consumer.submit(dispatch, order.pk))
    return order


def transmit(order, bearer):
    """Do not follow redirects, refresh credentials or retry a write."""
    body = json.dumps(
        {
            "clientOrderId": str(order.pk),
            "symbol": order.symbol,
            "side": order.side,
            "orderType": "LIMIT",
            "quantity": str(order.quantity),
            "price": format(order.price.normalize(), "f"),
        }
    )
    conn = HTTPSConnection("openapi.tossinvest.com", timeout=8)
    try:
        conn.request(
            "POST",
            "/api/v1/orders",
            body,
            {
                "Authorization": "Bearer " + bearer,
                "X-Tossinvest-Account": str(order.account_seq),
                "Content-Type": "application/json",
            },
        )
        response = conn.getresponse()
        payload = json.loads(response.read())
        if response.status == 200:
            result = payload["result"]
            if result.get("orderId") and result.get(
                "clientOrderId", str(order.pk)
            ) == str(order.pk):
                return (
                    "ACCEPTED",
                    result["orderId"],
                    "토스 주문 접수 · 체결 여부는 거래 내역에서 확인하세요.",
                )
        if response.status in (400, 401, 403, 422, 429) and payload.get("error"):
            return (
                "REJECTED",
                "",
                "토스에서 거절했습니다. 호가 단위, 거래 시간, 주문 권한 및 잔고를 확인하세요.",
            )
        return "UNKNOWN", "", "결과 미확인 · 재전송 금지. 토스 주문 내역을 확인하세요."
    finally:
        conn.close()


def dispatch(pk):
    close_old_connections()
    try:
        claimed = ManualOrder.objects.filter(pk=pk, status="QUEUED").update(
            status="SENDING", updated=timezone.now()
        )
        if not claimed:
            return
        order = ManualOrder.objects.select_related("user").get(pk=pk)
        sending = False
        try:
            if (
                not settings.MANUAL_ORDERS
                or not order.user.is_active
                or not toss.owner(order.user)
            ):
                raise Blocked("수동 주문이 비활성화되었습니다.")
            accounts = toss.read("accounts")
            if not any(
                a["accountSeq"] == order.account_seq
                and a["accountType"] == "BROKERAGE"
                and a["accountNo"][-4:] == order.suffix
                for a in accounts
            ):
                raise Blocked("계좌 정보가 변경되었습니다.")
            if order.run_id and order.side == "SELL" and order.run.review_id:
                from . import managed

                managed.prepare_sale(order)
            _, quote = inspect(order)
            bearer = toss.token()
            if timezone.now() >= order.created + LIFETIME:
                raise Blocked("확인 시간이 만료되어 전송하지 않았습니다.")
            if order.run_id:
                from .auto import verify

                verify(order, quote)
            sending = True
            status, reference, message = transmit(order, bearer)
        except Blocked as exc:
            status, reference, message = "REJECTED", "", str(exc)
        except Exception:  # noqa: BLE001 - any transport failure after send must block retries
            status, reference, message = (
                ("UNKNOWN", "", "전송 결과 미확인 · 토스 주문 내역 확인 필요")
                if sending
                else ("REJECTED", "", "사전 조회 실패 · 주문 미전송")
            )
        if order.run_id and status != "ACCEPTED":
            from .ledger import alert

            alert(order.run, message)
        ManualOrder.objects.filter(pk=pk, status="SENDING").update(
            status=status, broker_id=reference, detail=message, updated=timezone.now()
        )
        order.history.create(status=status)
    finally:
        close_old_connections()
