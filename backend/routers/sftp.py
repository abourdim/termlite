"""
TermLite — SFTP Router v2
Connection cache with TTL, ticket-based auth, cleanup task.
"""
import asyncio
import io
import time
import logging
from pathlib import PurePosixPath
from fastapi import APIRouter, HTTPException, UploadFile, File, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import asyncssh
from backend.tickets import create_ticket, consume_ticket
from backend.audit import log_event

router = APIRouter(prefix="/api/sftp", tags=["sftp"])
logger = logging.getLogger("termlite.sftp")

# Connection cache with TTL
_CONN_TTL = 300  # 5 minutes
_cache: dict[str, tuple[asyncssh.SSHClientConnection, float]] = {}


async def _get_conn(host: str, port: int, username: str,
                     password: str = "", key_data: str = "") -> asyncssh.SSHClientConnection:
    key = f"{host}:{port}:{username}"
    cached = _cache.get(key)
    if cached:
        conn, ts = cached
        if time.time() - ts < _CONN_TTL:
            try:
                # Test if still alive
                await conn.run("echo ok", check=True, timeout=3)
                _cache[key] = (conn, time.time())  # Refresh TTL
                return conn
            except Exception:
                _cache.pop(key, None)

    # Use all supported algorithms for maximum compatibility (Dropbear, etc.)
    all_kex = [a.decode() if isinstance(a, bytes) else a
               for a in asyncssh.kex.get_kex_algs()]
    all_enc = [a.decode() if isinstance(a, bytes) else a
               for a in asyncssh.encryption.get_encryption_algs()]
    all_mac = [a.decode() if isinstance(a, bytes) else a
               for a in asyncssh.mac.get_mac_algs()]

    kw = {"host": host, "port": port, "username": username, "known_hosts": None,
          "encryption_algs": all_enc,
          "kex_algs": [k for k in all_kex if not k.startswith('gss-')],
          "mac_algs": all_mac}
    if key_data:
        kw["client_keys"] = [asyncssh.import_private_key(key_data)]
    if password:
        kw["password"] = password

    conn = await asyncio.wait_for(asyncssh.connect(**kw), timeout=15)
    _cache[key] = (conn, time.time())
    return conn


async def _cleanup_cache():
    """Remove expired connections."""
    now = time.time()
    expired = [k for k, (_, ts) in _cache.items() if now - ts > _CONN_TTL]
    for k in expired:
        conn, _ = _cache.pop(k, (None, 0))
        if conn:
            conn.close()


class SftpConnect(BaseModel):
    host: str
    port: int = 22
    username: str
    password: str = ""
    key_data: str = ""


class SftpAction(SftpConnect):
    path: str


class SftpRename(SftpAction):
    new_path: str


@router.post("/connect")
async def sftp_ticket(req: SftpConnect):
    """Get ticket for SFTP operations."""
    tid = create_ticket(req.host, req.port, req.username, req.password, req.key_data, "sftp")
    return {"ticket": tid}


async def _conn_from_body(p: SftpConnect):
    return await _get_conn(p.host, p.port, p.username, p.password, getattr(p, "key_data", ""))


async def _ssh_ls(conn, path):
    """Fallback: list directory via SSH commands when SFTP subsystem is unavailable."""
    # Use ls with machine-readable output
    cmd = f'ls -la --time-style=+%s {_shell_escape(path)} 2>/dev/null || ls -la {_shell_escape(path)}'
    result = await conn.run(cmd, check=False, timeout=10)
    entries = []
    for line in (result.stdout or "").strip().split("\n"):
        line = line.strip()
        if not line or line.startswith("total"):
            continue
        parts = line.split(None, 8) if len(line.split(None, 8)) >= 9 else line.split(None, 7)
        if len(parts) < 8:
            continue
        perms = parts[0]
        is_dir = perms.startswith("d")
        try:
            size = int(parts[4])
        except (ValueError, IndexError):
            size = 0
        # Handle both epoch timestamp and date string
        try:
            mtime = int(parts[5]) if parts[5].isdigit() else None
        except (ValueError, IndexError):
            mtime = None
        name = parts[-1] if len(parts) >= 8 else parts[7] if len(parts) > 7 else "?"
        if name in (".", ".."):
            continue
        entries.append({
            "name": name,
            "path": str(PurePosixPath(path) / name),
            "size": size,
            "is_dir": is_dir,
            "permissions": perms,
            "modified": mtime,
            "owner": parts[2] if len(parts) > 2 else None,
        })
    entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
    return {"path": path, "entries": entries}


