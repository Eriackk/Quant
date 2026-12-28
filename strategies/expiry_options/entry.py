from datetime import date, timedelta
import re
from market.silver_hours import business_day

NIGHT_TEST = {"CZCE.MA702": "2026-12-28 21:05"}

def schedule(group):
    day = date.fromisoformat(group["expiry"])
    if day.year not in (2026, 2027):
        return None
    for _ in range(3):
        day -= timedelta(days=1)
        while not business_day(day):
            day -= timedelta(days=1)
    if day.year < 2026:
        return None
    return f"{day} " + ("09:35" if group["series"].startswith("CFFEX.") else "09:05")


def product(series):
    return re.sub(r"\d+$", "", series)


def next_open(group, now):
    """Use the single test minute before returning to the normal calendar."""
    test = NIGHT_TEST.get(group["series"])
    if test and now.strftime("%Y-%m-%d %H:%M") <= test and test[:10] < group["expiry"]:
        return test
    first = schedule(group)
    if not first:
        return None
    day = max(date.fromisoformat(first[:10]), now.date())
    while day.isoformat() < group["expiry"]:
        at = str(day) + first[10:]
        if business_day(day) and at >= now.strftime("%Y-%m-%d %H:%M"):
            return at
        day += timedelta(days=1)
    return None


