"""Where switch state comes from. Each source answers: which scopes are killed, and why?

A source returns a mapping of scope -> reason for killed scopes. Raising SourceError means
"I could not tell", which the KillSwitch turns into a fail-closed or fail-open decision.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Callable

SCOPE_RE = re.compile(r"^(\*|[a-z][a-z0-9_-]*(:[a-z0-9][a-z0-9._-]*)?)$")


class SourceError(Exception):
    """The source could not be read or parsed."""


def validate_scope(scope: str) -> str:
    if not SCOPE_RE.match(scope):
        raise ValueError(f"invalid scope {scope!r}: use '*', 'kind' or 'kind:name' (lowercase)")
    return scope


class EnvSource:
    """KILLSWITCH=1 kills everything; KILLSWITCH_SCOPES="job:backup,agent:mailer" kills those."""

    name = "env"

    def __init__(self, prefix: str = "KILLSWITCH", env: dict | None = None) -> None:
        self.prefix = prefix
        self.env = os.environ if env is None else env

    def killed(self) -> dict[str, str]:
        out: dict[str, str] = {}
        if self.env.get(self.prefix, "").strip().lower() in ("1", "true", "yes", "on"):
            out["*"] = f"{self.prefix} is set"
        for scope in filter(None, (s.strip() for s in self.env.get(f"{self.prefix}_SCOPES", "").split(","))):
            out[validate_scope(scope)] = f"listed in {self.prefix}_SCOPES"
        return out


class FileSource:
    """A JSON state file you can flip by hand, from a script, or with `killswitch trip`.

    {"version": 1, "switches": {"job:backup": {"killed": true, "reason": "...", "at": 0, "by": "..."}}}

    A missing file means "nothing killed" (so a fresh host runs). A file that exists but
    cannot be parsed is a SourceError (so a corrupted switch never reads as "all clear").
    """

    name = "file"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def read(self) -> dict:
        if not self.path.exists():
            return {"version": 1, "switches": {}}
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError) as exc:
            raise SourceError(f"cannot read {self.path}: {exc}") from exc
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("switches"), dict):
            raise SourceError(f"{self.path}: not a version-1 kill-switch file")
        return data

    def killed(self) -> dict[str, str]:
        return {
            validate_scope(scope): (spec.get("reason") or "tripped")
            for scope, spec in self.read()["switches"].items()
            if isinstance(spec, dict) and spec.get("killed")
        }

    def set(self, scope: str, killed: bool, reason: str = "", by: str = "", now: float | None = None) -> dict:
        validate_scope(scope)
        data = self.read()
        entry = {"killed": killed, "reason": reason, "at": now if now is not None else time.time(), "by": by}
        data["switches"][scope] = entry
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".ks-")
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, self.path)  # atomic on POSIX: readers never see half a file
        return entry


Fetcher = Callable[[str, float], bytes]


def _fetch(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    token = os.environ.get("KILLSWITCH_HTTP_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (operator-set URL)
        return resp.read(65536)


class HttpSource:
    """Reads the same JSON shape from a URL (a Worker, a bucket, a gist), with a short cache.

    The last good answer is reused for `ttl` seconds. After that a failed fetch is a SourceError.
    """

    name = "http"

    def __init__(self, url: str, ttl: float = 30.0, timeout: float = 3.0,
                 fetch: Fetcher = _fetch, clock: Callable[[], float] = time.monotonic) -> None:
        if not url.startswith("https://") and not url.startswith(("http://127.0.0.1", "http://localhost")):
            raise ValueError("HttpSource needs https (plain http only for localhost)")
        self.url, self.ttl, self.timeout, self.fetch, self.clock = url, ttl, timeout, fetch, clock
        self._cache: tuple[float, dict[str, str]] | None = None

    def killed(self) -> dict[str, str]:
        now = self.clock()
        if self._cache and now - self._cache[0] < self.ttl:
            return self._cache[1]
        try:
            data = json.loads(self.fetch(self.url, self.timeout))
            switches = data["switches"] if data.get("version") == 1 else None
            if not isinstance(switches, dict):
                raise ValueError("not a version-1 kill-switch document")
            result = {validate_scope(s): (v.get("reason") or "tripped")
                      for s, v in switches.items() if isinstance(v, dict) and v.get("killed")}
        except Exception as exc:  # noqa: BLE001 — any failure is "could not tell"
            raise SourceError(f"{self.url}: {exc}") from exc
        self._cache = (now, result)
        return result
