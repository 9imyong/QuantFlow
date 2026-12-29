from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import serializers as s
from rest_framework.decorators import api_view
from rest_framework.response import Response

from core import paper, performance, reviews, signals, toss
from execution import ledger, manual
from execution.models import AutoRun, ManualOrder, Monitor, ProtectiveOrder, RuleSet


class Limits(s.Serializer):
    protectionEnd = s.DateField(required=False)
    index = s.IntegerField(min_value=0)
    suffix = s.RegexField(r"^[0-9]{4}$")
    side = s.ChoiceField(choices=["BUY", "SELL", "BOTH"])
    quantity = s.IntegerField(min_value=1, max_value=10000)
    duration = s.IntegerField(min_value=1, max_value=30)
    KRW = s.IntegerField(min_value=0, max_value=100000000)
    USD = s.DecimalField(min_value=0, max_value=100000, max_digits=8, decimal_places=2)


class Form(s.Serializer):
    policy = reviews.Policy(required=False)
    accountRisk = reviews.AccountPolicy(required=False)
    experiment = s.IntegerField(required=False, min_value=1)
    order = s.UUIDField(required=False)
    reference = s.RegexField(r"^[A-Za-z0-9_-]{1,100}$", required=False)
    action = s.ChoiceField(
        choices=[
            "create",
            "edit",
            "archive",
            "test",
            "stopTest",
            "backtest",
            "enable",
            "stop",
            "stopAll",
            "pause",
            "register",
            "validate",
            "reconcile",
        ]
    )
    id = s.IntegerField(required=False, min_value=1)
    revision = s.IntegerField(required=False, min_value=1)
    name = s.CharField(max_length=60, required=False)
    rules = signals.Rules(required=False)
    symbols = s.ListField(
        child=s.RegexField(r"^[A-Z0-9.-]{1,20}$"),
        min_length=1,
        max_length=10,
        required=False,
    )
    limits = Limits(required=False)


def state(user):
    result = []
    for row in RuleSet.objects.filter(user=user, archived=False).order_by("-id"):
        run = row.runs.order_by("-id").first()
        current = None
        if run:
            current = {
                "id": run.pk,
                "active": run.active
                and (run.protection_until or run.expires) > timezone.now(),
                "protectionUntil": run.protection_until,
                "paused": run.paused or run.expires <= timezone.now(),
                "guards": {
                    g.symbol: {
                        "status": g.status,
                        "trigger": str(g.trigger),
                        "quantity": g.quantity,
                    }
                    for g in run.guards.order_by("updated")
                },
                "rationale": {
                    o.symbol: o.rationale
                    for o in run.orders.filter(side="BUY", status="ACCEPTED").order_by(
                        "created"
                    )
                },
                "expires": run.expires,
                "reason": run.reason
                or (
                    "기간 종료" if run.active and run.expires <= timezone.now() else ""
                ),
                "spent": run.spent,
                "notes": run.notes,
                "limits": run.snapshot["limits"],
                "symbols": run.snapshot["symbols"],
            }
        result.append(
            {
                "id": row.pk,
                "revision": row.revision,
                "version": row.versions.order_by("-pk")
                .values_list("revision", flat=True)
                .first(),
                "name": row.name,
                "rules": row.rules,
                "targets": row.targets,
                "tests": row.tests,
                "paper": row.paper or None,
                "run": current,
                "experiments": list(
                    reviews.Experiment.objects.filter(version__strategy=row)
                    .exclude(status="REFERENCE")
                    .order_by("-pk")
                    .values(
                        "id",
                        "policy",
                        "status",
                        "result",
                        "symbols",
                        "registered",
                        "version__revision",
                    )[:10]
                ),
                "cumulative": performance.cumulative(row),
            }
        )
    return Response(
        {
            "strategies": result,
            "liveAvailable": settings.AUTO_ORDERS,
            "worker": Monitor.objects.filter(
                pk="live", updated__gt=timezone.now() - timedelta(seconds=120)
            ).exists(),
            "unknown": list(
                ManualOrder.objects.filter(user=user, status="UNKNOWN").values(
                    "id", "symbol", "created", "side", "quantity", "price"
                )
            ),
            "outstanding": ProtectiveOrder.objects.filter(run__strategy__user=user)
            .exclude(status__in=["TRIGGERED", "CANCELED", "EXPIRED"])
            .count(),
        }
    )


