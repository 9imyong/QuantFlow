from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from core import signals
from execution import auto, manual
from execution.models import AutoRun, ManualOrder

pytestmark = pytest.mark.django_db(transaction=True)
URL = "/api/rulesets"
condition = {"metric": "marketAcceleration", "op": "gt", "period": 2, "value": 0}
rules = {
    "buy": [condition],
    "sell": [{**condition, "op": "lt"}],
    "buyJoin": "all",
    "sellJoin": "any",
    "days": 30,
    "fee": "0.1",
    "target": "1",
    "loss": "10",
}


def test_acceleration():
    rows = [(i, 1, 1, v) for i, v in enumerate([100, 100, 110, 110, 130])]
    assert signals.decision(rows, rules) == "BUY"
    assert signals.decision(rows, {**rules, "sell": [condition]}) == "HOLD"
    assert signals.decision(rows[:-1] + [(4, 1, 1, 105)], rules) == "SELL"


@pytest.fixture
def desk(settings, monkeypatch, django_user_model):
    settings.AUTO_ORDERS = settings.MANUAL_ORDERS = True
    api = APIClient()
    api.force_login(django_user_model.objects.create_user("owner", password="fixture"))
    now = timezone.now()
    stocks = [
        {
            "symbol": x,
            "isinCode": x,
            "name": x,
            "market": "NASDAQ",
            "status": "ACTIVE",
            "currency": "USD",
        }
        for x in ("AAPL", "MSFT")
    ]
    data = {
        "accounts": [
            {"accountType": "BROKERAGE", "accountNo": "00001234", "accountSeq": 42}
        ],
        "stocks": stocks,
        "prices": [
            {
                "symbol": "AAPL",
                "currency": "USD",
                "lastPrice": "100",
                "timestamp": now.isoformat(),
            }
        ],
        "holdings": {"items": []},
        "orders": {"orders": []},
        "buying-power": {"currency": "USD", "cashBuyingPower": "1000"},
    }
    monkeypatch.setattr(manual.toss, "owner", lambda user: True)
    monkeypatch.setattr(manual.toss, "token", lambda: "dummy")
    monkeypatch.setattr(
        manual.toss,
        "read",
        lambda key, *args, **kwargs: (
            {"currency": "KRW", "cashBuyingPower": "0"}
            if key == "buying-power" and kwargs.get("currency") == "KRW"
            else data[key]
        ),
    )
    wire = Mock()
    wire.return_value.getresponse.return_value.status = 200
    wire.return_value.getresponse.return_value.read.return_value = (
        b'{"result":{"orderId":"dummy"}}'
    )
    monkeypatch.setattr(manual, "HTTPSConnection", wire)
    monkeypatch.setattr(
        auto,
        "session",
        lambda currency: (
            now.date().isoformat(),
            "yesterday",
            now - timedelta(hours=1),
        ),
    )
    monkeypatch.setattr(
        signals,
        "daily",
        lambda *args: {
            str(i): (100 + i * i, 100 + i * i)
            if args[0] != "SPY"
            else (1000000 + i**3, 1000000 + i**3)
            for i in range(10, 52)
        },
    )

    def post(**body):
        return api.post(URL, body, secure=True, format="json")

    assert post(action="create", rules=rules, name="시장").status_code == 200
    result = post(
        action="backtest",
        id=api.get(URL, secure=True).json()["strategies"][0]["id"],
        revision=1,
        symbols=["AAPL", "MSFT"],
    ).json()["strategies"][0]
    assert result["tests"]["AAPL"]["eligible"]
    assert result["run"] is None
    payload = {
        "action": "enable",
        "id": result["id"],
        "revision": 2,
        "symbols": ["AAPL"],
        "confirmed": True,
        "password": "fixture",
        "limits": {
            "index": 0,
            "suffix": "1234",
            "quantity": 1,
            "duration": 1,
            "side": "BUY",
            "KRW": 0,
            "USD": 100,
        },
    }
    monkeypatch.setattr(
        signals, "series", lambda *args: [(i, 1, 1, 100 + i * i) for i in range(6)]
    )
    return post, payload, wire.return_value.request, data


