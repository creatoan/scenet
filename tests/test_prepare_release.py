"""`scripts/prepare_release.py`: one command sets the version everywhere a release names it.

A release used to be hand edits in several files, each held by a test that failed until
somebody made it. These tests hold the command to those same places, on a small project of
its own, and to the release that was last made by hand: from that commit's parent, the
command must give that commit's files, but for the words a person wrote.

A release candidate, `1.0.0rc1`, is not the latest release: what a reader installs, and
what the documentation says is not yet released, stay as they were.
"""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tarfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _load(name: str) -> ModuleType:
    """Import a script from `scripts/`, which is not a package."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# The two it imports by name, as `uv run python scripts/prepare_release.py` finds them.
_load("changelog_entries")
_load("site_versions")
prepare = _load("prepare_release")


# ---------------------------------------------------------------- a small project


def _json(data: object) -> str:
    return json.dumps(data, indent=2) + "\n"


def _editor_files(version: str) -> dict[str, str]:
    manifest = {"name": "scenet", "version": version, "engines": {"vscode": "^1.90.0"}}
    lockfile = {
        "name": "scenet",
        "version": version,
        "lockfileVersion": 3,
        "packages": {
            "": {"name": "scenet", "version": version},
            "node_modules/other": {"version": "0.17.0"},
        },
    }
    return {"editor/package.json": _json(manifest), "editor/package-lock.json": _json(lockfile)}


SERVER = {
    "name": "io.github.creatoan/scenet",
    "version": "0.17.0",
    "packages": [{"identifier": "scenet", "version": "0.17.0"}],
}

CHANGELOG = """\
# Changelog

## [Unreleased]

## [0.17.0] - 2026-01-02

### Fixed

- **An older fix.**

## [0.16.0] - 2026-12-22

### Added

- **An older thing.**

