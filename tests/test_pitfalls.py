"""`scripts/pitfalls.py` finds, without running anything, what broke CI after a green laptop.

Two kinds. A test that cannot pass in mutmut's mutants tree, which only the required
*Mutation clean run* sees: one that compares a mutated file's text, or one that keeps a
child process speaking over pipes. And code that works everywhere but Windows, which only
*Tests on Windows* sees and no Mac or Linux machine can replay. Each rule is narrow on
purpose: the tree has no finding, and a line it is wrong about says so in a comment.
"""

import importlib.util
import sys
import textwrap
from pathlib import Path
from types import ModuleType

import pytest

from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pitfalls() -> ModuleType:
    """Import `scripts/pitfalls.py`, which is a script rather than a package module."""
    path = ROOT / "scripts" / "pitfalls.py"
    spec = importlib.util.spec_from_file_location("pitfalls", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["pitfalls"] = module
    spec.loader.exec_module(module)
    return module


MARKERS = frozenset({"reads_the_source", "needs_a_clean_child_process"})
MUTATED = ("src/scenet/emit/*", "src/scenet/core.py")


def _rules(pitfalls: ModuleType, source: str, path: str = "tests/test_x.py", **kw) -> list[str]:
    kw.setdefault("markers", MARKERS)
    kw.setdefault("mutated", MUTATED)
    kw.setdefault("deselected", frozenset())
    found = pitfalls.check(textwrap.dedent(source), path, **kw)
    return [finding.rule for finding in found]


# ---------------------------------------------------------------- the mutants tree


class TestReadsTheSource:
    def test_comparing_a_mutated_file_s_text(self, pitfalls: ModuleType):
        source = """
            def test_committed():
                assert make() == (ROOT / "src" / "scenet" / "emit" / "cmyk.py").read_text()
        """
        assert _rules(pitfalls, source) == ["reads-source"]

    def test_through_a_name_bound_to_it(self, pitfalls: ModuleType):
        source = """
            CMYK = ROOT / "src" / "scenet" / "emit" / "cmyk.py"

            def test_committed():
                written = CMYK.read_text(encoding="utf-8")
                assert written == make()
        """
        assert _rules(pitfalls, source) == ["reads-source"]

    def test_a_path_written_whole(self, pitfalls: ModuleType):
        source = """
            def test_committed():
                assert (ROOT / "src/scenet/core.py").read_text() != ""
        """
        assert _rules(pitfalls, source) == ["reads-source"]

    def test_asking_inspect_for_a_function_s_source(self, pitfalls: ModuleType):
        source = """
            import inspect

            def test_shape():
                assert "return" in inspect.getsource(layout)
        """
        assert _rules(pitfalls, source) == ["reads-source"]

    def test_inside_a_test_class(self, pitfalls: ModuleType):
        source = """
            import inspect

            class TestIt:
                def test_shape(self):
                    assert inspect.getsource(layout)
        """
        assert _rules(pitfalls, source) == ["reads-source"]

    def test_through_a_helper_of_the_module(self, pitfalls: ModuleType):
        source = """
            import inspect

            def _text():
                return inspect.getsource(layout)

            def test_shape():
                assert "x" in _text()
        """
        assert _rules(pitfalls, source) == ["reads-source"]

    @pytest.mark.parametrize(
        "mark",
        [
            "@reads_the_source",
            "@under_mutmut.reads_the_source",
            "@needs_a_clean_child_process",
        ],
    )
    def test_not_when_marked(self, pitfalls: ModuleType, mark: str):
        source = f"""
            import inspect

            {mark}
            def test_shape():
                assert inspect.getsource(layout)
        """
        assert _rules(pitfalls, source) == []

    def test_not_when_its_class_is_marked(self, pitfalls: ModuleType):
        source = """
            import inspect

            @reads_the_source
            class TestIt:
                def test_shape(self):
                    assert inspect.getsource(layout)
        """
        assert _rules(pitfalls, source) == []

    def test_not_when_the_module_is_marked(self, pitfalls: ModuleType):
        source = """
            import inspect

            pytestmark = [reads_the_source]

            def test_shape():
                assert inspect.getsource(layout)
        """
        assert _rules(pitfalls, source) == []

    def test_not_a_file_mutmut_leaves_alone(self, pitfalls: ModuleType):
        source = """
            def test_committed():
                assert make() == (ROOT / "src" / "scenet" / "identifier_tables.py").read_text()
        """
        assert _rules(pitfalls, source) == []

    def test_not_looking_for_a_phrase_in_it(self, pitfalls: ModuleType):
        """Text a rewrite keeps, as a string or a comment, is still there under mutmut."""
        source = """
            def test_written_beside_it():
                text = (ROOT / "src" / "scenet" / "emit" / "cmyk.py").read_text()
                assert "a table" in text
        """
        assert _rules(pitfalls, source) == []

    def test_not_outside_the_tests(self, pitfalls: ModuleType):
        source = """
            import inspect

            def test_shape():
                assert inspect.getsource(layout)
        """
        assert _rules(pitfalls, source, path="scripts/x.py") == []


class TestAChildSpeakingOverPipes:
    def test_an_mcp_session_over_stdio(self, pitfalls: ModuleType):
        source = """
            from mcp import StdioServerParameters

            def test_session():
                parameters = StdioServerParameters(command="scenet", args=["mcp"])
        """
        assert _rules(pitfalls, source) == ["stdio-child"]

    def test_a_process_with_a_pipe(self, pitfalls: ModuleType):
        source = """
            import subprocess

            def test_session():
                subprocess.Popen(["scenet", "mcp"], stdin=subprocess.PIPE)
        """
        assert _rules(pitfalls, source) == ["stdio-child"]

    def test_not_a_process_that_writes_nowhere(self, pitfalls: ModuleType):
        source = """
            import subprocess

            def test_server():
                subprocess.Popen(["scenet", "mcp"], stdout=subprocess.DEVNULL)
        """
        assert _rules(pitfalls, source) == []

    def test_not_when_marked(self, pitfalls: ModuleType):
        source = """
            from mcp import StdioServerParameters

            @needs_a_clean_child_process
            def test_session():
                StdioServerParameters(command="scenet", args=["mcp"])
        """
        assert _rules(pitfalls, source) == []

    def test_not_when_mutmut_deselects_it(self, pitfalls: ModuleType):
        source = """
            from mcp import StdioServerParameters

            class TestIt:
                def test_session(self):
                    StdioServerParameters(command="scenet", args=["mcp"])
        """
        deselected = frozenset({"tests/test_x.py::TestIt::test_session"})
        assert _rules(pitfalls, source, deselected=deselected) == []


# ---------------------------------------------------------------- Windows


class TestWindows:
    @pytest.mark.parametrize(
        "line",
        [
            "os.fork()",
            "os.killpg(1, 9)",
            "os.kill(pid, signal.SIGKILL)",
            "signal.alarm(3)",
            "os.getuid()",
        ],
    )
    def test_what_only_posix_has(self, pitfalls: ModuleType, line: str):
        source = f"""
            import os
            import signal

            def run():
                {line}
        """
        assert _rules(pitfalls, source, path="src/scenet/x.py") == ["posix-only"]

    @pytest.mark.parametrize("module", ["resource", "fcntl", "pwd", "termios"])
    def test_a_module_only_posix_has(self, pitfalls: ModuleType, module: str):
        assert _rules(pitfalls, f"import {module}\n", path="scripts/x.py") == ["posix-only"]

    @pytest.mark.parametrize(
        "guarded",
        [
            'if sys.platform != "win32":\n    os.fork()',
            'if os.name == "posix":\n    os.fork()',
            "if hasattr(os, 'fork'):\n    os.fork()",
            'uid = hasattr(os, "geteuid") and os.geteuid() == 0',
            'uid = sys.platform == "win32" or os.geteuid() == 0',
            "try:\n    import resource\nexcept ImportError:\n    resource = None",
            'x = os.fork() if sys.platform == "linux" else 0',
        ],
    )
    def test_not_where_the_platform_is_asked_first(self, pitfalls: ModuleType, guarded: str):
        assert _rules(pitfalls, f"import os\nimport sys\n{guarded}\n", path="src/scenet/x.py") == []

    def test_not_in_a_test_skipped_on_windows(self, pitfalls: ModuleType):
        source = """
            import os
            import sys

            @pytest.mark.skipif(sys.platform == "win32", reason="no fork")
            def test_fork():
                os.fork()
        """
        assert _rules(pitfalls, source) == []

    def test_making_a_symbolic_link_in_a_test(self, pitfalls: ModuleType):
        source = """
            def test_link(tmp_path):
                (tmp_path / "a").symlink_to(tmp_path / "b")
        """
        assert _rules(pitfalls, source) == ["symlink"]

    def test_not_a_link_made_where_it_may_be_refused(self, pitfalls: ModuleType):
        source = """
            def _can_link(tmp_path):
                try:
                    (tmp_path / "probe").symlink_to(tmp_path)
                except OSError:
                    return False
                return True

            def test_link(tmp_path):
                if not _can_link(tmp_path):
                    pytest.skip("no links here")
                (tmp_path / "a").symlink_to(tmp_path / "b")
        """
        assert _rules(pitfalls, source) == []

    def test_a_link_check_that_misses_a_junction(self, pitfalls: ModuleType):
        source = """
            def outside(path):
                return path.is_symlink()
        """
        assert _rules(pitfalls, source, path="src/scenet/paths.py") == ["junction"]

    def test_not_one_that_knows_of_junctions(self, pitfalls: ModuleType):
        source = """
            def outside(path):
                return path.is_symlink() or path.is_junction()
        """
        assert _rules(pitfalls, source, path="src/scenet/paths.py") == []

    def test_a_stat_result_made_by_hand(self, pitfalls: ModuleType):
        source = """
            import os

            def test_small():
                os.stat_result((0o100644, 0, 0, 0, 0, 0, 5, 0, 0, 0))
        """
        assert _rules(pitfalls, source) == ["stat-result"]

    def test_not_one_made_knowing_what_windows_adds(self, pitfalls: ModuleType):
        source = """
            import os

            def test_small():
                found = os.stat_result((0o100644, 0, 0, 0, 0, 0, 5, 0, 0, 0))
                assert getattr(found, "st_file_attributes", None) is None
        """
        assert _rules(pitfalls, source) == []

    @pytest.mark.parametrize("call", ["sys.setrecursionlimit(10_000)", "sys.getrecursionlimit()"])
    def test_leaning_on_the_recursion_limit(self, pitfalls: ModuleType, call: str):
        source = f"import sys\n\ndef test_deep():\n    depth = {call}\n"
        assert _rules(pitfalls, source) == ["recursion"]


class TestAllowing:
    def test_a_comment_with_a_reason_allows_one_line(self, pitfalls: ModuleType):
        source = """
            import os

            def test_small():
                os.stat_result((0,) * 10)  # pitfall-ok: stat-result -- reads st_mode alone
        """
        assert _rules(pitfalls, source) == []

    def test_on_the_line_above(self, pitfalls: ModuleType):
        source = """
            import os

            def test_small():
                # pitfall-ok: stat-result -- reads st_mode alone
                os.stat_result((0,) * 10)
        """
        assert _rules(pitfalls, source) == []

    def test_only_the_rule_it_names(self, pitfalls: ModuleType):
        source = """
            import os

            def test_small():
                os.stat_result((0,) * 10)  # pitfall-ok: recursion -- not this one
        """
        assert _rules(pitfalls, source) == ["stat-result"]

    def test_never_without_a_reason(self, pitfalls: ModuleType):
        source = """
            import os

            def test_small():
                os.stat_result((0,) * 10)  # pitfall-ok: stat-result
        """
        assert _rules(pitfalls, source) == ["stat-result"]


class TestTheReport:
    def test_a_finding_names_its_file_line_and_rule(self, pitfalls: ModuleType):
        source = "import os\n\nos.fork()\n"
        (finding,) = pitfalls.check(
            source, "src/scenet/x.py", markers=MARKERS, mutated=MUTATED, deselected=frozenset()
        )
        assert str(finding).startswith("src/scenet/x.py:3: posix-only: ")

    def test_every_rule_is_explained(self, pitfalls: ModuleType):
        assert set(pitfalls.RULES) == {
            "reads-source",
            "stdio-child",
            "posix-only",
            "symlink",
            "junction",
            "stat-result",
            "recursion",
        }
        assert all(pitfalls.RULES.values())


# ---------------------------------------------------------------- the tree


def test_the_markers_are_read_from_under_mutmut(pitfalls: ModuleType):
    assert "reads_the_source" in pitfalls.markers(ROOT)


def test_the_deselected_tests_are_read_from_pyproject(pitfalls: ModuleType):
    assert "tests/test_mcp.py::TestStdoutStaysClean::test_over_a_real_stdio_session" in (
        pitfalls.deselected(ROOT)
    )


@reads_the_source  # it scans `src/`, which mutmut rewrites
def test_the_tree_has_no_finding(pitfalls: ModuleType):
    assert [str(finding) for finding in pitfalls.scan(ROOT)] == []


@reads_the_source  # each weekly leg narrows `only_mutate`, which this reads
def test_a_marked_test_of_the_tree_is_found_once_unmarked(pitfalls: ModuleType):
    """The rule finds what the mark is on: the test that compares the generated module."""
    path = "tests/test_cmyk_twins.py"
    text = (ROOT / path).read_text(encoding="utf-8")
    assert "@reads_the_source\n" in text
    unmarked = text.replace("@reads_the_source\n", "", 1)
    found = pitfalls.check(
        unmarked,
        path,
        markers=pitfalls.markers(ROOT),
        mutated=pitfalls.mutated(ROOT),
        deselected=pitfalls.deselected(ROOT),
    )
    assert [finding.rule for finding in found] == ["reads-source"]
