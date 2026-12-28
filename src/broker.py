from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid5


@dataclass(frozen=True)
class Receipt:
    key: UUID
    quantity: int
    price: int


class Broker(Protocol):
    def submit(
        self,
        order_id: UUID,
        code: str,
        side: str,
        quantity: int,
        limit: int | None,
        price: int,
    ) -> Receipt | None: ...


class MockBroker:
    """Fixed quote. At most ten shares can trade against the sample book."""

    def submit(
        self,
        order_id: UUID,
        code: str,
        side: str,
        quantity: int,
        limit: int | None,
        price: int,
    ) -> Receipt | None:
        if limit is not None and (price > limit if side == "BUY" else price < limit):
            return None
        return Receipt(uuid5(order_id, "sample"), min(quantity, 10), price)
