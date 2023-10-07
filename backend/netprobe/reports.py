"""
TermLite v3 — Portable Scan Reports
Generate standalone HTML reports from scan results.
"""
import time
import html as html_mod


def generate_report(scan: dict, diff: dict | None = None) -> str:
    """Generate a self-contained HTML report."""
    host = scan.get("original_host", scan.get("host", "unknown"))
    ports = scan.get("open_ports", [])
    os_guess = scan.get("os_guess", "unknown")
    scan_time = scan.get("scan_time_ms", 0)
    ts = scan.get("timestamp", time.time())
    profile = scan.get("profile", "custom")
    date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))

    port_rows = ""
    for p in ports:
        port_rows += f"""<tr>
            <td style="color:#22c55e;font-weight:bold">{p['port']}</td>
            <td>{html_mod.escape(p.get('service',''))}</td>
            <td style="color:#888">{html_mod.escape(p.get('banner','')[:80])}</td>
            <td>{p.get('latency_ms',0):.1f}ms</td>
        </tr>"""

    diff_html = ""
    if diff:
        new_p = diff.get("new_ports", [])
        closed_p = diff.get("closed_ports", [])
        if new_p or closed_p:
            diff_html = '<div class="section"><h2>Changes Since Last Scan</h2>'
            if new_p:
                diff_html += '<h3 style="color:#22c55e">New Open Ports</h3><ul>'
                for p in new_p:
                    diff_html += f'<li>Port {p["port"]} ({p.get("service","")})</li>'
                diff_html += '</ul>'
            if closed_p:
                diff_html += '<h3 style="color:#dc2626">Closed Ports</h3><ul>'
                for p in closed_p:
                    diff_html += f'<li>Port {p["port"]} ({p.get("service","")})</li>'
                diff_html += '</ul>'
            if diff.get("os_changed"):
                diff_html += f'<p>OS changed: {html_mod.escape(diff.get("old_os",""))} → {html_mod.escape(diff.get("new_os",""))}</p>'
            diff_html += '</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Scan Report — {html_mod.escape(host)}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:#0a0a0a;color:#d4d4d4;font-family:'IBM Plex Mono',Consolas,monospace;padding:24px;max-width:800px;margin:0 auto}}
h1{{color:#22c55e;font-size:18px;margin-bottom:4px}}
.meta{{color:#666;font-size:12px;margin-bottom:20px}}
.section{{background:#111;border:1px solid #222;border-radius:4px;padding:16px;margin-bottom:12px}}
h2{{font-size:14px;color:#d4d4d4;margin-bottom:8px}}
h3{{font-size:12px;margin:8px 0 4px}}
table{{width:100%;border-collapse:collapse;font-size:12px}}
th{{text-align:left;color:#666;padding:4px 8px;border-bottom:1px solid #333}}
td{{padding:4px 8px;border-bottom:1px solid #1a1a1a}}
.stat{{display:inline-block;background:#1a1a1a;padding:4px 10px;border-radius:3px;margin:2px;font-size:12px}}
.stat span{{color:#22c55e;font-weight:bold}}
ul{{padding-left:16px;font-size:12px}}li{{margin:2px 0}}
.footer{{color:#444;font-size:10px;margin-top:20px;text-align:center}}
</style>
</head>
<body>
<h1>Scan Report: {html_mod.escape(host)}</h1>
<div class="meta">Generated {date_str} by TermLite</div>

<div class="section">
<h2>Summary</h2>
<div class="stat">Host: <span>{html_mod.escape(host)}</span></div>
<div class="stat">Open ports: <span>{len(ports)}</span></div>
<div class="stat">OS: <span>{html_mod.escape(os_guess)}</span></div>
<div class="stat">Scan time: <span>{scan_time:.0f}ms</span></div>
<div class="stat">Profile: <span>{html_mod.escape(profile)}</span></div>
</div>

<div class="section">
<h2>Open Ports ({len(ports)})</h2>
{"<table><tr><th>Port</th><th>Service</th><th>Banner</th><th>Latency</th></tr>" + port_rows + "</table>" if ports else "<p style='color:#666'>No open ports found.</p>"}
</div>

{diff_html}

<div class="footer">TermLite Scan Report · {html_mod.escape(host)} · {date_str}</div>
</body>
</html>"""
