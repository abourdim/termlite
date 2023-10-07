"""
TermLite v5 — Workflow Automator
Chain actions: scan → condition → SSH → run command → record metric → alert.
"""
import asyncio
import time
import json
import logging
from backend.store import JsonStore, AppendLog
from backend.pulse import metrics
from backend.pulse.timeline import timeline

logger = logging.getLogger("termlite.workflows")
_workflows = JsonStore("workflows")
_runs = AppendLog("workflow_runs", max_lines=50000)
_tasks: dict[int, asyncio.Task] = {}

ACTIONS = {
    "scan": "Scan a host with specified profile",
    "check_port": "Check if a specific port is open",
    "ssh_command": "Run a command via SSH",
    "record_metric": "Record a value to Pulse",
    "timeline_event": "Add a Timeline event",
    "wait": "Wait N seconds",
    "condition": "Branch based on previous result",
}


async def execute_action(action: dict, context: dict) -> dict:
    atype = action.get("type", "")
    params = action.get("params", {})
    result = {"action": atype, "success": False, "output": "", "ts": time.time()}
    try:
        if atype == "scan":
            from backend.netprobe import scan_host, parse_ports, validate_target
            host = params.get("host", context.get("host", ""))
            ports = parse_ports(params.get("ports", "top20"))
            validate_target(host)
            sr = await scan_host(host, ports)
            d = sr.to_dict()
            result["success"] = True
            result["output"] = d
            context["last_scan"] = d
            context["open_ports"] = [p["port"] for p in d.get("open_ports", [])]
        elif atype == "check_port":
            port = int(params.get("port", 22))
            result["success"] = port in context.get("open_ports", [])
            result["output"] = f"Port {port} {'open' if result['success'] else 'closed'}"
        elif atype == "ssh_command":
            import asyncssh
            host = params.get("host", context.get("host", ""))
            user = params.get("username", context.get("username", ""))
            pw = params.get("password", context.get("password", ""))
            cmd = params.get("command", "echo ok")
            conn = await asyncio.wait_for(
                asyncssh.connect(host, 22, username=user, password=pw, known_hosts=None), timeout=10)
            r = await conn.run(cmd, check=False, timeout=30)
            conn.close()
            result["success"] = r.returncode == 0
            result["output"] = (r.stdout or "")[:2000]
            context["last_output"] = result["output"]
            context["last_rc"] = r.returncode
        elif atype == "record_metric":
            host = params.get("host", context.get("host", ""))
            metric = params.get("metric", "custom")
            value = float(params.get("value", context.get("last_rc", 0)))
            metrics.record(host, metric, value)
            result["success"] = True
            result["output"] = f"{metric}={value}"
        elif atype == "timeline_event":
            etype = params.get("event_type", "workflow")
            detail = params.get("detail", "")
            try:
                detail = detail.format(**context)
            except Exception:
                pass
            timeline.add(etype, host=params.get("host", context.get("host", "")),
                          detail=detail, severity=params.get("severity", "info"))
            result["success"] = True
            result["output"] = f"Event: {etype}"
        elif atype == "wait":
            await asyncio.sleep(float(params.get("seconds", 5)))
            result["success"] = True
        elif atype == "condition":
            field = params.get("field", "last_rc")
            op = params.get("op", "==")
            val = params.get("value", "0")
            actual = str(context.get(field, ""))
            if op == "==":
                result["success"] = actual == str(val)
            elif op == "!=":
                result["success"] = actual != str(val)
            elif op == ">":
                result["success"] = float(actual) > float(val)
            elif op == "<":
                result["success"] = float(actual) < float(val)
            elif op == "contains":
                result["success"] = str(val) in actual
            result["output"] = f"{field} {op} {val} → {result['success']}"
    except Exception as e:
        result["output"] = str(e)[:500]
    return result


async def run_workflow(wf_id: int) -> dict:
    wf = _workflows.get(wf_id)
    if not wf:
        return {"error": "not found"}
    context = dict(wf.get("context", {}))
    actions = wf.get("actions", [])
    results = []
    for action in actions:
        r = await execute_action(action, context)
        results.append(r)
        if action.get("stop_on_fail") and not r["success"]:
            break
        if action.get("type") == "condition" and not r["success"]:
            skip = action.get("skip_on_false", 0)
            if skip:
                actions = actions[skip:]
    run = {"wf_id": wf_id, "ts": time.time(), "results": results,
           "success": all(r["success"] for r in results)}
    _runs.append(run)
    return run


async def _scheduled_loop(wf_id: int):
    while True:
        wf = _workflows.get(wf_id)
        if not wf or not wf.get("schedule"):
            break
        await run_workflow(wf_id)
        await asyncio.sleep(wf.get("schedule", 300))


def schedule_workflow(wf_id: int):
    cancel_workflow(wf_id)
    _tasks[wf_id] = asyncio.create_task(_scheduled_loop(wf_id))


def cancel_workflow(wf_id: int):
    t = _tasks.pop(wf_id, None)
    if t:
        t.cancel()


def list_workflows() -> list[dict]:
    return _workflows.all()


def get_runs(wf_id: int = None, n: int = 20) -> list[dict]:
    if wf_id:
        return _runs.read(n, wf_id=wf_id)
    return _runs.read(n)
