"""`scripts/wait_for_change.py`: the orchestrator's waiter, whose exit is what wakes it.

The waiter's own waits run on a fake clock, so they do not sleep; only the tests of a child
process poll for it to have started. Nothing here signals a process either:
on Windows, signal 0 is CTRL_C_EVENT.
"""

import importlib.util
import io
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "wait_for_change.py"


@pytest.fixture(scope="module")
def waiter() -> ModuleType:
    """Import the script, which is not a package module."""
    spec = importlib.util.spec_from_file_location("wait_for_change", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["wait_for_change"] = module
    spec.loader.exec_module(module)
    return module


class Clock:
    """A wall clock that moves only when napped on, or when the machine 'sleeps'."""

    def __init__(self, slept: float = 0.0) -> None:
        self.time = 1_000.0
        self.naps: list[float] = []
        self.slept = slept  # added once, on the first nap: a laptop lid closed meanwhile

    def now(self) -> float:
        return self.time

    def nap(self, seconds: float) -> None:
        self.naps.append(seconds)
        self.time += seconds + self.slept
        self.slept = 0.0


def looks(*states: str) -> Callable[[], str]:
    """What status.sh prints at each look, the last state repeated from then on."""
    seen = list(states)

    def look() -> str:
        return seen.pop(0) if len(seen) > 1 else seen[0]

    return look


def holder_of(live: dict[str, int]) -> Callable[[Path], "int | None"]:
    """A stand-in for `holder`: the live waiters by kind, named by their lock file's stem."""

    def holder(path: Path) -> "int | None":
        return live.get(path.stem)

    return holder


class TestWatching:
    def test_a_state_that_moves_wakes_with_the_new_state(self, waiter: ModuleType):
        clock = Clock()
        said = waiter.watch(looks("#1 running", "#1 running", "#1 green"), 60, clock.now, clock.nap)
        assert said == "CHANGED\n#1 green"
        assert clock.time - 1_000.0 == 2 * waiter.POLL

    def test_a_failed_look_is_not_a_change(self, waiter: ModuleType):
        clock = Clock()
        said = waiter.watch(looks("#1 running", "", "#1 running"), 10, clock.now, clock.nap)
        assert said.startswith("HEARTBEAT")

    def test_nothing_moving_ends_at_the_heartbeat_with_the_state(self, waiter: ModuleType):
        clock = Clock()
        said = waiter.watch(looks("#1 running"), 60, clock.now, clock.nap)
        assert said == "HEARTBEAT: nothing moved in 60 minutes\n#1 running"
        assert clock.time - 1_000.0 == 60 * 60
        assert max(clock.naps) <= waiter.POLL

    def test_a_heartbeat_that_is_not_a_whole_number_of_polls_ends_on_time(self, waiter: ModuleType):
        clock = Clock()
        waiter.watch(looks("x"), 3, clock.now, clock.nap)
        assert clock.time - 1_000.0 == 3 * 60


class TestSleepingUntil:
    def test_it_returns_at_the_end_time_in_naps_of_a_minute_at_most(self, waiter: ModuleType):
        clock = Clock()
        waiter.sleep_until(1_000.0 + 3_630, clock.now, clock.nap)
        assert clock.time == 1_000.0 + 3_630
        assert max(clock.naps) <= 60

    def test_a_machine_that_slept_past_the_end_wakes_at_once(self, waiter: ModuleType):
        clock = Clock(slept=10_000.0)
        waiter.sleep_until(1_000.0 + 3_600, clock.now, clock.nap)
        assert len(clock.naps) == 1

    def test_an_end_time_already_past_does_not_wait(self, waiter: ModuleType):
        clock = Clock()
        waiter.sleep_until(10.0, clock.now, clock.nap)
        assert clock.naps == []

    def test_a_reset_time_in_utc_may_be_written_with_a_z(self, waiter: ModuleType):
        assert waiter.moment("2026-12-15T23:55:00Z") == waiter.moment("2026-12-15T23:55:00+00:00")
        assert waiter.moment("2026-12-16T00:55:00+01:00") == waiter.moment("2026-12-15T23:55:00Z")

    def test_a_reset_time_without_an_offset_is_refused(self, waiter: ModuleType):
        with pytest.raises(ValueError, match="offset"):
            waiter.moment("2026-12-15T23:55:00")


def await_command_line(waiter: ModuleType, pid: int, marker: str, timeout: float = 20.0) -> str:
    """The command line of `pid` once it ends in `marker`, else a failure saying what it was.

    A child that `Popen` has just returned for may not have its new command line yet: on Linux
    the kernel wakes a vfork-ing parent before it has set the new image's arguments, so
    /proc/<pid>/cmdline reads as empty or as the parent's for a moment.
    """
    deadline = time.monotonic() + timeout
    while True:
        line = waiter.command_line(pid)
        if line.rstrip().endswith(marker) or time.monotonic() > deadline:
            assert line.rstrip().endswith(marker), (
                f"process {pid} never showed {marker!r}: {line!r}"
            )
            return line
        time.sleep(0.01)


class TestOneWaiterOfEachKind:
    @pytest.mark.skipif(
        not (ROOT / ".git").exists(), reason="a copy of the tree without git, as mutmut's is"
    )
    def test_the_lock_is_shared_by_every_worktree_of_the_clone(self, waiter: ModuleType):
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        assert waiter.lock("change") == Path(common) / "scenet-waiter-change.pid"
        assert waiter.lock("reset") != waiter.lock("change")

    def test_a_missing_or_unreadable_pid_file_names_no_waiter(
        self, waiter: ModuleType, tmp_path: Path
    ):
        assert waiter.holder(tmp_path / "none.pid") is None
        (tmp_path / "junk.pid").write_text("not a pid", encoding="utf-8")
        assert waiter.holder(tmp_path / "junk.pid") is None

    def test_a_dead_or_unrelated_process_is_not_a_waiter(self, waiter: ModuleType, tmp_path: Path):
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        pid_file = tmp_path / "w.pid"
        pid_file.write_text(str(gone.pid), encoding="utf-8")
        assert waiter.holder(pid_file) is None
        unrelated = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)", "unrelated-end"]
        )
        try:
            # Until it has its own command line it still has the one of the process that started
            # it, which names this very file: and would be taken for a waiter.
            await_command_line(waiter, unrelated.pid, "unrelated-end")
            pid_file.write_text(str(unrelated.pid), encoding="utf-8")
            assert waiter.holder(pid_file) is None
        finally:
            unrelated.terminate()
            unrelated.wait()

    def test_a_live_waiter_is_named(self, waiter: ModuleType, tmp_path: Path):
        # Past 80 columns before the marker, where procps' `ps` cuts a line it does not print to
        # a terminal: a waiter run by its full path is that long.
        code = "import time; time.sleep(60)  # " + "x" * 100
        live = subprocess.Popen([sys.executable, "-c", code, "wait_for_change"])  # noqa: S603
        try:
            pid_file = tmp_path / "w.pid"
            pid_file.write_text(str(live.pid), encoding="utf-8")
            await_command_line(waiter, live.pid, "wait_for_change")
            assert waiter.holder(pid_file) == live.pid
        finally:
            live.terminate()
            live.wait()

    def test_a_command_line_is_read_whole_however_long(self, waiter: ModuleType):
        code = "import time; time.sleep(60)  # " + "x" * 300
        live = subprocess.Popen([sys.executable, "-c", code, "the-end"])  # noqa: S603
        try:
            line = await_command_line(waiter, live.pid, "the-end")
            # Not one string: Windows keeps the quotes around the code.
            assert "x" * 300 in line
        finally:
            live.terminate()
            live.wait()
        assert waiter.command_line(live.pid) == ""

    def test_a_child_not_yet_showing_its_command_line_is_waited_for(
        self, waiter: ModuleType, monkeypatch: pytest.MonkeyPatch
    ):
        seen = iter(["", "pytest", "python -c x the-end"])

        def next_line(pid: int) -> str:
            return next(seen)

        def always_pytest(pid: int) -> str:
            return "pytest"

        monkeypatch.setattr(waiter, "command_line", next_line)
        assert await_command_line(waiter, 1, "the-end") == "python -c x the-end"
        monkeypatch.setattr(waiter, "command_line", always_pytest)
        with pytest.raises(AssertionError, match="never showed"):
            await_command_line(waiter, 1, "the-end", timeout=0.05)

    def _locks_in(self, waiter: ModuleType, monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
        def lock(kind: str) -> Path:
            return folder / f"{kind}.pid"

        monkeypatch.setattr(waiter, "lock", lock)

    def test_a_second_waiter_of_a_kind_exits_at_once_and_says_so(
        self,
        waiter: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        self._locks_in(waiter, monkeypatch, tmp_path)
        monkeypatch.setattr(waiter, "holder", holder_of({"change": 4242}))

        def never(*args: object) -> str:
            raise AssertionError("a second waiter must not wait")

        monkeypatch.setattr(waiter, "watch", never)
        assert waiter.main([]) == 0
        assert capsys.readouterr().out.startswith("ALREADY ARMED: the change waiter is pid 4242")

    def test_a_waiter_holds_its_lock_while_it_waits_and_frees_it_after(
        self,
        waiter: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        self._locks_in(waiter, monkeypatch, tmp_path)
        monkeypatch.setattr(waiter, "holder", holder_of({}))
        held: list[bool] = []

        def watch(*args: object) -> str:
            held.append((tmp_path / "change.pid").is_file())
            return "HEARTBEAT: nothing moved in 1 minutes\nstate"

        monkeypatch.setattr(waiter, "watch", watch)
        assert waiter.main(["--minutes", "1"]) == 0
        assert held == [True]
        assert not (tmp_path / "change.pid").exists()
        assert capsys.readouterr().out.startswith("HEARTBEAT")

    def test_armed_reports_each_kind_and_never_waits(
        self,
        waiter: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        self._locks_in(waiter, monkeypatch, tmp_path)
        monkeypatch.setattr(waiter, "holder", holder_of({"reset": 77}))
        assert waiter.main(["--armed"]) == 0
        assert capsys.readouterr().out.splitlines() == [
            "change waiter: not armed",
            "reset waiter: armed, pid 77",
        ]


def status_script(
    waiter: ModuleType, monkeypatch: pytest.MonkeyPatch, root: Path, body: str
) -> None:
    """A `scripts/status.sh` of our own, run by the waiter as it runs the real one."""
    (root / "scripts").mkdir()
    (root / "scripts" / "status.sh").write_text(body, encoding="utf-8", newline="\n")
    monkeypatch.setattr(waiter, "ROOT", root)


@pytest.mark.skipif(shutil.which("git") is None, reason="needs the bash that comes with git")
class TestTheStatusScript:
    """Really run: on Windows a bare `bash` is WSL's, which is not the one that can run it."""

    def test_it_runs_and_its_output_is_the_state(
        self, waiter: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        status_script(waiter, monkeypatch, tmp_path, "echo '#1 green'\n")
        assert waiter.live_state() == "#1 green\n"

    def test_a_title_beyond_ascii_is_read_as_utf_8(
        self, waiter: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        status_script(waiter, monkeypatch, tmp_path, "echo 'caf\u00e9 \u2192 \u2713'\n")
        assert waiter.live_state() == "caf\u00e9 \u2192 \u2713\n"

    def test_why_it_failed_is_kept(
        self, waiter: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ):
        status_script(waiter, monkeypatch, tmp_path, "echo 'no network' >&2\nexit 3\n")
        failures: list[str] = []
        assert waiter.live_state(failures) == ""
        assert failures == ["status.sh exited 3: no network"]


def test_a_bash_that_cannot_start_is_a_failure_with_its_reason(
    waiter: ModuleType, monkeypatch: pytest.MonkeyPatch
):
    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("no such program")

    monkeypatch.setattr(waiter, "shell", lambda: "bash")
    monkeypatch.setattr(waiter.subprocess, "run", run)
    failures: list[str] = []
    assert waiter.live_state(failures) == ""
    assert failures == ["status.sh could not be run: no such program"]


class TestAStateThatCannotBeRead:
    def test_it_does_not_wait_an_hour_in_silence(self, waiter: ModuleType):
        clock = Clock()
        said = waiter.watch(looks(""), 60, clock.now, clock.nap)
        assert said.startswith("UNREADABLE")
        assert clock.time - 1_000.0 == (waiter.TRIES - 1) * waiter.POLL

    def test_one_failed_first_look_is_tried_again(self, waiter: ModuleType):
        clock = Clock()
        said = waiter.watch(looks("", "#1 running", "#1 green"), 60, clock.now, clock.nap)
        assert said == "CHANGED\n#1 green"

    def test_the_change_waiter_exits_with_the_reason_and_frees_its_lock(
        self,
        waiter: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        def lock(kind: str) -> Path:
            return tmp_path / f"{kind}.pid"

        def failing(failures: list[str]) -> str:
            failures.append("status.sh exited 1: no network")
            return ""

        monkeypatch.setattr(waiter, "lock", lock)
        monkeypatch.setattr(waiter, "live_state", failing)
        monkeypatch.setattr(waiter.time, "sleep", Clock().nap)
        assert waiter.main([]) == 1
        said = capsys.readouterr().out
        assert said.startswith("UNREADABLE")
        assert "status.sh exited 1: no network" in said
        assert not (tmp_path / "change.pid").exists()

    def test_the_reset_waiter_says_why_it_has_no_state(
        self,
        waiter: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        def lock(kind: str) -> Path:
            return tmp_path / f"{kind}.pid"

        def failing(failures: list[str]) -> str:
            failures.append("status.sh exited 1: no network")
            return ""

        monkeypatch.setattr(waiter, "lock", lock)
        monkeypatch.setattr(waiter, "live_state", failing)
        assert waiter.main(["--until", "2000-01-01T00:00:00Z"]) == 0
        said = capsys.readouterr().out
        assert said.startswith("RESET")
        assert "status.sh exited 1: no network" in said


def test_it_prints_beyond_ascii_to_a_pipe_in_a_narrow_encoding(
    waiter: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A Windows pipe is cp1252 by default, which has no arrow."""
    raw = io.BytesIO()
    monkeypatch.setattr(waiter.sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))

    def lock(kind: str) -> Path:
        return tmp_path / f"{kind}.pid"

    def watch(*args: object) -> str:
        return "CHANGED\n#1 a \u2192 b"

    monkeypatch.setattr(waiter, "lock", lock)
    monkeypatch.setattr(waiter, "watch", watch)
    assert waiter.main([]) == 0
    waiter.sys.stdout.flush()
    assert "a \u2192 b" in raw.getvalue().decode("utf-8")


def test_the_live_state_ignores_the_ledger(waiter: ModuleType, monkeypatch: pytest.MonkeyPatch):
    """The orchestrator writes its own ledger: that must not wake it."""
    seen: dict[str, object] = {}

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs)
        return subprocess.CompletedProcess(command, 0, stdout="state\n", stderr="")

    monkeypatch.setenv("SCENET_LEDGER", "ledger.md")
    monkeypatch.setattr(waiter, "shell", lambda: "bash")
    monkeypatch.setattr(waiter.subprocess, "run", run)
    assert waiter.live_state() == "state\n"
    env = seen["env"]
    assert isinstance(env, dict)
    assert "SCENET_LEDGER" not in env


def test_a_failed_status_script_is_an_empty_state(
    waiter: ModuleType, monkeypatch: pytest.MonkeyPatch
):
    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, stdout="half a table", stderr="no network")

    monkeypatch.setattr(waiter, "shell", lambda: "bash")
    monkeypatch.setattr(waiter.subprocess, "run", run)
    assert waiter.live_state() == ""
