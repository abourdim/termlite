# ADR 003: Interactive Menu + CLI Dual Interface

**Status:** Accepted
**Date:** Phase 0
**Context:** Helm needs to serve both interactive users (exploring features) and scripting/automation (CI/CD, cron jobs).

## Decision

Every Helm feature is accessible in two ways:

1. **Interactive mode** (`./helm.sh`): Full-screen menu with submenus, colors, spinners.
2. **CLI mode** (`./helm.sh <command> [options]`): Direct execution, scriptable, pipe-friendly.

Detection: if `$# > 0`, CLI mode. Otherwise, interactive.

## Alternatives Considered

- **Interactive only:** Blocks automation. Can't use in CI.
- **CLI only:** Intimidating for new users. No discoverability.
- **Separate scripts:** `helm-menu.sh` + `helm-cli.sh`. Code duplication.

## Consequences

- Every function must work with and without terminal colors (respect `$NO_COLOR`).
- Exit codes must be meaningful for scripting (0=success, 1=error, 2=missing dep).
- Interactive mode can call the same functions as CLI mode, no separate code paths.

## What I Learned

The `is_interactive` check pattern (`[[ -t 1 ]]` or `$# == 0`) is simple but powerful. Building CLI-first and wrapping with menus is easier than the reverse.
