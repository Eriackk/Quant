from datetime import datetime
from threading import RLock
from unittest.mock import patch
import pytest
from market.sessions import active
from expiry_options import recovery
import test_expiry_strategy as fixtures
from test_expiry_strategy import strategy, FUT
import ladder

PX={"day":[["09:00","10:15"],["10:30","11:30"],["13:30","15:00"]],"night":[["21:00","23:00"]]}
@pytest.mark.parametrize("stamp,lead,expected",[
    ("2026-12-28 08:58",1,False),("2026-12-28 08:59",1,True),
    ("2026-12-28 08:59",0,False),("2026-12-28 10:15",0,False),
    ("2026-12-28 10:29",1,True),("2026-12-28 13:29",1,True),
    ("2026-12-28 20:59",1,True),("2026-12-28 23:00",0,False),
    ("2026-12-27 09:05",0,False),("2026-12-31 21:05",0,False)])
def test_session(stamp,lead,expected):
    assert active(datetime.fromisoformat(stamp),FUT,PX,lead)==expected

def test_friday_night():
    hours={**PX,"night":[["21:00","26:30"]]}
    assert active(datetime(2026,12,26,1),hours=hours)
    assert not active(datetime(2026,12,27,1),hours=hours)

def test_gap():
    rows=[dict(ts=i,close=v) for i,v in enumerate([50,30,51,42])]
    job={"entry":{"price":100}}
    assert recovery.replay(job,[rows,rows],0,3)
    assert job["stage"]==2 and job["reason"]=="阶段回撤" and job["triggered"]==2
    assert not recovery.replay(job,[rows,[]],0,3)

@pytest.fixture
def case():
    t=fixtures.StrategyTests()
    t.setUp()
    t.engine.trader.config={"user":"test"}
    t.engine.ORIGIN="http://127.0.0.1:5353"
    with patch.object(strategy,"Thread"):
        strategy.install(t.engine)
    t.job["_lock"]=RLock()
    strategy.jobs[FUT]=t.job
    t.step=lambda:strategy.step(t.job,t.engine)
    t.post=lambda action:t.engine.app.test_client().post("/api/expiry-plan?series="+FUT,
        base_url=t.engine.ORIGIN,headers={"Origin":t.engine.ORIGIN},json={"action":action})
    try:
        yield t
    finally:
        t.doCleanups()

def hold(t):
    t.step()
    t.step()
    t.account["positions"]=[dict(symbol=s,position=1,frozen=0,direction="3") for s in t.engine.books]
    t.step()
    assert t.job["state"]=="holding"

def test_manual_resume(case):
    hold(case)
    assert case.post("takeover").json["state"]=="manual"
    case.account["positions"][0]["position"]=2
    assert case.post("resume").status_code==409
    assert case.job["state"]=="manual"
    case.account["positions"][0]["position"]=1
    assert case.post("resume").json["state"]=="holding"
    assert len(case.sent)==2

def test_manual_restart(case):
    hold(case)
    case.post("takeover")
    with patch.object(strategy,"Thread"),patch.object(strategy,"jobs",{}):
        strategy.install(type("Service",(),{"app":strategy_app()})())
        assert strategy.jobs[FUT]["state"]=="manual"

def strategy_app():
    from flask import Flask
    return Flask("new")

def test_signal_latched(case):
    hold(case)
    case.engine.account_ready=False
    for price in (30,56,35):
        for book in case.engine.books.values():
            book["last"]=price
        case.step()
    assert case.job["stage"]==2 and case.job["reason"]=="阶段回撤"
    assert len(case.sent)==2
    case.engine.account_ready=True
    case.step()
    assert len(case.sent)==4
    case.step()
    assert case.job["state"]=="done"

def test_no_after_hours_orders(case):
    hold(case)
    case.job["reason"]="止盈"
    case.clock.now.return_value=case.clock.now.return_value.replace(hour=15)
    case.step()
    assert len(case.sent)==2 and "休市" in case.job["note"]

def test_account_changed(case):
    hold(case)
    case.engine.trader.config["user"]="other"
    case.step()
    assert case.job["state"]=="review" and len(case.sent)==2

def test_offline_arm(case):
    strategy.jobs.clear()
    case.engine.account_ready=False
    assert case.post("arm").json["enabled"]
    assert not case.sent

