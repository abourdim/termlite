"""
TermLite — SQLite Store
Drop-in replacement for JSON file store. WAL mode, cross-platform,
thread-safe. No fcntl.

API identical to old JSON store:
  JsonStore: all(), get(id), find(**kw), add(item), update(id, fields), delete(id), count(), clear()
  AppendLog: append(entry), read(n, reverse, **filters)
"""
import json
import sqlite3
import time
import os
import threading
from pathlib import Path

_MAX_ENTRIES = 10000
_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_conn_path: str = ""
_ensured: set[str] = set()


def _data_dir() -> Path:
    return Path(os.environ.get("TERMLITE_DATA", Path.home() / ".local/share/termlite"))


def _db_path() -> Path:
    d = _data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "termlite.db"


def _get_conn() -> sqlite3.Connection:
    """Single shared connection with WAL mode, protected by _lock."""
    global _conn, _conn_path
    current_path = str(_db_path())
    if _conn is not None and _conn_path == current_path:
        return _conn
    if _conn is not None:
        try:
            _conn.close()
        except Exception:
            pass
    _conn = sqlite3.connect(current_path, timeout=30,
                            check_same_thread=False)
    _conn.execute("PRAGMA journal_mode=WAL")
    _conn.execute("PRAGMA synchronous=NORMAL")
    _conn.execute("PRAGMA busy_timeout=10000")
    _conn.row_factory = sqlite3.Row
    _conn_path = current_path
    _ensured.clear()  # Tables don't exist in new DB
    return _conn


def _ensure(table: str, ddl: str):
    """Ensure a table exists. Cached per-connection path."""
    # Re-check connection path in case TERMLITE_DATA changed
    current_path = str(_db_path())
    if current_path != _conn_path:
        _get_conn()  # This clears _ensured
    if table in _ensured:
        return
    conn = _get_conn()
    conn.execute(ddl)
    conn.commit()
    _ensured.add(table)


def _sanitize_name(name: str) -> str:
    return "".join(c for c in name if c.isalnum() or c == "_")


