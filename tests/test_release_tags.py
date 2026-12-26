"""Which tags the "since" files are mined from, and what is in none of them yet.

The four miners (`build_api_pages.py`, `build_language_pages.py`, `build_diagnostics.py` and
`mine_cli_since.py`) say which release each thing came in, from the release tags. A release
candidate has a tag too, `v1.0.0rc1`, and is not a release: what first appears in it is since
1.0, and no page moves when it is tagged.

The tags here are made up: no test makes one.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
MINERS = ("build_api_pages", "build_language_pages", "build_diagnostics", "mine_cli_since")

LISTED = ["v0.10.0", "v0.2.0", "v0.17.0", "v1.0.0rc1", "v0.9.1", "v1.0.0rc2", "nightly"]
FINAL = ["v0.2.0", "v0.9.1", "v0.10.0", "v0.17.0"]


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


release_tags = _load("release_tags")


def test_only_final_releases_are_mined_oldest_first():
    assert release_tags.final(LISTED) == FINAL


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("0.17.0", "0.18"),  # between releases, the next minor one
        ("0.18.0", "0.18"),  # prepared, not tagged yet: the one being prepared
        ("1.0.0rc1", "1.0"),  # a candidate, and everything merged after it
        ("1.0.0", "1.0"),
        ("0.17.1", "0.18"),
    ],
)
def test_what_no_tag_has_ships_in_the_release_being_made(version: str, expected: str):
    assert release_tags.upcoming(FINAL, version) == expected


def test_after_the_tag_it_is_the_next_minor_again():
    assert release_tags.upcoming([*FINAL, "v1.0.0"], "1.0.0") == "1.1"


def test_the_version_is_the_checkouts(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.0.0rc1"\n', encoding="utf-8")
    assert release_tags.project_version(tmp_path) == "1.0.0rc1"


@pytest.mark.parametrize("name", MINERS)
def test_no_miner_reads_a_candidates_tag(name: str, monkeypatch: pytest.MonkeyPatch):
    miner = _load(name)

    def git(*_arguments: str) -> object:
        listed = "\n".join(LISTED)
        if name == "build_diagnostics":  # its `_git` hands back the finished process
            return subprocess.CompletedProcess([], 0, stdout=listed)
        return listed

    monkeypatch.setattr(miner, "_git", git)
    assert miner._tags() == FINAL


def test_a_miner_runs_on_its_own():
    """As `uv run python scripts/mine_cli_since.py` does: it finds what it shares."""
    subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPTS / "mine_cli_since.py"), "--help"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
