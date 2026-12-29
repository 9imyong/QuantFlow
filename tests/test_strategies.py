import pytest
from rest_framework.test import APIClient

from core import strategies
from execution.models import StrategyTrial

CONFIG = {
    "symbol": "AAPL",
    "days": 30,
    "period": 5,
    "target": 1,
    "loss": 10,
    "fee": 0.1,
}
URL = "/api/strategies"


def candles():
    return [
        {"openPrice": 100 + i, "closePrice": 101 + i, "timestamp": f"2026-01-{i:02d}"}
        for i in range(45)
    ]


def test_prior_signal_costs_and_loss_gate():
    result = strategies.evaluate(candles(), CONFIG)
    trend = result["rules"]["trend"]
    assert trend["trades"] == 1 and trend["eligible"]
    assert trend["gain"] == pytest.approx((145 * 0.999 / (115 * 1.001) - 1) * 100)
    assert not result["rules"]["reversion"]["eligible"]
    rows = candles()
    rows[15]["closePrice"] = 50
    bad = strategies.evaluate(rows, CONFIG)["rules"]["trend"]
    assert bad["drawdown"] > 50 and not bad["eligible"]


@pytest.mark.django_db
def test_adoption_is_scoped_and_cannot_override_result(monkeypatch, django_user_model):
    monkeypatch.setattr(strategies.toss, "owner", lambda user: True)
    monkeypatch.setattr(strategies.toss, "instrument", lambda _: {"name": "애플"})
    monkeypatch.setattr(strategies, "bars", lambda _: candles())
    api = APIClient()
    api.force_authenticate(django_user_model.objects.create_user("first"))

    def post(data):
        return api.post(URL, data, format="json")

    a = post(CONFIG).json()["id"]
    assert post({"id": a, "adopted": "reversion"}).status_code == 409
    assert post({"id": a, "adopted": "trend"}).status_code == 200
    b = post(CONFIG).json()["id"]
    assert post({"id": b, "adopted": "breakout"}).status_code == 200
    assert [t["id"] for t in api.get(URL).json()["selected"]] == [b]
    api.force_authenticate(django_user_model.objects.create_user("other"))
    assert post({"id": b, "adopted": ""}).status_code == 404
    assert not api.get(URL).json()["recent"]
    assert StrategyTrial.objects.get(pk=b).adopted == "breakout"