class JsonStore:
    """Key-value store backed by SQLite. Each store name = one table."""

    def __init__(self, name: str):
        self._name = name
        self._table = f"store_{_sanitize_name(name)}"

    def _ensure_table(self):
        _ensure(self._table, f"""
            CREATE TABLE IF NOT EXISTS [{self._table}] (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data TEXT NOT NULL DEFAULT '{{}}',
                created_at REAL,
                updated_at REAL
            )
        """)

    def all(self) -> list[dict]:
        with _lock:
            self._ensure_table()
            conn = _get_conn()
            rows = conn.execute(
                f"SELECT id, data, created_at, updated_at FROM [{self._table}] ORDER BY id"
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get(self, id: int) -> dict | None:
        with _lock:
            self._ensure_table()
            conn = _get_conn()
            row = conn.execute(
                f"SELECT id, data, created_at, updated_at FROM [{self._table}] WHERE id = ?",
                (id,)
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def find(self, **kwargs) -> list[dict]:
        results = []
        for item in self.all():
            if all(item.get(k) == v for k, v in kwargs.items()):
                results.append(item)
        return results

    def add(self, item: dict) -> dict:
        now = time.time()
        item["created_at"] = now

        with _lock:
            self._ensure_table()
            conn = _get_conn()
            count = conn.execute(f"SELECT COUNT(*) FROM [{self._table}]").fetchone()[0]
            if count >= _MAX_ENTRIES:
                excess = count - _MAX_ENTRIES + 1
                conn.execute(
                    f"DELETE FROM [{self._table}] WHERE id IN "
                    f"(SELECT id FROM [{self._table}] ORDER BY id LIMIT ?)",
                    (excess,)
                )

            data_json = json.dumps(item, default=str)
            cursor = conn.execute(
                f"INSERT INTO [{self._table}] (data, created_at) VALUES (?, ?)",
                (data_json, now)
            )
            item["id"] = cursor.lastrowid
            conn.execute(
                f"UPDATE [{self._table}] SET data = ? WHERE id = ?",
                (json.dumps(item, default=str), cursor.lastrowid)
            )
            conn.commit()

        return item

    def update(self, id: int, fields: dict) -> dict | None:
        existing = self.get(id)
        if existing is None:
            return None
        existing.update(fields)
        existing["updated_at"] = time.time()
        existing["id"] = id
        with _lock:
            conn = _get_conn()
            conn.execute(
                f"UPDATE [{self._table}] SET data = ?, updated_at = ? WHERE id = ?",
                (json.dumps(existing, default=str), existing["updated_at"], id)
            )
            conn.commit()
        return existing

    def delete(self, id: int) -> bool:
        with _lock:
            self._ensure_table()
            conn = _get_conn()
            cursor = conn.execute(f"DELETE FROM [{self._table}] WHERE id = ?", (id,))
            conn.commit()
        return cursor.rowcount > 0

    def count(self) -> int:
        with _lock:
            self._ensure_table()
            conn = _get_conn()
            return conn.execute(f"SELECT COUNT(*) FROM [{self._table}]").fetchone()[0]

    def clear(self):
        with _lock:
            self._ensure_table()
            conn = _get_conn()
            conn.execute(f"DELETE FROM [{self._table}]")
            conn.commit()

    @staticmethod
    def _row_to_dict(row) -> dict:
        try:
            data = json.loads(row["data"])
        except (json.JSONDecodeError, TypeError):
            data = {}
        data["id"] = row["id"]
        if row["created_at"]:
            data["created_at"] = row["created_at"]
        if row["updated_at"]:
            data["updated_at"] = row["updated_at"]
        return data


class AppendLog:
    """Append-only log backed by SQLite. Fast inserts, indexed on ts."""

    def __init__(self, name: str, max_lines: int = 50000):
        self._name = name
        self._table = f"log_{_sanitize_name(name)}"
        self._max = max_lines
        self._insert_count = 0

    def _ensure_table(self):
        _ensure(self._table, f"""
            CREATE TABLE IF NOT EXISTS [{self._table}] (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data TEXT NOT NULL,
                ts REAL NOT NULL
            )
        """)
        idx_name = f"idx_{_sanitize_name(self._name)}_ts"
        _ensure(idx_name, (
            f"CREATE INDEX IF NOT EXISTS [{idx_name}] "
            f"ON [{self._table}] (ts)"
        ))

    def append(self, entry: dict):
        entry.setdefault("ts", time.time())
        ts = entry["ts"]
        data_json = json.dumps(entry, default=str)

        with _lock:
            self._ensure_table()
            conn = _get_conn()
            conn.execute(
                f"INSERT INTO [{self._table}] (data, ts) VALUES (?, ?)",
                (data_json, ts)
            )
            conn.commit()

        self._insert_count += 1
        check_every = max(1, min(self._max // 10, 100))
        if self._insert_count % check_every == 0:
            self._maybe_rotate()

    def read(self, n: int = 200, reverse: bool = True, **filters) -> list[dict]:
        with _lock:
            self._ensure_table()
            conn = _get_conn()
            fetch_n = n * 3 if filters else n
            order = "DESC" if reverse else "ASC"
            rows = conn.execute(
                f"SELECT data FROM [{self._table}] ORDER BY ts {order} LIMIT ?",
                (fetch_n,)
            ).fetchall()

        entries = []
        for row in rows:
            try:
                e = json.loads(row["data"])
            except (json.JSONDecodeError, TypeError):
                continue
            if filters:
                match = True
                for k, v in filters.items():
                    if not v:
                        continue
                    val = e.get(k, "")
                    if isinstance(val, str):
                        if v not in val:
                            match = False
                            break
                    else:
                        if val != v:
                            match = False
                            break
                if not match:
                    continue
            entries.append(e)
            if len(entries) >= n:
                break
        return entries

    def _maybe_rotate(self):
        try:
            with _lock:
                conn = _get_conn()
                count = conn.execute(f"SELECT COUNT(*) FROM [{self._table}]").fetchone()[0]
                if count > self._max:
                    excess = count - (self._max // 2)
                    conn.execute(
                        f"DELETE FROM [{self._table}] WHERE id IN "
                        f"(SELECT id FROM [{self._table}] ORDER BY id LIMIT ?)",
                        (excess,)
                    )
                    conn.commit()
        except Exception:
            pass

    def clear(self):
        with _lock:
            self._ensure_table()
            conn = _get_conn()
            conn.execute(f"DELETE FROM [{self._table}]")
            conn.commit()
