import csv
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from core import history


class Command(BaseCommand):
    help = "Load daily Toss candles, a session calendar, or a Korean public price CSV."

    def add_arguments(self, parser):
        parser.add_argument("market", choices=["KR", "US"])
        parser.add_argument("--start", type=date.fromisoformat)
        parser.add_argument("--symbols", nargs="+")
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--calendar")
        source.add_argument("--fsc")

    def handle(self, market, start, symbols, calendar, fsc, **options):
        if calendar or fsc:
            with open(calendar or fsc, encoding="utf-8-sig") as f:
                history.official(market, csv.DictReader(f), bool(calendar))
        elif start:
            for symbol in symbols or [history.PROXIES[market]]:
                history.collect(market, symbol, start)
        else:
            raise CommandError("--start 또는 CSV 입력 필요")
