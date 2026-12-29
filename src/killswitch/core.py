"""Combine sources into one decision per scope."""

from __future__ import annotations

import functools
import json
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .sources import EnvSource, FileSource, HttpSource, SourceError, validate_scope

EXIT_KILLED = 75  # EX_TEMPFAIL: schedulers treat it as "try again later", not a crash


@dataclass(frozen=True)
class Decision:
    scope: str
    killed: bool
    reason: str = ""
    source: str = ""

    def __bool__(self) -> bool:  # `if ks.check("job:x"):` reads as "is it killed?"
        return self.killed


class Killed(RuntimeError):
    def __init__(self, decision: Decision) -> None:
        super().__init__(f"{decision.scope} is killed by {decision.source}: {decision.reason}")
        self.decision = decision


def _matches(switch_scope: str, scope: str) -> bool:
    """'*' kills everything; 'job' kills every 'job:<name>'; 'job:backup' kills only itself."""
    if switch_scope == "*" or switch_scope == scope:
        return True
    return ":" not in switch_scope and scope.split(":", 1)[0] == switch_scope


class KillSwitch:
    def __init__(self, sources, fail_closed: bool = True, audit_path: str | Path | None = None) -> None:
        self.sources = list(sources)
        self.fail_closed = fail_closed
        self.audit_path = Path(audit_path) if audit_path else None

    @classmethod
    def from_env(cls, env: dict | None = None) -> KillSwitch:
        """KILLSWITCH_FILE, KILLSWITCH_URL and KILLSWITCH_FAIL_OPEN configure the defaults."""
        env = os.environ if env is None else env
        sources: list = [EnvSource(env=env)]
        if env.get("KILLSWITCH_FILE"):
            sources.append(FileSource(env["KILLSWITCH_FILE"]))
        if env.get("KILLSWITCH_URL"):
            sources.append(HttpSource(env["KILLSWITCH_URL"]))
        fail_open = env.get("KILLSWITCH_FAIL_OPEN", "").lower() in ("1", "true", "yes")
        return cls(sources, fail_closed=not fail_open, audit_path=env.get("KILLSWITCH_AUDIT"))

    def check(self, scope: str) -> Decision:
        validate_scope(scope)
        for src in self.sources:
            try:
                killed = src.killed()
            except SourceError as exc:
                if self.fail_closed:
                    return Decision(scope, True, f"source unreadable, failing closed ({exc})", src.name)
                continue
            for sw_scope, reason in sorted(killed.items()):
                if _matches(sw_scope, scope):
                    return Decision(scope, True, reason, src.name)
        return Decision(scope, False)

    def ensure(self, scope: str) -> None:
        d = self.check(scope)
        if d.killed:
            raise Killed(d)

    @contextmanager
    def guard(self, scope: str):
        self.ensure(scope)
        yield

    def require(self, scope: str):
        def deco(fn):
            @functools.wraps(fn)
            def wrapper(*a, **kw):
                self.ensure(scope)
                return fn(*a, **kw)
            return wrapper
        return deco

    def audit(self, event: dict) -> None:
        if not self.audit_path:
            return
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_path.open("a") as fh:
            fh.write(json.dumps({"ts": time.time(), **event}, sort_keys=True) + "\n")

    def run(self, scope: str, argv: list[str], poll_s: float = 2.0, grace_s: float = 10.0) -> int:
        """Run a command only while the scope stays live; stop it if the switch trips mid-run."""
        d = self.check(scope)
        if d.killed:
            print(f"killswitch: not starting, {Killed(d)}", file=sys.stderr)
            self.audit({"event": "refused", "scope": scope, "reason": d.reason, "source": d.source})
            return EXIT_KILLED
        proc = subprocess.Popen(argv)  # noqa: S603 — argv comes from the operator's own command line
        while True:
            try:
                return proc.wait(timeout=poll_s)
            except subprocess.TimeoutExpired:
                d = self.check(scope)
                if d.killed:
                    print(f"killswitch: stopping, {Killed(d)}", file=sys.stderr)
                    self.audit({"event": "stopped", "scope": scope, "reason": d.reason, "source": d.source})
                    proc.send_signal(signal.SIGTERM)
                    try:
                        proc.wait(timeout=grace_s)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    return EXIT_KILLED
