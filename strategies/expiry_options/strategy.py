"""SimNow only. Persistent product switches, one execution per expiry series."""
from datetime import date, datetime, timedelta, timezone
from threading import RLock, Thread
from time import sleep
from time import monotonic
from pathlib import Path
import json


from flask import jsonify, request
from contracts.contract_catalog import fetch

from api import workspace
from .risk import risk
from . import recovery
from market.sessions import active
from .selection import choose
from .entry import schedule, product, next_open, NIGHT_TEST

TZ = timezone(timedelta(hours=8))
ROOT = Path(__file__).parents[2] / "backend" / ".local" / "expiry-jobs"
jobs = {}
enabled = set()
lock = RLock()
support_lock = RLock()


def support_text(future, options, missing=()):
    if future is None:
        return "SimNow · 暂未核实期货和期权支持情况"
    if options is None:
        return "SimNow " + ("支持" if future else "不支持") + "此期货，期权待核实"
    if not future and not options:
        message = "SimNow 不支持此期权和期货"
    elif not options:
        message = "SimNow 支持期货，但不支持此期权"
    elif not future:
        message = "SimNow 支持此期权，但不支持此期货"
    else:
        message = "SimNow 支持此期货和期权"
    return message + ("（缺少 " + "、".join(missing) + "）" if missing else "")


def support_status(engine, group, legs):
    if not recovery.online(engine):
        return "SimNow 未连接，暂未核实支持情况"
    trader = engine.trader
    future = group.get("underlying")
    if not future:
        return support_text(None, None)
    codes = [future, *(legs or [])]
    with support_lock:
        cache = vars(trader).setdefault("_support_cache", {})
        def check(code):
            exchange, symbol = code.split(".", 1)
            result, ttl = None, 15
            try:
                result = exchange in engine.query("instrument:" + symbol)
                ttl = 300
            except (RuntimeError, TimeoutError, OSError, ValueError):
                pass
            finally:
                with support_lock:
                    cache[code] = (result, monotonic() + ttl)
                    trader._support_busy = False

        for code in codes:
            if cache.get(code, (None, 0))[1] <= monotonic() and not getattr(trader, "_support_busy", False):
                trader._support_busy = True
                Thread(target=check, args=(code,), daemon=True).start()
                break
        values = [cache[code][0] if cache.get(code,(None,0))[1]>monotonic() else None for code in codes]
    if len(values) != 3 or None in values:
        return support_text(values[0], None)
    missing = [code.split(".", 1)[1] for code, ok in zip(legs, values[1:]) if not ok]
    return support_text(values[0], not missing, missing)


def set_enabled(key, on):
    updated = enabled | {key} if on else enabled - {key}
    folder = ROOT / "settings"
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / "products.tmp"
    temp.write_text(json.dumps(sorted(updated)), encoding="utf8")
    temp.replace(folder / "products.json")
    enabled.clear()
    enabled.update(updated)


def summary(group, now):
    series = group["series"]
    on = product(series) in enabled
    job = jobs.get(series,{})
    state = job.get("state","off")
    if job.get("once") and state == "armed":
        return dict(enabled=True, state=state, at=job["at"], once=True)
    at = next_open(group, now)
    if state in ("missed","off"):
        state = ("armed" if on else "off") if at else "missed"
    else:
        at = job.get("at")
    result=dict(enabled=on, state=state, at=at)
    if state=="done" and not job.get("entry"):
        result["review_label"]="核对完成"
    if state=="review" and job.get("review_label"):
        result["review_label"]=job["review_label"]
    return result


def scan(engine, now):
    # Only the scheduler can create an execution. Viewing a calendar never sends orders.
    minute = now.strftime("%Y-%m-%d %H:%M")
    if not enabled or (minute[-5:] not in ("09:05","09:35") and minute not in NIGHT_TEST.values()):
        return
    with lock:
        for group in workspace.calendar_data or []:
            series = group["series"]
            if product(series) not in enabled or next_open(group,now)!=minute:
                continue
            previous = jobs.get(series,{})
            if previous.get("state","off") not in ("off","missed"):
                continue
            job = dict(series=series,at=minute,state="armed",_lock=RLock())
            jobs[series] = job
            Thread(target=run,args=(job,engine),daemon=True).start()


