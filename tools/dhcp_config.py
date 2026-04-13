#!/usr/bin/env python3
"""
TermLite — DHCP Config TUI
Interactive editor for ~/.config/termlite/dhcp.conf
Same config file used by the web UI.
"""
import json
import sys
from pathlib import Path

CONF_FILE = Path.home() / ".config" / "termlite" / "dhcp.conf"

FIELDS = [
    ("pool_start",   "Pool Start ",  "192.168.100.100"),
    ("pool_end",     "Pool End   ",  "192.168.100.200"),
    ("subnet_mask",  "Subnet Mask",  "255.255.255.0"),
    ("gateway",      "Gateway    ",  "192.168.100.1"),
    ("dns",          "DNS Server ",  "8.8.8.8"),
    ("domain",       "Domain     ",  "termlite.local"),
    ("lease_time",   "Lease (sec)",  "3600"),
    ("server_ip",    "Server IP  ",  "192.168.100.1"),
]

GREEN = "\033[32m"
DIM   = "\033[2m"
BOLD  = "\033[1m"
RESET = "\033[0m"
CYAN  = "\033[36m"


def load_conf() -> dict:
    if CONF_FILE.exists():
        try:
            return json.loads(CONF_FILE.read_text())
        except Exception as e:
            print(f"{BOLD}Warning:{RESET} Failed to load {CONF_FILE}: {e}")
    return {}


def save_conf(cfg: dict) -> bool:
    try:
        CONF_FILE.parent.mkdir(parents=True, exist_ok=True)
        # Merge with existing to preserve keys not in FIELDS (like reservations)
        existing = load_conf()
        existing.update(cfg)
        CONF_FILE.write_text(json.dumps(existing, indent=2) + "\n")
        return True
    except Exception as e:
        print(f"\033[31mError:{RESET} {e}")
        return False


def print_header():
    print(f"\n{GREEN}{BOLD}  TermLite v1.1 — DHCP Config{RESET}")
    print(f"  {DIM}{CONF_FILE}{RESET}\n")


def print_current(cfg: dict):
    print(f"  {DIM}Current configuration:{RESET}")
    for key, label, default in FIELDS:
        val = cfg.get(key, default)
        print(f"    {CYAN}{label}{RESET}  {val}")
    print()


def edit_config(cfg: dict) -> dict:
    print(f"  {DIM}Press Enter to keep current value, or type new value.{RESET}\n")
    new_cfg = dict(cfg)
    for key, label, default in FIELDS:
        current = cfg.get(key, default)
        prompt = f"  {label} [{GREEN}{current}{RESET}]: "
        try:
            val = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Cancelled.")
            return cfg
        if val:
            # Convert lease_time to int
            if key == "lease_time":
                try:
                    val = int(val)
                except ValueError:
                    print(f"    {DIM}Invalid number, keeping {current}{RESET}")
                    val = current
            new_cfg[key] = val
        else:
            new_cfg[key] = current
    return new_cfg


def main():
    cfg = load_conf()

    if len(sys.argv) > 1 and sys.argv[1] == "--show":
        print_header()
        print_current(cfg)
        return

    print_header()
    print_current(cfg)

    new_cfg = edit_config(cfg)

    # Show diff
    changed = False
    for key, label, default in FIELDS:
        old = str(cfg.get(key, default))
        new = str(new_cfg.get(key, default))
        if old != new:
            if not changed:
                print(f"\n  {BOLD}Changes:{RESET}")
            print(f"    {label}  {DIM}{old}{RESET} -> {GREEN}{new}{RESET}")
            changed = True

    if not changed:
        print(f"\n  {DIM}No changes.{RESET}")
        return

    try:
        confirm = input(f"\n  Save? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n  Cancelled.")
        return

    if confirm in ("", "y", "yes"):
        if save_conf(new_cfg):
            print(f"  {GREEN}Saved to {CONF_FILE}{RESET}")
            print(f"  {DIM}Restart DHCP server to apply changes.{RESET}")
        else:
            print(f"  \033[31mFailed to save.{RESET}")
    else:
        print(f"  {DIM}Discarded.{RESET}")


if __name__ == "__main__":
    main()
