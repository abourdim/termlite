# TermLite v1.1

Self-hosted browser-based remote access hub. SSH terminal, SFTP file browser, VNC viewer, network scanner, encrypted credential vault, AI copilot, DHCP server, session recording, workflow automation, chaos testing, correlation engine, and more — all from one interface.

## What's New in v1.1

- **Circuit Breakers** — Resilient connections with automatic state management (closed → open → half-open)
- **Network Tools** — Ping graphs, traceroute maps, MTU discovery, bandwidth estimation, Wake-on-LAN
- **Chaos Testing** — Fault injection framework: connection kills, latency, packet loss, backend stress, pool exhaustion
- **Correlation Engine** — Temporal pattern detection, cross-metric analysis, cross-host correlation, natural language insights
- **Timeline Query Engine** — Filter, search, multi-host overlay, bookmarks, export (JSON/CSV/Markdown)
- **Data Retention Policies** — Configurable raw/aggregated retention, auto-purge, storage stats
- **PWA Support** — Service worker for offline caching, installable app, push notifications
- **Quick Connect Omnibar** — Type `ssh user@host:port` directly from the header
- **Keyboard Shortcuts** — Ctrl+T (new tab), Alt+1-5 (switch panels), Ctrl+Shift+P (palette)
- **CI/CD Pipeline** — GitHub Actions with cross-platform matrix (Linux, MSYS2, Git Bash)
- **Doc Site Generator** — Markdown → themed HTML with sidebar, TOC, search
- **Benchmark Suite** — Performance profiling for all core operations
- **DHCP Config Persistence** — Save/load config from `~/.config/termlite/dhcp.conf` (Web UI + TUI)
- **DHCP Pool Validation** — Validates IP ranges, max 10000 addresses, rejects invalid IPs on start
- **Auto-Refresh Panels** — Live data panels (DHCP, Honeypot, Pulse, Timeline, Dashboard) auto-poll every 5–10s
- **FAQ Tab** — In-app FAQ with DHCP troubleshooting, permissions guide, and general tips

## FAQ

See [docs/faq.md](docs/faq.md) for troubleshooting (DHCP, permissions, config, etc.) — also available in the web UI under the **FAQ** tab.

## Quick Start

```bash
pip install -r requirements.txt
python -m backend.main          # Starts on :8443
open http://localhost:8443
```

## Features

### Core (v1.1)
- **SSH Terminal** — xterm.js in-browser with multi-tab support, ticket-based auth
- **SFTP Browser** — Remote file management with breadcrumb navigation
- **VNC Viewer** — noVNC graphical remote desktop
- **Network Scanner** — Port scanning with OS fingerprinting, scan history, HTML reports
- **Credential Vault** — AES-256-GCM encrypted storage with PBKDF2 key derivation
- **Session Hold/Resume** — Automatic reconnection for dropped SSH sessions

### Security (v2.0)
- **Audit Logging** — Tamper-evident SHA-256 chained event log
- **Ticket Auth** — One-time WebSocket tickets (no passwords in URLs)
- **Session Sharing** — Read-only terminal sharing with unique tokens
- **Rate Limiting** — Brute-force protection on auth endpoints

### Advanced (v3.0)
- **SSH Honeypot** — Fake SSH server capturing attacker credentials on port 2222
- **Pulse Monitoring** — Continuous ping/port/HTTP probes with metrics timeline
- **Command Palette** — VS Code-style Ctrl+Shift+P quick command launcher
- **Multiplexed WebSocket** — Single connection for multiple channels

### Power Features (v5.0)
- **AI Terminal Copilot** — `#?` inline help with pattern matching + optional LLM integration
- **Network Topology** — Force-directed SVG map generated from scan history
- **Credential Rotation** — Automated SSH password rotation via `chpasswd`
- **Session Recording** — JSONL capture with HTML replay player
- **Collaborative Annotations** — Tag-based notes on hosts, scans, and events
- **Workflow Automation** — DAG-based task chains with scheduling (scan, SSH, metrics, conditions)
- **Theme Engine** — 6 CSS-variable presets (Hacker, Dracula, Nord, Cyberpunk, Solarized, Light)
- **Encrypted Transfer** — Client-side AES file encryption for SFTP
- **Lite DHCP Server** — Full DHCP with pool management, leases, config persistence, and logging

## API

All endpoints under `/api/`. Key routes:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Server status, uptime, version |
| `/api/sessions` | POST | Create SSH session |
| `/api/scan` | POST | Run port scan |
| `/api/scan/history` | GET | Scan history |
| `/api/topology/svg` | GET | Network map SVG |
| `/api/vault/add` | POST | Store credential |
| `/api/vault/list` | GET | List credentials |
| `/api/timeline` | GET | Event timeline |
| `/api/pulse/probes` | GET/POST | Manage monitoring probes |
| `/api/honeypot/start` | POST | Start SSH honeypot |
| `/api/copilot/ask` | POST | Query AI copilot |
| `/api/recordings` | GET | List session recordings |
| `/api/workflows` | GET/POST | Manage workflow automations |
| `/api/annotations` | GET/POST | Notes and tags |
| `/api/themes` | POST | Apply theme preset |
| `/api/rotate` | POST | Rotate SSH credentials |
| `/api/dhcp/start` | POST | Start DHCP server |
| `/api/dhcp/stop` | POST | Stop DHCP server |
| `/api/dhcp/status` | GET | DHCP server status and pool stats |
| `/api/dhcp/leases` | GET | Active DHCP leases |
| `/api/dhcp/config` | POST | Save DHCP configuration |
| `/api/dhcp/log` | GET | DHCP message log |

## Docker

```bash
docker-compose up -d
```

Includes health checks, volume persistence, resource limits, and `network_mode: host` for DHCP broadcast support.

## Architecture

```
backend/
  main.py              FastAPI application + WebSocket handlers
  store.py             JSON file-based storage engine
  vault.py             AES-256-GCM credential encryption
  auth.py              JWT authentication + rate limiting
  audit.py             SHA-256 chained audit log
  tickets.py           One-time WebSocket ticket system
  sharing.py           Session sharing manager
  honeypot.py          SSH honeypot server
  reconnect.py         Session hold/resume
  copilot.py           AI terminal assistant
  rotation.py          SSH credential rotation
  recordings.py        Session recording + HTML player
  annotations.py       Collaborative notes
  workflows.py         DAG workflow engine
  themes.py            CSS variable theme system
  crypto_transfer.py   Client-side encryption helpers
  dhcp.py              Lite DHCP server
  netprobe/            Scanner, reports, topology
  pulse/               Monitoring probes + timeline
  routers/             API route handlers
  platform/            OS abstraction
frontend/
  index.html           Single-file SPA (16 tabs, command palette, themes, auto-refresh)
tools/
  dhcp_config.py       TUI DHCP config editor (reads/writes ~/.config/termlite/dhcp.conf)
  docsite.py           Markdown → HTML doc site generator
  benchmark.py         Performance benchmark suite
docs/
  faq.md               Troubleshooting guide (DHCP, permissions, config, general)
  adr/                 Architecture Decision Records
tests/                 247 tests across 7 test files
```

## Testing

```bash
python -m pytest           # 247 tests
python -m pytest -v        # Verbose output
```

## License

MIT