def monitor(engine):
    next_review = 0
    while True:
        scan(engine, datetime.now(TZ))
        if monotonic() >= next_review:
            next_review = monotonic() + 10
            for job in list(jobs.values()):
                if job.get("state") == "review" and job["_lock"].acquire(blocking=False):
                    try:
                        review_job(job, engine)
                    except (OSError, RuntimeError, KeyError, TypeError, ValueError, IndexError):
                        job["note"] = "记录不完整，保留人工核对"
                    finally:
                        job["_lock"].release()
        sleep(.5)


def preview(group, now=None, *, output=None):
    try:
        quotes = fetch("option-quotes", underlying=group["series"])["quotes"]
    except (OSError,ValueError):
        # A fresh 5351 process has no option chain until /contracts is queried.
        fetch("contracts",q=product(group["series"]).split(".")[1])
        quotes = fetch("option-quotes", underlying=group["series"])["quotes"]
    legs = choose(group, quotes)
    if output is not None and legs:
        output["premiums"]=[quotes[code]["price"] for code in legs]
    if now and legs:
        now = datetime.now(TZ)
        for code in [group["underlying"], *legs]:
            stamp = datetime.fromisoformat(quotes[code]["datetime"]).replace(tzinfo=TZ)
            if not -1 <= (now-stamp).total_seconds() < 8 or stamp.strftime("%Y-%m-%d %H:%M") != now.strftime("%Y-%m-%d %H:%M"):
                return []
    return legs


def save(job, **changes):
    if changes.get("state") == "review":
        changes["review_from"] = job.get("state")
        changes["review_reason"] = changes.get("note","")
    ROOT.mkdir(exist_ok=True, parents=True)
    file = ROOT / (job["series"] + ".json")
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps({k:v for k,v in {**job,**changes}.items() if not k.startswith("_")}, ensure_ascii=False), encoding="utf8")
    tmp.replace(file)
    event={k:v for k,v in changes.items() if k in ("state","stage","reason","refs","triggered","note")}
    job.update(changes)
    if event:
        with (ROOT/"events.jsonl").open("a",encoding="utf8") as log:
            log.write(json.dumps(dict(time=datetime.now(TZ).isoformat(),series=job["series"],**event),ensure_ascii=False)+"\n")


