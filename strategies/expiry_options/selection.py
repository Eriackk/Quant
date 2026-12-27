"""Keep the highest premium on the lower-priced side, then match the other leg."""
from decimal import Decimal
from math import isfinite


def choose(group, quotes):
    base = quotes.get(group["underlying"], {}).get("price")
    if not base or not isfinite(base) or base <= 0:
        return []
    pools = {"C": [], "P": []}
    for code, kind, strike in group["options"]:
        price = quotes.get(code, {}).get("price")
        if not price or not 10 < price < 100:
            continue
        if (kind == "C" and strike > base) or (kind == "P" and strike < base):
            pools[kind].append((Decimal(str(price)), code))
    if not all(pools.values()):
        return []
    target = min(max(pool)[0] for pool in pools.values())
    return [max(pool, key=lambda x: (-abs(x[0] - target), x[0], x[1]))[1]
            for pool in pools.values()]
