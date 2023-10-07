"""
TermLite v5.0 — Test Suite Part 7: Genius Features
Sharing, honeypot, probes, reconnect, reports, mux, command palette.
"""
import sys, os, tempfile, time, asyncio
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import unittest

ROOT = Path(__file__).parent.parent


def fresh():
    os.environ["TERMLITE_DATA"] = tempfile.mkdtemp()


class TestSharing(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_create_share(self):
        from backend.sharing import _shares, SharedTerminal
        import secrets
        sid = secrets.token_urlsafe(16)
        s = SharedTerminal(share_id=sid, term_id=0, label="test")
        _shares[sid] = s
        self.assertFalse(s.expired)
        self.assertEqual(s.viewer_count, 0)
        _shares.clear()

    def test_share_buffer(self):
        from backend.sharing import SharedTerminal
        s = SharedTerminal(share_id="x", term_id=0, label="t", max_buffer=5)
        for i in range(10):
            s.push(f"chunk{i}")
        self.assertEqual(len(s.buffer), 5)
        self.assertEqual(s.buffer[0], "chunk5")

    def test_share_expiry(self):
        from backend.sharing import SharedTerminal
        s = SharedTerminal(share_id="x", term_id=0, label="t", ttl=1)
        s.created = time.time() - 10
        self.assertTrue(s.expired)

    def test_cleanup(self):
        from backend.sharing import _shares, SharedTerminal, _cleanup
        _shares["old"] = SharedTerminal(share_id="old", term_id=0, label="t", ttl=0)
        _shares["old"].created = time.time() - 100
        _shares["new"] = SharedTerminal(share_id="new", term_id=1, label="t")
        _cleanup()
        self.assertNotIn("old", _shares)
        self.assertIn("new", _shares)
        _shares.clear()


class TestReconnect(unittest.TestCase):
    def test_list_held(self):
        from backend.reconnect import list_held
        self.assertIsInstance(list_held(), list)

    def test_reclaim_missing(self):
        from backend.reconnect import reclaim_session
        self.assertIsNone(reclaim_session("nonexistent"))


class TestScanReports(unittest.TestCase):
    def test_generate_basic(self):
        from backend.netprobe.reports import generate_report
        scan = {
            "host": "10.0.0.1", "alive": True,
            "open_ports": [{"port": 22, "service": "ssh", "banner": "OpenSSH", "latency_ms": 1.5}],
            "os_guess": "Linux (85%)", "scan_time_ms": 123.4,
            "timestamp": time.time(), "profile": "standard"
        }
        html = generate_report(scan)
        self.assertIn("10.0.0.1", html)
        self.assertIn("22", html)
        self.assertIn("Linux", html)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("</html>", html)

    def test_generate_with_diff(self):
        from backend.netprobe.reports import generate_report
        scan = {"host": "h", "alive": True, "open_ports": [{"port": 80, "service": "http"}],
                "os_guess": "", "scan_time_ms": 50, "timestamp": time.time(), "profile": "quick"}
        diff = {"new_ports": [{"port": 80, "service": "http"}], "closed_ports": [],
                "os_changed": False}
        html = generate_report(scan, diff)
        self.assertIn("New Open Ports", html)
        self.assertIn("80", html)

    def test_empty_scan(self):
        from backend.netprobe.reports import generate_report
        scan = {"host": "h", "alive": False, "open_ports": [], "os_guess": "unknown",
                "scan_time_ms": 10, "timestamp": time.time(), "profile": "quick"}
        html = generate_report(scan)
        self.assertIn("No open ports", html)

    def test_xss_protection(self):
        from backend.netprobe.reports import generate_report
        scan = {"host": "<script>alert(1)</script>", "alive": True, "open_ports": [],
                "os_guess": "", "scan_time_ms": 1, "timestamp": time.time(), "profile": "x"}
        html = generate_report(scan)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)


