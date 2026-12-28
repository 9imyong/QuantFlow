from instruments import SAMPLES


def apply_fill(account, order, fill):
    position, _ = account.positions.get_or_create(
        code=order.code, defaults={"quantity": 0, "cost": 0}
    )
    amount = fill.quantity * fill.price
    if order.side == "BUY":
        account.cash -= amount
        position.cost += amount
        position.quantity += fill.quantity
    else:
        position.cost -= position.cost * fill.quantity // position.quantity
        position.quantity -= fill.quantity
        account.cash += amount
    position.save()
    account.save(update_fields=["cash"])


def summary(account):
    positions = [
        {
            "code": p.code,
            "quantity": p.quantity,
            "cost": p.cost,
            "value": p.quantity * SAMPLES[p.code][1],
        }
        for p in account.positions.filter(quantity__gt=0)
    ]
    return {
        "positions": positions,
        "equity": account.cash + sum(p["value"] for p in positions),
    }
