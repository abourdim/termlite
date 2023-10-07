"""
TermLite v2.0 — Test Suite Part 3: NetProbe
Scanner, profiles, OS fingerprint, diff, validation.
"""
import sys, os, asyncio, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import unittest


class TestValidation(unittest.TestCase):
    def test_valid_ip(self):
        from backend.netprobe import validate_target
        self.assertEqual(validate_target("8.8.8.8"), "8.8.8.8")

    def test_blocked_localhost(self):
        from backend.netprobe import validate_target
        with self.assertRaises(ValueError):
            validate_target("127.0.0.1")

    def test_blocked_linklocal(self):
        from backend.netprobe import validate_target
        with self.assertRaises(ValueError):
            validate_target("169.254.1.1")

    def test_empty(self):
        from backend.netprobe import validate_target
        with self.assertRaises(ValueError):
            validate_target("")

    def test_injection(self):
        from backend.netprobe import validate_target
        with self.assertRaises(ValueError):
            validate_target("8.8.8.8; rm -rf /")


class TestParsePorts(unittest.TestCase):
    def test_top20(self):
        from backend.netprobe import parse_ports, TOP_20
        self.assertEqual(parse_ports("top20"), TOP_20)

    def test_top100(self):
        from backend.netprobe import parse_ports, TOP_100
        self.assertEqual(parse_ports("top100"), TOP_100)

    def test_range(self):
        from backend.netprobe import parse_ports
        r = parse_ports("20-25")
        self.assertEqual(r, [20, 21, 22, 23, 24, 25])

    def test_list(self):
        from backend.netprobe import parse_ports
        self.assertEqual(parse_ports("22,80,443"), [22, 80, 443])

    def test_mixed(self):
        from backend.netprobe import parse_ports
        r = parse_ports("22,80-82,443")
        self.assertEqual(r, [22, 80, 81, 82, 443])

    def test_dedup(self):
        from backend.netprobe import parse_ports
        r = parse_ports("22,22,80,80")
        self.assertEqual(r, [22, 80])

    def test_out_of_range(self):
        from backend.netprobe import parse_ports
        r = parse_ports("0,22,99999")
        self.assertEqual(r, [22])  # Only valid port


class TestScanResult(unittest.TestCase):
    def test_to_dict(self):
        from backend.netprobe import ScanResult, PortResult
        sr = ScanResult(host="10.0.0.1", alive=True)
        sr.ports = [PortResult(22, True, "ssh", "OpenSSH_8.9", 1.5),
                     PortResult(80, True, "http", "", 2.0),
                     PortResult(443, False)]
        d = sr.to_dict()
        self.assertEqual(len(d["open_ports"]), 2)
        self.assertEqual(d["host"], "10.0.0.1")
        self.assertTrue(d["alive"])

    def test_scan_closed(self):
        loop = asyncio.new_event_loop()
        from backend.netprobe import tcp_scan_port
        r = loop.run_until_complete(tcp_scan_port("192.0.2.1", 1, timeout=0.5))
        self.assertFalse(r.open)
        loop.close()


class TestOSFingerprint(unittest.TestCase):
    def test_linux(self):
        from backend.netprobe import ScanResult, PortResult, guess_os
        sr = ScanResult(host="x")
        sr.ports = [PortResult(22, True, "ssh", "SSH-2.0-OpenSSH_8.9 Ubuntu")]
        g = guess_os(sr)
        self.assertIn("Linux", g)

    def test_windows(self):
        from backend.netprobe import ScanResult, PortResult, guess_os
        sr = ScanResult(host="x")
        sr.ports = [PortResult(3389, True, "rdp"), PortResult(445, True, "smb"), PortResult(135, True, "msrpc")]
        g = guess_os(sr)
        self.assertIn("Windows", g)

    def test_unknown(self):
        from backend.netprobe import ScanResult, guess_os
        sr = ScanResult(host="x")
        self.assertEqual(guess_os(sr), "unknown")


class TestDiff(unittest.TestCase):
    def test_diff_new_port(self):
        from backend.netprobe import diff_scans
        old = {"host": "h", "open_ports": [{"port": 22, "service": "ssh"}]}
        new = {"host": "h", "open_ports": [{"port": 22, "service": "ssh"}, {"port": 80, "service": "http"}]}
        d = diff_scans(old, new)
        self.assertEqual(len(d["new_ports"]), 1)
        self.assertEqual(d["new_ports"][0]["port"], 80)

    def test_diff_closed_port(self):
        from backend.netprobe import diff_scans
        old = {"host": "h", "open_ports": [{"port": 22}, {"port": 80}]}
        new = {"host": "h", "open_ports": [{"port": 22}]}
        d = diff_scans(old, new)
        self.assertEqual(len(d["closed_ports"]), 1)

    def test_diff_unchanged(self):
        from backend.netprobe import diff_scans
        old = {"host": "h", "open_ports": [{"port": 22}]}
        new = {"host": "h", "open_ports": [{"port": 22}]}
        d = diff_scans(old, new)
        self.assertEqual(len(d["new_ports"]), 0)
        self.assertEqual(len(d["closed_ports"]), 0)


class TestProfiles(unittest.TestCase):
    def test_all_profiles_exist(self):
        from backend.netprobe import PROFILES
        for name in ("quick", "standard", "ssh_audit", "web", "database"):
            self.assertIn(name, PROFILES)
            self.assertGreater(len(PROFILES[name]["ports"]), 0)


if __name__ == "__main__":
    unittest.main()
