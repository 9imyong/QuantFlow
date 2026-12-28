from django.db import transaction

from execution.models import Account


@transaction.atomic
def account_for(user) -> Account:
    account, new = Account.objects.get_or_create(user=user)
    if new:
        account.positions.create(code="005930", quantity=25, cost=1750000)
        account.positions.create(code="000660", quantity=10, cost=1850000)
    return account
