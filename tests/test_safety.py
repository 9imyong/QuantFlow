import io
import json
from datetime import timedelta
from decimal import Decimal
from urllib.error import HTTPError

import pytest
from django.utils import timezone

from core import signals
from execution import auto, manual
from execution.models import AutoRun, RuleSet

pytestmark = pytest.mark.django_db(transaction=True)
RISK = {"stop": 3, "take": 8, "fraction": 50, "trail": 3, "cooldown": 1440, "cap": 10}
COND = {"metric": "marketAcceleration", "op": "gt", "period": 2, "value": 0}
RULES = {
    "buy": [COND],
    "sell": [{**COND, "op": "lt"}],
    "buyJoin": "all",
    "sellJoin": "any",
    "days": 30,
    "fee": "0.1",
    "target": "1",
    "loss": "10",
}


class Broker:
    """지정가 매도는 현재가 이하일 때만, 매수는 현재가 이상일 때만 체결."""

    def __init__(self, symbols, price=100, cash=100000):
        self.price = {s: Decimal(price) for s in symbols}
        self.held = {s: Decimal(0) for s in symbols}
        self.cash, self.orders, self.sent = Decimal(cash), [], []
        self.fail, self.calls, self.skew, self.auto_fill = {}, [], timedelta(0), True
        self.stamp_none = False
        self.response = None

    def stock(self, s):
        return {
            "symbol": s,
            "isinCode": s,
            "name": s,
            "market": "NASDAQ",
            "status": "ACTIVE",
            "currency": "USD",
        }

    def read(self, key, *args, **kw):
        self.calls.append(key)
        if self.fail.get(key, 0) > 0:
            self.fail[key] -= 1
            raise HTTPError(
                "https://x", 429, "rate-limit-exceeded", {}, io.BytesIO(b"{}")
            )
        if key == "accounts":
            return [
                {"accountType": "BROKERAGE", "accountNo": "00001234", "accountSeq": 42}
            ]
        if key == "stocks":
            return [self.stock(s) for s in kw["symbols"].split(",")]
        if key == "prices":
            s = kw["symbols"]
            return [
                {
                    "symbol": s,
                    "currency": "USD",
                    "lastPrice": str(self.price[s]),
                    "timestamp": None
                    if self.stamp_none
                    else (timezone.now() + self.skew).isoformat(),
                }
            ]
        if key == "holdings":
            s = kw.get("symbol")
            return {
                "items": [
                    {"symbol": k, "quantity": str(v)}
                    for k, v in self.held.items()
                    if v and s in (None, k)
                ]
            }
        if key == "buying-power":
            return {"currency": "USD", "cashBuyingPower": str(self.cash)}
        if key == "sellable-quantity":
            s = kw["symbol"]
            locked = sum(
                o["quantity"]
                for o in self.orders
                if o["symbol"] == s and o["side"] == "SELL" and o["status"] == "PENDING"
            )
            return {"sellableQuantity": str(self.held[s] - locked)}
        if key == "orders":
            group = (
                ("PENDING",)
                if kw["status"] == "OPEN"
                else ("FILLED", "CANCELED", "REJECTED", "REPLACED", "PARTIAL_FILLED")
            )
            return {
                "orders": [
                    o
                    for o in self.orders
                    if o["status"] in group and kw.get("symbol") in (None, o["symbol"])
                ]
            }
        raise AssertionError(key)

    def place(self, body):
        o = {
            "orderId": f"o{len(self.orders) + 1}",
            "symbol": body["symbol"],
            "currency": "USD",
            "side": body["side"],
            "price": Decimal(body["price"]),
            "quantity": Decimal(body["quantity"]),
            "status": "PENDING",
            "execution": {
                "filledQuantity": "0",
                "averageFilledPrice": None,
                "filledAt": None,
            },
        }
        self.orders.append(o)
        self.sent.append(
            (o["side"], int(o["quantity"]), str(o["price"]), body["symbol"])
        )
        if self.auto_fill:
            self.match()
        return o["orderId"]

    def match(self):
        for o in self.orders:
            p = self.price[o["symbol"]]
            if o["status"] == "PENDING" and (
                p <= o["price"] if o["side"] == "BUY" else p >= o["price"]
            ):
                q, sign = o["quantity"], 1 if o["side"] == "BUY" else -1
                o.update(
                    status="FILLED",
                    execution={
                        "filledQuantity": str(q),
                        "averageFilledPrice": str(p),
                        "filledAt": timezone.now().isoformat(),
                    },
                )
                self.held[o["symbol"]] += sign * q
                self.cash -= sign * q * p


