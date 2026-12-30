# kill-switch

**One place to stop your jobs and agents, and a default that fails closed.** Every cron job, worker and agent loop asks the switch before it acts. Flip a scope and everything under it stops starting, and running commands are stopped mid-flight.

When you run unattended automation, "how do I make it all stop right now?" needs an answer that works at 2 a.m. from a phone. This is that answer, in ~300 lines of standard-library Python.

## 🏗️ Architecture

Every caller asks `KillSwitch.check(scope)`. It reads the sources in order (environment, state file, HTTPS URL); the first one that kills a matching scope wins, and a source that can't be read counts as killed unless fail-open is set.

```mermaid
flowchart LR
    env["EnvSource<br/>KILLSWITCH_* variables"] --> check
    file[("FileSource<br/>JSON state file")] --> check
    http["HttpSource<br/>HTTPS URL, cached ttl"] --> check
    check{"KillSwitch.check(scope)<br/>* / kind / kind:name"} -->|"Decision"| callers
    callers["ensure() · guard() · @require() · run()"] -->|killed| killed["Killed exception<br/>or exit 75"]
    callers -->|live| work["your job or agent step"]
    run["run(scope, argv)"] -->|"polls check(), SIGTERM on trip"| child["subprocess"]
    cli["kill-switch check / status / trip / reset / run"] --> check
    cli -->|"trip / reset: atomic write"| file
    callers -->|"audit()"| audit[("KILLSWITCH_AUDIT<br/>JSONL log")]
```

- `src/killswitch/sources.py`: `EnvSource`, `FileSource`, `HttpSource`
- `src/killswitch/core.py`: `KillSwitch`, `Decision`, `Killed`, `EXIT_KILLED` (75)
- `src/killswitch/cli.py`: `check`, `status`, `trip`, `reset`, `run`
- More detail: `docs/ARCHITECTURE.md`

## How it decides

- **Scopes:** `*` (everything), a kind like `job` or `agent` (every `job:<name>`), or one `kind:name`.
- **Sources, checked in order:** environment variables, a JSON state file, an HTTPS URL. Any source that says killed wins.
- **Unreadable means killed.** A corrupt file or an unreachable URL (after its cache expires) reads as killed unless you opt into `KILLSWITCH_FAIL_OPEN=1`. A missing file means nothing is set, so a fresh host still runs.
- **Exit code 75** (`EX_TEMPFAIL`) when refused, so schedulers read it as "later", not "crashed".

## Quick start

```bash
pip install .
export KILLSWITCH_FILE=/etc/killswitch/state.json

kill-switch run job:nightly-backup -- ./backup.sh       # runs, and is stopped if the switch trips
kill-switch trip job --reason "storage migration"         # freeze every job
kill-switch check job:nightly-backup; echo $?             # 75
kill-switch reset job
kill-switch status
```

In code:

```python
from killswitch import KillSwitch, Killed

ks = KillSwitch.from_env()

@ks.require("agent:mailer")
def send_digest(): ...

with ks.guard("job:sync"):
    sync_everything()

if ks.check("job:sweep"):           # a Decision; truthy when killed
    print("skipping:", ks.check("job:sweep").reason)
```

## Configuration

| Variable | Meaning |
|---|---|
| `KILLSWITCH=1` | kill everything (the fastest manual stop) |
| `KILLSWITCH_SCOPES` | comma list of scopes to kill |
| `KILLSWITCH_FILE` | JSON state file (see `examples/killswitch.json`) |
| `KILLSWITCH_URL` | HTTPS URL serving the same JSON (a Worker, a bucket) |
| `KILLSWITCH_HTTP_TOKEN` | optional bearer token for that URL |
| `KILLSWITCH_FAIL_OPEN=1` | treat unreadable sources as "not killed" |
| `KILLSWITCH_AUDIT` | JSONL file recording trips, resets, refusals and stops |

## A remote switch you can flip from your phone

Serve the JSON from anywhere you can edit on the go: a private gist raw URL, an object in a bucket, or a 20-line Cloudflare Worker backed by KV. Point `KILLSWITCH_URL` at it. Responses are cached for 30 s, so an outage of the switch host doesn't hammer it, and a long outage fails closed.

## Production notes

- Writes to the state file are atomic (`os.replace`), so readers never see half a file.
- `run` sends SIGTERM, waits 10 s, then SIGKILL. Make long jobs idempotent so a stop is safe.
- Keep the state file writable only by the operator account; jobs need read access only.

## Development

```bash
pip install -e ".[dev]" && ruff check src tests && pytest -q
```

## License

Apache-2.0
