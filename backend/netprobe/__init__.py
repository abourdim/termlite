"""
TermLite — NetProbe v2
Async TCP scanner, banner grab, OS fingerprint, scan history, diff.
"""
import asyncio
import time
import ipaddress
import socket
import logging
from dataclasses import dataclass, field

logger = logging.getLogger("termlite.netprobe")

COMMON_PORTS = {
    21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "dns",
    80: "http", 110: "pop3", 143: "imap", 443: "https", 445: "smb",
    993: "imaps", 995: "pop3s", 3306: "mysql", 3389: "rdp",
    5432: "postgres", 5900: "vnc", 6379: "redis", 8080: "http-alt",
    8443: "https-alt", 27017: "mongodb",
}

TOP_20 = [21, 22, 23, 25, 53, 80, 110, 143, 443, 445,
          993, 995, 3306, 3389, 5432, 5900, 6379, 8080, 8443, 27017]

TOP_100 = sorted(set(TOP_20 + [
    20, 26, 37, 49, 69, 79, 81, 88, 106, 111, 113, 119, 135, 139,
    161, 162, 179, 389, 427, 465, 500, 514, 515, 520, 548, 554,
    587, 631, 636, 873, 902, 990, 1080, 1099, 1433, 1521,
    1723, 2049, 2222, 3000, 3128, 4443, 5000, 5001, 5060,
    5222, 5601, 5672, 6000, 6443, 7001, 8000, 8008, 8081,
    8088, 8888, 9000, 9090, 9200, 9418, 10000, 11211, 27018,
]))

# Blocked targets
_BLOCKED_NETS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
]


def validate_target(host: str) -> str:
    """Validate scan target. Returns resolved IP or raises."""
    host = host.strip()
    if not host:
        raise ValueError("Empty host")
    if any(c in host for c in [";", "&", "|", "`", "$", "(", ")"]):
        raise ValueError("Invalid characters in host")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # Hostname — resolve
        try:
            ip = ipaddress.ip_address(socket.gethostbyname(host))
        except socket.gaierror:
            raise ValueError(f"Cannot resolve: {host}")
    for net in _BLOCKED_NETS:
        if ip in net:
            raise ValueError(f"Blocked target: {ip}")
    return str(ip)


@dataclass
class PortResult:
    port: int
    open: bool
    service: str = ""
    banner: str = ""
    latency_ms: float = 0.0


@dataclass
class ScanResult:
    host: str
    alive: bool = False
    ports: list[PortResult] = field(default_factory=list)
    os_guess: str = ""
    scan_time: float = 0.0
    timestamp: float = field(default_factory=time.time)

    @property
    def open_ports(self):
        return [p for p in self.ports if p.open]

    def to_dict(self):
        return {
            "host": self.host, "alive": self.alive,
            "open_ports": [
                {"port": p.port, "service": p.service, "banner": p.banner,
                 "latency_ms": round(p.latency_ms, 1)} for p in self.open_ports
            ],
            "os_guess": self.os_guess,
            "scan_time_ms": round(self.scan_time * 1000, 1),
            "timestamp": self.timestamp,
        }


async def tcp_scan_port(host: str, port: int, timeout: float = 2.0) -> PortResult:
    t0 = time.time()
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        latency = (time.time() - t0) * 1000
        writer.close()
        await writer.wait_closed()
        return PortResult(port=port, open=True, service=COMMON_PORTS.get(port, ""),
                          latency_ms=latency)
    except (asyncio.TimeoutError, OSError, ConnectionRefusedError):
        return PortResult(port=port, open=False)


async def grab_banner(host: str, port: int, timeout: float = 2.0) -> str:
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        try:
            data = await asyncio.wait_for(reader.read(1024), timeout=1.5)
            banner = data.decode("utf-8", errors="replace").strip()[:200]
        except asyncio.TimeoutError:
            if port in (80, 8080, 8000, 8888):
                writer.write(b"HEAD / HTTP/1.0\r\nHost: check\r\n\r\n")
                await writer.drain()
                try:
                    data = await asyncio.wait_for(reader.read(1024), timeout=1.5)
                    banner = data.decode("utf-8", errors="replace").strip()[:200]
                except asyncio.TimeoutError:
                    banner = ""
            else:
                banner = ""
        writer.close()
        await writer.wait_closed()
        return banner
    except Exception:
        return ""


