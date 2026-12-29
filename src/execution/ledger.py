"""Reconcile reported executions without repeating an order."""

from datetime import datetime, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core import toss

from . import manual
from .models import BrokerEvent, ManualOrder, Monitor

CLOSED = {"FILLED", "CANCELED", "REJECTED", "REPLACED"}


def alert(run, message):
    Monitor.objects.update_or_create(
        key=f"run-{run.pk}", defaults={"message": message[:200]}
    )
    type(run).objects.filter(pk=run.pk, active=True).update(
        paused=True, reason=message[:200]
    )


def pages(seq, status, symbol=None, resource="orders"):
    params = {"status": status, "limit": 100}
    if symbol:
        params["symbol"] = symbol
    seen = set()
    for _ in range(100):
        result = toss.read(resource, seq, **params)
        yield from result["orders" if resource == "orders" else "conditionalOrders"]
        cursor = result.get("nextCursor")
        if not cursor and not result.get("hasNext"):
            return
        if not cursor or cursor in seen:
            break
        seen.add(cursor)
        params["cursor"] = cursor
    raise manual.Blocked("주문 조회 범위 확인 필요")


def record(order, row):
    if str(row["orderId"]) != order.broker_id or (
        row["symbol"],
        row["currency"],
        row["side"],
    ) != (order.symbol, order.currency, order.side):
        raise manual.Blocked("주문 원장 불일치")
    fill = row["execution"]
    qty = Decimal(fill["filledQuantity"])
    if not 0 <= qty <= order.quantity or qty != int(qty):
        raise manual.Blocked("체결 수량 확인 필요")
    if row["status"] == "FILLED" and qty != order.quantity:
        raise manual.Blocked("전량 체결 수량 불일치")
    event = order.history.last()
    if event and event.filled > qty:
        raise manual.Blocked("체결 수량 감소 확인 필요")
    if not event or (event.status, event.filled, event.execution) != (
        row["status"],
        qty,
        fill,
    ):
        BrokerEvent.objects.create(
            order=order, status=row["status"], filled=int(qty), execution=fill
        )
    return int(qty)


def book(run, stock, exclude=None, *, observed=None):
    symbol = stock["symbol"]
    orders = list(
        run.orders.filter(symbol=symbol)
        .exclude(pk=exclude)
        .exclude(status="REJECTED")
        .order_by("created")
    )
    rows = {}
    pending = []
    for o in orders:
        if o.status != "ACCEPTED" or not o.broker_id:
            raise manual.Blocked("전송 결과 확인 필요")
        event = o.history.last()
        if event and event.status in CLOSED:
            rows[o.broker_id] = {
                "symbol": o.symbol,
                "orderId": o.broker_id,
                "side": o.side,
                "currency": o.currency,
                "status": event.status,
                "execution": event.execution,
            }
        else:
            pending.append(o.broker_id)
    if pending:
        for row in pages(run.account_seq, "CLOSED", symbol):
            key = str(row["orderId"])
            if key in pending:
                rows[key] = row
                pending.remove(key)
            if not pending:
                break
    if pending:
        for row in pages(run.account_seq, "OPEN", symbol):
            key = str(row["orderId"])
            if key in pending:
                rows[key] = row
    units = 0
    entry = key = last_sell = None
    taken = False
    waiting = []
    for o in orders:
        row = rows.pop(o.broker_id, None)
        if not row:
            raise manual.Blocked("체결 정보 확인 대기")
        qty = record(o, row)
        if row["status"] not in CLOSED:
            waiting.append(o)
        if not qty:
            continue
        if o.side == "BUY":
            if units:
                raise manual.Blocked("매입 원가 확인 필요")
            entry = Decimal(row["execution"]["averageFilledPrice"])
            if not entry.is_finite() or entry <= 0:
                raise manual.Blocked("매입가 확인 필요")
            units, key, taken = qty, o.broker_id, False
        else:
            if qty > units:
                raise manual.Blocked("수량 부족")
            units -= qty
            taken = True
            last_sell = datetime.fromisoformat(row["execution"]["filledAt"])
    held = sum(
        (
            Decimal(r["quantity"])
            for r in toss.read("holdings", run.account_seq, symbol=symbol)["items"]
            if r["symbol"] == symbol
        ),
        Decimal(0),
    )
    if not units and held:
        raise manual.Waiting("기존 보유분 매수 차단")
    if held < units or (held > units and not run.review_id):
        raise manual.Blocked("계좌 보유분과 전략 체결 수량 불일치")
    if waiting:
        if run.review_id and not exclude:
            from .guards import cancel_remaining, maintain

            if observed and units and all(o.side == "BUY" for o in waiting):
                high = max(observed, entry, Decimal(run.peaks.get(key, "0")))
                maintain(run, stock, units, entry, high, observed)
            for order in waiting:
                if (
                    order.purpose != "NATIVE"
                    and order.created <= timezone.now() - timedelta(seconds=60)
                ):
                    cancel_remaining(order)
        raise manual.Blocked("미체결 존재 · 잔량 확인 필요")
    return units, entry, key, taken, last_sell


def expire_stale():
    cutoff = timezone.now() - timedelta(minutes=3)
    # A worker may have exited between claiming the row and persisting its result.
    ManualOrder.objects.filter(
        status__in=["SENDING", "QUEUED"], updated__lt=cutoff
    ).update(status="UNKNOWN", detail="전송 중단 · 주문 대사 필요")


@transaction.atomic
def resolve(user, pk, ref):
    """Operator selects a broker ID. Verify every observable field before linking."""
    from django.contrib.auth.models import User

    User.objects.select_for_update().get(pk=user.pk)
    order = ManualOrder.objects.select_for_update().get(
        user=user, pk=pk, status="UNKNOWN"
    )
    if (
        not ref
        or ManualOrder.objects.filter(
            account_seq=order.account_seq, broker_id=ref
        ).exists()
    ):
        raise manual.Blocked("이미 연결된 주문이거나 주문번호가 없습니다.")
    row = next(
        (
            r
            for status in ("OPEN", "CLOSED")
            for r in pages(order.account_seq, status, order.symbol)
            if str(r["orderId"]) == ref
        ),
        None,
    )
    if (
        not row
        or Decimal(row["quantity"]) != order.quantity
        or row["orderType"] != "LIMIT"
        or Decimal(row["price"]) != order.price
        or abs(datetime.fromisoformat(row["orderedAt"]) - order.created)
        > timedelta(minutes=2)
    ):
        raise manual.Blocked("주문 시간·가격·수량 확인 필요")
    order.broker_id = ref
    record(order, row)
    order.status = "ACCEPTED"
    order.detail = "사용자 대사 완료"
    order.save()
