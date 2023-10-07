#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Helm Launcher
# Single entry point: install, launch, manage, diagnose
# Usage: ./helm.sh [command] [options]
# ═══════════════════════════════════════════════════════════════════
# Intentionally not using set -e: check functions return non-zero on purpose
set -o pipefail

# ── Source libraries ──
HELM_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/helm/lib" && pwd)"
source "$HELM_DIR/platform.sh"
source "$HELM_DIR/ui.sh"
source "$HELM_DIR/utils.sh"
source "$HELM_DIR/checks.sh"
source "$HELM_DIR/install.sh"
source "$HELM_DIR/launch.sh"
source "$HELM_DIR/database.sh"
source "$HELM_DIR/security.sh"
source "$HELM_DIR/logs.sh"
source "$HELM_DIR/config.sh"
source "$HELM_DIR/docs.sh"
source "$HELM_DIR/advanced.sh"

# ── Initialize ──
platform_init
log_init

# ═══════════════════════════════════════════════════════════════════
# CLI MODE — Direct commands
# ═══════════════════════════════════════════════════════════════════
cli_mode() {
    local cmd="${1:-}"
    shift 2>/dev/null || true
    case "$cmd" in
        launch)
            local dev=false nobrowser=false
            while [[ $# -gt 0 ]]; do
                case "$1" in
                    --dev) dev=true ;;
                    --no-browser) nobrowser=true ;;
                    --port) shift; export TERMLITE_PORT="$1" ;;
                    *) msg_err "Unknown option: $1"; exit 1 ;;
                esac
                shift
            done
            [[ "$dev" == "true" ]] && launch_dev || launch "$nobrowser"
            ;;
        stop)     stop_server ;;
        check)
            case "${1:-quick}" in
                --full|full) check_full ;;
                --network|network) check_network ;;
                *) check_quick ;;
            esac
            ;;
        install)
            case "${1:-}" in
                --update) update_deps ;;
                *) install_all ;;
            esac
            ;;
        db)
            case "${1:-status}" in
                status)  db_status ;;
                backup)  db_backup ;;
                restore) db_restore ;;
                migrate) db_migrate ;;
                purge)   db_purge ;;
                reset)   db_reset ;;
                export)  db_export_sessions ;;
                import)  db_import_sessions "${2:-}" ;;
                *) msg_err "Unknown db command: $1" ;;
            esac
            ;;
        security)
            case "${1:-}" in
                cert)     security_cert_menu ;;
                passwd)   security_change_password ;;
                keyring)  security_keyring_status ;;
                audit)    security_audit_log ;;
                selftest) security_selftest ;;
                *) msg_err "Unknown security command: ${1:-}" ;;
            esac
            ;;
        logs)
            local level="" component="" search=""
            while [[ $# -gt 0 ]]; do
                case "$1" in
                    --level) shift; level="$1" ;;
                    --component) shift; component="$1" ;;
                    --search) shift; search="$1" ;;
                    --live) logs_live; exit ;;
                    *) ;;
                esac
                shift
            done
            [[ -n "$level" ]] && logs_filter_level "$level"
            [[ -n "$component" ]] && logs_filter_component "$component"
            [[ -n "$search" ]] && logs_search "$search"
            [[ -z "$level" && -z "$component" && -z "$search" ]] && logs_rotation_status
            ;;
        diag)
            case "${1:-}" in
                bundle) diag_bundle ;;
                *) diag_bundle ;;
            esac
            ;;
        config)
            case "${1:-show}" in
                show)     config_show ;;
                edit)     config_edit ;;
                validate) config_validate ;;
                reset)    config_reset ;;
                *) msg_err "Unknown config command: $1" ;;
            esac
            ;;
        test)
            case "${1:-}" in
                --chaos) msg_warn "Chaos tests: Phase 4+" ;;
                --coverage) advanced_run_tests_coverage ;;
                *) advanced_run_tests "$@" ;;
            esac
            ;;
        platform) platform_summary ;;
        version)  echo "TermLite v${TERMLITE_VERSION} (${TERMLITE_CODENAME})" ;;
        --version) echo "TermLite v${TERMLITE_VERSION}" ;;
        --help|-h|help) cli_help ;;
        *)
            msg_err "Unknown command: $cmd"
            cli_help
            exit 1
            ;;
    esac
}

cli_help() {
    echo "TermLite Helm — Operations Hub"
    echo ""
    echo "Usage: ./helm.sh [command] [options]"
    echo ""
    echo "Commands:"
    echo "  launch [--dev] [--no-browser] [--port N]  Start TermLite"
    echo "  stop                                       Stop running instance"
    echo "  check [--full|--network]                   System diagnostics"
    echo "  install [--update]                         Install or update"
    echo "  db backup|restore|migrate|purge|reset      Database operations"
    echo "  security cert|passwd|keyring|audit|selftest"
    echo "  logs [--level L] [--component C] [--search S] [--live]"
    echo "  diag bundle                                Diagnostic bundle"
    echo "  config show|edit|validate|reset             Configuration"
    echo "  test [--coverage] [--chaos]                Run tests"
    echo "  platform                                   Show platform info"
    echo "  version                                    Show version"
    echo ""
}

# ═══════════════════════════════════════════════════════════════════
# INTERACTIVE MODE — Menu system
# ═══════════════════════════════════════════════════════════════════
interactive_mode() {
    while true; do
        clear
        banner
        # Status bar
        if is_running; then
            echo -e "  ${G}${BOX_BULLET}${RESET} Server running (PID: $(get_running_pid)) on port $(get_port)"
        else
            echo -e "  ${DIM}${BOX_BULLET} Server not running${RESET}"
        fi
        echo ""

        show_menu "Helm v${TERMLITE_VERSION} — Operations Hub" \
            "1:Launch TermLite" \
            "2:Launch (dev mode)" \
            "3:System Check" \
            "4:Install / Update" \
            "5:Database" \
            "6:Security" \
            "7:Logs & Diagnostics" \
            "8:Documentation" \
            "9:Configuration" \
            "0:Advanced" \
            "q:Quit"

        local choice; choice=$(read_choice "Choose" "q")
        echo ""

        case "$choice" in
            1) launch ;;
            2) launch_dev ;;
            3) check_submenu ;;
            4) install_submenu ;;
            5) db_menu ;;
            6) security_menu ;;
            7) logs_menu ;;
            8) docs_menu ;;
            9) config_menu ;;
            0) advanced_menu ;;
            q|Q)
                echo ""
                msg_dim "Goodbye!"
                echo ""
                exit 0
                ;;
            *)
                msg_err "Invalid choice"
                sleep 1
                ;;
        esac
    done
}

check_submenu() {
    show_menu "System Check" \
        "a:Quick check" \
        "b:Full check" \
        "c:Network diagnostics" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) check_quick ;;
        b|2) check_full ;;
        c|3) check_network ;;
        q) return ;;
    esac
    pause
}

install_submenu() {
    show_menu "Install / Update" \
        "a:Install everything" \
        "b:Update Python packages" \
        "c:Git pull (update code)" \
        "d:Install optional components" \
        "e:Uninstall" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) install_all ;;
        b|2) update_deps ;;
        c|3) update_git ;;
        d|4)
            msg "Optional components:"
            msg "  FreeRDP, TigerVNC, stress-ng, certbot, nmap"
            msg_warn "Install these via your system package manager"
            ;;
        e|5) uninstall ;;
        q) return ;;
    esac
    pause
}

# ═══════════════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════════════
main() {
    if [[ $# -gt 0 ]]; then
        cli_mode "$@"
    else
        interactive_mode
    fi
}

main "$@"