def review_job(job, engine):
    """Caller holds the job lock. Never infer zero fills from absent history."""
    if job.get("state") != "review":
        return
    now = datetime.now(TZ)
    job.pop("review_label",None)
    if not recovery.online(engine):
        hours=job.get("hours") or (find(job["series"]) or {}).get("hours")
        job["review_label"]="等待 SimNow 重连" if active(now,job["series"],hours) else "等待下一次开盘"
        job["note"] = "SimNow 未连接，账户同步后自动核对"
        return
    job["checked_at"] = now.strftime("%H:%M:%S")
    if not job.get("owner") or job["owner"] != recovery.owner(engine):
        job["note"] = job.get("review_reason") or "账户或委托归属不明确，请人工核对"
        return
    legs = job.get("legs", [])
    refs = job.get("refs", [])
    if len(legs)!=2 or len(set(refs))!=2 or len(refs)!=2 or not job.get("token"):
        job["note"] = job.get("review_reason") or "原委托记录不完整，请人工核对"
        return
    scope = recovery.symbols(job)
    if len(set(scope))!=2 or job.get("targets")!=scope:
        job["note"]="部分委托需人工核对"
        return
    trader=engine.trader
    group=find(job["series"])
    unsupported=False
    if (not job.get("entry") and group and group.get("underlying")
            and now.date().isoformat()<group["expiry"]
            and set(legs)<={code for code,_,_ in group["options"]}):
        support_status(engine,group,legs)
        with support_lock:
            cache=vars(trader).get("_support_cache",{})
            codes=[group["underlying"],*legs]
            values=[cache[c][0] if cache.get(c,(None,0))[1]>monotonic() else None for c in codes]
            unsupported=values==[True,False,False]
    with engine.trade_lock:
        if trader is not engine.trader or not recovery.online(engine) or job["owner"] != recovery.owner(engine):
            return
        engine.track_changes()
        account = engine.live_account()
        if not {"positions","orders","trades"} <= account.keys():
            job["note"]="等待持仓、挂单及成交同步"
            return
        if recovery.pending(account,scope) or any(
            r["symbol"] in scope and r["status"] not in ("reject","0","2","4","5")
            for r in engine.journal.values()
        ):
            job["note"]="仍有未完成委托，等待后自动核对"
            return
        positions=[p for p in account["positions"] if p["symbol"] in scope and p["position"]]
        rows=[engine.journal.get(ref) for ref in refs]
        closing=bool(job.get("entry"))
        if job.get("review_from") not in (None,"closing" if closing else "opening"):
            job["note"]=job.get("review_reason") or "请人工核对持仓"
            return
        matched=all(r and r.get("click_id")==job["token"] and r.get("symbol")==symbol
                    and r.get("action")==("buy_close" if closing else "sell_open") and r.get("lots")==1
                    for symbol,r in zip(scope,rows))
        if matched and all(r["status"]=="0" and r.get("filled")==1 and len(r["fills"])==1 for r in rows):
            if closing and not positions:
                save(job,state="done",note="已核对双腿平仓成交")
                return
            basis=recovery.snapshot(job,engine)
            if not closing and basis:
                fills=[r["fills"][0] for r in rows]
                entry=dict(ts=job["sent"],fills=fills,price=sum(float(f["price"]) for f in fills))
                save(job,state="holding",entry=entry,basis=basis,last_check=job["sent"],
                     note="已确认双腿成交，恢复策略监控")
                Thread(target=run,args=(job,engine),daemon=True).start()
                return
        if not closing and not positions and not any(t[0] in scope for t in account["trades"]):
            rejected=matched and all(r["status"] in ("reject","4","5") and r.get("filled")==0
                                     and not r["fills"] for r in rows)
            archived = job.get("confirmed_empty_refs")==refs and not any(
                r and r.get("click_id")==job["token"] for r in rows)
            if (unsupported and not any(r[0] in scope for r in account["orders"])
                    and not any(r.get("symbol") in scope and (r.get("fills") or r.get("filled"))
                                for r in engine.journal.values())):
                save(job,state="done",note="SimNow 支持期货但不支持这两份期权，账户无相关持仓、委托或成交，核对完成")
                return
            if rejected or archived:
                save(job,state="done",note="两腿均未成交，无持仓或挂单，核对完成")
                return
        job["note"]="持仓或成交不匹配，请人工核对" if positions else "缺少双腿完整回报，保留人工核对"


