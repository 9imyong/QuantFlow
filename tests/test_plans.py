from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from execution.automation import execute
from execution.models import Plan
from execution.service import halt

pytestmark = pytest.mark.django_db
config = {"code": "005930", "quantity": 1, "side": "BUY", "rounds": 2, "interval": 1}


@pytest.fixture
def client(django_user_model):
    api = APIClient()
    api.force_login(django_user_model.objects.create_user("planner"))
    return api


def due(plan):
    plan.due = timezone.now() - timedelta(minutes=10)
    plan.save(update_fields=["due"])
    execute(plan.account_id, plan.pk)
    plan.refresh_from_db()


def test_no_duplicate_or_catchup(client):
    url = "/api/mock/plans"
    assert client.post(url, config, format="json").status_code == 200
    assert client.post(url, config, format="json").status_code == 409
    plan = Plan.objects.get()
    execute(plan.account_id, plan.pk)
    assert not plan.orders.exists()
    due(plan)
    execute(plan.account_id, plan.pk)
    assert plan.orders.count() == 1 and plan.due > timezone.now()
    due(plan)
    assert plan.completed == 2 and plan.status == "DONE"
    assert plan.account.cash == 10000000 - 2 * 73800


def test_halt_and_stop(client):
    url = "/api/mock/plans"
    client.post(url, config, format="json")
    plan = Plan.objects.get()
    halt(plan.account.user, True)
    halt(plan.account.user, False)
    due(plan)
    assert plan.status == "STOPPED" and not plan.orders.exists()
    client.post(url, config, format="json")
    client.post(url, {"stop": "all"}, format="json")
    assert not Plan.objects.filter(status="RUNNING").exists()


def test_risk_rejection_blocks_plan(client):
    url = "/api/mock/plans"
    assert (
        client.post(url, {**config, "mode": "LIVE"}, format="json").status_code == 400
    )
    client.post(url, config, format="json")
    plan = Plan.objects.get()
    plan.account.cash = 0
    plan.account.save()
    due(plan)
    due(plan)
    assert plan.status == "BLOCKED" and plan.orders.get().status == "REJECTED"
