"""A pytest plugin that names each test leaving a thread or a child process running.

A mutation shard runs a quarter of the suite in one process, under `ulimit -v` of 2 GiB.
Each thread left running keeps its stack and its allocator arena in that space, so a test
that leaks a few took the room of every test after it, which then could not start a
thread or ran out of memory, far from the cause (#444). This finds the cause.

Off unless asked for: `tests/conftest.py` loads it when `SCENET_LEAK_CHECK` is set, which
`scripts/prepush.py` does; `pytest -p tests.leaks` loads it too. The tests themselves run as
they always do. At the end, the session fails if any test left something behind, and the
report names each test and what it left:

- a thread, compared before and after each test, once it has had a moment to end;
- a child process, compared before and after each test file, by `ps` (not on Windows).
"""

import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Generator

import pytest

#: How long a thread a test started may take to end by itself, in all.
GRACE = 2.0
#: Children that serve the whole interpreter and live as long as it, by design: started
#: once, by whichever test first needs one, they are not a test's leak. Known by the pids
#: multiprocessing gives them, and by their command lines for a helper it does not say.
SERVES_THE_INTERPRETER = ("multiprocessing.resource_tracker", "multiprocessing.forkserver")


def interpreter_helpers() -> set[int]:
    """The pids of multiprocessing's resource tracker and fork server, where they run."""
    found: set[int] = set()
    for module, instance, attribute in (
        ("multiprocessing.resource_tracker", "_resource_tracker", "_pid"),
        ("multiprocessing.forkserver", "_forkserver", "_forkserver_pid"),
    ):
        loaded = sys.modules.get(module)
        pid = getattr(getattr(loaded, instance, None), attribute, None)
        if isinstance(pid, int):
            found.add(pid)
    return found


def _threads() -> set[threading.Thread]:
    return set(threading.enumerate())


def _children() -> dict[int, str]:
    """This process's living children, by pid, with their command lines."""
    ps = shutil.which("ps")
    if ps is None or sys.platform == "win32":
        return {}
    with subprocess.Popen(  # noqa: S603 -- ps, found on PATH, with literal arguments
        # `-ww`: Linux's `ps` cuts each line at 80 columns when it has no terminal.
        [ps, "-ww", "-A", "-o", "pid=,ppid=,stat=,command="],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as listing:
        listed, _ = listing.communicate()
    mine = str(os.getpid())
    helpers = {str(pid) for pid in interpreter_helpers()}
    found: dict[int, str] = {}
    for line in listed.splitlines():
        fields = line.split(None, 3)
        if (
            len(fields) == 4
            and fields[1] == mine
            and fields[0] != str(listing.pid)
            and fields[0] not in helpers
            and not fields[2].startswith("Z")
            and not any(helper in fields[3] for helper in SERVES_THE_INTERPRETER)
        ):
            found[int(fields[0])] = fields[3]
    return found


def _settle(started: set[threading.Thread]) -> set[threading.Thread]:
    """The threads still alive once each had its share of the grace period."""
    deadline = time.monotonic() + GRACE
    for thread in started:
        thread.join(max(0.0, deadline - time.monotonic()))
    return {thread for thread in started if thread.is_alive()}


class LeakCheck:
    """Compares threads around each test, and child processes around each test file."""

    def __init__(self) -> None:
        self.leaks: list[tuple[str, str]] = []
        self.file_children: dict[int, str] | None = None

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(
        self, item: pytest.Item, nextitem: pytest.Item | None
    ) -> Generator[None]:
        """Run one test, and note what it left running."""
        if self.file_children is None:
            self.file_children = _children()
        before = _threads()
        yield
        for thread in sorted(_settle(_threads() - before), key=lambda t: t.name):
            self.leaks.append((item.nodeid, f"thread {thread.name!r}"))
        if nextitem is None or nextitem.path != item.path:
            left = {
                pid: command
                for pid, command in _children().items()
                if pid not in self.file_children
            }
            for pid, command in sorted(left.items()):
                self.leaks.append((item.path.name, f"process {pid}: {command}"))
            self.file_children = None

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        """Name every test that left something running."""
        if not self.leaks:
            return
        terminalreporter.section("left running")
        for where, what in self.leaks:
            terminalreporter.line(f"{where}: {what}")
        terminalreporter.line(
            f"{len(self.leaks)} thread(s) or process(es) left running: stop each where it "
            "is started (close the server, join the thread, wait for the process)"
        )

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        """Fail a session that would have passed."""
        if self.leaks and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_configure(config: pytest.Config) -> None:
    """Register the check, once."""
    if not config.pluginmanager.has_plugin("scenet-leaks"):
        config.pluginmanager.register(LeakCheck(), "scenet-leaks")