@pytest.fixture
def lab(settings, monkeypatch, django_user_model):
    settings.AUTO_ORDERS = settings.MANUAL_ORDERS = True
    user = django_user_model.objects.create_user("owner", password="fixture")
    state = {"signal": {}, "day": "2026-12-29"}

    def build(symbols, risk=RISK, limits=None, price=100, duration=1):
        b = Broker(symbols, price)
        monkeypatch.setattr(manual.toss, "owner", lambda u: True)
        monkeypatch.setattr(manual.toss, "token", lambda *a: "dummy")
        monkeypatch.setattr(manual.toss, "read", b.read)
        monkeypatch.setattr(
            auto,
            "session",
            lambda c: (state["day"], "prev", timezone.now() - timedelta(hours=1)),
        )
        monkeypatch.setattr(
            signals,
            "series",
            lambda stock, *a: [(i, 1, 1, 100) for i in range(40)] + [stock["symbol"]],
        )
        monkeypatch.setattr(
            signals,
            "decision",
            lambda rows, rules: state["signal"].get(rows[-1], "HOLD"),
        )

        class Wire:
            def __init__(self, *a, **k):
                pass

            def request(self, m, path, body, headers):
                self.body = json.loads(body)

            def getresponse(self):
                if isinstance(b.response, Exception):
                    raise b.response
                status, payload = b.response or (200, None)
                r = type("R", (), {})()
                r.status = status
                data = (
                    payload
                    if payload is not None
                    else {"result": {"orderId": b.place(self.body)}}
                )
                r.read = lambda: json.dumps(data).encode()
                return r

            def close(self):
                pass

        monkeypatch.setattr(manual, "HTTPSConnection", Wire)
        return b

    def run(
        b,
        symbols,
        risk=RISK,
        side="BOTH",
        quantity=10000,
        usd=10000,
        name="s",
        hours=24,
    ):
        rs = RuleSet.objects.create(
            user=user, name=name, rules={**RULES, **({"risk": risk} if risk else {})}
        )
        return AutoRun.objects.create(
            strategy=rs,
            revision=1,
            active=True,
            account_seq=42,
            suffix="1234",
            expires=timezone.now() + timedelta(hours=hours),
            snapshot={
                "rules": rs.rules,
                "symbols": symbols,
                "targets": [b.stock(s) for s in symbols],
                "limits": {
                    "index": 0,
                    "suffix": "1234",
                    "side": side,
                    "quantity": quantity,
                    "duration": 1,
                    "KRW": 0,
                    "USD": usd,
                },
            },
        )

    build.run, build.state, build.user = run, state, user
    return build


def filled(lab, symbols=("AAPL",)):
    b = lab(symbols)
    run = lab.run(b, list(symbols))
    lab.state["signal"] = dict.fromkeys(symbols, "BUY")
    auto.cycle()
    assert len(b.sent) == len(symbols)
    return b, run


def test_s01_budget_does_not_block_all_ten_exits(lab):
    symbols = [f"S{i}" for i in range(10)]
    b, run = filled(lab, symbols)
    for s in symbols:
        b.price[s] = Decimal(90)
    auto.cycle()
    auto.cycle()
    run.refresh_from_db()
    assert run.spent == {"USD": "10000"}
    assert len(b.sent) == 20 and not any(b.held.values())


