import logging
from time import sleep

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, connection

from core import paper
from execution import auto
from execution.models import Monitor


class Command(BaseCommand):
    help = "Run the paper or live evaluator as a singleton."

    def add_arguments(self, parser):
        parser.add_argument("kind", choices=["paper", "live"])
        parser.add_argument("--once", action="store_true")

    def handle(self, kind, once, **options):
        if not settings.TOSS_ENABLED:
            raise CommandError("토스 연결 비활성")
        key = 94021 if kind == "live" else 94022
        while True:
            close_old_connections()
            lock = connection.copy()
            try:
                with lock.cursor() as cur:
                    cur.execute("SELECT pg_try_advisory_lock(%s)", [key])
                    if not cur.fetchone()[0]:
                        raise CommandError("다른 워커가 실행 중입니다.")
                if kind == "paper":
                    paper.cycle()
                elif settings.AUTO_ORDERS:
                    auto.cycle()
                Monitor.objects.update_or_create(key=kind, defaults={"message": ""})
            except CommandError:
                raise
            except Exception:
                logging.getLogger(__name__).error("Worker cycle failed: %s", kind)
                if once:
                    raise
            finally:
                lock.close()
            if once:
                return
            sleep(60)
