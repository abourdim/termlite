# ADR 002: Bash Launcher Over Python

**Status:** Accepted
**Date:** Phase 0
**Context:** TermLite needs a launcher that can install, check, and manage the application. The launcher itself must work before Python dependencies are installed.

## Decision

Write the Helm launcher entirely in Bash.

**Reason:** The launcher installs Python, creates virtual environments, and manages dependencies. If the launcher were written in Python, it would depend on the very thing it needs to install. Bash is universally available on all three target platforms (Linux, MSYS2, Git Bash).

## Alternatives Considered

- **Python launcher:** Chicken-and-egg problem. Can't install Python with Python.
- **Makefile:** Cross-platform pain. Make works differently on MSYS2/Windows.
- **Node.js script:** Adds another dependency. Bash is already there.
- **PowerShell + Bash:** Two launchers to maintain. Bash works on all targets via MSYS2/Git Bash.

## Consequences

- Bash has limited string handling and no native JSON parsing. Keep Bash for orchestration, delegate complex logic to Python (once installed).
- Must test on all three platforms (POSIX differences between GNU bash and MSYS2 bash).
- No external Bash dependencies (no jq, no yq). Pure Bash + coreutils.

## What I Learned

Bash is the only language guaranteed to exist before installation begins on all three target platforms.