@pytest.mark.parametrize("first", [96, 110])
def test_s02_s03_open_sell_no_double_sale(lab, first):
    b, run = filled(lab)
    b.price["AAPL"] = Decimal(first)
    b.auto_fill = False
    auto.cycle()
    b.price["AAPL"] = Decimal(85)
    auto.cycle()
    run.refresh_from_db()
    assert len(b.sent) == 2 and run.paused
    assert "미체결" in run.notes["AAPL"]


@pytest.mark.parametrize("status", ["CANCELED", "REJECTED", "REPLACED"])
def test_s04_partial_terminal_quantity(lab, status):
    b, _run = filled(lab)
    b.orders[0].update(status=status)
    b.orders[0]["execution"]["filledQuantity"] = "4"
    b.held["AAPL"] = Decimal(4)
    b.price["AAPL"] = Decimal(95)
    auto.cycle()
    assert b.sent[-1][:2] == ("SELL", 4)


def test_s05_s06_isolated_failure(lab):
    b, run = filled(lab, ["A", "B"])
    b.price.update(A=Decimal(89), B=Decimal(90))
    b.fail["accounts"] = 1
    auto.cycle()
    run.refresh_from_db()
    assert b.held["B"] == 0 and b.held["A"] == 10
    assert run.active and run.paused


@pytest.mark.parametrize("status", ["SENDING", "QUEUED", "UNKNOWN"])
def test_s07_unknown_never_retried_other_exit_allowed(lab, status):
    from execution.models import ManualOrder

    b, _run = filled(lab, ["A", "B"])
    ManualOrder.objects.filter(symbol="A").update(
        status=status, updated=timezone.now() - timedelta(minutes=4)
    )
    b.price.update(A=Decimal(90), B=Decimal(90))
    auto.cycle()
    auto.cycle()
    assert b.held["A"] == 10 and b.held["B"] == 0 and len(b.sent) == 3
    assert ManualOrder.objects.get(symbol="A").status == "UNKNOWN"


@pytest.mark.parametrize("extra", [True, False])
def test_s09_no_silent_extension(lab, extra):
    b, run = filled(lab)
    run.expires = timezone.now() - timedelta(hours=1)
    if extra:
        run.protection_until = timezone.now() + timedelta(hours=1)
    run.save()
    b.price["AAPL"] = Decimal(90)
    auto.cycle()
    assert b.held["AAPL"] == (0 if extra else 10)


def test_s10_external_holding_is_never_sold(lab):
    b, _run = filled(lab)
    b.held["AAPL"] += 1
    b.price["AAPL"] = Decimal(90)
    auto.cycle()
    assert len(b.sent) == 1


def test_s11_quote_skew_and_missing_time(lab):
    b, _run = filled(lab)
    b.price["AAPL"] = Decimal(90)
    b.stamp_none = True
    auto.cycle()
    assert len(b.sent) == 1
    b.stamp_none = False
    b.skew = timedelta(seconds=3)
    auto.cycle()
    assert len(b.sent) == 2


def test_s12_s13_legacy_no_risk_does_not_sell_manual(lab):
    b = lab(["A"])
    lab.run(b, ["A"], risk=None)
    b.held["A"] = 10
    lab.state["signal"] = {"A": "SELL"}
    auto.cycle()
    assert not b.sent