def check_fills(job, engine, now):
    if not recovery.online(engine):
        job["note"]="等待账户同步，禁止重复委托"
        return
    if job.get("owner")!=recovery.owner(engine):
        return save(job,state="review",note="账户不一致")
    with engine.trade_lock:
        engine.track_changes()
    rows = [engine.journal.get(ref) for ref in job["refs"]]
    if not rows or len(rows)!=len(job.get("targets",job["legs"])) or any(not r or r["click_id"] != job["token"] for r in rows):
        result=recovery.reconcile_orders(job,engine)
        if result=="wait":
            job["note"]="等待原委托确认"
            return
        save(job,state=result,note={"review":"委托归属不明，请核对两腿","done":"已核对平仓成交","holding":"已核对剩余仓位"}[result])
    elif all(r["fills"] for r in rows):
        opening = job["state"] == "opening"
        fills = [r["fills"][0] for r in rows]
        times = []
        for fill in fills:
            try:
                # Exchange wall clock, anchored to submission across trading-day labels.
                clock = datetime.strptime(str(fill["time"])[:8], "%H:%M:%S").time()
                stamp = datetime.combine(datetime.fromtimestamp(job["sent"],TZ).date(),clock,TZ)
                if abs(stamp.timestamp()-job["sent"])<60:
                    times.append(stamp.timestamp())
            except (ValueError, KeyError):
                pass
        mark = dict(ts=max(times,default=job["sent"]), price=sum(float(f["price"]) for f in fills), fills=fills)
        if opening:
            job["last_check"]=now.timestamp()
        elif job.get("closed"):
            mark.update(partial=True,price=None)
        save(job, state="holding" if opening else "done",
             **{"entry" if opening else "exit":mark})
    elif any(r["status"] in ("reject","5","4") for r in rows) or now.timestamp()-job["sent"]>15:
        empty = job["state"]=="opening" and len(rows)==2 and all(
            r["status"] in ("reject","4","5") and r.get("filled")==0 and not r["fills"]
            and r.get("symbol")==s and r.get("action")=="sell_open"
            for s,r in zip(recovery.symbols(job),rows))
        save(job, state="review", confirmed_empty_refs=list(job["refs"]) if empty else None,
             note="未确认双腿成交，请人工核对挂单和持仓")


def blocks_opening(other, job):
    if other is job or product(other["series"]) != product(job["series"]):
        return False
    state = other.get("state")
    return state in ("closing","opening","review") or (state=="holding" and bool(other.get("reason")))


