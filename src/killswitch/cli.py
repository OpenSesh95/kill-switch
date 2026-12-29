"""killswitch status | check | trip | reset | run."""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from .core import EXIT_KILLED, KillSwitch
from .sources import FileSource


def _file(args) -> FileSource:
    path = args.file or os.environ.get("KILLSWITCH_FILE")
    if not path:
        sys.exit("killswitch: set KILLSWITCH_FILE or pass --file")
    return FileSource(path)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="kill-switch")
    p.add_argument("--file", help="state file (default: $KILLSWITCH_FILE)")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help=f"exit 0 if live, {EXIT_KILLED} if killed")
    c.add_argument("scope")
    sub.add_parser("status", help="list every switch in the state file")
    t = sub.add_parser("trip", help="kill a scope")
    t.add_argument("scope")
    t.add_argument("--reason", required=True)
    r = sub.add_parser("reset", help="bring a scope back")
    r.add_argument("scope")
    r.add_argument("--reason", default="reset")
    rn = sub.add_parser("run", help="run a command under a scope; stop it if the switch trips")
    rn.add_argument("scope")
    rn.add_argument("--poll", type=float, default=2.0)
    rn.add_argument("command", nargs=argparse.REMAINDER)
    args = p.parse_args(argv)

    if args.file:
        os.environ["KILLSWITCH_FILE"] = args.file
    ks = KillSwitch.from_env()

    if args.cmd == "check":
        d = ks.check(args.scope)
        print(f"{d.scope}: {'KILLED by ' + d.source + ' (' + d.reason + ')' if d.killed else 'live'}")
        return EXIT_KILLED if d.killed else 0
    if args.cmd == "status":
        switches = _file(args).read()["switches"]
        if not switches:
            print("no switches set")
        for scope, s in sorted(switches.items()):
            print(f"{scope:<28} {'KILLED' if s.get('killed') else 'live':<7} {s.get('reason', '')}")
        return 0
    if args.cmd in ("trip", "reset"):
        killed = args.cmd == "trip"
        entry = _file(args).set(args.scope, killed, args.reason, by=getpass.getuser())
        ks.audit({"event": args.cmd, "scope": args.scope, "reason": args.reason, "by": entry["by"]})
        print(f"{args.scope}: {'KILLED' if killed else 'live'} ({args.reason})")
        return 0
    if args.cmd == "run":
        cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not cmd:
            sys.exit("killswitch run: give a command after --")
        return ks.run(args.scope, cmd, poll_s=args.poll)
    return 1


if __name__ == "__main__":
    sys.exit(main())
