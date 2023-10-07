#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Advanced Tools
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_ADVANCED_LOADED:-}" ]] && return 0
_ADVANCED_LOADED=1

advanced_python_shell() {
    local vpy; vpy=$(venv_python)
    msg "Python shell (TermLite venv)"
    msg_dim "import backend.* modules available"
    hr
    cd "$TERMLITE_ROOT" || return
    PYTHONPATH="$TERMLITE_ROOT" "$vpy" -i -c "
import sys
sys.path.insert(0, '.')
print(f'Python {sys.version}')
print('Project root: $TERMLITE_ROOT')
print('Type exit() to return to Helm')
"
}

advanced_db_shell() {
    if [[ ! -f "$TERMLITE_DB" ]]; then
        msg_err "No database"
        return 1
    fi
    if command -v sqlite3 &>/dev/null; then
        msg "SQLite shell — $TERMLITE_DB"
        msg_dim ".tables .schema .quit"
        hr
        sqlite3 "$TERMLITE_DB"
    else
        msg_err "sqlite3 CLI not installed"
    fi
}

advanced_run_tests() {
    local vpy; vpy=$(venv_python)
    msg_bold "Running tests"
    cd "$TERMLITE_ROOT" || return
    if "$vpy" -m pytest --version &>/dev/null; then
        "$vpy" -m pytest tests/ -v --tb=short "${@}"
    else
        msg_warn "pytest not installed. Running basic tests..."
        "$vpy" -m unittest discover -s tests -v 2>&1
    fi
}

advanced_run_tests_coverage() {
    local vpy; vpy=$(venv_python)
    cd "$TERMLITE_ROOT" || return
    if "$vpy" -m pytest --version &>/dev/null && "$vpy" -c "import coverage" 2>/dev/null; then
        "$vpy" -m pytest tests/ -v --cov=backend --cov-report=term-missing
    else
        msg_warn "pytest or coverage not available"
        advanced_run_tests
    fi
}

advanced_benchmark() {
    msg_bold "Performance Benchmark"
    msg "Placeholder — benchmarks available after Phase 1"
    msg_dim "Will test: WebSocket throughput, DB queries, crypto speed"
}

advanced_profile() {
    msg_bold "Backend Profiling"
    msg "Placeholder — profiling available after Phase 1"
    msg_dim "Will use cProfile + snakeviz"
}

advanced_factory_reset() {
    msg_warn "FACTORY RESET"
    msg "This will:"
    msg "  ${R}${BOX_CROSS}${RESET} Delete virtual environment"
    msg "  ${R}${BOX_CROSS}${RESET} Delete database"
    msg "  ${R}${BOX_CROSS}${RESET} Delete configuration"
    msg "  ${R}${BOX_CROSS}${RESET} Delete logs and cache"
    msg "  ${R}${BOX_CROSS}${RESET} Delete TLS certificates"
    echo ""
    if ! confirm_destructive "perform a complete factory reset" "FACTORY-RESET"; then
        msg "Cancelled"
        return 0
    fi
    db_backup 2>/dev/null
    rm -rf "$TERMLITE_VENV"
    rm -rf "$TERMLITE_CONFIG_DIR"
    rm -rf "$TERMLITE_DATA_DIR"
    rm -rf "$TERMLITE_LOG_DIR"
    rm -rf "$TERMLITE_CACHE_DIR"
    remove_pid
    msg_ok "Factory reset complete"
    msg "Run ${C}./helm.sh install${RESET} to start fresh"
}

advanced_menu() {
    show_menu "Advanced" \
        "a:Python shell" \
        "b:Database shell" \
        "c:Run tests" \
        "d:Run tests + coverage" \
        "e:Chaos tests (Phase 4+)" \
        "f:Performance benchmark" \
        "g:Profile backend" \
        "h:Factory reset (destructive)" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) advanced_python_shell ;;
        b|2) advanced_db_shell ;;
        c|3) advanced_run_tests ;;
        d|4) advanced_run_tests_coverage ;;
        e|5) msg_warn "Chaos tests: available in Phase 4" ;;
        f|6) advanced_benchmark ;;
        g|7) advanced_profile ;;
        h|8) advanced_factory_reset ;;
        q) return ;;
    esac
    pause
}
