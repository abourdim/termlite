"""
TermLite v3 — Pulse Auto-Probes
Scheduled background probes: ping, port, HTTP, TLS expiry.
Feeds into metrics + timeline automatically.
"""
import asyncio
import ssl
import time
import logging
from dataclasses import dataclass, field
from backend.pulse import metrics
from backend.pulse.timeline import timeline
from backend.store import JsonStore

logger = logging.getLogger("termlite.probes")
_probes_store = JsonStore("probes")
_tasks: dict[int, asyncio.Task] = {}


@dataclass
class ProbeResult:
    probe_id: int
    host: str
    probe_type: str
    success: bool
    value: float
    detail: str = ""
    ts: float = field(default_factory=time.time)


async def probe_tcp(host: str, port: int, timeout: float = 5.0) -> ProbeResult:
    t0 = time.time()
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        latency = (time.time() - t0) * 1000
        writer.close()
        await writer.wait_closed()
        return ProbeResult(0, host, "tcp", True, latency, f"port {port} open")
    except Exception as e:
        return ProbeResult(0, host, "tcp", False, 0, str(e))


async def probe_http(host: str, port: int = 80, timeout: float = 10.0) -> ProbeResult:
    t0 = time.time()
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )
        writer.write(f"HEAD / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        data = await asyncio.wait_for(reader.read(1024), timeout=5)
        latency = (time.time() - t0) * 1000
        status_line = data.decode("utf-8", errors="replace").split("\r\n")[0]
        writer.close()
        await writer.wait_closed()
        ok = "200" in status_line or "301" in status_line or "302" in status_line
        return ProbeResult(0, host, "http", ok, latency, status_line[:100])
    except Exception as e:
        return ProbeResult(0, host, "http", False, (time.time() - t0) * 1000, str(e))


async def probe_tls_expiry(host: str, port: int = 443, timeout: float = 5.0) -> ProbeResult:
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ctx), timeout=timeout
        )
        ssl_obj = writer.get_extra_info("ssl_object")
        cert = ssl_obj.getpeercert(binary_form=False) if ssl_obj else None
        writer.close()
        await writer.wait_closed()
        if cert and "notAfter" in cert:
            from email.utils import parsedate_to_datetime
            expiry = parsedate_to_datetime(cert["notAfter"]).timestamp()
            days_left = (expiry - time.time()) / 86400
            return ProbeResult(0, host, "tls_expiry", days_left > 0, days_left,
                                f"expires in {int(days_left)} days")
        return ProbeResult(0, host, "tls_expiry", False, 0, "no cert")
    except Exception as e:
        return ProbeResult(0, host, "tls_expiry", False, 0, str(e))


PROBE_FUNCS = {
    "tcp": probe_tcp,
    "http": probe_http,
    "tls_expiry": probe_tls_expiry,
}


async def run_probe(probe_config: dict) -> ProbeResult:
    ptype = probe_config.get("type", "tcp")
    host = probe_config["host"]
    port = probe_config.get("port", 80)
    func = PROBE_FUNCS.get(ptype, probe_tcp)

    if ptype == "tls_expiry":
        result = await func(host, port)
    elif ptype == "http":
        result = await func(host, port)
    else:
        result = await func(host, port)

    result.probe_id = probe_config.get("id", 0)

    # Record to metrics
    metric_name = f"{ptype}_{'latency' if result.success else 'fail'}"
    metrics.record(host, metric_name, result.value)

    # Alert on failure
    if not result.success:
        timeline.add(f"probe.{ptype}.fail", host=host,
                      detail=result.detail, severity="warning")
    elif ptype == "tls_expiry" and result.value < 30:
        timeline.add("probe.tls_expiry.warning", host=host,
                      detail=f"{int(result.value)} days left", severity="warning")

    return result


async def _probe_loop(probe_id: int):
    """Background loop for a single probe."""
    while True:
        config = _probes_store.get(probe_id)
        if not config or not config.get("enabled", True):
            break
        try:
            await run_probe(config)
        except Exception as e:
            logger.error(f"Probe {probe_id} error: {e}")
        interval = config.get("interval", 60)
        await asyncio.sleep(interval)


def schedule_probe(probe_id: int):
    if probe_id in _tasks:
        _tasks[probe_id].cancel()
    _tasks[probe_id] = asyncio.create_task(_probe_loop(probe_id))


def cancel_probe(probe_id: int):
    task = _tasks.pop(probe_id, None)
    if task:
        task.cancel()


def start_all_probes():
    for probe in _probes_store.all():
        if probe.get("enabled", True):
            schedule_probe(probe["id"])


def stop_all_probes():
    for pid, task in _tasks.items():
        task.cancel()
    _tasks.clear()
