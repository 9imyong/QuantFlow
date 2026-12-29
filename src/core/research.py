"""Deterministic daily portfolio replay. Only previous completed bars enter decisions."""

from datetime import date
from itertools import combinations, pairwise
from math import prod, sqrt
from statistics import NormalDist, fmean, stdev

from core import protection, signals

from .history import PROXIES


def trend(series, before, band=0.02):
    return signals.trend([x[4] for x in series[before - 200 : before]], band)


def features(bars, i):
    closes = [r[4] for r in bars[i - 253 : i]]
    vol = stdev(b / a - 1 for a, b in zip(closes[-61:-1], closes[-60:])) * sqrt(252)
    momentum = closes[-22] / closes[0] - 1
    atr = fmean(
        max(h - l, abs(h - prev[4]), abs(l - prev[4]))
        for prev, (_, o, h, l, c, v) in zip(bars[i - 21 : i - 1], bars[i - 20 : i])
    )
    return momentum, vol, atr


def ranking(book, symbols, i):
    metrics = {s: features(book[s], i) for s in symbols}
    ranks = {s: 0 for s in symbols}
    for k, sign in ((0, -1), (1, 1)):
        for n, s in enumerate(sorted(symbols, key=lambda s: (sign * metrics[s][k], s))):
            ranks[s] += n
    return sorted(symbols, key=lambda s: (ranks[s], s))


def ratio(r):
    return fmean(r) / stdev(r) if len(r) > 1 and stdev(r) > 0 else 0


def dsr(r, trial_sharpes):
    if len(r) < 60 or len(trial_sharpes) < 2 or not stdev(r):
        return None
    n = len(trial_sharpes)
    norm = NormalDist()
    expected = stdev(trial_sharpes) * (
        0.422784 * norm.inv_cdf(1 - 1 / n)
        + 0.577216 * norm.inv_cdf(1 - 1 / (n * 2.718281828))
    )
    sr = ratio(r)
    mean, sd = fmean(r), stdev(r)
    z = [(v - mean) / sd for v in r]
    variance = (
        1 - fmean(v**3 for v in z) * sr + (fmean(v**4 for v in z) - 1) * sr**2 / 4
    )
    return (
        norm.cdf((sr - expected) * sqrt((len(r) - 1) / variance))
        if variance > 0
        else None
    )