def reviewed(body, data):
    from core import reviews
    from execution.models import Experiment, Monitor, RuleSet

    row = RuleSet.objects.get()
    row.rules["risk"] = {**RISK, "cap": 100}
    row.save()
    now = timezone.now()
    exp = Experiment.objects.create(
        version=reviews.version(row),
        market="US",
        symbols=["AAPL"],
        policy={"model": "custom"},
        result={"passed": True},
        status="REVIEWED",
        reviewed=now,
        safety={k: True for k in reviews.CHECKS},
    )
    Monitor.objects.create(key="live")
    body.update(
        experiment=exp.pk,
        riskConfirmed=True,
        replaceConfirmed=True,
        accountRisk={
            "exposure": 10000000,
            "dailyLoss": 50000,
            "consecutive": 2,
            "drawdown": 10,
            "positions": 3,
        },
    )
    body["limits"].update(
        side="BOTH", protectionEnd=(now + timedelta(days=5)).date().isoformat()
    )
    data.update(
        {
            "exchange-rate": {
                "rate": "1400",
                "baseCurrency": "USD",
                "quoteCurrency": "KRW",
                "validFrom": (now - timedelta(days=1)).isoformat(),
                "validUntil": (now + timedelta(days=1)).isoformat(),
            },
            "conditional-orders": {"conditionalOrders": []},
        }
    )
    data["holdings"]["dailyProfitLoss"] = {"amount": {"krw": "0", "usd": "0"}}


def test_opt_in(desk, settings):
    post, body, wire, data = desk
    assert post(**body).status_code == 409
    reviewed(body, data)
    assert post(**{**body, "confirmed": False}).status_code == 409
    assert post(**{**body, "password": "wrong"}).status_code == 409
    assert post(**{**body, "symbols": ["OTHER"]}).status_code == 409
    settings.AUTO_ORDERS = False
    assert post(**body).status_code == 409
    settings.AUTO_ORDERS = True
    assert not AutoRun.objects.exists()
    assert post(**body).status_code == 200
    assert post(**body).status_code == 409
    run = AutoRun.objects.get()
    with pytest.raises(manual.Blocked):
        auto.reserve(run, run.snapshot["targets"][0], "2026-01-01", "BUY", Decimal(101))
    data["holdings"]["items"] = [{"symbol": "AAPL", "quantity": "1"}]
    auto.cycle()
    assert not wire.called
    data["holdings"]["items"] = []
    auto.cycle()
    auto.cycle()
    assert wire.call_count == 1, (
        AutoRun.objects.get().notes,
        list(ManualOrder.objects.values_list("detail", flat=True)),
    )
    assert ManualOrder.objects.get().status == "ACCEPTED"
    run.refresh_from_db()
    assert run.spent == {"USD": "100"}
    assert post(action="stop", id=body["id"], revision=3).status_code == 200
    assert not AutoRun.objects.get().active


def test_unknown_stops(desk):
    post, body, wire, data = desk
    reviewed(body, data)
    wire.side_effect = TimeoutError
    assert post(**body).status_code == 200
    auto.cycle()
    auto.cycle()
    assert wire.call_count == 1, (
        AutoRun.objects.get().notes,
        list(ManualOrder.objects.values_list("detail", flat=True)),
    )
    assert ManualOrder.objects.get().status == "UNKNOWN"
    assert AutoRun.objects.get().paused


def test_stale_and_stop_all(desk):
    post, body, wire, data = desk
    reviewed(body, data)
    assert post(**body).status_code == 200
    data["prices"][0]["timestamp"] = (timezone.now() - timedelta(minutes=5)).isoformat()
    auto.cycle()
    assert not ManualOrder.objects.exists()
    assert post(action="stopAll").status_code == 200
    assert not AutoRun.objects.get().active
    assert not wire.called


