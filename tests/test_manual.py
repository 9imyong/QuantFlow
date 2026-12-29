from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from execution import manual
from execution.models import ManualOrder

pytestmark = pytest.mark.django_db(transaction=True)
URL = "/api/manual-orders"
DRAFT = {
    "symbol": "AAPL",
    "side": "BUY",
    "quantity": 2,
    "index": 0,
    "suffix": "1234",
    "price": "100.01",
}


@pytest.fixture
def setup(settings, monkeypatch, django_user_model):
    settings.MANUAL_ORDERS = True
    user = django_user_model.objects.create_user("sample", password="sample")
    api = APIClient()
    api.force_login(user)
    acc = {"accountSeq": 42, "accountNo": "00001234", "accountType": "BROKERAGE"}
    mock = {
        "accounts": [acc],
        "stocks": [
            {"symbol": "AAPL", "name": "애플", "currency": "USD", "status": "ACTIVE"}
        ],
        "prices": [{"symbol": "AAPL", "currency": "USD", "lastPrice": "100"}],
        "orders": {"orders": []},
        "buying-power": {"currency": "USD", "cashBuyingPower": "300"},
        "sellable-quantity": {"sellableQuantity": "1.5"},
    }
    monkeypatch.setattr(manual.toss, "read", lambda key, *args, **kwargs: mock[key])
    monkeypatch.setattr(manual.toss, "owner", lambda u: True)
    monkeypatch.setattr(manual.toss, "token", lambda: "fake")
    monkeypatch.setattr(manual.consumer, "submit", lambda fn, pk: fn(pk))
    wire = Mock()
    wire.return_value.getresponse.return_value.status = 200
    wire.return_value.getresponse.return_value.read.return_value = (
        b'{"result":{"orderId":"accepted"}}'
    )
    monkeypatch.setattr(manual, "HTTPSConnection", wire)
    return api, mock, wire.return_value.request


def post(api, data):
    return api.post(URL, data, format="json", secure=True)


def confirm(preview):
    return {"confirm": preview.json()["id"], "password": "sample", "live": True}


def test_explicit_confirmation_once(setup):
    api, _, sent = setup
    body = confirm(post(api, DRAFT))
    assert not sent.called
    assert post(api, {**body, "price": "120"}).status_code == 400
    assert post(api, {**body, "live": False}).status_code == 400
    assert post(api, {**body, "password": "wrong"}).status_code == 403
    assert not sent.called
    assert post(api, body).status_code == 202
    assert post(api, body).status_code == 409
    order = ManualOrder.objects.get()
    manual.dispatch(order.pk)
    assert order.status == "ACCEPTED" and order.broker_id == "accepted"
    sent.assert_called_once()
    assert sent.call_args.args[:2] == ("POST", "/api/v1/orders")
    assert '"price": "100.01"' in sent.call_args.args[2]


def test_sell_and_recheck(setup):
    api, mock, sent = setup
    assert post(api, {**DRAFT, "side": "SELL"}).status_code == 409
    body = confirm(post(api, {**DRAFT, "side": "SELL", "quantity": 1}))
    mock["sellable-quantity"]["sellableQuantity"] = "0"
    post(api, body)
    assert ManualOrder.objects.get().status == "REJECTED" and not sent.called


def test_timeout_never_retries(setup):
    api, _, sent = setup
    sent.side_effect = TimeoutError()
    post(api, confirm(post(api, DRAFT)))
    order = ManualOrder.objects.get()
    assert order.status == "UNKNOWN"
    manual.dispatch(order.pk)
    assert post(api, DRAFT).status_code == 409
    assert sent.call_count == 1


def test_expired_disabled_and_invalid(setup, settings):
    api, _, sent = setup
    for values in (
        {"suffix": "9999"},
        {"price": "100.001"},
        {"price": "150"},
        {"quantity": 4},
    ):
        assert post(api, {**DRAFT, **values}).status_code == 409
    body = confirm(post(api, DRAFT))
    ManualOrder.objects.update(created=timezone.now() - timedelta(minutes=2))
    assert post(api, body).status_code == 409
    assert api.post(URL, DRAFT, format="json").status_code == 403
    settings.MANUAL_ORDERS = False
    assert post(api, DRAFT).status_code == 403
    assert not sent.called


def test_order_sizing_no_preview_or_order(setup):
    api, data, wire = setup
    terms = {k: v for k, v in DRAFT.items() if k != "quantity"}

    def size(**override):
        return api.post(
            URL + "/size",
            {**terms, "currency": "USD", "percent": 100, **override},
            format="json",
            secure=True,
        )

    assert size().json()["quantity"] == 2
    assert size(percent=50).json()["quantity"] == 1
    assert size(percent=25).json()["quantity"] == 0
    assert size(price="100.00").json()["quantity"] == 3
    assert size(side="SELL").json()["quantity"] == 1
    assert size(side="SELL", percent=50).json()["quantity"] == 0
    assert size(price="0").status_code == 409
    assert size(percent=101).status_code == 400
    assert size(suffix="0000").status_code == 409
    data["buying-power"] = {"currency": "KRW", "cashBuyingPower": "210000"}
    assert size(currency="KRW", price="70000").json()["quantity"] == 3
    assert not wire.called and not ManualOrder.objects.exists()
