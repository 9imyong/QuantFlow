"""Historical inputs are append-only. The benchmark is selected before evaluation."""

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from core import toss
from execution.models import DailyBar, TradingDay

PROXIES = {"KR": "069500", "US": "SPY"}
ZONES = {"KR": ZoneInfo("Asia/Seoul"), "US": ZoneInfo("America/New_York")}


def save(market, symbol, day, source, adjusted, prices):
    numbers = list(map(Decimal, map(str, prices)))
    if any(not v.is_finite() for v in numbers):
        raise ValueError("비정상 일봉")
    o, h, l, c, v = numbers
    if (
        not 0 < l <= min(o, c) <= max(o, c) <= h
        or v < 0
        or day >= timezone.now().astimezone(ZONES[market]).date()
    ):
        raise ValueError("미확정 일봉 또는 가격 오류")
    values = [str(n.normalize()) for n in numbers]
    row, _ = DailyBar.objects.get_or_create(
        market=market,
        symbol=symbol,
        day=day,
        source=source,
        adjusted=adjusted,
        defaults={"values": values},
    )
    if row.values != values:
        raise ValueError(f"{symbol} {day} 기존 일봉과 불일치")


def collect(market, symbol, start):
    if not toss.SYMBOL.fullmatch(symbol):
        raise ValueError("종목 코드 확인 필요")
    for adjusted in (False, True):
        seen = set()
        params = {
            "symbol": symbol,
            "interval": "1d",
            "count": 200,
            "adjusted": str(adjusted).lower(),
        }
        while True:
            page = toss.read("candles", **params)
            oldest = None
            with transaction.atomic():
                for row in page["candles"]:
                    if row["currency"] != ("USD" if market == "US" else "KRW"):
                        raise ValueError("시장·통화 불일치")
                    dt = datetime.fromisoformat(row["timestamp"])
                    if dt.tzinfo is None:
                        raise ValueError("거래일 시간대 누락")
                    d = dt.astimezone(ZONES[market]).date()
                    oldest = min(oldest or d, d)
                    if start <= d < timezone.now().astimezone(ZONES[market]).date():
                        save(
                            market,
                            symbol,
                            d,
                            "TOSS",
                            adjusted,
                            [
                                row[f]
                                for f in (
                                    "openPrice",
                                    "highPrice",
                                    "lowPrice",
                                    "closePrice",
                                    "volume",
                                )
                            ],
                        )
            nxt = page.get("nextBefore")
            if not nxt or (oldest and oldest <= start):
                break
            if nxt in seen or not oldest:
                raise ValueError("일봉 페이지 중복")
            seen.add(nxt)
            params["before"] = nxt


@transaction.atomic
def official(market, rows, calendar):
    for row in rows:
        if calendar:
            d = date.fromisoformat(row["day"])
            if row["open"] not in ("0", "1"):
                raise ValueError("거래일 구분 오류")
            existing, _ = TradingDay.objects.get_or_create(
                market=market, day=d, defaults={"is_open": row["open"] == "1"}
            )
            if existing.is_open != (row["open"] == "1"):
                raise ValueError("거래일 충돌")
        else:
            if market != "KR":
                raise ValueError("국내 공식 시세만 지원")
            save(
                market,
                row["srtnCd"].removeprefix("A"),
                date.fromisoformat(row["basDt"]),
                "FSC",
                False,
                [row[k] for k in ("mkp", "hipr", "lopr", "clpr", "trqu")],
            )


def load(exp):
    start = date.fromisoformat(exp.policy["start"])
    end = date.fromisoformat(exp.policy["end"])
    days = list(
        TradingDay.objects.filter(market=exp.market, day__range=(start, end))
        .order_by("day")
        .values_list("day", "is_open")
    )
    if len(days) != (end - start).days + 1:
        raise ValueError("시장 거래일 달력 부족")
    dates = [d for d, opened in days if opened]
    if len(dates) < 553:
        raise ValueError("준비·검증 구간 일봉 부족")
    inputs = {}
    sources = {}
    raw = {}
    symbols = set(exp.symbols) | {PROXIES[exp.market]}
    for symbol in sorted(symbols):
        prices = {}
        for d, source, adj, values in DailyBar.objects.filter(
            market=exp.market, symbol=symbol, day__range=(start, end)
        ).values_list("day", "source", "adjusted", "values"):
            prices.setdefault(d, {})[source + str(int(adj))] = values
        if set(prices) != set(dates):
            raise ValueError(symbol + " 거래일 누락 또는 초과")
        bars = []
        for d in dates:
            p = prices[d]
            if "TOSS0" not in p or "TOSS1" not in p:
                raise ValueError(symbol + " 원주가·수정주가 누락")
            if "FSC0" in p and p["FSC0"][:4] != p["TOSS0"][:4]:
                raise ValueError(symbol + " 공식 시세 불일치")
            bars.append([d.isoformat(), *map(float, p["TOSS1"])])
        inputs[symbol] = bars
        raw[symbol] = [prices[d]["TOSS0"] for d in dates]
        sources[symbol] = sum("FSC0" in p for p in prices.values())
    digest = hashlib.sha256(
        json.dumps([inputs, raw, sources], sort_keys=True).encode()
    ).hexdigest()
    return inputs, digest, sources
