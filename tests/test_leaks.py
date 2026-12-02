"""`tests/leaks.py` names a test that leaves a thread or a child process running.

A mutation shard runs a quarter of the suite in one process, capped at 2 GiB of address
space. A test that left threads running, each with its stack and its allocator arena,
took the shard's room away from every test after it, which then failed to start a thread
of its own or ran out of memory, far from the cause (#444). The plugin is off unless
`SCENET_LEAK_CHECK` is set, as `scripts/prepush.py` sets it; on, it fails the session and
names each test that left something behind.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _pytest(tmp_path: Path, source: str) -> subprocess.CompletedProcess[str]:
    """Run one test file in a pytest of its own, with the plugin loaded."""
    (tmp_path / "test_case.py").write_text(textwrap.dedent(source), encoding="utf-8")
    environment = {**os.environ, "PYTHONPATH": str(ROOT)}
    environment.pop("SCENET_LEAK_CHECK", None)
    return subprocess.run(  # noqa: S603 -- our own interpreter, on a file written here
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "tests.leaks",
            "-p",
            "no:cacheprovider",
            "-o",
            "addopts=",
            "--rootdir",
            str(tmp_path),
            "-q",
            str(tmp_path / "test_case.py"),
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=environment,
        check=False,
        timeout=120,
    )


def test_a_clean_test_passes(tmp_path: Path):
    run = _pytest(tmp_path, "def test_nothing():\n    assert True\n")
    assert run.returncode == 0, run.stdout + run.stderr


def test_a_thread_left_running_fails_the_session(tmp_path: Path):
    source = """
        import threading
        import time

        def test_leaves_one():
            threading.Thread(target=time.sleep, args=(30,), name="left-behind", daemon=True).start()

        def test_after():
            assert True
    """
    run = _pytest(tmp_path, source)
    assert run.returncode == 1, run.stdout + run.stderr
    assert "test_case.py::test_leaves_one" in run.stdout
    assert "left-behind" in run.stdout
    assert "test_case.py::test_after" not in run.stdout.split("left running")[-1]


def test_a_thread_that_ends_on_its_own_is_not_a_leak(tmp_path: Path):
    source = """
        import threading
        import time

        def test_brief():
            threading.Thread(target=time.sleep, args=(0.2,), daemon=True).start()
    """
    run = _pytest(tmp_path, source)
    assert run.returncode == 0, run.stdout + run.stderr


def test_a_failing_test_still_fails_as_it_did(tmp_path: Path):
    run = _pytest(tmp_path, "def test_wrong():\n    assert False\n")
    assert run.returncode == 1
    assert "left running" not in run.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="child processes are listed with `ps`")
def test_a_child_process_left_running_fails_the_session(tmp_path: Path):
    source = """
        import subprocess
        import sys

        def test_leaves_one():
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    """
    run = _pytest(tmp_path, source)
    assert run.returncode == 1, run.stdout + run.stderr
    assert "test_case.py" in run.stdout
    assert "time.sleep(5)" in run.stdout


def test_it_is_off_unless_asked_for(tmp_path: Path):
    """The suite as CI runs it does not load it: its conftest asks the environment first."""
    conftest = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "SCENET_LEAK_CHECK" in conftest


@pytest.mark.skipif(sys.platform == "win32", reason="child processes are listed with `ps`")
def test_a_leaked_child_is_named_by_its_whole_command_line(tmp_path: Path):
    """Linux's `ps` cuts a line at 80 columns without a terminal, unless told not to."""
    marker = "x" * 150
    source = f"""
        import subprocess
        import sys

        def test_leaves_one():
            subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)", "{marker}"])
    """
    run = _pytest(tmp_path, source)
    assert run.returncode == 1, run.stdout + run.stderr
    assert marker in run.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="the resource tracker is POSIX's")
def test_the_helpers_of_multiprocessing_are_known_by_their_pids():
    from multiprocessing import resource_tracker  # noqa: PLC0415

    from tests import leaks  # noqa: PLC0415

    resource_tracker.ensure_running()
    pid = getattr(resource_tracker._resource_tracker, "_pid", None)
    assert pid is not None
    assert pid in leaks.interpreter_helpers()


@pytest.mark.skipif(sys.platform == "win32", reason="child processes are listed with `ps`")
def test_multiprocessing_s_own_helper_is_not_a_leak(tmp_path: Path):
    """One resource tracker serves the whole interpreter, and lives as long as it, by design."""
    source = """
        from multiprocessing import resource_tracker

        def test_starts_it():
            resource_tracker.ensure_running()
    """
    run = _pytest(tmp_path, source)
    assert run.returncode == 0, run.stdout + run.stderr
