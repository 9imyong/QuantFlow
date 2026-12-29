from pathlib import Path

from django.contrib.auth.models import User
from django.db import transaction

credentials = dict(
    line.split("=", 1)
    for line in Path("/run/secrets/logininfo").read_text().splitlines()
    if line.strip() and not line.startswith("#")
)
name = credentials["loginid"].strip()
password = credentials["passwd"]
if not name or not password.strip():
    raise ValueError("Missing login credentials")

with transaction.atomic():
    if User.objects.exclude(username=name).exists():
        raise ValueError("Unexpected account in tunnel database")
    account, created = User.objects.get_or_create(username=name)
    if created or not account.check_password(password):
        account.set_password(password)
        account.save()
