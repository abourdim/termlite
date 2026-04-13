"""
TermLite v2.0 — Test Suite Part 5: Integration
Routes, frontend, docs, HTTP tests, completeness.
"""
import sys, os, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import unittest

ROOT = Path(__file__).parent.parent


def fresh():
    os.environ["TERMLITE_DATA"] = tempfile.mkdtemp()


class TestAllRoutes(unittest.TestCase):
    def test_route_count(self):
        from backend.main import app
        paths = [r.path for r in app.routes]
        self.assertGreater(len(paths), 80)

    def test_critical_routes(self):
        from backend.main import app
        paths = [r.path for r in app.routes]
        expected = [
            "/", "/health",
            "/api/sessions/", "/api/sessions/{sid}",
            "/api/connect/ssh", "/ws/ssh",
            "/api/connect/vnc", "/ws/vnc",
            "/api/sftp/ls", "/api/sftp/download", "/api/sftp/upload",
            "/api/sftp/mkdir", "/api/sftp/delete", "/api/sftp/rename",
            "/api/scan/host", "/api/scan/profile", "/api/scan/profiles",
            "/api/scan/discover", "/api/scan/tls",
            "/api/scan/history", "/api/scan/diff/{scan_id_old}/{scan_id_new}",
            "/api/auth/status", "/api/auth/init", "/api/auth/unlock",
            "/api/auth/lock", "/api/auth/credentials",
            "/api/auth/credentials/{key}", "/api/auth/change-password",
            "/api/auth/audit",
            "/api/pulse/metrics", "/api/pulse/metrics/query",
            "/api/pulse/metrics/hosts",
            "/api/pulse/metrics/summary/{host}/{metric}",
            "/api/pulse/metrics/anomalies",
            "/api/pulse/timeline", "/api/pulse/timeline/query",
            "/api/pulse/timeline/recent",
            "/api/pulse/timeline/correlate/{ts}",
            "/api/pulse/timeline/host/{host}",
            "/api/pulse/timeline/export",
            "/api/share/create", "/api/share/list",
            "/api/honeypot/start", "/api/honeypot/stop",
            "/api/honeypot/stats", "/api/honeypot/logs",
            "/api/reconnect/ssh",
            "/ws/mux",
            "/api/scan/report/{scan_id}",
        ]
        for ep in expected:
            self.assertIn(ep, paths, f"Missing: {ep}")


