# kill-switch — agent instructions

This repo is governed by the Mitya coding profile (v1.1.0).
All changes must satisfy the 12-rule gate before landing.

The canonical profile lives at: OpenSesh95/mitya/_system/coding-profile.md

## Rules (summary — see Mitya for the full profile)

1. Plain-language PR explanation
2. No new special cases; regressions are stops
3. Claims carry evidence or are marked [unverified]
4. Measure before optimizing
5. Ship the smallest complete thing
6. Privacy and authority are architectural
7. Test before landing
8. Surface blockers early, once, with the fix
9. Style matches reference exemplars
10. Codebase consistency — fit existing patterns
11. Code-level documentation — module face carries contract
12. Landing integrity — CI green, landed bytes = reviewed bytes

## Repo-specific rules

- stdlib-only. No runtime dependencies. Dev dependencies (pytest, ruff) only.
- Fail-closed is the default. Any change that makes fail-open the default
  without explicit operator opt-in fails the gate.
- HTTPS required for HTTP sources (except localhost). Any change relaxing this
  fails the gate.
- Atomic writes (os.replace) for state files. Any change to non-atomic writes
  fails the gate.
