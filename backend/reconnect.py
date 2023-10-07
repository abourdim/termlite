"""
TermLite v3 — Smart Reconnect
Holds SSH sessions alive for a grace period after WebSocket drops.
New WS can reattach to the same session.
"""
import asyncio
import time
import secrets
from dataclasses import dataclass, field
import asyncssh

GRACE_PERIOD = 300  # 5 minutes


@dataclass
class HeldSession:
    session_id: str
    conn: asyncssh.SSHClientConnection
    process: asyncssh.SSHClientProcess
    host: str
    username: str
    dropped_at: float
    buffer: list[str] = field(default_factory=list)
    max_buffer: int = 2000
    _reader_task: asyncio.Task | None = None

    @property
    def expired(self) -> bool:
        return time.time() - self.dropped_at > GRACE_PERIOD

    def push(self, data: str):
        self.buffer.append(data)
        if len(self.buffer) > self.max_buffer:
            self.buffer = self.buffer[-self.max_buffer:]


_held: dict[str, HeldSession] = {}


def hold_session(conn: asyncssh.SSHClientConnection,
                  process: asyncssh.SSHClientProcess,
                  host: str, username: str) -> str:
    """Park a session for reconnection. Returns session_id."""
    sid = secrets.token_urlsafe(16)
    held = HeldSession(
        session_id=sid, conn=conn, process=process,
        host=host, username=username, dropped_at=time.time()
    )

    # Background reader to buffer output while disconnected
    async def _buffer_reader():
        try:
            while True:
                data = await process.stdout.read(4096)
                if not data:
                    break
                held.push(data)
        except Exception:
            pass

    held._reader_task = asyncio.create_task(_buffer_reader())
    _held[sid] = held
    return sid


def reclaim_session(session_id: str) -> HeldSession | None:
    """Reclaim a held session. Returns it or None if expired/gone."""
    held = _held.pop(session_id, None)
    if not held:
        return None
    if held.expired:
        _destroy(held)
        return None
    if held._reader_task:
        held._reader_task.cancel()
    return held


def _destroy(held: HeldSession):
    if held._reader_task:
        held._reader_task.cancel()
    try:
        held.process.close()
    except Exception:
        pass
    try:
        held.conn.close()
    except Exception:
        pass


async def cleanup_expired():
    """Called periodically to destroy expired sessions."""
    expired = [k for k, v in _held.items() if v.expired]
    for k in expired:
        held = _held.pop(k, None)
        if held:
            _destroy(held)


def list_held() -> list[dict]:
    return [
        {"session_id": h.session_id, "host": h.host, "username": h.username,
         "dropped_at": h.dropped_at, "buffer_size": len(h.buffer),
         "expired": h.expired}
        for h in _held.values()
    ]
