"""`scripts/changelog_entries.py`: one file per pull request, gathered at release.

Each pull request writes its changelog entry in `changelog.d/`, so that two open pull requests
never edit the same lines of CHANGELOG.md. These tests hold what the gathering may do to the
release notes: the text is copied verbatim, nothing already written is lost, and a file it cannot
place is refused by name rather than left out.
"""

import importlib.util
import itertools
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.test_contributor_docs import KINDS

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "changelog_entries.py"

HEAD = "# Changelog\n\nIntro.\n\n"
OLDER = "## [0.1.0] - 2026-01-01\n\nThe first release.\n"
EMPTY = f"{HEAD}## [Unreleased]\n\n{OLDER}"


@pytest.fixture(scope="module")
def ce() -> ModuleType:
    spec = importlib.util.spec_from_file_location("changelog_entries", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["changelog_entries"] = module
    spec.loader.exec_module(module)
    return module


def project(tmp_path: Path, changelog: str = EMPTY, **files: str) -> Path:
    """A CHANGELOG.md and a changelog.d; `a_fixed="..."` writes `changelog.d/a.fixed.md`."""
    (tmp_path / "changelog.d").mkdir()
    (tmp_path / "changelog.d" / "README.md").write_bytes(b"# How\n")
    (tmp_path / "CHANGELOG.md").write_bytes(changelog.encode("utf-8"))
    for name, text in files.items():
        stem, kind = name.split("_", 1)
        path = tmp_path / "changelog.d" / f"{stem}.{kind.replace('_', '-')}.md"
        path.write_bytes(text.encode("utf-8"))
    return tmp_path


def notes(ce: ModuleType, version: str, date: str) -> str:
    """The head of a released file: the pointer under Unreleased, then the new heading."""
    return f"{HEAD}## [Unreleased]\n\n{ce.POINTER}\n\n## [{version}] - {date}\n\n"


def released(ce: ModuleType, root: Path, version: str = "0.2.0", date: str = "2026-02-02") -> str:
    assert ce.main(["release", version, date], root=root) == 0
    return (root / "CHANGELOG.md").read_bytes().decode("utf-8")


def pending(root: Path) -> list[str]:
    return sorted(p.name for p in (root / "changelog.d").iterdir())


@pytest.mark.parametrize(
    "case",
    [
        ("Big.fixed.md", "- A.\n", "name"),
        ("under_score.fixed.md", "- A.\n", "name"),
        ("plain.md", "- A.\n", "name"),
        ("a.fixd.md", "- A.\n", "name"),
        ("a.fixed.txt", "- A.\n", "name"),
        ("a.fixed.md", "", "empty"),
        ("a.fixed.md", "\n", "empty"),
        ("a.fixed.md", "- A.", "newline"),
        ("a.fixed.md", "- A.\n\n", "newline"),
        ("a.fixed.md", "\n- A.\n", "blank"),
        ("a.fixed.md", "### Fixed\n\n- A.\n", "heading"),
        ("a.fixed.md", "- A.\n  ## B\n", "heading"),
        ("a.upgrading.md", "## Upgrading\n", "heading"),
        ("a.fixed.md", "- A.\n- B.\n", "one entry"),
        ("a.fixed.md", "- A.\nmore\n", "one entry"),
        ("a.fixed.md", "A.\n", "one entry"),
        ("a.fixed.md", "- A.\r\n", "carriage"),
    ],
)
def test_a_file_that_cannot_be_placed_is_refused_by_name(
    ce: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    case: tuple[str, str, str],
):
    name, text, why = case
    root = project(tmp_path)
    (root / "changelog.d" / name).write_bytes(text.encode("utf-8"))
    assert ce.main(["check"], root=root) == 1
    message = capsys.readouterr().err
    assert name in message
    assert why in message


def test_an_entry_may_wrap_and_hold_a_blank_line(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- **A**: one\n  two\n\n  three\n")
    assert ce.main(["check"], root=root) == 0


def test_upgrading_is_prose(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_upgrading="**Upgrading from 0.1.0**: rename it.\nThen compile.\n")
    assert ce.main(["check"], root=root) == 0


def test_a_missing_folder_has_nothing_pending(ce: ModuleType, tmp_path: Path):
    (tmp_path / "CHANGELOG.md").write_bytes(EMPTY.encode())
    assert ce.main(["check", "--released"], root=tmp_path) == 0


def test_entries_come_in_the_order_of_their_kinds_then_of_their_names(
    ce: ModuleType, tmp_path: Path
):
    root = project(
        tmp_path,
        z_added="- Z added.\n",
        b_added="- B added.\n",
        a_known_limitations="- Limit.\n",
        a_security="- Secure.\n",
        a_fixed="- Fixed.\n",
        a_removed="- Removed.\n",
        a_deprecated="- Deprecated.\n",
        a_changed="- Changed.\n",
        a_breaking="- Broke.\n",
        a_upgrading="Upgrade like this.\n",
    )
    text = released(ce, root)
    assert text == (
        f"{notes(ce, '0.2.0', '2026-02-02')}Upgrade like this.\n\n"
        "### Added\n\n- B added.\n- Z added.\n\n"
        "### Changed (breaking)\n\n- Broke.\n\n"
        "### Changed\n\n- Changed.\n\n"
        "### Deprecated\n\n- Deprecated.\n\n"
        "### Removed\n\n- Removed.\n\n"
        "### Fixed\n\n- Fixed.\n\n"
        "### Security\n\n- Secure.\n\n"
        "### Known limitations\n\n- Limit.\n\n"
        f"{OLDER}"
    )


def test_the_kinds_are_those_the_changelog_is_held_to(ce: ModuleType):
    titles = list(ce.KINDS.values())
    assert titles == [kind for kind in KINDS if kind in titles]
    assert set(KINDS) - set(titles) == {"Upgrading"}, "upgrading opens the section instead"


def test_the_same_files_give_the_same_bytes(ce: ModuleType, tmp_path: Path):
    files = {"b_fixed": "- B — é.\n", "a_fixed": "- A.\n"}
    results: list[str] = []
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
        results.append(released(ce, project(tmp_path / name, **files)))
        files = dict(reversed(files.items()))
    assert results[0] == results[1]
    assert "- A.\n- B — é.\n" in results[0]
    assert b"\r" not in (tmp_path / "one" / "CHANGELOG.md").read_bytes()


WRITTEN = (
    f"{HEAD}## [Unreleased]\n\n"
    "- A line with no section.\n\n"
    "### Fixed\n\n- An old fix.\n  Its second line.\n\n"
    "### Upgrading\n\nAs written.\n\n"
    f"{OLDER}"
)


def test_what_unreleased_already_holds_is_kept_and_merged_by_section(
    ce: ModuleType, tmp_path: Path
):
    root = project(tmp_path, WRITTEN, a_fixed="- A new fix.\n", a_added="- New.\n")
    assert released(ce, root) == (
        f"{notes(ce, '0.2.0', '2026-02-02')}"
        "- A line with no section.\n\n"
        "### Added\n\n- New.\n\n"
        "### Fixed\n\n- An old fix.\n  Its second line.\n- A new fix.\n\n"
        "### Upgrading\n\nAs written.\n\n"
        f"{OLDER}"
    )


def test_a_section_the_script_does_not_know_stops_the_release(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    text = EMPTY.replace("## [Unreleased]\n\n", "## [Unreleased]\n\n### Fixes\n\n- Lost?\n\n")
    root = project(tmp_path, text, a_fixed="- A.\n")
    assert ce.main(["release", "0.2.0", "2026-02-02"], root=root) == 1
    assert "Fixes" in capsys.readouterr().err
    assert (root / "CHANGELOG.md").read_bytes().decode() == text
    assert "a.fixed.md" in pending(root)


def test_release_empties_the_folder_but_for_its_readme(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- A.\n", b_added="- B.\n")
    released(ce, root)
    assert pending(root) == ["README.md"]


def test_a_bad_file_stops_the_release_before_anything_is_written(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- A.\n", b_fixd="- B.\n")
    assert ce.main(["release", "0.2.0", "2026-02-02"], root=root) == 1
    assert (root / "CHANGELOG.md").read_bytes().decode() == EMPTY
    assert pending(root) == ["README.md", "a.fixed.md", "b.fixd.md"]


@pytest.mark.parametrize(("version", "date"), [("v0.2.0", "2026-02-02"), ("0.2.0", "today")])
def test_release_wants_a_version_and_a_date_as_the_headings_write_them(
    ce: ModuleType, tmp_path: Path, version: str, date: str
):
    root = project(tmp_path, a_fixed="- A.\n")
    assert ce.main(["release", version, date], root=root) == 1
    assert "a.fixed.md" in pending(root)


def test_a_second_release_of_the_same_version_folds_into_its_section(
    ce: ModuleType, tmp_path: Path
):
    """A pull request merged while the release pull request was open: gathered in another one."""
    root = project(tmp_path, a_fixed="- A.\n")
    released(ce, root)
    (root / "changelog.d" / "late.added.md").write_bytes(b"- Late.\n")
    (root / "changelog.d" / "late.fixed.md").write_bytes(b"- Late fix.\n")
    assert released(ce, root, date="2026-02-03") == (
        f"{notes(ce, '0.2.0', '2026-02-03')}"
        "### Added\n\n- Late.\n\n### Fixed\n\n- A.\n- Late fix.\n\n"
        f"{OLDER}"
    )


def test_a_version_released_before_the_newest_is_refused(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- A.\n")
    released(ce, root)
    (root / "changelog.d" / "late.fixed.md").write_bytes(b"- Late.\n")
    assert ce.main(["release", "0.1.0", "2026-02-03"], root=root) == 1
    assert "late.fixed.md" in pending(root)


def test_the_pointer_under_unreleased_is_not_an_entry(ce: ModuleType, tmp_path: Path):
    """A release leaves it there, for a reader of the file on GitHub; the next one moves no copy."""
    root = project(tmp_path, a_fixed="- A.\n")
    released(ce, root)
    (root / "changelog.d" / "b.added.md").write_bytes(b"- B.\n")
    text = released(ce, root, version="0.3.0", date="2026-03-03")
    assert text.count(ce.POINTER) == 1
    assert text.startswith(
        f"{notes(ce, '0.3.0', '2026-03-03')}### Added\n\n- B.\n\n## [0.2.0] - 2026-02-02\n\n"
    )
    (root / "changelog.d" / "c.fixed.md").write_bytes(b"- C.\n")
    assert ce.POINTER not in ce.shown(text, root / "changelog.d")


def test_show_prints_the_unreleased_section(
    ce: ModuleType, tmp_path: Path, capsysbinary: pytest.CaptureFixture[bytes]
):
    root = project(tmp_path, a_fixed="- A — é.\n")
    assert ce.main(["show"], root=root) == 0
    assert capsysbinary.readouterr().out == "### Fixed\n\n- A — é.\n".encode()
    assert "a.fixed.md" in pending(root)


def test_check_released_names_every_pending_entry(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path, a_fixed="- A.\n", b_added="- B.\n")
    assert ce.main(["check", "--released"], root=root) == 1
    message = capsys.readouterr().err
    assert "a.fixed.md" in message
    assert "b.added.md" in message


def test_what_the_site_shows_has_the_pending_entries(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- A.\n")
    assert ce.shown(EMPTY, root / "changelog.d") == (
        f"{HEAD}## [Unreleased]\n\n### Fixed\n\n- A.\n\n{OLDER}"
    )


def test_what_the_site_shows_is_the_file_when_nothing_is_pending(ce: ModuleType, tmp_path: Path):
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    root = project(tmp_path)
    assert ce.shown(text, root / "changelog.d") == text
    assert ce.shown("start-line: 1 cut the title\n", root / "changelog.d").startswith("start")


def test_every_committed_entry_can_be_gathered(ce: ModuleType):
    assert ce.main(["check"], root=ROOT) == 0
    ce.shown((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), ROOT / "changelog.d")


def test_the_folder_explains_itself_with_an_example_of_each_kind(ce: ModuleType):
    readme = (ROOT / "changelog.d" / "README.md").read_text(encoding="utf-8")
    examples = set(re.findall(r"`[a-z0-9-]+\.([a-z-]+)\.md`", readme))
    assert examples == {*ce.KINDS, "upgrading"}


#: The project's own conf.py, minus what needs the network or the package's API.
_CONF = """\
import runpy

globals().update(
    {{k: v for k, v in runpy.run_path({conf!r}).items() if not k.startswith("__")}}
)
extensions = ["myst_parser"]
intersphinx_mapping = {{}}
templates_path = [{templates!r}]
html_static_path = [{static!r}]
"""


def test_the_documentation_build_gathers_them(tmp_path: Path):
    """A real build of a page that includes the CHANGELOG, as What's new does: the pending
    entry is in the HTML only if docs/conf.py connected its `include-read` handler."""
    root = project(tmp_path, a_fixed="- A pending entry.\n")
    source = root / "docs"
    source.mkdir()
    conf = _CONF.format(
        conf=str(ROOT / "docs" / "conf.py"),
        templates=str(ROOT / "docs" / "_templates"),
        static=str(ROOT / "docs" / "_static"),
    )
    (source / "conf.py").write_text(conf, encoding="utf-8")
    (source / "index.md").write_text(
        "# New\n\n```{include} ../CHANGELOG.md\n:start-line: 1\n```\n", encoding="utf-8"
    )
    output = tmp_path / "html"
    result = subprocess.run(  # noqa: S603 -- this interpreter, with literal arguments
        [*(sys.executable, "-m", "sphinx", "-q"), "-d", tmp_path / "doctrees", source, output],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "A pending entry." in (output / "index.html").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "written",
    ["- Written the old way.\n", "### Fixed\n\n- Old way.\n", "A note.\n"],
)
def test_check_released_refuses_text_left_under_unreleased(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], written: str
):
    """A pull request merged between the release and the tag, its line written the old way."""
    text = f"{HEAD}## [Unreleased]\n\n{ce.POINTER}\n\n{written}\n{OLDER}"
    root = project(tmp_path, text)
    assert ce.main(["check", "--released"], root=root) == 1
    assert "Unreleased" in capsys.readouterr().err
    assert ce.main(["check"], root=root) == 0


def test_check_released_passes_what_a_release_leaves(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- A.\n")
    released(ce, root)
    assert ce.main(["check", "--released"], root=root) == 0


def test_check_released_names_a_single_pending_entry(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path, a_fixed="- A.\n")
    assert ce.main(["check", "--released"], root=root) == 1
    assert "a.fixed.md" in capsys.readouterr().err


def git(root: Path, *args: str) -> None:
    found = shutil.which("git")
    assert found is not None
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(  # noqa: S603 -- git, found on PATH, with literal arguments
        [found, *identity, "-c", "tag.gpgSign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def test_a_version_that_is_tagged_is_never_written_again(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path, a_fixed="- A.\n")
    text = released(ce, root)
    git(root, "init", "-q")
    git(root, "commit", "-q", "--allow-empty", "-m", "x")
    git(root, "tag", "v0.2.0")
    (root / "changelog.d" / "late.fixed.md").write_bytes(b"- Late.\n")
    assert ce.main(["release", "0.2.0", "2026-02-03"], root=root) == 1
    assert "v0.2.0" in capsys.readouterr().err
    assert (root / "CHANGELOG.md").read_bytes().decode() == text
    assert "late.fixed.md" in pending(root)
    assert released(ce, root, version="0.3.0") != text


@pytest.mark.parametrize("version", ["0.0.9", "0.1.0"])
def test_a_version_below_the_newest_section_is_refused(
    ce: ModuleType, tmp_path: Path, version: str
):
    text = EMPTY.replace(OLDER, f"## [0.1.5] - 2026-01-02\n\nNewer.\n\n{OLDER}")
    root = project(tmp_path, text, a_fixed="- A.\n")
    assert ce.main(["release", version, "2026-02-02"], root=root) == 1
    assert "a.fixed.md" in pending(root)


def test_versions_are_compared_as_numbers(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, EMPTY.replace("[0.1.0]", "[0.9.0]"), a_fixed="- A.\n")
    assert "## [0.10.0]" in released(ce, root, version="0.10.0")


def test_adding_to_a_section_that_exists_is_said(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path, a_fixed="- A.\n")
    released(ce, root)
    assert "adds to" not in capsys.readouterr().out
    (root / "changelog.d" / "late.fixed.md").write_bytes(b"- Late.\n")
    released(ce, root)
    assert "adds to the section of 0.2.0" in capsys.readouterr().out


def test_a_second_release_keeps_a_line_written_under_unreleased(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- A.\n")
    text = released(ce, root)
    line = f"{ce.POINTER}\n\n### Fixed\n\n- Written by hand.\n"
    (root / "CHANGELOG.md").write_bytes(text.replace(f"{ce.POINTER}\n", line).encode())
    again = released(ce, root)
    assert again.count("- Written by hand.") == 1
    assert again.index("## [0.2.0]") < again.index("- A.\n- Written by hand.")


def test_a_file_that_is_not_utf8_is_refused_by_name(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path)
    (root / "changelog.d" / "a.fixed.md").write_bytes(b"- \xff.\n")
    assert ce.main(["check"], root=root) == 1
    assert "a.fixed.md: not UTF-8" in capsys.readouterr().err


def test_a_dot_file_is_skipped_unless_it_is_markdown(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path)
    (root / "changelog.d" / ".DS_Store").write_bytes(b"\x00")
    assert ce.main(["check"], root=root) == 0
    (root / "changelog.d" / ".hidden.fixed.md").write_bytes(b"- A.\n")
    assert ce.main(["check"], root=root) == 1
    assert ".hidden.fixed.md" in capsys.readouterr().err


def test_a_folder_named_like_an_entry_is_refused_by_name(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path)
    (root / "changelog.d" / "a.fixed.md").mkdir()
    assert ce.main(["check"], root=root) == 1
    assert "a.fixed.md: not a file" in capsys.readouterr().err


def test_a_broken_link_is_refused_by_name(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root = project(tmp_path)
    try:
        (root / "changelog.d" / "a.fixed.md").symlink_to(root / "nothing")
    except OSError:  # Windows, without the right to make links
        pytest.skip("cannot make a symbolic link here")
    assert ce.main(["check"], root=root) == 1
    assert "a.fixed.md: not a file" in capsys.readouterr().err


# ---------------------------------------------------------------- release candidates


def test_a_candidate_has_a_section_of_its_own(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_added="- A.\n")
    text = released(ce, root, "0.2.0rc1")
    assert text == f"{notes(ce, '0.2.0rc1', '2026-02-02')}### Added\n\n- A.\n\n{OLDER}"


def test_the_final_release_holds_what_its_candidates_did(ce: ModuleType, tmp_path: Path):
    """Its notes say everything since the release before, for someone who tried no candidate."""
    root = project(tmp_path, a_added="- One.\n", a_upgrading="Upgrade like this.\n")
    released(ce, root, "0.2.0rc1")
    (root / "changelog.d" / "b.added.md").write_bytes(b"- Two.\n")
    second = released(ce, root, "0.2.0rc2")
    assert "## [0.2.0rc2] - 2026-02-02\n\n### Added\n\n- Two.\n\n## [0.2.0rc1]" in second
    (root / "changelog.d" / "c.fixed.md").write_bytes(b"- Three.\n")
    text = released(ce, root, "0.2.0", "2026-03-03")
    assert text == (
        f"{notes(ce, '0.2.0', '2026-03-03')}Upgrade like this.\n\n"
        "### Added\n\n- One.\n- Two.\n\n### Fixed\n\n- Three.\n\n"
        f"{OLDER}"
    )


def test_a_candidates_section_is_not_another_releases(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_added="- One.\n")
    released(ce, root, "0.2.0rc1")
    (root / "changelog.d" / "b.added.md").write_bytes(b"- Two.\n")
    text = released(ce, root, "0.3.0")
    assert "## [0.3.0] - 2026-02-02\n\n### Added\n\n- Two.\n\n## [0.2.0rc1]" in text


@pytest.mark.parametrize(
    ("newest", "version"),
    [("0.2.0", "0.2.0rc2"), ("0.2.0rc2", "0.2.0rc1"), ("0.2.0rc1", "0.1.5")],
)
def test_nothing_is_released_below_the_newest(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], newest: str, version: str
):
    root = project(tmp_path, a_added="- One.\n")
    released(ce, root, newest)
    assert ce.main(["release", version, "2026-02-02"], root=root) == 1
    assert "below" in capsys.readouterr().err


@pytest.mark.parametrize("version", ["0.2.0rc0", "0.2.0-rc.1", "0.2.0RC1", "0.2.0.dev1"])
def test_only_a_release_or_a_candidate_is_a_version(ce: ModuleType, tmp_path: Path, version: str):
    root = project(tmp_path, a_added="- One.\n")
    assert ce.main(["release", version, "2026-02-02"], root=root) == 1


# ---------------------------------------------------------------- the links at the foot

SITE = "https://github.com/creatoan/scenet"
FOOT = f"\n[Unreleased]: {SITE}/compare/v0.1.0...HEAD\n[0.1.0]: {SITE}/releases/tag/v0.1.0\n"


def _links(text: str) -> list[str]:
    """The link definitions of a CHANGELOG, in order, without the repository's address."""
    return [
        line.replace(f"{SITE}/", "") for line in text.splitlines() if re.match(r"\[.*\]: ", line)
    ]


def test_a_release_writes_its_link_at_the_foot(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, EMPTY + FOOT, a_fixed="- A.\n")
    text = released(ce, root)
    assert text == (
        f"{notes(ce, '0.2.0', '2026-02-02')}### Fixed\n\n- A.\n\n{OLDER}\n"
        f"[Unreleased]: {SITE}/compare/v0.2.0...HEAD\n"
        f"[0.2.0]: {SITE}/compare/v0.1.0...v0.2.0\n"
        f"[0.1.0]: {SITE}/releases/tag/v0.1.0\n"
    )


def test_a_second_run_writes_no_second_link(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, EMPTY + FOOT, a_fixed="- A.\n")
    first = released(ce, root)
    (root / "changelog.d" / "b.fixed.md").write_bytes(b"- B.\n")
    assert _links(released(ce, root)) == _links(first)


def test_candidates_have_links_until_the_final_release_takes_them_in(
    ce: ModuleType, tmp_path: Path
):
    root = project(tmp_path, EMPTY + FOOT, a_fixed="- A.\n")
    released(ce, root, "0.2.0rc1")
    (root / "changelog.d" / "b.fixed.md").write_bytes(b"- B.\n")
    assert _links(released(ce, root, "0.2.0rc2")) == [
        "[Unreleased]: compare/v0.2.0rc2...HEAD",
        "[0.2.0rc2]: compare/v0.2.0rc1...v0.2.0rc2",
        "[0.2.0rc1]: compare/v0.1.0...v0.2.0rc1",
        "[0.1.0]: releases/tag/v0.1.0",
    ]
    assert _links(released(ce, root, "0.2.0")) == [
        "[Unreleased]: compare/v0.2.0...HEAD",
        "[0.2.0]: compare/v0.1.0...v0.2.0",
        "[0.1.0]: releases/tag/v0.1.0",
    ]


def test_this_repository_links_every_release():
    """Each heading's version links the changes since the one below it, and Unreleased those
    since the newest: the version of the last tag, once a release pull request is tagged."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    versions = re.findall(r"^## \[(\d[^\]]*)\]", text, re.MULTILINE)
    expected = [f"[Unreleased]: compare/v{versions[0]}...HEAD"]
    expected += [
        f"[{newer}]: compare/v{older}...v{newer}" for newer, older in itertools.pairwise(versions)
    ]
    expected += [f"[{versions[-1]}]: releases/tag/v{versions[-1]}"]
    assert _links(text) == expected


# ---------------------------------------------------------------- dates


@pytest.mark.parametrize("date", ["2026-13-45", "2026-02-30", "20260202", "2025-12-31"])
def test_a_date_the_calendar_lacks_or_before_the_last_release_is_refused(
    ce: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], date: str
):
    root = project(tmp_path, a_fixed="- A.\n")
    assert ce.main(["release", "0.2.0", date], root=root) == 1
    assert date in capsys.readouterr().err
    assert (root / "CHANGELOG.md").read_bytes().decode("utf-8") == EMPTY
    assert pending(root) == ["README.md", "a.fixed.md"]


def test_a_second_run_is_not_dated_before_the_first(ce: ModuleType, tmp_path: Path):
    root = project(tmp_path, a_fixed="- A.\n")
    released(ce, root, "0.2.0", "2026-02-02")
    assert ce.main(["release", "0.2.0", "2026-02-01"], root=root) == 1
    assert ce.main(["release", "0.2.0", "2026-02-02"], root=root) == 0