def targets(symbols):
    data = toss.read("stocks", symbols=",".join(symbols))
    stocks = {
        r["symbol"]: {
            k: r.get(k)
            for k in ("symbol", "name", "englishName", "market", "currency", "isinCode")
        }
        for r in data
        if r["status"] == "ACTIVE" and r["currency"] in ("KRW", "USD")
    }
    if len(set(symbols)) != len(symbols) or not set(symbols) <= stocks.keys():
        raise manual.Blocked("거래 가능한 종목을 중복 없이 선택하세요.")
    return [stocks[k] for k in symbols]


def authorize(user, data, options):
    if (
        not settings.AUTO_ORDERS
        or data.get("confirmed") is not True
        or not isinstance(data.get("password"), str)
    ):
        raise manual.Blocked("실제 거래 승인이 필요합니다.")
    verify_password(user, data)
    acc = manual.account(options["index"])
    if acc["accountNo"][-4:] != options["suffix"]:
        raise manual.Blocked("계좌를 다시 확인하세요.")
    return acc["accountSeq"]


def verify_password(user, data):
    key = f"manual-password:{user.pk}"
    if cache.get(key, 0) >= 5:
        raise manual.Blocked("5분 후 비밀번호를 다시 확인하세요.")
    if not user.check_password(data["password"]):
        cache.add(key, 0, 300)
        cache.incr(key)
        raise manual.Blocked("QuantFlow 비밀번호를 확인하세요.")


def change(user, data):
    form = Form(data=data)
    form.is_valid(raise_exception=True)
    values = form.data
    action = values["action"]
    rows = RuleSet.objects.filter(user=user, archived=False)
    runs = AutoRun.objects.filter(strategy__user=user, active=True)
    if action == "create":
        with transaction.atomic():
            reviews.version(
                rows.create(user=user, name=values["name"], rules=values["rules"])
            )
        return
    if action == "reconcile":
        if data.get("confirmed") is not True or not isinstance(
            data.get("password"), str
        ):
            raise manual.Blocked("수동 대사 확인 필요")
        verify_password(user, data)
        ledger.resolve(user, values["order"], values["reference"])
        return
    if action == "stopAll":
        with transaction.atomic():
            User.objects.select_for_update().get(pk=user.pk)
            rows.update(revision=F("revision") + 1)
            runs.update(active=False, reason="전체 중지")
        return
    row = rows.get(pk=values["id"], revision=values["revision"])
    intraday = row.rules.get("interval") == "5m"
    if intraday and action in ("backtest", "enable", "register", "validate"):
        raise manual.Blocked("5분봉은 모의 테스트 전용입니다.")
    if intraday and action == "test" and len(values["symbols"]) > 5:
        raise manual.Blocked("5분봉은 최대 5종목까지 선택하세요.")
    if action == "validate":
        reviews.validate(row, values["experiment"])
        return
    if action in ("test", "backtest", "register"):
        stocks = targets(values["symbols"])
    if action == "backtest":
        tests = {}
        for stock in stocks:
            try:
                tests[stock["symbol"]] = {
                    **signals.simulate(stock, row.rules),
                    "at": timezone.now().timestamp(),
                }
            except (
                OSError,
                KeyError,
                ValueError,
                TypeError,
                ArithmeticError,
                IndexError,
            ):
                tests[stock["symbol"]] = {"error": "일봉 부족 또는 조회 실패"}
    if action == "enable":
        limits = values["limits"]
        if not float(row.rules.get("risk", {}).get("stop", 0)):
            raise manual.Blocked("실거래에는 손절 설정이 필요합니다.")
        if row.rules.get("risk") and (
            data.get("riskConfirmed") is not True or limits["side"] != "BOTH"
        ):
            raise manual.Blocked(
                "위험 관리 매도 및 매수·매도 양방향 승인이 필요합니다."
            )
        seq = authorize(user, data, limits)
    with transaction.atomic():
        if action == "enable":
            manual.lock_owner(user)
        row = rows.select_for_update().get(pk=row.pk, revision=row.revision)
        now = timezone.now()
        current = runs.filter(strategy=row)
        reviews.version(row)
        if action == "stop":
            current.update(active=False, reason="사용자 중지")
        elif action == "pause":
            current.update(paused=True, reason="신규 매수 중지 · 보호 전용")
        elif action == "register":
            reviews.register(row, stocks, values["policy"])
            row.targets = stocks
        elif action == "stopTest" and row.paper.get("active"):
            row.paper.update(active=False, ended=now.timestamp())
        elif action == "test":
            if row.paper.get("active"):
                raise manual.Blocked("기존 모의 테스트를 먼저 종료하세요.")
            row.paper = paper.start(stocks, now, intraday, row.rules.get("risk"))
        elif action == "stopTest":
            raise manual.Blocked("진행 중인 테스트가 없습니다.")
        elif current.exists():
            raise manual.Blocked("자동 실행을 먼저 중지하세요.")
        elif action in ("edit", "archive") and row.paper.get("active"):
            raise manual.Blocked("모의 테스트를 먼저 종료하세요.")
        elif action == "archive":
            row.archived = True
        elif action == "edit":
            row.paper = {}
            row.name, row.rules, row.tests = values["name"], values["rules"], {}
        elif action == "backtest":
            row.targets, row.tests = stocks, tests
            reviews.Experiment.objects.create(
                version=reviews.version(row),
                market="NA",
                symbols=values["symbols"],
                policy={"model": "reference"},
                result=tests,
                status="REFERENCE",
            )
        elif action == "enable":
            experiment, until = reviews.admit(row, values, data, now)
            symbols = values["symbols"]
            selected = [
                r
                for r in experiment.policy.get("targets", row.targets)
                if r["symbol"] in symbols
            ]
            if len(selected) != len(symbols):
                raise manual.Blocked("테스트한 종목을 선택하세요.")
            for stock in selected:
                if float(limits[stock["currency"]]) <= 0 or (
                    stock["currency"] == "USD"
                ) != (experiment.market == "US"):
                    raise manual.Blocked("심사 시장과 통화별 한도를 확인하세요.")
            if (
                ProtectiveOrder.objects.filter(run__account_seq=seq, symbol__in=symbols)
                .exclude(status__in=["TRIGGERED", "CANCELED", "EXPIRED"])
                .exists()
            ):
                raise manual.Blocked("기존 조건주문 확인 필요")
            for other in runs.filter(account_seq=seq):
                if set(other.snapshot["symbols"]).intersection(symbols):
                    raise manual.Blocked("같은 계좌에서 이미 실행 중인 종목입니다.")
            row.runs.create(
                revision=row.revision,
                active=True,
                protection_until=until,
                review=experiment,
                account_seq=seq,
                suffix=limits["suffix"],
                expires=now + timedelta(days=limits["duration"]),
                snapshot={
                    "rules": row.rules,
                    "replaceConfirmed": True,
                    "accountRisk": values["accountRisk"],
                    "limits": limits,
                    "symbols": symbols,
                    "targets": selected,
                },
            )
        row.revision += 1
        row.save()
        if action == "edit":
            reviews.version(row)


