"""
TermLite v5 — Feature Routers
All v4/v5 endpoints in one module.
"""
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from backend.auth import require_auth

router = APIRouter(tags=["v5"])

# ── Copilot ──

class CopilotRequest(BaseModel):
    question: str
    last_commands: list[str] = []
    last_output: str = ""
    cwd: str = ""
    host: str = ""
    user: str = ""

class CopilotConfig(BaseModel):
    endpoint: str = ""
    api_key: str = ""
    model: str = "gpt-3.5-turbo"

@router.post("/api/copilot/ask")
async def copilot_ask(req: CopilotRequest):
    from backend.copilot import get_suggestion, CopilotContext
    ctx = CopilotContext(last_commands=req.last_commands, last_output=req.last_output,
                         cwd=req.cwd, host=req.host, user=req.user)
    return await get_suggestion(req.question, ctx)

@router.get("/api/copilot/history")
async def copilot_history(n: int = 20):
    from backend.copilot import get_history
    return {"history": get_history(n)}

@router.post("/api/copilot/config")
async def copilot_configure(cfg: CopilotConfig, token: str = Depends(require_auth)):
    from backend.copilot import _config
    for key in ["endpoint", "api_key", "model"]:
        val = getattr(cfg, key)
        existing = _config.find(key=key)
        if existing:
            _config.update(existing[0]["id"], {"value": val})
        else:
            _config.add({"key": key, "value": val})
    return {"configured": True}

# ── Topology ──

@router.get("/api/topology")
async def get_topology():
    from backend.netprobe.topology import build_topology, load_layout
    from backend.store import JsonStore
    history = JsonStore("scan_history")
    scans = history.all()[-50:]
    saved = load_layout("default")
    if saved:
        return saved
    return build_topology(scans)

@router.get("/api/topology/svg")
async def get_topology_svg():
    from backend.netprobe.topology import build_topology, generate_svg
    from backend.store import JsonStore
    history = JsonStore("scan_history")
    scans = history.all()[-50:]
    topo = build_topology(scans)
    svg = generate_svg(topo)
    return Response(content=svg, media_type="image/svg+xml")

# ── Rotation ──

class RotateRequest(BaseModel):
    host: str
    port: int = 22
    username: str
    old_password: str
    new_password: str = ""
    sudo: bool = False

@router.post("/api/rotate")
async def rotate_cred(req: RotateRequest, token: str = Depends(require_auth)):
    from backend.rotation import rotate_password
    return await rotate_password(req.host, req.port, req.username,
                                  req.old_password, req.new_password, req.sudo)

@router.get("/api/rotate/history")
async def rotation_history(n: int = 50, host: str = ""):
    from backend.rotation import get_rotation_history
    return {"history": get_rotation_history(n, host)}

# ── Recordings ──

@router.get("/api/recordings")
async def list_recordings(n: int = 50):
    from backend.recordings import list_recordings
    return {"recordings": list_recordings(n)}

@router.get("/api/recordings/{rec_id}")
async def get_recording(rec_id: str):
    from backend.recordings import get_recording
    events = get_recording(rec_id)
    if not events:
        raise HTTPException(404, "Recording not found")
    return {"events": events}

@router.get("/api/recordings/{rec_id}/player")
async def recording_player(rec_id: str):
    from backend.recordings import export_html
    html = export_html(rec_id)
    return HTMLResponse(content=html)

@router.delete("/api/recordings/{rec_id}")
async def delete_recording(rec_id: str):
    from backend.recordings import delete_recording
    return {"deleted": delete_recording(rec_id)}

# ── Annotations ──

class AnnotationRequest(BaseModel):
    target_type: str = "host"
    target_id: str = ""
    text: str
    author: str = "admin"
    tags: list[str] = []

@router.post("/api/annotations")
async def create_annotation(req: AnnotationRequest):
    from backend.annotations import add_annotation
    return add_annotation(req.target_type, req.target_id, req.text, req.author, req.tags)

@router.get("/api/annotations")
async def get_annotations(target_type: str = "", target_id: str = "", search: str = ""):
    from backend.annotations import get_annotations
    return {"annotations": get_annotations(target_type, target_id, search)}

@router.delete("/api/annotations/{ann_id}")
async def delete_annotation(ann_id: int):
    from backend.annotations import delete_annotation
    return {"deleted": delete_annotation(ann_id)}

# ── Workflows ──

class WorkflowCreate(BaseModel):
    name: str
    actions: list[dict]
    context: dict = {}
    schedule: int = 0  # 0 = manual, >0 = interval seconds

@router.post("/api/workflows")
async def create_workflow(wf: WorkflowCreate):
    from backend.workflows import _workflows
    return _workflows.add(wf.model_dump())

@router.get("/api/workflows")
async def list_workflows():
    from backend.workflows import list_workflows
    return {"workflows": list_workflows()}

@router.post("/api/workflows/{wf_id}/run")
async def run_workflow(wf_id: int):
    from backend.workflows import run_workflow
    return await run_workflow(wf_id)

@router.post("/api/workflows/{wf_id}/schedule")
async def schedule_wf(wf_id: int):
    from backend.workflows import schedule_workflow
    schedule_workflow(wf_id)
    return {"scheduled": True}

