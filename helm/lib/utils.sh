#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Shared Utilities
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_UTILS_LOADED:-}" ]] && return 0
_UTILS_LOADED=1

TERMLITE_VERSION="1.1"
TERMLITE_CODENAME="Major Release"

# ── Logging ──
_LOG_FILE=""

log_init() {
    if [[ -n "$TERMLITE_LOG_DIR" ]]; then
        mkdir -p "$TERMLITE_LOG_DIR" 2>/dev/null
        _LOG_FILE="$TERMLITE_LOG_DIR/helm.log"
    fi
}

log() {
    local level="$1" msg="$2"
    local ts; ts=$(date '+%Y-%m-%d %H:%M:%S')
    [[ -n "$_LOG_FILE" ]] && echo "[$ts] [$level] $msg" >> "$_LOG_FILE"
}

log_info()  { log "INFO"  "$1"; }
log_warn()  { log "WARN"  "$1"; }
log_error() { log "ERROR" "$1"; }

# ── Error Handling ──
die() {
    msg_err "$1"
    log_error "$1"
    exit "${2:-1}"
}

# ── File Helpers ──
ensure_dir() {
    local dir="$1"
    if [[ ! -d "$dir" ]]; then
        mkdir -p "$dir" 2>/dev/null || die "Cannot create directory: $dir"
    fi
}

file_age_seconds() {
    local file="$1"
    [[ ! -f "$file" ]] && echo "999999" && return
    local now; now=$(date +%s)
    local mod
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" ]]; then
        mod=$(stat -c %Y "$file" 2>/dev/null)
    else
        mod=$(stat -f %m "$file" 2>/dev/null || date -r "$file" +%s 2>/dev/null)
    fi
    echo $(( now - ${mod:-0} ))
}

file_size_human() {
    local file="$1"
    [[ ! -f "$file" ]] && echo "0B" && return
    local size
    size=$(wc -c < "$file" 2>/dev/null || echo 0)
    if [[ "$size" -gt 1073741824 ]]; then echo "$(( size / 1073741824 ))G"
    elif [[ "$size" -gt 1048576 ]]; then echo "$(( size / 1048576 ))M"
    elif [[ "$size" -gt 1024 ]]; then echo "$(( size / 1024 ))K"
    else echo "${size}B"
    fi
}

# ── Version Compare ──
# Returns 0 if $1 >= $2
version_gte() {
    local v1="$1" v2="$2"
    [[ "$(printf '%s\n%s' "$v1" "$v2" | sort -V | head -1)" == "$v2" ]]
}

# ── Port Check ──
is_port_available() {
    local port="$1"
    if command -v ss &>/dev/null; then
        ! ss -tlnp 2>/dev/null | grep -q ":${port} "
    elif command -v netstat &>/dev/null; then
        ! netstat -tlnp 2>/dev/null | grep -q ":${port} "
    else
        # Try to bind
        "$TERMLITE_PYTHON" -c "
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
try:
    s.bind(('127.0.0.1', $port))
    s.close()
    exit(0)
except:
    exit(1)
" 2>/dev/null
    fi
}

# ── Process Management ──
_PID_FILE=""

pid_file_path() {
    echo "${TERMLITE_DATA_DIR}/termlite.pid"
}

is_running() {
    local pf; pf=$(pid_file_path)
    [[ -f "$pf" ]] || return 1
    local pid; pid=$(cat "$pf")
    kill -0 "$pid" 2>/dev/null
}

get_running_pid() {
    local pf; pf=$(pid_file_path)
    [[ -f "$pf" ]] && cat "$pf"
}

write_pid() {
    local pid="$1" pf; pf=$(pid_file_path)
    ensure_dir "$(dirname "$pf")"
    echo "$pid" > "$pf"
}

remove_pid() {
    local pf; pf=$(pid_file_path)
    rm -f "$pf" 2>/dev/null
}

# ── Config Helpers ──
config_file_path() {
    echo "${TERMLITE_CONFIG_DIR}/config.toml"
}

config_exists() {
    [[ -f "$(config_file_path)" ]]
}

# ── Timestamp ──
timestamp() {
    date '+%Y%m%d_%H%M%S'
}

iso_timestamp() {
    date -u '+%Y-%m-%dT%H:%M:%SZ'
}
