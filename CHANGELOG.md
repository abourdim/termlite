# Changelog

## v1.1 — 2026-04-13 — macOS Support

### macOS / Darwin Compatibility
- **macOS platform detection** — `detect_platform()` now recognizes `darwin*` OSTYPE
- **Homebrew installer** — `install_system_packages()` installs Python, OpenSSL, curl via `brew`
- **macOS directory paths** — config/data/logs use `~/.config`, cache uses `~/Library/Caches`
- **Keychain support** — detects macOS `security` command for OS keyring
- **Browser opening** — uses `open` command on macOS

### Bug Fixes
- **Fixed `grep -P` on macOS** — replaced all Perl regex (`grep -P`) with POSIX-compatible `grep -E` and `sed`; BSD grep lacks `-P`, causing silent failures in `find_python()`, config parsing, and version detection
- **Fixed "Python not found"** — root cause was `grep -P` failing silently in `find_python()`, leaving `TERMLITE_PYTHON` unset

## v1.0 — 2026-02-25 — Major Release

### DHCP Server Overhaul
- **Fixed DHCP startup** — auth header mismatch, added /api/auth/login, removed auth from DHCP endpoints
- **Config persistence** — save/load from `~/.config/termlite/dhcp.conf` (Web UI + TUI share same file)
- **Static reservations** — MAC-to-IP binding, persisted in dhcp.conf, priority over dynamic pool
- **Pool validation** — rejects invalid IPs, start > end, max 10000 addresses
- **DHCP log timestamps** — Time column in frontend, clear log button
- **Test helper** — interface dropdown + nmap command + Copy button
- **Docker** — `network_mode: host` + `CAP_NET_BIND_SERVICE` for broadcast

### Auto-Refresh
- **Live panels** — DHCP, Honeypot, Pulse, Timeline auto-refresh 5s; Dashboard 10s
- **Lightweight refresh** — preserves form fields during polling

### Documentation & UX
- **FAQ** — `docs/faq.md` + in-app FAQ tab
- **Version in TUI** — helm.sh banner/menu, dhcp_config.py header
- **README** — updated API table, architecture, port fix
- **`.gitignore`** — added, removed tracked `__pycache__/`

### New API Endpoints
- `POST /api/dhcp/config` — save config
- `DELETE /api/dhcp/log` — clear log
- `GET /api/dhcp/interfaces` — list network interfaces
- `GET/POST/DELETE /api/dhcp/reservations` — static reservations

## v6.2.3 — 2026-02-23

### MSYS2 Python 3.14 Compatibility
- **Install fastapi/pydantic/uvicorn via pacman** — these packages require Rust to build from source (pydantic-core, watchfiles); MSYS2 provides pre-built binaries via `pacman -S mingw-w64-ucrt-x86_64-python-{pydantic,fastapi,uvicorn}`
- **Added `requirements-msys2.txt`** — stripped-down requirements file that excludes Rust-dependent packages; installer auto-selects this on MSYS2
- **Removed `uvicorn[standard]`** — the `[standard]` extra pulls in `watchfiles` (Rust) and `httptools` (C ext); plain `uvicorn` works fine for TermLite
- **Fixed `update_deps`** — now uses MSYS2-specific requirements file when on MSYS2

## v6.2.3 — 2026-02-23

### MSYS2 Python Package Build Fix
- **Added Rust toolchain** to MSYS2 system packages — `pydantic-core` requires Rust to compile from source on Python 3.14 (no pre-built wheels); installer now runs `pacman -S mingw-w64-ucrt-x86_64-rust` automatically
- **Fixed pip path conversion** — removed `MSYS2_ARG_CONV_EXCL="*"` from `_run_pip()` which was blocking MSYS2's `/c/` → `C:\` path translation, causing `pip install -r` to fail with "file not found"
- **Updated `requirements-msys2.txt`** — now includes fastapi/pydantic (buildable with Rust); only omits `uvicorn[standard]` extras (watchfiles/httptools)
- **Removed non-existent pacman packages** — `python-pydantic`, `python-fastapi`, `python-uvicorn` don't exist in MSYS2 repos; replaced with Rust toolchain install
- **Included `requirements-msys2.txt` in package** — was missing from zip in v6.2.2

