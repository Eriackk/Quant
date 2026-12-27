"""China-local exchange sessions. Quote intervals override the fallback day schedule."""
from datetime import timedelta
from market.silver_hours import business_day

def minute(value):
    h,m = map(int,value.split(":")[:2])
    return h*60+m

def active(now, series="", hours=None, lead=0):
    if now.year not in (2026,2027):
        return False
    day=now.date()
    t=now.hour*60+now.minute
    financial=series.startswith("CFFEX.")
    daytime=[(570,690),(780,900)] if financial else [(540,615),(630,690),(810,900)]
    night=[]
    if hours:
        daytime=[(minute(a),minute(b)) for a,b in hours.get("day",[])]
        night=[(minute(a),minute(b)) for a,b in hours.get("night",[])]
    if business_day(day) and any(a-lead<=t<b for a,b in daytime):
        return True
    for a,b in night:
        if b<=a:
            b+=1440
        for offset in (0,1):
            start=day-timedelta(days=offset)
            following=start+timedelta(days=3 if start.weekday()==4 else 1)
            if a-lead<=t+offset*1440<b and business_day(start) and business_day(following):
                return True
    return False

def connection_window(now):
    # Shared account covers the union of supported trading windows.
    return active(now,hours={"day":[("09:00","11:30"),("13:00","15:15")],
                             "night":[("21:00","26:30")]},lead=1)
