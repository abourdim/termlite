#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Platform Detection Layer
# Detects: Linux, MSYS2 UCRT64, Git Bash
# Provides: unified variables for paths, tools, capabilities
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_PLATFORM_LOADED:-}" ]] && return 0
_PLATFORM_LOADED=1

PLATFORM_LINUX="linux"
PLATFORM_MACOS="macos"
PLATFORM_MSYS2="msys2_ucrt64"
PLATFORM_GITBASH="gitbash"
PLATFORM_UNKNOWN="unknown"

detect_platform() {
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        TERMLITE_PLATFORM="$PLATFORM_LINUX"
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        TERMLITE_PLATFORM="$PLATFORM_MACOS"
    elif [[ -n "$MSYSTEM" && "$MSYSTEM" == "UCRT64" ]]; then
        TERMLITE_PLATFORM="$PLATFORM_MSYS2"
    elif [[ -n "$MSYSTEM" ]]; then
        TERMLITE_PLATFORM="$PLATFORM_MSYS2"
    elif [[ "$OSTYPE" == "msys" || "$OSTYPE" == "cygwin" ]]; then
        TERMLITE_PLATFORM="$PLATFORM_GITBASH"
    elif [[ "$(uname -s 2>/dev/null)" == "MINGW"* || "$(uname -s 2>/dev/null)" == "MSYS"* ]]; then
        if command -v pacman &>/dev/null && [[ -d "/ucrt64" ]]; then
            TERMLITE_PLATFORM="$PLATFORM_MSYS2"
        else
            TERMLITE_PLATFORM="$PLATFORM_GITBASH"
        fi
    else
        TERMLITE_PLATFORM="$PLATFORM_UNKNOWN"
    fi
    export TERMLITE_PLATFORM
}

detect_distro() {
    TERMLITE_DISTRO="unknown"
    TERMLITE_PKG_MGR=""
    [[ "$TERMLITE_PLATFORM" != "$PLATFORM_LINUX" ]] && return
    [[ -f /etc/os-release ]] && . /etc/os-release && TERMLITE_DISTRO="${ID:-unknown}"
    if command -v apt-get &>/dev/null; then TERMLITE_PKG_MGR="apt"
    elif command -v dnf &>/dev/null; then TERMLITE_PKG_MGR="dnf"
    elif command -v pacman &>/dev/null; then TERMLITE_PKG_MGR="pacman"
    elif command -v zypper &>/dev/null; then TERMLITE_PKG_MGR="zypper"
    elif command -v apk &>/dev/null; then TERMLITE_PKG_MGR="apk"
    fi
    export TERMLITE_DISTRO TERMLITE_PKG_MGR
}

find_python() {
    TERMLITE_PYTHON=""
    TERMLITE_PYTHON_VER=""
    local candidates=("python3" "python" "python3.12" "python3.11" "python3.10")
    [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" ]] && candidates=("/ucrt64/bin/python3" "/ucrt64/bin/python" "${candidates[@]}")
    for cmd in "${candidates[@]}"; do
        if command -v "$cmd" &>/dev/null; then
            local ver
            ver=$("$cmd" --version 2>&1 | grep -oE '[0-9]+\.[0-9]+' | head -1)
            local major=${ver%%.*} minor=${ver##*.}
            if [[ "$major" -ge 3 && "$minor" -ge 10 ]]; then
                TERMLITE_PYTHON="$cmd"
                TERMLITE_PYTHON_VER="$ver"
                break
            fi
        fi
    done
    TERMLITE_PIP=""
    if [[ -n "$TERMLITE_PYTHON" ]]; then
        if "$TERMLITE_PYTHON" -m pip --version &>/dev/null; then TERMLITE_PIP="$TERMLITE_PYTHON -m pip"
        elif command -v pip3 &>/dev/null; then TERMLITE_PIP="pip3"
        elif command -v pip &>/dev/null; then TERMLITE_PIP="pip"
        fi
    fi
    export TERMLITE_PYTHON TERMLITE_PYTHON_VER TERMLITE_PIP
}

resolve_dirs() {
    local base="termlite"
    case "$TERMLITE_PLATFORM" in
        "$PLATFORM_LINUX")
            TERMLITE_CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/$base"
            TERMLITE_DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/$base"
            TERMLITE_LOG_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/$base/logs"
            TERMLITE_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/$base"
            ;;
        "$PLATFORM_MACOS")
            TERMLITE_CONFIG_DIR="$HOME/.config/$base"
            TERMLITE_DATA_DIR="$HOME/.local/share/$base"
            TERMLITE_LOG_DIR="$HOME/.local/state/$base/logs"
            TERMLITE_CACHE_DIR="$HOME/Library/Caches/$base"
            ;;
        "$PLATFORM_MSYS2"|"$PLATFORM_GITBASH")
            local ad="${APPDATA:-$HOME/AppData/Roaming}"
            local lad="${LOCALAPPDATA:-$HOME/AppData/Local}"
            TERMLITE_CONFIG_DIR="$ad/$base"
            TERMLITE_DATA_DIR="$lad/$base/data"
            TERMLITE_LOG_DIR="$lad/$base/logs"
            TERMLITE_CACHE_DIR="$lad/$base/cache"
            ;;
        *)
            TERMLITE_CONFIG_DIR="$HOME/.$base"
            TERMLITE_DATA_DIR="$HOME/.$base/data"
            TERMLITE_LOG_DIR="$HOME/.$base/logs"
            TERMLITE_CACHE_DIR="$HOME/.$base/cache"
            ;;
    esac
    TERMLITE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
    TERMLITE_BACKEND="$TERMLITE_ROOT/backend"
    TERMLITE_FRONTEND="$TERMLITE_ROOT/frontend"
    TERMLITE_VENV="$TERMLITE_ROOT/.venv"
    TERMLITE_DB="$TERMLITE_DATA_DIR/termlite.db"
    export TERMLITE_CONFIG_DIR TERMLITE_DATA_DIR TERMLITE_LOG_DIR TERMLITE_CACHE_DIR
    export TERMLITE_ROOT TERMLITE_BACKEND TERMLITE_FRONTEND TERMLITE_VENV TERMLITE_DB
}