## v6.2.2 — 2026-02-23

### UX & Concurrency Fixes
- **Number aliases in all submenus** — typing `1` now works the same as `a` in every submenu (install, system check, database, security, logs, docs, config, advanced)
- **Thread-safe SQLite store** — replaced thread-local connections with single shared connection + `RLock`; eliminates "database is locked" errors under concurrent access
- **Connection path tracking** — `_ensured` table cache properly invalidates when `TERMLITE_DATA` changes between tests or instances

## v6.2.1 — 2026-02-23

### MSYS2 Carriage Return Fix
- **Fixed `\r` in all user input** — MSYS2/mintty sends `\r\n` on Enter; `read -r` captures the `\r`, making every `case` match fail with "Invalid choice". Added `${var//$'\r'/}` stripping to `read_choice()`, `confirm()`, `confirm_destructive()`, and all 8 inline `read -r` calls across database.sh, docs.sh, logs.sh, security.sh

## v6.2 — 2026-02-23

### MSYS2 Installation Fixes
- **Fixed pip install hiding errors** — removed `2>/dev/null` from pip commands; errors now show in terminal and log to `$TERMLITE_LOG_DIR/pip-install.log`; auto-retries packages individually on bulk failure
- **Fixed TLS cert generation on MSYS2** — replaced `-addext` flag (requires OpenSSL 1.1.1+) with config file approach that works on all OpenSSL versions
- **Fixed venv on MSYS2** — now creates venv with `--system-site-packages` so pacman-installed native packages (cryptography, etc.) are visible; auto-detects and recreates old venvs missing this flag
- **Added `python-cryptography` to MSYS2 system packages** — installs via pacman since pip can't build it without Rust toolchain on MSYS2
- **Fixed database init** — falls back through venv → system → python3 → python to find any Python with sqlite3; shows actual errors instead of hiding them
- **Fixed verification** — removed `aiosqlite` and `sqlalchemy` from import checks (never in requirements.txt, not used since SQLite migration); shows actual import errors; added sqlite3 stdlib check
- **Fixed `update_deps`** — removed spinner that hid output; shows pip progress directly

## v6.1 — 2026-02-23

### SQLite Store Migration
- **Replaced JSON file stores with SQLite + WAL mode** — eliminates `fcntl` dependency (broken on MSYS2/Windows), provides thread-safe concurrent access, indexed timestamp queries
- **Cross-platform guaranteed** — no platform-specific imports; works on Linux, MSYS2 UCRT64, Git Bash
- **Same API surface** — `JsonStore` and `AppendLog` are drop-in replacements, zero changes in consumer modules
- **WAL journal mode** — concurrent readers never block writers
- **Lazy table creation** — tables auto-create per-connection when data dir changes (test isolation safe)
- **Indexed AppendLog** — `ts` column indexed for fast range queries and retention enforcement
- **Retention module updated** — purges directly from SQLite tables instead of scanning JSON files

### Helm Bug Fix
- **Fixed `read_choice()` stdout capture bug** — `printf` prompt was going to stdout inside `$()` substitution, making the prompt text part of the return value. Every menu selection returned "invalid choice". Fixed by redirecting prompts to stderr (`>&2`)
- **Fixed `confirm()` with same pattern** — defensive fix, same `>&2` redirect
- **Fixed `spinner_start/stop` stdout pollution** — spinner was writing to stdout in background process, could corrupt `$(...)` captures. Moved to stderr
- **Full audit of all `$()`-captured functions** — verified all 13 functions called via command substitution only emit return values on stdout

### MSYS2 Install Fixes
- **`_run_pip()` wrapper** — sets `MSYS2_ARG_CONV_EXCL="*"` before all pip commands, preventing MSYS2 from mangling `/` paths in pip arguments (root cause of "Some packages failed to install")
- **`--prefer-binary` flag** — avoids compiling C extensions from source on MSYS2 where build tools may be missing
- **pip errors now visible** — stderr was being redirected to a log file nobody reads; now shows inline via `tee`
- **pip health check** — detects broken pip and attempts `ensurepip` recovery before install
- **Individual retry with error display** — shows actual failure reason per-package on retry
- **TLS cert errors visible** — openssl stderr was hidden with `2>/dev/null`; now captured and displayed on failure
- **TLS cert MSYS2 path fix** — `MSYS2_ARG_CONV_EXCL` set for openssl commands
- **DB init via temp file** — replaced inline `python -c "..."` with a temp `.py` file to avoid MSYS2 argument mangling of quoted SQL
- **venv detection** — added `Scripts/python` (no `.exe`) fallback for edge case venv layouts
- **Case-insensitive pyvenv.cfg check** — `grep -qi` for `include-system-site-packages` (handles `True` vs `true`)

