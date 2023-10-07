"""
TermLite — VNC WebSocket Proxy v2
Ticket-based auth. No credentials in URLs.
"""
import asyncio
import json
import struct
import logging
import time
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from backend.tickets import create_ticket, consume_ticket
from backend.audit import log_event

router = APIRouter(tags=["vnc"])
logger = logging.getLogger("termlite.vnc")


class VncConnectRequest(BaseModel):
    host: str
    port: int = 5900
    password: str = ""


@router.post("/api/connect/vnc")
async def request_vnc_ticket(req: VncConnectRequest):
    tid = create_ticket(req.host, req.port, "", req.password, protocol="vnc")
    return {"ticket": tid}


@router.websocket("/ws/vnc")
async def vnc_proxy(ws: WebSocket):
    await ws.accept()

    ticket_id = ws.query_params.get("ticket", "")
    if not ticket_id:
        try:
            msg = await asyncio.wait_for(ws.receive_text(), timeout=10)
            ticket_id = json.loads(msg).get("ticket", "")
        except Exception:
            await ws.send_json({"error": "Send ticket"})
            await ws.close()
            return

    ticket = consume_ticket(ticket_id)
    if not ticket:
        await ws.send_json({"error": "Invalid or expired ticket"})
        await ws.close()
        return

    reader = writer = None
    host, port, password = ticket.host, ticket.port, ticket.password

    try:
        await ws.send_json({"status": "connecting", "host": host, "port": port})
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=10
        )

        # RFB handshake
        server_ver = await asyncio.wait_for(reader.read(12), timeout=5)
        if not server_ver.startswith(b"RFB "):
            await ws.send_json({"error": "Not a VNC server"})
            return

        writer.write(b"RFB 003.008\n")
        await writer.drain()

        num_types = (await reader.read(1))[0]
        if num_types == 0:
            err_len = struct.unpack(">I", await reader.read(4))[0]
            err_msg = (await reader.read(err_len)).decode()
            await ws.send_json({"error": f"VNC: {err_msg}"})
            return

        sec_types = await reader.read(num_types)

        if 1 in sec_types:
            writer.write(bytes([1]))
            await writer.drain()
        elif 2 in sec_types and password:
            writer.write(bytes([2]))
            await writer.drain()
            challenge = await reader.read(16)
            writer.write(_vnc_auth(password, challenge))
            await writer.drain()
        else:
            await ws.send_json({"error": "No supported auth"})
            return

        result = struct.unpack(">I", await reader.read(4))[0]
        if result != 0:
            await ws.send_json({"error": "VNC auth failed"})
            log_event("vnc.auth_fail", f"{host}:{port}")
            return

        writer.write(bytes([1]))  # shared
        await writer.drain()

        server_init = await reader.read(24)
        width, height = struct.unpack(">HH", server_init[:4])
        name_len = struct.unpack(">I", server_init[20:24])[0]
        name = (await reader.read(name_len)).decode(errors="replace") if name_len else "VNC"

        log_event("vnc.connect", f"{host}:{port} ({name} {width}x{height})")
        await ws.send_json({
            "status": "connected", "host": host,
            "width": width, "height": height, "name": name,
        })

        async def vnc_to_ws():
            try:
                while True:
                    data = await reader.read(65536)
                    if not data:
                        break
                    await ws.send_bytes(data)
            except Exception:
                pass

        async def ws_to_vnc():
            try:
                while True:
                    msg = await ws.receive()
                    if msg["type"] == "websocket.receive":
                        data = msg.get("bytes", b"")
                        if data:
                            writer.write(data)
                            await writer.drain()
                    elif msg["type"] == "websocket.disconnect":
                        break
            except (WebSocketDisconnect, Exception):
                pass

        t1 = asyncio.create_task(vnc_to_ws())
        t2 = asyncio.create_task(ws_to_vnc())
        await asyncio.gather(t1, t2, return_when=asyncio.FIRST_COMPLETED)
        t1.cancel()
        t2.cancel()

    except asyncio.TimeoutError:
        await ws.send_json({"error": "Timed out"})
    except OSError as e:
        await ws.send_json({"error": str(e)})
    except WebSocketDisconnect:
        pass
    finally:
        if writer:
            writer.close()
        try:
            await ws.close()
        except Exception:
            pass
        log_event("vnc.disconnect", f"{host}:{port}")


def _vnc_auth(password: str, challenge: bytes) -> bytes:
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        key = password.ljust(8, '\x00')[:8].encode()
        rev_key = bytes(_rev(b) for b in key)
        cipher = Cipher(algorithms.TripleDES(rev_key.ljust(24, b'\x00')), modes.ECB())
        enc = cipher.encryptor()
        return enc.update(challenge) + enc.finalize()
    except Exception:
        return b'\x00' * 16


def _rev(byte: int) -> int:
    r = 0
    for _ in range(8):
        r = (r << 1) | (byte & 1)
        byte >>= 1
    return r
