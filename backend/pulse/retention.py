"""
TermLite — Data Retention Policies
Raw data: 7 days (configurable). Aggregated: 90 days. Purge old data.
Now operates on SQLite tables instead of JSON files.
"""
import time
import os
import logging
import json
import sqlite3
from dataclasses import dataclass
from backend.store import JsonStore, _get_conn, _sanitize_name, _db_path

logger = logging.getLogger("termlite.pulse.retention")
_retention_config = JsonStore("retention_config")


@dataclass
class RetentionPolicy:
    name: str
    raw_days: int = 7
    aggregated_days: int = 90
    max_entries: int = 100000
    enabled: bool = True


DEFAULT_POLICIES = {
    "metrics": RetentionPolicy("metrics", raw_days=7, aggregated_days=90),
    "timeline": RetentionPolicy("timeline", raw_days=30, aggregated_days=180),
    "audit": RetentionPolicy("audit", raw_days=90, aggregated_days=365),
    "scans": RetentionPolicy("scans", raw_days=30, aggregated_days=90),
    "chaos": RetentionPolicy("chaos", raw_days=14, aggregated_days=60),
    "rotations": RetentionPolicy("rotations", raw_days=30, aggregated_days=180),
}


def get_policies() -> dict[str, dict]:
    """Get all retention policies."""
    policies = {}
    custom = {c.get("name", ""): c for c in _retention_config.all() if "name" in c}

    for name, default in DEFAULT_POLICIES.items():
        if name in custom:
            policies[name] = custom[name]
        else:
            policies[name] = {
                "name": default.name,
                "raw_days": default.raw_days,
                "aggregated_days": default.aggregated_days,
                "max_entries": default.max_entries,
                "enabled": default.enabled,
            }
    return policies


def set_policy(name: str, raw_days: int = None, aggregated_days: int = None,
               max_entries: int = None, enabled: bool = None) -> dict:
    """Update a retention policy."""
    policies = get_policies()
    policy = policies.get(name, {"name": name, "raw_days": 7, "aggregated_days": 90,
                                  "max_entries": 100000, "enabled": True})

    if raw_days is not None:
        policy["raw_days"] = max(1, raw_days)
    if aggregated_days is not None:
        policy["aggregated_days"] = max(1, aggregated_days)
    if max_entries is not None:
        policy["max_entries"] = max(100, max_entries)
    if enabled is not None:
        policy["enabled"] = enabled

    existing = _retention_config.find(name=name)
    if existing:
        _retention_config.update(existing[0]["id"], policy)
    else:
        _retention_config.add(policy)

    return policy


def enforce_retention(dry_run: bool = False) -> dict:
    """Enforce retention policies by purging old rows from SQLite log tables."""
    policies = get_policies()
    results = {"purged": {}, "errors": [], "dry_run": dry_run}
    now = time.time()

    conn = _get_conn()

    for name, policy in policies.items():
        if not policy.get("enabled", True):
            continue

        cutoff_ts = now - policy["raw_days"] * 86400
        max_entries = policy["max_entries"]

        # Target the log table for this policy name
        table = f"log_{_sanitize_name(name)}"
        purged = 0

        try:
            # Check if table exists
            exists = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,)
            ).fetchone()

            if not exists:
                results["purged"][name] = 0
                continue

            if dry_run:
                # Count rows that would be deleted
                row = conn.execute(
                    f"SELECT COUNT(*) FROM [{table}] WHERE ts < ?", (cutoff_ts,)
                ).fetchone()
                purged = row[0] if row else 0

                # Also count excess beyond max_entries
                total = conn.execute(f"SELECT COUNT(*) FROM [{table}]").fetchone()[0]
                if total > max_entries:
                    purged += total - max_entries
            else:
                # Delete old entries
                cursor = conn.execute(
                    f"DELETE FROM [{table}] WHERE ts < ?", (cutoff_ts,)
                )
                purged += cursor.rowcount

                # Enforce max entries
                total = conn.execute(f"SELECT COUNT(*) FROM [{table}]").fetchone()[0]
                if total > max_entries:
                    excess = total - max_entries
                    cursor = conn.execute(
                        f"DELETE FROM [{table}] WHERE id IN "
                        f"(SELECT id FROM [{table}] ORDER BY id LIMIT ?)",
                        (excess,)
                    )
                    purged += cursor.rowcount

                conn.commit()

        except Exception as e:
            results["errors"].append(f"{name}: {e}")

        results["purged"][name] = purged

    return results


def storage_stats() -> dict:
    """Get storage usage statistics."""
    stats = {"total_bytes": 0, "file_count": 0, "stores": {}}

    db = _db_path()
    if not db.exists():
        return stats

    db_size = db.stat().st_size
    stats["total_bytes"] = db_size
    stats["file_count"] = 1
    stats["stores"]["termlite.db"] = {"bytes": db_size, "kb": round(db_size / 1024, 1)}

    # Also count WAL and SHM files
    for suffix in ["-wal", "-shm"]:
        wal = db.parent / f"{db.name}{suffix}"
        if wal.exists():
            size = wal.stat().st_size
            stats["stores"][wal.name] = {"bytes": size, "kb": round(size / 1024, 1)}
            stats["total_bytes"] += size
            stats["file_count"] += 1

    # Table-level stats
    try:
        conn = _get_conn()
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        for t in tables:
            tname = t["name"]
            count = conn.execute(f"SELECT COUNT(*) FROM [{tname}]").fetchone()[0]
            stats["stores"][tname] = {"rows": count}
    except Exception:
        pass

    stats["total_kb"] = round(stats["total_bytes"] / 1024, 1)
    stats["total_mb"] = round(stats["total_bytes"] / 1048576, 2)

    return stats


def aggregate_metrics(metric_name: str, values: list[dict], window_minutes: int = 60) -> list[dict]:
    """Aggregate raw metrics into windowed summaries."""
    if not values:
        return []

    window_sec = window_minutes * 60
    aggregated = []
    current_window = []
    window_start = 0

    for v in sorted(values, key=lambda x: x.get("ts", 0)):
        ts = v.get("ts", 0)
        val = v.get("value", 0)

        if not window_start:
            window_start = ts

        if ts - window_start > window_sec and current_window:
            agg = _summarize_window(metric_name, current_window, window_start, ts)
            aggregated.append(agg)
            current_window = []
            window_start = ts

        current_window.append(val)

    if current_window:
        agg = _summarize_window(metric_name, current_window, window_start, time.time())
        aggregated.append(agg)

    return aggregated


def _summarize_window(name: str, values: list[float], start: float, end: float) -> dict:
    n = len(values)
    return {
        "metric": name,
        "start": start,
        "end": end,
        "count": n,
        "min": round(min(values), 3),
        "max": round(max(values), 3),
        "avg": round(sum(values) / n, 3),
        "sum": round(sum(values), 3),
    }
