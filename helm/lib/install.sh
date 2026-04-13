#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Smart Installer
# Cross-platform: Linux (apt/dnf/pacman), MSYS2, Git Bash
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_INSTALL_LOADED:-}" ]] && return 0
_INSTALL_LOADED=1

# ── System Packages ──
install_system_packages() {
    msg_bold "System packages"
    case "$TERMLITE_PLATFORM" in
        "$PLATFORM_LINUX")
            local pkgs="python3 python3-pip python3-venv git openssl curl"
            case "$TERMLITE_PKG_MGR" in
                apt)
                    msg "Installing via apt..."
                    sudo apt-get update -qq
                    sudo apt-get install -y -qq $pkgs
                    ;;
                dnf)
                    msg "Installing via dnf..."
                    sudo dnf install -y -q python3 python3-pip git openssl curl
                    ;;
                pacman)
                    msg "Installing via pacman..."
                    sudo pacman -S --noconfirm --needed python python-pip git openssl curl
                    ;;
                *)
                    msg_warn "Unknown package manager. Install manually: $pkgs"
                    return 1
                    ;;
            esac
            ;;
        "$PLATFORM_MSYS2")
            msg "Installing MSYS2 UCRT64 packages..."
            pacman -S --noconfirm --needed \
                mingw-w64-ucrt-x86_64-python \
                mingw-w64-ucrt-x86_64-python-pip \
                mingw-w64-ucrt-x86_64-python-cryptography \
                mingw-w64-ucrt-x86_64-openssl \
                git curl

            # pydantic-core, watchfiles etc. need Rust to compile from source
            # (no pre-built wheels for Python 3.13+/MSYS2)
            if ! command -v rustc &>/dev/null; then
                msg "Installing Rust toolchain (needed for pydantic-core)..."
                pacman -S --noconfirm --needed mingw-w64-ucrt-x86_64-rust 2>/dev/null \
                    && msg_ok "Rust installed" \
                    || msg_warn "Rust not available via pacman — pydantic may fail to build"
            else
                msg_ok "Rust already available: $(rustc --version 2>/dev/null | head -1)"
            fi
            ;;
        "$PLATFORM_MACOS")
            if command -v brew &>/dev/null; then
                msg "Installing via Homebrew..."
                brew install python@3.12 openssl curl 2>/dev/null || true
            else
                msg_warn "Homebrew not found. Install from https://brew.sh then re-run."
                msg_warn "Or install Python from https://python.org"
            fi
            ;;
        "$PLATFORM_GITBASH")
            msg_warn "Git Bash: Install Python from python.org"
            msg_warn "Ensure python3 and pip3 are in PATH"
            if command -v winget &>/dev/null; then
                msg "Attempting winget install..."
                winget install Python.Python.3.12 --silent 2>/dev/null || true
            elif command -v choco &>/dev/null; then
                msg "Attempting choco install..."
                choco install python3 -y 2>/dev/null || true
            fi
            ;;
    esac
    msg_ok "System packages done"
}

# ── Virtual Environment ──
create_venv() {
    msg_bold "Virtual environment"

    # On MSYS2, check if existing venv has system-site-packages
    if [[ -d "$TERMLITE_VENV" && "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" ]]; then
        local cfg_file="$TERMLITE_VENV/pyvenv.cfg"
        if [[ -f "$cfg_file" ]] && ! grep -qi "include-system-site-packages = true" "$cfg_file" 2>/dev/null; then
            msg_warn "Existing venv missing --system-site-packages (needed for MSYS2)"
            msg "Recreating venv to include system packages..."
            rm -rf "$TERMLITE_VENV"
        fi
    fi

    if [[ -d "$TERMLITE_VENV" ]]; then
        msg_ok "Already exists: $TERMLITE_VENV"
        return 0
    fi
    if [[ -z "$TERMLITE_PYTHON" ]]; then
        die "Python not found. Cannot create virtual environment."
    fi
    local venv_flags=""
    # On MSYS2, use --system-site-packages so pacman-installed Python
    # packages (cryptography, etc.) are visible inside the venv
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" ]]; then
        venv_flags="--system-site-packages"
        msg_dim "MSYS2: using --system-site-packages for native package access"
    fi
    spinner_start "Creating virtual environment..."
    "$TERMLITE_PYTHON" -m venv $venv_flags "$TERMLITE_VENV" 2>/dev/null
    local rc=$?
    spinner_stop
    if [[ $rc -eq 0 ]]; then
        msg_ok "Created: $TERMLITE_VENV"
    else
        die "Failed to create virtual environment"
    fi
}

