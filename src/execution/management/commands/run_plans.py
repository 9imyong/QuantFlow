from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from execution.automation import execute
from execution.models import Plan


class Command(BaseCommand):
    help = "Run due mock schedules"

    def handle(self, **options):
        while True:
            close_old_connections()
            due = Plan.objects.filter(status="RUNNING", due__lte=timezone.now())
            for account, plan in due.order_by("due").values_list("account_id", "pk")[
                :100
            ]:
                execute(account, plan)
            sleep(3)
