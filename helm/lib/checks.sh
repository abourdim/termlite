#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — System Checks
# Quick, Full, and Network diagnostics
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_CHECKS_LOADED:-}" ]] && return 0
_CHECKS_LOADED=1

_CHECK_PASS=0
_CHECK_WARN=0
_CHECK_FAIL=0

check_reset_counts() { _CHECK_PASS=0; _CHECK_WARN=0; _CHECK_FAIL=0; }

check_pass() { (( _CHECK_PASS++ )); status_line "$1" "$2" "ok"; }
check_warn() { (( _CHECK_WARN++ )); status_line "$1" "$2" "warn"; }
check_fail() { (( _CHECK_FAIL++ )); status_line "$1" "$2" "err"; }

check_summary() {
    echo ""
    hr
    local total=$(( _CHECK_PASS + _CHECK_WARN + _CHECK_FAIL ))
    echo -e "  ${G}${BOX_CHECK} ${_CHECK_PASS} passed${RESET}  ${Y}${BOX_WARN} ${_CHECK_WARN} warnings${RESET}  ${R}${BOX_CROSS} ${_CHECK_FAIL} failed${RESET}  ${DIM}(${total} total)${RESET}"
    echo ""
    if [[ $_CHECK_FAIL -gt 0 ]]; then
        msg_err "Some checks failed. Run ${BOLD}./helm.sh install${RESET} to fix."
        return 1
    elif [[ $_CHECK_WARN -gt 0 ]]; then
        msg_warn "Some optional components missing."
        return 0
    else
        msg_ok "All checks passed!"
        return 0
    fi
}

