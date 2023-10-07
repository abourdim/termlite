"""
TermLite v3 — Live Terminal Sharing
Generate read-only share URLs. Viewers see terminal in real-time.
WebSocket fan-out from SSH bridge.
"""
import asyncio
import secrets
import time
from dataclasses import dataclass, field
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from backend.audit import log_event

router = APIRouter(prefix="/api/share", tags=["share"])

SHARE_TTL = 3600  # 1 hour default


@dataclass
class SharedTerminal:
    share_id: str
    term_id: int
    label: str
    created: float = field(default_factory=time.time)
    ttl: int = SHARE_TTL
    viewers: list[WebSocket] = field(default_factory=list)
    buffer: list[str] = field(default_factory=list)  # Last N chunks for replay
    max_buffer: int = 500

    @property
    def expired(self) -> bool:
        return time.time() - self.created > self.ttl

    def push(self, data: str):
        self.buffer.append(data)
        if len(self.buffer) > self.max_buffer:
            self.buffer = self.buffer[-self.max_buffer:]

    @property
    def viewer_count(self) -> int:
        return len(self.viewers)


_shares: dict[str, SharedTerminal] = {}


class ShareRequest(BaseModel):
    term_id: int = 0
    label: str = ""
    ttl: int = SHARE_TTL


@router.post("/create")
async def create_share(req: ShareRequest):
    sid = secrets.token_urlsafe(16)
    share = SharedTerminal(share_id=sid, term_id=req.term_id,
                            label=req.label or f"Terminal {req.term_id}", ttl=req.ttl)
    _shares[sid] = share
    log_event("share.create", f"{sid} for term {req.term_id}")
    return {"share_id": sid, "url": f"/share/{sid}", "ttl": req.ttl}


@router.get("/list")
async def list_shares():
    _cleanup()
    return {"shares": [
        {"share_id": s.share_id, "label": s.label, "viewers": s.viewer_count,
         "created": s.created, "expired": s.expired}
        for s in _shares.values()
    ]}


@router.delete("/{share_id}")
async def revoke_share(share_id: str):
    share = _shares.pop(share_id, None)
    if share:
        for ws in share.viewers:
            try:
                await ws.close()
            except Exception:
                pass
        log_event("share.revoke", share_id)
        return {"revoked": True}
    return {"revoked": False}


@router.websocket("/ws/{share_id}")
async def viewer_ws(ws: WebSocket, share_id: str):
    share = _shares.get(share_id)
    if not share or share.expired:
        await ws.close(code=4004, reason="Invalid or expired share")
        return

    await ws.accept()
    share.viewers.append(ws)
    log_event("share.viewer_join", f"{share_id} ({share.viewer_count} viewers)")

    try:
        # Replay buffer so viewer sees current state
        for chunk in share.buffer:
            await ws.send_text(chunk)

        # Keep alive until disconnect
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            # Viewers are read-only, ignore input
    except WebSocketDisconnect:
        pass
    finally:
        if ws in share.viewers:
            share.viewers.remove(ws)
        log_event("share.viewer_leave", f"{share_id} ({share.viewer_count} viewers)")


async def broadcast(share_id: str, data: str):
    """Called by SSH router to fan-out terminal output."""
    share = _shares.get(share_id)
    if not share or share.expired:
        return
    share.push(data)
    dead = []
    for ws in share.viewers:
        try:
            await ws.send_text(data)
        except Exception:
            dead.append(ws)
    for ws in dead:
        share.viewers.remove(ws)


def get_share(share_id: str) -> SharedTerminal | None:
    s = _shares.get(share_id)
    if s and not s.expired:
        return s
    return None


def _cleanup():
    expired = [k for k, v in _shares.items() if v.expired]
    for k in expired:
        _shares.pop(k, None)
