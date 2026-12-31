"""Offline tests for CFFEX index options (IO/HO/MO) catalog lookup."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CffexIndexOptionsTest(unittest.TestCase):
    def test_io_ho_mo_contracts_and_option_quotes(self):
        script = r"""
import runpy, sys, threading
from pathlib import Path
from types import SimpleNamespace
import unittest.mock as mock, werkzeug.serving

threading.Thread.start = lambda self: None
http = mock.MagicMock()
werkzeug.serving.make_server = lambda *args, **kwargs: http
exists = Path.exists
Path.exists = lambda p: True if p.name == "stop" else exists(p)
sys.path.insert(0, sys.argv[1])
ns = runpy.run_path(str(Path(sys.argv[1]) / "server.py"), run_name="__main__")
srv = ns["trend_workspace"].workspace

# Simulate warmed catalog with IF/IH/IM futures and IO/HO/MO options.
srv._catalog = {
    ("CFFEX", "if"): (["CFFEX.IF2701"], []),
    ("CFFEX", "io"): ([], ["CFFEX.IO2701-C-4000", "CFFEX.IO2701-P-3800"]),
    ("CFFEX", "ih"): (["CFFEX.IH2701"], []),
    ("CFFEX", "ho"): ([], ["CFFEX.HO2701-C-2600"]),
    ("CFFEX", "im"): (["CFFEX.IM2701"], []),
    ("CFFEX", "mo"): ([], ["CFFEX.MO2701-P-6000"]),
}
srv._api = SimpleNamespace(
    get_quote_list=lambda symbols: [
        SimpleNamespace(last_price=3900.0 if "IF" in s else 55.0, volume=100, datetime="2026-12-27 09:30:00")
        for s in symbols
    ]
)
srv._worker.submit = lambda fn, *a, **kw: SimpleNamespace(result=lambda timeout=None: fn(*a))

# Ensure futures-only PRODUCTS was not polluted with IO/HO/MO.
assert "IO" not in srv.PRODUCTS["CFFEX"]
assert "HO" not in srv.PRODUCTS["CFFEX"]
assert "MO" not in srv.PRODUCTS["CFFEX"]

client = srv.app.test_client()
for code, option, expected_underlying in [
    ("IO", "CFFEX.IO2701-C-4000", "CFFEX.IF2701"),
    ("HO", "CFFEX.HO2701-C-2600", "CFFEX.IH2701"),
    ("MO", "CFFEX.MO2701-P-6000", "CFFEX.IM2701"),
]:
    resp = client.get(f"/api/contracts?q={code}")
    assert resp.status_code == 200, (code, resp.get_json())
    data = resp.get_json()
    assert data["ok"] is True
    by_sym = {row["symbol"]: row for row in data["contracts"]}
    assert option in by_sym, (code, by_sym)
    assert by_sym[option]["underlying"] == expected_underlying

qresp = client.get("/api/option-quotes?underlying=CFFEX.IO2701")
assert qresp.status_code == 200, qresp.get_json()
quotes = qresp.get_json()["quotes"]
assert "CFFEX.IF2701" in quotes
assert "CFFEX.IO2701-C-4000" in quotes
assert "CFFEX.IO2701-P-3800" in quotes
"""
        result = subprocess.run(
            [sys.executable, "-c", script, str(ROOT / "frontend" / "charts")],
            text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
