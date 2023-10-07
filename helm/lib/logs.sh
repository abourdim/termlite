#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Logs & Diagnostics
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_LOGS_LOADED:-}" ]] && return 0
_LOGS_LOADED=1

logs_live() {
    local log_file="$TERMLITE_LOG_DIR/backend.log"
    if [[ ! -f "$log_file" ]]; then
        msg_warn "No log file yet: $log_file"
        return
    fi
    msg "Live log stream (Ctrl+C to stop)"
    hr
    tail -f "$log_file" | while IFS= read -r line; do
        if [[ "$line" == *"ERROR"* ]]; then
            echo -e "${R}${line}${RESET}"
        elif [[ "$line" == *"WARNING"* ]]; then
            echo -e "${Y}${line}${RESET}"
        elif [[ "$line" == *"connection"* || "$line" == *"session"* ]]; then
            echo -e "${C}${line}${RESET}"
        else
            echo "$line"
        fi
    done
}

logs_filter_level() {
    local level="${1:-ERROR}"
    local log_file="$TERMLITE_LOG_DIR/backend.log"
    [[ ! -f "$log_file" ]] && { msg_warn "No log file"; return; }
    msg_bold "Log entries: $level"
    grep -i "\[$level\]" "$log_file" | tail -50
}

logs_filter_component() {
    local component="${1:-}"
    [[ -z "$component" ]] && { printf "  Component: "; read -r component; component="${component//$'\r'/}"; }
    local log_file="$TERMLITE_LOG_DIR/backend.log"
    [[ ! -f "$log_file" ]] && { msg_warn "No log file"; return; }
    msg_bold "Log entries for: $component"
    grep -i "$component" "$log_file" | tail -50
}

logs_search() {
    local term="${1:-}"
    [[ -z "$term" ]] && { printf "  Search: "; read -r term; term="${term//$'\r'/}"; }
    local log_file="$TERMLITE_LOG_DIR/backend.log"
    [[ ! -f "$log_file" ]] && { msg_warn "No log file"; return; }
    msg_bold "Search results: '$term'"
    grep -in "$term" "$log_file" | tail -30
}

logs_rotation_status() {
    msg_bold "Log Files"
    if [[ ! -d "$TERMLITE_LOG_DIR" ]]; then
        msg_warn "Log directory not created yet"
        return
    fi
    local total=0
    while IFS= read -r f; do
        local size; size=$(file_size_human "$f")
        local name; name=$(basename "$f")
        status_line "  $name" "$size"
        total=$(( total + $(wc -c < "$f" 2>/dev/null || echo 0) ))
    done < <(find "$TERMLITE_LOG_DIR" -type f -name "*.log" 2>/dev/null | sort)
    echo ""
    status_line "Total" "$(( total / 1024 ))K"
}

# ── Diagnostic Bundle ──
diag_bundle() {
    msg_bold "Generating Diagnostic Bundle"
    local ts; ts=$(timestamp)
    local bundle_dir="/tmp/termlite-diag-${ts}"
    mkdir -p "$bundle_dir"

    # Platform info
    {
        echo "═══ TermLite Diagnostic Bundle ═══"
        echo "Generated: $(iso_timestamp)"
        echo "Version:   $TERMLITE_VERSION ($TERMLITE_CODENAME)"
        echo ""
        echo "── Platform ──"
        platform_summary
    } > "$bundle_dir/platform.txt"

    # System check
    check_full > "$bundle_dir/system-check.txt" 2>&1

    # Network check
    check_network > "$bundle_dir/network-check.txt" 2>&1

    # Python / pip
    {
        echo "── Python ──"
        local vpy; vpy=$(venv_python)
        "$vpy" --version 2>&1 || echo "Python not available"
        echo ""
        echo "── Installed Packages ──"
        $(venv_pip) list 2>/dev/null || echo "pip not available"
    } > "$bundle_dir/python.txt"

    # Config (redacted)
    if config_exists; then
        sed 's/password\s*=.*/password = [REDACTED]/' "$(config_file_path)" > "$bundle_dir/config-redacted.toml"
    fi

    # Recent logs (last 500 lines)
    local log_file="$TERMLITE_LOG_DIR/backend.log"
    if [[ -f "$log_file" ]]; then
        tail -500 "$log_file" > "$bundle_dir/recent-logs.txt"
    fi

    # Helm log
    local helm_log="$TERMLITE_LOG_DIR/helm.log"
    if [[ -f "$helm_log" ]]; then
        tail -200 "$helm_log" > "$bundle_dir/helm-log.txt"
    fi

    # Database stats
    if [[ -f "$TERMLITE_DB" ]]; then
        local vpy; vpy=$(venv_python)
        "$vpy" -c "
import sqlite3, json
conn = sqlite3.connect('$TERMLITE_DB')
c = conn.cursor()
tables = c.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall()
stats = {}
for t in tables:
    cnt = c.execute(f'SELECT COUNT(*) FROM {t[0]}').fetchone()[0]
    stats[t[0]] = cnt
print(json.dumps(stats, indent=2))
conn.close()
" > "$bundle_dir/db-stats.json" 2>/dev/null
    fi

    # Package it
    local archive
    if command -v tar &>/dev/null && [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" ]]; then
        archive="$TERMLITE_DATA_DIR/termlite-diag-${ts}.tar.gz"
        ensure_dir "$TERMLITE_DATA_DIR"
        tar czf "$archive" -C /tmp "termlite-diag-${ts}" 2>/dev/null
    else
        archive="$TERMLITE_DATA_DIR/termlite-diag-${ts}.zip"
        ensure_dir "$TERMLITE_DATA_DIR"
        if command -v zip &>/dev/null; then
            (cd /tmp && zip -rq "$archive" "termlite-diag-${ts}" 2>/dev/null)
        else
            # Fallback: just keep the dir
            archive="$bundle_dir"
        fi
    fi

    rm -rf "$bundle_dir" 2>/dev/null
    msg_ok "Bundle saved: $archive"
}

logs_menu() {
    show_menu "Logs & Diagnostics" \
        "a:Live log stream" \
        "b:Filter by level" \
        "c:Filter by component" \
        "d:Search logs" \
        "e:Log rotation status" \
        "f:Pulse engine status (Phase 2+)" \
        "g:Generate diagnostic bundle" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) logs_live ;;
        b|2) printf "  Level (ERROR/WARNING/INFO): "; read -r lvl; lvl="${lvl//$'\r'/}"; logs_filter_level "$lvl" ;;
        c|3) logs_filter_component ;;
        d|4) logs_search ;;
        e|5) logs_rotation_status ;;
        f|6) msg_warn "Pulse engine not yet available (Phase 2+)" ;;
        g|7) diag_bundle ;;
        q) return ;;
    esac
    pause
}
