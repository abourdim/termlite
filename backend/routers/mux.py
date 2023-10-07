"""
TermLite v3 — WebSocket Multiplexer
One WebSocket, multiple channels. Each channel is a virtual connection.
Protocol:
  Client → Server: {"ch": "t0", "data": "ls\n"}
  Client → Server: {"ch": "t0", "resize": {"cols":80,"rows":24}}
  Client → Server: {"ch": "_ctrl", "action": "open", "type": "ssh", "ticket": "xxx"}
  Server → Client: {"ch": "t0", "data": "file1 file2\n"}
  Server → Client: {"ch": "t0", "status": "connected"}
  Server → Client: {"ch": "_sys", "type": "heartbeat", "ts": 1234}
"""
import asyncio
import json
import time
import logging
import secrets
from dataclasses import dataclass, field
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
import asyncssh
from backend.tickets import consume_ticket
from backend.audit import log_event
from backend.sharing import broadcast
from backend.reconnect import hold_session, reclaim_session

router = APIRouter(tags=["mux"])
logger = logging.getLogger("termlite.mux")

HEARTBEAT = 25


@dataclass
class Channel:
    ch_id: str
    ch_type: str  # ssh, vnc
    conn: object = None
    process: object = None
    host: str = ""
    username: str = ""
    share_id: str = ""
    reader_task: asyncio.Task | None = None


@router.websocket("/ws/mux")
async def mux_endpoint(ws: WebSocket):
    await ws.accept()
    channels: dict[str, Channel] = {}
    lock = asyncio.Lock()

    async def send_ch(ch_id: str, **kw):
        kw["ch"] = ch_id
        try:
            await ws.send_text(json.dumps(kw))
        except Exception:
            pass

    async def ssh_reader(ch: Channel):
        """Read from SSH process, send to WS channel."""
        try:
            while True:
                data = await ch.process.stdout.read(4096)
                if not data:
                    break
                await send_ch(ch.ch_id, data=data)
                if ch.share_id:
                    await broadcast(ch.share_id, data)
        except Exception:
            pass
        await send_ch(ch.ch_id, status="closed")

    async def open_ssh(ch_id: str, ticket_id: str, recon_id: str = "", share_id: str = ""):
        ticket = consume_ticket(ticket_id) if ticket_id else None
        held = reclaim_session(recon_id) if recon_id else None

        if held:
            ch = Channel(ch_id=ch_id, ch_type="ssh", conn=held.conn,
                         process=held.process, host=held.host,
                         username=held.username, share_id=share_id)
            channels[ch_id] = ch
            await send_ch(ch_id, status="reconnected", host=held.host, buffered=len(held.buffer))
            for chunk in held.buffer:
                await send_ch(ch_id, data=chunk)
            ch.reader_task = asyncio.create_task(ssh_reader(ch))
            log_event("mux.ssh.reconnect", f"{held.username}@{held.host}")
            return

        if not ticket:
            await send_ch(ch_id, error="Invalid ticket")
            return

        label = f"{ticket.username}@{ticket.host}:{ticket.port}"
        await send_ch(ch_id, status="connecting", host=ticket.host)

        try:
            kw = {"host": ticket.host, "port": ticket.port,
                  "username": ticket.username, "known_hosts": None}
            if ticket.key_data:
                kw["client_keys"] = [asyncssh.import_private_key(ticket.key_data)]
            if ticket.password:
                kw["password"] = ticket.password

            conn = await asyncio.wait_for(asyncssh.connect(**kw), timeout=15)
            proc = await conn.create_process(term_type="xterm-256color", term_size=(80, 24))
            ch = Channel(ch_id=ch_id, ch_type="ssh", conn=conn, process=proc,
                         host=ticket.host, username=ticket.username, share_id=share_id)
            channels[ch_id] = ch
            ch.reader_task = asyncio.create_task(ssh_reader(ch))
            await send_ch(ch_id, status="connected", host=ticket.host)
            log_event("mux.ssh.connect", label)
        except asyncssh.PermissionDenied:
            await send_ch(ch_id, error="Auth failed")
        except Exception as e:
            await send_ch(ch_id, error=str(e))

    async def close_channel(ch_id: str, do_hold: bool = True):
        ch = channels.pop(ch_id, None)
        if not ch:
            return
        if ch.reader_task:
            ch.reader_task.cancel()
        if do_hold and ch.conn and ch.process and ch.ch_type == "ssh":
            try:
                sid = hold_session(ch.conn, ch.process, ch.host, ch.username)
                await send_ch(ch_id, type="held", session_id=sid, grace=300)
                return
            except Exception:
                pass
        if ch.process:
            try: ch.process.close()
            except: pass
        if ch.conn:
            try: ch.conn.close()
            except: pass

    async def heartbeat():
        try:
            while True:
                await asyncio.sleep(HEARTBEAT)
                await send_ch("_sys", type="heartbeat", ts=time.time())
        except Exception:
            pass

    hb_task = asyncio.create_task(heartbeat())

    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            text = msg.get("text", "")
            if not text:
                continue
            try:
                j = json.loads(text)
            except json.JSONDecodeError:
                continue

            ch_id = j.get("ch", "")

            # Control channel
            if ch_id == "_ctrl":
                action = j.get("action", "")
                if action == "open":
                    target_ch = j.get("id", f"t{len(channels)}")
                    ctype = j.get("type", "ssh")
                    if ctype == "ssh":
                        asyncio.create_task(open_ssh(
                            target_ch, j.get("ticket", ""),
                            j.get("reconnect", ""), j.get("share", "")))
                elif action == "close":
                    await close_channel(j.get("id", ""))
                elif action == "ping":
                    await send_ch("_sys", type="pong", ts=time.time())
                continue

            # Data to channel
            ch = channels.get(ch_id)
            if not ch:
                continue

            if "data" in j and ch.process:
                ch.process.stdin.write(j["data"])
            elif "resize" in j and ch.process:
                r = j["resize"]
                ch.process.change_terminal_size(r.get("cols", 80), r.get("rows", 24))
            elif "share" in j:
                ch.share_id = j["share"]

    except WebSocketDisconnect:
        pass
    finally:
        hb_task.cancel()
        for ch_id in list(channels.keys()):
            await close_channel(ch_id, do_hold=True)
        try:
            await ws.close()
        except Exception:
            pass