def test_pending_no_duplicate(case):
    hold(case)
    case.account["orders"]=[["PX702C8300","1","2","3","3"]]
    case.job["reason"]="止损"
    case.step()
    assert len(case.sent)==2

def test_one_confirmed_close(case):
    hold(case)
    case.job.update(state="closing",session=["10","12"],refs=["3","4"],reason="止盈")
    case.account["orders"]=[[s,"10","12",str(i+3),"5" if i else "0","0","1","50","1",str(1-i)]
                            for i,s in enumerate(case.engine.books)]
    case.account["positions"].pop(0)
    case.step()
    assert case.job["closed"]==["PX702C8300"]
    case.step()
    assert len(case.sent)==3 and case.sent[-1]["symbol"]=="PX702P8100"

def test_no_weekend_login():
    with patch.object(ladder,"connection_window",return_value=False),patch.object(ladder,"sleep",side_effect=KeyboardInterrupt),patch.object(ladder,"NativeTrader") as native:
        with patch.object(ladder,"LOCAL") as local:
            local.__truediv__.return_value.read_text.return_value="{}"
            with pytest.raises(KeyboardInterrupt):ladder.connect_account()
        native.assert_not_called()


def test_pause_and_restore_day(case):
    hold(case)
    case.job["stage"]=2
    strategy.save(case.job,reason="阶段回撤")
    with patch.object(strategy,"Thread"),patch.object(strategy,"jobs",{}):
        strategy.install(type("Service",(),{"app":strategy_app()})())
        restored=strategy.jobs[FUT]
        assert restored["stage"]==2 and restored["state"]=="holding"
        strategy.step(restored,case.engine)
        assert len(case.sent)==4

def test_cross_day_order_ref_collision(case):
    hold(case)
    case.job.update(state="closing",session=["10","12"],refs=["3","4"],trade_day="20261222")
    case.engine.trader.trading_day="20261223"
    case.step()
    assert case.job["state"]=="review" and len(case.sent)==2

def test_financial_window():
    assert strategy.schedule({"series":"CFFEX.IO2701","expiry":"2026-12-25"})=="2026-12-22 09:35"
    assert not active(datetime(2026,12,22,9,5),"CFFEX.IO2701")
    assert active(datetime(2026,12,22,9,29),"CFFEX.IO2701",lead=1)

def test_retry_after_timeout():
    with patch.object(ladder,"connection_window",return_value=True),patch.object(ladder,"sleep"),patch.object(ladder,"NativeTrader") as native:
        with patch.object(ladder,"LOCAL") as local:
            local.__truediv__.return_value.read_text.return_value="{}"
            native.return_value.login.side_effect=[TimeoutError(),TimeoutError(),ValueError()]
            ladder.connect_account("fake")
            assert native.return_value.login.call_count==3
            native.return_value.confirm_settlement.assert_not_called()


def review_case(t):
    t.step()
    t.account.update(positions=[],orders=[],trades=[])
    for r in t.engine.journal.values():
        r.update(status="reject",action="sell_open",filled=0,lots=1,fills=[])
    t.step()
    assert t.job["state"]=="review"


def test_review_no_fill_after_restart(case):
    review_case(case)
    case.engine.journal.clear()
    result=case.post("review")
    assert result.json["state"]=="done"
    assert len(case.sent)==2
    assert case.post("review").status_code==409


def test_review_pending_offline_and_unknown(case):
    review_case(case)
    case.engine.account_ready=False
    assert case.post("review").json["state"]=="review"
    case.engine.account_ready=True
    case.account["orders"]=[["PX702C8300","1","2","3","3"]]
    assert case.post("review").json["state"]=="review"
    case.account["orders"]=[]
    case.job.pop("confirmed_empty_refs")
    case.engine.journal.clear()
    assert case.post("review").json["state"]=="review"
    assert len(case.sent)==2


def test_review_partial_then_complete(case):
    review_case(case)
    case.job.pop("confirmed_empty_refs")
    with patch.object(strategy,"Thread") as worker:
        for i,r in enumerate(case.engine.journal.values()):
            r.update(status="0",filled=1,fills=[dict(price=53,lots=1)])
            case.account["positions"].append(dict(symbol=r["symbol"],direction="3",position=1,frozen=0))
            assert case.post("review").json["state"]==("review" if i==0 else "holding")
        assert case.job["entry"]["price"]==106
        assert sum(call.kwargs["target"] is strategy.run for call in worker.call_args_list)==1
        assert len(case.sent)==2