def test_sell_only_with_position(desk, monkeypatch):
    post, body, wire, data = desk
    reviewed(body, data)
    body["limits"]["side"] = "SELL"
    assert post(**body).status_code == 409
    auto.cycle()
    assert not wire.called
    monkeypatch.setattr(signals, "decision", lambda *args: "SELL")
    auto.cycle()
    assert not wire.called
    data["holdings"]["items"] = [{"symbol": "AAPL", "quantity": "1"}]
    data["sellable-quantity"] = {"sellableQuantity": "1"}
    auto.cycle()
    assert not wire.called and not ManualOrder.objects.exists()


def test_forward_start_stop_and_reset(desk, monkeypatch):
    from core import paper
    from execution.models import RuleSet

    post, body, wire, data = desk
    now = timezone.now()
    monkeypatch.setattr(
        paper,
        "session",
        lambda currency: ("today", "previous", now - timedelta(hours=1)),
    )
    monkeypatch.setattr(signals, "decision", lambda *args: "BUY")
    payload = {"action": "test", "id": body["id"], "revision": 2, "symbols": ["AAPL"]}
    result = post(**payload).json()["strategies"][0]
    assert result["tests"]["AAPL"]["gain"] > 0

    def position():
        return RuleSet.objects.get().paper["positions"]["AAPL"]

    assert position()["gain"] == position()["trades"] == 0
    paper.cycle()
    assert position()["gain"] == position()["trades"] == 0
    data["prices"][0]["timestamp"] = timezone.now().isoformat()
    paper.cycle()
    assert position()["trades"] == 1
    data["prices"][0].update(timestamp=timezone.now().isoformat(), lastPrice="110")
    paper.cycle()
    assert position()["gain"] == pytest.approx((1.1 / 1.001 - 1) * 100)
    payload["revision"] = 3
    assert post(**payload).status_code == 409
    assert post(action="stopTest", id=body["id"], revision=3).status_code == 200
    frozen = position()
    data["prices"][0].update(timestamp=timezone.now().isoformat(), lastPrice="120")
    paper.cycle()
    assert position() == frozen
    payload["revision"] = 4
    assert post(**payload).status_code == 200
    assert position()["gain"] == position()["trades"] == 0
    assert (
        not wire.called
        and not ManualOrder.objects.exists()
        and not AutoRun.objects.exists()
    )


def test_intraday_paper_only(desk):
    post, body, wire, _ = desk
    result = post(
        action="create", name="분봉", rules={**rules, "interval": "5m"}
    ).json()["strategies"][0]
    params = {"id": result["id"], "revision": 1, "symbols": ["AAPL"]}
    assert post(**{**body, **params}).status_code == 409
    assert post(action="backtest", **params).status_code == 409
    portfolio = post(action="test", **params).json()["strategies"][0]["paper"]
    assert portfolio["interval"] == "5m"
    assert portfolio["positions"]["AAPL"]["gain"] == 0
    assert not wire.called and not AutoRun.objects.exists()


def test_intraday_buckets(monkeypatch):
    from core import intraday

    monkeypatch.setattr(intraday.cache, "get", lambda key: None)
    monkeypatch.setattr(intraday.cache, "set", lambda *args: None)
    monkeypatch.setattr(
        intraday.toss,
        "read",
        lambda *args, **kwargs: {
            "candles": [
                {
                    "timestamp": f"1970-01-01T00:0{i}:00+00:00",
                    "closePrice": str(100 + i),
                }
                for i in [6, 5, 4, 0]
            ]
        },
    )
    assert intraday.closes("TEST", 0, 300) == {300: (300, 105)}
    assert intraday.closes("KOSPI", 0, 300, True) == {300: (300, 104)}


@pytest.mark.parametrize(
    ("peak", "exit_price", "reason"),
    [(100, 96, "손절"), (106, 102, "추적 매도"), (100, 109, "익절")],
)
def test_intraday_exits(monkeypatch, peak, exit_price, reason):
    from core import intraday, paper

    now = timezone.now()
    stock = {"symbol": "TEST"}
    pos = paper.start([stock], now, True)["positions"]["TEST"]
    monkeypatch.setattr(intraday, "signal", lambda *args: "BUY")
    for n, price in enumerate([100, peak, exit_price, 100], 1):
        intraday.advance(
            pos, stock, rules, "today", now, now.timestamp() + 300 * n, price
        )
    assert pos["exitReason"] == reason and pos["units"] == 0 and pos["trades"] == 2


