# Changelog

All notable changes are recorded here. This project follows semantic versioning.

## 0.1.0 — 2026-12-29

- Core library: `KillSwitch`, `Decision` (frozen dataclass), `Killed` exception.
- Three source types: `EnvSource`, `FileSource`, `HttpSource` — checked in
  registration order, fail-closed by default.
- Scope hierarchy: `*` → `kind` → `kind:name`. First match wins.
- CLI: `check`, `status`, `trip`, `reset`, `run` subcommands.
- Library API: `guard()` context manager, `require()` decorator, `audit()`
  JSONL logger, `run()` subprocess wrapper with SIGTERM→SIGKILL.
- Atomic state file writes via `os.replace`.
- HTTPS required for HTTP sources (localhost exempt).
- Exit code 75 (`EX_TEMPFAIL`) for killed decisions.
- 12 test functions covering all source types, fail-closed/fail-open, CLI
  round-trips, subprocess management, and scope validation.
- CI on Python 3.10–3.13 with ruff linting.
- Zero runtime dependencies (stdlib-only).
