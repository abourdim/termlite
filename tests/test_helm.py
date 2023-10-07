"""
TermLite v2.0 — Test Suite Part 6: Helm & Platform
"""
import sys, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import unittest

ROOT = Path(__file__).parent.parent


class TestHelm(unittest.TestCase):
    def test_exists(self):
        self.assertTrue((ROOT / "helm.sh").exists())

    def test_syntax(self):
        r = subprocess.run(["bash", "-n", str(ROOT / "helm.sh")], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr.decode())

    def test_version(self):
        r = subprocess.run(["bash", str(ROOT / "helm.sh"), "version"], capture_output=True, text=True)
        self.assertIn("TermLite", r.stdout)

    def test_help(self):
        r = subprocess.run(["bash", str(ROOT / "helm.sh"), "help"], capture_output=True, text=True)
        self.assertIn("launch", r.stdout.lower())

    def test_platform(self):
        r = subprocess.run(["bash", str(ROOT / "helm.sh"), "platform"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)

    def test_lib_syntax(self):
        lib = ROOT / "helm/lib"
        if lib.exists():
            for f in lib.glob("*.sh"):
                r = subprocess.run(["bash", "-n", str(f)], capture_output=True)
                self.assertEqual(r.returncode, 0, f"{f.name}: {r.stderr.decode()}")


class TestPlatform(unittest.TestCase):
    def test_import(self):
        from backend.platform import detect_platform, Platform
        p = detect_platform()
        self.assertIsInstance(p, Platform)

    def test_python_version(self):
        import sys
        self.assertGreaterEqual(sys.version_info[:2], (3, 10))


if __name__ == "__main__":
    unittest.main()