def test_native_modify_id_and_timeout(lab, monkeypatch):
    from core import reviews
    from execution import guards
    from execution.models import Experiment

    b, run = filled(lab)
    run.review = Experiment.objects.create(
        version=reviews.version(run.strategy), policy={}, market="US", symbols=["AAPL"]
    )
    run.protection_until = timezone.now() + timedelta(days=2)
    run.snapshot["limits"]["protectionEnd"] = run.protection_until.date().isoformat()
    run.snapshot["replaceConfirmed"] = True
    run.save()
    stock = run.snapshot["targets"][0]
    calls = []

    def write(run, method, path, body):
        calls.append(body)
        if len(calls) == 3:
            raise TimeoutError
        return f"ID{len(calls)}"

    def read(key, *args, **kw):
        if key == "conditional-orders":
            return {"conditionalOrders": []}
        if key.startswith("conditional-orders/"):
            return {
                **calls[-1],
                "conditionalOrderId": key.split("/")[1],
                "symbol": "AAPL",
                "status": "WATCHING",
                "first": {**calls[-1]["first"], "status": "WATCHING"},
            }
        return b.read(key, *args, **kw)

    monkeypatch.setattr(manual.toss, "read", read)
    monkeypatch.setattr(guards, "write", write)
    for price in (100, 104, 106, 106):
        with pytest.raises(manual.Blocked):
            guards.maintain(
                run, stock, 10, Decimal(100), Decimal(price), Decimal(price)
            )
    g = run.guards.get()
    assert g.status == "UNKNOWN" and g.broker_id == "ID2"
    assert len(calls) == 3 and calls[0]["orderType"] == "MARKET"
    assert calls[0]["first"]["triggerPrice"] == "97.00"


def test_cancel_open_take_once_then_reconcile(lab, monkeypatch):
    from core import reviews
    from execution import guards, ledger
    from execution.models import Experiment

    b, run = filled(lab)
    b.auto_fill = False
    b.price["AAPL"] = Decimal(108)
    auto.cycle()
    take = run.orders.get(purpose="TAKE")
    run.orders.filter(pk=take.pk).update(created=timezone.now() - timedelta(seconds=70))
    run.review = Experiment.objects.create(
        version=reviews.version(run.strategy), policy={}, market="US", symbols=["AAPL"]
    )
    run.protection_until = timezone.now() + timedelta(days=1)
    run.snapshot["replaceConfirmed"] = True
    run.save()
    calls = []
    monkeypatch.setattr(guards, "write", lambda r, m, path, body: calls.append(path))
    for _ in range(2):
        with pytest.raises(manual.Blocked, match="취소"):
            ledger.book(run, b.stock("AAPL"))
    assert calls == ["orders/o2/cancel"]
    b.orders[1]["status"] = "CANCELED"
    assert ledger.book(run, b.stock("AAPL"))[0] == 10


def test_watchdog_expired_heartbeat(lab):
    from execution.management.commands.watch_signals import check
    from execution.models import Monitor

    _, run = filled(lab)
    Monitor.objects.create(key="live")
    check()
    run.refresh_from_db()
    assert not run.paused
    Monitor.objects.filter(pk="live").update(
        updated=timezone.now() - timedelta(seconds=130)
    )
    check()
    run.refresh_from_db()
    assert run.paused and run.active


def test_guards_stop_and_account_limits(lab):
    from risk import exposure_error, protection_error

    b, run = filled(lab)
    assert protection_error(run, b.stock("AAPL"), 10, 90, 100)
    p = {"exposure": 1000, "consecutive": 2, "drawdown": 10, "positions": 2}
    h = {"items": [{"symbol": "B", "marketValue": {"amount": "501"}}]}
    assert exposure_error(p, h, [], "A", 500, 0, 0)
    assert not exposure_error(p, h, [], "A", 499, 0, 0)
    assert exposure_error(p, h, [], "A", 1, 2, 0)
    assert exposure_error(p, h, [], "A", 1, 0, 10)


def test_manual_reconcile_matches_only_verified_broker_row(lab):
    from execution import ledger

    b, run = filled(lab)
    o = run.orders.get()
    ref = o.broker_id
    run.orders.update(status="UNKNOWN", broker_id="")
    b.orders[0].update(orderType="LIMIT", orderedAt=o.created.isoformat())
    with pytest.raises(manual.Blocked):
        ledger.resolve(lab.user, o.pk, "wrong")
    ledger.resolve(lab.user, o.pk, ref)
    o.refresh_from_db()
    assert o.status == "ACCEPTED" and o.broker_id == ref and len(b.sent) == 1
