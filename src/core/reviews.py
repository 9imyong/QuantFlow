"""Experiment registration, sealed evaluation and evidence-based live admission."""

from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers as s

from core import history, research
from execution import manual
from execution.models import Experiment, Monitor, RuleSet, StrategyVersion


class Policy(s.Serializer):
    market = s.ChoiceField(choices=["KR", "US"])
    model = s.ChoiceField(
        choices=["custom", "trend", "atr", "volatility", "momentum", "regime", "wilder"]
    )
    start = s.DateField()
    end = s.DateField()
    hypothesis = s.CharField(max_length=300)
    minTrades = s.IntegerField(min_value=1, max_value=100000)
    maxDrawdown = s.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100
    )
    minExcess = s.DecimalField(
        max_digits=6, decimal_places=2, min_value=0, max_value=9999
    )
    capital = s.IntegerField(min_value=1, max_value=10000000000)
    slippage = s.DecimalField(max_digits=4, decimal_places=2, min_value=0, max_value=10)
    tax = s.DecimalField(max_digits=4, decimal_places=2, min_value=0, max_value=10)
    participation = s.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100
    )


class AccountPolicy(s.Serializer):
    exposure = s.IntegerField(min_value=1, max_value=1000000000)
    dailyLoss = s.IntegerField(min_value=1, max_value=1000000000)
    drawdown = s.IntegerField(min_value=1, max_value=100)
    consecutive = s.IntegerField(min_value=1, max_value=100)
    positions = s.IntegerField(min_value=1, max_value=100)


def version(row):
    current = row.versions.order_by("-pk").first()
    if current and current.name == row.name and current.rules == row.rules:
        return current
    return StrategyVersion.objects.create(
        strategy=row, revision=row.revision, name=row.name, rules=row.rules
    )


def register(row, stocks, policy):
    market = policy["market"]
    symbols = sorted(s["symbol"] for s in stocks)
    if (
        policy["start"] >= policy["end"]
        or policy["end"] >= timezone.localdate().isoformat()
        or not float(policy["participation"])
        or any((stock["currency"] == "USD") != (market == "US") for stock in stocks)
    ):
        raise manual.Blocked("시장, 검증 기간, 거래량 비율 확인 필요")
    if policy["model"] not in ("custom", "momentum") and symbols != [
        history.PROXIES[market]
    ]:
        raise manual.Blocked("국내 069500 또는 미국 SPY 단독 선택 필요")
    if policy["model"] == "custom" and row.rules.get("model") == "trend":
        raise manual.Blocked("ETF 전략은 지수 추세 모형으로 검증하세요.")
    if policy["model"] == "momentum" and len(symbols) < 2:
        raise manual.Blocked("상대 모멘텀은 같은 시장의 두 종목 이상 필요")
    exp = Experiment.objects.create(
        version=version(row),
        market=market,
        symbols=symbols,
        policy={**policy, "targets": stocks},
    )
    return exp


def validate(row, pk):
    with transaction.atomic():
        row = RuleSet.objects.select_for_update().get(pk=row.pk, revision=row.revision)
        exp = (
            Experiment.objects.select_for_update()
            .filter(pk=pk, version=version(row), status__in=["REGISTERED", "WAITING"])
            .first()
        )
        if not exp:
            raise manual.Blocked("이미 평가했거나 전략 버전이 달라졌습니다.")
        exp.status = "RUNNING"
        exp.save()
    try:
        book, digest, coverage = history.load(exp)
        bars = book[history.PROXIES[exp.market]]
        boundary = bars[253 + (len(bars) - 253) * 4 // 5][0]
        if Experiment.objects.filter(
            version__strategy__user=row.user,
            market=exp.market,
            result__holdout__end__gte=boundary,
            result__holdout__start__lte=bars[-1][0],
            registered__lt=exp.registered,
            result__evaluatedAt__lt=exp.registered.timestamp(),
        ).exists():
            exp.status = "HOLD"
            exp.result = {
                "reason": "이미 공개된 표본 외 구간과 중복됩니다. 새 구간을 사용하세요."
            }
            return
        exp.fingerprint = digest
        result = research.evaluate(exp, book)
        result["officialBars"] = coverage
        result["evaluatedAt"] = timezone.now().timestamp()
        exp.result = result
        exp.status = "PASSED" if result["passed"] else "FAILED"
        if exp.symbols != [history.PROXIES[exp.market]]:
            exp.status = "HOLD"
            result["reason"] = "과거 상장·폐지 이력과 당시 종목 구성 검증 대기"
        elif (
            exp.market == "KR"
            and exp.policy["model"] == "custom"
            and any(
                c["metric"].startswith("market")
                for side in ("buy", "sell")
                for c in exp.version.rules[side]
            )
        ):
            exp.status = "HOLD"
            result["reason"] = "국내 일봉 지수와 ETF 기준 차이 검증 필요"
        elif exp.policy["model"] in (
            "regime",
            "wilder",
            "momentum",
            "atr",
            "volatility",
        ):
            exp.status = "HOLD"
            result["reason"] = "연구 전용 · 실거래 승인 제외"
        elif result["dsr"] is None or result["pbo"] is None:
            exp.status = "HOLD"
            result["reason"] = "통계 표본 또는 비교 변형 부족"
    except ValueError as exc:
        exp.status = "WAITING" if not exp.fingerprint else "HOLD"
        exp.result = {"reason": str(exc)[:150]}
    except Exception:
        exp.status = "HOLD"
        exp.result = {"reason": "실험 오류 · 결과 검토 필요"}
        raise
    finally:
        exp.save()


def admit(row, values, data, now):
    limits = values["limits"]
    end = limits.get("protectionEnd")
    if (
        not end
        or not values.get("accountRisk")
        or data.get("replaceConfirmed") is not True
    ):
        raise manual.Blocked("보호 종료일·계좌 한도·보호 주문 관리 동의가 필요합니다.")
    exp = Experiment.objects.filter(
        pk=values.get("experiment"), version=version(row), status="REVIEWED"
    ).first()
    if (
        not exp
        or sorted(values["symbols"]) != exp.symbols
        or not exp.result.get("passed")
        or not exp.reviewed
        or exp.policy["model"] != row.rules.get("model", "custom")
        or not all(exp.safety.get(k) is True for k in CHECKS)
    ):
        raise manual.Blocked("동일 버전·종목의 표본 외 검증 및 안전 심사 필요")
    if not Monitor.objects.filter(
        pk="live", updated__gt=now - timedelta(seconds=120)
    ).exists():
        raise manual.Blocked("실거래 워커 상태 확인 필요")
    until = datetime.combine(
        date.fromisoformat(end), time.max, tzinfo=history.ZONES[exp.market]
    )
    if (
        not now + timedelta(days=limits["duration"])
        <= until
        <= now + timedelta(days=365)
    ):
        raise manual.Blocked("보호 종료일은 실행 만료 이후 365일 이내로 지정하세요.")
    return exp, until


CHECKS = (
    "mockRecovery",
    "orderLifecycle",
    "nativeProtection",
    "sessionExpiry",
    "dataQuality",
    "nullCalibration",
    "paperParity",
)