async def scan_host(host: str, ports: list[int] | None = None,
                    concurrency: int = 100, timeout: float = 2.0,
                    banners: bool = True) -> ScanResult:
    if ports is None:
        ports = TOP_20
    t0 = time.time()
    sem = asyncio.Semaphore(concurrency)

    async def _scan(p):
        async with sem:
            return await tcp_scan_port(host, p, timeout)

    results = await asyncio.gather(*[_scan(p) for p in ports])
    sr = ScanResult(host=host, scan_time=time.time() - t0)
    sr.ports = list(results)
    sr.alive = any(p.open for p in results)

    if banners and sr.alive:
        for pr in sr.open_ports:
            pr.banner = await grab_banner(host, pr.port, timeout=1.5)

    sr.os_guess = guess_os(sr)
    return sr


async def discover_hosts(subnet: str, timeout: float = 1.0,
                          concurrency: int = 50) -> list[str]:
    sem = asyncio.Semaphore(concurrency)
    alive = []

    async def _check(ip):
        async with sem:
            for port in [22, 80, 443]:
                r = await tcp_scan_port(ip, port, timeout)
                if r.open:
                    alive.append(ip)
                    return

    base = subnet.rstrip(".")
    tasks = [_check(f"{base}.{i}") for i in range(1, 255)]
    await asyncio.gather(*tasks)
    return sorted(alive, key=lambda x: [int(o) for o in x.split(".")])


def guess_os(result: ScanResult) -> str:
    scores = {"linux": 0, "windows": 0, "macos": 0}
    for p in result.open_ports:
        bl = (p.banner or "").lower()
        if p.port == 22:
            scores["linux"] += 15
            if "ubuntu" in bl: scores["linux"] += 30
            elif "debian" in bl: scores["linux"] += 30
            elif "openssh" in bl: scores["linux"] += 10
        elif p.port == 3389: scores["windows"] += 40
        elif p.port == 445: scores["windows"] += 25
        elif p.port == 135: scores["windows"] += 20
        elif p.port == 548: scores["macos"] += 30
        if bl:
            if "microsoft" in bl or "windows" in bl: scores["windows"] += 20
            if "iis" in bl: scores["windows"] += 25
            if "apache" in bl or "nginx" in bl: scores["linux"] += 10
    best = max(scores, key=scores.get)
    conf = min(scores[best], 95)
    if conf < 10:
        return "unknown"
    names = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
    return f"{names.get(best, best)} ({conf}%)"


def diff_scans(old: dict, new: dict) -> dict:
    """Compare two scan results, return changes."""
    old_ports = {p["port"]: p for p in old.get("open_ports", [])}
    new_ports = {p["port"]: p for p in new.get("open_ports", [])}
    return {
        "host": new.get("host", old.get("host", "")),
        "new_ports": [new_ports[p] for p in new_ports if p not in old_ports],
        "closed_ports": [old_ports[p] for p in old_ports if p not in new_ports],
        "unchanged": [new_ports[p] for p in new_ports if p in old_ports],
        "os_changed": old.get("os_guess") != new.get("os_guess"),
        "old_os": old.get("os_guess", ""),
        "new_os": new.get("os_guess", ""),
    }


def parse_ports(spec: str) -> list[int]:
    spec = spec.strip().lower()
    if spec == "top20": return TOP_20
    if spec == "top100": return TOP_100
    ports = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            ports.extend(range(int(lo), int(hi) + 1))
        else:
            ports.append(int(part))
    return sorted(set(p for p in ports if 1 <= p <= 65535))


# ── Profiles ──

PROFILES = {
    "quick": {"label": "Quick", "ports": TOP_20, "timeout": 1.5, "banners": False},
    "standard": {"label": "Standard", "ports": TOP_100, "timeout": 2.0, "banners": True},
    "ssh_audit": {"label": "SSH Audit", "ports": [22, 2222, 2200, 222, 8022], "timeout": 3.0, "banners": True},
    "web": {"label": "Web", "ports": [80, 443, 8080, 8443, 8000, 8888, 3000, 5000, 9090], "timeout": 2.0, "banners": True},
    "database": {"label": "Databases", "ports": [3306, 5432, 1433, 1521, 27017, 6379, 9200, 5984], "timeout": 2.0, "banners": True},
}