def step(job, engine):
    now = datetime.now(TZ)
    minute = now.strftime("%Y-%m-%d %H:%M")
    if job["state"] not in ("armed","opening","holding","closing","manual"):
        return
    if job["state"] in ("opening","closing"):
        if not active(now,job["series"],job.get("hours")):
            job["note"]="休市等待 · 开市后核对委托"
            return
        return check_fills(job, engine, now)
    opening = job["state"] == "armed"
    if opening:
        if minute < job["at"]:
            return
        if minute > job["at"]:
            note = "已过计划开仓分钟，未补单"
            if job.get("once") and job.get("note"):
                note += " · " + job["note"]
            return save(job, state="missed", note=note)
        group = find(job["series"])
        if not group:
            return
        if job.get("once"):
            if (group["expiry"] <= minute[:10] or not group.get("underlying")
                    or not active(now,job["series"],group.get("hours"))):
                return
        elif next_open(group,now)!=job["at"]:
            return
        job["expiry"]=group["expiry"]
        if not recovery.online(engine):
            job["note"]="等待账户同步"
            return
        legs = preview(group, now)
        if not legs:
            job["note"]="等待有效开盘报价"
            return
    else:
        legs = job["legs"]
    if engine.subscribe_codes(legs):
        if not opening and job.get("expiry") and now.date().isoformat()>job["expiry"]:
            return save(job,state="review",note="合约已到期，请核对结算和行权记录")
        job["note"]="行情合约不可用"
        return
    if opening:
        trader = engine.trader
        if job.get("_checked_trader") is not trader:
            job.update(_checked_trader=trader, _listed={})
        missing = []
        for code in ([group["underlying"], *legs] if job.get("once") else legs):
            exchange, symbol = code.split(".", 1)
            if code not in job["_listed"]:
                job["note"] = "正在核对 SimNow 合约 " + symbol
                listed = engine.query("instrument:" + symbol)
                if engine.trader is not trader or not recovery.online(engine):
                    return
                job["_listed"][code] = exchange in listed
            if not job["_listed"][code]:
                missing.append(symbol)
        if missing:
            return save(job, state="done", legs=legs, note="SimNow 无可交易合约：" + "、".join(missing) + "，两腿均未下单，核对完成")
        now = datetime.now(TZ)
        if now.strftime("%Y-%m-%d %H:%M") != job["at"]:
            return
    symbols = [code.split(".")[1] for code in legs]
    books = [engine.books.get(s,{}) for s in symbols]
    manual=job["state"]=="manual"
    hours=books[0].get("hours") or job.get("hours") or (find(job["series"]) or {}).get("hours")
    if hours:
        job["hours"]=hours
    if not active(now,job["series"],hours):
        job["note"]="休市等待" if not job.get("reason") else "休市 · 待平仓"
        return
    if not opening and recovery.online(engine) and job.get("owner")!=recovery.owner(engine):
        if manual:
            job["note"]="账户不一致，无法恢复"
            return
        return save(job,state="review",note="账户不一致，自动交易已暂停")
    if any(not b.get("stamp") or not 0 <= (datetime.now(TZ)-datetime.fromisoformat(b["stamp"]).replace(tzinfo=TZ)).total_seconds()<8 for b in books):
        job["note"]="等待两侧最新行情"
        return
    job["note"]=""
    if opening:
        if any(not 10 < b["last"] < 100 or b["stamp"][:16]!=job["at"] for b in books):
            return
    elif not job.get("reason"):
        if any(not b.get("valid_last") or b.get("last") is None for b in books):
            return
        old = job.get("stage",0)
        last=job.get("last_check",now.timestamp())
        prices=[b["last"] for b in books]
        if job.get("_restoring") and not job.get("closed"):
            actual=recovery.snapshot(job,engine)
            if not actual or job.get("basis",actual)!=actual:
                job["note"]="重连中 · 等待账户与双腿持仓核对"
                return
            candidate=job.pop("_restoring")
            reason=recovery.restore_stage(job,candidate,prices)
            save(job,gap=False,gap_start=None,last_check=candidate["end"],reason=reason,
                 triggered=now.timestamp() if reason else None,stage=job["stage"])
            if not reason:
                return
        elif not job.get("closed") and (now.timestamp()-last>8 or job.get("gap")) and monotonic()>=job.get("_retry_at",0):
            start=(job.get("gap_start") or job["entry"]["ts"]) if job.get("gap") else last
            end=min(datetime.fromisoformat(b["stamp"]).replace(tzinfo=TZ).timestamp() for b in books)
            job["note"]="重连中 · 回放缺失行情"
            try:
                candidate=recovery.reconstruct(job,start,end,fetch)
            except (ValueError,OSError,KeyError,RuntimeError):
                candidate=None
            if candidate:
                job.pop("_retry_at",None)
                job["_restoring"]=dict(candidate,end=end)
                job["note"]="重连中 · 等待最新行情复核"
            else:
                job["_retry_at"]=monotonic()+60
                save(job,gap=True,gap_start=start,last_check=last)
            return
        else:
            reason = risk(job,prices)
            if reason or old!=job["stage"] or now.timestamp()-last>=3:
                save(job,last_check=now.timestamp(),reason=reason,stage=job["stage"],triggered=now.timestamp() if reason else None)
    if manual:
        job["note"]="人工接管 · 已触发平仓条件" if job.get("reason") else "人工接管"
        return
    if not recovery.online(engine):
        job["note"]="等待平仓 · 账户未连接" if job.get("reason") else "等待账户同步"
        return
    if not opening and not job.get("closed"):
        if recovery.pending(engine.live_account(),symbols):
            job["note"]="等待原委托确认"
            return
        actual=recovery.snapshot(job,engine)
        if actual is None or job.get("basis",actual)!=actual:
            if now.timestamp()-job.get("sent",0)<10:
                job["note"]="同步持仓"
                return
            return save(job,state="review",note="持仓与原策略不一致")
        if "basis" not in job:
            save(job,basis=actual)
    if not opening and not job.get("reason"):
        if job.get("gap"):
            job["note"]="历史行情不完整，请核对风控阶段"
        return
    if opening and any(blocks_opening(j,job) for j in list(jobs.values())):
        job["note"]="优先核对本品种已有委托与平仓任务"
        return
    depth = "bid" if opening else "ask"
    if not all(b.get(depth) for b in books):
        job["note"]="缺少对手一档"
        return
    if job.get("closed"):
        if any(p["symbol"] in job["closed"] and p["position"] for p in engine.live_account().get("positions",[])):
            return save(job,state="review",note="已平仓位发生变化")
        symbols=[s for s in symbols if s not in job["closed"]]
    prices = [engine.books[s][depth][0][0] for s in symbols]
    with engine.app.app_context():
        if opening and (engine.trader is not trader or not recovery.online(engine)):
            return
        if any(engine.quote_error(s,p) or not engine.valid_tick(s,p) for s,p in zip(symbols,prices)):
            return
        account = engine.live_account()
        # Only the selected legs can conflict with this order pair.
        scope = set(symbols)
        positions = [p for p in account.get("positions",[]) if p["symbol"] in scope and p["position"]]
        pending = any(r[0] in scope and r[4] in ("1","3","a") for r in account.get("orders",[]))
        pending |= any(r["symbol"] in scope and r["status"] in ("sent","1","3","a") for r in list(engine.journal.values()))
        if pending or (opening and positions) or (not opening and any(
                sum(p["position"]-p["frozen"] for p in positions if p["symbol"]==s and p["direction"]=="3")!=1 for s in symbols)):
            return save(job,state="review",note="持仓或挂单冲突，请人工核对")
        now = datetime.now(TZ)
        if opening and now.strftime("%Y-%m-%d %H:%M")!=job["at"]:
            return
        if not active(now,job["series"],hours):
            return
        session=[str(getattr(engine.trader,k,"")) for k in ("front_id","session_id")]
        save(job,owner=recovery.owner(engine),trade_day=getattr(engine.trader,"trading_day",None),session=session,targets=symbols, state="opening" if opening else "closing", legs=legs, sent=now.timestamp(),
             token="expiry-"+str(now.timestamp()), refs=[])
        for symbol, price in zip(symbols,prices):
            if (not active(datetime.now(TZ),job["series"],hours) or not recovery.online(engine)
                    or job["owner"]!=recovery.owner(engine)
                    or session!=[str(getattr(engine.trader,k,"")) for k in ("front_id","session_id")]):
                return save(job,state="review",note="委托中断，请核对两腿")
            result = engine.app.make_response(engine.place_order(dict(symbol=symbol,price=price,lots=1,
                replace_ref=None,side="sell" if opening else "buy",mode="open" if opening else "close",click_id=job["token"])))
            if result.status_code!=200:
                return save(job,state="review",note=result.get_json()["error"]+"，请核对两腿")
            save(job,refs=job["refs"]+[result.get_json()["ref"]])


