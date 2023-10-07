"""
TermLite — Pulse v2
Metrics engine with rotation, anomaly detection.
"""
import json
import statistics
from backend.store import AppendLog


class MetricsStore:
    def __init__(self):
        self._log = AppendLog("metrics", max_lines=100000)

    def record(self, host: str, metric: str, value: float, tags: dict | None = None):
        entry = {"host": host, "metric": metric, "value": value}
        if tags:
            entry["tags"] = tags
        self._log.append(entry)

    def query(self, host: str = "", metric: str = "",
              since: float = 0, until: float = 0, limit: int = 500) -> list[dict]:
        filters = {}
        if host: filters["host"] = host
        if metric: filters["metric"] = metric
        entries = self._log.read(limit * 3, reverse=False, **filters)
        if since:
            entries = [e for e in entries if e.get("ts", 0) >= since]
        if until:
            entries = [e for e in entries if e.get("ts", 0) <= until]
        return entries[-limit:]

    def hosts(self) -> list[str]:
        all_entries = self._log.read(10000, reverse=False)
        return sorted(set(e.get("host", "") for e in all_entries if e.get("host")))

    def summary(self, host: str, metric: str, since: float = 0) -> dict:
        points = self.query(host=host, metric=metric, since=since)
        if not points:
            return {"count": 0}
        values = [p["value"] for p in points]
        return {
            "count": len(values),
            "min": round(min(values), 2), "max": round(max(values), 2),
            "avg": round(statistics.mean(values), 2),
            "stdev": round(statistics.stdev(values), 2) if len(values) > 1 else 0,
            "latest": round(values[-1], 2),
        }

    def detect_anomalies(self, host: str, metric: str,
                          window: int = 50, threshold: float = 2.5) -> list[dict]:
        points = self.query(host=host, metric=metric, limit=window * 3)
        if len(points) < window:
            return []
        anomalies = []
        for i in range(window, len(points)):
            recent = [p["value"] for p in points[i - window:i]]
            mean = statistics.mean(recent)
            std = statistics.stdev(recent) if len(recent) > 1 else 0.001
            current = points[i]["value"]
            z = abs(current - mean) / max(std, 0.001)
            if z > threshold:
                anomalies.append({
                    "ts": points[i].get("ts"), "value": current,
                    "z_score": round(z, 2), "expected": round(mean, 2),
                })
        return anomalies


metrics = MetricsStore()
