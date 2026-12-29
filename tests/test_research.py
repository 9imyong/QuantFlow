from datetime import date, timedelta
from random import Random
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from core import history, research, reviews, signals, toss
from execution import manual
from execution.models import DailyBar, Experiment, RuleSet

POLICY = {
    "start": "2020-01-01",
    "end": "2024-12-31",
    "minTrades": 1,
    "maxDrawdown": "20",
    "minExcess": "0.1",
    "model": "trend",
    "hypothesis": "단순 추세",
    "market": "US",
    "capital": 100000,
    "tax": "0.2",
    "slippage": "0.1",
    "participation": "1",
}
CONDITION = {"metric": "trend", "period": 5, "value": "0", "op": "gt"}
RULES = {
    "model": "trend",
    "fee": "0.1",
    "risk": {
        "cap": 100,
        "stop": 4,
        "trail": 0,
        "take": 8,
        "fraction": 50,
        "cooldown": 1440,
    },
    "buy": [CONDITION],
    "sell": [{**CONDITION, "op": "lt"}],
    "buyJoin": "all",
    "sellJoin": "any",
    "interval": "1d",
    "days": 30,
    "target": 1,
    "loss": 10,
}


def series(seed=42, days=650):
    rng = Random(seed)
    bars = []
    price = 100
    for i in range(days):
        day = date(2020, 1, 1) + timedelta(days=i)
        close = price * (1 + rng.gauss(0, 0.02))
        bars.append(
            [
                day.isoformat(),
                price,
                max(price, close) * 1.01,
                min(price, close) * 0.99,
                close,
                500000,
            ]
        )
        price = close
    return bars


def plan(market="US", model="trend"):
    return SimpleNamespace(
        version=SimpleNamespace(rules=RULES),
        market=market,
        symbols=[history.PROXIES[market]],
        policy={**POLICY, "model": model},
    )


@pytest.mark.parametrize("market", ["US", "KR"])
@pytest.mark.parametrize(
    "model", ["trend", "volatility", "atr", "custom", "momentum", "regime", "wilder"]
)
def test_sealed_portfolio(market, model):
    exp = plan(market, model)
    bars = series()
    data = {history.PROXIES[market]: bars}
    result = research.evaluate(exp, data)
    assert result["development"]["end"] < result["holdout"]["start"]
    assert len(result["walkForward"]) == 3
    before = research.replay(exp, data, 253, 500)
    bars[500][4] *= 100
    assert research.replay(exp, data, 253, 500) == before


def test_stop_precedes_take_and_partial_liquidity():
    exp = plan()
    bars = series()
    for r in bars:
        r[1:5] = [100, 100, 100, 100]
    i = next(i for i in range(253, 400) if bars[i][0].endswith("-01"))
    bars[i - 1][4] = 110
    bars[i][1:5] = [100, 120, 80, 100]
    result, _ = research.replay(exp, {"SPY": bars}, i, i + 2)
    assert result["trades"] == 2 and result["gain"] < -4
    bars[i][5] = 0
    result, _ = research.replay(exp, {"SPY": bars}, i, i + 2)
    assert result["trades"] == 0
    assert (
        signals.daily_decision(
            [(r[0], r[1], r[4], r[4]) for r in bars[:i]], RULES, bars[i][0]
        )
        == "BUY"
    )


@pytest.mark.django_db
def test_pagination_and_dates(monkeypatch):
    def read(resource, **kw):
        d = 1 if kw.get("before") else 2
        row = {
            "timestamp": f"2025-07-0{d}T13:30:00Z",
            "openPrice": "20",
            "highPrice": "23",
            "lowPrice": "18",
            "closePrice": "21",
            "volume": "123",
            "currency": "USD",
        }
        return {"candles": [row], "nextBefore": "cursor" if d == 2 else None}

    monkeypatch.setattr(toss, "read", read)
    history.collect("US", "SPY", date(2025, 7, 1))
    history.collect("US", "SPY", date(2025, 7, 1))
    assert DailyBar.objects.count() == 4
    with pytest.raises(ValueError):
        history.save("US", "SPY", date(2025, 7, 1), "TOSS", True, [10, 11, 9, 10, 100])
    with pytest.raises(ValueError, match="달력"):
        history.load(plan())