RISK = {"stop": 3, "take": 8, "fraction": 50, "trail": 3, "cooldown": 60, "cap": 10}


def test_price_exit_and_cooldown():
    from core import paper, protection

    portfolio = paper.start([{"symbol": "A"}], timezone.now(), False, RISK)
    assert portfolio["weight"] == 0.1
    pos = portfolio["positions"]["A"]
    for stamp, price in enumerate([100, 108, 110]):
        protection.trade(pos, RISK, "BUY", price, stamp, 0, "today")
    assert pos["units"] == pytest.approx(0.005)
    assert pos["trades"] == 2
    protection.trade(pos, RISK, "BUY", 106, 3, 0, "today")
    assert pos["exitReason"] == "추적 매도" and pos["units"] == 0
    protection.trade(pos, RISK, "BUY", 105, 3602, 0, "today")
    assert pos["trades"] == 3
    protection.trade(pos, RISK, "BUY", 105, 3603, 0, "today")
    assert pos["trades"] == 4
    protection.trade(pos, RISK, "HOLD", 100, 3700, 0, "today")
    assert pos["units"] == 0 and pos["exitReason"] == "손절"


def test_managed_live_fills_and_daily_exception(desk, monkeypatch):
    from execution.models import RuleSet

    post, body, wire, data = desk
    row = RuleSet.objects.get()
    row.rules["risk"] = RISK
    row.save()
    body["limits"].update(quantity=10, USD=4000, side="BOTH")
    assert post(**body).status_code == 409
    body["riskConfirmed"] = True
    assert post(**body).status_code == 409
    # An existing local-only approval cannot acquire native permissions on upgrade.
    AutoRun.objects.create(
        strategy=row,
        revision=row.revision,
        active=True,
        account_seq=42,
        suffix="1234",
        expires=timezone.now() + timedelta(days=1),
        snapshot={
            "rules": row.rules,
            "symbols": ["AAPL"],
            "targets": row.targets[:1],
            "limits": body["limits"],
        },
    )
    data["buying-power"]["cashBuyingPower"] = "5000"
    data["sellable-quantity"] = {"sellableQuantity": "4"}
    closed = []

    def read(key, *args, **kwargs):
        if key == "orders" and kwargs["status"] == "CLOSED":
            return {"orders": closed}
        return data[key]

    monkeypatch.setattr(manual.toss, "read", read)
    sent = []

    def transmit(order, bearer):
        sent.append((order.side, order.quantity, order.purpose))
        return "ACCEPTED", str(len(sent)), "OK"

    monkeypatch.setattr(manual, "transmit", transmit)

    def fill(price, held):
        side, qty, _ = sent[-1]
        closed.append(
            {
                "orderId": str(len(sent)),
                "status": "FILLED",
                "symbol": "AAPL",
                "currency": "USD",
                "side": side,
                "execution": {
                    "filledQuantity": str(qty),
                    "averageFilledPrice": str(price),
                    "filledAt": timezone.now().isoformat(),
                },
            }
        )
        data["holdings"]["items"] = [{"symbol": "AAPL", "quantity": str(held)}]

    auto.cycle()
    assert sent == [("BUY", 4, "SIGNAL")]
    data["prices"][0]["lastPrice"] = "108"
    auto.cycle()
    assert len(sent) == 1
    fill(100, 5)
    auto.cycle()
    assert len(sent) == 1
    data["holdings"]["items"][0]["quantity"] = "4"
    auto.cycle()
    assert sent[-1] == ("SELL", 2, "TAKE")
    fill(108, 2)
    auto.cycle()
    assert len(sent) == 2
    data["prices"][0]["lastPrice"] = "104"
    auto.cycle()
    assert sent[-1] == ("SELL", 2, "EXIT")
    fill(104, 0)
    auto.cycle()
    assert len(sent) == 3 and not wire.called
    assert Decimal(AutoRun.objects.get().spent["USD"]) == 400


