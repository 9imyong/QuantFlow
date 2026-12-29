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
    plan = m.ForeignKey("Plan", null=True, on_delete=m.PROTECT, related_name="orders")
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


class Plan(m.Model):
    account = m.ForeignKey(Account, on_delete=m.PROTECT, related_name="plans")
    code = m.CharField(max_length=6)
    side = m.CharField(max_length=4)
    quantity = m.PositiveIntegerField()
    interval = m.PositiveIntegerField()
    rounds = m.PositiveIntegerField()
    completed = m.PositiveIntegerField(default=0)
    status = m.CharField(max_length=12, default="RUNNING")
    due = m.DateTimeField(db_index=True)
    created = m.DateTimeField(auto_now_add=True)


class StrategyTrial(m.Model):
    user = m.ForeignKey("auth.User", on_delete=m.CASCADE)
    symbol = m.CharField(max_length=20)
    name = m.CharField(max_length=200)
    config = m.JSONField()
    results = m.JSONField()
    created = m.DateTimeField(auto_now_add=True)
    adopted = m.CharField(max_length=20, blank=True, default="")

    class Meta:
        constraints = (
            m.UniqueConstraint(
                fields=["user", "symbol"],
                condition=~m.Q(adopted=""),
                name="one_active_strategy_per_symbol",
            ),
        )


class ManualOrder(m.Model):
    rationale = m.CharField(max_length=150, blank=True)
    run = m.ForeignKey("AutoRun", null=True, on_delete=m.PROTECT, related_name="orders")
    signal_date = m.DateField(null=True)
    purpose = m.CharField(max_length=10, default="SIGNAL")

    class Meta:
        constraints = (
            m.UniqueConstraint(
                fields=["account_seq", "symbol", "signal_date", "purpose"],
                name="single_signal_order_per_day",
            ),
        )

    id = m.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = m.ForeignKey("auth.User", on_delete=m.PROTECT)
    account_seq = m.BigIntegerField()
    suffix = m.CharField(max_length=4)
    symbol = m.CharField(max_length=20)
    name = m.CharField(max_length=200)
    side = m.CharField(max_length=4)
    price = m.DecimalField(max_digits=16, decimal_places=4)
    quantity = m.PositiveIntegerField()
    currency = m.CharField(max_length=3)
    status = m.CharField(max_length=16, default="PREVIEW")
    created = m.DateTimeField(auto_now_add=True)
    updated = m.DateTimeField(auto_now=True)
    broker_id = m.TextField(blank=True)
    detail = m.CharField(max_length=200, blank=True)


class RuleSet(m.Model):
    user = m.ForeignKey("auth.User", on_delete=m.CASCADE)
    name = m.CharField(max_length=60)
    revision = m.PositiveIntegerField(default=1)
    rules = m.JSONField()
    targets = m.JSONField(default=list)
    tests = m.JSONField(default=dict)
    paper = m.JSONField(default=dict)
    archived = m.BooleanField(default=False)


class AutoRun(m.Model):
    protection_until = m.DateTimeField(null=True)
    paused = m.BooleanField(default=False)
    review = m.ForeignKey("Experiment", null=True, on_delete=m.PROTECT)
    strategy = m.ForeignKey(RuleSet, on_delete=m.PROTECT, related_name="runs")
    revision = m.PositiveIntegerField()
    snapshot = m.JSONField()
    account_seq = m.BigIntegerField()
    suffix = m.CharField(max_length=4)
    created = m.DateTimeField(auto_now_add=True)
    expires = m.DateTimeField()
    active = m.BooleanField(default=False)
    spent = m.JSONField(default=dict)
    peaks = m.JSONField(default=dict)
    notes = m.JSONField(default=dict)
    reason = m.CharField(max_length=200, blank=True)


class StrategyVersion(m.Model):
    strategy = m.ForeignKey(RuleSet, on_delete=m.PROTECT, related_name="versions")
    revision = m.PositiveIntegerField()
    name = m.CharField(max_length=60)
    rules = m.JSONField()
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("strategy", "revision")


class Experiment(m.Model):
    version = m.ForeignKey(
        StrategyVersion, on_delete=m.PROTECT, related_name="experiments"
    )
    market = m.CharField(max_length=2)
    symbols = m.JSONField()
    policy = m.JSONField()
    registered = m.DateTimeField(auto_now_add=True)
    fingerprint = m.CharField(max_length=64, blank=True)
    status = m.CharField(max_length=16, default="REGISTERED")
    result = m.JSONField(default=dict)
    reviewed = m.DateTimeField(null=True)
    safety = m.JSONField(default=dict)


class DailyBar(m.Model):
    market = m.CharField(max_length=2)
    symbol = m.CharField(max_length=20)
    day = m.DateField()
    source = m.CharField(max_length=32)
    adjusted = m.BooleanField()
    values = m.JSONField()
    imported = m.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("market", "symbol", "day", "source", "adjusted")


class TradingDay(m.Model):
    market = m.CharField(max_length=2)
    day = m.DateField()
    is_open = m.BooleanField()

    class Meta:
        unique_together = ("market", "day")


class BrokerEvent(m.Model):
    order = m.ForeignKey(ManualOrder, on_delete=m.PROTECT, related_name="history")
    status = m.CharField(max_length=24)
    filled = m.PositiveIntegerField(default=0)
    execution = m.JSONField(default=dict)
    created = m.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("pk",)


class ProtectiveOrder(m.Model):
    id = m.UUIDField(primary_key=True, default=uuid.uuid4)
    run = m.ForeignKey(AutoRun, on_delete=m.PROTECT, related_name="guards")
    symbol = m.CharField(max_length=20)
    quantity = m.PositiveIntegerField()
    trigger = m.DecimalField(max_digits=16, decimal_places=4)
    broker_id = m.TextField(blank=True)
    status = m.CharField(max_length=24)
    updated = m.DateTimeField(auto_now=True)
    history = m.JSONField(default=list)

    class Meta:
        constraints = (
            m.UniqueConstraint(
                fields=["run", "symbol"],
                condition=~m.Q(status__in=["CANCELED", "TRIGGERED", "EXPIRED"]),
                name="one_protection_per_run_symbol",
            ),
        )


class Monitor(m.Model):
    key = m.CharField(max_length=64, primary_key=True)
    updated = m.DateTimeField(auto_now=True)
    message = m.CharField(max_length=200, blank=True)


class AccountRisk(m.Model):
    account_seq = m.BigIntegerField(primary_key=True)
    peak = m.DecimalField(max_digits=26, decimal_places=6)
    updated = m.DateTimeField(auto_now=True)
