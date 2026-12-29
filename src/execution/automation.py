from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from broker import MockBroker
from instruments import SAMPLES
from notification import refresh
from risk import available

from . import service
from .models import Account


class Schedule(serializers.Serializer):
    code = serializers.ChoiceField(choices=list(SAMPLES))
    side = serializers.ChoiceField(choices=["BUY", "SELL"])
    quantity = serializers.IntegerField(min_value=1, max_value=10)
    rounds = serializers.IntegerField(min_value=1, max_value=20)
    interval = serializers.ChoiceField(choices=[1, 5, 15, 60])


@api_view(["GET", "POST"])
@transaction.atomic
def plans(request):
    account = service.locked(request.user)
    active = account.plans.filter(status="RUNNING")
    if request.method == "POST":
        data = request.data
        if not isinstance(data, dict):
            return Response(status=400)
        if set(data) == {"stop"}:
            if data["stop"] == "all":
                active.update(status="STOPPED")
            elif type(data["stop"]) is int:
                if not active.filter(pk=data["stop"]).update(status="STOPPED"):
                    return Response(status=409)
            else:
                return Response(status=400)
        else:
            form = Schedule(data=data)
            if set(data) != set(form.fields) or not form.is_valid():
                return Response(status=400)
            args = form.validated_data
            code = args["code"]
            if account.halted or active.filter(code=code).exists():
                return Response(
                    {"detail": "긴급 중지 또는 동일 종목 실행 중"}, status=409
                )
            total = args["quantity"] * args["rounds"]
            if args["side"] == "BUY" and total * SAMPLES[code][1] > available(account):
                return Response({"detail": "모의 주문 가능 금액 부족"}, status=409)
            if (
                args["side"] == "SELL"
                and not account.positions.filter(
                    code=code, quantity__gte=total
                ).exists()
            ):
                return Response({"detail": "모의 보유 수량 부족"}, status=409)
            account.plans.create(
                **args, due=timezone.now() + timedelta(minutes=args["interval"])
            )
        refresh(account)
    history = account.plans.exclude(status="RUNNING").order_by("-id")[:10]
    return Response(
        {
            "halted": account.halted,
            "available": available(account),
            "market": [
                {"code": code, "name": row[0], "price": row[1]}
                for code, row in SAMPLES.items()
            ],
            "plans": list(active.values()) + list(history.values()),
            "logs": list(
                account.orders.filter(plan__isnull=False)
                .order_by("-created")
                .values(
                    "plan_id", "created", "status", "quantity", "code", "side", "reason"
                )[:20]
            ),
        }
    )


@transaction.atomic
def execute(account_id, plan_id):
    account = Account.objects.select_for_update().get(pk=account_id)
    plan = account.plans.filter(
        pk=plan_id, status="RUNNING", due__lte=timezone.now()
    ).first()
    if not plan:
        return
    if account.halted or not account.user.is_active:
        plan.status = "STOPPED"
    else:
        order, _ = service.submit(
            account.user,
            {
                "key": uuid5(
                    NAMESPACE_URL, f"quantflow:mock:{plan.pk}:{plan.completed}"
                ),
                "code": plan.code,
                "quantity": plan.quantity,
                "side": plan.side,
                "limit": None,
                "plan": plan,
            },
            MockBroker(),
        )
        if order.status == "FILLED":
            plan.completed += 1
            if plan.completed == plan.rounds:
                plan.status = "DONE"
            else:
                plan.due = timezone.now() + timedelta(minutes=plan.interval)
        else:
            plan.status = "BLOCKED"
    plan.save()
