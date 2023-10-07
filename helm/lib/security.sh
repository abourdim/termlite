#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Security Management
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_SECURITY_LOADED:-}" ]] && return 0
_SECURITY_LOADED=1

security_change_password() {
    msg_bold "Change Master Password"
    local vpy; vpy=$(venv_python)
    if [[ ! -f "$vpy" ]] && ! command -v "$vpy" &>/dev/null; then
        msg_err "Python not available"
        return 1
    fi
    msg "This will re-encrypt all stored credentials."
    printf "  Current password: "; read -rs old_pw; echo; old_pw="${old_pw//$'\r'/}"
    printf "  New password:     "; read -rs new_pw; echo; new_pw="${new_pw//$'\r'/}"
    printf "  Confirm:          "; read -rs confirm_pw; echo; confirm_pw="${confirm_pw//$'\r'/}"
    if [[ "$new_pw" != "$confirm_pw" ]]; then
        msg_err "Passwords do not match"
        return 1
    fi
    msg "Password change will be implemented in Phase 3 (credential vault)"
    msg_warn "Placeholder — no credentials stored yet"
}

security_cert_menu() {
    msg_bold "TLS Certificate Management"
    local cert="$TERMLITE_CONFIG_DIR/cert.pem"
    local key="$TERMLITE_CONFIG_DIR/key.pem"
    if [[ -f "$cert" ]]; then
        msg_ok "Certificate exists"
        openssl x509 -noout -subject -issuer -dates -in "$cert" 2>/dev/null | while read -r line; do
            status_line "  " "$line"
        done
    else
        msg_warn "No certificate found"
    fi
    echo ""
    if confirm "Regenerate self-signed certificate?"; then
        rm -f "$cert" "$key"
        generate_tls_cert
    fi
}

security_keyring_status() {
    msg_bold "Keyring Status"
    status_line "Available" "$KEYRING_AVAILABLE"
    status_line "Platform" "$TERMLITE_PLATFORM"
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" ]]; then
        if command -v secret-tool &>/dev/null; then
            status_line "Backend" "GNOME Keyring (secret-tool)"
        else
            status_line "Backend" "Not detected"
        fi
    elif [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" || "$TERMLITE_PLATFORM" == "$PLATFORM_GITBASH" ]]; then
        status_line "Backend" "Windows Credential Manager"
    fi
}

security_audit_log() {
    msg_bold "Audit Log (last 20 entries)"
    local vpy; vpy=$(venv_python)
    if [[ ! -f "$TERMLITE_DB" ]]; then
        msg_warn "No database"
        return
    fi
    "$vpy" -c "
import sqlite3
conn = sqlite3.connect('$TERMLITE_DB')
rows = conn.execute('SELECT ts, action, detail FROM audit_log ORDER BY id DESC LIMIT 20').fetchall()
if not rows:
    print('  No audit entries yet')
else:
    for ts, action, detail in rows:
        print(f'  {ts}  {action:20s}  {detail or \"\"}')
conn.close()
" 2>/dev/null
}

security_selftest() {
    msg_bold "Security Self-Test"
    local vpy; vpy=$(venv_python)
    "$vpy" -c "
import sys
results = []

# Test 1: Fernet encrypt/decrypt
try:
    from cryptography.fernet import Fernet
    key = Fernet.generate_key()
    f = Fernet(key)
    ct = f.encrypt(b'test-secret-data')
    pt = f.decrypt(ct)
    assert pt == b'test-secret-data'
    results.append(('Fernet encrypt/decrypt', 'PASS'))
except Exception as e:
    results.append(('Fernet encrypt/decrypt', f'FAIL: {e}'))

# Test 2: Argon2 key derivation
try:
    import hashlib, os
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac('sha256', b'password', salt, 100000)
    assert len(key) == 32
    results.append(('Key derivation (PBKDF2)', 'PASS'))
except Exception as e:
    results.append(('Key derivation', f'FAIL: {e}'))

# Test 3: Random generation
try:
    import secrets
    token = secrets.token_urlsafe(32)
    assert len(token) > 30
    results.append(('Secure random', 'PASS'))
except Exception as e:
    results.append(('Secure random', f'FAIL: {e}'))

# Test 4: TLS available
try:
    import ssl
    ctx = ssl.create_default_context()
    results.append(('TLS/SSL module', 'PASS'))
except Exception as e:
    results.append(('TLS/SSL module', f'FAIL: {e}'))

for name, status in results:
    icon = '✓' if status == 'PASS' else '✗'
    print(f'  {icon} {name}: {status}')

fails = sum(1 for _, s in results if s != 'PASS')
sys.exit(1 if fails > 0 else 0)
" 2>/dev/null
    local rc=$?
    [[ $rc -eq 0 ]] && msg_ok "All security tests passed" || msg_err "Some tests failed"
}

security_menu() {
    show_menu "Security" \
        "a:Change master password" \
        "b:TLS certificates" \
        "c:Keyring status" \
        "d:Audit log" \
        "e:Security self-test" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) security_change_password ;;
        b|2) security_cert_menu ;;
        c|3) security_keyring_status ;;
        d|4) security_audit_log ;;
        e|5) security_selftest ;;
        q) return ;;
    esac
    pause
}
