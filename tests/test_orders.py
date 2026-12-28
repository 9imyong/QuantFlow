from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import connections
from rest_framework.test import APIClient

from accounts import account_for
from audit import transition
from broker import MockBroker, Receipt
from execution.models import Fill, Order
from execution.service import settle, submit
from risk import available

pytestmark = pytest.mark.django_db


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user("sample")


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_login(user)
    return client


def payload(**kw):
    return {
        "key": uuid4(),
        "side": "BUY",
        "quantity": 2,
        "code": "005930",
        "limit": None,
        **kw,
    }


def test_session_and_csrf(client, user):
    assert client.get("/api/state").status_code == 403
    user.set_password("local-test-only")
    user.save()
    api = APIClient(enforce_csrf_checks=True)
    data = {"username": user.username, "password": "local-test-only"}
    token = api.get("/api/session").json()["csrf"]
    assert api.post("/api/login", data, format="json").status_code == 403
    result = api.post("/api/login", data, format="json", HTTP_X_CSRFTOKEN=token).json()
    assert result["user"] == user.username
    assert api.post("/api/orders", payload(), format="json").status_code == 403
    assert (
        api.post(
            "/api/logout", {}, format="json", HTTP_X_CSRFTOKEN=result["csrf"]
        ).json()["user"]
        is None
    )
    assert api.get("/api/state").status_code == 403


def test_lifecycle(api, user):
    data = payload(quantity=12)
    result = api.post("/api/orders", data, format="json")
    assert result.status_code == 201
    order = result.json()
    assert [e["status"] for e in order["events"]] == ["SUBMITTED", "PARTIAL"]
    assert order["fills"][0]["quantity"] == 10
    assert api.post("/api/orders", data, format="json").status_code == 200
    assert (
        api.post("/api/orders", {**data, "quantity": 3}, format="json").status_code
        == 409
    )
    state = api.get("/api/state").json()
    assert state["mode"] == "MOCK" and state["available"] == 10000000 - 12 * 73800
    assert state["cash"] == 10000000 - 10 * 73800
    assert api.post("/api/halt", {"halted": True}, format="json").json()["halted"]
    assert (
        api.post("/api/orders", payload(), format="json").json()["status"] == "REJECTED"
    )
    assert (
        api.post("/api/cancel", {"id": order["id"]}, format="json").json()["status"]
        == "CANCELLED"
    )
    assert (
        api.post("/api/cancel", {"id": order["id"]}, format="json").status_code == 409
    )
    assert account_for(user).positions.get(code="005930").quantity == 35


def test_limits_and_isolation(api, user, django_user_model):
    result = api.post("/api/orders", payload(limit=73000), format="json").json()
    assert result["status"] == "OPEN"
    assert (
        api.post("/api/orders", payload(), format="json").json()["status"] == "REJECTED"
    )
    api.force_login(django_user_model.objects.create_user("other"))
    assert (
        api.post("/api/cancel", {"id": result["id"]}, format="json").status_code == 404
    )
    assert not api.get("/api/state").json()["orders"]


@pytest.mark.parametrize(
    "kw",
    [
        {"quantity": 0},
        {"quantity": True},
        {"quantity": 1.2},
        {"code": "BAD"},
        {"mode": "LIVE"},
        {"limit": -1},
    ],
)
def test_schema(api, kw):
    assert api.post("/api/orders", payload(**kw), format="json").status_code == 400
    assert not Order.objects.exists()


@pytest.mark.parametrize(
    "kw", [{"quantity": 42}, {"side": "SELL", "quantity": 26}, {"limit": 1000}]
)
def test_reject(api, kw):
    assert (
        api.post("/api/orders", payload(**kw), format="json").json()["status"]
        == "REJECTED"
    )
    assert not Fill.objects.exists()


def test_sell_and_duplicate_fill(user):
    order, _ = submit(user, payload(side="SELL"), MockBroker())
    fill = order.fills.get()
    account = account_for(user)
    settle(account, order, Receipt(fill.pk, fill.quantity, fill.price))
    assert account.cash == 10000000 + 147600
    assert account.positions.get(code="005930").cost == 23 * 70000
    with pytest.raises(ValueError):
        transition(order, "CANCELLED")


def test_cash(user):
    account = account_for(user)
    account.cash = 0
    account.save()
    assert submit(user, payload(), MockBroker())[0].status == "REJECTED"


def test_timeout(user):
    broker = Mock()
    broker.submit.side_effect = TimeoutError
    data = payload()
    for _ in range(2):
        assert submit(user, data, broker)[0].status == "UNKNOWN"
    assert submit(user, payload(), broker)[0].status == "REJECTED"
    broker.submit.assert_called_once()
    assert available(account_for(user)) == 10000000 - 147600


@pytest.mark.django_db(transaction=True)
def test_concurrent(user):
    data = payload()

    def run(_):
        try:
            return submit(user, data, MockBroker())[1]
        finally:
            connections.close_all()

    with ThreadPoolExecutor(4) as workers:
        assert sum(workers.map(run, range(4))) == 1
    assert Fill.objects.count() == 1
    assert account_for(user).cash == 10000000 - 147600


def test_rollback(user):
    broker = Mock()
    broker.submit.return_value = Receipt(uuid4(), 3, 73800)
    with pytest.raises(ValueError):
        submit(user, payload(), broker)
    assert not Order.objects.exists()


def test_outstanding_visible_beyond_history_window(user, api):
    pending, _ = submit(user, payload(limit=73000), MockBroker())
    account = account_for(user)
    Order.objects.bulk_create(
        [Order(account=account, status="REJECTED", **payload()) for _ in range(51)]
    )
    orders = api.get("/api/state").json()["orders"]
    assert len(orders) == 51
    assert orders[-1]["id"] == str(pending.pk)
    assert (
        api.post("/api/cancel", {"id": str(pending.pk)}, format="json").status_code
        == 200
    )
