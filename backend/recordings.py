"""
TermLite v4 — Session Recording & Playback
Records SSH sessions as timestamped JSONL. Playback with seeking.
"""
import time
import json
import uuid
import html as html_mod
from pathlib import Path
from backend.store import AppendLog, JsonStore

_recordings_index = JsonStore("recordings_index")
_data_dir = None


def _get_dir() -> Path:
    global _data_dir
    if not _data_dir:
        import os
        base = Path(os.environ.get("TERMLITE_DATA", str(Path.home() / ".local/share/termlite")))
        _data_dir = base / "recordings"
        _data_dir.mkdir(parents=True, exist_ok=True)
    return _data_dir


class SessionRecorder:
    def __init__(self, host: str, username: str):
        self.rec_id = uuid.uuid4().hex[:12]
        self.host = host
        self.username = username
        self.started = time.time()
        self.events: list[dict] = []
        self._file = _get_dir() / f"{self.rec_id}.jsonl"

        _recordings_index.add({
            "rec_id": self.rec_id, "host": host, "username": username,
            "started": self.started, "ended": 0, "events": 0, "size_bytes": 0
        })

    def record_output(self, data: str):
        event = {"t": round(time.time() - self.started, 3), "o": data}
        self.events.append(event)
        with open(self._file, "a") as f:
            f.write(json.dumps(event) + "\n")

    def record_input(self, data: str):
        event = {"t": round(time.time() - self.started, 3), "i": data}
        self.events.append(event)
        with open(self._file, "a") as f:
            f.write(json.dumps(event) + "\n")

    def record_resize(self, cols: int, rows: int):
        event = {"t": round(time.time() - self.started, 3), "r": {"cols": cols, "rows": rows}}
        with open(self._file, "a") as f:
            f.write(json.dumps(event) + "\n")

    def stop(self):
        duration = round(time.time() - self.started, 1)
        size = self._file.stat().st_size if self._file.exists() else 0
        # Update index
        idx = _recordings_index.find(rec_id=self.rec_id)
        if idx:
            _recordings_index.update(idx[0]["id"], {
                "ended": time.time(), "duration": duration,
                "events": len(self.events), "size_bytes": size
            })
        return {"rec_id": self.rec_id, "duration": duration, "events": len(self.events)}


def list_recordings(n: int = 50) -> list[dict]:
    recs = _recordings_index.all()
    recs.sort(key=lambda r: r.get("started", 0), reverse=True)
    return recs[:n]


def get_recording(rec_id: str) -> list[dict]:
    f = _get_dir() / f"{rec_id}.jsonl"
    if not f.exists():
        return []
    events = []
    with open(f) as fh:
        for line in fh:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    return events


def delete_recording(rec_id: str) -> bool:
    f = _get_dir() / f"{rec_id}.jsonl"
    if f.exists():
        f.unlink()
    idx = _recordings_index.find(rec_id=rec_id)
    if idx:
        _recordings_index.delete(idx[0]["id"])
        return True
    return False


def export_html(rec_id: str) -> str:
    """Export recording as standalone HTML player."""
    events = get_recording(rec_id)
    idx = _recordings_index.find(rec_id=rec_id)
    meta = idx[0] if idx else {}

    events_json = json.dumps(events)
    host = html_mod.escape(meta.get("host", "unknown"))
    user = html_mod.escape(meta.get("username", ""))
    duration = meta.get("duration", 0)

    return f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Recording: {user}@{host}</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/xterm@5.3.0/css/xterm.min.css">
<style>
body{{background:#0a0a0a;color:#d4d4d4;font-family:monospace;margin:0;padding:12px}}
h1{{font-size:14px;color:#22c55e;margin-bottom:8px}}
.controls{{margin:8px 0;display:flex;gap:8px;align-items:center}}
.controls button{{background:#22c55e;color:#0a0a0a;border:none;padding:4px 10px;font-weight:bold;border-radius:3px;cursor:pointer}}
.controls input[type=range]{{flex:1}}
.info{{font-size:10px;color:#666}}
#terminal{{margin-top:8px}}
</style>
</head><body>
<h1>Recording: {user}@{host}</h1>
<div class="info">Duration: {duration:.1f}s · {len(events)} events</div>
<div class="controls">
  <button onclick="play()">▶ Play</button>
  <button onclick="pause()">⏸</button>
  <button onclick="reset()">⏮</button>
  <select onchange="speed=+this.value"><option value="1">1x</option><option value="2">2x</option><option value="4">4x</option><option value="0.5">0.5x</option></select>
  <input type="range" id="seek" min="0" max="{duration}" step="0.1" value="0" oninput="seekTo(+this.value)">
  <span id="time" class="info">0.0s</span>
</div>
<div id="terminal"></div>
<script src="https://cdn.jsdelivr.net/npm/xterm@5.3.0/lib/xterm.min.js"></script>
<script>
const events={events_json};
const term=new Terminal({{cursorBlink:false,fontSize:13,theme:{{background:'#0a0a0a',foreground:'#22c55e'}}}});
term.open(document.getElementById('terminal'));
let idx=0,timer=null,speed=1;
function play(){{if(timer)return;step()}}
function step(){{if(idx>=events.length)return;const e=events[idx];if(e.o)term.write(e.o);idx++;
  document.getElementById('seek').value=e.t;document.getElementById('time').textContent=e.t.toFixed(1)+'s';
  if(idx<events.length){{const delay=(events[idx].t-e.t)*1000/speed;timer=setTimeout(step,Math.max(delay,1))}}}}
function pause(){{clearTimeout(timer);timer=null}}
function reset(){{pause();term.clear();idx=0;document.getElementById('seek').value=0}}
function seekTo(t){{pause();term.clear();idx=0;for(let i=0;i<events.length&&events[i].t<=t;i++){{if(events[i].o)term.write(events[i].o);idx=i+1}}
  document.getElementById('time').textContent=t.toFixed(1)+'s'}}
</script></body></html>"""