def find(series):
    return next((g for g in workspace.calendar_data or [] if g["series"]==series), None)


def run(job,engine):
    while job["state"] in ("armed","opening","holding","closing","manual"):
        try:
            with job["_lock"]:
                if job["state"] in ("armed","opening","holding","closing","manual"):
                    step(job,engine)
                    if job["state"]=="review":
                        return
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
            if job["state"] in ("opening","closing"):
                save(job,state="review",note="委托状态未知，请人工核对")
            else:
                job["note"]="等待数据 · "+type(exc).__name__
        sleep(.5)


def install(engine):
    settings = ROOT / "settings" / "products.json"
    if settings.exists():
        enabled.update(json.loads(settings.read_text(encoding="utf8")))
    for file in ROOT.glob("*.json"):
        job=json.loads(file.read_text(encoding="utf8"))
        if job["state"]=="armed" and not job.get("once"):
            job.update(state="missed")
        elif job["state"] in ("holding","opening","closing","manual") and not job.get("owner"):
            job.update(state="review",note="旧任务缺少账户标识，请人工核对")
        elif job["state"] in ("holding","manual") and not job.get("last_check"):
            job["last_check"]=job["entry"]["ts"]
        jobs[job["series"]]=dict(job,_lock=RLock())
    for job in jobs.values():
        if job["state"] in ("holding","opening","closing","manual","armed"):
            Thread(target=run,args=(job,engine),daemon=True).start()

    Thread(target=monitor,args=(engine,),daemon=True).start()

    @engine.app.get("/api/expiry-switches")
    def switches():
        now = datetime.now(TZ)
        with lock:
            return jsonify(items={g["series"]:summary(g,now) for g in workspace.calendar_data or []})

    @engine.app.route("/api/expiry-plan", methods=["GET","POST"])
    def plan():
        series=request.args.get("series","")
        group=find(series)
        if not group:
            return jsonify(error="未找到到期月份"),404
        key=product(series)
        if request.method=="POST":
            if request.host!="127.0.0.1:5353" or request.headers.get("Origin")!=engine.ORIGIN:
                return jsonify(error="来源无效"),403
            action=(request.get_json(silent=True) or {}).get("action")
            with lock:
                job=jobs.get(series)
                if action in ("arm","stop"):
                    if job and job.get("once") and job["state"]=="armed":
                        with job["_lock"]:
                            if action!="stop" or job["state"]!="armed":
                                return jsonify(error="测试状态已变化，请刷新"),409
                            save(job,state="off",once=False,note="已取消单次测试")
                            return jsonify(summary(group,datetime.now(TZ)))
                    on = action=="arm"
                    if (key in enabled)==on:
                        return jsonify(error="策略开关已变化，请刷新"),409
                    set_enabled(key,on)
                    if not on:
                        for code, other in jobs.items():
                            if product(code)==key and other["state"]=="armed":
                                with other["_lock"]:
                                    if other["state"]=="armed":
                                        other.update(state="off",note="")
                elif action=="review" and job:
                    with job["_lock"]:
                        if job["state"]!="review":
                            return jsonify(error="任务状态已更新，请刷新"),409
                        review_job(job,engine)
                elif action=="takeover" and job:
                    with job["_lock"]:
                        if job["state"]!="holding":
                            return jsonify(error="持仓状态已变化，请核对"),409
                        basis=job.get("basis") or recovery.snapshot(job,engine)
                        save(job,state="manual",basis=basis,note="已人工接管")
                elif action=="resume" and job:
                    with job["_lock"]:
                        if job["state"]!="manual":
                            return jsonify(error="当前不处于人工接管"),409
                        if not recovery.online(engine):
                            return jsonify(error="等待账户同步后再恢复"),409
                        if hasattr(engine,"read_positions"):
                            try:
                                with engine.trade_lock:
                                    engine.invalidate_positions()
                                engine.read_positions()
                                orders=engine.query("orders")
                                if recovery.pending({"orders":orders},recovery.symbols(job)):
                                    return jsonify(error="存在未完成委托，无法恢复"),409
                            except (RuntimeError,TimeoutError,OSError):
                                return jsonify(error="账户核对未完成，无法恢复"),409
                        actual=recovery.snapshot(job,engine)
                        if not actual or actual!=job.get("basis") or job.get("closed"):
                            return jsonify(error="持仓与原策略不一致，无法恢复"),409
                        save(job,state="holding",note="已恢复策略")
                else:
                    return jsonify(error="状态已变化，请刷新"),409
        with lock:
            job=jobs.get(series,{})
            with job.get("_lock",lock):
                data={k:v for k,v in job.items() if not k.startswith("_") and k not in ("owner","basis","session")}
                data.update(summary(group,datetime.now(TZ)))
        at=data["at"]
        if request.args.get("brief")=="1":
            return jsonify(data)
        if not data.get("legs") and data["state"]=="armed" and datetime.now(TZ).strftime("%Y-%m-%d %H:%M")==at:
            return jsonify(data)
        if not data.get("legs"):
            try:
                data["legs"]=preview(group,output=data)
            except (ValueError,OSError,KeyError):
                data["note"]="行情目录暂不可用"
        data["support"] = support_status(engine, group, data.get("legs"))
        return jsonify(data)
