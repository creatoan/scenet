"""Find, without running anything, what passes on a laptop and fails a pull request's CI.

    python scripts/pitfalls.py

Two kinds, each seen only by a CI job a Mac or Linux laptop does not replay as such:

- **The mutants tree**, where the required *Mutation clean run* runs the suite with every
  mutated file rewritten. A test that compares such a file's text, or asks `inspect` for
  a function's source, reads the rewrite (`reads-source`). A test that keeps a child
  process speaking over pipes loses it there (`stdio-child`). Either is marked with a mark
  from `tests/under_mutmut.py`, or deselected in `[tool.mutmut]`.
- **Windows**, where *Tests on Windows* runs: what only POSIX has, links that need a
  privilege, junctions a link check misses, the fields Windows adds to a `stat_result`,
  and a recursion depth the smaller Windows stack cannot reach.

`scripts/prepush.py` runs it. Each rule is narrow, so that the tree has no finding; a line
it is wrong about says so, with the rule and a reason:

    os.stat_result((mode, *found[1:]))  # pitfall-ok: stat-result -- reads st_mode alone

The comment may also stand on the line above. One without a reason allows nothing.
"""

import ast
import fnmatch
import itertools
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: Every rule, and what to do about a finding of it.
RULES: dict[str, str] = {
    "reads-source": (
        "compares a mutated file's text, or asks inspect for source, which mutmut rewrites: "
        "mark it @reads_the_source (tests/under_mutmut.py)"
    ),
    "stdio-child": (
        "keeps a child process speaking over pipes, which does not survive mutmut's tree: "
        "mark it with a skip from tests/under_mutmut.py, or deselect it in [tool.mutmut]"
    ),
    "posix-only": (
        "Windows has no such call or module: ask sys.platform, os.name or hasattr first, "
        "or skip the test there"
    ),
    "symlink": (
        "making a symbolic link needs a privilege on Windows: catch OSError, or skip the "
        "test when a probe link fails"
    ),
    "junction": (
        "a link check that misses an NTFS junction, which is_symlink() and S_ISLNK do not "
        "see: check is_junction() or st_file_attributes as well"
    ),
    "stat-result": (
        "on Windows a stat_result made from a tuple has st_file_attributes and "
        "st_reparse_tag set to None: build one with the fields the code reads"
    ),
    "recursion": (
        "the Windows main thread's stack is 1 MiB, so a depth safe on Linux can crash "
        "there: bound the depth in the code, not by the interpreter's limit"
    ),
}

ALLOW = re.compile(r"#\s*pitfall-ok:\s*([a-z-]+)\s*--\s*\S")

#: Calls and constants only POSIX has, as `module.name`.
POSIX_ONLY = frozenset(
    {
        *(
            f"os.{name}"
            for name in (
                "fork",
                "forkpty",
                "setsid",
                "setpgrp",
                "killpg",
                "getpgid",
                "getuid",
                "geteuid",
                "getgid",
                "getegid",
                "wait3",
                "wait4",
                "WNOHANG",
                "chown",
                "lchown",
                "mkfifo",
            )
        ),
        *(
            f"signal.{name}"
            for name in (
                "SIGKILL",
                "SIGALRM",
                "SIGHUP",
                "SIGUSR1",
                "SIGUSR2",
                "SIGCHLD",
                "SIGQUIT",
                "SIGPIPE",
                "alarm",
                "setitimer",
                "pause",
            )
        ),
    }
)
POSIX_MODULES = frozenset({"resource", "fcntl", "pwd", "grp", "termios", "pty", "tty"})
#: What a guard asks before it reaches for POSIX.
PLATFORM_QUESTIONS = re.compile(r"sys\.platform|os\.name|platform\.system|hasattr|IS_WINDOWS")
STDIO = frozenset({"StdioServerParameters", "stdio_client"})
INSPECT_SOURCE = frozenset({"getsource", "getsourcelines", "getsourcefile", "getfile"})
LINK_CHECKS = frozenset({"is_symlink", "islink", "S_ISLNK"})
JUNCTION_AWARE = ("is_junction", "st_file_attributes", "FILE_ATTRIBUTE_REPARSE_POINT")