# ── Quick Check ──
check_quick() {
    check_reset_counts
    msg_bold "Quick System Check"
    hr

    # Python
    if [[ -n "$TERMLITE_PYTHON" ]]; then
        check_pass "Python" "v${TERMLITE_PYTHON_VER} (${TERMLITE_PYTHON})"
    else
        check_fail "Python" "Not found (need 3.10+)"
    fi

    # Pip
    if [[ -n "$TERMLITE_PIP" ]]; then
        check_pass "Pip" "available"
    else
        check_fail "Pip" "Not found"
    fi

    # Git
    if [[ "$GIT_AVAILABLE" == "true" ]]; then
        local gv; gv=$(git --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')
        check_pass "Git" "v${gv}"
    else
        check_warn "Git" "Not found (needed for updates)"
    fi

    # OpenSSL
    if [[ "$OPENSSL_AVAILABLE" == "true" ]]; then
        local ov; ov=$(openssl version 2>/dev/null | awk '{print $2}')
        check_pass "OpenSSL" "v${ov}"
    else
        check_warn "OpenSSL" "Not found (needed for TLS certs)"
    fi

    # Venv
    if [[ -d "$TERMLITE_VENV" ]]; then
        check_pass "Virtual env" "$TERMLITE_VENV"
    else
        check_warn "Virtual env" "Not created yet"
    fi

    # Core packages (check if importable)
    if [[ -n "$TERMLITE_PYTHON" ]]; then
        local pkgs=("fastapi" "uvicorn" "asyncssh" "cryptography" "aiosqlite")
        local venv_python="$TERMLITE_PYTHON"
        [[ -f "$TERMLITE_VENV/bin/python" ]] && venv_python="$TERMLITE_VENV/bin/python"
        [[ -f "$TERMLITE_VENV/Scripts/python.exe" ]] && venv_python="$TERMLITE_VENV/Scripts/python.exe"
        for pkg in "${pkgs[@]}"; do
            if "$venv_python" -c "import $pkg" 2>/dev/null; then
                check_pass "  $pkg" "installed"
            else
                check_warn "  $pkg" "not installed"
            fi
        done
    fi

    # Optional tools
    [[ "$TERMLITE_HAS_FREERDP" == "true" ]] && check_pass "FreeRDP" "available" || check_warn "FreeRDP" "not found (optional, for RDP)"
    [[ "$TERMLITE_HAS_NMAP" == "true" ]] && check_pass "nmap" "available" || check_warn "nmap" "not found (optional, NetProbe fallback)"

    check_summary
}

# ── Full Check ──
check_full() {
    check_reset_counts
    msg_bold "Full System Check"
    hr

    # Everything from quick check
    # Python
    if [[ -n "$TERMLITE_PYTHON" ]]; then
        check_pass "Python" "v${TERMLITE_PYTHON_VER} (${TERMLITE_PYTHON})"
    else
        check_fail "Python" "Not found (need 3.10+)"
    fi
    [[ -n "$TERMLITE_PIP" ]] && check_pass "Pip" "available" || check_fail "Pip" "Not found"
    [[ "$GIT_AVAILABLE" == "true" ]] && check_pass "Git" "$(git --version 2>/dev/null | awk '{print $2}')" || check_warn "Git" "missing"
    [[ "$OPENSSL_AVAILABLE" == "true" ]] && check_pass "OpenSSL" "$(openssl version 2>/dev/null | awk '{print $2}')" || check_warn "OpenSSL" "missing"

    # Venv + packages vs requirements
    if [[ -d "$TERMLITE_VENV" ]]; then
        check_pass "Virtual env" "exists"
        if [[ -f "$TERMLITE_ROOT/requirements.txt" ]]; then
            local vpy="$TERMLITE_VENV/bin/python"
            [[ -f "$TERMLITE_VENV/Scripts/python.exe" ]] && vpy="$TERMLITE_VENV/Scripts/python.exe"
            local missing=0
            while IFS= read -r line; do
                [[ "$line" =~ ^#.*$ || -z "$line" ]] && continue
                local pkg_name="${line%%[>=<\[]*}"
                pkg_name="${pkg_name%%[[:space:]]*}"
                if "$vpy" -c "import ${pkg_name//-/_}" 2>/dev/null; then
                    check_pass "  $pkg_name" "installed"
                else
                    check_fail "  $pkg_name" "MISSING"
                    (( missing++ ))
                fi
            done < "$TERMLITE_ROOT/requirements.txt"
        fi
    else
        check_warn "Virtual env" "not created"
    fi

    # Disk space
    local avail_mb
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" ]]; then
        avail_mb=$(df -m "$HOME" 2>/dev/null | awk 'NR==2{print $4}')
    else
        avail_mb=$(df -m / 2>/dev/null | awk 'NR==2{print $4}')
    fi
    if [[ -n "$avail_mb" ]]; then
        if [[ "$avail_mb" -gt 500 ]]; then
            check_pass "Disk space" "${avail_mb}MB available"
        elif [[ "$avail_mb" -gt 100 ]]; then
            check_warn "Disk space" "${avail_mb}MB available (low)"
        else
            check_fail "Disk space" "${avail_mb}MB available (critical)"
        fi
    fi

    # Permissions
    if [[ -w "${TERMLITE_CONFIG_DIR:-$HOME}" ]] || mkdir -p "$TERMLITE_CONFIG_DIR" 2>/dev/null; then
        check_pass "Config dir" "writable"
    else
        check_fail "Config dir" "not writable: $TERMLITE_CONFIG_DIR"
    fi

    # Database
    if [[ -f "$TERMLITE_DB" ]]; then
        local db_size; db_size=$(file_size_human "$TERMLITE_DB")
        check_pass "Database" "exists ($db_size)"
    else
        check_warn "Database" "not created yet"
    fi

    # TLS cert
    local cert_path="$TERMLITE_CONFIG_DIR/cert.pem"
    if [[ -f "$cert_path" ]]; then
        local expiry
        expiry=$(openssl x509 -enddate -noout -in "$cert_path" 2>/dev/null | cut -d= -f2)
        if [[ -n "$expiry" ]]; then
            check_pass "TLS cert" "expires: $expiry"
        else
            check_warn "TLS cert" "exists but cannot read expiry"
        fi
    else
        check_warn "TLS cert" "not generated yet"
    fi

    # Keyring
    if [[ "$KEYRING_AVAILABLE" == "true" ]]; then
        check_pass "OS Keyring" "available"
    else
        check_warn "OS Keyring" "not available (will use master password)"
    fi

    # Platform quirks
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_GITBASH" ]]; then
        check_warn "Platform" "Git Bash: no raw sockets, limited network tools"
    elif [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" ]]; then
        if [[ ! -d "/ucrt64" ]]; then
            check_warn "Platform" "MSYS2: UCRT64 runtime not found"
        else
            check_pass "Platform" "MSYS2 UCRT64"
        fi
    else
        check_pass "Platform" "$TERMLITE_PLATFORM"
    fi

    # Optional tools
    [[ "$TERMLITE_HAS_FREERDP" == "true" ]] && check_pass "FreeRDP" "available" || check_warn "FreeRDP" "not found (Phase 4)"
    [[ "$TERMLITE_HAS_VNCVIEWER" == "true" ]] && check_pass "VNC viewer" "available" || check_warn "VNC viewer" "not found (Phase 4)"
    [[ "$TERMLITE_HAS_NMAP" == "true" ]] && check_pass "nmap" "available" || check_warn "nmap" "not found (optional)"
    [[ "$TERMLITE_HAS_STRESSNG" == "true" ]] && check_pass "stress-ng" "available" || check_warn "stress-ng" "not found (chaos tests)"
    [[ "$TERMLITE_HAS_CERTBOT" == "true" ]] && check_pass "certbot" "available" || check_warn "certbot" "not found (optional)"

    check_summary
}

# ── Network Check ──
check_network() {
    check_reset_counts
    msg_bold "Network Diagnostics"
    hr

    # Default port
    local port=8443
    [[ -f "$(config_file_path)" ]] && port=$(sed -n 's/.*port[[:space:]]*=[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$(config_file_path)" 2>/dev/null || echo 8443)

    if is_port_available "$port"; then
        check_pass "Port $port" "available"
    else
        check_fail "Port $port" "in use"
    fi

    # DNS
    if command -v nslookup &>/dev/null; then
        if nslookup github.com &>/dev/null; then
            check_pass "DNS resolution" "working"
        else
            check_fail "DNS resolution" "failed"
        fi
    elif command -v dig &>/dev/null; then
        if dig github.com +short &>/dev/null; then
            check_pass "DNS resolution" "working"
        else
            check_fail "DNS resolution" "failed"
        fi
    else
        check_warn "DNS resolution" "no tool to test"
    fi

    # Outbound connectivity
    if command -v curl &>/dev/null; then
        if curl -s --connect-timeout 5 https://pypi.org >/dev/null 2>&1; then
            check_pass "Internet (HTTPS)" "reachable"
        else
            check_warn "Internet (HTTPS)" "cannot reach pypi.org"
        fi
    fi

    # Ping capability
    if [[ "$CAN_RAW_SOCKET" == "true" ]]; then
        check_pass "Ping method" "raw ICMP (best)"
    elif command -v ping &>/dev/null; then
        check_pass "Ping method" "subprocess (fallback)"
    else
        check_warn "Ping method" "TCP connect only"
    fi

    # Firewall hints
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" ]]; then
        if command -v ufw &>/dev/null; then
            local ufw_status; ufw_status=$(sudo ufw status 2>/dev/null | head -1 || echo "unknown")
            check_pass "Firewall (ufw)" "$ufw_status"
        elif command -v firewall-cmd &>/dev/null; then
            check_pass "Firewall" "firewalld detected"
        elif command -v iptables &>/dev/null; then
            check_pass "Firewall" "iptables available"
        fi
    fi

    check_summary
}

# ── Generate Report ──
generate_report() {
    local report_file="${1:-$TERMLITE_LOG_DIR/system-report-$(timestamp).txt}"
    ensure_dir "$(dirname "$report_file")"
    {
        echo "═══ TermLite System Report ═══"
        echo "Generated: $(iso_timestamp)"
        echo "Version:   $TERMLITE_VERSION"
        echo ""
        echo "── Platform ──"
        platform_summary
        echo ""
        echo "── Quick Check ──"
        check_quick 2>&1
        echo ""
        echo "── Network ──"
        check_network 2>&1
    } > "$report_file" 2>&1
    echo "$report_file"
}
