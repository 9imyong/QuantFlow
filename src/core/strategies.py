"""Read-only market simulations. Selection records never submit orders."""

from math import isfinite
from statistics import fmean

from django.contrib.auth.models import User
from django.db import transaction
from django.views.decorators.cache import never_cache
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from core import toss
from execution.models import StrategyTrial

RULES = ("trend", "breakout", "reversion")


class Config(serializers.Serializer):
    symbol = serializers.RegexField(r"^[A-Z0-9.-]{1,20}$")
    days = serializers.ChoiceField(choices=(30, 60, 120))
    period = serializers.ChoiceField(choices=(5, 10, 20, 40))
    target = serializers.DecimalField(
        max_digits=6, decimal_places=2, min_value=0, max_value=9999
    )
    loss = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100
    )
    fee = serializers.DecimalField(
        max_digits=4, decimal_places=2, min_value=0, max_value=10
    )


def signal(rule, prior, close, holding):
    mean = fmean([*prior[1:], close])
    if rule == "trend":
        return close > mean
    if rule == "breakout":
        return close >= mean if holding else close > max(prior)
    return close < mean if holding else close <= mean * 0.97


def evaluate(rows, config):
    days, period = config["days"], config["period"]
    fee = float(config["fee"]) / 100
    start = len(rows) - days
    if start < period + 1:
        raise ValueError
    opens = [float(r["openPrice"]) for r in rows]
    closes = [float(r["closePrice"]) for r in rows]
    if any(not isfinite(v) or v <= 0 for v in opens + closes):
        raise ValueError
    benchmark = closes[-1] * (1 - fee) / (opens[start] * (1 + fee)) - 1
    results = {}
    for rule in RULES:
        cash, shares, peak, drawdown, trades = 1, 0, 1, 0, 0
        curve = [0]
        for i in range(start, len(rows)):
            long = signal(
                rule, closes[i - period - 1 : i - 1], closes[i - 1], bool(shares)
            )
            if long and not shares:
                shares = cash / (opens[i] * (1 + fee))
                cash = 0
                trades += 1
            elif not long and shares:
                cash = shares * opens[i] * (1 - fee)
                shares = 0
                trades += 1
            equity = cash + shares * closes[i] * (1 - fee)
            peak = max(peak, equity)
            drawdown = max(drawdown, 1 - equity / peak)
            curve.append(round((equity - 1) * 100, 6))
        gain = curve[-1]
        loss = round(drawdown * 100, 6)
        results[rule] = {
            "gain": gain,
            "drawdown": loss,
            "trades": trades,
            "curve": curve,
            "eligible": trades > 0
            and gain > 0
            and gain >= float(config["target"])
            and loss <= float(config["loss"]),
            "long": signal(rule, closes[-period - 1 : -1], closes[-1], bool(shares)),
        }
    return {
        "start": rows[start]["timestamp"][:10],
        "end": rows[-1]["timestamp"][:10],
        "benchmark": round(benchmark * 100, 6),
        "rules": results,
    }


def bars(symbol):
    rows = toss.read(
        "candles", symbol=symbol, interval="1d", count=200, adjusted="true"
    )["candles"]
    # Exclude the newest daily candle even when the market may already be closed.
    return sorted(rows, key=lambda row: row["timestamp"])[:-1]


def payload(trial):
    return {
        key: getattr(trial, key)
        for key in ("id", "name", "symbol", "created", "config", "adopted", "results")
    }


@never_cache
@api_view(["GET", "POST"])
def strategies(request):
    if not toss.owner(request.user):
        return Response(status=403)
    trials = StrategyTrial.objects.filter(user=request.user).order_by("-created")
    if request.method == "GET":
        return Response(
            {
                "selected": [payload(t) for t in trials.exclude(adopted="")],
                "recent": [payload(t) for t in trials[:10]],
            }
        )
    data = request.data
    if not isinstance(data, dict):
        return Response(status=400)
    if set(data) == {"id", "adopted"}:
        rule = data["adopted"]
        if type(data["id"]) is not int or rule not in (*RULES, ""):
            return Response(status=400)
        with transaction.atomic():
            User.objects.select_for_update().get(pk=request.user.pk)
            trial = trials.filter(pk=data["id"]).first()
            if not trial:
                return Response(status=404)
            if rule:
                if not trial.results["rules"][rule]["eligible"]:
                    return Response({"detail": "채택 기준 미달"}, status=409)
                trials.filter(symbol=trial.symbol).exclude(adopted="").update(
                    adopted=""
                )
            trial.adopted = rule
            trial.save(update_fields=["adopted"])
            return Response(payload(trial))
    form = Config(data=data)
    if set(data) != set(form.fields) or not form.is_valid():
        return Response({"detail": "입력 범위를 확인하세요."}, status=400)
    config = dict(form.data)
    symbol = config["symbol"]
    try:
        info = toss.instrument(symbol)
        rows = bars(symbol)
        results = evaluate(rows, config)
    except (OSError, TypeError, ValueError, KeyError, IndexError):
        return Response(
            {
                "detail": "일봉을 불러오지 못했거나 기간이 부족합니다. 종목과 기간을 확인하세요."
            },
            status=422,
        )
    trial = trials.create(
        user=request.user,
        name=info["name"],
        symbol=symbol,
        config=config,
        results=results,
    )
    return Response(payload(trial), status=201)
