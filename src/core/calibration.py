"""Monte Carlo family check under a fixed driftless synthetic price model."""

from math import exp, sqrt
from random import Random

from .history import PROXIES
from .research import evaluate


def sample(days, rng, start, volume, vol):
    rows = []
    prev = start
    for day in days:
        o = prev * exp(rng.gauss(0, vol * sqrt(0.35)) - 0.5 * vol**2 * 0.35)
        prices = [o]
        for _ in range(6):
            prices.append(
                prices[-1]
                * exp(rng.gauss(0, vol * sqrt(0.65 / 6)) - 0.5 * vol**2 * 0.65 / 6)
            )
        prev = prices[-1]
        rows.append([day, o, max(prices), min(prices), prev, volume])
    return rows


def check(family, days, *, runs=200, seed=20261229):
    rng = Random(seed)
    hits = 0
    for i in range(runs):
        vol = (0.015, 0.025, 0.035)[i % 3]
        market = family[0].market
        book = {
            PROXIES[market]: sample(
                days, rng, 100 if market == "US" else 50000, 1000000, vol
            )
        }
        # The unit of failure is any pass in the preregistered family.
        if any(evaluate(exp, book)["passed"] for exp in family):
            hits += 1
    return {
        "seed": seed,
        "runs": runs,
        "falsePositives": hits,
        "rate": hits / runs,
        "family": [exp.pk for exp in family],
        "passed": runs >= 200 and hits / runs <= 0.05,
    }
