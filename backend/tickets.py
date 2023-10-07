"""
TermLite — Connection Tickets
Short-lived credential tokens for WebSocket connections.
Credentials go via POST body → ticket → WS connects with ticket ID.
Passwords never appear in URLs or query strings.
"""
import secrets
import time
from dataclasses import dataclass

TICKET_TTL = 30  # 30 seconds to use a ticket


@dataclass
class Ticket:
    host: str
    port: int
    username: str
    password: str
    key_data: str  # PEM private key content (optional)
    protocol: str
    created: float

    @property
    def expired(self) -> bool:
        return time.time() - self.created > TICKET_TTL


_tickets: dict[str, Ticket] = {}


def create_ticket(host: str, port: int, username: str,
                   password: str = "", key_data: str = "",
                   protocol: str = "ssh") -> str:
    """Create a short-lived connection ticket. Returns ticket ID."""
    tid = secrets.token_urlsafe(24)
    _tickets[tid] = Ticket(
        host=host, port=port, username=username,
        password=password, key_data=key_data,
        protocol=protocol, created=time.time()
    )
    # Cleanup old tickets
    _cleanup()
    return tid


def consume_ticket(tid: str) -> Ticket | None:
    """Use a ticket (one-time). Returns credentials or None."""
    ticket = _tickets.pop(tid, None)
    if not ticket:
        return None
    if ticket.expired:
        return None
    return ticket


def _cleanup():
    expired = [k for k, v in _tickets.items() if v.expired]
    for k in expired:
        _tickets.pop(k, None)
