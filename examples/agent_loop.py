"""A long-running agent loop that checks its switch before every unit of work."""

import time

from killswitch import Killed, KillSwitch

ks = KillSwitch.from_env()  # KILLSWITCH_FILE / KILLSWITCH_URL / KILLSWITCH_FAIL_OPEN


def do_one_task(n: int) -> None:
    print(f"working on task {n}")
    time.sleep(1)


def main() -> None:
    n = 0
    while True:
        try:
            ks.ensure("agent:mailer")
        except Killed as exc:
            print(f"stopping cleanly: {exc}")
            return
        do_one_task(n)
        n += 1


if __name__ == "__main__":
    main()
