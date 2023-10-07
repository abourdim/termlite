"""
TermLite v3 — SSH Router
Ticket auth, live sharing, smart reconnect, heartbeat.
"""
import asyncio
import json
import logging
import time
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
import asyncssh
from backend.tickets import create_ticket, consume_ticket
from backend.audit import log_event
from backend.sharing import broadcast, get_share
from backend.reconnect import hold_session, reclaim_session

# ── Monkey-patch asyncssh to handle AEAD ciphers (e.g. chacha20-poly1305)
# Dropbear sends an empty MAC list when only AEAD ciphers are offered,
# but asyncssh still tries to negotiate a MAC and fails. This patch
# makes it return an empty value when the remote MAC list is empty.
_orig_choose_alg = asyncssh.connection.SSHConnection._choose_alg

def _patched_choose_alg(self, alg_type, local_algs, remote_algs):
    if alg_type == 'MAC' and len(remote_algs) == 0:
        return b''
    return _orig_choose_alg(self, alg_type, local_algs, remote_algs)

asyncssh.connection.SSHConnection._choose_alg = _patched_choose_alg
# ── End monkey-patch

router = APIRouter(tags=["ssh"])
logger = logging.getLogger("termlite.ssh")

HEARTBEAT_INTERVAL = 30


class ConnectRequest(BaseModel):
    host: str
    port: int = 22
    username: str
    password: str = ""
    key_data: str = ""


class ReconnectRequest(BaseModel):
    session_id: str


@router.post("/api/connect/ssh")
async def request_ticket(req: ConnectRequest):
    tid = create_ticket(req.host, req.port, req.username,
                         req.password, req.key_data, "ssh")
    return {"ticket": tid}


@router.post("/api/reconnect/ssh")
async def reconnect_info(req: ReconnectRequest):
    """Check if a held session is available."""
    from backend.reconnect import _held
    held = _held.get(req.session_id)
    if held and not held.expired:
        return {"available": True, "host": held.host, "buffer_size": len(held.buffer)}
    return {"available": False}


def _build_connect_kw(ticket):
    """Build asyncssh.connect() kwargs with broad algorithm support."""
    # Get all algorithms asyncssh supports
    all_kex = [a.decode() if isinstance(a, bytes) else a
               for a in asyncssh.kex.get_kex_algs()]
    all_enc = [a.decode() if isinstance(a, bytes) else a
               for a in asyncssh.encryption.get_encryption_algs()]
    all_mac = [a.decode() if isinstance(a, bytes) else a
               for a in asyncssh.mac.get_mac_algs()]

    connect_kw = {
        "host": ticket.host,
        "port": ticket.port,
        "username": ticket.username,
        "known_hosts": None,
        # Use ALL supported algorithms for maximum compatibility
        "encryption_algs": all_enc,
        "kex_algs": [k for k in all_kex if not k.startswith('gss-')],
        "mac_algs": all_mac,
    }

    if ticket.key_data:
        connect_kw["client_keys"] = [asyncssh.import_private_key(ticket.key_data)]
    if ticket.password:
        connect_kw["password"] = ticket.password

    return connect_kw


