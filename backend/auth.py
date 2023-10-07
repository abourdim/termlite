"""
TermLite — Auth v2
Token sessions, rate limiting, auth dependency.
"""
import secrets
import time
import hashlib
from collections import defaultdict
from fastapi import Request, WebSocket
from backend.errors import AuthError, RateLimitError

TOKEN_TTL = 3600
_tokens: dict[str, float] = {}  # token_hash → expiry


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token() -> str:
    token = secrets.token_urlsafe(32)
    _tokens[_hash(token)] = time.time() + TOKEN_TTL
    return token


def validate_token(token: str) -> bool:
    if not token:
        return False
    h = _hash(token)
    exp = _tokens.get(h)
    if not exp:
        return False
    if time.time() > exp:
        _tokens.pop(h, None)
        return False
    _tokens[h] = time.time() + TOKEN_TTL  # Refresh
    return True


def revoke_token(token: str):
    _tokens.pop(_hash(token), None)


def cleanup_expired():
    now = time.time()
    for h in [h for h, exp in _tokens.items() if now > exp]:
        _tokens.pop(h, None)


# ── Rate Limiter ──

class RateLimiter:
    def __init__(self, max_requests: int = 60, window: int = 60):
        self.max = max_requests
        self.window = window
        self._hits: dict[str, list[float]] = defaultdict(list)

    def check(self, key: str) -> bool:
        now = time.time()
        cutoff = now - self.window
        self._hits[key] = [t for t in self._hits[key] if t > cutoff]
        if len(self._hits[key]) >= self.max:
            return False
        self._hits[key].append(now)
        return True

    def remaining(self, key: str) -> int:
        now = time.time()
        cutoff = now - self.window
        recent = [t for t in self._hits[key] if t > cutoff]
        return max(0, self.max - len(recent))


rate_limiter = RateLimiter(max_requests=60, window=60)
auth_rate_limiter = RateLimiter(max_requests=10, window=300)  # 10 attempts per 5min


# ── Dependencies ──

def get_client_ip(request: Request) -> str:
    return request.headers.get("X-Forwarded-For", request.client.host if request.client else "unknown").split(",")[0].strip()


def require_auth(request: Request) -> str:
    """FastAPI dependency: require valid auth token. Returns token."""
    token = request.headers.get("X-Auth-Token", "")
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
    if not token:
        token = request.cookies.get("termlite_token", "")
    if not validate_token(token):
        raise AuthError("Invalid or expired token")
    return token


def require_rate_limit(request: Request):
    ip = get_client_ip(request)
    if not rate_limiter.check(ip):
        raise RateLimitError()


def get_ws_token(ws: WebSocket) -> str:
    """Extract and validate token from WebSocket (header or query param)."""
    token = ws.headers.get("X-Auth-Token", "")
    if not token:
        token = ws.query_params.get("token", "")
    if not token:
        for cookie in ws.headers.get("cookie", "").split(";"):
            cookie = cookie.strip()
            if cookie.startswith("termlite_token="):
                token = cookie.split("=", 1)[1]
                break
    return token
