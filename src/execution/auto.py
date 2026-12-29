"""Evaluate closed daily bars. Only newly reserved orders can be dispatched."""

from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from core import toss

from . import guards, ledger, managed, manual
from .models import AutoRun, ManualOrder, ProtectiveOrder


def session(currency):
    region, zone = (
        ("KR", "Asia/Seoul") if currency == "KRW" else ("US", "America/New_York")
    )
    now = timezone.now()
    day = now.astimezone(ZoneInfo(zone)).date().isoformat()
    key = f"session:{region}:{day}"
    calendar = cache.get(key)
    if calendar is None:
        calendar = toss.read("market-calendar/" + region, date=day)
        cache.set(key, calendar, 300)
    today = calendar["today"]
    hours = (today.get("integrated") or {} if region == "KR" else today).get(
        "regularMarket"
    )
    if today["date"] != day or not hours:
        return None
    start = datetime.fromisoformat(hours["startTime"])
    end = datetime.fromisoformat(
        hours.get("singlePriceAuctionStartTime") or hours["endTime"]
    )
    if start <= now < end - timedelta(seconds=60):
        return day, calendar["previousBusinessDay"]["date"], start
    return None


def fresh(quote, start):
    if not quote.get("timestamp"):
        raise manual.Blocked("시세 시각 확인 필요")
    when = datetime.fromisoformat(quote["timestamp"])
    if when < start or not -timedelta(seconds=5) <= timezone.now() - when <= timedelta(
        minutes=2
    ):
        raise manual.Blocked("시세 지연")


def allowed(run, purpose):
    if not run.active:
        return False
    if purpose in ("TAKE", "EXIT"):
        return timezone.now() < (run.protection_until or run.expires)
    return not run.paused and timezone.now() < run.expires


def verify(order, quote):
    run = AutoRun.objects.get(pk=order.run_id)
    if run.snapshot["rules"].get("risk"):
        managed.verify(run, order, quote)
        run.refresh_from_db()
    if run.review_id and order.side == "BUY":
        from .account_limits import account_check

        account_check(run, order)
        run.refresh_from_db()
    window = session(order.currency)
    if (
        not settings.AUTO_ORDERS
        or not allowed(run, order.purpose)
        or not window
        or window[0] != order.signal_date.isoformat()
    ):
        raise manual.Blocked("자동 실행 중지 또는 장 종료")
    fresh(quote, window[2])


def note(run, symbol, message):
    if run.notes.get(symbol) != message:
        run.notes[symbol] = message
        AutoRun.objects.filter(pk=run.pk, active=True).update(notes=run.notes)


@transaction.atomic
def reserve(run, stock, day, side, price, quantity=None, purpose="SIGNAL"):
    manual.lock_owner(
        run.strategy.user,
        run.account_seq,
        stock["symbol"],
        purpose in ("TAKE", "EXIT") and side == "SELL",
    )
    run = AutoRun.objects.select_for_update().get(pk=run.pk)
    symbol, currency = stock["symbol"], stock["currency"]
    limits = run.snapshot["limits"]
    config = run.snapshot["rules"].get("risk")
    if (
        side == "BUY"
        and ProtectiveOrder.objects.filter(
            run__account_seq=run.account_seq,
            status__in=["SENDING", "UNKNOWN", "CANCELING", "CHECK", "REGISTERED"],
        ).exists()
    ):
        raise manual.Blocked("계좌 보호주문 대사 필요")
    if quantity is None:
        quantity = limits["quantity"]
    today = ManualOrder.objects.filter(
        account_seq=run.account_seq, symbol=symbol, signal_date=day
    )
    if purpose == "SIGNAL":
        if today.exists():
            raise manual.Blocked("오늘 일반 주문 종료")
    elif (
        not config
        or side != "SELL"
        or purpose not in ("TAKE", "EXIT")
        or today.filter(purpose=purpose).exists()
    ):
        raise manual.Blocked("추가 주문 불가")
    if (
        config
        and side == "BUY"
        and price > 0
        and quantity > managed.buy_limit(run, stock, price)
    ):
        raise manual.Blocked("종목 한도 초과")
    if not 1 <= quantity <= limits["quantity"]:
        raise manual.Blocked("회당 수량 한도 초과")
    if (
        not settings.AUTO_ORDERS
        or not allowed(run, purpose)
        or stock not in run.snapshot["targets"]
        or side not in ("BUY", "SELL")
        or limits["side"] not in (side, "BOTH")
    ):
        raise manual.Blocked("실행 범위 밖")
    total = Decimal(run.spent.get(currency, "0")) + (
        price * quantity if side == "BUY" else 0
    )
    if price <= 0 or (side == "BUY" and total > Decimal(str(limits[currency]))):
        raise manual.Blocked("누적 한도 부족")
    order = ManualOrder.objects.create(
        user=run.strategy.user,
        run=run,
        signal_date=day,
        purpose=purpose,
        account_seq=run.account_seq,
        suffix=run.suffix,
        symbol=symbol,
        name=stock["name"],
        side=side,
        quantity=quantity,
        price=price,
        currency=currency,
        status="QUEUED",
        rationale={"EXIT": "손절·추적 매도", "TAKE": "분할 익절"}.get(
            purpose, "전일 확정 신호 · " + run.strategy.name
        ),
    )
    if side == "BUY":
        run.spent[currency] = str(total)
        run.save(update_fields=["spent"])
    return order.pk


