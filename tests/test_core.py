"""
TermLite v2.0 — Test Suite Part 1: Core
Store, errors, tickets, auth.
"""
import sys, os, tempfile, time, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import unittest

ROOT = Path(__file__).parent.parent


def fresh_data():
    d = tempfile.mkdtemp()
    os.environ["TERMLITE_DATA"] = d
    return d


class TestJsonStore(unittest.TestCase):
    def setUp(self):
        fresh_data()
        from backend.store import JsonStore
        self.s = JsonStore("test_" + uuid.uuid4().hex[:8])

    def test_add_get(self):
        item = self.s.add({"name": "a"})
        self.assertEqual(item["id"], 1)
        self.assertEqual(self.s.get(1)["name"], "a")

    def test_list(self):
        self.s.add({"x": 1})
        self.s.add({"x": 2})
        self.assertEqual(len(self.s.all()), 2)

    def test_update(self):
        self.s.add({"name": "old"})
        self.s.update(1, {"name": "new"})
        self.assertEqual(self.s.get(1)["name"], "new")
        self.assertIn("updated_at", self.s.get(1))

    def test_delete(self):
        self.s.add({"x": 1})
        self.assertTrue(self.s.delete(1))
        self.assertIsNone(self.s.get(1))
        self.assertFalse(self.s.delete(999))

    def test_find(self):
        self.s.add({"color": "red", "size": 1})
        self.s.add({"color": "blue", "size": 2})
        self.s.add({"color": "red", "size": 3})
        self.assertEqual(len(self.s.find(color="red")), 2)

    def test_count_clear(self):
        for i in range(5):
            self.s.add({"i": i})
        self.assertEqual(self.s.count(), 5)
        self.s.clear()
        self.assertEqual(self.s.count(), 0)

    def test_persistence(self):
        from backend.store import JsonStore
        name = "persist_" + uuid.uuid4().hex[:8]
        s1 = JsonStore(name)
        s1.add({"val": 42})
        s2 = JsonStore(name)
        self.assertEqual(s2.get(1)["val"], 42)

    def test_sqlite_backend(self):
        """Store uses SQLite with WAL mode."""
        from backend.store import _db_path
        self.s.add({"x": 1})
        db = _db_path()
        self.assertTrue(db.exists(), "SQLite database should exist")

    def test_no_fcntl_import(self):
        """store.py must not import fcntl (breaks MSYS2/Windows)."""
        import importlib
        src = importlib.util.find_spec("backend.store")
        content = open(src.origin).read()
        self.assertNotIn("import fcntl", content)

    def test_wal_mode(self):
        """Database should be in WAL journal mode."""
        from backend.store import _get_conn
        self.s.add({"probe": True})
        conn = _get_conn()
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode, "wal")

    def test_concurrent_writes(self):
        """Multiple rapid writes should not corrupt data."""
        import threading
        errors = []
        def writer(n):
            try:
                from backend.store import JsonStore
                s = JsonStore(self.s._name)
                for i in range(20):
                    s.add({"thread": n, "i": i})
            except Exception as e:
                errors.append(e)
        threads = [threading.Thread(target=writer, args=(t,)) for t in range(4)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(len(errors), 0, f"Concurrent write errors: {errors}")
        self.assertGreaterEqual(self.s.count(), 80)

    def test_data_dir_switch(self):
        """Switching TERMLITE_DATA should use a separate DB."""
        import tempfile
        self.s.add({"before": True})
        count_before = self.s.count()
        old_dir = os.environ["TERMLITE_DATA"]
        os.environ["TERMLITE_DATA"] = tempfile.mkdtemp()
        from backend.store import JsonStore
        s2 = JsonStore(self.s._name)
        self.assertEqual(s2.count(), 0, "New data dir should have empty store")
        os.environ["TERMLITE_DATA"] = old_dir

    def test_id_autoincrement(self):
        """IDs should be monotonically increasing integers."""
        a = self.s.add({"x": 1})
        b = self.s.add({"x": 2})
        c = self.s.add({"x": 3})
        self.assertLess(a["id"], b["id"])
        self.assertLess(b["id"], c["id"])


class TestAppendLog(unittest.TestCase):
    def setUp(self):
        fresh_data()
        from backend.store import AppendLog
        self.log = AppendLog("test_" + uuid.uuid4().hex[:8])

    def test_append_read(self):
        self.log.append({"action": "login", "user": "bob"})
        self.log.append({"action": "logout", "user": "bob"})
        entries = self.log.read(10)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["action"], "logout")  # Reverse order

    def test_filter(self):
        self.log.append({"action": "login"})
        self.log.append({"action": "scan"})
        self.log.append({"action": "login"})
        entries = self.log.read(10, action="login")
        self.assertEqual(len(entries), 2)

    def test_rotation(self):
        from backend.store import AppendLog
        log = AppendLog("rot_" + uuid.uuid4().hex[:8], max_lines=100)
        for i in range(150):
            log.append({"i": i})
        # After rotation, should have ~50 lines
        entries = log.read(200, reverse=False)
        self.assertLessEqual(len(entries), 100)

    def test_ts_index_used(self):
        """AppendLog should have a ts index for fast range queries."""
        from backend.store import _get_conn, _sanitize_name
        log_name = "idx_" + uuid.uuid4().hex[:8]
        from backend.store import AppendLog
        log = AppendLog(log_name)
        log.append({"test": True})
        conn = _get_conn()
        indexes = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND sql LIKE '%ts%'"
        ).fetchall()
        idx_names = [r["name"] for r in indexes]
        self.assertTrue(any(_sanitize_name(log_name) in n for n in idx_names))

    def test_read_order(self):
        self.log.append({"seq": 1})
        self.log.append({"seq": 2})
        self.log.append({"seq": 3})
        desc = self.log.read(10, reverse=True)
        asc = self.log.read(10, reverse=False)
        self.assertEqual(desc[0]["seq"], 3)
        self.assertEqual(asc[0]["seq"], 1)

    def test_high_volume(self):
        from backend.store import AppendLog
        log = AppendLog("vol_" + uuid.uuid4().hex[:8], max_lines=50000)
        for i in range(500):
            log.append({"i": i, "data": "x" * 50})
        entries = log.read(500, reverse=False)
        self.assertEqual(len(entries), 500)