def test_risk_save_and_backtest(desk, monkeypatch):
    post, _, wire, _ = desk
    creation = {"action": "create", "name": "분할", "rules": {**rules, "risk": RISK}}
    assert (
        post(
            **{**creation, "rules": {**rules, "risk": {**RISK, "cap": 101}}}
        ).status_code
        == 400
    )
    row = post(**creation).json()["strategies"][0]
    assert row["rules"]["risk"]["fraction"] == 50
    from datetime import date

    rows = [
        ((date(2025, 1, 1) + timedelta(days=i)).isoformat(), 100, 100, 100)
        for i in range(40)
    ]
    rows[-1] = (rows[-1][0], 100, 110, 100)
    monkeypatch.setattr(signals, "series", lambda *args: rows)
    monkeypatch.setattr(signals, "decision", lambda *args: "BUY")
    result = post(action="backtest", id=row["id"], revision=1, symbols=["AAPL"]).json()[
        "strategies"
    ][0]
    assert result["tests"]["AAPL"]["trades"] == 2
    assert not wire.called


def test_approved_entry_native_trigger_is_not_a_second_sell(desk, monkeypatch):
    from core.performance import cumulative
    from execution import guards

    post, body, wire, data = desk
    reviewed(body, data)
    assert post(**body).status_code == 200
    run = AutoRun.objects.get()
    closed = []
    condition = {}

    def fill(ref, side, p):
        closed.append(
            {
                "orderId": ref,
                "symbol": "AAPL",
                "side": side,
                "currency": "USD",
                "status": "FILLED",
                "execution": {
                    "filledQuantity": "1",
                    "filledAt": timezone.now().isoformat(),
                    "averageFilledPrice": str(p),
                    "filledAmount": str(p),
                    "tax": "0",
                    "commission": "0",
                },
            }
        )
        data["holdings"]["items"] = (
            [{"symbol": "AAPL", "quantity": "1"}] if side == "BUY" else []
        )

    def read(key, *args, **kw):
        if key == "orders":
            return {"orders": closed if kw["status"] == "CLOSED" else []}
        if key == "conditional-orders/G1":
            return condition
        if key == "sellable-quantity":
            return {"sellableQuantity": "1"}
        if key == "buying-power" and kw["currency"] == "KRW":
            return {"currency": "KRW", "cashBuyingPower": "0"}
        return data[key]

    def sent(order, bearer):
        assert order.side == "BUY"
        fill("B1", "BUY", 100)
        return "ACCEPTED", "B1", "접수"

    def register(run, method, path, payload):
        assert method == "POST" and path == "conditional-orders" and not condition
        condition.update(**payload, conditionalOrderId="G1", status="WATCHING")
        condition["first"]["status"] = "WATCHING"
        return "G1"

    monkeypatch.setattr(manual.toss, "read", read)
    monkeypatch.setattr(manual, "transmit", sent)
    monkeypatch.setattr(guards, "write", register)
    auto.cycle()
    assert run.guards.get().status == "WATCHING"
    assert post(action="pause", id=body["id"], revision=3).status_code == 200
    condition["first"]["triggeredOrderId"] = "S1"
    data["prices"][0]["lastPrice"] = "94"
    fill("S1", "SELL", 94)
    auto.cycle()
    auto.cycle()
    assert not wire.called and run.guards.get().status == "TRIGGERED"
    assert run.orders.count() == 2 and run.orders.get(side="SELL").purpose == "NATIVE"
    summary = cumulative(run.strategy)
    assert Decimal(summary["gains"]["USD"]) == -6
    assert summary["metrics"]["USD"]["realizedReturn"] == -6


def test_emergency_stop_in_protection_window(desk):
    post, body, wire, data = desk
    reviewed(body, data)
    assert post(**body).status_code == 200
    run = AutoRun.objects.get()
    run.expires = timezone.now() - timedelta(days=1)
    run.save()
    assert auto.allowed(run, "EXIT") and not auto.allowed(run, "SIGNAL")
    assert post(action="stopAll").status_code == 200
    run.refresh_from_db()
    assert not auto.allowed(run, "EXIT") and not wire.called
