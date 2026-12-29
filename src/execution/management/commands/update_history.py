import logging
from datetime import timedelta
from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from core import history, toss
from execution.models import DailyBar, Monitor, TradingDay


def update(market, symbol):
    end = timezone.now().astimezone(history.ZONES[market]).date() - timedelta(days=1)
    last = TradingDay.objects.filter(market=market).order_by("-day").first()
    if not last:
        raise ValueError("초기 달력 필요")
    day = last.day + timedelta(days=1)
    if day > end:
        return
    history.collect(market, symbol, day)
    while day <= end:
        row = toss.read("market-calendar/" + market, date=day.isoformat())["today"]
        if row["date"] != day.isoformat():
            raise ValueError
        hours = row["integrated"] if market == "KR" else row
        opened = bool(hours and hours.get("regularMarket"))
        count = DailyBar.objects.filter(
            day=day, market=market, symbol=symbol, source="TOSS"
        ).count()
        if count != (2 if opened else 0):
            raise ValueError("일봉·달력 불일치")
        TradingDay.objects.get_or_create(day=day, market=market, is_open=opened)
        day += timedelta(days=1)


class Command(BaseCommand):
    def handle(self, **options):
        while True:
            close_old_connections()
            for market, symbol in history.PROXIES.items():
                try:
                    update(market, symbol)
                    message = ""
                except Exception:  # noqa: BLE001
                    logging.getLogger(__name__).error("History update failed %s", market)
                    message = "시세 확인 필요"
                Monitor.objects.update_or_create(
                    key="history-" + market, defaults={"message": message}
                )
            sleep(3600)
