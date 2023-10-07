# ADR 001: Platform Detection Methodology

**Status:** Accepted
**Date:** Phase 0
**Context:** TermLite must run on Linux, MSYS2 UCRT64, and Git Bash with graceful degradation.

## Decision

Implement a detection waterfall in both Bash (Helm) and Python (backend):

1. Check `$OSTYPE` → distinguishes linux-gnu vs msys/cygwin
2. Check `$MSYSTEM` → distinguishes UCRT64 vs other MSYS2 environments
3. Check for `pacman` + `/ucrt64` → confirms full MSYS2 vs Git Bash
4. Fallback to `uname -s` for edge cases

Both layers produce the same platform enum: `linux`, `msys2_ucrt64`, `gitbash`, `unknown`.

## Alternatives Considered

- **Python-only detection:** Would miss Bash-level differences in Helm. Need both layers.
- **Single `uname` check:** Insufficient. MSYS2 and Git Bash both report MINGW/MSYS.
- **Runtime feature detection only:** Slower, doesn't help with installation decisions.

## Consequences

- Every platform-specific operation goes through the abstraction layer.
- Two detection implementations to maintain (Bash + Python), but they're simple.
- New platforms require updating both layers.

## What I Learned

`$OSTYPE` alone is unreliable for MSYS2 environments. `$MSYSTEM` is the key discriminator.