class TestHTTPEndpoints(unittest.TestCase):
    """Test actual HTTP responses using httpx."""

    @classmethod
    def setUpClass(cls):
        fresh()
        from httpx import AsyncClient, ASGITransport
        from backend.main import app
        import asyncio
        cls.app = app
        cls.loop = asyncio.new_event_loop()

    def _get(self, path):
        from httpx import AsyncClient, ASGITransport
        async def _do():
            transport = ASGITransport(app=self.app)
            async with AsyncClient(transport=transport, base_url="http://test") as c:
                return await c.get(path)
        return self.loop.run_until_complete(_do())

    def _post(self, path, json=None):
        from httpx import AsyncClient, ASGITransport
        async def _do():
            transport = ASGITransport(app=self.app)
            async with AsyncClient(transport=transport, base_url="http://test") as c:
                return await c.post(path, json=json)
        return self.loop.run_until_complete(_do())

    def test_health(self):
        r = self._get("/health")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["version"], "1.1")

    def test_sessions_empty(self):
        r = self._get("/api/sessions/")
        self.assertEqual(r.status_code, 200)
        self.assertIsInstance(r.json(), list)

    def test_session_crud(self):
        r = self._post("/api/sessions/", json={"name": "test", "host": "10.0.0.1", "port": 22, "username": "root"})
        self.assertEqual(r.status_code, 201)
        sid = r.json()["id"]
        r2 = self._get(f"/api/sessions/{sid}")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["name"], "test")

    def test_session_not_found(self):
        r = self._get("/api/sessions/9999")
        self.assertEqual(r.status_code, 404)

    def test_vault_status(self):
        r = self._get("/api/auth/status")
        self.assertEqual(r.status_code, 200)
        self.assertIn("initialized", r.json())

    def test_scan_profiles(self):
        r = self._get("/api/scan/profiles")
        self.assertEqual(r.status_code, 200)
        profiles = r.json()
        self.assertIn("quick", profiles)
        self.assertIn("standard", profiles)

    def test_scan_history_empty(self):
        r = self._get("/api/scan/history")
        self.assertEqual(r.status_code, 200)

    def test_pulse_hosts_empty(self):
        r = self._get("/api/pulse/metrics/hosts")
        self.assertEqual(r.status_code, 200)

    def test_timeline_recent(self):
        r = self._get("/api/pulse/timeline/recent")
        self.assertEqual(r.status_code, 200)

    def test_connect_ssh_ticket(self):
        r = self._post("/api/connect/ssh", json={"host": "10.0.0.1", "port": 22, "username": "user", "password": "pw"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("ticket", r.json())

    def test_connect_vnc_ticket(self):
        r = self._post("/api/connect/vnc", json={"host": "10.0.0.1", "port": 5900})
        self.assertEqual(r.status_code, 200)
        self.assertIn("ticket", r.json())


class TestFrontend(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "frontend/index.html").read_text()

    def test_all_tabs(self):
        for tab in ["Terminal", "Files", "Scanner", "VNC", "Pulse", "Timeline"]:
            self.assertIn(tab, self.html)

    def test_xterm(self):
        self.assertIn("xterm", self.html)

    def test_ticket_auth(self):
        # Verify WebSocket connections use tickets, not raw passwords in URLs
        self.assertIn("ticket", self.html)
        self.assertIn("/api/connect/ssh", self.html)
        self.assertIn("/api/connect/vnc", self.html)
        # SSH WebSocket should use ticket param, not password param
        self.assertIn("ws/ssh?ticket=", self.html)
        self.assertIn("ws/vnc?ticket=", self.html)

    def test_multi_tab_terminals(self):
        self.assertIn("term-tab", self.html)
        self.assertIn("newTermTab", self.html)

    def test_keyboard_shortcuts(self):
        self.assertIn("ctrlKey", self.html)

    def test_breadcrumb_fix(self):
        self.assertIn("buildBC", self.html)

    def test_key_auth_option(self):
        self.assertIn("keydata", self.html)
        self.assertIn("SSH key", self.html)

    def test_scan_history(self):
        self.assertIn("showHistory", self.html)

    def test_responsive(self):
        self.assertIn("@media", self.html)

    def test_version(self):
        self.assertIn("v6.2", self.html)

    def test_loading_state(self):
        self.assertIn("Scanning", self.html)
        self.assertIn("Loading", self.html)
        self.assertIn("Ready", self.html)


class TestProjectCompleteness(unittest.TestCase):
    REQUIRED = [
        "helm.sh", "requirements.txt", "README.md",
        "Dockerfile", "docker-compose.yml", ".dockerignore",
        "backend/main.py", "backend/store.py", "backend/errors.py",
        "backend/vault.py", "backend/auth.py", "backend/audit.py",
        "backend/tickets.py", "backend/sharing.py", "backend/honeypot.py",
        "backend/reconnect.py", "backend/copilot.py", "backend/annotations.py",
        "backend/workflows.py", "backend/themes.py", "backend/recordings.py",
        "backend/rotation.py", "backend/crypto_transfer.py", "backend/dhcp.py",
        "backend/routers/sessions.py", "backend/routers/ssh.py",
        "backend/routers/sftp.py", "backend/routers/scan.py",
        "backend/routers/vnc.py", "backend/routers/pulse.py",
        "backend/routers/auth_router.py", "backend/routers/honeypot.py",
        "backend/routers/mux.py", "backend/routers/features.py",
        "backend/netprobe/__init__.py", "backend/netprobe/reports.py",
        "backend/netprobe/topology.py",
        "backend/pulse/__init__.py", "backend/pulse/timeline.py",
        "backend/pulse/probes.py",
        "backend/platform/__init__.py",
        "frontend/index.html",
    ]

    def test_all_files(self):
        for f in self.REQUIRED:
            self.assertTrue((ROOT / f).exists(), f"Missing: {f}")

    def test_no_empty(self):
        for f in self.REQUIRED:
            self.assertGreater((ROOT / f).stat().st_size, 0, f"Empty: {f}")

    def test_docker(self):
        df = (ROOT / "Dockerfile").read_text()
        self.assertIn("HEALTHCHECK", df)
        dc = (ROOT / "docker-compose.yml").read_text()
        self.assertIn("termlite-data", dc)

    def test_readme_sections(self):
        readme = (ROOT / "README.md").read_text()
        for s in ["Quick Start", "Features", "API", "Docker", "Architecture"]:
            self.assertIn(s, readme)


class TestIntegrationWorkflows(unittest.TestCase):
    def test_full_store_cycle(self):
        fresh()
        from backend.store import JsonStore
        s = JsonStore("integ")
        item = s.add({"host": "10.0.0.1", "name": "prod"})
        s.update(item["id"], {"name": "production"})
        self.assertEqual(s.get(item["id"])["name"], "production")
        s.delete(item["id"])
        self.assertIsNone(s.get(item["id"]))

    def test_vault_full_cycle(self):
        fresh()
        from backend.vault import Vault
        v = Vault()
        v.initialize("master")
        v.store("ssh_prod", "p@ss1")
        v.store("ssh_dev", "p@ss2")
        self.assertEqual(v.retrieve("ssh_prod"), "p@ss1")
        self.assertEqual(len(v.list_keys()), 2)
        v.lock()
        v.unlock("master")
        self.assertEqual(v.retrieve("ssh_dev"), "p@ss2")
        v.remove("ssh_prod")
        self.assertEqual(len(v.list_keys()), 1)

    def test_metrics_timeline_correlation(self):
        fresh()
        from backend.pulse import MetricsStore
        from backend.pulse.timeline import Timeline
        m = MetricsStore()
        t = Timeline()
        m.record("srv1", "cpu", 95.0)
        t.add("alert.cpu", host="srv1", detail="CPU 95%", severity="warning")
        metrics = m.query(host="srv1")
        events = t.query(host="srv1")
        self.assertEqual(len(metrics), 1)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["severity"], "warning")

    def test_ticket_flow(self):
        from backend.tickets import create_ticket, consume_ticket
        tid = create_ticket("host", 22, "user", "pass")
        ticket = consume_ticket(tid)
        self.assertIsNotNone(ticket)
        self.assertEqual(ticket.host, "host")
        # Ticket consumed — can't reuse
        self.assertIsNone(consume_ticket(tid))

    def test_auth_rate_limit_flow(self):
        from backend.auth import RateLimiter
        rl = RateLimiter(max_requests=5, window=60)
        for _ in range(5):
            self.assertTrue(rl.check("attacker"))
        self.assertFalse(rl.check("attacker"))
        self.assertTrue(rl.check("legit_user"))


if __name__ == "__main__":
    unittest.main()
