from random import Random

from instruments import SAMPLES


def quote(code: str) -> dict:
    name, price, change = SAMPLES[code]
    rng = Random(code)
    bars = []
    close = price
    for i in reversed(range(90)):
        start = close - rng.randint(-6, 8) * 100
        bars.append(
            {
                "time": 1735689600 + i * 60,
                "open": start,
                "close": close,
                "high": max(start, close) + rng.randrange(4) * 100,
                "low": min(start, close) - rng.randrange(4) * 100,
                "volume": rng.randint(1000, 50000),
            }
        )
        close = start
    return {
        "code": code,
        "name": name,
        "price": price,
        "change": change,
        "bars": bars[::-1],
    }
