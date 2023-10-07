"""
TermLite v3 — Honeypot Router
Start/stop honeypot, view captured credentials.
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from backend.honeypot import start_honeypot, stop_honeypot, get_stats, get_logs
from backend.auth import require_auth

router = APIRouter(prefix="/api/honeypot", tags=["honeypot"])


class HoneypotConfig(BaseModel):
    port: int = 2222


@router.post("/start")
async def start(config: HoneypotConfig, token: str = Depends(require_auth)):
    ok = await start_honeypot(port=config.port)
    return {"started": ok, "port": config.port}


@router.post("/stop")
async def stop(token: str = Depends(require_auth)):
    await stop_honeypot()
    return {"stopped": True}


@router.get("/stats")
async def stats(token: str = Depends(require_auth)):
    return get_stats()


@router.get("/logs")
async def logs(n: int = 100, token: str = Depends(require_auth)):
    return {"entries": get_logs(n)}
