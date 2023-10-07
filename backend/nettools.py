"""
TermLite — Network Tools
Ping graph, traceroute map, MTU discovery, bandwidth estimation, Wake-on-LAN.
"""
import asyncio
import socket
import struct
import time
import logging
import subprocess
import re
from dataclasses import dataclass, field
from backend.store import AppendLog

logger = logging.getLogger("termlite.nettools")
_nettools_log = AppendLog("nettools", max_lines=10000)


@dataclass
class PingResult:
    host: str
    seq: int
    rtt_ms: float
    ttl: int
    success: bool
    ts: float = 0.0

    def __post_init__(self):
        if not self.ts:
            self.ts = time.time()


@dataclass
class TraceHop:
    hop: int
    host: str
    ip: str
    rtt_ms: list[float] = field(default_factory=list)
    asn: str = ""
    geo: str = ""


@dataclass
class MTUResult:
    host: str
    mtu: int
    tested_sizes: list[int] = field(default_factory=list)


async def ping_series(host: str, count: int = 20, interval: float = 0.5) -> list[PingResult]:
    """Run a series of pings and return results for graphing."""
    results = []
    for seq in range(count):
        start = time.time()
        try:
            proc = await asyncio.create_subprocess_exec(
                "ping", "-c", "1", "-W", "2", host,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            output = stdout.decode("utf-8", errors="replace")

            rtt_match = re.search(r"time[=<](\d+\.?\d*)", output)
            ttl_match = re.search(r"ttl=(\d+)", output)

            if rtt_match and proc.returncode == 0:
                results.append(PingResult(
                    host=host, seq=seq,
                    rtt_ms=float(rtt_match.group(1)),
                    ttl=int(ttl_match.group(1)) if ttl_match else 0,
                    success=True
                ))
            else:
                results.append(PingResult(host=host, seq=seq, rtt_ms=0, ttl=0, success=False))
        except (asyncio.TimeoutError, Exception):
            results.append(PingResult(host=host, seq=seq, rtt_ms=0, ttl=0, success=False))

        if seq < count - 1:
            await asyncio.sleep(interval)

    _nettools_log.append({"tool": "ping", "host": host, "count": count,
                          "loss": sum(1 for r in results if not r.success),
                          "avg_rtt": _avg([r.rtt_ms for r in results if r.success]),
                          "ts": time.time()})
    return results


def ping_stats(results: list[PingResult]) -> dict:
    """Calculate statistics from ping results."""
    rtts = [r.rtt_ms for r in results if r.success]
    total = len(results)
    lost = sum(1 for r in results if not r.success)

    if not rtts:
        return {"min": 0, "max": 0, "avg": 0, "jitter": 0,
                "loss_pct": 100.0, "total": total, "lost": lost}

    avg = sum(rtts) / len(rtts)
    jitter = sum(abs(rtts[i] - rtts[i-1]) for i in range(1, len(rtts))) / max(len(rtts)-1, 1)

    return {
        "min": round(min(rtts), 2),
        "max": round(max(rtts), 2),
        "avg": round(avg, 2),
        "jitter": round(jitter, 2),
        "loss_pct": round(lost / total * 100, 1) if total else 0,
        "total": total,
        "lost": lost,
    }


async def traceroute(host: str, max_hops: int = 30) -> list[TraceHop]:
    """Run traceroute to host."""
    hops = []
    try:
        proc = await asyncio.create_subprocess_exec(
            "traceroute", "-n", "-m", str(max_hops), "-w", "2", host,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
        output = stdout.decode("utf-8", errors="replace")

        for line in output.strip().split("\n")[1:]:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if not parts:
                continue
            try:
                hop_num = int(parts[0])
            except ValueError:
                continue

            if "*" in parts[1:4]:
                hops.append(TraceHop(hop=hop_num, host="*", ip="*"))
            else:
                ip = parts[1] if len(parts) > 1 else "*"
                rtts = []
                for p in parts[2:]:
                    try:
                        rtts.append(float(p))
                    except ValueError:
                        continue
                hops.append(TraceHop(hop=hop_num, host=ip, ip=ip, rtt_ms=rtts))

    except FileNotFoundError:
        # traceroute not installed, try tracepath
        try:
            proc = await asyncio.create_subprocess_exec(
                "tracepath", "-n", host,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
            output = stdout.decode("utf-8", errors="replace")
            for line in output.strip().split("\n"):
                parts = line.strip().split()
                if len(parts) >= 2 and parts[0].endswith(":"):
                    try:
                        hop_num = int(parts[0].rstrip(":?"))
                        ip = parts[1]
                        hops.append(TraceHop(hop=hop_num, host=ip, ip=ip))
                    except ValueError:
                        continue
        except (FileNotFoundError, asyncio.TimeoutError):
            hops.append(TraceHop(hop=1, host="traceroute unavailable", ip=""))
    except asyncio.TimeoutError:
        pass

    _nettools_log.append({"tool": "traceroute", "host": host, "hops": len(hops), "ts": time.time()})
    return hops


async def discover_mtu(host: str, low: int = 500, high: int = 1500) -> MTUResult:
    """Binary search for path MTU using ping with DF bit."""
    tested = []
    best_mtu = low

    while low <= high:
        mid = (low + high) // 2
        tested.append(mid)
        try:
            proc = await asyncio.create_subprocess_exec(
                "ping", "-c", "1", "-W", "2", "-M", "do", "-s", str(mid), host,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await asyncio.wait_for(proc.communicate(), timeout=5)

            if proc.returncode == 0:
                best_mtu = mid
                low = mid + 1
            else:
                high = mid - 1
        except (asyncio.TimeoutError, FileNotFoundError):
            high = mid - 1

    # Add IP + ICMP header overhead (28 bytes)
    final_mtu = best_mtu + 28

    _nettools_log.append({"tool": "mtu", "host": host, "mtu": final_mtu, "ts": time.time()})
    return MTUResult(host=host, mtu=final_mtu, tested_sizes=tested)


async def estimate_bandwidth(host: str, port: int = 22, duration: float = 2.0) -> dict:
    """Estimate bandwidth by measuring TCP throughput to an open port."""
    result = {"host": host, "port": port, "bandwidth_mbps": 0, "latency_ms": 0, "error": ""}

    try:
        start = time.time()
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=5
        )
        connect_time = time.time() - start
        result["latency_ms"] = round(connect_time * 1000, 2)

        # Read whatever the service sends (banner)
        data = b""
        try:
            data = await asyncio.wait_for(reader.read(8192), timeout=2)
        except asyncio.TimeoutError:
            pass

        bytes_received = len(data)
        elapsed = max(time.time() - start - connect_time, 0.001)
        result["bandwidth_mbps"] = round((bytes_received * 8) / (elapsed * 1_000_000), 3)
        result["bytes_received"] = bytes_received

        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

    except Exception as e:
        result["error"] = str(e)[:200]

    _nettools_log.append({"tool": "bandwidth", **result, "ts": time.time()})
    return result


def wake_on_lan(mac_address: str, broadcast: str = "255.255.255.255", port: int = 9) -> dict:
    """Send Wake-on-LAN magic packet."""
    mac = mac_address.replace(":", "").replace("-", "").replace(".", "")
    if len(mac) != 12:
        return {"success": False, "error": "Invalid MAC address", "mac": mac_address}

    try:
        mac_bytes = bytes.fromhex(mac)
    except ValueError:
        return {"success": False, "error": "Invalid MAC hex", "mac": mac_address}

    # Magic packet: 6x FF + 16x MAC
    magic = b"\xff" * 6 + mac_bytes * 16

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(magic, (broadcast, port))

        _nettools_log.append({"tool": "wol", "mac": mac_address, "success": True, "ts": time.time()})
        return {"success": True, "mac": mac_address, "broadcast": broadcast, "port": port}
    except Exception as e:
        return {"success": False, "error": str(e), "mac": mac_address}


def get_nettools_history(n: int = 50, tool: str = "") -> list[dict]:
    if tool:
        return _nettools_log.read(n, tool=tool)
    return _nettools_log.read(n)


def _avg(values: list[float]) -> float:
    return round(sum(values) / len(values), 2) if values else 0
