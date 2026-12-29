import logging
import os
from datetime import timedelta
from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from core.health import notify
from execution.ledger import expire_stale
from execution.models import AutoRun, Monitor


def check():
    expire_stale()
    cutoff = timezone.now() - timedelta(seconds=120)
    for kind in ("live", "paper"):
        if kind == "live" and os.getenv("WATCH_PAPER_ONLY") == "1":
            continue
        if not Monitor.objects.filter(pk=kind, updated__gt=cutoff).exists():
            logging.getLogger(__name__).error("Worker heartbeat missing: %s", kind)
            if kind == "live":
                AutoRun.objects.filter(active=True).update(
                    paused=True, reason="감시 지연 · 신규 매수 중단"
                )
            notify(kind + " worker missing")
    if Monitor.objects.filter(key__startswith="history-").exclude(message="").exists():
        notify("history incomplete")


class Command(BaseCommand):
    help = "Monitor signal heartbeats independently."

    def handle(self, **options):
        sleep(120)
        while True:
            close_old_connections()
            try:
                check()
            except Exception:  # noqa: BLE001
                logging.getLogger(__name__).error("Cannot verify signal worker")
            sleep(20)
