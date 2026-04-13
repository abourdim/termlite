#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Launch Sequence
# Pre-flight → Start → Health wait → Browser → Monitor → Shutdown
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_LAUNCH_LOADED:-}" ]] && return 0
_LAUNCH_LOADED=1

TERMLITE_DEFAULT_PORT=8443
TERMLITE_DEFAULT_HOST="127.0.0.1"

# ── Read config values ──
get_port() {
    local cfg; cfg=$(config_file_path)
    if [[ -f "$cfg" ]]; then
        sed -n 's/.*port[[:space:]]*=[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$cfg" 2>/dev/null || echo "$TERMLITE_DEFAULT_PORT"
    else
        echo "$TERMLITE_DEFAULT_PORT"
    fi
}

get_host() {
    local cfg; cfg=$(config_file_path)
    if [[ -f "$cfg" ]]; then
        sed -n 's/.*host[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$cfg" 2>/dev/null || echo "$TERMLITE_DEFAULT_HOST"
    else
        echo "$TERMLITE_DEFAULT_HOST"
    fi
}

# ── Pre-flight ──
preflight() {
    local errors=0
    msg_bold "Pre-flight checks"

    # Config
    if config_exists; then
        msg_ok "Config valid"
    else
        msg_warn "No config file, using defaults"
    fi

    # Database
    if [[ -f "$TERMLITE_DB" ]]; then
        msg_ok "Database accessible"
    else
        msg_warn "Database not found (will be created)"
    fi

    # TLS
    local cert="$TERMLITE_CONFIG_DIR/cert.pem"
    local key="$TERMLITE_CONFIG_DIR/key.pem"
    if [[ -f "$cert" && -f "$key" ]]; then
        msg_ok "TLS certificate found"
    else
        msg_warn "No TLS cert (running without HTTPS)"
    fi

    # Port
    local port; port=$(get_port)
    if is_port_available "$port"; then
        msg_ok "Port $port available"
    else
        msg_err "Port $port is in use"
        (( errors++ ))
    fi

    # Python / venv
    local vpy; vpy=$(venv_python)
    if [[ -f "$vpy" ]] || command -v "$vpy" &>/dev/null; then
        msg_ok "Python ready"
    else
        msg_err "Python/venv not found"
        (( errors++ ))
    fi

    # Already running?
    if is_running; then
        msg_err "TermLite already running (PID: $(get_running_pid))"
        (( errors++ ))
    fi

    if [[ $errors -gt 0 ]]; then
        msg_err "Pre-flight failed ($errors errors)"
        return 1
    fi
    msg_ok "All pre-flight checks passed"
    return 0
}

# ── Wait for health ──
wait_for_health() {
    local url="$1" timeout="${2:-15}"
    local i=0
    while [[ $i -lt $timeout ]]; do
        if curl -sk "$url" >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
        (( i++ ))
    done
    return 1
}

# ── Open browser ──
open_browser() {
    local url="$1"
    case "$TERMLITE_PLATFORM" in
        "$PLATFORM_LINUX")
            if command -v xdg-open &>/dev/null; then
                xdg-open "$url" 2>/dev/null &
            elif command -v sensible-browser &>/dev/null; then
                sensible-browser "$url" 2>/dev/null &
            fi
            ;;
        "$PLATFORM_MACOS")
            open "$url" 2>/dev/null &
            ;;
        "$PLATFORM_MSYS2"|"$PLATFORM_GITBASH")
            if command -v start &>/dev/null; then
                start "$url" 2>/dev/null
            elif command -v cmd.exe &>/dev/null; then
                cmd.exe /c start "$url" 2>/dev/null
            fi
            ;;
    esac
}