def _shell_escape(s):
    """Escape a string for safe use in shell commands."""
    return "'" + s.replace("'", "'\\''") + "'"


@router.post("/ls")
async def list_dir(p: SftpAction):
    try:
        conn = await _conn_from_body(p)
        path = p.path or "."
        # Try SFTP first, fall back to SSH commands
        try:
            async with conn.start_sftp_client() as sftp:
                entries = []
                for item in await sftp.readdir(path):
                    attrs = item.attrs
                    is_dir = attrs.permissions is not None and (attrs.permissions & 0o40000) != 0
                    entries.append({
                        "name": item.filename,
                        "path": str(PurePosixPath(path) / item.filename),
                        "size": attrs.size or 0,
                        "is_dir": is_dir,
                        "permissions": oct(attrs.permissions) if attrs.permissions else "",
                        "modified": attrs.mtime,
                        "owner": attrs.uid,
                    })
                entries.sort(key=lambda e: (not e["is_dir"], e["name"].lower()))
                return {"path": path, "entries": entries}
        except (asyncssh.SFTPError, asyncssh.ChannelOpenError, asyncssh.ProcessError, Exception) as sftp_err:
            logger.info(f"SFTP unavailable ({sftp_err}), falling back to SSH commands")
            return await _ssh_ls(conn, path)
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/download")
async def download_file(p: SftpAction):
    try:
        conn = await _conn_from_body(p)
        name = PurePosixPath(p.path).name
        try:
            async with conn.start_sftp_client() as sftp:
                data = await sftp.read(p.path)
                log_event("sftp.download", f"{p.username}@{p.host}:{p.path}")
                return StreamingResponse(
                    io.BytesIO(data),
                    media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'}
                )
        except Exception:
            # Fallback: use cat over SSH
            result = await conn.run(f'cat {_shell_escape(p.path)}', check=True, timeout=30,
                                     encoding=None)
            log_event("sftp.download", f"{p.username}@{p.host}:{p.path} (ssh fallback)")
            return StreamingResponse(
                io.BytesIO(result.stdout),
                media_type="application/octet-stream",
                headers={"Content-Disposition": f'attachment; filename="{name}"'}
            )
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/upload")
async def upload_file(
    host: str = Query(...), port: int = Query(22),
    username: str = Query(...), password: str = Query(""),
    path: str = Query(...), file: UploadFile = File(...)
):
    try:
        conn = await _get_conn(host, port, username, password)
        dest = str(PurePosixPath(path) / file.filename)
        content = await file.read()
        try:
            async with conn.start_sftp_client() as sftp:
                await sftp.write(dest, content)
        except Exception:
            # Fallback: write via SSH using cat and stdin
            import base64
            b64 = base64.b64encode(content).decode()
            await conn.run(f'echo {_shell_escape(b64)} | base64 -d > {_shell_escape(dest)}',
                          check=True, timeout=30)
        log_event("sftp.upload", f"{username}@{host}:{dest}")
        return {"uploaded": dest, "size": len(content)}
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/mkdir")
async def make_dir(p: SftpAction):
    try:
        conn = await _conn_from_body(p)
        try:
            async with conn.start_sftp_client() as sftp:
                await sftp.mkdir(p.path)
                return {"created": p.path}
        except Exception:
            await conn.run(f'mkdir -p {_shell_escape(p.path)}', check=True, timeout=10)
            return {"created": p.path}
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/delete")
async def delete_path(p: SftpAction):
    try:
        conn = await _conn_from_body(p)
        try:
            async with conn.start_sftp_client() as sftp:
                attrs = await sftp.stat(p.path)
                if attrs.permissions and (attrs.permissions & 0o40000):
                    await sftp.rmtree(p.path)
                else:
                    await sftp.remove(p.path)
                log_event("sftp.delete", f"{p.username}@{p.host}:{p.path}")
                return {"deleted": p.path}
        except Exception:
            await conn.run(f'rm -rf {_shell_escape(p.path)}', check=True, timeout=10)
            log_event("sftp.delete", f"{p.username}@{p.host}:{p.path} (ssh fallback)")
            return {"deleted": p.path}
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/rename")
async def rename_path(p: SftpRename):
    try:
        conn = await _conn_from_body(p)
        try:
            async with conn.start_sftp_client() as sftp:
                await sftp.rename(p.path, p.new_path)
                return {"renamed": p.path, "to": p.new_path}
        except Exception:
            await conn.run(f'mv {_shell_escape(p.path)} {_shell_escape(p.new_path)}',
                          check=True, timeout=10)
            return {"renamed": p.path, "to": p.new_path}
    except Exception as e:
        raise HTTPException(400, str(e))
