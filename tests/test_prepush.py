"""`scripts/prepush.py` replays before a push what CI requires of a pull request.

Pull requests went red in CI for what a laptop could have shown: a Sphinx warning, a test
that reads the package's source without `reads_the_source`, a test that leaked threads
until a later one in its mutation shard could start none. The script runs the same
commands as the workflows, in parallel, and prints one table. These tests hold its choice
of steps, its table and its exit code, and hold its list of steps to the workflows and to
the contributor's guide, so that neither drifts from it.
"""

import importlib.util
import io
import os
import re
import socket
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "prepush.py"
WORKFLOWS = ROOT / ".github" / "workflows"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
GUIDE = ROOT / "docs" / "maintainer" / "index.md"


@pytest.fixture(scope="module")
def prepush() -> ModuleType:
    """Import `scripts/prepush.py`, which is a script rather than a package module."""
    path = ROOT / "scripts" / "prepush.py"
    spec = importlib.util.spec_from_file_location("prepush", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["prepush"] = module
    spec.loader.exec_module(module)
    return module


def _everything(_: str) -> str:
    """A `which` that finds every tool."""
    return "/bin/tool"


def _nothing(_: str) -> None:
    """A `which` that finds none."""
    return


def _decisions(
    prepush: ModuleType, mode: str, changed: list[str], **options: Any
) -> dict[str, Any]:
    options.setdefault("which", _everything)
    options.setdefault("platform", "linux")
    return {d.step.name: d for d in prepush.plan(mode, changed, **options)}


def _running(prepush: ModuleType, mode: str, changed: list[str], **options: Any) -> list[str]:
    return [name for name, d in _decisions(prepush, mode, changed, **options).items() if d.runs]


# ---------------------------------------------------------------- choosing the steps


class TestTheModes:
    def test_fast_runs_the_quick_gates(self, prepush: ModuleType):
        running = _running(prepush, "fast", ["src/scenet/core.py"])
        for step in ("lock", "format", "lint", "ty", "basedpyright", "pitfalls", "docs"):
            assert step in running
        assert "gallery" in running

    def test_fast_runs_neither_whole_suite_nor_a_shard(self, prepush: ModuleType):
        running = _running(prepush, "fast", ["src/scenet/core.py"])
        assert "tests-3.14" not in running
        assert "tests-3.12" not in running
        assert not [name for name in running if name.startswith("mutation")]

    def test_fast_imports_everything_on_the_floor(self, prepush: ModuleType):
        """An unquoted forward reference raises at import on 3.12, so collecting is enough."""
        assert "imports-3.12" in _running(prepush, "fast", [])

    def test_the_default_runs_both_suites_and_no_shard(self, prepush: ModuleType):
        running = _running(prepush, "default", [])
        assert {"tests-3.14", "tests-3.12", "fuzz", "package", "licenses"} <= set(running)
        assert "imports-3.12" not in running
        assert "changed-tests" not in running
        assert not [name for name in running if name.startswith("mutation")]

    def test_full_runs_the_four_shards(self, prepush: ModuleType):
        running = _running(prepush, "full", [])
        assert [name for name in running if name.startswith("mutation")] == [
            "mutation-1",
            "mutation-2",
            "mutation-3",
            "mutation-4",
        ]

    def test_each_mode_runs_what_the_one_below_runs_bar_its_stand_ins(self, prepush: ModuleType):
        """The stand-ins for the whole suites, and for the four shards, give way to them."""
        stand_ins = {"imports-3.12", "changed-tests", "mutation-changed"}
        fast = set(_running(prepush, "fast", ["tests/test_cli.py"])) - stand_ins
        default = set(_running(prepush, "default", ["tests/test_cli.py"])) - stand_ins
        full = set(_running(prepush, "full", ["tests/test_cli.py"]))
        assert fast <= default <= full


class TestWhatChanged:
    def test_typescript_waits_for_a_change_under_its_folder(self, prepush: ModuleType):
        assert "playground" not in _running(prepush, "default", ["src/scenet/core.py"])
        assert "editor" not in _running(prepush, "default", ["src/scenet/core.py"])

    def test_a_change_in_the_playground_runs_the_playground(self, prepush: ModuleType):
        running = _running(prepush, "fast", ["playground/src/main.ts"])
        assert "playground" in running
        assert "editor" not in running

    def test_a_change_in_the_editor_runs_the_editor(self, prepush: ModuleType):
        assert "editor" in _running(prepush, "default", ["editor/package.json"])

    def test_full_runs_typescript_whatever_changed(self, prepush: ModuleType):
        running = _running(prepush, "full", [])
        assert {"playground", "editor"} <= set(running)

    def test_a_skipped_step_says_why(self, prepush: ModuleType):
        skipped = _decisions(prepush, "default", ["README.md"])["editor"]
        assert not skipped.runs
        assert "editor/" in skipped.reason

    def test_the_licences_run_fast_when_the_dependencies_moved(self, prepush: ModuleType):
        assert "licenses" not in _running(prepush, "fast", ["src/scenet/core.py"])
        assert "licenses" in _running(prepush, "fast", ["uv.lock"])

    def test_a_tool_that_is_missing_skips_its_step(self, prepush: ModuleType):
        skipped = _decisions(prepush, "full", [], which=_nothing)["editor"]
        assert not skipped.runs
        assert "npm" in skipped.reason

    def test_mutmut_needs_fork(self, prepush: ModuleType):
        skipped = _decisions(prepush, "full", [], platform="win32")["mutation-1"]
        assert not skipped.runs
        assert "WSL" in skipped.reason


class TestTheChangedTests:
    def test_a_changed_test_file_is_run(self, prepush: ModuleType):
        assert prepush.tests_for(["tests/test_cli.py"]) == ["tests/test_cli.py"]

    def test_a_changed_module_runs_the_test_file_named_after_it(self, prepush: ModuleType):
        assert prepush.tests_for(["src/scenet/compose.py"]) == ["tests/test_compose.py"]
        assert prepush.tests_for(["src/scenet/emit/pdf_fonts.py"]) == ["tests/test_pdf_fonts.py"]

    def test_a_module_with_no_test_file_of_its_name_runs_none(self, prepush: ModuleType):
        assert prepush.tests_for(["src/scenet/__init__.py"]) == []

    def test_a_file_that_is_gone_is_not_run(self, prepush: ModuleType):
        assert prepush.tests_for(["tests/test_nothing_here_any_more.py"]) == []

    def test_nothing_but_test_files(self, prepush: ModuleType):
        assert prepush.tests_for(["README.md", "tests/strategies.py", "tests/data/x.yaml"]) == []

    def test_each_once_and_sorted(self, prepush: ModuleType):
        found = prepush.tests_for(
            ["tests/test_compose.py", "src/scenet/compose.py", "tests/test_cli.py"]
        )
        assert found == ["tests/test_cli.py", "tests/test_compose.py"]

    def test_without_one_the_step_is_skipped(self, prepush: ModuleType):
        skipped = _decisions(prepush, "fast", ["README.md"])["changed-tests"]
        assert not skipped.runs
        assert "no test file" in skipped.reason

    def test_with_one_they_are_its_arguments(self, prepush: ModuleType):
        step = _decisions(prepush, "fast", ["tests/test_cli.py"])["changed-tests"]
        argv = prepush.expand(step.step.commands[-1].argv, prepush.Context(tests=step.tests))
        assert argv[-1] == "tests/test_cli.py"


class TestTheMutationAnchor:
    """mutmut stops, before its forced-fail test, when no selected test reaches a mutant."""

    def test_a_selection_that_reaches_no_mutant_gets_a_test_that_does(self, prepush: ModuleType):
        assert prepush.with_an_anchor(["tests/test_done_check.py"]) == [
            "tests/test_done_check.py",
            prepush.ANCHOR_TEST,
        ]

    def test_a_selection_that_has_it_is_unchanged(self, prepush: ModuleType):
        chosen = [prepush.ANCHOR_TEST, "tests/test_cli.py"]
        assert prepush.with_an_anchor(chosen) == chosen

    def test_the_anchor_is_a_test_of_a_mutated_module(self, prepush: ModuleType):
        assert (ROOT / prepush.ANCHOR_TEST).is_file()
        source = (ROOT / prepush.ANCHOR_TEST).read_text(encoding="utf-8")
        assert "from scenet.solve.choice import" in source


class TestThePrintTools:
    def test_with_them_a_missing_one_would_fail_as_in_ci(self, prepush: ModuleType):
        step = _decisions(prepush, "default", [])["tests-3.14"]
        assert step.env.get("SCENET_REQUIRE_PRINT_TOOLS") == "1"

    def test_without_them_the_plates_are_skipped_and_said_to_be(self, prepush: ModuleType):
        step = _decisions(prepush, "default", [], which=_nothing)["tests-3.14"]
        assert step.runs
        assert "SCENET_REQUIRE_PRINT_TOOLS" not in step.env
        assert "Ghostscript" in step.reason


# ---------------------------------------------------------------- running them


def _step(prepush: ModuleType, name: str, code: str) -> Any:
    command = prepush.Command((sys.executable, "-c", code))
    return prepush.Step(name=name, checks=(), commands=(command,), modes=frozenset({"fast"}))


def _run(prepush: ModuleType, tmp_path: Path, steps: list[Any], **options: Any) -> list[Any]:
    decisions = [prepush.Decision(step=step, runs=True) for step in steps]
    options.setdefault("jobs", 4)
    options.setdefault("keep_going", False)
    return prepush.execute(decisions, logs=tmp_path, root=tmp_path, **options)


def _child(server: socket.socket, folder: Path, then: str) -> str:
    """Code that starts a child which connects to `server`, says so, and goes on with `then`."""
    child = (
        "import socket\n"
        f"held = socket.create_connection(('127.0.0.1', {server.getsockname()[1]}))\n"
        f"open({(folder / 'child-started').as_posix()!r}, 'w').close()\n"
        f"{then}"
    )
    return f"import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', {child!r}])"


def _wait_for(marker: Path) -> str:
    """Code that goes on once `marker` exists."""
    return (
        "import os, time\n"
        "end = time.monotonic() + 60\n"
        f"while not os.path.exists({marker.as_posix()!r}) and time.monotonic() < end:\n"
        "    time.sleep(0.01)"
    )


def _assert_the_connection_ends(
    server: socket.socket | None = None, held: socket.socket | None = None
) -> None:
    """The process at the other end is gone: nothing has to signal it or look for it."""
    if held is None:
        assert server is not None
        held, _ = server.accept()
    with held:  # closing it lets a process that was left running end by itself
        held.settimeout(60)
        try:
            heard = held.recv(1)
        except ConnectionError:  # Windows resets the connection of a killed process
            heard = b""
        except TimeoutError:
            pytest.fail("the step's child is still running")
    assert heard == b""


def _launcher(
    prepush: ModuleType, folder: Path, name: str, code: str, argument: str = "argument"
) -> Any:
    """A step that starts `name`, a launcher on its PATH, as it starts npm.

    On Windows that is a `.cmd` file, as npm's is.
    """
    (folder / "bin").mkdir(exist_ok=True)
    script = folder / "bin" / f"{name}.py"
    script.write_text(code, encoding="utf-8")
    if sys.platform == "win32":
        launcher = folder / "bin" / f"{name}.cmd"
        launcher.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    else:
        launcher = folder / "bin" / name
        text = f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n'
        launcher.write_text(text, encoding="utf-8", newline="\n")
        launcher.chmod(0o700)
    path = os.pathsep.join((str(folder / "bin"), os.environ["PATH"]))
    return prepush.Step(
        name=name,
        checks=(),
        commands=(prepush.Command((name, argument)),),
        modes=frozenset({"fast"}),
        env=(("PATH", path),),
    )


class TestRunning:
    def test_a_program_that_is_a_launcher_is_found_by_its_bare_name(
        self, prepush: ModuleType, tmp_path: Path
    ):
        step = _launcher(prepush, tmp_path, "launched", "import sys; print('got', sys.argv[1])")
        (result,) = _run(prepush, tmp_path, [step])
        assert result.outcome == "passed"
        assert "got argument" in result.log.read_text(encoding="utf-8")

    def test_a_passing_step_passes(self, prepush: ModuleType, tmp_path: Path):
        (result,) = _run(prepush, tmp_path, [_step(prepush, "ok", "print('fine')")])
        assert result.outcome == "passed"
        assert "fine" in result.log.read_text(encoding="utf-8")
        assert prepush.exit_code([result]) == 0

    def test_a_failing_step_fails_and_keeps_its_output(self, prepush: ModuleType, tmp_path: Path):
        code = "import sys; print('what went wrong'); sys.exit(3)"
        (result,) = _run(prepush, tmp_path, [_step(prepush, "bad", code)])
        assert result.outcome == "failed"
        assert "what went wrong" in result.log.read_text(encoding="utf-8")
        assert prepush.exit_code([result]) == 1

    def test_the_first_red_stops_the_rest(self, prepush: ModuleType, tmp_path: Path):
        # `bad` fails only once `slow` is running: a worker that has not yet picked `slow` up
        # when `bad` fails would leave it "not run", which is a different outcome.
        started = (tmp_path / "slow-started").as_posix()
        steps = [
            _step(
                prepush,
                "bad",
                "import os, time, sys\n"
                f"end = time.monotonic() + 60\n"
                f"while not os.path.exists({started!r}) and time.monotonic() < end:\n"
                "    time.sleep(0.01)\n"
                "sys.exit(1)",
            ),
            _step(
                prepush,
                "slow",
                f"import time; open({started!r}, 'w').close(); time.sleep(60)",
            ),
            _step(prepush, "later", "print('never')"),
        ]
        results = _run(prepush, tmp_path, steps, jobs=2)
        outcomes = {result.step.name: result.outcome for result in results}
        assert outcomes == {"bad": "failed", "slow": "stopped", "later": "not run"}
        assert prepush.exit_code(results) == 1

    @pytest.mark.parametrize("start", [_step, None], ids=["python", "launcher"])
    def test_a_stopped_step_takes_the_processes_it_started_with_it(
        self, prepush: ModuleType, tmp_path: Path, start: Any
    ):
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(20)
            slow = f"import time\n{_child(server, tmp_path, 'held.recv(1)')}\ntime.sleep(60)"
            bad = f"{_wait_for(tmp_path / 'child-started')}\nraise SystemExit(1)"
            steps = [
                start(prepush, "slow", slow)
                if start
                else _launcher(prepush, tmp_path, "slow", slow),
                _step(prepush, "bad", bad),
            ]
            results = _run(prepush, tmp_path, steps, jobs=2)
            assert [result.outcome for result in results] == ["stopped", "failed"]
            _assert_the_connection_ends(server)

    def test_a_step_that_ends_by_itself_leaves_running_what_it_left(
        self, prepush: ModuleType, tmp_path: Path
    ):
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(20)
            left = _child(server, tmp_path, "held.recv(1)\nheld.sendall(b'!')")
            code = f"{left}\n{_wait_for(tmp_path / 'child-started')}"
            (result,) = _run(prepush, tmp_path, [_step(prepush, "leaves", code)])
            assert result.outcome == "passed"
            held, _ = server.accept()
            with held:
                held.settimeout(20)
                held.sendall(b"?")
                assert held.recv(1) == b"!"

    def test_an_argument_cmd_would_read_as_its_own_never_reaches_a_launcher(
        self, prepush: ModuleType, tmp_path: Path
    ):
        for number, argument in enumerate(("C:/A&echo/INJECTED", "C:/%USERNAME%/work")):
            name = f"launched{number}"
            code = "import sys; print('got', sys.argv[1])"
            step = _launcher(prepush, tmp_path, name, code, argument)
            (result,) = _run(prepush, tmp_path, [step])
            log = result.log.read_text(encoding="utf-8")
            if sys.platform == "win32":
                assert result.outcome == "failed"
                assert "cmd.exe" in log
                assert "got" not in log
            else:
                assert f"got {argument}" in log

    def test_keep_going_runs_everything(self, prepush: ModuleType, tmp_path: Path):
        steps = [
            _step(prepush, "bad", "raise SystemExit(1)"),
            _step(prepush, "after", "print('ran')"),
        ]
        results = _run(prepush, tmp_path, steps, jobs=1, keep_going=True)
        assert [result.outcome for result in results] == ["failed", "passed"]
        assert prepush.exit_code(results) == 1

    def test_the_commands_of_a_step_run_in_order_and_stop_at_a_failure(
        self, prepush: ModuleType, tmp_path: Path
    ):
        commands = tuple(
            prepush.Command((sys.executable, "-c", code))
            for code in ("print('one')", "raise SystemExit(2)", "print('three')")
        )
        step = prepush.Step(name="s", checks=(), commands=commands, modes=frozenset({"fast"}))
        (result,) = _run(prepush, tmp_path, [step])
        log = result.log.read_text(encoding="utf-8")
        assert result.outcome == "failed"
        assert "one" in log
        assert "three" not in log

    def test_results_come_back_in_the_order_of_the_steps(self, prepush: ModuleType, tmp_path: Path):
        steps = [
            _step(prepush, "slower", "import time; time.sleep(0.5)"),
            _step(prepush, "quick", "pass"),
        ]
        results = _run(prepush, tmp_path, steps)
        assert [result.step.name for result in results] == ["slower", "quick"]

    def test_a_skipped_step_is_reported_not_run(self, prepush: ModuleType, tmp_path: Path):
        step = _step(prepush, "absent", "raise SystemExit(1)")
        decision = prepush.Decision(step=step, runs=False, reason="npm is not installed")
        (result,) = prepush.execute([decision], logs=tmp_path, root=tmp_path, jobs=1)
        assert result.outcome == "skipped"
        assert prepush.exit_code([result]) == 0

    def test_a_step_runs_in_its_folder_with_its_environment(
        self, prepush: ModuleType, tmp_path: Path
    ):
        (tmp_path / "sub").mkdir()
        code = "import os, pathlib; print(pathlib.Path.cwd().name, os.environ['PREPUSH_X'])"
        command = prepush.Command((sys.executable, "-c", code), cwd="sub")
        step = prepush.Step(
            name="where",
            checks=(),
            commands=(command,),
            modes=frozenset({"fast"}),
            env=(("PREPUSH_X", "yes"),),
        )
        (result,) = _run(prepush, tmp_path, [step])
        assert "sub yes" in result.log.read_text(encoding="utf-8")


def _refuses(*_: object) -> int:
    """A call to Windows that says no."""
    return 0


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows' own")
class TestTheJobOfAStep:
    def test_a_process_windows_will_not_put_in_a_job_fails_its_step_unrun(
        self, prepush: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(prepush._kernel32, "AssignProcessToJobObject", _refuses)
        ran = tmp_path / "ran"
        code = f"open({ran.as_posix()!r}, 'w').close()"
        (result,) = _run(prepush, tmp_path, [_step(prepush, "refused", code)])
        assert result.outcome == "failed"
        assert "in its job" in result.log.read_text(encoding="utf-8")
        assert not ran.exists()

    def test_a_job_windows_will_not_end_is_said_and_closed_on_its_processes(
        self, prepush: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(prepush._kernel32, "TerminateJobObject", _refuses)
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(20)
            slow = f"import time\n{_child(server, tmp_path, 'held.recv(1)')}\ntime.sleep(60)"
            bad = f"{_wait_for(tmp_path / 'child-started')}\nraise SystemExit(1)"
            steps = [_step(prepush, "slow", slow), _step(prepush, "bad", bad)]
            results = _run(prepush, tmp_path, steps, jobs=2)
            assert [result.outcome for result in results] == ["stopped", "failed"]
            assert "refused to end" in results[0].reason
            assert "refused to end" in results[0].log.read_text(encoding="utf-8")
            _assert_the_connection_ends(server)

    def test_prepush_ended_outright_takes_its_steps_processes_with_it(self, tmp_path: Path):
        with socket.create_server(("127.0.0.1", 0)) as server:
            # Only so that a run that never connects ends: three interpreters start first,
            # which a loaded machine does slowly.
            server.settimeout(120)
            step = f"import time\n{_child(server, tmp_path, 'held.recv(1)')}\ntime.sleep(60)"
            driver = (
                "import importlib.util, sys\n"
                "from pathlib import Path\n"
                f"spec = importlib.util.spec_from_file_location('prepush', {str(SCRIPT)!r})\n"
                "prepush = importlib.util.module_from_spec(spec)\n"
                "sys.modules['prepush'] = prepush\n"
                "spec.loader.exec_module(prepush)\n"
                f"command = prepush.Command((sys.executable, '-c', {step!r}))\n"
                "step = prepush.Step('s', (), (command,), frozenset({'fast'}))\n"
                f"folder = Path({str(tmp_path)!r})\n"
                "prepush.execute([prepush.Decision(step, True)], logs=folder, root=folder, jobs=1)"
            )
            running = subprocess.Popen([sys.executable, "-c", driver])  # noqa: S603 -- this test's own
            try:
                held, _ = server.accept()
            finally:
                running.kill()
                running.wait()
            _assert_the_connection_ends(held=held)


class TestTheSummary:
    def _result(self, prepush: ModuleType, name: str, outcome: str, seconds: float, **kw: Any):
        step = prepush.Step(name=name, checks=("Some check",), commands=(), modes=frozenset())
        return prepush.Result(step=step, outcome=outcome, seconds=seconds, **kw)

    def test_one_row_per_step_in_the_order_given(self, prepush: ModuleType):
        table = prepush.summary(
            [
                self._result(prepush, "b", "passed", 1.25, peak=200 * 2**20),
                self._result(prepush, "a", "failed", 30.0),
                self._result(prepush, "c", "skipped", 0.0, reason="npm is not installed"),
            ]
        )
        rows = [line for line in table.splitlines() if line.startswith("| ") and "---" not in line]
        assert [row.split("|")[1].strip() for row in rows[1:]] == ["b", "a", "c"]
        assert "1.2" in rows[1] or "1.3" in rows[1]
        assert "200" in rows[1]
        assert "npm is not installed" in rows[3]

    def test_it_is_the_same_text_for_the_same_results(self, prepush: ModuleType):
        results = [self._result(prepush, "x", "passed", 2.0)]
        assert prepush.summary(results) == prepush.summary(results)

    def test_it_names_what_was_not_run(self, prepush: ModuleType):
        """A step that did not run is named in the pull request's description."""
        results = [
            self._result(prepush, "x", "skipped", 0.0, reason="why"),
            self._result(prepush, "y", "passed", 1.0),
        ]
        note = prepush.unrun_note(results)
        assert "`x`" in note
        assert "why" in note
        assert "`y`" not in note

    def test_nothing_to_name_when_everything_ran(self, prepush: ModuleType):
        assert prepush.unrun_note([self._result(prepush, "y", "passed", 1.0)]) == ""


# ---------------------------------------------------------------- held to the workflows


def _workflow(name: str) -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _pull_request_checks() -> list[str]:
    from tests.test_contributor_docs import _pull_request_checks  # noqa: PLC0415

    return _pull_request_checks()


def _ci_commands() -> list[str]:
    """Every command line a replayed job runs, with what only a runner needs taken out."""
    found: list[str] = []
    for name in ("ci.yml", "fuzz.yml"):
        for job_id, job in _workflow(name)["jobs"].items():
            if job_id == "windows":
                continue
            for step in job["steps"]:
                for line in step.get("run", "").splitlines():
                    line = re.sub(r"^cd [^&]+&&\s*", "", line.strip())  # noqa: PLW2901
                    if re.match(r"(uv run|uv build|uvx|npm|npx|xvfb-run)\b", line):
                        found.append(line)
    return found


class TestHeldToTheWorkflows:
    def test_every_check_is_replayed_or_said_not_to_be(self, prepush: ModuleType):
        replayed = {check for step in prepush.STEPS for check in step.checks}
        for check in _pull_request_checks():
            assert check in replayed or check in prepush.NOT_REPLAYED, check

    def test_every_check_it_names_exists(self, prepush: ModuleType):
        checks = set(_pull_request_checks())
        named = {check for step in prepush.STEPS for check in step.checks}
        assert named | set(prepush.NOT_REPLAYED) <= checks

    def test_every_required_check_but_two_is_replayed(self, prepush: ModuleType):
        replayed = {check for step in prepush.STEPS for check in step.checks}
        assert set(prepush.REQUIRED) - replayed == {"Dependency review", "Tests on Windows"}

    def test_the_two_it_cannot_replay_are_said_to_be(self, prepush: ModuleType):
        assert {"Dependency review", "Tests on Windows"} <= set(prepush.NOT_REPLAYED)
        assert "--windows" in prepush.NOT_REPLAYED["Tests on Windows"]

    def test_the_commands_are_found(self):
        commands = _ci_commands()
        assert "uv run basedpyright" in commands
        assert "npm ci" in commands

    @pytest.mark.parametrize("command", sorted(set(_ci_commands())))
    def test_every_command_ci_runs_is_replayed(self, prepush: ModuleType, command: str):
        assert prepush.replayed(command), f"no step of scripts/prepush.py replays {command!r}"

    def test_nothing_it_claims_to_replay_is_gone_from_ci(self, prepush: ModuleType):
        commands = {prepush.as_ci_runs_it(command) for command in _ci_commands()}
        for step in prepush.STEPS:
            for line in step.replays:
                assert line in commands, f"{step.name} replays {line!r}, which CI no longer runs"

    def test_the_mutation_shards_are_cis(self, prepush: ModuleType):
        matrix = _workflow("ci.yml")["jobs"]["mutmut-clean"]["strategy"]["matrix"]["shard"]
        shards = [step for step in prepush.STEPS if re.fullmatch(r"mutation-\d", step.name)]
        assert len(shards) == len(matrix)

    def test_the_memory_cap_is_cis(self, prepush: ModuleType):
        run = _workflow("ci.yml")["jobs"]["mutmut-clean"]["steps"][-1]["run"]
        found = re.search(r"ulimit -v (\d+)", run)
        assert found
        assert int(found.group(1)) == prepush.SHARD_MEMORY_KIB


# ---------------------------------------------------------------- held to the guides


def _section(text: str, heading: str) -> str:
    found = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE
    )
    assert found, f"no section {heading!r}"
    return found.group(1)


class TestHeldToTheGuides:
    @pytest.mark.parametrize("path", [CONTRIBUTING, GUIDE], ids=lambda p: p.name)
    def test_before_you_push_names_the_script_and_its_modes(self, path: Path):
        section = _section(path.read_text(encoding="utf-8"), "Before you push")
        for words in (
            "uv run python scripts/prepush.py",
            "--fast",
            "--full",
            "--keep-going",
        ):
            assert words in section, f"{path.name}: {words}"

    @pytest.mark.parametrize("path", [CONTRIBUTING, GUIDE], ids=lambda p: p.name)
    def test_it_states_the_rule(self, path: Path):
        section = " ".join(_section(path.read_text(encoding="utf-8"), "Before you push").split())
        assert "A failing step blocks the push" in section
        assert "named in the pull request's description" in section

    def test_the_guide_times_every_step(self, prepush: ModuleType):
        section = _section(GUIDE.read_text(encoding="utf-8"), "Before you push")
        rows = re.findall(r"^\| `([^`]+)` \|", section, re.MULTILINE)
        assert rows == [step.name for step in prepush.STEPS]

    def test_the_guide_lists_the_windows_pitfalls(self):
        text = GUIDE.read_text(encoding="utf-8")
        assert "### Windows pitfalls" in text

    def test_the_pull_request_template_asks_for_the_table(self):
        template = (ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
        assert "table prepush.py prints" in template


# ---------------------------------------------------------------- what is printed


def test_the_plan_can_be_listed_without_running(prepush: ModuleType):
    decisions = prepush.plan("default", ["README.md"], which=_everything, platform="linux")
    lines = prepush.listing(decisions).splitlines()
    assert [line.split()[0] for line in lines] == [step.name for step in prepush.STEPS]
    (editor,) = [line for line in lines if line.startswith("editor ")]
    assert "skip" in editor
    assert "editor/" in editor


# ---------------------------------------------------------------- Windows, on demand


class FakeGh:
    """`gh` as `ask_windows` calls it: each command answered from a script, and recorded."""

    def __init__(self, answers: dict[str, list[tuple[int, str]]]) -> None:
        self.answers = answers
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        self.calls.append(argv)
        key = " ".join(argv[:2])
        queue = self.answers.get(key, [(0, "")])
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def called(self, words: str) -> list[list[str]]:
        return [call for call in self.calls if " ".join(call).startswith(words)]


def _runs(*runs: tuple[int, str]) -> tuple[int, str]:
    import json  # noqa: PLC0415

    return 0, json.dumps([{"databaseId": i, "headSha": sha, "url": f"u/{i}"} for i, sha in runs])


HEAD = "a" * 40


def _no_wait(_: float) -> None:
    """A `sleep` that does not."""


def _ask(prepush: ModuleType, gh: FakeGh | None, **options: Any) -> tuple[int, list[str]]:
    said: list[str] = []
    options.setdefault("tests", [])
    options.setdefault("extra", "")
    options.setdefault("branch", "claude/x")
    options.setdefault("head", HEAD)
    options.setdefault("remote", HEAD)
    code = prepush.ask_windows(gh=gh, sleep=_no_wait, echo=said.append, **options)
    return code, said


def _gh(**overrides: list[tuple[int, str]]) -> FakeGh:
    answers = {
        "auth status": [(0, "")],
        "run list": [_runs((7, HEAD)), _runs((8, HEAD), (7, HEAD))],
        "workflow run": [(0, "")],
        "run watch": [(0, "")],
        "run view": [(0, "")],
    }
    answers.update({key.replace("_", " "): value for key, value in overrides.items()})
    return FakeGh(answers)


class TestAskingWindows:
    def test_the_dispatch_names_the_branch_and_the_tests(self, prepush: ModuleType):
        gh = _gh()
        code, _ = _ask(prepush, gh, tests=["tests/test_cli.py", "tests/test_pdf.py"], extra="-x")
        (dispatch,) = gh.called("workflow run")
        assert dispatch == [
            "workflow",
            "run",
            "windows.yml",
            "--ref",
            "claude/x",
            "-f",
            "tests=tests/test_cli.py tests/test_pdf.py",
            "-f",
            "extra_args=-x",
        ]
        assert code == 0

    def test_no_tests_means_what_the_required_job_runs(self, prepush: ModuleType):
        gh = _gh()
        _ask(prepush, gh)
        (dispatch,) = gh.called("workflow run")
        assert "tests=" in dispatch

    def test_it_watches_the_run_it_started(self, prepush: ModuleType):
        gh = _gh()
        code, said = _ask(prepush, gh)
        (watch,) = gh.called("run watch")
        assert watch[:3] == ["run", "watch", "8"]
        assert "--exit-status" in watch
        assert code == 0
        assert any("u/8" in line for line in said)

    def test_not_a_run_of_another_commit(self, prepush: ModuleType):
        gh = _gh(run_list=[_runs((7, HEAD)), _runs((9, "b" * 40), (7, HEAD)), _runs((10, HEAD))])
        _ask(prepush, gh)
        (watch,) = gh.called("run watch")
        assert watch[2] == "10"

    def test_it_waits_for_the_run_a_bounded_time(self, prepush: ModuleType):
        gh = _gh(run_list=[_runs((7, HEAD))])
        code, said = _ask(prepush, gh)
        assert code == 1
        assert gh.called("run watch") == []
        assert any("no run" in line.lower() for line in said)
        assert len(gh.called("run list")) <= prepush.RUN_POLLS + 1

    def test_a_branch_not_pushed_is_said_to_be_and_nothing_runs(self, prepush: ModuleType):
        gh = _gh()
        code, said = _ask(prepush, gh, remote="")
        assert code == 1
        assert gh.called("workflow run") == []
        assert any("git push" in line for line in said)

    def test_a_branch_behind_its_commits_is_said_to_be(self, prepush: ModuleType):
        gh = _gh()
        code, said = _ask(prepush, gh, remote="c" * 40)
        assert code == 1
        assert gh.called("workflow run") == []
        assert any("git push" in line for line in said)

    def test_without_gh(self, prepush: ModuleType):
        code, said = _ask(prepush, None)
        assert code == 1
        assert any(line.startswith("gh is not installed") for line in said)

    def test_without_a_sign_in(self, prepush: ModuleType):
        gh = _gh(auth_status=[(1, "")])
        code, said = _ask(prepush, gh)
        assert code == 1
        assert any("gh auth login" in line for line in said)
        assert gh.called("workflow run") == []

    def test_a_red_run_names_the_failing_tests(self, prepush: ModuleType):
        log = (
            "windows\tTests\tFAILED tests/test_cli.py::test_one - AssertionError\n"
            "windows\tTests\tFAILED tests/test_pdf.py::TestA::test_two - OSError\n"
            "windows\tTests\t2 failed, 100 passed\n"
        )
        gh = _gh(run_watch=[(1, "")], run_view=[(0, log)])
        code, said = _ask(prepush, gh)
        assert code == 1
        text = "\n".join(said)
        assert "tests/test_cli.py::test_one" in text
        assert "tests/test_pdf.py::TestA::test_two" in text
        assert "2 failed, 100 passed" in text

    def test_its_table_is_the_one_the_steps_print(self, prepush: ModuleType):
        gh = _gh()
        _, said = _ask(prepush, gh)
        assert any(line.startswith("| windows-on-demand | passed |") for line in said)

    def test_failing_tests_are_read_from_the_log(self, prepush: ModuleType):
        log = "job\tstep\t2026-12-02T10:00:00Z FAILED tests/test_x.py::test_y[a b] - E\n"
        assert prepush.failing_tests(log) == ["tests/test_x.py::test_y[a b]"]


def test_a_workflow_github_does_not_know_yet_is_explained(prepush: ModuleType):
    """GitHub dispatches a workflow only once its file is on the default branch."""
    refused = (1, "HTTP 404: workflow windows.yml not found on the default branch (https://…)")
    gh = _gh(workflow_run=[refused])
    code, said = _ask(prepush, gh)
    assert code == 1
    assert any("not on main yet" in line for line in said)
    assert gh.called("run watch") == []


def test_a_failed_step_is_shown_where_the_console_cannot_write_its_log(
    prepush: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Windows gives a pipe cp1252, which lacks characters that tools print."""
    code = "import sys; sys.stdout.buffer.write('\\u2713 then\\n'.encode()); sys.exit(1)"
    decision = prepush.Decision(step=_step(prepush, "bad", code), runs=True)

    def planned(mode: str, changed: list[str]) -> list[Any]:
        return [decision]

    def unchanged(base: str) -> list[str]:
        return []

    written = {name: io.BytesIO() for name in ("stdout", "stderr")}
    for name, buffer in written.items():
        monkeypatch.setattr(sys, name, io.TextIOWrapper(buffer, encoding="cp1252"))
    monkeypatch.setattr(sys, "argv", ["prepush.py"])
    monkeypatch.setattr(prepush, "plan", planned)
    monkeypatch.setattr(prepush, "changed_files", unchanged)
    monkeypatch.setattr(prepush, "ROOT", tmp_path)
    assert prepush.main() == 1
    sys.stdout.flush()
    assert "\u2713 then" in written["stdout"].getvalue().decode("utf-8")
    assert sys.stderr.encoding == "utf-8"


def test_twine_checks_the_distributions_alone(prepush: ModuleType, tmp_path: Path):
    """`uv build` writes a `.gitignore` beside them, which CI's `dist/*` never matches."""
    for name in (".gitignore", "scenet-1.0.tar.gz", "scenet-1.0-py3-none-any.whl"):
        (tmp_path / name).write_text("", encoding="utf-8")
    assert [path.name for path in prepush.distributions(tmp_path)] == [
        "scenet-1.0-py3-none-any.whl",
        "scenet-1.0.tar.gz",
    ]