def test_review_disconnected_session_label(case):
    review_case(case)
    case.engine.account_ready=False
    case.job["hours"]=PX
    for hour,label in [(16,"等待下一次开盘"),(21,"等待 SimNow 重连")]:
        case.clock.now.return_value=case.clock.now.return_value.replace(hour=hour)
        assert case.post("review").json["review_label"]==label


@pytest.mark.parametrize("issue",["none","one_leg","position","trade","pending","unknown","expired"])
def test_review_unavailable_pair(case,issue):
    review_case(case)
    case.job.pop("confirmed_empty_refs")
    case.engine.journal.clear()
    if issue=="position":
        case.account["positions"]=[dict(symbol="PX702P8100",position=1)]
    if issue=="trade":
        case.account["trades"]=[["PX702P8100"]]
    if issue=="pending":
        case.account["orders"]=[["PX702P8100","1","2","3","3"]]
    if issue=="expired":
        case.clock.now.return_value=case.clock.now.return_value.replace(day=26)
    case.engine.trader._support_cache={FUT:(True,float("inf")),
        fixtures.C:(True if issue=="one_leg" else None if issue=="unknown" else False,float("inf")),
        fixtures.P:(False,float("inf"))}
    result=case.post("review").json
    assert result["state"]==("done" if issue=="none" else "review")
    if issue=="none":
        assert result["review_label"]=="核对完成"
        assert "不支持" in result["note"]
    assert len(case.sent)==2


@pytest.mark.parametrize("cost,expected,exit_reason",[(97,2,None),(98,1,"阶段回撤"),(104,1,"阶段回撤")])
def test_reconnect_rebound(cost,expected,exit_reason):
    job=dict(entry={"price":100},stage=0)
    candidate=dict(stage=1,reason="阶段回撤",source="分钟估算",peak=15)
    assert recovery.restore_stage(job,candidate,[cost/2]*2)==exit_reason
    assert job["stage"]==expected and job["peak"]==15


def test_reconnect_missing_minutes_never_downgrade():
    t=datetime.fromisoformat("2026-12-28T09:10:00+08:00").timestamp()
    job=dict(entry={"price":100,"ts":t-120},stage=2,series=FUT,legs=["C","P"])
    rows=[{"ts":t,"close":40},{"ts":t+60,"close":51}]
    assert not recovery.minute_replay(job,[rows,rows[:1]],t,t+120)
    assert job["stage"]==2
    assert recovery.minute_replay(job,[rows,rows],t,t+120)
    assert job["reason"]=="阶段回撤"


def test_last_display_is_not_account(tmp_path,monkeypatch):
    import json
    path=tmp_path/"last.json"
    a=dict(funds=[dict(balance=200,profit=3,margin=20,available=180)],positions=[dict(symbol="A",position=1)])
    for k,v in dict(display_file=path,display_snapshot=None,display_saved=0,account=a,
                    funds_version=1,position_version=1,account_ready=True,
                    books={"A":dict(last=10,multiplier=5,valid_last=True)}).items():
        monkeypatch.setattr(ladder,k,v)
    ladder.remember_display()
    a["funds"][0]["balance"]=205
    ladder.remember_display()
    a.clear()
    ladder.remember_display(final=True)
    data=json.loads(path.read_text())
    assert data["funds"]["balance"]==205 and data["marks"]["A"]["last"]==10
    assert not ladder.account


def test_reconnect_checks_current_positions_and_prices(case):
    hold(case)
    case.job["_restoring"]=dict(source="分钟估算",reason="阶段回撤",stage=1,
                                peak=13,end=case.clock.now.return_value.timestamp())
    case.engine.account_ready=False
    case.step()
    assert "_restoring" in case.job
    case.engine.account_ready=True
    for book in case.engine.books.values():
        book["last"]=50
    case.step()
    assert case.job["stage"]==2 and not case.job["gap"] and not case.job["reason"]
    assert len(case.sent)==2