@pytest.mark.django_db
def test_register_once_and_no_revision_reuse(monkeypatch, django_user_model):
    client = APIClient()
    user = django_user_model.objects.create_user("reviewer")
    client.force_login(user)
    monkeypatch.setattr(toss, "owner", lambda x: True)
    stock = {"symbol": "SPY", "name": "SPY", "status": "ACTIVE", "currency": "USD"}
    monkeypatch.setattr(toss, "read", lambda *args, **kw: [stock])

    def post(**data):
        return client.post("/api/rulesets", data, secure=True, format="json")

    assert post(action="create", name="지수 추세", rules=RULES).status_code == 200
    row = RuleSet.objects.get()
    assert (
        post(
            action="register", id=row.pk, revision=1, policy=POLICY, symbols=["SPY"]
        ).status_code
        == 200
    )
    exp = Experiment.objects.get()
    data = {"action": "validate", "id": row.pk, "revision": 2, "experiment": exp.pk}
    assert post(**data).status_code == 200
    exp.refresh_from_db()
    assert exp.status == "WAITING"
    monkeypatch.setattr(history, "load", lambda exp: ({"SPY": series()}, "digest", {}))
    assert post(**data).status_code == 200
    assert post(**data).status_code == 409
    assert (
        post(
            action="edit",
            id=row.pk,
            revision=2,
            name="변경",
            rules={**RULES, "fee": "0.2"},
        ).status_code
        == 200
    )
    assert row.versions.count() == 2 and float(exp.version.rules["fee"]) == 0.1
    row.refresh_from_db()
    with pytest.raises(manual.Blocked):
        reviews.admit(
            row,
            {
                "experiment": exp.pk,
                "accountRisk": {"positions": 1},
                "limits": {"protectionEnd": "2026-12-31"},
            },
            {"replaceConfirmed": True},
            timezone.now(),
        )


@pytest.mark.django_db
def test_review_requires_calibration_paper_and_operator(monkeypatch, django_user_model):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    user = django_user_model.objects.create_user("researcher")
    row = RuleSet.objects.create(user=user, name="월간 추세", rules=RULES)
    exp = reviews.register(row, [{"symbol": "SPY", "currency": "USD"}], POLICY)
    exp.status = "PASSED"
    exp.fingerprint = "fixture"
    exp.result = {"passed": True}
    exp.save()
    checks = {k: True for k in reviews.CHECKS}
    monkeypatch.setattr(history, "load", lambda exp: ({"SPY": series()}, "fixture", {}))
    with pytest.raises(CommandError):
        call_command("review_experiment", exp.pk, evidence="fixture", **checks)
    exp.result["calibration"] = {"family": [exp.pk], "passed": True}
    exp.save()
    with pytest.raises(CommandError):
        call_command("review_experiment", exp.pk, evidence="fixture", **checks)
    row.paper = {
        "started": timezone.now().timestamp(),
        "ended": timezone.now().timestamp() + 1,
        "positions": {"SPY": {"trades": 2}},
    }
    row.save()
    with pytest.raises(CommandError):
        call_command("review_experiment", exp.pk, evidence="fixture")
    call_command("review_experiment", exp.pk, evidence="fixture", **checks)
    exp.refresh_from_db()
    assert exp.status == "REVIEWED" and not row.runs.exists()


@pytest.mark.django_db
def test_seen_holdout_cannot_be_reopened_across_versions(
    monkeypatch, django_user_model
):
    row = RuleSet.objects.create(
        user=django_user_model.objects.create_user("owner"), name="지수", rules=RULES
    )
    monkeypatch.setattr(history, "load", lambda exp: ({"SPY": series()}, "fixture", {}))

    def attempt():
        exp = reviews.register(row, [{"symbol": "SPY", "currency": "USD"}], POLICY)
        reviews.validate(row, exp.pk)
        exp.refresh_from_db()
        return exp

    assert attempt().result["holdout"]
    row.revision += 1
    row.rules = {**row.rules, "fee": "0.2"}
    row.save()
    second = attempt()
    assert second.status == "HOLD" and "holdout" not in second.result


def test_calibration_family_is_seeded():
    from core import calibration

    exp = plan()
    exp.pk = 1
    days = [r[0] for r in series()]
    a = calibration.check([exp], days, runs=2)
    assert a == calibration.check([exp], days, runs=2)
    assert not a["passed"] and a["family"] == [1]


def test_diagnostics():
    from core.health import observe

    assert research.regime(list(range(1, 251))) == "상승"
    assert research.regime(list(range(250, 0, -1))) == "하락"
    assert research.regime([1] * 250) == "횡보"
    assert research.wilder(list(range(50)))[-1] == 100
    paper = {"positions": {"X": {"at": 1}}, "weight": 1}
    for i in range(20):
        paper["positions"]["X"]["gain"] = -i
        observe(paper, str(i).zfill(2))
    assert paper["analysis"]["declining"]
