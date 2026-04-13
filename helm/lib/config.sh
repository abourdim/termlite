#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Configuration Management
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_CONFIG_LOADED:-}" ]] && return 0
_CONFIG_LOADED=1

config_show() {
    local cfg; cfg=$(config_file_path)
    if [[ ! -f "$cfg" ]]; then
        msg_warn "No config file. Run ${C}./helm.sh install${RESET}"
        return 1
    fi
    msg_bold "Configuration: $cfg"
    hr
    cat "$cfg"
    echo ""
}

config_edit() {
    local cfg; cfg=$(config_file_path)
    if [[ ! -f "$cfg" ]]; then
        msg_warn "No config file"
        return 1
    fi
    local editor="${EDITOR:-${VISUAL:-nano}}"
    command -v "$editor" &>/dev/null || editor="vi"
    "$editor" "$cfg"
    config_validate
}

config_validate() {
    local cfg; cfg=$(config_file_path)
    if [[ ! -f "$cfg" ]]; then
        msg_warn "No config file"
        return 1
    fi
    msg_bold "Validating config..."
    local errors=0
    # Check required keys
    local required=("host" "port")
    for key in "${required[@]}"; do
        if ! grep -qE "^[[:space:]]*${key}[[:space:]]*=" "$cfg" 2>/dev/null; then
            msg_err "  Missing key: $key"
            (( errors++ ))
        fi
    done
    # Port range
    local port; port=$(sed -n 's/.*port[[:space:]]*=[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$cfg" 2>/dev/null)
    if [[ -n "$port" && ("$port" -lt 1 || "$port" -gt 65535) ]]; then
        msg_err "  Invalid port: $port"
        (( errors++ ))
    fi
    if [[ $errors -eq 0 ]]; then
        msg_ok "Config is valid"
    else
        msg_err "$errors error(s) found"
    fi
}

config_reset() {
    if ! confirm "Reset config to defaults?"; then
        return 0
    fi
    local cfg; cfg=$(config_file_path)
    local tmpl="$TERMLITE_ROOT/helm/templates/config.default.toml"
    if [[ -f "$tmpl" ]]; then
        cp "$tmpl" "$cfg"
        msg_ok "Config reset to defaults"
    else
        msg_err "Default template not found"
    fi
}

config_menu() {
    show_menu "Configuration" \
        "a:View current config" \
        "b:Edit config" \
        "c:Validate config" \
        "d:Reset to defaults" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) config_show ;;
        b|2) config_edit ;;
        c|3) config_validate ;;
        d|4) config_reset ;;
        q) return ;;
    esac
    pause
}
