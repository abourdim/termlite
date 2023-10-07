"""
TermLite v2.0 — Test Suite Part 4: Pulse
Metrics, timeline, anomaly detection.
"""
import sys, os, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import unittest


def fresh():
    os.environ["TERMLITE_DATA"] = tempfile.mkdtemp()


class TestMetrics(unittest.TestCase):
    def setUp(self):
        fresh()
        from backend.pulse import MetricsStore
        self.m = MetricsStore()

    def test_record_query(self):
        self.m.record("h1", "cpu", 45.0)
        self.m.record("h1", "cpu", 55.0)
        r = self.m.query(host="h1", metric="cpu")
        self.assertEqual(len(r), 2)

    def test_hosts(self):
        self.m.record("a", "x", 1)
        self.m.record("b", "x", 2)
        h = self.m.hosts()
        self.assertIn("a", h)
        self.assertIn("b", h)

    def test_summary(self):
        for v in [10, 20, 30, 40, 50]:
            self.m.record("h", "mem", v)
        s = self.m.summary("h", "mem")
        self.assertEqual(s["count"], 5)
        self.assertEqual(s["min"], 10)
        self.assertEqual(s["max"], 50)
        self.assertEqual(s["avg"], 30)

    def test_summary_empty(self):
        s = self.m.summary("nobody", "nothing")
        self.assertEqual(s["count"], 0)

    def test_anomaly_detection(self):
        for i in range(60):
            self.m.record("h", "lat", 10.0 + (i % 3) * 0.1)
        self.m.record("h", "lat", 100.0)
        anomalies = self.m.detect_anomalies("h", "lat", window=50, threshold=2.0)
        self.assertGreater(len(anomalies), 0)

    def test_anomaly_insufficient_data(self):
        for i in range(5):
            self.m.record("h", "x", float(i))
        a = self.m.detect_anomalies("h", "x", window=50)
        self.assertEqual(len(a), 0)

    def test_tags(self):
        self.m.record("h", "cpu", 50.0, tags={"core": 0})
        r = self.m.query(host="h")
        self.assertEqual(r[0]["tags"]["core"], 0)


class TestTimeline(unittest.TestCase):
    def setUp(self):
        fresh()
        from backend.pulse.timeline import Timeline
        self.tl = Timeline()

    def test_add_query(self):
        self.tl.add("conn.open", host="h1", detail="SSH")
        self.tl.add("conn.close", host="h1", detail="done")
        r = self.tl.query(host="h1")
        self.assertEqual(len(r), 2)

    def test_filter_type(self):
        self.tl.add("scan.start")
        self.tl.add("conn.open")
        r = self.tl.query(event_type="scan")
        self.assertEqual(len(r), 1)

    def test_severity_filter(self):
        self.tl.add("err", severity="error")
        self.tl.add("ok", severity="info")
        r = self.tl.query(severity="error")
        self.assertEqual(len(r), 1)

    def test_recent(self):
        self.tl.add("a")
        self.tl.add("b")
        r = self.tl.recent(10)
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0]["type"], "b")  # Most recent first

    def test_correlate(self):
        now = time.time()
        self.tl.add("x", host="h1")
        self.tl.add("y", host="h2")
        r = self.tl.correlate(now, window=10)
        self.assertEqual(len(r), 2)

    def test_host_summary(self):
        self.tl.add("a", host="x", severity="info")
        self.tl.add("b", host="x", severity="error")
        s = self.tl.host_summary("x")
        self.assertEqual(s["total"], 2)
        self.assertEqual(s["by_severity"]["error"], 1)

    def test_export(self):
        import json
        self.tl.add("test", host="h")
        data = json.loads(self.tl.export_json(host="h"))
        self.assertEqual(len(data), 1)


if __name__ == "__main__":
    unittest.main()