normalize_path() {
    local path="$1"
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" || "$TERMLITE_PLATFORM" == "$PLATFORM_GITBASH" ]]; then
        [[ "$path" =~ ^/([a-zA-Z])/ ]] && { echo "${BASH_REMATCH[1]}:/${path:3}"; return; }
    fi
    echo "$path"
}

to_unix_path() {
    local path="$1"
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" || "$TERMLITE_PLATFORM" == "$PLATFORM_GITBASH" ]]; then
        if [[ "$path" =~ ^([a-zA-Z]):[/\\] ]]; then
            local d="${BASH_REMATCH[1],,}"
            path="/${d}/${path:3}"
            echo "${path//\\//}"; return
        fi
    fi
    echo "$path"
}

detect_capabilities() {
    CAN_RAW_SOCKET=false
    [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" && ${EUID:-99} -eq 0 ]] && CAN_RAW_SOCKET=true
    CAN_UNICODE=false
    [[ "$(locale charmap 2>/dev/null)" == "UTF-8" || ""${LANG:-}"" == *"UTF-8"* || ""${LANG:-}"" == *"utf8"* ]] && CAN_UNICODE=true
    CAN_256COLOR=false
    local colors; colors=$(tput colors 2>/dev/null || echo 0)
    [[ "$colors" -ge 256 ]] && CAN_256COLOR=true
    KEYRING_AVAILABLE=false
    if [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" ]]; then
        { command -v secret-tool &>/dev/null || command -v gnome-keyring-daemon &>/dev/null; } && KEYRING_AVAILABLE=true
    elif [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MACOS" ]]; then
        command -v security &>/dev/null && KEYRING_AVAILABLE=true
    elif [[ "$TERMLITE_PLATFORM" == "$PLATFORM_MSYS2" || "$TERMLITE_PLATFORM" == "$PLATFORM_GITBASH" ]]; then
        KEYRING_AVAILABLE=true
    fi
    GIT_AVAILABLE=false; command -v git &>/dev/null && GIT_AVAILABLE=true
    OPENSSL_AVAILABLE=false; command -v openssl &>/dev/null && OPENSSL_AVAILABLE=true
    export CAN_RAW_SOCKET CAN_UNICODE CAN_256COLOR KEYRING_AVAILABLE GIT_AVAILABLE OPENSSL_AVAILABLE
}

find_external_tools() {
    TERMLITE_HAS_FREERDP=false; command -v xfreerdp &>/dev/null && TERMLITE_HAS_FREERDP=true
    TERMLITE_HAS_VNCVIEWER=false; command -v vncviewer &>/dev/null && TERMLITE_HAS_VNCVIEWER=true
    TERMLITE_HAS_NMAP=false; command -v nmap &>/dev/null && TERMLITE_HAS_NMAP=true
    TERMLITE_HAS_STRESSNG=false; command -v stress-ng &>/dev/null && TERMLITE_HAS_STRESSNG=true
    TERMLITE_HAS_CERTBOT=false; command -v certbot &>/dev/null && TERMLITE_HAS_CERTBOT=true
    export TERMLITE_HAS_FREERDP TERMLITE_HAS_VNCVIEWER TERMLITE_HAS_NMAP TERMLITE_HAS_STRESSNG TERMLITE_HAS_CERTBOT
}

platform_init() {
    detect_platform
    detect_distro
    find_python
    resolve_dirs
    detect_capabilities
    find_external_tools
}

platform_summary() {
    echo "Platform:    $TERMLITE_PLATFORM"
    [[ "$TERMLITE_PLATFORM" == "$PLATFORM_LINUX" ]] && echo "Distro:      $TERMLITE_DISTRO ($TERMLITE_PKG_MGR)"
    echo "Python:      ${TERMLITE_PYTHON:-NOT FOUND} ${TERMLITE_PYTHON_VER:+(v$TERMLITE_PYTHON_VER)}"
    echo "Pip:         ${TERMLITE_PIP:-NOT FOUND}"
    echo "Git:         $GIT_AVAILABLE"
    echo "OpenSSL:     $OPENSSL_AVAILABLE"
    echo "Raw sockets: $CAN_RAW_SOCKET"
    echo "Unicode:     $CAN_UNICODE"
    echo "256 colors:  $CAN_256COLOR"
    echo "Keyring:     $KEYRING_AVAILABLE"
    echo "Config:      $TERMLITE_CONFIG_DIR"
    echo "Data:        $TERMLITE_DATA_DIR"
    echo "Logs:        $TERMLITE_LOG_DIR"
    echo "── Optional ──"
    echo "FreeRDP:     $TERMLITE_HAS_FREERDP"
    echo "VNC:         $TERMLITE_HAS_VNCVIEWER"
    echo "nmap:        $TERMLITE_HAS_NMAP"
    echo "stress-ng:   $TERMLITE_HAS_STRESSNG"
    echo "certbot:     $TERMLITE_HAS_CERTBOT"
}