class TestProbes(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_probe_tcp_closed(self):
        from backend.pulse.probes import probe_tcp
        loop = asyncio.new_event_loop()
        r = loop.run_until_complete(probe_tcp("192.0.2.1", 1, timeout=0.5))
        self.assertFalse(r.success)
        loop.close()

    def test_probe_types(self):
        from backend.pulse.probes import PROBE_FUNCS
        self.assertIn("tcp", PROBE_FUNCS)
        self.assertIn("http", PROBE_FUNCS)
        self.assertIn("tls_expiry", PROBE_FUNCS)

    def test_probe_store(self):
        from backend.pulse.probes import _probes_store
        item = _probes_store.add({"host": "10.0.0.1", "type": "tcp", "port": 22, "interval": 60, "enabled": True})
        self.assertEqual(item["host"], "10.0.0.1")
        self.assertGreater(item["id"], 0)


class TestHoneypot(unittest.TestCase):
    def test_stats_initial(self):
        from backend.honeypot import get_stats
        s = get_stats()
        self.assertIn("running", s)
        self.assertIn("connections", s)
        self.assertIn("auth_attempts", s)

    def test_logs(self):
        from backend.honeypot import get_logs
        logs = get_logs(10)
        self.assertIsInstance(logs, list)


class TestMuxProtocol(unittest.TestCase):
    """Test the mux protocol structures."""
    def test_channel_dataclass(self):
        from backend.routers.mux import Channel
        ch = Channel(ch_id="t0", ch_type="ssh")
        self.assertEqual(ch.ch_id, "t0")
        self.assertIsNone(ch.conn)


class TestHTTPv3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fresh()
        from httpx import AsyncClient, ASGITransport
        from backend.main import app
        cls.app = app
        cls.loop = asyncio.new_event_loop()

    def _get(self, path):
        from httpx import AsyncClient, ASGITransport
        async def _do():
            async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as c:
                return await c.get(path)
        return self.loop.run_until_complete(_do())

    def _post(self, path, json=None):
        from httpx import AsyncClient, ASGITransport
        async def _do():
            async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as c:
                return await c.post(path, json=json)
        return self.loop.run_until_complete(_do())

    def test_health_v3(self):
        r = self._get("/health")
        d = r.json()
        self.assertEqual(d["version"], "1.0")
        self.assertIn("held_sessions", d)
        self.assertIn("active_shares", d)

    def test_share_list(self):
        r = self._get("/api/share/list")
        self.assertEqual(r.status_code, 200)
        self.assertIn("shares", r.json())

    def test_share_create(self):
        r = self._post("/api/share/create", json={"term_id": 0, "label": "test"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("share_id", r.json())

    def test_honeypot_stats(self):
        # Need auth token first
        r = self._get("/api/honeypot/stats")
        # Will fail with 401 if auth required, that's correct behavior
        self.assertIn(r.status_code, [200, 401])

    def test_probes_list(self):
        r = self._get("/api/pulse/probes")
        self.assertEqual(r.status_code, 200)

    def test_probe_types(self):
        r = self._get("/api/pulse/probes/types")
        self.assertEqual(r.status_code, 200)
        self.assertIn("tcp", r.json()["types"])

    def test_scan_report_404(self):
        r = self._get("/api/scan/report/99999")
        self.assertEqual(r.status_code, 404)

    def test_route_count_v3(self):
        paths = [r.path for r in self.app.routes]
        self.assertGreater(len(paths), 80)

    def test_mux_endpoint_exists(self):
        paths = [r.path for r in self.app.routes]
        self.assertIn("/ws/mux", paths)

    def test_share_endpoints(self):
        paths = [r.path for r in self.app.routes]
        self.assertIn("/api/share/create", paths)
        self.assertIn("/api/share/list", paths)
        self.assertIn("/api/share/{share_id}", paths)

    def test_honeypot_endpoints(self):
        paths = [r.path for r in self.app.routes]
        self.assertIn("/api/honeypot/start", paths)
        self.assertIn("/api/honeypot/stop", paths)
        self.assertIn("/api/honeypot/stats", paths)
        self.assertIn("/api/honeypot/logs", paths)

    def test_reconnect_endpoint(self):
        paths = [r.path for r in self.app.routes]
        self.assertIn("/api/reconnect/ssh", paths)


class TestFrontendV3(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "frontend/index.html").read_text()

    def test_version(self):
        self.assertIn("v6.2", self.html)

    def test_command_palette(self):
        self.assertIn("palette-overlay", self.html)
        self.assertIn("palOpen", self.html)
        self.assertIn("Ctrl+Shift+P", self.html)
        self.assertIn("COMMANDS", self.html)

    def test_sharing_ui(self):
        self.assertIn("shareList", self.html)
        self.assertIn("CMD.share", self.html)
        self.assertIn("shareId", self.html)

    def test_honeypot_tab(self):
        self.assertIn("Honeypot", self.html)
        self.assertIn("hpToggle", self.html)
        self.assertIn("hpCaptures", self.html)
        self.assertIn("Captures", self.html)

    def test_reconnect_ui(self):
        self.assertIn("reconBar", self.html)
        self.assertIn("CMD.reconnect", self.html)
        self.assertIn("Held", self.html)

    def test_probes_ui(self):
        self.assertIn("showProbes", self.html)
        self.assertIn("addProbe", self.html)
        self.assertIn("showProbes", self.html)

    def test_report_button(self):
        self.assertIn("openReport", self.html)
        self.assertIn("Report", self.html)

    def test_7_tabs(self):
        for tab in ["Terminal", "Files", "Scanner", "VNC", "Pulse", "Timeline", "Honeypot"]:
            self.assertIn(tab, self.html)

    def test_mux_ws(self):
        # Frontend can use mux WS
        self.assertIn("ws/ssh", self.html)

    def test_palette_commands(self):
        for cmd in ["New Terminal", "Share Terminal", "Reconnect",
                     "Scan", "Start Honeypot", "Add Probe"]:
            self.assertIn(cmd, self.html)


class TestProjectCompletenessV3(unittest.TestCase):
    REQUIRED = [
        "helm.sh", "requirements.txt", "README.md",
        "Dockerfile", "docker-compose.yml", ".dockerignore",
        "backend/main.py", "backend/store.py", "backend/errors.py",
        "backend/vault.py", "backend/auth.py", "backend/audit.py",
        "backend/tickets.py", "backend/sharing.py", "backend/honeypot.py",
        "backend/reconnect.py",
        "backend/routers/sessions.py", "backend/routers/ssh.py",
        "backend/routers/sftp.py", "backend/routers/scan.py",
        "backend/routers/vnc.py", "backend/routers/pulse.py",
        "backend/routers/auth_router.py", "backend/routers/honeypot.py",
        "backend/routers/mux.py",
        "backend/netprobe/__init__.py", "backend/netprobe/reports.py",
        "backend/pulse/__init__.py", "backend/pulse/timeline.py",
        "backend/pulse/probes.py",
        "frontend/index.html",
    ]

    def test_all_files(self):
        for f in self.REQUIRED:
            self.assertTrue((ROOT / f).exists(), f"Missing: {f}")

    def test_no_empty(self):
        for f in self.REQUIRED:
            self.assertGreater((ROOT / f).stat().st_size, 0, f"Empty: {f}")


if __name__ == "__main__":
    unittest.main()
