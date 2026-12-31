"""5351 startup integration without connecting to the market."""
import subprocess
import sys
from pathlib import Path


def test_standalone_registers_trend_without_moving_reminder_data():
    source = Path(__file__).resolve().parent
    script = r'''
import runpy, sys, threading, flask
from pathlib import Path
threading.Thread.start = lambda self: None
import werkzeug.serving, unittest.mock as mock
http = mock.MagicMock()
http.__enter__.return_value.handle_request.side_effect = AssertionError("unexpected server loop")
werkzeug.serving.make_server = lambda *args, **kwargs: http
exists = Path.exists
Path.exists = lambda p: True if p.name == "stop" else exists(p)
sys.path.insert(0, sys.argv[1])
ns = runpy.run_path(str(Path(sys.argv[1]) / 'server.py'), run_name='__main__')
client = ns['app'].test_client()
assert b'STRUCTURE_STANDALONE_TREND=true' in client.get('/').data
assert client.get('/api/trend').status_code == 200
assert client.get('/api/trend/history?date=2026-12-06').status_code == 200
assert client.get('/api/workspace-events').status_code == 200
assert client.get('/indicator/workspace.js').status_code == 200
assert Path(ns['reminder'].PATH).as_posix().endswith('runtime/structure-reminder.json')
assert ns['trend_workspace'].trend_history_path.parent == Path(sys.argv[1]) / 'data'
'''
    result = subprocess.run([sys.executable, '-c', script, str(source)], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_scan_trends_drops_failed_series_without_raising():
    source = Path(__file__).resolve().parent
    script = r'''
import runpy, sys, threading
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
import unittest.mock as mock, werkzeug.serving

threading.Thread.start = lambda self: None
http = mock.MagicMock()
werkzeug.serving.make_server = lambda *args, **kwargs: http
exists = Path.exists
Path.exists = lambda p: True if p.name == "stop" else exists(p)
sys.path.insert(0, sys.argv[1])
ns = runpy.run_path(str(Path(sys.argv[1]) / 'server.py'), run_name='__main__')
tw = ns['trend_workspace']
ws = tw.workspace

created = []
class FakeApi:
    def is_serial_ready(self, _):
        return False
    def create_task(self, coro):
        coro.close()
        f = Future()
        if not created:
            f.set_result([SimpleNamespace(underlying_symbol="SHFE.ag2701", last_price=100, pre_settlement=100, datetime="")])
        elif len(created) == 1:
            f.set_exception(RuntimeError("boom"))
        else:
            f.set_result(None)
        created.append(f)
        return f

ws.tq = lambda: FakeApi()
tw.trend_server.rules = dict(enabled=True, minutes=5, bars=6, percent=2.0, streak=3, mode="all")
tw.trend_server.status = "ok"
calls = 0
def submit(fn, priority=1):
    global calls
    calls += 1
    if calls > 5:
        raise SystemExit(0)
    fn()
    f = Future()
    f.set_result(None)
    return f

ws._live_worker.submit = submit
tw.time.sleep = lambda *_: None
try:
    tw.scan_trends()
except SystemExit:
    pass
assert tw.trend_server.status == "ok", f"unexpected error status: {tw.trend_server.status}"
assert len(created) >= 3, f"expected retry after failed task, got {len(created)} tasks"
'''
    result = subprocess.run([sys.executable, '-c', script, str(source)], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr

