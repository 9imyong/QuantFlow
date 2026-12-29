import pytest
from django.contrib.auth.models import User

from core import toss


@pytest.mark.django_db
def test_only_owner_can_read(client, settings, monkeypatch):
    settings.TOSS_ENABLED = True
    monkeypatch.setattr(toss, "fields", lambda name: {"loginid": "owner"})
    calls = []

    def read(resource, **params):
        calls.append(resource)
        return [{"symbol": params["symbols"]}]

    monkeypatch.setattr(toss, "read", read)
    url = "/api/toss/quote?symbol=AAPL"
    assert client.get(url).status_code == 403
    client.force_login(User.objects.create_user("other"))
    assert client.get(url).status_code == 403
    client.force_login(User.objects.create_user("owner"))
    assert client.post(url).status_code == 405
    assert client.get("/api/toss/quote?symbol=ABC,DEF").status_code == 400
    assert client.get("/api/toss/orders").status_code == 404
    assert calls == []
    response = client.get(url)
    assert response.json()["symbol"] == "AAPL"
    assert "no-store" in response["Cache-Control"]
    settings.TOSS_ENABLED = False
    assert client.get(url).status_code == 403
    assert calls == ["prices"]


def test_portfolio_filters_account_ids(monkeypatch):
    def read(resource, account=None, **params):
        if resource == "accounts":
            return [{"accountSeq": 987, "accountNo": "private"}]
        assert account == 987
        if resource == "holdings":
            return {
                "items": [],
                "marketValue": {"amount": {}},
                "profitLoss": {"amount": {}},
            }
        if params["currency"] == "USD":
            raise OSError
        return {"cashBuyingPower": "100"}

    monkeypatch.setattr(toss, "read", read)
    result = toss.portfolio(0)
    assert result["cash"] == {"KRW": "100", "USD": None}
    assert "private" not in str(result) and "987" not in str(result)


def test_search_matches_names_and_codes(monkeypatch):
    monkeypatch.setattr(toss, "MARKETS", ("TEST",))
    rows = [("005935", "삼성전자우"), ("005930", "삼성전자"), ("AAPL", "애플")]
    monkeypatch.setattr(toss.cache, "get", lambda key: rows)
    assert toss.search("삼성 전자")["items"][0]["symbol"] == "005930"
    assert toss.search("aapl")["items"][0]["name"] == "애플"
    assert toss.search("  ")["items"] == []


def test_ranking_periods_and_names(monkeypatch):
    requests = []

    def read(resource, **params):
        if resource == "stocks":
            return [{"symbol": "TEST", "name": "샘플"}]
        requests.append(params)
        return {"rankings": [{"symbol": "TEST"}]}

    monkeypatch.setattr(toss, "read", read)
    for sort in ("amount", "volume", "up", "down"):
        assert toss.ranking("KR", sort)["rankings"][0]["name"] == "샘플"
    assert [r["duration"] for r in requests] == ["realtime", "realtime", "1d", "1d"]
    assert all(r["count"] == 10 for r in requests)


@pytest.mark.django_db
def test_currency_preview(client, monkeypatch):
    monkeypatch.setattr(toss, "owner", lambda user: True)
    client.force_login(User.objects.create_user("fx"))
    calls = []

    def read(resource, **params):
        calls.append((resource, params))
        return {**params, "rate": "1500", "validFrom": "start", "validUntil": "end"}

    monkeypatch.setattr(toss, "read", read)
    url = "/api/toss/exchange-rate?from="
    assert client.post(url + "KRW").status_code == 405
    assert client.get(url + "EUR").status_code == 400
    for src in ("KRW", "USD"):
        assert client.get(url + src).json() == {
            "rate": "1500",
            "validFrom": "start",
            "validUntil": "end",
        }
    assert calls == [
        ("exchange-rate", {"baseCurrency": "USD", "quoteCurrency": "KRW"}),
        ("exchange-rate", {"baseCurrency": "KRW", "quoteCurrency": "USD"}),
    ]
