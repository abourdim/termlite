"""
TermLite v3 — SSH Honeypot
Fake SSH server. Logs credentials, commands, sessions.
Feeds everything into Timeline.
"""
import asyncio
import asyncssh
import time
import logging
from dataclasses import dataclass, field
from backend.pulse.timeline import timeline
from backend.store import AppendLog

logger = logging.getLogger("termlite.honeypot")
_honeypot_log = AppendLog("honeypot", max_lines=100000)
_running = False
_server = None


@dataclass
class HoneypotStats:
    started: float = 0
    connections: int = 0
    auth_attempts: int = 0
    unique_ips: set = field(default_factory=set)
    captured_passwords: list = field(default_factory=list)


stats = HoneypotStats()


class HoneypotServer(asyncssh.SSHServer):
    def __init__(self):
        self._ip = ""
        self._user = ""

    def connection_made(self, conn):
        peername = conn.get_extra_info("peername")
        self._ip = peername[0] if peername else "unknown"
        stats.connections += 1
        stats.unique_ips.add(self._ip)
        _log("connection", self._ip, "")
        logger.info(f"Honeypot: connection from {self._ip}")

    def connection_lost(self, exc):
        _log("disconnect", self._ip, str(exc) if exc else "clean")

    def begin_auth(self, username):
        self._user = username
        return True  # Require auth

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        stats.auth_attempts += 1
        stats.captured_passwords.append({
            "ip": self._ip, "user": username, "pass": password,
            "ts": time.time()
        })
        _log("auth_attempt", self._ip, f"{username}:{password}")
        timeline.add("honeypot.auth", host=self._ip,
                      detail=f"user={username}", severity="critical",
                      tags={"username": username})
        # Always reject — or accept to capture commands
        return False

    def public_key_auth_supported(self):
        return True

    def validate_public_key(self, username, key):
        _log("pubkey_attempt", self._ip, f"{username} key_type={key.get_algorithm()}")
        return False


def _log(action: str, ip: str, detail: str):
    _honeypot_log.append({
        "action": action, "ip": ip, "detail": detail
    })


async def start_honeypot(port: int = 2222, host_key: str = ""):
    global _running, _server, stats

    if _running:
        return False

    if not host_key:
        # Generate ephemeral key
        key = asyncssh.generate_private_key("ssh-rsa", 2048)
    else:
        key = asyncssh.import_private_key(host_key)

    try:
        _server = await asyncssh.create_server(
            HoneypotServer, "", port,
            server_host_keys=[key],
            process_factory=None,
        )
        _running = True
        stats = HoneypotStats(started=time.time())
        timeline.add("honeypot.start", detail=f"port {port}", severity="info")
        logger.info(f"Honeypot started on port {port}")
        return True
    except Exception as e:
        logger.error(f"Honeypot failed: {e}")
        return False


async def stop_honeypot():
    global _running, _server
    if _server:
        _server.close()
        _server = None
    _running = False
    timeline.add("honeypot.stop", severity="info")
    return True


def get_stats() -> dict:
    return {
        "running": _running,
        "started": stats.started,
        "uptime": round(time.time() - stats.started, 1) if stats.started else 0,
        "connections": stats.connections,
        "auth_attempts": stats.auth_attempts,
        "unique_ips": len(stats.unique_ips),
        "recent_captures": stats.captured_passwords[-20:],
    }


def get_logs(n: int = 100) -> list[dict]:
    return _honeypot_log.read(n)
