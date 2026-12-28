"""Offline scenarios: no bridge, external quotes, or account."""
import tempfile
from datetime import datetime
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from flask import Flask, jsonify
from expiry_options import strategy

FUT="CZCE.PX702"
C=FUT+"C8300"
P=FUT+"P8100"
GROUP=dict(series=FUT,expiry="2026-12-25",underlying=FUT,
           options=[[C,"C",8300],[P,"P",8100],[FUT+"C8000","C",8000],
                    [FUT+"C8500","C",8500],[FUT+"P7900","P",7900],[FUT+"P8000","P",8000]])
AT="2026-12-22 09:05"


class StrategyTests(TestCase):
    def test_schedule(self):
        self.assertEqual(strategy.schedule(GROUP),AT)
        self.assertEqual(strategy.schedule(dict(GROUP,expiry="2026-10-12")),"2026-09-30 09:05")

    def test_ma_night_override_requires_manual_switch(self):
        group=dict(series="CZCE.MA702",expiry="2027-01-13")
        strategy.workspace.calendar_data=[group]
        now=datetime.fromisoformat("2026-12-28T21:05:04+08:00")
        self.assertEqual(strategy.next_open(group,now),"2026-12-28 21:05")
        self.assertEqual(strategy.next_open(group,now.replace(minute=6)),"2027-01-08 09:05")
        self.assertEqual(strategy.next_open(dict(group,series="CZCE.FG702"),now),"2027-01-08 09:05")
        with patch.object(strategy,"Thread") as worker:
            strategy.scan(self.engine,now)
            self.assertFalse(strategy.jobs)
            strategy.enabled.add("CZCE.MA")
            strategy.scan(self.engine,now.replace(minute=4))
            self.assertFalse(strategy.jobs)
            strategy.scan(self.engine,now)
            strategy.scan(self.engine,now)
            worker.return_value.start.assert_called_once()

    def test_selection(self):
        q={s:{"price":v} for s,v in zip([FUT,C,P,FUT+"C8000",FUT+"C8500",FUT+"P7900",FUT+"P8000"],
                                       [8200,90,80,99,100,10,70])}
        self.assertEqual(strategy.choose(GROUP,q),[C,P])
        q[C]["price"]=10
        self.assertEqual(strategy.choose(GROUP,q),[])

    def test_exits(self):
        for high,low,reason in [(90,98,"阶段回撤"),(70,100,"阶段回撤"),(100,150,"止损"),(100,20,"止盈")]:
            job={"entry":{"price":100}}
            self.assertIsNone(strategy.risk(job,[high/2]*2))
            self.assertEqual(strategy.risk(job,[low/2]*2),reason)
        self.assertEqual(strategy.risk(job,[0,80]),"单腿归零")

    def setUp(self):
        self.enterContext(patch.object(strategy,"enabled",set()))
        self.enterContext(patch.object(strategy,"jobs",{}))
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(strategy,"ROOT",Path(tmp.name)))
        self.enterContext(patch.object(strategy.workspace,"calendar_data",[GROUP]))
        self.clock=self.enterContext(patch.object(strategy,"datetime",wraps=datetime))
        self.preview=self.enterContext(patch.object(strategy,"preview",return_value=[C,P]))
        self.clock.now.return_value=datetime.fromisoformat(AT+":04+08:00")
        self.job=dict(series=FUT,state="armed",at=AT)
        self.sent=[]
        self.account={}
        self.engine=SimpleNamespace(app=Flask(__name__),trade_lock=Lock(),track_changes=lambda:None,
            subscribe_codes=lambda codes:[],account_ready=True,trader=SimpleNamespace(online=True),
            query=lambda label:{"CZCE"},
            quote_error=lambda *args:None, valid_tick=lambda *args:True, live_account=lambda:self.account,
            journal={},place_order=self.place,books={s.split(".")[1]:dict(stamp=AT+":02",last=55,
            valid_last=True,bid=[[54,1]],ask=[[56,1]]) for s in (C,P)})

    def place(self,data):
        self.sent.append(data)
        ref=str(len(self.sent))
        self.engine.journal[ref]=dict(symbol=data["symbol"],click_id=data["click_id"],status="0",fills=[dict(price=data["price"],time="09:05:05")])
        return jsonify(ref=ref)

    def test_cycle(self):
        step=lambda:strategy.step(self.job,self.engine)
        step()
        self.assertEqual([(r["mode"],r["side"],r["price"],r["lots"]) for r in self.sent],[("open","sell",54,1)]*2)
        step()
        self.assertEqual(self.job["entry"]["price"],108)
        self.assertEqual(self.job["entry"]["ts"],self.clock.now.return_value.timestamp()+1)
        self.account["positions"]=[dict(symbol=s,position=1,frozen=0,direction="3") for s in self.engine.books]
        for b in self.engine.books.values():
            b.update(last=9,ask=[[10,1]])
        step()
        step()
        self.assertEqual(self.job["state"],"done")
        self.assertEqual(self.job["exit"]["price"],20)
        self.assertEqual([(r["mode"],r["side"],r["price"]) for r in self.sent[2:]],[("close","buy",10)]*2)

    def test_missed(self):
        self.clock.now.return_value=datetime.fromisoformat(AT+":04+08:00").replace(minute=6)
        strategy.step(self.job,self.engine)
        self.assertEqual(self.job["state"],"missed")
        self.assertFalse(self.sent)

    def test_partial(self):
        strategy.step(self.job,self.engine)
        self.engine.journal["2"].update(status="reject",fills=[])
        strategy.step(self.job,self.engine)
        self.assertEqual(self.job["state"],"review")
        self.assertNotIn("entry",self.job)

    def test_api(self):
        self.engine.ORIGIN="http://127.0.0.1:5353"
        self.clock.now.return_value=datetime.fromisoformat("2026-12-21T09:05:00+08:00")
        self.enterContext(patch.object(strategy,"jobs",{}))
        worker=self.enterContext(patch.object(strategy,"Thread"))
        strategy.install(self.engine)
        client=self.engine.app.test_client()
        url="/api/expiry-plan?series="+FUT
        self.assertEqual(client.get(url).json["state"],"off")
        self.assertEqual(client.post(url,json={"action":"arm"}).status_code,403)
        def post(action):
            return client.post(url,base_url=self.engine.ORIGIN,headers={"Origin":self.engine.ORIGIN},
                               json={"action":action})
        self.assertEqual(post("arm").json["state"],"armed")
        self.assertEqual(post("arm").status_code,409)
        self.assertEqual([c.kwargs["target"].__name__ for c in worker.call_args_list], ["monitor", "check"])
        self.assertEqual(post("stop").json["state"],"off")
        self.assertFalse(self.sent)

    def test_px_after_weekend(self):
        group=dict(GROUP, expiry="2026-12-29")
        for when,expected in [
            ("2026-12-23 13:00","2026-12-24 09:05"),
            ("2026-12-25 08:50","2026-12-25 09:05"),
            ("2026-12-25 23:08","2026-12-28 09:05"),
            ("2026-12-28 09:05","2026-12-28 09:05"),
            ("2026-12-28 09:06",None),("2026-12-29 08:59",None)]:
            self.assertEqual(strategy.next_open(group,datetime.fromisoformat(when)),expected)

    def test_restart_and_rollover(self):
        strategy.set_enabled("CZCE.PX",True)
        strategy.enabled.clear()
        worker=self.enterContext(patch.object(strategy,"Thread"))
        strategy.install(self.engine)
        self.assertIn("CZCE.PX",strategy.enabled)
        future=dict(GROUP,series="CZCE.PX703",expiry="2027-01-22")
        now=datetime.fromisoformat("2026-12-23T09:05:04+08:00")
        self.clock.now.return_value=now
        self.assertTrue(strategy.summary(future,now)["enabled"])
        self.assertFalse(strategy.summary(dict(future,series="CZCE.SR703"),now)["enabled"])
        strategy.scan(self.engine,now)
        strategy.scan(self.engine,now)
        self.assertEqual(worker.call_count,2) # monitor and exactly one execution
        for book in self.engine.books.values():
            book["stamp"]="2026-12-23 09:05:03"
        job=strategy.jobs[FUT]
        strategy.step(job,self.engine)
        self.assertEqual(len(self.sent),2)
        job["state"]="done"
        strategy.scan(self.engine,now.replace(day=24))
        self.assertEqual(worker.call_count,2)

    def test_switch_off(self):
        strategy.set_enabled("CZCE.PX",True)
        strategy.set_enabled("CZCE.PX",False)
        self.enterContext(patch.object(strategy,"Thread"))
        strategy.install(self.engine)
        strategy.scan(self.engine,self.clock.now.return_value)
        self.assertFalse(strategy.enabled)
        self.assertFalse(strategy.jobs)

    def test_other_strikes_do_not_block_opening(self):
        self.account["positions"]=[dict(symbol="PX702C8500",position=1)]
        self.account["orders"]=[["PX702P7900",None,None,None,"3"]]
        self.engine.journal["old"]=dict(symbol="PX702P8000",status="sent")
        strategy.step(self.job,self.engine)
        self.assertEqual([r["symbol"] for r in self.sent],["PX702C8300","PX702P8100"])

    def test_selected_call_pending_blocks_pair(self):
        self.account["orders"]=[["PX702C8300",None,None,None,"3"]]
        strategy.step(self.job,self.engine)
        self.assertFalse(self.sent)
        self.assertEqual(self.job["state"],"review")

    def test_missing_put_blocks_both_before_submission(self):
        self.engine.query=lambda label: {"CZCE"} if label=="instrument:PX702C8300" else set()
        strategy.step(self.job,self.engine)
        self.assertFalse(self.sent)
        self.assertEqual(self.job["state"],"done")
        self.assertIn("PX702P8100",self.job["note"])

    def test_conflict(self):
        self.account["positions"]=[dict(symbol="PX702P8100",position=1)]
        strategy.step(self.job,self.engine)
        self.assertFalse(self.sent)
        self.assertEqual(self.job["state"],"review")

    def test_single_night_window(self):
        hours={"night":[["21:00","23:00"]]}
        strategy.workspace.calendar_data=[dict(GROUP,hours=hours)]
        self.job.update(once=True,at="2026-12-21 21:05")
        strategy.jobs[FUT]=self.job
        self.engine.trader.config={"user":"demo"}
        strategy.jobs["old"]=dict(state="review",series="CZCE.PX703")
        self.account.update(positions=[],orders=[],trades=[])
        calls=[]
        def query(label):
            calls.append(label)
            return {"CZCE"}
        self.engine.query=query
        for b in self.engine.books.values():
            b.update(hours=hours,stamp="2026-12-21 21:05:02")
        self.clock.now.return_value=datetime.fromisoformat("2026-12-21T21:04:59+08:00")
        strategy.step(self.job,self.engine)
        self.assertFalse(self.sent)
        self.clock.now.return_value=datetime.fromisoformat("2026-12-21T21:05:04+08:00")
        self.account["positions"]=[dict(symbol="A",position=1)]
        strategy.step(self.job,self.engine)
        self.assertFalse(self.sent)
        strategy.jobs["old"]["series"]="CZCE.MA702"
        strategy.step(self.job,self.engine)
        self.assertEqual(calls,["instrument:PX702","instrument:PX702C8300","instrument:PX702P8100"])
        self.assertEqual(len(self.sent),2)
        self.assertFalse(strategy.enabled)
        self.assertEqual(strategy.jobs["old"]["state"],"review")

    def test_ma_night_ignores_px_review_only_across_products(self):
        job=dict(series="CZCE.MA702",state="armed")
        for state in ("review","opening","closing","holding"):
            other=dict(series="CZCE.PX702",state=state,reason="止损")
            self.assertFalse(strategy.blocks_opening(other,job))
            self.assertTrue(strategy.blocks_opening(dict(other,series="CZCE.MA703"),job))

    def test_night_test_never_catches_up(self):
        self.job.update(once=True,at="2026-12-21 21:05")
        self.clock.now.return_value=datetime.fromisoformat("2026-12-21T21:06:00+08:00")
        strategy.step(self.job,self.engine)
        self.assertEqual(self.job["state"],"missed")
        self.assertFalse(self.sent)
        self.preview.assert_not_called()

    def test_cancel_one_time_after_restart(self):
        self.engine.ORIGIN="http://127.0.0.1:5353"
        strategy.save(self.job,once=True,at="2026-12-22 21:05")
        self.enterContext(patch.object(strategy,"Thread"))
        strategy.install(self.engine)
        client=self.engine.app.test_client()
        url="/api/expiry-plan?brief=1&series="+FUT
        self.assertTrue(client.get(url).json["enabled"])
        response=client.post(url,base_url=self.engine.ORIGIN,headers={"Origin":self.engine.ORIGIN},json={"action":"stop"})
        self.assertFalse(response.json["enabled"])
        self.assertEqual(strategy.jobs[FUT]["state"],"off")

    def test_support_messages(self):
        self.assertIn("不支持此期权和期货",strategy.support_text(False,False))
        self.assertIn("支持期货，但不支持此期权",strategy.support_text(True,False))
        self.assertIn("支持此期货和期权",strategy.support_text(True,True))
        self.assertNotIn("不支持",strategy.support_text(True,None))
        self.engine.trader.online=False
        self.assertIn("未连接",strategy.support_status(self.engine,GROUP,[C,P]))

    def test_support_query_is_read_only_and_cached(self):
        calls=[]
        def query(label):
            calls.append(label)
            return {"CZCE"} if label=="instrument:PX702" else set()
        self.engine.query=query
        with patch.object(strategy,"Thread") as worker:
            def run(*,target,args,daemon):
                return SimpleNamespace(start=lambda:target(*args))
            worker.side_effect=run
            for _ in range(4):
                result=strategy.support_status(self.engine,GROUP,[C,P])
        self.assertEqual(len(calls),3)
        self.assertIn("支持期货，但不支持此期权",result)
        self.assertIn("PX702P8100",result)
        self.assertFalse(self.sent)