[Unreleased]: https://github.com/creatoan/scenet/compare/v0.17.0...HEAD
[0.17.0]: https://github.com/creatoan/scenet/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/creatoan/scenet/releases/tag/v0.16.0
"""

FILES = {
    "pyproject.toml": '[project]\nname = "scenet"\nversion = "0.17.0"\n\n[tool.x]\nversion = "9"\n',
    "uv.lock": (
        '[[package]]\nname = "other"\nversion = "0.17.0"\n\n'
        '[[package]]\nname = "scenet"\nversion = "0.17.0"\nsource = { editable = "." }\n'
    ),
    "server.json": _json(SERVER),
    **_editor_files("0.17.0"),
    "docs/howto/build_in_ci.md": (
        '        run: python -m pip install "scenet==0.17.0"\n\n'
        "*Last checked with Scenet 0.17.0. The documentation test suite runs.*\n"
    ),
    "docs/explanation/status.md": (
        "| Feature | Written as | Since |\n|---|---|---|\n"
        "| Old | `panel` | 0.1 |\n"
        "| New | `novelty` | 0.18, not yet released |\n\n"
        "Work marked *not yet released* is on `main`.\n"
    ),
    "docs/reference/cli.md": "*Since 0.1.*\n\n: A flag. *Since 0.18.*\n\nNew in 0.18.\n",
    "docs/reference/cli.since.toml": ('[options]\n"build --new" = "0.18"\n"build --old" = "0.1"\n'),
    "docs/reference/api/since.toml": '[since]\nnovelty = "0.18"\nold = "0.1"\n',
    "docs/reference/language/since.toml": '[keys]\n"novelty" = "0.18"\n"panel" = "0.1"\n',
    "docs/reference/diagnostics.since.toml": '[since]\n"new-note" = "0.18"\n"a" = "0.10"\n',
    "CHANGELOG.md": CHANGELOG,
    "changelog.d/README.md": "# How\n",
    "changelog.d/a.added.md": "- **A novelty.**\n",
}


def _write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return root


def _tree(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class Regenerated:
    """Stands in for the generators, and records that they were asked for."""

    def __init__(self) -> None:
        self.runs = 0

    def __call__(self, root: Path) -> None:
        self.runs += 1


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return _write(tmp_path, FILES)


def _run(root: Path, version: str, date: str = "2027-01-02") -> int:
    return prepare.main([version, date], root=root, regenerate=Regenerated())


def _read(root: Path, name: str) -> str:
    return (root / name).read_bytes().decode("utf-8")


def _versions(root: Path) -> dict[str, object]:
    manifest = json.loads(_read(root, "server.json"))
    lockfile = json.loads(_read(root, "editor/package-lock.json"))
    return {
        "pyproject.toml": re.findall(r'^version = "(.*)"$', _read(root, "pyproject.toml"), re.M),
        "uv.lock": re.findall(r'^version = "(.*)"$', _read(root, "uv.lock"), re.M),
        "server.json": [manifest["version"], manifest["packages"][0]["version"]],
        "editor/package.json": json.loads(_read(root, "editor/package.json"))["version"],
        "editor/package-lock.json": [
            lockfile["version"],
            lockfile["packages"][""]["version"],
            lockfile["packages"]["node_modules/other"]["version"],
        ],
    }


def test_a_release_sets_the_version_everywhere(project: Path):
    assert _run(project, "0.18.0") == 0
    assert _versions(project) == {
        "pyproject.toml": ["0.18.0", "9"],
        "uv.lock": ["0.17.0", "0.18.0"],
        "server.json": ["0.18.0", "0.18.0"],
        "editor/package.json": "0.18.0",
        "editor/package-lock.json": ["0.18.0", "0.18.0", "0.17.0"],
    }
    how_to = _read(project, "docs/howto/build_in_ci.md")
    assert '"scenet==0.18.0"' in how_to
    assert "*Last checked with Scenet 0.18.0. The documentation" in how_to


def test_a_release_gathers_the_changelog(project: Path):
    assert _run(project, "0.18.0") == 0
    assert "## [0.18.0] - 2027-01-02\n\n### Added\n\n- **A novelty.**\n" in _read(
        project, "CHANGELOG.md"
    )
    assert not (project / "changelog.d" / "a.added.md").exists()
    assert (
        "[Unreleased]: https://github.com/creatoan/scenet/compare/v0.18.0...HEAD\n"
        "[0.18.0]: https://github.com/creatoan/scenet/compare/v0.17.0...v0.18.0\n"
    ) in _read(project, "CHANGELOG.md")


def test_a_minor_release_takes_the_not_yet_released_marks_off(project: Path):
    assert _run(project, "0.18.0") == 0
    status = _read(project, "docs/explanation/status.md")
    assert "| New | `novelty` | 0.18 |\n" in status
    assert "Work marked *not yet released* is on `main`." in status
    assert 'novelty = "0.18"' in _read(project, "docs/reference/api/since.toml")


def test_a_patch_release_has_what_was_for_the_next_minor(project: Path):
    """It is made from `main`: what was to come in 0.18 comes in 0.17.1."""
    generators = Regenerated()
    assert prepare.main(["0.17.1", "2027-01-02"], root=project, regenerate=generators) == 0
    assert 'novelty = "0.17"\nold = "0.1"' in _read(project, "docs/reference/api/since.toml")
    assert "| New | `novelty` | 0.17 |" in _read(project, "docs/explanation/status.md")
    assert generators.runs == 1


# ---------------------------------------------------------------- a release candidate


def test_a_release_candidate_is_not_the_latest_release(project: Path):
    assert _run(project, "1.0.0rc1") == 0
    assert _versions(project) == {
        "pyproject.toml": ["1.0.0rc1", "9"],
        "uv.lock": ["0.17.0", "1.0.0rc1"],
        "server.json": ["1.0.0rc1", "1.0.0rc1"],
        # npm and the VS Code packager refuse `1.0.0rc1`: they take semantic versions only.
        "editor/package.json": "1.0.0-rc.1",
        "editor/package-lock.json": ["1.0.0-rc.1", "1.0.0-rc.1", "0.17.0"],
    }
    how_to = "docs/howto/build_in_ci.md"
    assert _read(project, how_to) == FILES[how_to]
    assert "| New | `novelty` | 1.0, not yet released |" in _read(
        project, "docs/explanation/status.md"
    )
    assert "## [1.0.0rc1] - 2027-01-02\n\n### Added\n\n- **A novelty.**" in _read(
        project, "CHANGELOG.md"
    )


def test_what_a_candidate_brings_is_since_its_release(
    project: Path, capsys: pytest.CaptureFixture[str]
):
    """0.18 will never be released: what was to be in it is in 1.0, from the candidate on."""
    generators = Regenerated()
    assert prepare.main(["1.0.0rc1", "2027-01-02"], root=project, regenerate=generators) == 0
    assert 'novelty = "1.0"\nold = "0.1"' in _read(project, "docs/reference/api/since.toml")
    assert '"novelty" = "1.0"' in _read(project, "docs/reference/language/since.toml")
    assert '"new-note" = "1.0"\n"a" = "0.10"' in _read(
        project, "docs/reference/diagnostics.since.toml"
    )
    assert '"build --new" = "1.0"' in _read(project, "docs/reference/cli.since.toml")
    assert "*Since 1.0.*" in _read(project, "docs/reference/cli.md")
    assert generators.runs == 1
    # Prose is a person's to write; the command says where it still says 0.18.
    assert "docs/reference/cli.md:5: New in 0.18." in capsys.readouterr().out


def test_the_final_release_after_a_candidate(project: Path):
    assert _run(project, "1.0.0rc1") == 0
    (project / "changelog.d" / "b.fixed.md").write_bytes(b"- **Found by the candidate.**\n")
    generators = Regenerated()
    assert prepare.main(["1.0.0", "2027-01-09"], root=project, regenerate=generators) == 0

    assert _versions(project)["editor/package.json"] == "1.0.0"
    assert '"scenet==1.0.0"' in _read(project, "docs/howto/build_in_ci.md")
    changelog = _read(project, "CHANGELOG.md")
    assert "rc1" not in changelog
    assert (
        "## [1.0.0] - 2027-01-09\n\n### Added\n\n- **A novelty.**\n\n"
        "### Fixed\n\n- **Found by the candidate.**\n\n## [0.17.0]" in changelog
    )
    assert "| New | `novelty` | 1.0 |" in _read(project, "docs/explanation/status.md")
    assert generators.runs == 1, "nothing to renumber, but the pages may not be written yet"


def test_pages_that_were_not_written_are_written_by_the_next_run(
    project: Path, capsys: pytest.CaptureFixture[str]
):
    """The numbers are in the `since` files by then: the second run changes none of them."""

    def broken(root: Path) -> None:
        raise subprocess.CalledProcessError(1, ["build_api_pages.py"])

    assert prepare.main(["1.0.0rc1", "2027-01-02"], root=project, regenerate=broken) == 1
    said = capsys.readouterr().err
    assert "uv sync --all-groups" in said
    assert "run the same command again" in said

    generators = Regenerated()
    assert prepare.main(["1.0.0rc1", "2027-01-02"], root=project, regenerate=generators) == 0
    assert generators.runs == 1


def test_a_second_run_adds_to_the_section_and_changes_nothing_else(project: Path):
    assert _run(project, "0.18.0") == 0
    before = _tree(project)
    (project / "changelog.d" / "late.fixed.md").write_bytes(b"- **Late.**\n")
    assert _run(project, "0.18.0") == 0
    after = _tree(project)
    assert [name for name in after if after[name] != before.get(name)] == ["CHANGELOG.md"]
    assert b"- **Late.**" in after["CHANGELOG.md"]


def test_the_date_is_today_when_not_given(project: Path):
    assert prepare.main(["0.18.0"], root=project, regenerate=Regenerated()) == 0
    assert re.search(r"^## \[0\.18\.0\] - \d{4}-\d{2}-\d{2}$", _read(project, "CHANGELOG.md"), re.M)


# ---------------------------------------------------------------- the generated files


def _current(root: Path) -> set[str]:
    """The scripts of `root` with a `--check` that says nothing they write is stale."""
    scripts = [
        path
        for path in sorted((root / "scripts").glob("*.py"))
        if '"--check"' in path.read_text(encoding="utf-8")
    ]

    def check(path: Path) -> int:
        return subprocess.run(  # noqa: S603 -- this interpreter, running this project's scripts
            [sys.executable, str(path), "--check"], cwd=root, capture_output=True, check=False
        ).returncode

    with ThreadPoolExecutor() as pool:
        codes = list(pool.map(check, scripts))
    return {path.name for path, code in zip(scripts, codes, strict=True) if code == 0}


@pytest.mark.skipif(
    not (ROOT / ".git").exists(), reason="a copy of the tree without git, as mutmut's is"
)
def test_a_release_leaves_no_generated_file_stale(tmp_path: Path):
    """Whatever shows a release, straight from a `since` file or from a page that does.

    No generator is named: every script with a `--check` that passed before the release must
    pass after it. The release is made on a copy of this checkout, two majors on, with
    everything in every `since` file marked as new, so that each one is renumbered.
    """
    for name in _git("ls-files", "-z").decode("utf-8").split("\0"):
        if name and (ROOT / name).is_file():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, tmp_path / name)
    current = _current(tmp_path)
    assert set(prepare.GENERATORS) <= current

    previous = prepare._previous(_read(tmp_path, "CHANGELOG.md"), prepare.Version.parse("0.0.0"))
    new = f'= "{previous.major}.{previous.minor + 1}"'
    for name in prepare.SINCE:
        text = re.sub(r'= "\d+\.\d+"$', new, _read(tmp_path, name), flags=re.MULTILINE)
        (tmp_path / name).write_bytes(text.encode("utf-8"))
    (tmp_path / "changelog.d" / "a.added.md").write_bytes(b"- **A novelty.**\n")

    # Dated as the newest release is, which a release pull request may date after today.
    dated = re.search(r"(?m)^## \[[^]]+\] - (\S+)$", _read(tmp_path, "CHANGELOG.md"))
    assert dated is not None
    assert prepare.main([f"{previous.major + 2}.0.0", dated[1]], root=tmp_path) == 0

    assert current - _current(tmp_path) == set()


# ---------------------------------------------------------------- refusals


@pytest.mark.parametrize(
    "version",
    ["v0.18.0", "0.18", "1.0.0-rc.1", "1.0.0RC1", "1.0.0rc0", "1.0.0.dev1", "0.16.0", "latest"],
)
def test_a_version_it_cannot_release_writes_nothing(
    project: Path, capsys: pytest.CaptureFixture[str], version: str
):
    before = _tree(project)
    assert _run(project, version) == 1
    assert version in capsys.readouterr().err
    assert _tree(project) == before


@pytest.mark.parametrize("name", [n for n in FILES if not n.startswith("changelog.d/")])
def test_a_file_that_lost_its_place_writes_nothing(
    project: Path, capsys: pytest.CaptureFixture[str], name: str
):
    """Every place is checked before the first is written, so a release is whole or not made."""
    if name.endswith(("since.toml", "status.md", "cli.md")):
        (project / name).unlink()
    else:
        (project / name).write_bytes(b"nothing here\n")
    before = _tree(project)
    assert _run(project, "1.0.0") == 1
    assert name in capsys.readouterr().err
    assert _tree(project) == before


# ---------------------------------------------------------------- the last release made by hand

#: `chore: release 0.17.0`, its date, and its parent.
RELEASE = "f37e61c1eca50420dc63cff143f50ab372004ab5"
RELEASED = ("0.17.0", "2026-12-26")


def _git(*arguments: str) -> bytes:
    return subprocess.run(  # noqa: S603
        ["git", *arguments],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout


def _has_the_release() -> bool:
    found = subprocess.run(  # noqa: S603
        ["git", "cat-file", "-e", f"{RELEASE}^{{commit}}"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    return found.returncode == 0


def _entries(changelog: str) -> Counter[str]:
    """The bullet entries of 0.17.0's section, wherever in it they stand.

    The bullets of the "Upgrading" paragraph are the paragraph's, not entries.
    """
    section = changelog.split("## [0.17.0]", 1)[1].split("\n## [", 1)[0]
    section = re.sub(r"^\*\*Upgrading from .*?(?=^### )", "", section, flags=re.M | re.S)
    blocks = re.split(r"^(?=- |### |\*\*)", section, flags=re.MULTILINE)
    return Counter(block.strip() for block in blocks if block.startswith("- "))


@pytest.mark.skipif(
    not _has_the_release(),
    reason="the history is not fetched (a shallow CI checkout)",
)
def test_it_makes_the_release_that_was_made_by_hand(tmp_path: Path):
    changed = dict(
        line.split("\t", 1)[::-1]
        for line in _git("show", "--name-status", "--format=", RELEASE).decode().splitlines()
    )
    wanted = sorted({*changed, *(name for name in FILES if name.startswith("docs/"))})
    there = _git("ls-tree", "-r", "--name-only", f"{RELEASE}^", "--", *wanted, "changelog.d")
    with tarfile.open(
        fileobj=BytesIO(_git("archive", f"{RELEASE}^", "--", *there.decode().splitlines()))
    ) as archive:
        archive.extractall(tmp_path, filter="data")
    before = _tree(tmp_path)

    assert _run(tmp_path, *RELEASED) == 0

    after = _tree(tmp_path)
    touched = {name for name in {*before, *after} if before.get(name) != after.get(name)}
    assert touched == set(changed)
    for name, status in changed.items():
        if status == "D":
            assert name not in after
        elif name != "CHANGELOG.md":
            assert after[name] == _git("show", f"{RELEASE}:{name}"), name
    # The CHANGELOG: the same entries and the same older releases. A person wrote the
    # "Upgrading" paragraph, and filed under headings what had been written without one.
    made = after["CHANGELOG.md"].decode("utf-8")
    real = _git("show", f"{RELEASE}:CHANGELOG.md").decode("utf-8")
    assert _entries(made) == _entries(real)
    assert made.split("## [0.17.0]")[0] == real.split("## [0.17.0]")[0]
    # The links at the foot are the one thing the hand forgot.
    older, foot = made.split("## [0.16.0]")[1].split("\n[Unreleased]: ")
    assert older == real.split("## [0.16.0]")[1].split("\n[Unreleased]: ")[0]
    site = "https://github.com/creatoan/scenet/compare"
    assert foot.startswith(f"{site}/v0.17.0...HEAD\n[0.17.0]: {site}/v0.16.0...v0.17.0\n")