### Stats
- **325 tests passing** (8 new SQLite-specific tests)
- No `fcntl` import anywhere in active codebase
- 3,127 store writes/sec, 2,013 reads/sec (SQLite WAL)

## v6.0 — 2026-02-23

### Phase 4: Resilience & Advanced Diagnostics
- **Circuit Breaker Pattern** — State machine (closed/open/half-open) per adapter/host with registry
- **Network Tools** — Ping series with stats, traceroute, MTU discovery, bandwidth estimation, Wake-on-LAN
- **Chaos Testing Framework** — 8 scenario types: connection kill, latency inject, bandwidth throttle, packet loss, backend stress, event bus flood, pool exhaust, random failure; preset suites; report cards

### Phase 5: Correlation & Intelligence
- **Correlation Engine** — Temporal trend detection, spike detection (z-score), periodicity (autocorrelation), cross-metric Pearson correlation, cross-host simultaneous pattern detection
- **Insight Generation** — Natural language summaries with severity ranking and actionable suggestions
- **Timeline Query Engine** — Full filtering (host, type, severity, search), pagination, multi-host overlay, bookmarks/incident markers
- **Timeline Export** — JSON, CSV, and Markdown formats
- **Data Retention Policies** — Per-store configurable retention (raw days, aggregated days, max entries), dry-run purge, storage stats, metric aggregation

### Phase 6: Polish & Infrastructure
- **PWA Support** — Service worker (cache shell, network-first HTML), manifest with shortcuts, push notification support
- **Quick Connect Omnibar** — Type `[ssh] [user@]host[:port]` directly from header bar
- **Keyboard Shortcuts** — Ctrl+T new tab, Ctrl+K quick connect, Alt+1-5 switch panels, Ctrl+Shift+P command palette
- **CI/CD Pipeline** — GitHub Actions: lint (ruff/mypy), test matrix (Python 3.10-3.12), MSYS2, Git Bash, Docker build, security scan (bandit/safety)
- **Doc Site Generator** — Markdown to themed HTML with sidebar navigation, TOC, client-side search, syntax highlighting
- **Benchmark Suite** — 10 benchmarks: JsonStore read/write/find, AppendLog write/read, Timeline, Correlation, JSON serialization

### Stats
- **325 tests passing** (78 new)
- 55+ Python modules
- Frontend: single-file SPA with 15 tabs, PWA, 30+ command palette entries

## v5.0 — 2026-02-23

### New Features (9 modules)
- **AI Terminal Copilot** — `#?` inline help, pattern matching, optional LLM integration
- **Network Topology** — Force-directed SVG map from scan history
- **Credential Rotation** — Automated SSH password rotation
- **Session Recording** — JSONL capture with HTML replay player
- **Collaborative Annotations** — Tag-based notes on hosts, scans, events
- **Workflow Automation** — DAG task chains with scheduler
- **Theme Engine** — 6 presets (Hacker, Dracula, Nord, Cyberpunk, Solarized, Light)
- **Encrypted Transfer** — Client-side AES encryption for SFTP
- **Lite DHCP Server** — Full DHCP with pool management and logging

### Frontend
- 15-tab SPA with all v5 features
- xterm.js terminal with multi-tab support
- VNC panel with ticket auth
- Command palette (Ctrl+Shift+P)
- Responsive layout with @media queries
- Theme picker with live CSS variable updates

### Tests
- 247 total tests (99 v5-specific)

## v3.0
- SSH Honeypot, Pulse monitoring, command palette, multiplexed WebSocket

## v2.0
- Security: audit logging, ticket auth, session sharing, rate limiting

## v1.0
- SSH terminal, SFTP browser, VNC viewer, scanner, credential vault
