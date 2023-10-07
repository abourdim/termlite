"""
TermLite — Platform Abstraction Layer
Python-side platform detection mirroring helm/lib/platform.sh
"""
from __future__ import annotations

import os
import sys
import shutil
import platform as _platform
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional


class Platform(Enum):
    LINUX = "linux"
    MSYS2 = "msys2_ucrt64"
    GITBASH = "gitbash"
    WINDOWS = "windows"
    UNKNOWN = "unknown"


@dataclass
class PlatformInfo:
    platform: Platform = Platform.UNKNOWN
    distro: str = "unknown"
    pkg_manager: str = ""
    python_version: str = ""
    can_raw_socket: bool = False
    keyring_available: bool = False
    config_dir: Path = field(default_factory=lambda: Path.home())
    data_dir: Path = field(default_factory=lambda: Path.home())
    log_dir: Path = field(default_factory=lambda: Path.home())
    cache_dir: Path = field(default_factory=lambda: Path.home())
    tools: dict = field(default_factory=dict)


def detect_platform() -> Platform:
    """Detect current platform."""
    if sys.platform.startswith("linux"):
        return Platform.LINUX
    msystem = os.environ.get("MSYSTEM", "")
    if msystem:
        return Platform.MSYS2 if "UCRT64" in msystem or "MINGW" in msystem else Platform.GITBASH
    if sys.platform == "win32":
        return Platform.WINDOWS
    if "MSYS" in _platform.system() or "MINGW" in _platform.system():
        return Platform.GITBASH
    return Platform.UNKNOWN


def detect_distro() -> tuple[str, str]:
    """Detect Linux distribution and package manager."""
    distro = "unknown"
    pkg_mgr = ""
    if sys.platform.startswith("linux"):
        try:
            with open("/etc/os-release") as f:
                for line in f:
                    if line.startswith("ID="):
                        distro = line.strip().split("=", 1)[1].strip('"')
                        break
        except FileNotFoundError:
            pass
        for mgr, cmd in [("apt", "apt-get"), ("dnf", "dnf"), ("pacman", "pacman")]:
            if shutil.which(cmd):
                pkg_mgr = mgr
                break
    return distro, pkg_mgr


def resolve_dirs(plat: Platform) -> tuple[Path, Path, Path, Path]:
    """Resolve config, data, log, cache directories."""
    base = "termlite"
    if plat == Platform.LINUX:
        config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / base
        data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / base
        log = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / base / "logs"
        cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / base
    elif plat in (Platform.MSYS2, Platform.GITBASH, Platform.WINDOWS):
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        localappdata = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        config = appdata / base
        data = localappdata / base / "data"
        log = localappdata / base / "logs"
        cache = localappdata / base / "cache"
    else:
        config = Path.home() / f".{base}"
        data = Path.home() / f".{base}" / "data"
        log = Path.home() / f".{base}" / "logs"
        cache = Path.home() / f".{base}" / "cache"
    return config, data, log, cache


def find_tools() -> dict[str, Optional[str]]:
    """Find external tools."""
    tools = {}
    for name, cmd in [
        ("freerdp", "xfreerdp"), ("vncviewer", "vncviewer"),
        ("nmap", "nmap"), ("stress_ng", "stress-ng"),
        ("certbot", "certbot"), ("openssl", "openssl"),
        ("git", "git"), ("sqlite3", "sqlite3"),
    ]:
        tools[name] = shutil.which(cmd)
    return tools


def get_platform_info() -> PlatformInfo:
    """Full platform detection."""
    plat = detect_platform()
    distro, pkg_mgr = detect_distro()
    config, data, log, cache = resolve_dirs(plat)
    can_raw = plat == Platform.LINUX and os.geteuid() == 0 if hasattr(os, "geteuid") else False
    keyring = plat in (Platform.MSYS2, Platform.GITBASH, Platform.WINDOWS) or shutil.which("secret-tool") is not None

    return PlatformInfo(
        platform=plat,
        distro=distro,
        pkg_manager=pkg_mgr,
        python_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        can_raw_socket=can_raw,
        keyring_available=keyring,
        config_dir=config,
        data_dir=data,
        log_dir=log,
        cache_dir=cache,
        tools=find_tools(),
    )


# Singleton
_info: Optional[PlatformInfo] = None


def get_info() -> PlatformInfo:
    global _info
    if _info is None:
        _info = get_platform_info()
    return _info
