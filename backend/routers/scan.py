"""
TermLite — Scan Router v2
With scan history, diff engine, TLS check, target validation.
"""
import asyncio
import ssl
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from backend.netprobe import (
    scan_host, discover_hosts, parse_ports, validate_target,
    PROFILES, diff_scans, guess_os
)
from backend.netprobe.reports import generate_report
from backend.store import JsonStore
from backend.audit import log_event

router = APIRouter(prefix="/api/scan", tags=["netprobe"])
_history = JsonStore("scan_history")


class ScanRequest(BaseModel):
    host: str
    ports: str = "top20"
    timeout: float = 2.0
    banners: bool = True


class ProfileScanRequest(BaseModel):
    host: str
    profile: str = "standard"


class DiscoverRequest(BaseModel):
    subnet: str
    timeout: float = 1.0


class TlsRequest(BaseModel):
    host: str
    port: int = 443


@router.post("/host")
async def scan(req: ScanRequest):
    try:
        ip = validate_target(req.host)
        ports = parse_ports(req.ports)
        result = await scan_host(ip, ports, timeout=req.timeout, banners=req.banners)
        d = result.to_dict()
        d["original_host"] = req.host
        _history.add(d)
        log_event("scan.host", f"{req.host} → {len(result.open_ports)} open")
        return d
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/profile")
async def scan_with_profile(req: ProfileScanRequest):
    try:
        ip = validate_target(req.host)
        p = PROFILES.get(req.profile, PROFILES["standard"])
        result = await scan_host(ip, p["ports"], timeout=p["timeout"], banners=p["banners"])
        d = result.to_dict()
        d["original_host"] = req.host
        d["profile"] = req.profile
        _history.add(d)
        log_event("scan.profile", f"{req.host} ({req.profile}) → {len(result.open_ports)} open")
        return d
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(400, str(e))


@router.get("/profiles")
async def list_profiles():
    return {k: {"label": v["label"], "port_count": len(v["ports"])} for k, v in PROFILES.items()}


@router.post("/discover")
async def discover(req: DiscoverRequest):
    try:
        hosts = await discover_hosts(req.subnet, timeout=req.timeout)
        log_event("scan.discover", f"{req.subnet}.0/24 → {len(hosts)} alive")
        return {"subnet": req.subnet, "alive": hosts, "count": len(hosts)}
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/tls")
async def tls_check(req: TlsRequest):
    try:
        ip = validate_target(req.host)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(ip, req.port, ssl=ctx), timeout=5
        )
        ssl_obj = writer.get_extra_info("ssl_object")
        info = {"host": req.host, "port": req.port, "version": ssl_obj.version() if ssl_obj else "unknown"}
        if ssl_obj:
            info["cipher"] = ssl_obj.cipher()
            cert = ssl_obj.getpeercert(binary_form=False)
            if cert:
                info["subject"] = str(cert.get("subject", ""))
                info["issuer"] = str(cert.get("issuer", ""))
                info["not_after"] = cert.get("notAfter", "")
        writer.close()
        await writer.wait_closed()
        return info
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        return {"host": req.host, "port": req.port, "error": str(e)}


@router.get("/history")
async def scan_history(host: str = "", limit: int = 50):
    all_scans = _history.all()
    if host:
        all_scans = [s for s in all_scans if s.get("host") == host or s.get("original_host") == host]
    return {"scans": all_scans[-limit:]}


@router.get("/diff/{scan_id_old}/{scan_id_new}")
async def scan_diff(scan_id_old: int, scan_id_new: int):
    old = _history.get(scan_id_old)
    new = _history.get(scan_id_new)
    if not old or not new:
        raise HTTPException(404, "Scan not found")
    return diff_scans(old, new)


@router.get("/report/{scan_id}")
async def scan_report(scan_id: int):
    """Generate standalone HTML report for a scan."""
    scan = _history.get(scan_id)
    if not scan:
        raise HTTPException(404, "Scan not found")
    # Try to find a previous scan of same host for diff
    all_scans = _history.find(host=scan.get("host", ""))
    diff = None
    prev = [s for s in all_scans if s["id"] < scan_id]
    if prev:
        diff = diff_scans(prev[-1], scan)
    html = generate_report(scan, diff)
    return HTMLResponse(content=html)