@dataclass(frozen=True, order=True)
class Finding:
    """One line a rule found."""

    path: str
    line: int
    rule: str

    def __str__(self) -> str:
        """`path:line: rule: what to do`, as a compiler reports."""
        return f"{self.path}:{self.line}: {self.rule}: {RULES[self.rule]}"


# ---------------------------------------------------------------- reading the tree


def _dotted(node: ast.AST) -> str:
    """`a.b.c` for a name or an attribute chain, and "" for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else ""
    return ""


def _names(node: ast.AST) -> set[str]:
    return {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}


def _called(node: ast.AST) -> Iterator[tuple[ast.Call, str]]:
    """Every call under a node, with the last part of the name it calls."""
    for part in ast.walk(node):
        if isinstance(part, ast.Call):
            func = part.func
            if isinstance(func, ast.Attribute):
                yield part, func.attr
            elif isinstance(func, ast.Name):
                yield part, func.id


class _Module:
    """One file's syntax tree, with what the rules ask of it."""

    def __init__(self, text: str, path: str) -> None:
        self.text = text
        self.path = path
        self.tree = ast.parse(text, filename=path)
        self.lines = text.splitlines()
        self.parents: dict[ast.AST, ast.AST] = {
            child: parent
            for parent in ast.walk(self.tree)
            for child in ast.iter_child_nodes(parent)
        }
        self.functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {
            node.name: node
            for node in self.tree.body
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        self.constants: dict[str, ast.expr] = {}
        for node in self.tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.constants[target.id] = node.value

    def ancestors(self, node: ast.AST) -> Iterator[ast.AST]:
        while node in self.parents:
            node = self.parents[node]
            yield node

    def allowed(self, line: int, rule: str) -> bool:
        """Whether the line, or the one above it, allows this rule, with a reason."""
        for number in (line, line - 1):
            if 1 <= number <= len(self.lines):
                found = ALLOW.search(self.lines[number - 1])
                if found and found.group(1) == rule:
                    return True
        return False

    def path_of(self, node: ast.AST, seen: frozenset[str] = frozenset()) -> str:
        """The repository path a path expression builds, from its string parts in order."""
        parts: list[str] = []

        def visit(part: ast.AST) -> None:
            if isinstance(part, ast.Name) and part.id in self.constants and part.id not in seen:
                parts.append(self.path_of(self.constants[part.id], seen | {part.id}))
            elif isinstance(part, ast.Constant) and isinstance(part.value, str):
                parts.append(part.value)
            for child in ast.iter_child_nodes(part):
                visit(child)

        visit(node)
        return "/".join(part.strip("/") for part in parts if part)


# ---------------------------------------------------------------- the mutants tree


def _reads_a_mutated_file(module: _Module, call: ast.Call, mutated: Iterable[str]) -> bool:
    """`<path>.read_text()` compared whole, the path a file mutmut rewrites."""
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr in {"read_text", "read_bytes"}):
        return False
    built = module.path_of(func.value)
    start = built.find("src/")
    if start < 0 or not any(fnmatch.fnmatch(built[start:], pattern) for pattern in mutated):
        return False
    parent = module.parents.get(call)
    if isinstance(parent, ast.Compare):
        return all(isinstance(op, ast.Eq | ast.NotEq) for op in parent.ops)
    if isinstance(parent, ast.Assign) and len(parent.targets) == 1:
        target = parent.targets[0]
        if isinstance(target, ast.Name):
            scope = next(
                (a for a in module.ancestors(parent) if isinstance(a, ast.FunctionDef)), None
            )
            return scope is not None and any(
                isinstance(node, ast.Compare)
                and all(isinstance(op, ast.Eq | ast.NotEq) for op in node.ops)
                and target.id in _names(node)
                for node in ast.walk(scope)
            )
    return False


