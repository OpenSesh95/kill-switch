import json
import sys
import threading
import time

import pytest

from killswitch import EnvSource, FileSource, HttpSource, Killed, KillSwitch, SourceError
from killswitch.cli import main
from killswitch.core import EXIT_KILLED


def test_nothing_killed_by_default(tmp_path):
    ks = KillSwitch([EnvSource(env={}), FileSource(tmp_path / "absent.json")])
    assert not ks.check("job:backup")


def test_env_global_and_scoped():
    assert KillSwitch([EnvSource(env={"KILLSWITCH": "1"})]).check("agent:mailer").killed
    ks = KillSwitch([EnvSource(env={"KILLSWITCH_SCOPES": "job:backup, agent"})])
    assert ks.check("job:backup").killed
    assert ks.check("agent:anything").killed      # bare kind kills every name of that kind
    assert not ks.check("job:sweep").killed


def test_file_trip_and_reset_round_trip(tmp_path):
    f = FileSource(tmp_path / "ks.json")
    ks = KillSwitch([f])
    f.set("job:backup", True, reason="disk full", by="ops", now=1.0)
    d = ks.check("job:backup")
    assert d.killed and d.reason == "disk full" and d.source == "file"
    f.set("job:backup", False, reason="space freed", by="ops", now=2.0)
    assert not ks.check("job:backup")
    assert json.loads((tmp_path / "ks.json").read_text())["switches"]["job:backup"]["at"] == 2.0


def test_corrupt_file_fails_closed_by_default(tmp_path):
    p = tmp_path / "ks.json"
    p.write_text("{not json")
    d = KillSwitch([FileSource(p)]).check("job:x")
    assert d.killed and "failing closed" in d.reason


def test_corrupt_file_skipped_when_fail_open(tmp_path):
    p = tmp_path / "ks.json"
    p.write_text('{"version": 2}')
    assert not KillSwitch([FileSource(p)], fail_closed=False).check("job:x")


def test_http_source_caches_then_fails_closed():
    calls = {"n": 0}
    now = {"t": 0.0}

    def fetch(url, timeout):
        calls["n"] += 1
        if calls["n"] > 1:
            raise OSError("network down")
        return json.dumps({"version": 1, "switches": {"*": {"killed": False}}}).encode()

    src = HttpSource("https://example.invalid/ks.json", ttl=30, fetch=fetch, clock=lambda: now["t"])
    ks = KillSwitch([src])
    assert not ks.check("job:a")
    now["t"] = 10
    assert not ks.check("job:a") and calls["n"] == 1   # served from cache
    now["t"] = 31
    assert ks.check("job:a").killed                     # stale + unreachable -> closed
    with pytest.raises(SourceError):
        src.killed()


def test_http_requires_https():
    with pytest.raises(ValueError):
        HttpSource("http://example.com/ks.json")


def test_guard_and_decorator_raise(tmp_path):
    f = FileSource(tmp_path / "ks.json")
    f.set("job:sync", True, reason="maintenance")
    ks = KillSwitch([f])

    @ks.require("job:sync")
    def sync():
        return "ran"

    with pytest.raises(Killed, match="maintenance"):
        sync()
    with pytest.raises(Killed):
        with ks.guard("job:sync"):
            pass
    with ks.guard("job:other"):
        pass


@pytest.mark.parametrize("bad", ["", "Job:x", "job:", "job:x:y", "a b"])
def test_bad_scopes_refused(bad):
    with pytest.raises(ValueError):
        KillSwitch([]).check(bad)


def test_run_refuses_when_killed(tmp_path):
    f = FileSource(tmp_path / "ks.json")
    f.set("*", True, reason="freeze")
    audit = tmp_path / "audit.jsonl"
    rc = KillSwitch([f], audit_path=audit).run("job:x", [sys.executable, "-c", "print('hi')"])
    assert rc == EXIT_KILLED
    assert json.loads(audit.read_text().splitlines()[0])["event"] == "refused"


def test_run_stops_child_when_switch_trips(tmp_path):
    f = FileSource(tmp_path / "ks.json")
    ks = KillSwitch([f])
    threading.Timer(0.5, lambda: f.set("job:long", True, reason="tripped mid-run")).start()
    t0 = time.monotonic()
    rc = ks.run("job:long", [sys.executable, "-c", "import time; time.sleep(30)"], poll_s=0.2)
    assert rc == EXIT_KILLED and time.monotonic() - t0 < 10


def test_run_passes_exit_code_through(tmp_path):
    ks = KillSwitch([FileSource(tmp_path / "ks.json")])
    assert ks.run("job:x", [sys.executable, "-c", "import sys; sys.exit(3)"]) == 3


def test_cli_trip_check_reset(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("KILLSWITCH", raising=False)
    monkeypatch.delenv("KILLSWITCH_SCOPES", raising=False)
    monkeypatch.delenv("KILLSWITCH_URL", raising=False)
    f = str(tmp_path / "ks.json")
    assert main(["--file", f, "check", "job:a"]) == 0
    assert main(["--file", f, "trip", "job", "--reason", "deploy freeze"]) == 0
    assert main(["--file", f, "check", "job:a"]) == EXIT_KILLED
    assert main(["--file", f, "reset", "job"]) == 0
    assert main(["--file", f, "check", "job:a"]) == 0
    assert main(["--file", f, "status"]) == 0
    assert "job" in capsys.readouterr().out
