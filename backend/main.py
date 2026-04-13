"""TermLite v1.1"""
import asyncio, time, logging
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from backend.errors import TermLiteError
from backend.routers import sessions, ssh, sftp, vnc, scan, auth_router, pulse, honeypot, mux
from backend.routers.features import router as features_router
from backend.sharing import router as share_router

_start = time.time()
FRONTEND = Path(__file__).parent.parent / "frontend"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.getLogger("termlite").info("TermLite v1.1 starting")
    from backend.pulse.probes import start_all_probes
    start_all_probes()
    async def _cleanup():
        from backend.auth import cleanup_expired
        from backend.reconnect import cleanup_expired as cleanup_held
        while True:
            await asyncio.sleep(60)
            cleanup_expired()
            await sftp._cleanup_cache()
            await cleanup_held()
    task = asyncio.create_task(_cleanup())
    yield
    task.cancel()
    from backend.pulse.probes import stop_all_probes
    stop_all_probes()

app = FastAPI(title="TermLite", version="1.1", lifespan=lifespan)

@app.exception_handler(TermLiteError)
async def termlite_error_handler(request: Request, exc: TermLiteError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})

for r in [sessions, ssh, sftp, vnc, scan, auth_router, pulse, honeypot, mux]:
    app.include_router(r.router)
app.include_router(share_router)
app.include_router(features_router)

if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")

@app.get("/")
async def index():
    f = FRONTEND / "index.html"
    return FileResponse(str(f)) if f.exists() else {"msg": "TermLite v1.1"}

@app.get("/manifest.json")
async def manifest():
    f = FRONTEND / "manifest.json"
    if f.exists():
        return FileResponse(str(f), media_type="application/manifest+json")
    return JSONResponse(status_code=404, content={"error": "not found"})

@app.get("/sw.js")
async def service_worker():
    f = FRONTEND / "sw.js"
    if f.exists():
        return FileResponse(str(f), media_type="application/javascript")
    return JSONResponse(status_code=404, content={"error": "not found"})

@app.get("/favicon.ico")
async def favicon():
    f = FRONTEND / "favicon.ico"
    if f.exists():
        return FileResponse(str(f))
    return JSONResponse(status_code=204, content=None)

@app.get("/api/timeline")
async def timeline_compat(n: int = 50, severity: str = ""):
    from backend.pulse.timeline import timeline
    events = timeline.recent(n)
    if severity:
        events = [e for e in events if e.get("severity") == severity]
    return {"events": events}

@app.get("/health")
async def health():
    from backend.reconnect import list_held
    from backend.sharing import _shares
    return {"status": "ok", "version": "1.1", "uptime": round(time.time() - _start, 1),
            "held_sessions": len(list_held()),
            "active_shares": len([s for s in _shares.values() if not s.expired])}