def _direct(module: _Module, function: ast.AST, mutated: Iterable[str]) -> set[str]:
    """The rules a function's own body breaks in the mutants tree."""
    found: set[str] = set()
    for call, name in _called(function):
        asks_inspect = name in INSPECT_SOURCE and _dotted(call.func).startswith("inspect.")
        if asks_inspect or _reads_a_mutated_file(module, call, mutated):
            found.add("reads-source")
        elif name in STDIO or (
            name == "Popen"
            and any(
                keyword.arg in {"stdin", "stdout"} and _dotted(keyword.value).endswith("PIPE")
                for keyword in call.keywords
            )
        ):
            found.add("stdio-child")
    found.update(
        "stdio-child"
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and node.id in STDIO
    )
    return found


def _reached(module: _Module, function: ast.AST, mutated: Iterable[str]) -> set[str]:
    """The rules a function breaks, itself or through the module's helpers it calls."""
    found: set[str] = set()
    seen: set[str] = set()
    todo = [function]
    while todo:
        node = todo.pop()
        found |= _direct(module, node, mutated)
        for _, name in _called(node):
            if name in module.functions and name not in seen:
                seen.add(name)
                todo.append(module.functions[name])
    return found


def _marked(decorators: list[ast.expr], markers: frozenset[str]) -> bool:
    return any(
        _dotted(decorator).rsplit(".", 1)[-1] in markers
        or (
            isinstance(decorator, ast.Call)
            and _dotted(decorator.func).rsplit(".", 1)[-1] in markers
        )
        for decorator in decorators
    )


def _module_marked(module: _Module, markers: frozenset[str]) -> bool:
    value = module.constants.get("pytestmark")
    return value is not None and any(
        _dotted(node).rsplit(".", 1)[-1] in markers for node in ast.walk(value)
    )


def _tests(
    module: _Module,
) -> Iterator[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, list[ast.expr]]]:
    """Every test, its node id below the file, and the decorators that apply to it."""
    for node in module.tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
            "test"
        ):
            yield node.name, node, list(node.decorator_list)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef) and (
                    item.name.startswith("test")
                ):
                    decorators = [*node.decorator_list, *item.decorator_list]
                    yield f"{node.name}::{item.name}", item, decorators


def _mutants_tree(
    module: _Module,
    markers: frozenset[str],
    mutated: Iterable[str],
    deselected: frozenset[str],
) -> Iterator[Finding]:
    if not module.path.startswith("tests/") or _module_marked(module, markers):
        return
    for node_id, function, decorators in _tests(module):
        if _marked(decorators, markers) or f"{module.path}::{node_id}" in deselected:
            continue
        for rule in sorted(_reached(module, function, mutated)):
            yield Finding(module.path, function.lineno, rule)


# ---------------------------------------------------------------- Windows


