"""Wait in the background until the live state moves, then print it.

Its exit is what wakes the orchestrator, which arms it with Bash `run_in_background`:

    python3 scripts/wait_for_change.py               exit on a change, or after --minutes
    python3 scripts/wait_for_change.py --until TIME  exit at TIME (the 5-hour reset)
    python3 scripts/wait_for_change.py --armed       say which waiters are alive; never wait

The first line of what it prints is fixed: CHANGED, HEARTBEAT, RESET, ALREADY ARMED or
UNREADABLE (the change waiter could not read the state: it exits 1 and says why). At most one
waiter of each kind runs per clone: a second one exits at once and says so. No model is
involved. Runs on the system python3 too, like `done_check.py`: annotations are quoted.
"""

import argparse
import datetime
import io
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parent.parent
POLL = 120.0  # seconds between two looks at the live state
TRIES = 3  # looks that may fail, before there is a first state, until the waiter gives up
KINDS = ("change", "reset")


def lock(kind: str) -> Path:
    """The file naming the live waiter of this kind, shared by every worktree of the clone."""
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return Path(common) / f"scenet-waiter-{kind}.pid"


def holder(path: Path) -> "int | None":
    """The pid of the live waiter this file names, or None (a reused pid is not one)."""
    try:
        pid = int(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return pid if "wait_for_change" in command_line(pid) else None


def command_line(pid: int) -> str:
    """The command line of a running process, whole; "" if there is no such process.

    Windows is asked through PowerShell: Git's `ps` knows neither `-o` nor Windows pids.
    Linux has it in /proc, which is never cut. Elsewhere `ps`, whose BSD and macOS builds print
    a piped line whole; procps' `ps`, which would cut it at 80 columns, is only ever on Linux.
    """
    if sys.platform == "win32":
        # Written as is: PowerShell's own output would wrap a long line.
        query = (
            "[Console]::Out.Write((Get-CimInstance Win32_Process "
            f"-Filter 'ProcessId={pid}').CommandLine)"
        )
        asked = subprocess.run(  # noqa: S603 -- PowerShell, asked about one pid, an int
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", query],  # noqa: S607
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            check=False,
        )
        return asked.stdout
    proc = Path("/proc") / str(pid) / "cmdline"
    if Path("/proc/self/cmdline").exists():
        try:
            return proc.read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:  # the process is gone
            return ""
    ps = subprocess.run(  # noqa: S603 -- ps, found on PATH, asked about one pid
        ["ps", "-p", str(pid), "-o", "command="],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return ps.stdout


def shell() -> str:
    """The bash that runs `status.sh`.

    On Windows it is Git's: a bare `bash` starts WSL's, from System32, which Windows searches
    before PATH. It is found from where git keeps its programs, since `git` itself may be a shim.
    """
    if sys.platform != "win32":
        return "bash"
    programs = subprocess.run(
        ["git", "--exec-path"],  # noqa: S607
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
    ).stdout.strip()
    for parent in Path(programs).parents:
        candidate = parent / "bin" / "bash.exe"
        if candidate.is_file():
            return str(candidate)
    message = f"no bin/bash.exe above git's programs, {programs!r}"
    raise FileNotFoundError(message)


def live_state(failures: "list[str] | None" = None) -> str:
    """What `scripts/status.sh` prints now; "" when it failed, which is not a change.

    Why it failed is added to `failures`. The ledger is left out: the orchestrator writes it, and
    its own writes must not wake it.
    """
    env = {key: value for key, value in os.environ.items() if key != "SCENET_LEDGER"}
    try:
        done = subprocess.run(  # noqa: S603 -- bash, running the repository's own script
            [shell(), "scripts/status.sh"],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            check=False,
            env=env,
        )
    except OSError as error:
        reason = f"status.sh could not be run: {error}"
    else:
        if done.returncode == 0:
            return done.stdout
        reason = f"status.sh exited {done.returncode}: {done.stderr.strip()}"
    if failures is not None:
        failures.append(reason)
    return ""


def watch(
    look: "Callable[[], str]",
    minutes: float,
    now: "Callable[[], float]",
    nap: "Callable[[float], None]",
) -> str:
    """CHANGED and the new state as soon as it moves; HEARTBEAT and the old one at the deadline.

    UNREADABLE, within a few minutes, when there is no first state to compare with.
    """
    before = look()
    for _ in range(TRIES - 1):
        if before:
            break
        nap(POLL)
        before = look()
    if not before:
        return f"UNREADABLE: the state could not be read in {TRIES} looks"
    end = now() + 60 * minutes
    while now() < end:
        nap(min(POLL, end - now()))
        seen = look()
        if seen and seen != before:
            return "CHANGED\n" + seen
    return f"HEARTBEAT: nothing moved in {minutes:g} minutes\n" + before


def sleep_until(end: float, now: "Callable[[], float]", nap: "Callable[[float], None]") -> None:
    """Short naps against the wall clock, so a machine that slept still wakes on time."""
    while now() < end:
        nap(min(60.0, end - now()))


def moment(text: str) -> float:
    """An ISO time with an offset (`Z` for UTC) as a timestamp."""
    when = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if when.tzinfo is None:
        message = f"{text}: give an offset, such as Z for UTC"
        raise ValueError(message)
    return when.timestamp()


def main(argv: "Sequence[str] | None" = None) -> int:
    """Wait as asked, print what woke the waiter, and free its lock."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--minutes", type=float, default=60, help="heartbeat (default %(default)s)")
    parser.add_argument("--until", help="ISO time with an offset, such as 2026-12-15T23:55:00Z")
    parser.add_argument("--armed", action="store_true", help="report the live waiters and exit")
    args = parser.parse_args(argv)
    # A Windows pipe is cp1252 by default, which cannot say every pull request title.
    if isinstance(sys.stdout, io.TextIOWrapper):
        stream = cast("io.TextIOWrapper[io.BufferedWriter]", sys.stdout)
        stream.reconfigure(encoding="utf-8", errors="replace")
    if args.armed:
        for kind in KINDS:
            pid = holder(lock(kind))
            print(f"{kind} waiter: " + (f"armed, pid {pid}" if pid else "not armed"))
        return 0
    end = moment(args.until) if args.until else None
    kind = "change" if end is None else "reset"
    path = lock(kind)
    pid = holder(path)
    if pid is not None:
        print(f"ALREADY ARMED: the {kind} waiter is pid {pid}; do not arm another")
        return 0
    # Not write_text(newline=...), which the system python3 (3.9) lacks.
    with path.open("w", encoding="utf-8", newline="\n") as file:
        file.write(str(os.getpid()))
    failures: list[str] = []

    def look() -> str:
        return live_state(failures)

    try:
        if end is None:
            said = watch(look, args.minutes, time.time, time.sleep)
            if said.startswith("UNREADABLE"):
                print("\n".join([said, *failures[-1:]]))
                return 1
            print(said)
        else:
            sleep_until(end, time.time, time.sleep)
            state = look() or "\n".join(["the state could not be read", *failures[-1:]])
            print("RESET: the 5-hour window has reset\n" + state)
    finally:
        path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