class TestErrors(unittest.TestCase):
    def test_error_hierarchy(self):
        from backend.errors import TermLiteError, AuthError, RateLimitError, NotFoundError
        self.assertEqual(AuthError().status_code, 401)
        self.assertEqual(RateLimitError().status_code, 429)
        self.assertEqual(NotFoundError().status_code, 404)
        self.assertIsInstance(AuthError(), TermLiteError)

    def test_error_detail(self):
        from backend.errors import ValidationError
        e = ValidationError("bad input")
        self.assertEqual(e.detail, "bad input")
        self.assertEqual(str(e), "bad input")


class TestTickets(unittest.TestCase):
    def test_create_consume(self):
        from backend.tickets import create_ticket, consume_ticket
        tid = create_ticket("host1", 22, "user", "pass123")
        t = consume_ticket(tid)
        self.assertIsNotNone(t)
        self.assertEqual(t.host, "host1")
        self.assertEqual(t.password, "pass123")

    def test_one_time_use(self):
        from backend.tickets import create_ticket, consume_ticket
        tid = create_ticket("h", 22, "u")
        self.assertIsNotNone(consume_ticket(tid))
        self.assertIsNone(consume_ticket(tid))  # Second use fails

    def test_expired(self):
        from backend.tickets import create_ticket, consume_ticket, _tickets, Ticket
        tid = create_ticket("h", 22, "u")
        _tickets[tid].created = time.time() - 60  # Expire it
        self.assertIsNone(consume_ticket(tid))

    def test_key_data(self):
        from backend.tickets import create_ticket, consume_ticket
        tid = create_ticket("h", 22, "u", key_data="-----BEGIN RSA KEY-----\nfake\n-----END RSA KEY-----")
        t = consume_ticket(tid)
        self.assertIn("RSA KEY", t.key_data)


class TestAuth(unittest.TestCase):
    def test_token_lifecycle(self):
        from backend.auth import create_token, validate_token, revoke_token
        token = create_token()
        self.assertTrue(validate_token(token))
        revoke_token(token)
        self.assertFalse(validate_token(token))

    def test_invalid_token(self):
        from backend.auth import validate_token
        self.assertFalse(validate_token("garbage"))
        self.assertFalse(validate_token(""))

    def test_rate_limiter(self):
        from backend.auth import RateLimiter
        rl = RateLimiter(max_requests=3, window=60)
        self.assertTrue(rl.check("ip1"))
        self.assertTrue(rl.check("ip1"))
        self.assertTrue(rl.check("ip1"))
        self.assertFalse(rl.check("ip1"))  # Over limit
        self.assertTrue(rl.check("ip2"))   # Different key OK
        self.assertEqual(rl.remaining("ip1"), 0)
        self.assertEqual(rl.remaining("ip2"), 2)


if __name__ == "__main__":
    unittest.main()
