"""Revalue all symbols and pending buys in KRW. Missing inputs block entry."""

from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core import toss
from risk import exposure_error

from . import ledger, manual
from .models import AccountRisk, AutoRun, ManualOrder


def account_check(run, order):
    seq = run.account_seq
    fx = toss.read("exchange-rate", baseCurrency="USD", quoteCurrency="KRW")
    rate = Decimal(fx["rate"])
    if (
        fx["baseCurrency"] != "USD"
        or fx["quoteCurrency"] != "KRW"
        or rate <= 0
        or not datetime.fromisoformat(fx["validFrom"])
        <= timezone.now()
        < datetime.fromisoformat(fx["validUntil"])
    ):
        raise manual.Blocked("환율 확인 필요")
    rates = {"KRW": Decimal(1), "USD": rate}
    holdings = toss.read("holdings", seq)
    market = 0
    for item in holdings["items"]:
        item["marketValue"]["amount"] = (
            Decimal(item["marketValue"]["amount"]) * rates[item["currency"]]
        )
        market += item["marketValue"]["amount"]
    nav = market + sum(
        manual.available(seq, "", "BUY", c) * factor for c, factor in rates.items()
    )
    daily = holdings["dailyProfitLoss"]["amount"]
    pnl = Decimal(daily["krw"]) + rate * Decimal(daily.get("usd") or "0")
    pending = list(ledger.pages(seq, "OPEN"))
    for row in pending:
        if row.get("price"):
            row["price"] = Decimal(row["price"]) * rates[row["currency"]]
    # Include confirmed fills across runs. Unknown execution is never treated as flat.
    basis = {}
    streak = 0
    realized = 0
    for o in ManualOrder.objects.filter(
        account_seq=seq, status="ACCEPTED", run__isnull=False
    ).order_by("created"):
        event = o.history.last()
        if not event or event.status not in ledger.CLOSED:
            raise manual.Blocked("계좌 체결 원장 확인 필요")
        if not event.filled:
            continue
        e = event.execution
        cost = Decimal(e["commission"]) + Decimal(e["tax"])
        qty = event.filled
        value = Decimal(e["filledAmount"])
        key = (o.run_id, o.symbol)
        n, v = basis.get(key, (0, Decimal(0)))
        if o.side == "BUY":
            basis[key] = n + qty, v + value + cost
        else:
            if n < qty:
                raise manual.Blocked("매입 원가 확인 필요")
            gain = value - cost - v * qty / n
            streak = streak + 1 if gain < 0 else 0
            if (
                timezone.localdate(datetime.fromisoformat(e["filledAt"]))
                == timezone.localdate()
            ):
                realized += min(0, gain) * rates[o.currency]
            basis[key] = n - qty, v * (n - qty) / n
    with transaction.atomic():
        state, _ = AccountRisk.objects.select_for_update().get_or_create(
            account_seq=seq, defaults={"peak": nav}
        )
        state.peak = max(nav, state.peak)
        state.save()
    if nav <= 0:
        raise manual.Blocked("계좌 평가 확인 필요")
    for other in AutoRun.objects.filter(
        active=True, account_seq=seq, review__isnull=False
    ):
        policy = other.snapshot["accountRisk"]
        if pnl + realized <= -Decimal(str(policy["dailyLoss"])):
            raise manual.Blocked("일일 손실 한도")
        error = exposure_error(
            policy,
            holdings,
            pending,
            order.symbol,
            order.price * order.quantity * rates[order.currency],
            streak,
            100 * (1 - nav / state.peak),
        )
        if error:
            raise manual.Blocked(error)
