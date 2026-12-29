from decimal import DecimalException
from uuid import UUID

from django.conf import settings
from django.core.cache import cache
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from core import toss
from execution import manual
from execution.models import ManualOrder


class OrderTerms(serializers.Serializer):
    index = serializers.IntegerField(min_value=0)
    suffix = serializers.RegexField(r"^[0-9]{4}$")
    symbol = serializers.RegexField(r"^[A-Z0-9.-]{1,20}$")
    side = serializers.ChoiceField(choices=["BUY", "SELL"])
    price = serializers.DecimalField(max_digits=16, decimal_places=4)


class Draft(OrderTerms):
    quantity = serializers.IntegerField(min_value=1, max_value=1000000)


class Sizing(OrderTerms):
    percent = serializers.IntegerField(min_value=1, max_value=100)
    currency = serializers.ChoiceField(choices=["KRW", "USD"])


@never_cache
@api_view(["POST"])
def size(request):
    if (
        not settings.MANUAL_ORDERS
        or not request.is_secure()
        or not toss.owner(request.user)
    ):
        return Response(status=403)
    form = Sizing(data=request.data)
    if not form.is_valid() or set(request.data) != set(form.fields):
        return Response({"detail": "지정가와 주문 비율을 확인하세요."}, status=400)
    try:
        return Response(manual.size(**form.validated_data))
    except manual.Blocked as exc:
        return Response({"detail": str(exc)}, status=409)
    except (OSError, ValueError, TypeError, KeyError, IndexError, DecimalException):
        return Response({"detail": "주문 가능 정보 조회 실패"}, status=503)


def describe(order):
    return {
        "id": str(order.pk),
        "automatic": bool(order.run_id),
        "purpose": order.purpose,
        "symbol": order.symbol,
        "name": order.name,
        "suffix": order.suffix,
        "side": order.side,
        "quantity": order.quantity,
        "price": str(order.price),
        "currency": order.currency,
        "total": str(order.quantity * order.price),
        "status": order.status,
        "detail": order.detail,
        "created": order.created,
        "expires": order.created + manual.LIFETIME,
    }


@never_cache
@sensitive_post_parameters()
@api_view(["GET", "POST"])
def orders(request):
    if (
        not settings.MANUAL_ORDERS
        or not request.is_secure()
        or not toss.owner(request.user)
    ):
        return Response(status=403)
    user = request.user
    if request.method == "GET":
        records = ManualOrder.objects.filter(user=user).exclude(
            status__in=["PREVIEW", "EXPIRED"]
        )
        return Response([describe(row) for row in records.order_by("-created")[:10]])
    data = request.data
    if not isinstance(data, dict):
        return Response(status=400)
    try:
        if set(data) == {"confirm", "password", "live"}:
            if data["live"] is not True or not isinstance(data["password"], str):
                return Response(status=400)
            pk = UUID(str(data["confirm"]))
            if request.session.get("manual_preview") != str(pk):
                raise manual.Blocked("이 세션에서 확인한 주문만 전송할 수 있습니다.")
            key = f"manual-password:{user.pk}"
            if cache.get(key, 0) >= 5:
                return Response(
                    {"detail": "인증 시도 한도 초과 · 5분 후 다시 확인하세요."},
                    status=429,
                )
            if not user.check_password(data["password"]):
                cache.add(key, 0, 300)
                cache.incr(key)
                return Response(
                    {"detail": "QuantFlow 비밀번호를 확인하세요."}, status=403
                )
            order = manual.confirm(user, pk)
            request.session.pop("manual_preview", None)
            return Response(describe(order), status=202)
        form = Draft(data=data)
        if (
            set(data) != set(form.fields)
            or type(data["quantity"]) is not int
            or not form.is_valid()
        ):
            return Response({"detail": "지정가와 정수 수량을 확인하세요."}, status=400)
        order, capacity = manual.preview(user, **form.validated_data)
        request.session["manual_preview"] = str(order.pk)
        return Response({**describe(order), "capacity": capacity})
    except manual.Blocked as exc:
        return Response({"detail": str(exc)}, status=409)
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        DecimalException,
        ManualOrder.DoesNotExist,
    ):
        return Response(
            {"detail": "주문 정보를 확인할 수 없습니다. 거래 내역을 확인하세요."},
            status=503,
        )
