"""Verify cross-origin POST requests are rejected on 5340 and 5351 services."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class OriginCheckTest(unittest.TestCase):
    def test_large_order_5340_rejects_cross_origin_post(self):
        script = r"""
import sys
sys.path.insert(0, sys.argv[1])
import server
client = server.app.test_client()
for path, body in [("/api/sweep", {"lots": 1000}), ("/api/clientlog", {"msg": "x"}), ("/api/monitor-pause", {"paused": True})]:
    resp = client.post(path, base_url="http://127.0.0.1:5340",
                       headers={"Origin": "https://evil.example"}, json=body)
    assert resp.status_code == 403, (path, resp.status_code)
ok = client.post("/api/monitor-pause", base_url="http://127.0.0.1:5340",
                 headers={"Origin": "http://127.0.0.1:5340"}, json={"paused": "bad"})
assert ok.status_code == 400, ok.status_code
"""
        result = subprocess.run(
            [sys.executable, "-c", script, str(ROOT / "backend" / "analysis")],
            text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_charts_5351_rejects_cross_origin_post(self):
        script = r"""
import runpy, sys, threading
from pathlib import Path
import unittest.mock as mock, werkzeug.serving
threading.Thread.start = lambda self: None
http = mock.MagicMock()
werkzeug.serving.make_server = lambda *args, **kwargs: http
exists = Path.exists
Path.exists = lambda p: True if p.name == "stop" else exists(p)
sys.path.insert(0, sys.argv[1])
ns = runpy.run_path(str(Path(sys.argv[1]) / "server.py"), run_name="__main__")
client = ns["app"].test_client()
r1 = client.post("/api/workspace-layout", base_url="http://127.0.0.1:5351",
                 headers={"Origin": "https://evil.example"}, json={"pages": []})
assert r1.status_code == 403, r1.status_code
r2 = client.post("/api/trend", base_url="http://127.0.0.1:5351",
                 headers={"Origin": "https://evil.example"}, data={"enabled": "false"})
assert r2.status_code == 403, r2.status_code
r3 = client.post("/api/workspace-layout", base_url="http://127.0.0.1:5351",
                 headers={"Origin": "http://127.0.0.1:5351"}, json={"invalid": True})
assert r3.status_code == 400, r3.status_code
"""
        result = subprocess.run(
            [sys.executable, "-c", script, str(ROOT / "frontend" / "charts")],
            text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