# ── Launch (production) ──
launch() {
    local no_browser="${1:-false}"
    local port; port=$(get_port)
    local host; host=$(get_host)
    local vpy; vpy=$(venv_python)

    echo ""
    if ! preflight; then
        return 1
    fi
    echo ""

    # Determine protocol
    local proto="https"
    local cert="$TERMLITE_CONFIG_DIR/cert.pem"
    local key="$TERMLITE_CONFIG_DIR/key.pem"
    local ssl_args=""
    if [[ -f "$cert" && -f "$key" ]]; then
        ssl_args="--ssl-certfile $cert --ssl-keyfile $key"
    else
        proto="http"
    fi

    local url="${proto}://${host}:${port}"

    msg "Starting TermLite on ${C}${BOLD}${url}${RESET}"
    hr

    # Start backend
    ensure_dir "$TERMLITE_LOG_DIR"
    local log_file="$TERMLITE_LOG_DIR/backend.log"

    cd "$TERMLITE_ROOT" || die "Cannot cd to project root"

    # shellcheck disable=SC2086
    "$vpy" -m uvicorn backend.main:app \
        --host "$host" --port "$port" \
        $ssl_args \
        --log-level info \
        2>&1 | tee -a "$log_file" &

    local backend_pid=$!
    write_pid "$backend_pid"
    log_info "Backend started (PID: $backend_pid)"

    # Wait for health
    spinner_start "Waiting for backend..."
    if wait_for_health "${url}/health" 15; then
        spinner_stop "ok" "Backend is ready"
    else
        spinner_stop "warn" "Backend may not be ready (continuing anyway)"
    fi

    # Open browser
    if [[ "$no_browser" != "true" ]]; then
        open_browser "$url"
        msg_ok "Browser opened: ${C}${url}${RESET}"
    fi

    echo ""
    msg "Press ${BOLD}Ctrl+C${RESET} to stop"
    hr
    echo ""

    # Trap shutdown
    trap '_shutdown $backend_pid' INT TERM

    # Wait for process
    wait "$backend_pid" 2>/dev/null
    _shutdown "$backend_pid"
}

# ── Launch (dev mode) ──
launch_dev() {
    local port; port=$(get_port)
    local host; host=$(get_host)
    local vpy; vpy=$(venv_python)

    echo ""
    msg_bold "Dev Mode"
    msg_warn "No TLS · Debug logging · Auto-reload"
    echo ""

    if is_running; then
        msg_err "Already running (PID: $(get_running_pid))"
        return 1
    fi

    if ! is_port_available "$port"; then
        msg_err "Port $port in use"
        return 1
    fi

    local url="http://${host}:${port}"
    msg "Starting on ${C}${BOLD}${url}${RESET}"

    cd "$TERMLITE_ROOT" || die "Cannot cd to project root"

    "$vpy" -m uvicorn backend.main:app \
        --host "$host" --port "$port" \
        --reload --reload-dir backend \
        --log-level debug &

    local pid=$!
    write_pid "$pid"

    spinner_start "Waiting for backend..."
    if wait_for_health "${url}/health" 10; then
        spinner_stop "ok" "Dev server ready"
    else
        spinner_stop "warn" "May not be ready yet"
    fi

    open_browser "$url"

    trap '_shutdown $pid' INT TERM
    wait "$pid" 2>/dev/null
    _shutdown "$pid"
}

# ── Shutdown ──
_shutdown() {
    local pid="$1"
    echo ""
    hr
    msg "Shutting down..."

    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        kill -TERM "$pid" 2>/dev/null
        # Wait up to 5 seconds
        local i=0
        while [[ $i -lt 5 ]] && kill -0 "$pid" 2>/dev/null; do
            sleep 1
            (( i++ ))
        done
        kill -9 "$pid" 2>/dev/null
    fi

    remove_pid
    log_info "Backend stopped"

    msg_ok "TermLite stopped"
    echo ""
    trap - INT TERM
}

# ── Stop (from another terminal) ──
stop_server() {
    if is_running; then
        local pid; pid=$(get_running_pid)
        msg "Stopping TermLite (PID: $pid)..."
        kill -TERM "$pid" 2>/dev/null
        sleep 2
        kill -9 "$pid" 2>/dev/null
        remove_pid
        msg_ok "Stopped"
    else
        msg "TermLite is not running"
    fi
}