# ── Get venv Python ──
venv_python() {
    # Linux venv layout
    if [[ -f "$TERMLITE_VENV/bin/python" ]]; then
        echo "$TERMLITE_VENV/bin/python"
    # Windows/MSYS2 venv layout
    elif [[ -f "$TERMLITE_VENV/Scripts/python.exe" ]]; then
        echo "$TERMLITE_VENV/Scripts/python.exe"
    elif [[ -f "$TERMLITE_VENV/Scripts/python" ]]; then
        echo "$TERMLITE_VENV/Scripts/python"
    else
        echo "$TERMLITE_PYTHON"
    fi
}

venv_pip() {
    echo "$(venv_python) -m pip"
}

# ── Run pip safely ──
_run_pip() {
    local vpy="$1"; shift
    "$vpy" -m pip "$@"
}

# ── Python Dependencies ──
install_python_deps() {
    msg_bold "Python dependencies"

    # On MSYS2, use alternate requirements that avoid Rust-dependent builds
    local req="$TERMLITE_ROOT/requirements.txt"
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" && -f "$TERMLITE_ROOT/requirements-msys2.txt" ]]; then
        req="$TERMLITE_ROOT/requirements-msys2.txt"
        msg_dim "MSYS2: using requirements-msys2.txt (no uvicorn[standard] extras)"
    fi

    if [[ ! -f "$req" ]]; then
        msg_warn "requirements file not found, skipping"
        return 0
    fi
    local vpy; vpy=$(venv_python)
    local pip_log="$TERMLITE_LOG_DIR/pip-install.log"
    ensure_dir "$TERMLITE_LOG_DIR"
    : > "$pip_log"  # truncate log

    # Check pip works at all
    if ! _run_pip "$vpy" --version &>/dev/null; then
        msg_err "pip not available in venv: $vpy"
        msg_dim "Try: $vpy -m ensurepip"
        "$vpy" -m ensurepip 2>&1 | tail -3
        if ! _run_pip "$vpy" --version &>/dev/null; then
            msg_err "Cannot fix pip. Install manually."
            return 1
        fi
    fi

    msg "Upgrading pip..."
    _run_pip "$vpy" install --upgrade pip setuptools wheel -q 2>>"$pip_log" || true

    msg "Installing packages from requirements.txt..."
    # --prefer-binary: avoid compiling C extensions from source
    _run_pip "$vpy" install --prefer-binary -r "$req" 2>&1 | tee -a "$pip_log"
    local rc=${PIPESTATUS[0]}

    if [[ $rc -eq 0 ]]; then
        msg_ok "All packages installed"
    else
        msg_err "Some packages failed to install"
        msg_dim "Full log: $pip_log"

        # Retry individually so partial installs work
        msg "Retrying packages individually..."
        while IFS= read -r pkg; do
            [[ "$pkg" =~ ^#.*$ || -z "$pkg" ]] && continue
            # strip inline comments and whitespace
            pkg=$(echo "$pkg" | sed 's/#.*//;s/[[:space:]]*$//')
            [[ -z "$pkg" ]] && continue
            if _run_pip "$vpy" install --prefer-binary "$pkg" 2>>"$pip_log"; then
                msg_ok "  $pkg"
            else
                msg_err "  $pkg"
                # Show why it failed
                _run_pip "$vpy" install --prefer-binary "$pkg" 2>&1 | tail -3 | while IFS= read -r line; do
                    msg_dim "    $line"
                done
            fi
        done < "$req"
    fi

    # MSYS2 hint: some packages come from pacman, not pip
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" ]]; then
        msg_dim "MSYS2: if packages fail, try: pacman -S mingw-w64-ucrt-x86_64-python-<package>"
    fi
}

# ── TLS Certificate ──
generate_tls_cert() {
    msg_bold "TLS certificate"
    local cert_dir="$TERMLITE_CONFIG_DIR"
    local cert="$cert_dir/cert.pem"
    local key="$cert_dir/key.pem"
    ensure_dir "$cert_dir"
    if [[ -f "$cert" && -f "$key" ]]; then
        msg_ok "Certificate already exists"
        return 0
    fi
    if ! command -v openssl &>/dev/null; then
        msg_warn "OpenSSL not found, skipping TLS cert"
        return 1
    fi

    # Use config file approach (works on all OpenSSL versions incl. MSYS2)
    local ssl_cnf="$cert_dir/_openssl.cnf"
    cat > "$ssl_cnf" <<SSLEOF
[req]
default_bits = 2048
prompt = no
default_md = sha256
distinguished_name = dn
x509_extensions = v3_ext

[dn]
CN = localhost
O = TermLite

[v3_ext]
subjectAltName = DNS:localhost,IP:127.0.0.1
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
SSLEOF

    msg "Generating self-signed certificate..."
    local ssl_err
    # On MSYS2, prevent path mangling for openssl args
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" ]]; then
        ssl_err=$(MSYS2_ARG_CONV_EXCL="*" openssl req -x509 -newkey rsa:2048 -nodes \
            -keyout "$key" -out "$cert" \
            -days 365 -config "$ssl_cnf" 2>&1)
    else
        ssl_err=$(openssl req -x509 -newkey rsa:2048 -nodes \
            -keyout "$key" -out "$cert" \
            -days 365 -config "$ssl_cnf" 2>&1)
    fi
    local rc=$?
    rm -f "$ssl_cnf"

    if [[ $rc -eq 0 && -f "$cert" && -f "$key" ]]; then
        chmod 600 "$key" 2>/dev/null || true
        msg_ok "Certificate generated (365 days)"
    else
        msg_err "Certificate generation failed"
        # Show the actual error instead of hiding it
        if [[ -n "$ssl_err" ]]; then
            echo "$ssl_err" | tail -5 | while IFS= read -r line; do
                msg_dim "  $line"
            done
        fi
        msg_dim "Try manually: openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 365"
        return 1
    fi
}

# ── Default Config ──
create_default_config() {
    msg_bold "Configuration"
    local cfg; cfg=$(config_file_path)
    ensure_dir "$(dirname "$cfg")"
    if [[ -f "$cfg" ]]; then
        msg_ok "Config already exists"
        return 0
    fi
    cp "$TERMLITE_ROOT/helm/templates/config.default.toml" "$cfg" 2>/dev/null
    if [[ -f "$cfg" ]]; then
        msg_ok "Default config created: $cfg"
    else
        msg_warn "Could not create config (template missing?)"
    fi
}

# ── Database Init ──
init_database() {
    msg_bold "Database"
    ensure_dir "$TERMLITE_DATA_DIR"
    if [[ -f "$TERMLITE_DB" ]]; then
        msg_ok "Database already exists"
        return 0
    fi

    # Try venv python first, then system python (sqlite3 is stdlib)
    local py=""
    local vpy; vpy=$(venv_python)
    if [[ -n "$vpy" ]] && "$vpy" -c "import sqlite3" 2>/dev/null; then
        py="$vpy"
    elif "$TERMLITE_PYTHON" -c "import sqlite3" 2>/dev/null; then
        py="$TERMLITE_PYTHON"
    elif python3 -c "import sqlite3" 2>/dev/null; then
        py="python3"
    elif python -c "import sqlite3" 2>/dev/null; then
        py="python"
    fi

    if [[ -z "$py" ]]; then
        msg_err "No Python with sqlite3 available"
        return 1
    fi

    msg "Initializing database with: $py"

    # Write init script to temp file (avoids MSYS2 arg mangling on -c)
    local init_script="$TERMLITE_DATA_DIR/_db_init.py"
    cat > "$init_script" << 'PYEOF'
import sqlite3, os, sys
db = sys.argv[1]
os.makedirs(os.path.dirname(db), exist_ok=True)
conn = sqlite3.connect(db)
c = conn.cursor()
c.execute('PRAGMA journal_mode=WAL')
c.execute('''CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT DEFAULT (datetime("now"))
)''')
c.execute('''CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    host TEXT NOT NULL,
    port INTEGER DEFAULT 22,
    username TEXT,
    auth_type TEXT DEFAULT "password",
    protocol TEXT DEFAULT "ssh",
    created_at TEXT DEFAULT (datetime("now")),
    updated_at TEXT DEFAULT (datetime("now"))
)''')
c.execute('''CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL,
    ts TEXT DEFAULT (datetime("now"))
)''')
c.execute('''CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    detail TEXT,
    ts TEXT DEFAULT (datetime("now"))
)''')
c.execute('INSERT OR IGNORE INTO schema_version (version) VALUES (1)')
conn.commit()
conn.close()
print('OK')
PYEOF

    "$py" "$init_script" "$TERMLITE_DB" 2>&1
    local rc=$?
    rm -f "$init_script"

    if [[ $rc -eq 0 && -f "$TERMLITE_DB" ]]; then
        msg_ok "Database initialized: $TERMLITE_DB"
    else
        msg_err "Database initialization failed"
        return 1
    fi
}

# ── Post-Install Verification ──
verify_installation() {
    msg_bold "Verification"
    local vpy; vpy=$(venv_python)
    local pass=0 fail=0

    # Import test — only packages that are in requirements.txt
    local pkgs=("fastapi" "uvicorn" "asyncssh" "cryptography" "pydantic")
    for pkg in "${pkgs[@]}"; do
        if "$vpy" -c "import ${pkg//-/_}" 2>/dev/null; then
            msg_ok "  $pkg"
            (( pass++ ))
        else
            msg_err "  Cannot import: $pkg"
            # Show actual error
            "$vpy" -c "import ${pkg//-/_}" 2>&1 | tail -1 | while IFS= read -r line; do
                msg_dim "    $line"
            done
            (( fail++ ))
        fi
    done

    # stdlib sqlite3 (should always work)
    if "$vpy" -c "import sqlite3; sqlite3.connect(':memory:').execute('SELECT 1')" 2>/dev/null; then
        msg_ok "  sqlite3 (stdlib)"
        (( pass++ ))
    else
        msg_err "  sqlite3 broken"
        (( fail++ ))
    fi

    # Crypto self-test (only if cryptography imported)
    if "$vpy" -c "
from cryptography.fernet import Fernet
key = Fernet.generate_key()
f = Fernet(key)
enc = f.encrypt(b'termlite-test')
dec = f.decrypt(enc)
assert dec == b'termlite-test'
" 2>/dev/null; then
        msg_ok "  Crypto self-test"
        (( pass++ ))
    else
        msg_warn "  Crypto self-test failed"
        if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" ]]; then
            msg_dim "  MSYS2: try 'pacman -S mingw-w64-ucrt-x86_64-python-cryptography'"
        fi
        (( fail++ ))
    fi

    echo ""
    if [[ $fail -eq 0 ]]; then
        msg_ok "All ${pass} checks passed"
    else
        msg_err "${fail} checks failed, ${pass} passed"
        msg_dim "Run: $(venv_python) -m pip install -r requirements.txt"
        return 1
    fi
}

# ── Full Install ──
install_all() {
    banner
    msg_bold "TermLite Installation"
    hr
    echo ""
    step_init 7

    step "System packages"
    install_system_packages

    # Re-detect after install
    find_python

    step "Virtual environment"
    create_venv

    step "Python dependencies"
    install_python_deps

    step "TLS certificate"
    generate_tls_cert

    step "Configuration"
    create_default_config

    step "Database"
    init_database

    step "Verification"
    verify_installation

    echo ""
    hr
    msg_ok "${BOLD}Installation complete!${RESET}"
    msg "Run ${C}${BOLD}./helm.sh launch${RESET} to start TermLite"
    echo ""
}

# ── Update ──
update_deps() {
    msg_bold "Updating dependencies"
    local vpy; vpy=$(venv_python)
    local req="$TERMLITE_ROOT/requirements.txt"
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" && -f "$TERMLITE_ROOT/requirements-msys2.txt" ]]; then
        req="$TERMLITE_ROOT/requirements-msys2.txt"
    fi
    msg "Upgrading pip packages..."
    _run_pip "$vpy" install --upgrade --prefer-binary -r "$req" 2>&1 | tail -5
    msg_ok "Dependencies updated"
}

update_git() {
    if [[ "$GIT_AVAILABLE" != "true" ]]; then
        msg_err "Git not available"
        return 1
    fi
    cd "$TERMLITE_ROOT" || return 1
    msg "Fetching updates..."
    git fetch origin 2>/dev/null
    local behind; behind=$(git rev-list HEAD..origin/main --count 2>/dev/null || echo "0")
    if [[ "$behind" -eq 0 ]]; then
        msg_ok "Already up to date"
        return 0
    fi
    msg "  $behind commit(s) behind. Pulling..."
    git log --oneline HEAD..origin/main 2>/dev/null | head -10
    if confirm "Pull changes?"; then
        git pull origin main
        msg_ok "Updated"
        msg "Run ${C}./helm.sh install --update${RESET} to update dependencies"
    fi
}

# ── Uninstall ──
uninstall() {
    msg_warn "This will remove the TermLite virtual environment."
    if ! confirm_destructive "remove virtual environment and cached data" "DELETE"; then
        msg "Cancelled"
        return 0
    fi
    [[ -d "$TERMLITE_VENV" ]] && rm -rf "$TERMLITE_VENV" && msg_ok "Removed venv"
    [[ -d "$TERMLITE_CACHE_DIR" ]] && rm -rf "$TERMLITE_CACHE_DIR" && msg_ok "Removed cache"
    msg "Config and database preserved in: $TERMLITE_CONFIG_DIR / $TERMLITE_DATA_DIR"
    msg_ok "Uninstall complete"
}