def pbo(candidates):
    # Every three-of-six chronological block combination is a training set.
    if len(candidates) < 2 or min(map(len, candidates)) < 120:
        return None
    n = len(candidates[0])
    splits = []
    for train in combinations(range(6), 3):

        def scores(insample, train=train):
            return [
                ratio(
                    [x for i, x in enumerate(path) if (i * 6 // n in train) == insample]
                )
                for path in candidates
            ]

        a, b = scores(True), scores(False)
        best = a.index(max(a))
        if max(a) != min(a):
            splits.append(sum(v >= b[best] for v in b) > len(b) / 2)
    return fmean(splits) if splits else None


def wilder(closes, n=14):
    diff = [b - a for a, b in pairwise(closes)]
    gain = fmean(max(x, 0) for x in diff[:n])
    loss = fmean(max(-x, 0) for x in diff[:n])
    result = []
    for x in [None, *diff[n:]]:
        if x is not None:
            gain = (gain * (n - 1) + max(x, 0)) / n
            loss = (loss * (n - 1) + max(-x, 0)) / n
        result.append(100 * gain / (gain + loss) if gain + loss else 50)
    return result


def regime(closes, band=0.02):
    now = fmean(closes[-60:])
    old = fmean(closes[-80:-20])
    state = signals.trend(closes[-200:], band)
    if state == "BUY" and now > old:
        return "상승"
    if state == "SELL" and now < old:
        return "하락"
    return "횡보"


def replay(exp, book, start, end, *, cost=1, model=None, band=0.02):
    rules = exp.version.rules
    p = exp.policy
    model = model or p["model"]
    cfg = rules.get("risk") or {}
    ref = book[PROXIES[exp.market]]
    symbols = sorted(exp.symbols)
    fee = (float(rules["fee"]) + float(p["slippage"])) * cost / 100
    tax = float(p["tax"]) * cost / 100
    weight = min(1 / len(symbols), float(cfg.get("cap", 100)) / 100)
    cash = prev = peak = float(p["capital"])
    positions = {}
    cooldown = {}
    curve = {}
    index = 1
    returns = []
    bench = []
    exposure = []
    trades = 0
    dd = 0
    for i in range(start, end):
        day = ref[i][0]
        monthly = day[:7] != ref[i - 1][0][:7]
        stamp = date.fromisoformat(day).toordinal() * 86400
        ranks = ranking(book, symbols, i) if model == "momentum" and monthly else []
        decisions = {}
        budgets = {}
        for s in symbols:
            bars = book[s]
            side = "HOLD"
            allocation = weight
            if model == "custom":
                side = signals.decision(
                    [
                        (bars[j][0], bars[j][1], bars[j][4], ref[j][4])
                        for j in range(i - 100, i)
                    ],
                    rules,
                )
            elif model in ("regime", "wilder"):
                closes = [r[4] for r in ref[i - 250 : i]]
                phase = regime(closes, band)
                if phase == "하락":
                    side = "SELL"
                elif model == "regime" and monthly and phase == "상승":
                    side = "BUY"
                elif model == "wilder":
                    a, b = wilder([r[4] for r in bars[i - 250 : i]])[-2:]
                    if b >= 70:
                        side = "SELL"
                    elif phase == "상승" and a < 35 <= b:
                        side = "BUY"
            elif monthly:
                side = trend(bars, i, band)
                if ranks:
                    side = (
                        "BUY" if ranks.index(s) < max(1, len(symbols) // 3) else "SELL"
                    )
                _, vol, atr = features(bars, i)
                if model == "volatility" and vol > 0:
                    allocation *= min(1, 0.15 / vol)
                if model == "atr" and atr > 0:
                    allocation = min(allocation, 0.005 * bars[i - 1][4] / (4 * atr))
            decisions[s] = side
            budgets[s] = allocation * prev
        capacity = {
            s: int(
                min(book[s][i - 1][5], book[s][i][5]) * float(p["participation"]) / 100
            )
            for s in symbols
        }
        sold = set()

        def sell(s, price, qty, reason, capacity=capacity, sold=sold, stamp=stamp):
            nonlocal cash, trades
            pos = positions[s]
            n = min(qty, capacity[s])
            if n <= 0:
                return
            capacity[s] -= n
            cash += n * price * (1 - fee - tax)
            pos["n"] -= n
            sold.add(s)
            trades += 1
            if reason == "익절":
                pos["taken"] = True
            if not pos["n"]:
                del positions[s]
                cooldown[s] = stamp + int(cfg.get("cooldown", 0)) * 60

        for s in list(positions):
            pos = positions[s]
            o = book[s][i][1]
            if cfg:
                reason = protection.trigger(
                    cfg, pos["price"], pos["high"], o, pos["taken"]
                )
                if reason:
                    qty = (
                        max(1, pos["n"] * int(cfg["fraction"]) // 100)
                        if reason == "익절"
                        else pos["n"]
                    )
                    sell(s, o, qty, reason)
            if s in positions and decisions[s] == "SELL":
                sell(s, o, pos["n"], "전략 매도")
        for s in symbols:
            if (
                s in positions
                or s in sold
                or stamp < cooldown.get(s, 0)
                or decisions[s] != "BUY"
            ):
                continue
            price = book[s][i][1]
            n = min(capacity[s], int(min(cash, budgets[s]) // (price * (1 + fee))))
            if n:
                positions[s] = {"n": n, "price": price, "high": price, "taken": False}
                cash -= n * price * (1 + fee)
                capacity[s] -= n
                trades += 1
        if cfg:
            for s in list(positions):
                _, o, h, l, _, _ = book[s][i]
                pos = positions[s]
                # Use only the prior peak for a stop. When both sides cross, loss wins.
                high = max(pos["high"], o)
                why = protection.trigger(cfg, pos["price"], high, l, pos["taken"])
                if why in ("손절", "추적 매도"):
                    level = max(
                        pos["price"] * (1 - float(cfg["stop"]) / 100)
                        if float(cfg["stop"])
                        else 0,
                        high * (1 - float(cfg["trail"]) / 100)
                        if float(cfg["trail"])
                        else 0,
                    )
                    sell(s, min(o, level), pos["n"], why)
                elif (
                    protection.trigger(cfg, pos["price"], high, h, pos["taken"])
                    == "익절"
                ):
                    sell(
                        s,
                        pos["price"] * (1 + float(cfg["take"]) / 100),
                        max(1, pos["n"] * int(cfg["fraction"]) // 100),
                        "익절",
                    )
                pos["high"] = max(high, h)
        value = sum(pos["n"] * book[s][i][4] for s, pos in positions.items())
        nav = cash + value * (1 - fee - tax)
        peak = max(peak, nav)
        dd = max(dd, 1 - nav / peak)
        returns.append(nav / prev - 1)
        exposure.append(value / nav)
        bench.append(ref[i][4] / (ref[i - 1][4] if i > start else ref[i][1]) - 1)
        prev = nav
        index *= 1 + bench[-1]
        curve[day[:7]] = [
            round(100 * nav / float(p["capital"]), 4),
            round(100 * index, 4),
        ]
    gain = 100 * (nav / float(p["capital"]) - 1)
    mean = fmean(exposure)
    benchmark = 100 * (prod(1 + r for r in bench) - 1)
    matched = 100 * (prod(1 + mean * r for r in bench) - 1)
    diff = [v - mean * r for v, r in zip(returns, bench)]
    error = 1.96 * stdev(diff) / sqrt(len(diff))
    return {
        "curve": curve,
        "start": ref[start][0],
        "end": ref[end - 1][0],
        "trades": trades,
        "gain": gain,
        "drawdown": dd * 100,
        "sharpe": ratio(returns) * sqrt(252),
        "benchmark": benchmark,
        "matched": matched,
        "excess": gain - matched,
        "dailyExcessCI": [100 * (fmean(diff) - error), 100 * (fmean(diff) + error)],
        "exposure": mean * 100,
    }, returns


def evaluate(exp, book):
    total = len(book[PROXIES[exp.market]])
    start = 253
    split = start + (total - start) * 4 // 5
    if split - start < 180 or total - split < 60:
        raise ValueError("개발 180일·표본 외 60일 이상 필요")
    perf, dev = replay(exp, book, start, split)
    paths = [dev]
    for variation in (0.015, 0.025):
        if exp.policy["model"] == "custom":
            from copy import deepcopy

            other = deepcopy(exp)
            for side in ("buy", "sell"):
                for c in other.version.rules[side]:
                    c["period"] = max(2, round(c["period"] * variation / 0.02))
            paths.append(replay(other, book, start, split)[1])
        else:
            paths.append(replay(exp, book, start, split, band=variation)[1])
    folds = [
        replay(
            exp,
            book,
            start + (split - start) * i // 3,
            start + (split - start) * (i + 1) // 3,
        )[0]
        for i in range(3)
    ]
    stress, _ = replay(exp, book, start, split, cost=2)
    final, _ = replay(exp, book, split, total)
    p = exp.policy

    def passed(row):
        return (
            row["trades"] >= int(p["minTrades"])
            and row["excess"] >= float(p["minExcess"])
            and row["drawdown"] <= float(p["maxDrawdown"])
        )

    return {
        "development": perf,
        "walkForward": folds,
        "stress": stress,
        "holdout": final,
        "dsr": dsr(dev, [ratio(path) for path in paths]),
        "pbo": pbo(paths),
        "sensitivity": [100 * (prod(1 + x for x in path) - 1) for path in paths],
        "passed": all(map(passed, [perf, stress, final, *folds])),
    }
