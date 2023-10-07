"""
TermLite v2.0 — Test Suite Part 2: Security
Vault, audit.
"""
import sys, os, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import unittest


def fresh():
    os.environ["TERMLITE_DATA"] = tempfile.mkdtemp()


class TestVault(unittest.TestCase):
    def setUp(self):
        fresh()
        from backend.vault import Vault
        self.v = Vault()

    def test_init_unlock(self):
        self.v.initialize("master")
        self.assertTrue(self.v.is_initialized)
        self.assertTrue(self.v.is_unlocked)

    def test_lock_unlock(self):
        self.v.initialize("master")
        self.v.lock()
        self.assertFalse(self.v.is_unlocked)
        self.assertTrue(self.v.unlock("master"))
        self.assertTrue(self.v.is_unlocked)

    def test_wrong_password(self):
        self.v.initialize("right")
        self.v.lock()
        self.assertFalse(self.v.unlock("wrong"))

    def test_store_retrieve(self):
        self.v.initialize("pw")
        self.v.store("ssh_prod", "s3cret!")
        self.assertEqual(self.v.retrieve("ssh_prod"), "s3cret!")

    def test_retrieve_missing(self):
        self.v.initialize("pw")
        self.assertIsNone(self.v.retrieve("nope"))

    def test_remove(self):
        self.v.initialize("pw")
        self.v.store("k", "v")
        self.assertTrue(self.v.remove("k"))
        self.assertIsNone(self.v.retrieve("k"))
        self.assertFalse(self.v.remove("k"))

    def test_list_keys(self):
        self.v.initialize("pw")
        self.v.store("a", "1")
        self.v.store("b", "2")
        self.assertIn("a", self.v.list_keys())
        self.assertIn("b", self.v.list_keys())

    def test_change_password(self):
        self.v.initialize("old")
        self.v.store("k", "val")
        self.assertTrue(self.v.change_password("old", "new"))
        self.v.lock()
        self.assertFalse(self.v.unlock("old"))
        self.assertTrue(self.v.unlock("new"))
        self.assertEqual(self.v.retrieve("k"), "val")

    def test_persistence(self):
        from backend.vault import Vault
        self.v.initialize("pw")
        self.v.store("k", "secret")
        v2 = Vault()
        self.assertTrue(v2.unlock("pw"))
        self.assertEqual(v2.retrieve("k"), "secret")

    def test_locked_operations_fail(self):
        self.v.initialize("pw")
        self.v.lock()
        with self.assertRaises(RuntimeError):
            self.v.store("k", "v")
        with self.assertRaises(RuntimeError):
            self.v.retrieve("k")


class TestAudit(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_log_and_read(self):
        from backend.store import AppendLog
        log = AppendLog("audit_test1")
        log.append({"action": "login", "user": "bob", "ip": "1.2.3.4"})
        log.append({"action": "scan", "user": "bob"})
        entries = log.read(10)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["action"], "scan")

    def test_search(self):
        from backend.store import AppendLog
        log = AppendLog("audit_test2")
        log.append({"action": "login"})
        log.append({"action": "scan"})
        log.append({"action": "login"})
        results = log.read(10, action="login")
        self.assertEqual(len(results), 2)


if __name__ == "__main__":
    unittest.main()