@router.delete("/api/workflows/{wf_id}")
async def delete_workflow(wf_id: int):
    from backend.workflows import _workflows, cancel_workflow
    cancel_workflow(wf_id)
    return {"deleted": _workflows.delete(wf_id)}

@router.get("/api/workflows/actions")
async def workflow_actions():
    from backend.workflows import ACTIONS
    return {"actions": ACTIONS}

@router.get("/api/workflows/runs")
async def workflow_runs(wf_id: int = None, n: int = 20):
    from backend.workflows import get_runs
    return {"runs": get_runs(wf_id, n)}

# ── Themes ──

class ThemeRequest(BaseModel):
    preset: str = ""
    custom: dict = None

@router.get("/api/themes")
async def get_theme():
    from backend.themes import get_theme
    return get_theme()

@router.post("/api/themes")
async def set_theme(req: ThemeRequest):
    from backend.themes import set_theme
    return set_theme(req.preset, req.custom)

@router.get("/api/themes/presets")
async def theme_presets():
    from backend.themes import list_presets
    return {"presets": list_presets()}

@router.get("/api/themes/css")
async def theme_css():
    from backend.themes import get_css_vars
    return Response(content=get_css_vars(), media_type="text/css")

# ── Crypto Transfer ──

class CryptoKeyRequest(BaseModel):
    passphrase: str = ""

@router.post("/api/crypto/generate-key")
async def gen_crypto_key():
    from backend.crypto_transfer import generate_key
    return {"key": generate_key()}

@router.post("/api/crypto/derive-key")
async def derive_key(req: CryptoKeyRequest):
    from backend.crypto_transfer import derive_key
    k, s = derive_key(req.passphrase)
    return {"key": k, "salt": s}

# ── DHCP ──

from backend.dhcp import _conf as _dhcp_conf

class DHCPConfigReq(BaseModel):
    pool_start: str = _dhcp_conf.get("pool_start", "192.168.100.100")
    pool_end: str = _dhcp_conf.get("pool_end", "192.168.100.200")
    subnet_mask: str = _dhcp_conf.get("subnet_mask", "255.255.255.0")
    gateway: str = _dhcp_conf.get("gateway", "192.168.100.1")
    dns: str = _dhcp_conf.get("dns", "8.8.8.8")
    domain: str = _dhcp_conf.get("domain", "termlite.local")
    lease_time: int = _dhcp_conf.get("lease_time", 3600)
    server_ip: str = _dhcp_conf.get("server_ip", "192.168.100.1")

class DHCPReservationReq(BaseModel):
    mac: str
    ip: str
    hostname: str = ""

@router.post("/api/dhcp/start")
async def dhcp_start(cfg: DHCPConfigReq = None):
    from backend.dhcp import start_dhcp
    result = await start_dhcp(cfg.model_dump() if cfg else None)
    if not result.get("ok"):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=500, content={"error": result.get("error", "DHCP start failed")})
    return {"started": True}

@router.post("/api/dhcp/stop")
async def dhcp_stop():
    from backend.dhcp import stop_dhcp
    await stop_dhcp()
    return {"stopped": True}

@router.get("/api/dhcp/status")
async def dhcp_status():
    from backend.dhcp import get_dhcp_status
    return get_dhcp_status()

@router.get("/api/dhcp/leases")
async def dhcp_leases():
    from backend.dhcp import get_leases
    return {"leases": get_leases()}

@router.post("/api/dhcp/config")
async def dhcp_save_config(cfg: DHCPConfigReq):
    from backend.dhcp import save_dhcp_conf
    data = cfg.model_dump()
    if save_dhcp_conf(data):
        return {"saved": True}
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=500, content={"error": "Failed to save config"})

@router.get("/api/dhcp/log")
async def dhcp_log(n: int = 100):
    from backend.dhcp import get_dhcp_log
    return {"entries": get_dhcp_log(n)}

@router.delete("/api/dhcp/log")
async def dhcp_clear_log():
    from backend.dhcp import clear_dhcp_log
    clear_dhcp_log()
    return {"cleared": True}

@router.get("/api/dhcp/interfaces")
async def dhcp_interfaces():
    from backend.dhcp import list_interfaces
    return {"interfaces": list_interfaces()}

@router.get("/api/dhcp/reservations")
async def dhcp_reservations():
    from backend.dhcp import get_reservations
    return {"reservations": get_reservations()}

@router.post("/api/dhcp/reservations")
async def dhcp_add_reservation(req: DHCPReservationReq):
    from backend.dhcp import add_reservation
    try:
        r = add_reservation(req.mac, req.ip, req.hostname)
        return r
    except ValueError as e:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=400, content={"error": str(e)})

@router.delete("/api/dhcp/reservations/{mac:path}")
async def dhcp_delete_reservation(mac: str):
    from backend.dhcp import delete_reservation
    if delete_reservation(mac):
        return {"deleted": True}
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=404, content={"error": "Reservation not found"})

@router.get("/api/dhcp/frames")
async def dhcp_frames():
    from backend.dhcp import get_frames
    return {"frames": get_frames()}

@router.delete("/api/dhcp/frames")
async def dhcp_clear_frames():
    from backend.dhcp import clear_frames
    clear_frames()
    return {"cleared": True}