def evaluate(run, stock):
    symbol = stock["symbol"]
    window = session(stock["currency"])
    if not window:
        if run.review_id:
            guards.sync(run, stock)
            if run.orders.filter(symbol=symbol, status="ACCEPTED").exists():
                ledger.book(run, stock)
        return "정규장 대기"
    day, previous, start = window
    prior = ManualOrder.objects.filter(
        account_seq=run.account_seq, symbol=symbol, signal_date=day
    ).first()
    if prior and not run.snapshot["rules"].get("risk"):
        return "오늘 처리 · " + prior.status
    rules = run.snapshot["rules"]
    if not rules.get("risk"):
        raise manual.Blocked("위험 관리 재승인 필요")
    current = toss.read("stocks", symbols=symbol)[0]
    if current["status"] != "ACTIVE" or any(
        current[k] != stock[k] for k in ("symbol", "currency", "market", "isinCode")
    ):
        raise manual.Blocked("종목 정보 변경")
    quote = toss.read("prices", symbols=symbol)[0]
    if quote["symbol"] != symbol or quote["currency"] != stock["currency"]:
        raise manual.Blocked("시세 불일치")
    fresh(quote, start)
    price = Decimal(quote["lastPrice"])
    if stock["currency"] == "USD" and price >= 1 and price != round(price, 2):
        price = round(price, 2)
    if price != round(price, 4):
        raise manual.Blocked("호가 확인 필요")
    if price <= 0:
        raise manual.Blocked("시세 확인 필요")
    side, qty, purpose, label = managed.plan(run, stock, day, previous, price)
    pk = reserve(run, stock, day, side, price, qty, purpose)
    manual.dispatch(pk)
    order = ManualOrder.objects.get(pk=pk)
    if run.review_id and order.status == "ACCEPTED":
        managed.protect_fill(run, stock, price)
    return label + " · " + order.status


def cycle():
    now = timezone.now()
    ledger.expire_stale()
    AutoRun.objects.filter(
        active=True, protection_until__isnull=False, protection_until__lte=now
    ).update(active=False, reason="보호 종료 · 잔여 주문 확인 필요")
    AutoRun.objects.filter(
        active=True, protection_until__isnull=True, expires__lte=now
    ).update(active=False, reason="기간 종료")
    for run in AutoRun.objects.filter(active=True).select_related("strategy__user"):
        user = run.strategy.user
        if not user.is_active or not toss.owner(user):
            AutoRun.objects.filter(pk=run.pk).update(
                active=False, reason="계정 확인 필요"
            )
            continue
        for stock in run.snapshot["targets"]:
            if not AutoRun.objects.filter(pk=run.pk, active=True).exists():
                break
            try:
                message = evaluate(run, stock)
            except manual.Waiting as exc:
                message = str(exc)
            except manual.Blocked as exc:
                message = str(exc)
                ledger.alert(run, stock["symbol"] + " · " + message)
            except Exception:  # noqa: BLE001
                message = "자료 또는 주문 상태 확인 필요"
                ledger.alert(run, stock["symbol"] + " · " + message)
            note(run, stock["symbol"], message)
