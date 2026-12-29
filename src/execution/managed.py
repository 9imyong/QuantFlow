"""Reconcile only this run's closed fills before sizing any protected order."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from core import protection, signals, toss

from . import guards, ledger, manual
from .models import AutoRun, ManualOrder


def reconcile(run, stock, exclude=None):
    return ledger.book(run, stock, exclude)


def buy_limit(run, stock, price):
    limits = run.snapshot["limits"]
    cap = (
        Decimal(str(limits[stock["currency"]]))
        * run.snapshot["rules"]["risk"]["cap"]
        / 100
    )
    return min(limits["quantity"], int(cap // price))


def plan(run, stock, day, previous, price):
    symbol = stock["symbol"]
    rules = run.snapshot["rules"]
    config = rules["risk"]
    if run.review_id:
        guards.sync(run, stock)
    units, entry, key, taken, last_sell = ledger.book(run, stock, observed=price)
    if units:
        high = max(entry, price, Decimal(run.peaks.get(key, "0")))
        if run.peaks.get(key) != str(high):
            run.peaks[key] = str(high)
            AutoRun.objects.filter(pk=run.pk, active=True).update(peaks=run.peaks)
        reason = protection.trigger(config, entry, high, price, taken)
        if run.review_id:
            if reason and reason != "익절":
                raise manual.Blocked("브로커 손절 발동 확인 필요")
            guards.maintain(run, stock, units, entry, high, price)
        if reason == "익절":
            qty = max(1, units * config["fraction"] // 100)
            return "SELL", qty, "TAKE", reason
        if reason:
            return "SELL", units, "EXIT", reason
    elif last_sell and timezone.now() < last_sell + timedelta(
        minutes=config["cooldown"]
    ):
        raise manual.Waiting("재매수 대기")
    if run.paused or run.expires <= timezone.now():
        raise manual.Waiting("보호 전용 · 신규 신호 중지")
    if ManualOrder.objects.filter(
        account_seq=run.account_seq, symbol=symbol, signal_date=day
    ).exists():
        raise manual.Waiting("오늘 일반 주문 종료 · 가격 조건 감시")
    side = signals.daily_decision(signals.series(stock, rules, previous), rules, day)
    if side == "SELL" and units:
        return side, units, "SIGNAL", "전략 매도"
    if side == "BUY" and not units:
        if run.review_id and list(
            ledger.pages(run.account_seq, "OPEN", symbol, "conditional-orders")
        ):
            raise manual.Blocked("다른 조건주문 확인 필요")
        if guards.active(run, symbol):
            raise manual.Blocked("기존 보호 주문 확인 필요")
        qty = buy_limit(run, stock, price)
        if not qty:
            raise manual.Waiting("종목별 한도 내 매수 가능 수량 없음")
        return side, qty, "SIGNAL", "전략 매수"
    raise manual.Waiting("가격 조건 감시" if units else "매수 대기")


def verify(run, order, quote):
    stock = next(s for s in run.snapshot["targets"] if s["symbol"] == order.symbol)
    units, entry, key, taken, last_sell = reconcile(run, stock, order.pk)
    config = run.snapshot["rules"]["risk"]
    if order.side == "BUY":
        if (
            units
            or order.quantity > buy_limit(run, stock, order.price)
            or (
                last_sell
                and timezone.now() < last_sell + timedelta(minutes=config["cooldown"])
            )
        ):
            raise manual.Blocked("매수 조건 변경")
        return
    qty = units
    if order.purpose != "SIGNAL":
        reason = protection.trigger(
            config, entry, Decimal(run.peaks[key]), Decimal(quote["lastPrice"]), taken
        )
        if not reason or (reason == "익절") != (order.purpose == "TAKE"):
            raise manual.Blocked("위험 관리 조건 변경")
        if reason == "익절":
            qty = max(1, units * config["fraction"] // 100)
    if order.quantity != qty:
        raise manual.Blocked("매도 수량 변경")


def prepare_sale(order):
    from .auto import verify

    run = order.run
    stock = next(s for s in run.snapshot["targets"] if s["symbol"] == order.symbol)
    quote = toss.read("prices", symbols=order.symbol)[0]
    if quote["symbol"] != order.symbol or quote["currency"] != order.currency:
        raise manual.Blocked("시세 불일치")
    guards.sync(run, stock)
    verify(order, quote)
    units, entry, key, _, _ = reconcile(run, stock, order.pk)
    g = guards.active(run, order.symbol)
    if not g or g.status != "WATCHING" or g.quantity != units:
        raise manual.Blocked("보호 수량 확인 필요")
    left = units - order.quantity
    guards.maintain(
        run,
        stock,
        left or units,
        entry,
        Decimal(run.peaks.get(key, str(entry))),
        Decimal(quote["lastPrice"]),
        release=not left,
        exclude=order.pk,
    )
    g = guards.active(run, order.symbol)
    if (left and (not g or g.quantity != left or g.status != "WATCHING")) or (
        not left and g
    ):
        raise manual.Blocked("보호 변경 확인 필요")


def protect_fill(run, stock, price):
    units, entry, key, _, _ = ledger.book(run, stock, observed=price)
    if units:
        high = max(entry, price, Decimal(run.peaks.get(key, "0")))
        guards.maintain(run, stock, units, entry, high, price)
