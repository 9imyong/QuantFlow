from types import SimpleNamespace

from core.performance import match


def test_partial_realized():
    orders = []
    fills = {}
    for side, qty, amount in [("BUY", 4, 400), ("SELL", 2, 250)]:
        fields = {"symbol": "AAPL", "side": side, "currency": "USD"}
        orders.append(SimpleNamespace(**fields, broker_id=side, quantity=4))
        fills[side] = {
            **fields,
            "execution": {
                "filledQuantity": str(qty),
                "filledAmount": str(amount),
                "commission": "2",
                "tax": "0",
            },
        }
    assert "message" in match(orders, {})
    assert "message" in match(orders[1:], fills.copy())
    assert match(orders, fills) == {"gains": {"USD": "47"}}