@router.websocket("/ws/ssh")
async def ssh_terminal(ws: WebSocket):
    await ws.accept()

    # Get ticket or reconnect session_id
    ticket_id = ws.query_params.get("ticket", "")
    recon_id = ws.query_params.get("reconnect", "")
    share_id = ws.query_params.get("share", "")  # Optional: enable sharing

    conn = None
    process = None
    session_start = time.time()
    host_label = ""

    try:
        # ── Reconnect path ──
        if recon_id:
            held = reclaim_session(recon_id)
            if not held:
                await ws.send_json({"error": "Session expired or not found"})
                await ws.close()
                return
            conn = held.conn
            process = held.process
            host_label = f"{held.username}@{held.host}"
            await ws.send_json({"status": "reconnected", "host": held.host,
                                 "buffered": len(held.buffer)})
            # Replay buffer
            for chunk in held.buffer:
                await ws.send_text(chunk)
            log_event("ssh.reconnect", host_label)

        # ── New connection path ──
        else:
            if not ticket_id:
                try:
                    msg = await asyncio.wait_for(ws.receive_text(), timeout=10)
                    data = json.loads(msg)
                    ticket_id = data.get("ticket", "")
                    share_id = data.get("share", share_id)
                except Exception:
                    pass

            ticket = consume_ticket(ticket_id) if ticket_id else None
            if not ticket:
                await ws.send_json({"error": "Invalid or expired ticket"})
                await ws.close()
                return

            host_label = f"{ticket.username}@{ticket.host}:{ticket.port}"
            await ws.send_json({"status": "connecting", "host": ticket.host})

            connect_kw = _build_connect_kw(ticket)
            conn = await asyncio.wait_for(asyncssh.connect(**connect_kw), timeout=15)
            process = await conn.create_process(term_type="xterm-256color", term_size=(80, 24))
            log_event("ssh.connect", host_label)
            await ws.send_json({"status": "connected", "host": ticket.host})

        # ── Bidirectional bridge ──
        async def ssh_to_ws():
            try:
                while True:
                    data = await process.stdout.read(4096)
                    if not data:
                        break
                    await ws.send_text(data)
                    # Fan-out to share viewers
                    if share_id:
                        await broadcast(share_id, data)
            except Exception:
                pass

        async def ws_to_ssh():
            try:
                while True:
                    msg = await ws.receive()
                    if msg.get("type") == "websocket.receive":
                        text = msg.get("text", "")
                        if not text:
                            continue
                        try:
                            j = json.loads(text)
                            if "resize" in j:
                                process.change_terminal_size(j["resize"]["cols"], j["resize"]["rows"])
                                continue
                            if j.get("type") == "ping":
                                await ws.send_json({"type": "pong", "ts": time.time()})
                                continue
                            if j.get("type") == "enable_share":
                                # Dynamic share enable
                                nonlocal share_id
                                share_id = j.get("share_id", "")
                                continue
                        except (json.JSONDecodeError, KeyError):
                            pass
                        process.stdin.write(text)
                    elif msg.get("type") == "websocket.disconnect":
                        break
            except WebSocketDisconnect:
                pass

        async def heartbeat():
            try:
                while True:
                    await asyncio.sleep(HEARTBEAT_INTERVAL)
                    await ws.send_json({"type": "heartbeat", "ts": time.time()})
            except Exception:
                pass

        tasks = [asyncio.create_task(ssh_to_ws()),
                 asyncio.create_task(ws_to_ssh()),
                 asyncio.create_task(heartbeat())]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()

    except asyncssh.PermissionDenied:
        log_event("ssh.auth_fail", host_label)
        await ws.send_json({"error": "Authentication failed"})
    except asyncssh.Error as e:
        await ws.send_json({"error": f"SSH: {e}"})
    except asyncio.TimeoutError:
        await ws.send_json({"error": "Connection timed out"})
    except OSError as e:
        await ws.send_json({"error": f"Network: {e}"})
    except WebSocketDisconnect:
        pass
    finally:
        duration = round(time.time() - session_start, 1)

        # Smart reconnect: hold session instead of destroying
        held_id = None
        if conn and process:
            try:
                held_id = hold_session(conn, process, 
                                        host_label.split("@")[1].split(":")[0] if "@" in host_label else "",
                                        host_label.split("@")[0] if "@" in host_label else "")
            except Exception:
                if process:
                    process.close()
                if conn:
                    conn.close()

        try:
            if held_id:
                await ws.send_json({"type": "held", "session_id": held_id, "grace": 300})
            await ws.close()
        except Exception:
            pass
        log_event("ssh.disconnect", f"{host_label} ({duration}s)")
