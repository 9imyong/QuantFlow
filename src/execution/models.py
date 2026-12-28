import uuid

from django.db import models as m


class Account(m.Model):
    user = m.OneToOneField("auth.User", on_delete=m.PROTECT)
    cash = m.PositiveBigIntegerField(default=10000000)
    halted = m.BooleanField(default=False)


class Position(m.Model):
    account = m.ForeignKey(Account, on_delete=m.PROTECT, related_name="positions")
    code = m.CharField(max_length=6)
    quantity = m.PositiveIntegerField()
    cost = m.PositiveBigIntegerField()

    class Meta:
        unique_together = ("account", "code")


class Order(m.Model):
    id = m.UUIDField(primary_key=True, default=uuid.uuid4)
    account = m.ForeignKey(Account, on_delete=m.PROTECT, related_name="orders")
    key = m.UUIDField()
    code = m.CharField(max_length=6)
    side = m.CharField(max_length=4)
    quantity = m.PositiveIntegerField()
    limit = m.PositiveBigIntegerField(null=True)
    status = m.CharField(max_length=16)
    reason = m.CharField(max_length=100, blank=True)
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("account", "key")


class Fill(m.Model):
    key = m.UUIDField(primary_key=True)
    order = m.ForeignKey(Order, on_delete=m.PROTECT, related_name="fills")
    quantity = m.PositiveIntegerField()
    price = m.PositiveBigIntegerField()
    created = m.DateTimeField(auto_now_add=True)


class Event(m.Model):
    order = m.ForeignKey(Order, on_delete=m.PROTECT, related_name="events")
    status = m.CharField(max_length=16)
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("id",)
