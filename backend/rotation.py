"""
TermLite v4 — Credential Rotation Engine
SSH in with old password, change it, update vault.
"""
import asyncio
import secrets
import string
import time
import logging
import asyncssh
from backend.store import AppendLog
from backend.pulse.timeline import timeline

logger = logging.getLogger("termlite.rotation")
_rotation_log = AppendLog("rotations", max_lines=50000)

CHARSET = string.ascii_letters + string.digits + "!@#$%^&*"


def generate_password(length: int = 24) -> str:
    return "".join(secrets.choice(CHARSET) for _ in range(length))


async def rotate_password(host: str, port: int, username: str, old_password: str,
                           new_password: str = "", sudo: bool = False) -> dict:
    """SSH in, change password, return result."""
    if not new_password:
        new_password = generate_password()

    result = {"host": host, "username": username, "success": False,
              "new_password": "", "ts": time.time(), "error": ""}

    try:
        conn = await asyncio.wait_for(
            asyncssh.connect(host, port, username=username, password=old_password, known_hosts=None),
            timeout=15
        )

        # Method 1: chpasswd (most reliable for automation)
        if sudo:
            cmd = f"echo '{username}:{new_password}' | sudo chpasswd"
        else:
            # Use passwd with expect-style input
            cmd = f"echo -e '{old_password}\\n{new_password}\\n{new_password}' | passwd"

        r = await conn.run(cmd, check=False, timeout=10)

        if r.returncode == 0 or "success" in (r.stderr or "").lower() or "success" in (r.stdout or "").lower():
            result["success"] = True
            result["new_password"] = new_password
            logger.info(f"Password rotated: {username}@{host}")
            timeline.add("cred.rotate.success", host=host,
                          detail=f"user={username}", severity="info")
        else:
            # Try chpasswd fallback
            r2 = await conn.run(f"echo '{username}:{new_password}' | chpasswd", check=False, timeout=10)
            if r2.returncode == 0:
                result["success"] = True
                result["new_password"] = new_password
            else:
                result["error"] = (r.stderr or r.stdout or "Unknown error")[:200]
                timeline.add("cred.rotate.fail", host=host,
                              detail=result["error"], severity="warning")

        conn.close()

    except asyncssh.PermissionDenied:
        result["error"] = "Authentication failed with old password"
    except asyncio.TimeoutError:
        result["error"] = "Connection timeout"
    except Exception as e:
        result["error"] = str(e)[:200]

    _rotation_log.append({
        "host": host, "username": username, "success": result["success"],
        "error": result.get("error", ""), "ts": result["ts"]
    })

    return result


async def bulk_rotate(targets: list[dict]) -> list[dict]:
    """Rotate credentials for multiple hosts."""
    tasks = [rotate_password(**t) for t in targets]
    return await asyncio.gather(*tasks, return_exceptions=True)


def get_rotation_history(n: int = 50, host: str = "") -> list[dict]:
    if host:
        return _rotation_log.read(n, host=host)
    return _rotation_log.read(n)
