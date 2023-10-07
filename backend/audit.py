"""
TermLite — Audit Log v2
Append-only security event log with rotation.
"""
from backend.store import AppendLog

audit = AppendLog("audit", max_lines=50000)


def log_event(action: str, detail: str = "", user: str = "", ip: str = ""):
    audit.append({"action": action, "detail": detail, "user": user, "ip": ip})


def recent(n: int = 50) -> list[dict]:
    return audit.read(n)


def search(action: str = "", limit: int = 50) -> list[dict]:
    return audit.read(limit, action=action)
