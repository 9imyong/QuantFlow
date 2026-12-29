from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.history import load
from core.reviews import CHECKS
from execution.models import Experiment


class Command(BaseCommand):
    help = "Record operator safety verification. Does not enable or submit orders."

    def add_arguments(self, parser):
        parser.add_argument("experiment", type=int)
        parser.add_argument("--evidence", required=True)
        for key in CHECKS:
            parser.add_argument("--" + key, action="store_true")

    @transaction.atomic
    def handle(self, experiment, evidence, **options):
        exp = Experiment.objects.select_for_update().get(pk=experiment)
        row = exp.version.strategy
        if (
            exp.status != "PASSED"
            or not exp.result.get("passed")
            or not exp.result.get("calibration", {}).get("passed")
            or exp.pk not in exp.result.get("calibration", {}).get("family", [])
            or not evidence.strip()
            or not all(options[k] for k in CHECKS)
            or exp.version.rules != row.rules
            or exp.policy["model"] != row.rules.get("model", "custom")
            or load(exp)[1] != exp.fingerprint
            or not row.paper.get("ended")
            or row.paper["started"] < exp.registered.timestamp()
            or sorted(row.paper["positions"]) != exp.symbols
            or not all(p["trades"] for p in row.paper["positions"].values())
        ):
            raise CommandError(
                "검증 통과·자료 일치·전진 모의 및 모든 운영 점검 근거 필요"
            )
        exp.reviewed = timezone.now()
        exp.safety = {k: True for k in CHECKS}
        exp.safety.update(evidence=evidence, paper=row.paper)
        exp.status = "REVIEWED"
        exp.save()
