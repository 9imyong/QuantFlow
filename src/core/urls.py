from django.conf import settings
from django.contrib import auth
from django.db import transaction
from django.db.models import Q
from django.middleware.csrf import get_token
from django.urls import path
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers as s
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from broker import MockBroker
from core import manual, rulesets, strategies, toss
from execution import automation, service
from execution.models import Order
from instruments import SAMPLES
from market import quote
from portfolio import summary
from risk import OPEN, available


class RequestOrder(s.Serializer):
    key = s.UUIDField()
    code = s.ChoiceField(choices=list(SAMPLES))
    side = s.ChoiceField(choices=["BUY", "SELL"])
    quantity = s.IntegerField(min_value=1, max_value=1000000)
    limit = s.IntegerField(
        min_value=1, max_value=100000000, allow_null=True, default=None
    )


class OrderView(s.ModelSerializer):
    fills = s.SerializerMethodField()
    events = s.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            "id",
            "code",
            "side",
            "quantity",
            "limit",
            "status",
            "reason",
            "created",
            "fills",
            "events",
        )

    def get_fills(self, obj):
        return [
            {"price": f.price, "quantity": f.quantity, "created": f.created}
            for f in obj.fills.all()
        ]

    def get_events(self, obj):
        return [{"status": e.status, "created": e.created} for e in obj.events.all()]


def identity(request):
    return Response(
        {
            "user": request.user.username if request.user.is_authenticated else None,
            "toss": toss.owner(request.user),
            "manual": settings.MANUAL_ORDERS
            and toss.owner(request.user)
            and request.is_secure(),
            "csrf": get_token(request),
        }
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def session(request):
    return identity(request)


@api_view(["POST"])
@permission_classes([AllowAny])
@csrf_protect
def login(request):
    if not isinstance(request.data, dict) or not all(
        isinstance(request.data.get(k), str) for k in ("username", "password")
    ):
        return Response(status=400)
    user = auth.authenticate(
        request, username=request.data["username"], password=request.data["password"]
    )
    if not user:
        return Response({"detail": "로그인 정보를 확인하세요."}, status=403)
    auth.login(request, user)
    request.user = user
    return identity(request)


@api_view(["POST"])
def logout(request):
    auth.logout(request)
    return identity(request)


@api_view(["GET"])
@transaction.atomic
def state(request):
    account = service.locked(request.user)
    recent = account.orders.order_by("-created").values("id")[:50]
    orders = (
        account.orders.filter(Q(id__in=recent) | Q(status__in=OPEN))
        .order_by("-created")
        .prefetch_related("fills", "events")
    )
    return Response(
        dict(
            mode="MOCK",
            cash=account.cash,
            available=available(account),
            halted=account.halted,
            **summary(account),
            market=[quote(code) for code in SAMPLES],
            orders=OrderView(orders, many=True).data,
        )
    )


@api_view(["POST"])
def orders(request):
    data = RequestOrder(data=request.data)
    data.is_valid(raise_exception=True)
    if (
        set(request.data) - set(data.fields)
        or type(request.data["quantity"]) is not int
        or (
            request.data.get("limit") is not None
            and type(request.data["limit"]) is not int
        )
    ):
        return Response(status=400)
    order, new = service.submit(request.user, data.validated_data, MockBroker())
    return Response(OrderView(order).data, status=201 if new else 200)


@api_view(["POST"])
def cancel(request):
    if not isinstance(request.data, dict):
        return Response(status=400)
    pk = s.UUIDField().run_validation(request.data.get("id"))
    return Response(OrderView(service.cancel(request.user, pk)).data)


@api_view(["POST"])
def halt(request):
    if (
        not isinstance(request.data, dict)
        or type(request.data.get("halted")) is not bool
    ):
        return Response(status=400)
    service.halt(request.user, request.data["halted"])
    return Response({"halted": request.data["halted"]})


urlpatterns = [
    path("api/rulesets", rulesets.desk),
    path("api/manual-orders", manual.orders),
    path("api/manual-orders/size", manual.size),
    path("api/strategies", strategies.strategies),
    path("api/mock/plans", automation.plans),
    path("api/toss/<str:kind>", toss.snapshot),
    path("api/session", session),
    path("api/login", login),
    path("api/logout", logout),
    path("api/state", state),
    path("api/orders", orders),
    path("api/cancel", cancel),
    path("api/halt", halt),
]
