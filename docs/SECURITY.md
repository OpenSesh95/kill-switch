# Security

## TLDR

kill-switch is a local decision library with no network listeners, no
credentials storage, and no privileged operations. Its security boundary is
the host it runs on.

## Threat model

| Concern | Posture |
|---|---|
| State file tampering | The file must be writable only by operators. Jobs need read-only access. `os.replace` prevents partial reads. |
| HTTP source spoofing | HTTPS required (except localhost). Optional bearer token via `KILLSWITCH_HTTP_TOKEN`. |
| Fail-open abuse | Fail-open is opt-in (`KILLSWITCH_FAIL_OPEN=1`). Default is fail-closed. |
| Subprocess escape | `run` sends SIGTERM, waits 10 s, then SIGKILL. No shell expansion — arguments are passed as a list. |
| Audit log integrity | `audit()` appends JSONL. The log file should be append-only via filesystem permissions. |

## What this library does NOT do

- Accept network connections
- Store or manage credentials (the HTTP bearer token is read from an env var)
- Run with elevated privileges
- Execute user-supplied code (scopes are validated against a strict regex)

## Scope validation

Scopes match `^(\*|[a-z][a-z0-9_-]*(:[a-z0-9][a-z0-9._-]*)?)$`. Invalid
scopes are refused at construction time, not at check time.

## Reporting

If you discover a security issue, open a private advisory on the GitHub repo.
