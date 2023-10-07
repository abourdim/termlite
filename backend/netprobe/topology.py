"""
TermLite v4 — Visual Network Topology
Generates interactive SVG network maps from scan results.
"""
import math
import html as html_mod
from backend.store import JsonStore

_topo_store = JsonStore("topology")


def build_topology(scans: list[dict], connections: list[dict] = None) -> dict:
    """Build topology data from scan results."""
    nodes = {}
    edges = connections or []

    for scan in scans:
        host = scan.get("host", scan.get("original_host", ""))
        if not host:
            continue
        ports = [p["port"] for p in scan.get("open_ports", [])]
        os_guess = scan.get("os_guess", "unknown")
        nodes[host] = {
            "id": host, "label": host,
            "os": os_guess, "ports": ports,
            "port_count": len(ports),
            "alive": scan.get("alive", True),
            "x": 0, "y": 0,  # Will be laid out
        }

    # Simple force-directed layout
    node_list = list(nodes.values())
    n = len(node_list)
    if n > 0:
        # Circular initial placement
        for i, node in enumerate(node_list):
            angle = 2 * math.pi * i / n
            radius = min(300, 50 * n)
            node["x"] = 400 + radius * math.cos(angle)
            node["y"] = 300 + radius * math.sin(angle)

    return {"nodes": node_list, "edges": edges}


def generate_svg(topo: dict, width: int = 800, height: int = 600) -> str:
    """Generate interactive SVG from topology."""
    nodes = topo.get("nodes", [])
    edges = topo.get("edges", [])

    # Node positions
    node_map = {n["id"]: n for n in nodes}

    svg_edges = ""
    for e in edges:
        src = node_map.get(e.get("from", ""))
        dst = node_map.get(e.get("to", ""))
        if src and dst:
            svg_edges += f'<line x1="{src["x"]}" y1="{src["y"]}" x2="{dst["x"]}" y2="{dst["y"]}" stroke="#333" stroke-width="1"/>\n'

    svg_nodes = ""
    for n in nodes:
        os_lower = n.get("os", "").lower()
        if "linux" in os_lower:
            color = "#22c55e"
        elif "windows" in os_lower:
            color = "#3b82f6"
        elif "macos" in os_lower or "darwin" in os_lower:
            color = "#a855f7"
        else:
            color = "#666"

        r = 12 + min(n.get("port_count", 0) * 2, 20)
        label = html_mod.escape(n["label"])
        ports_str = ", ".join(str(p) for p in n.get("ports", [])[:8])
        if len(n.get("ports", [])) > 8:
            ports_str += "..."

        svg_nodes += f'''<g class="node" data-host="{label}" onclick="window.parent.postMessage({{type:'topo-click',host:'{label}'}},'*')">
  <circle cx="{n['x']}" cy="{n['y']}" r="{r}" fill="{color}" opacity="0.8" stroke="{color}" stroke-width="2"/>
  <text x="{n['x']}" y="{n['y']+r+14}" text-anchor="middle" fill="#d4d4d4" font-size="10" font-family="monospace">{label}</text>
  <text x="{n['x']}" y="{n['y']+r+25}" text-anchor="middle" fill="#666" font-size="8" font-family="monospace">{ports_str}</text>
  <title>{label} — {html_mod.escape(n.get("os","unknown"))} — {n["port_count"]} ports</title>
</g>
'''

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" style="background:#0a0a0a">
  <style>
    .node {{cursor:pointer}} .node:hover circle {{opacity:1;stroke-width:3}}
    .node:hover text {{fill:#22c55e}}
  </style>
  <text x="10" y="20" fill="#333" font-size="10" font-family="monospace">TermLite Network Topology</text>
  {svg_edges}
  {svg_nodes}
  <g transform="translate(10,{height-60})">
    <circle cx="8" cy="0" r="5" fill="#22c55e"/><text x="18" y="4" fill="#888" font-size="9" font-family="monospace">Linux</text>
    <circle cx="8" cy="15" r="5" fill="#3b82f6"/><text x="18" y="19" fill="#888" font-size="9" font-family="monospace">Windows</text>
    <circle cx="8" cy="30" r="5" fill="#a855f7"/><text x="18" y="34" fill="#888" font-size="9" font-family="monospace">macOS</text>
    <circle cx="8" cy="45" r="5" fill="#666"/><text x="18" y="49" fill="#888" font-size="9" font-family="monospace">Unknown</text>
  </g>
</svg>'''


def save_layout(name: str, topo: dict):
    existing = _topo_store.find(name=name)
    if existing:
        _topo_store.update(existing[0]["id"], {"topo": topo})
    else:
        _topo_store.add({"name": name, "topo": topo})


def load_layout(name: str) -> dict | None:
    existing = _topo_store.find(name=name)
    return existing[0].get("topo") if existing else None
