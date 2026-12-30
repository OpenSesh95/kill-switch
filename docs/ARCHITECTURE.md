# Architecture

## TLDR

Three source types (env, file, HTTP) feed a single `KillSwitch` that answers
one question: is this scope killed? The answer is a `Decision` — frozen,
cacheable, loggable. Everything else (guard, decorator, CLI, run) wraps that
one call.

## Parts

```
 ┌───────────┐  ┌───────────┐  ┌───────────┐
 │ EnvSource │  │ FileSource│  │ HttpSource│
 └─────┬─────┘  └─────┬─────┘  └─────┬─────┘
       │               │               │
       └───────┬───────┘───────┬───────┘
               ▼               ▼
        ┌──────────────────────────┐
        │       KillSwitch         │
        │  .check(scope) → Decision│
        │  .ensure(scope)          │
        │  .guard(scope)           │
        │  .require(scope)         │
        │  .run(scope, cmd)        │
        │  .audit(scope, event)    │
        └──────────────────────────┘
               │
     ┌─────────┼─────────┐
     ▼         ▼         ▼
  Decision   Killed    CLI
  (frozen)  (exception) (argparse)
```

## Decision flow

1. **Scope resolution.** `check("job:backup")` asks: is `*` killed? is
   `job` killed? is `job:backup` killed? First match wins.
2. **Source ordering.** Sources are checked in registration order. The first
   source that returns a killed decision for any matching scope wins.
   Remaining sources are not consulted.
3. **Fail-closed.** If a source raises an error (corrupt file, unreachable
   URL, expired cache), the scope reads as killed — unless
   `KILLSWITCH_FAIL_OPEN=1` is set.
4. **Decision is frozen.** A `Decision` is a frozen dataclass: `.killed`,
   `.scope`, `.reason`, `.source`. It is truthy when killed. It is safe to
   log, serialize, and cache.

## File layout

```
src/killswitch/
├── __init__.py      Public API surface and version
├── core.py          KillSwitch, Decision, Killed, _matches()
├── sources.py       EnvSource, FileSource, HttpSource
└── cli.py           argparse CLI: check, status, trip, reset, run
```

## Invariants

- **No dependencies.** stdlib-only. `urllib.request` for HTTP, `json` for
  state, `os.replace` for atomic writes, `signal` for subprocess management.
- **No global state.** `KillSwitch.from_env()` is a convenience constructor,
  not a singleton.
- **Fail-closed by default.** The safe failure mode for unattended automation
  is "stop." The operator must opt into fail-open explicitly.
- **Exit code 75.** `EX_TEMPFAIL` tells schedulers "try again later" rather
  than "the job is broken."
- **Atomic writes.** `FileSource.trip()` and `.reset()` use `os.replace` so
  readers never see a partial file.
- **HTTPS required.** `HttpSource` refuses plain HTTP except for localhost
  development.