def _guarded(module: _Module, node: ast.AST) -> bool:
    """Whether the platform is asked about before the node runs, or failure is caught."""
    child = node
    for parent in module.ancestors(node):
        if isinstance(parent, ast.If | ast.IfExp | ast.While) and PLATFORM_QUESTIONS.search(
            ast.unparse(parent.test)
        ):
            return True
        if isinstance(parent, ast.BoolOp):
            before = []
            for value in parent.values:
                if value is child:
                    break
                before.append(value)
            if any(PLATFORM_QUESTIONS.search(ast.unparse(value)) for value in before):
                return True
        if isinstance(parent, ast.Try) and child in parent.body:
            caught = " ".join(ast.unparse(h.type) for h in parent.handlers if h.type is not None)
            if not caught or re.search(r"ImportError|AttributeError|OSError|Exception", caught):
                return True
        if isinstance(parent, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and any(
            PLATFORM_QUESTIONS.search(ast.unparse(decorator)) for decorator in parent.decorator_list
        ):
            return True
        child = parent
    return False


def _skips(module: _Module, node: ast.AST) -> bool:
    """Whether the function holding a node can skip, or the node is in a `try`."""
    for parent in module.ancestors(node):
        if isinstance(parent, ast.Try) and parent.handlers:
            return True
        if isinstance(parent, ast.FunctionDef | ast.AsyncFunctionDef):
            body = ast.unparse(parent)
            return "skip" in body
    return False


def _windows(module: _Module) -> Iterator[Finding]:
    path, text = module.path, module.text
    in_tests = path.startswith("tests/")
    knows_attributes = any(word in text for word in JUNCTION_AWARE)
    for node in ast.walk(module.tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
            )
            if any(name.split(".")[0] in POSIX_MODULES for name in names) and not _guarded(
                module, node
            ):
                yield Finding(path, line, "posix-only")
        elif isinstance(node, ast.Attribute) and _dotted(node) in POSIX_ONLY:
            if not _guarded(module, node):
                yield Finding(path, line, "posix-only")
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            func = node.func
            last = func.attr if isinstance(func, ast.Attribute) else name
            if last == "stat_result" and not knows_attributes:
                yield Finding(path, line, "stat-result")
            elif name in {"sys.setrecursionlimit", "sys.getrecursionlimit"}:
                yield Finding(path, line, "recursion")
            elif (
                (last == "symlink_to" or name == "os.symlink")
                and in_tests
                and not _skips(module, node)
            ):
                yield Finding(path, line, "symlink")
            elif last in LINK_CHECKS and path.startswith("src/") and not knows_attributes:
                yield Finding(path, line, "junction")


# ---------------------------------------------------------------- checking


def check(
    text: str,
    path: str,
    *,
    markers: frozenset[str],
    mutated: Iterable[str],
    deselected: frozenset[str],
) -> list[Finding]:
    """Every finding in one file, in the order of its lines.

    Args:
        text: The file's text.
        path: Where it is, from the repository's root, with forward slashes.
        markers: The marks that skip a test in the mutants tree.
        mutated: The `only_mutate` patterns.
        deselected: The node ids `[tool.mutmut]` deselects.

    Returns:
        The findings no comment allows, sorted and each once.
    """
    module = _Module(text, path)
    found = {*_mutants_tree(module, markers, tuple(mutated), deselected), *_windows(module)}
    return sorted(finding for finding in found if not module.allowed(finding.line, finding.rule))


def markers(root: Path) -> frozenset[str]:
    """The marks `tests/under_mutmut.py` defines as skips under mutmut."""
    tree = ast.parse((root / "tests" / "under_mutmut.py").read_text(encoding="utf-8"))
    return frozenset(
        target.id
        for node in tree.body
        if isinstance(node, ast.Assign) and "skipif" in ast.unparse(node.value)
        for target in node.targets
        if isinstance(target, ast.Name)
    )


def _mutmut(root: Path) -> dict[str, list[str]]:
    with (root / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)["tool"]["mutmut"]


def mutated(root: Path) -> tuple[str, ...]:
    """The `only_mutate` patterns of `[tool.mutmut]`."""
    return tuple(_mutmut(root)["only_mutate"])


def deselected(root: Path) -> frozenset[str]:
    """The node ids `[tool.mutmut]` passes to `--deselect`."""
    arguments = _mutmut(root).get("pytest_add_cli_args", [])
    return frozenset(
        argument for flag, argument in itertools.pairwise(arguments) if flag == "--deselect"
    )


def _python_files(root: Path) -> list[str]:
    """The Python files git knows of, or would: tracked, and untracked but not ignored."""
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "--", "*.py"],  # noqa: S607
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    roots = ("src/", "tests/", "scripts/", "fuzz/", "conftest.py")
    return sorted(
        path for path in listed.split("\0") if path.startswith(roots) and (root / path).is_file()
    )


def scan(root: Path) -> list[Finding]:
    """Every finding in the repository's Python, file by file in path order."""
    marks, patterns, skipped = markers(root), mutated(root), deselected(root)
    return [
        finding
        for path in _python_files(root)
        for finding in check(
            (root / path).read_text(encoding="utf-8"),
            path,
            markers=marks,
            mutated=patterns,
            deselected=skipped,
        )
    ]


def main() -> int:
    """Print every finding; 1 if there is any."""
    found = scan(ROOT)
    for finding in found:
        print(finding)
    if found:
        print(f"{len(found)} pitfall(s): see docs/maintainer/index.md#windows-pitfalls")
        return 1
    print("No pitfall found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
