"""
TermLite — Timeline v2
Forensic event log with cross-host correlation.
"""
import json
import uuid
from backend.store import AppendLog


class Timeline:
    def __init__(self):
        self._log = AppendLog("timeline", max_lines=50000)

    def add(self, event_type: str, host: str = "", detail: str = "",
            severity: str = "info", tags: dict | None = None) -> dict:
        entry = {
            "id": uuid.uuid4().hex[:12], "type": event_type,
            "host": host, "detail": detail, "severity": severity,
        }
        if tags:
            entry["tags"] = tags
        self._log.append(entry)
        return entry

    def query(self, host: str = "", event_type: str = "",
              severity: str = "", since: float = 0, until: float = 0,
              limit: int = 200) -> list[dict]:
        filters = {}
        if host: filters["host"] = host
        if event_type: filters["type"] = event_type
        if severity: filters["severity"] = severity
        entries = self._log.read(limit * 2, reverse=False, **filters)
        if since:
            entries = [e for e in entries if e.get("ts", 0) >= since]
        if until:
            entries = [e for e in entries if e.get("ts", 0) <= until]
        return entries[-limit:]

    def recent(self, n: int = 50) -> list[dict]:
        return self._log.read(n, reverse=True)

    def correlate(self, ts: float, window: float = 60) -> list[dict]:
        return self.query(since=ts - window, until=ts + window, limit=100)

    def host_summary(self, host: str) -> dict:
        events = self.query(host=host, limit=1000)
        by_type, by_sev = {}, {"info": 0, "warning": 0, "error": 0, "critical": 0}
        for e in events:
            by_type[e.get("type", "?")] = by_type.get(e.get("type", "?"), 0) + 1
            by_sev[e.get("severity", "info")] = by_sev.get(e.get("severity", "info"), 0) + 1
        return {"host": host, "total": len(events), "by_type": by_type, "by_severity": by_sev}

    def export_json(self, host: str = "", since: float = 0) -> str:
        return json.dumps(self.query(host=host, since=since, limit=10000), indent=2, default=str)


timeline = Timeline()