@never_cache
@sensitive_post_parameters()
@api_view(["GET", "POST"])
def desk(request):
    if not request.is_secure() or not toss.owner(request.user):
        return Response(status=403)
    if request.method == "GET" and "performance" in request.GET:
        try:
            run = AutoRun.objects.get(
                strategy__user=request.user, pk=int(request.GET["performance"])
            )
            return Response(performance.realized(run))
        except (
            AutoRun.DoesNotExist,
            OSError,
            ValueError,
            TypeError,
            OverflowError,
            KeyError,
            ArithmeticError,
        ):
            return Response({"message": "체결 내역을 확인할 수 없습니다."}, status=409)
    if request.method == "POST":
        try:
            change(request.user, request.data)
        except manual.Blocked as exc:
            return Response({"detail": str(exc)}, status=409)
        except (
            RuleSet.DoesNotExist,
            ManualOrder.DoesNotExist,
            ArithmeticError,
            KeyError,
            TypeError,
            ValueError,
            IndexError,
            OSError,
        ):
            return Response(
                {"detail": "전략 또는 종목 정보를 다시 불러오세요."}, status=409
            )
    if "safety" in request.GET:
        now = timezone.now()
        runs = AutoRun.objects.filter(strategy__user=request.user, active=True)
        return Response(
            {
                "autoEnabled": settings.AUTO_ORDERS,
                "alerts": list(
                    runs.filter(paused=True)
                    .exclude(reason="")
                    .values_list("reason", flat=True)
                    .distinct()[:3]
                ),
                "active": runs.filter(paused=False, expires__gt=now).count(),
                "protectedCount": sum(
                    bool(
                        (r.paused or r.expires <= now)
                        and (r.protection_until or r.expires) > now
                    )
                    for r in runs
                ),
                "outstanding": ProtectiveOrder.objects.filter(
                    run__strategy__user=request.user
                )
                .exclude(status__in=["CANCELED", "TRIGGERED", "EXPIRED"])
                .count(),
                "unknown": ManualOrder.objects.filter(
                    user=request.user, status="UNKNOWN"
                ).count(),
                "worker": Monitor.objects.filter(
                    pk="live", updated__gt=now - timedelta(seconds=120)
                ).exists(),
            }
        )
    return state(request.user)
