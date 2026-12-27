"""Account and execution checks shared by session recovery and manual resume."""
from datetime import datetime,timedelta,timezone
from itertools import groupby
from .risk import risk

TZ=timezone(timedelta(hours=8))

def owner(engine):
    return getattr(engine.trader,"config",{}).get("user")

def online(engine):
    return engine.account_ready and engine.trader and engine.trader.online

def symbols(job):
    return [s.split(".",1)[1] for s in job["legs"]]

def pending(account,scope):
    return any(r[0] in scope and r[4] not in ("0","2","4","5") for r in account.get("orders",[]))

def snapshot(job,engine):
    if not online(engine) or job.get("owner")!=owner(engine):
        return None
    scope=symbols(job)
    a=engine.live_account()
    if pending(a,scope) or any(r["symbol"] in scope and r["status"] not in ("0","2","4","5","reject")
                              for r in list(engine.journal.values())):
        return None
    rows=[p for p in a.get("positions",[]) if p["symbol"] in scope and p["position"]]
    if sorted(r["symbol"] for r in rows)!=sorted(scope):
        return None
    if any(p["direction"]!="3" or p["position"]!=1 or p["frozen"] for p in rows):
        return None
    return {p["symbol"]:[p.get("hedge"),p.get("open_cost")] for p in rows}

def replay(job,streams,start,end):
    # Require coverage on both legs. Group simultaneous prints before evaluating.
    if any(not rows or rows[0]["ts"]>start or rows[-1]["ts"]<end for rows in streams):
        return False
    ticks=sorted((r["ts"],i,r["close"]) for i,rows in enumerate(streams)
                 for r in rows if r["ts"]<=end)
    last={}
    for stamp,events in groupby(ticks,key=lambda r:r[0]):
        for _,i,price in events:
            last[i]=(stamp,price)
        if stamp<=start or len(last)!=2 or any(stamp-t>=8 for t,_ in last.values()):
            continue
        reason=risk(job,[v for _,v in last.values()])
        if reason:
            job.update(reason=reason,triggered=stamp)
            break
    return True

def reconcile_orders(job,engine):
    """Only accept exchange history for the exact original session and references."""
    if not online(engine) or job.get("owner")!=owner(engine):
        return "review"
    if job.get("trade_day")!=getattr(engine.trader,"trading_day",None):
        return "review"
    a=engine.live_account()
    scope=symbols(job)
    refs=job["refs"]
    targets=job.get("targets",scope)
    if len(refs)!=len(targets) or not job.get("session"):
        return "review"
    if pending(a,scope):
        return "wait"
    filled=set(job.get("closed",[]))
    for symbol,ref in zip(targets,refs):
        key=[symbol,*job["session"],str(ref)]
        matches=[r for r in a.get("orders",[]) if list(r[:4])==key]
        if len(matches)!=1:
            return "review"
        row=matches[0]
        if job["state"]!="closing" or row[5]!="0" or row[6]=="0" or int(row[8])!=1:
            return "review"
        if row[4]=="0" and int(row[9])==1:
            filled.add(symbol)
        elif row[4]!="5" or int(row[9]):
            return "review"
    positions=[p for p in a.get("positions",[]) if p["symbol"] in scope and p["position"]]
    if any(p["direction"]!="3" or p["position"]!=1 or p["frozen"] for p in positions):
        return "review"
    if sorted(p["symbol"] for p in positions)!=sorted(set(scope)-filled):
        return "review"
    if len(filled)==2:
        return "done"
    if len(filled)==1 and not job.get("closed"):
        job["closed"]=list(filled)
        return "holding"
    return "review"
