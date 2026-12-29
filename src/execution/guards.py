"""Native protection for separately reviewed runs. Never replay a broker write."""

import json
import re
from decimal import ROUND_DOWN, Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core import toss
from risk import protection_error

from . import ledger, manual
from .models import AutoRun, ManualOrder, ProtectiveOrder

FINISHED = ("CANCELED", "TRIGGERED", "EXPIRED")


def active(run, symbol):
    return run.guards.filter(symbol=symbol).exclude(status__in=FINISHED).first()


def change(g, status, ref=None):
    g.status = status
    if ref:
        g.broker_id = ref
    g.history.append(
        {
            "at": timezone.now().isoformat(),
            "status": status,
            "ref": g.broker_id,
            "quantity": g.quantity,
            "trigger": str(g.trigger),
        }
    )
    g.save()


def checked_id(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise manual.Blocked("주문번호 확인 필요")
    return value


def write(run, method, path, payload):
    if (
        not settings.AUTO_ORDERS
        or not run.review_id
        or not run.strategy.user.is_active
        or not toss.owner(run.strategy.user)
    ):
        raise manual.Blocked("계좌 권한 확인 필요")
    account = manual.account(run.snapshot["limits"]["index"])
    if (
        account["accountSeq"] != run.account_seq
        or account["accountNo"][-4:] != run.suffix
    ):
        raise manual.Blocked("계좌 정보 불일치")
    bearer = toss.token()
    current = AutoRun.objects.get(pk=run.pk)
    if (
        not current.active
        or timezone.now() >= current.protection_until
        or not current.snapshot["replaceConfirmed"]
    ):
        raise manual.Blocked("보호 권한 종료")
    conn = manual.HTTPSConnection("openapi.tossinvest.com", timeout=8)
    try:
        conn.request(
            method,
            "/api/v1/" + path,
            json.dumps(payload) if payload else None,
            {
                "Authorization": "Bearer " + bearer,
                "X-Tossinvest-Account": str(run.account_seq),
                "Content-Type": "application/json",
            },
        )
        resp = conn.getresponse()
        if method == "DELETE" and resp.status == 204:
            return None
        if resp.status not in (200, 201):
            raise manual.Blocked("보호 주문 결과 확인 필요")
        result = json.loads(resp.read())["result"]
        if path.startswith("orders/"):
            return checked_id(result["orderId"])
        return checked_id(result["conditionalOrderId"])
    finally:
        conn.close()


def sync(run, stock):
    """A triggered native order is an existing sell, never a new submission."""
    symbol = stock["symbol"]
    g = active(run, symbol)
    if not g:
        return
    if g.status in ("UNKNOWN", "SENDING", "CANCELING") or not g.broker_id:
        raise manual.Blocked("보호 주문 미확인 · 수동 대사 필요")
    row = toss.read("conditional-orders/" + checked_id(g.broker_id), run.account_seq)
    first = row["first"]
    if (
        row["symbol"] != symbol
        or row["conditionalOrderId"] != g.broker_id
        or row["expireDate"] != run.snapshot["limits"]["protectionEnd"]
        or row["type"] != "SINGLE"
        or row["orderType"] != "MARKET"
        or first["orderSide"] != "SELL"
        or Decimal(row["quantity"]) != g.quantity
        or Decimal(first["triggerPrice"]) != g.trigger
    ):
        raise manual.Blocked("보호 주문 정보 불일치")
    ref = first.get("triggeredOrderId")
    if ref:
        with transaction.atomic():
            g = ProtectiveOrder.objects.select_for_update().get(pk=g.pk)
            if g.status == "TRIGGERED":
                return
            ManualOrder.objects.create(
                user=run.strategy.user,
                run=run,
                account_seq=run.account_seq,
                suffix=run.suffix,
                symbol=symbol,
                name=stock["name"],
                side="SELL",
                price=g.trigger,
                currency=stock["currency"],
                quantity=g.quantity,
                status="ACCEPTED",
                broker_id=ref,
                purpose="NATIVE",
                rationale="토스 보호 조건 발동",
            )
            change(g, "TRIGGERED")
        return
    if row["status"] == "EXPIRED":
        change(g, "EXPIRED")
        raise manual.Blocked("보호 주문 만료 확인 필요")
    if row["status"] != "WATCHING" or first["status"] != "WATCHING":
        change(g, "CHECK")
        raise manual.Blocked("보호 주문 감시 중단 · 발동 여부 확인 필요")
    if g.status != "WATCHING":
        change(g, "WATCHING")


def maintain(run, stock, qty, entry, high, price, release=False, exclude=None):
    if not run.review_id:
        return
    symbol = stock["symbol"]
    cfg = run.snapshot["rules"]["risk"]
    trigger = max(
        entry * (100 - Decimal(str(cfg["stop"]))) / 100,
        high * (100 - Decimal(str(cfg["trail"]))) / 100 if float(cfg["trail"]) else 0,
    )
    unit = Decimal(
        1 if stock["currency"] == "KRW" else "0.01" if trigger >= 1 else "0.0001"
    )
    trigger = trigger.quantize(unit, rounding=ROUND_DOWN)
    error = protection_error(run, stock, qty, trigger, price)
    if error:
        raise manual.Blocked(error)
    g = active(run, symbol)
    if g and g.status != "WATCHING":
        raise manual.Blocked("보호 주문 확인 대기")
    if g and not release and g.quantity == qty and g.trigger >= trigger:
        return
    if release and not g:
        raise manual.Blocked("보호 상태 확인 전 매도 보류")
    if not g and (
        list(ledger.pages(run.account_seq, "OPEN", symbol, "conditional-orders"))
        or manual.available(run.account_seq, symbol, "SELL", stock["currency"]) < qty
    ):
        raise manual.Blocked("기존 조건주문 또는 매도 가능 수량 확인 필요")
    with transaction.atomic():
        manual.lock_owner(run.strategy.user, run.account_seq, symbol, True, exclude)
        if g:
            g = ProtectiveOrder.objects.select_for_update().get(pk=g.pk)
            if g.status != "WATCHING":
                raise manual.Blocked("보호 주문 변경 중")
        else:
            g = ProtectiveOrder(run=run, symbol=symbol, quantity=qty, trigger=trigger)
        change(g, "CANCELING" if release else "SENDING")
    try:
        path = "conditional-orders"
        if g.broker_id:
            path += "/" + checked_id(g.broker_id)
        if release:
            write(run, "DELETE", path, None)
            change(g, "CANCELED")
            return
        body = {
            "type": "SINGLE",
            "quantity": str(qty),
            "orderType": "MARKET",
            "expireDate": run.snapshot["limits"]["protectionEnd"],
            "first": {"orderSide": "SELL", "triggerPrice": format(trigger, "f")},
        }
        if not g.broker_id:
            body.update(symbol=symbol, clientOrderId=str(g.pk))
        else:
            path += "/modify"
        ref = write(run, "POST", path, body)
        g.quantity, g.trigger = qty, trigger
        change(g, "REGISTERED", ref)
    except Exception:  # noqa: BLE001
        change(g, "UNKNOWN")
        raise manual.Blocked("보호 주문 결과 미확인 · 재전송 금지") from None
    sync(run, stock)
    if not exclude:
        raise manual.Waiting("보호 주문 등록 · 체결 확인 대기")


def cancel_remaining(order):
    # This applies only to an approved run's own open limit. Never retry a cancel.
    from risk import cancellation_error

    error = cancellation_error(order)
    if error:
        raise manual.Blocked(error)
    with transaction.atomic():
        locked = ManualOrder.objects.select_for_update().get(pk=order.pk)
        if locked.history.filter(status="CANCEL_SENT").exists():
            raise manual.Blocked("미체결 취소 결과 확인 필요")
        last = locked.history.last()
        if not last or last.status not in ("PENDING", "PARTIAL_FILLED"):
            raise manual.Blocked("미체결 상태 확인 필요")
        locked.history.create(status="CANCEL_SENT", filled=last.filled)
    try:
        write(
            order.run, "POST", "orders/" + checked_id(order.broker_id) + "/cancel", {}
        )
    except Exception:  # noqa: BLE001
        raise manual.Blocked("미체결 취소 결과 미확인 · 재전송 금지") from None
    raise manual.Blocked("미체결 취소 요청 · 잔량 대사 필요")
