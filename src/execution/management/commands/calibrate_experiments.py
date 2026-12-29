from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import calibration, history
from execution.models import Experiment


class Command(BaseCommand):
    help = "Run seeded null simulations for all registered ETF variants over a common interval."

    def add_arguments(self, parser):
        parser.add_argument("experiment", type=int)
        parser.add_argument("--runs", type=int, default=200)

    def handle(self, experiment, runs, **options):
        exp = Experiment.objects.get(pk=experiment)
        if not 200 <= runs <= 10000 or exp.symbols != [history.PROXIES[exp.market]]:
            raise CommandError("200~10000회, 지수 ETF만 지원")
        family = list(
            Experiment.objects.select_related("version")
            .filter(
                market=exp.market,
                symbols=exp.symbols,
                version__strategy__user=exp.version.strategy.user,
                policy__start=exp.policy["start"],
                policy__end=exp.policy["end"],
            )
            .order_by("pk")
        )
        if any(x.status not in {"PASSED", "HOLD", "FAILED"} for x in family):
            raise CommandError("등록한 실험을 모두 평가하세요.")
        book, _, _ = history.load(exp)
        result = calibration.check(
            family, [r[0] for r in book[exp.symbols[0]]], runs=runs
        )
        with transaction.atomic():
            for member in family:
                member.result["calibration"] = result
                member.save(update_fields=["result"])
        self.stdout.write(str(result))
