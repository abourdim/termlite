"""
TermLite — Timeline Query Engine
Filter, zoom, time range, multi-host overlay, export.
Built on top of pulse/timeline.py.
"""
import time
import json
import logging
from dataclasses import dataclass, field
from backend.pulse.timeline import timeline
from backend.store import JsonStore

logger = logging.getLogger("termlite.pulse.timeline_query")
_bookmarks = JsonStore("timeline_bookmarks")


@dataclass
class TimelineQuery:
    start_ts: float = 0.0
    end_ts: float = 0.0
    hosts: list[str] = field(default_factory=list)
    event_types: list[str] = field(default_factory=list)
    severity: list[str] = field(default_factory=list)
    search: str = ""
    limit: int = 500
    offset: int = 0


def query_timeline(q: TimelineQuery) -> dict:
    """Query the forensic timeline with filters."""
    events = timeline.recent(max(q.limit * 2, 1000))

    # Apply filters
    filtered = []
    for ev in events:
        if q.start_ts and ev.get("ts", 0) < q.start_ts:
            continue
        if q.end_ts and ev.get("ts", 0) > q.end_ts:
            continue
        if q.hosts and ev.get("host", "") not in q.hosts:
            continue
        if q.event_types and ev.get("event", "") not in q.event_types:
            continue
        if q.severity and ev.get("severity", "info") not in q.severity:
            continue
        if q.search:
            searchable = json.dumps(ev).lower()
            if q.search.lower() not in searchable:
                continue
        filtered.append(ev)

    # Sort by timestamp
    filtered.sort(key=lambda e: e.get("ts", 0))

    total = len(filtered)
    paged = filtered[q.offset:q.offset + q.limit]

    return {
        "total": total,
        "offset": q.offset,
        "limit": q.limit,
        "events": paged,
        "time_range": {
            "start": filtered[0].get("ts", 0) if filtered else 0,
            "end": filtered[-1].get("ts", 0) if filtered else 0,
        }
    }


def get_event_types() -> list[str]:
    """Get all distinct event types in the timeline."""
    events = timeline.recent(5000)
    types = set()
    for ev in events:
        if "event" in ev:
            types.add(ev["event"])
    return sorted(types)


def get_hosts_in_timeline() -> list[str]:
    """Get all distinct hosts in the timeline."""
    events = timeline.recent(5000)
    hosts = set()
    for ev in events:
        if "host" in ev and ev["host"]:
            hosts.add(ev["host"])
    return sorted(hosts)


def get_severity_counts(start_ts: float = 0, end_ts: float = 0) -> dict:
    """Count events by severity within a time range."""
    events = timeline.recent(5000)
    counts = {"info": 0, "warning": 0, "critical": 0, "error": 0}
    for ev in events:
        ts = ev.get("ts", 0)
        if start_ts and ts < start_ts:
            continue
        if end_ts and ts > end_ts:
            continue
        sev = ev.get("severity", "info")
        counts[sev] = counts.get(sev, 0) + 1
    return counts


def multi_host_overlay(hosts: list[str], metric: str = "", limit: int = 200) -> dict:
    """Get timeline events for multiple hosts overlaid."""
    result = {}
    events = timeline.recent(limit * len(hosts))

    for host in hosts:
        host_events = [e for e in events if e.get("host") == host]
        if metric:
            host_events = [e for e in host_events if metric in e.get("event", "")]
        result[host] = host_events[:limit]

    return {"hosts": hosts, "metric": metric, "data": result}


def export_timeline(q: TimelineQuery, format: str = "json") -> str:
    """Export timeline events in various formats."""
    data = query_timeline(q)
    events = data["events"]

    if format == "json":
        return json.dumps(events, indent=2, default=str)
    elif format == "csv":
        if not events:
            return "ts,event,host,severity,detail\n"
        lines = ["ts,event,host,severity,detail"]
        for ev in events:
            ts = ev.get("ts", "")
            event = ev.get("event", "").replace(",", ";")
            host = ev.get("host", "")
            severity = ev.get("severity", "info")
            detail = ev.get("detail", "").replace(",", ";").replace("\n", " ")
            lines.append(f"{ts},{event},{host},{severity},{detail}")
        return "\n".join(lines)
    elif format == "markdown":
        lines = ["# TermLite Forensic Timeline Export", "",
                 f"**Events:** {data['total']} | **Time Range:** {data['time_range']}", "",
                 "| Timestamp | Event | Host | Severity | Detail |",
                 "|---|---|---|---|---|"]
        for ev in events[:200]:
            ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ev.get("ts", 0)))
            lines.append(f"| {ts} | {ev.get('event', '')} | {ev.get('host', '')} | {ev.get('severity', 'info')} | {ev.get('detail', '')[:60]} |")
        return "\n".join(lines)
    else:
        return json.dumps(events, default=str)


def add_bookmark(name: str, ts: float, description: str = "") -> dict:
    """Add a timeline bookmark / incident marker."""
    bookmark = {"name": name, "ts": ts, "description": description, "created": time.time()}
    _bookmarks.add(bookmark)
    return bookmark


def get_bookmarks() -> list[dict]:
    return _bookmarks.all()


def delete_bookmark(bookmark_id: str) -> bool:
    return _bookmarks.delete(bookmark_id)
