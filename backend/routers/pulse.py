"""
TermLite — Pulse Router v2
Metrics + timeline REST API.
"""
from fastapi import APIRouter
from pydantic import BaseModel
from backend.pulse import metrics
from backend.pulse.timeline import timeline

router = APIRouter(prefix="/api/pulse", tags=["pulse"])


class MetricIn(BaseModel):
    host: str
    metric: str
    value: float
    tags: dict | None = None

class MetricQuery(BaseModel):
    host: str = ""
    metric: str = ""
    since: float = 0
    until: float = 0
    limit: int = 500

class TimelineIn(BaseModel):
    event_type: str
    host: str = ""
    detail: str = ""
    severity: str = "info"
    tags: dict | None = None

class TimelineQuery(BaseModel):
    host: str = ""
    event_type: str = ""
    severity: str = ""
    since: float = 0
    until: float = 0
    limit: int = 200

class AnomalyQuery(BaseModel):
    host: str
    metric: str
    window: int = 50
    threshold: float = 2.5


@router.post("/metrics")
async def record(m: MetricIn):
    metrics.record(m.host, m.metric, m.value, m.tags)
    return {"ok": True}

@router.post("/metrics/query")
async def query_metrics(q: MetricQuery):
    return {"data": metrics.query(q.host, q.metric, q.since, q.until, q.limit)}

@router.get("/metrics/hosts")
async def list_hosts():
    return {"hosts": metrics.hosts()}

@router.get("/metrics/summary/{host}/{metric}")
async def metric_summary(host: str, metric: str, since: float = 0):
    return metrics.summary(host, metric, since)

@router.post("/metrics/anomalies")
async def anomalies(q: AnomalyQuery):
    return {"anomalies": metrics.detect_anomalies(q.host, q.metric, q.window, q.threshold)}


@router.post("/timeline")
async def add_event(e: TimelineIn):
    return timeline.add(e.event_type, e.host, e.detail, e.severity, e.tags)

@router.post("/timeline/query")
async def query_timeline(q: TimelineQuery):
    return {"events": timeline.query(q.host, q.event_type, q.severity, q.since, q.until, q.limit)}

@router.get("/timeline/recent")
async def recent_events(n: int = 50):
    return {"events": timeline.recent(n)}

@router.get("/timeline/correlate/{ts}")
async def correlate(ts: float, window: float = 60):
    return {"events": timeline.correlate(ts, window)}

@router.get("/timeline/host/{host}")
async def host_summary(host: str):
    return timeline.host_summary(host)

@router.get("/timeline/export")
async def export(host: str = "", since: float = 0):
    return {"data": timeline.export_json(host, since)}


# ── Probes ──

from backend.pulse.probes import (
    run_probe, schedule_probe, cancel_probe,
    start_all_probes, stop_all_probes, _probes_store, PROBE_FUNCS
)


class ProbeConfig(BaseModel):
    host: str
    type: str = "tcp"  # tcp, http, tls_expiry
    port: int = 80
    interval: int = 60  # seconds
    enabled: bool = True


@router.post("/probes")
async def create_probe(p: ProbeConfig):
    item = _probes_store.add(p.model_dump())
    schedule_probe(item["id"])
    return item


@router.get("/probes")
async def list_probes():
    return {"probes": _probes_store.all()}


@router.delete("/probes/{pid}")
async def delete_probe(pid: int):
    cancel_probe(pid)
    _probes_store.delete(pid)
    return {"deleted": pid}


@router.post("/probes/{pid}/run")
async def run_probe_now(pid: int):
    config = _probes_store.get(pid)
    if not config:
        from fastapi import HTTPException
        raise HTTPException(404)
    result = await run_probe(config)
    return {"success": result.success, "value": result.value, "detail": result.detail}


@router.get("/probes/types")
async def probe_types():
    return {"types": list(PROBE_FUNCS.keys())}
