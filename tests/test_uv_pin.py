"""One uv release, locally and in CI (#400).

A local uv once rewrote the `revision` line of `uv.lock` and broke a release (#342): two uv
versions disagreed about the lockfile. `[tool.uv] required-version` makes a local uv of another
release refuse to run, and every `astral-sh/setup-uv` step installs that same release, so the
two cannot drift. The pin has one source, `pyproject.toml`; this test fails when a workflow
disagrees, or when a `setup-uv` step has no pin at all.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
REQUIRED = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["uv"][
    "required-version"
]
STEP = re.compile(r"uses: astral-sh/setup-uv@\S+.*\n(?P<rest>(?:[ ]+(?:with:|[\w-]+:.*|#.*)\n)*)")


def pinned() -> str:
    match = re.fullmatch(r"==(\d+\.\d+\.\d+)", REQUIRED)
    assert match, f"required-version must be an exact pin ==X.Y.Z, not {REQUIRED!r}"
    return match.group(1)


def test_the_pin_is_exact():
    pinned()


def test_there_are_setup_uv_steps_to_check():
    assert any("astral-sh/setup-uv@" in w.read_text(encoding="utf-8") for w in WORKFLOWS)


def test_every_setup_uv_step_installs_the_pinned_release():
    want = pinned()
    wrong: list[str] = []
    for workflow in WORKFLOWS:
        text = workflow.read_text(encoding="utf-8")
        for step in STEP.finditer(text):
            found = re.search(r'^\s+version: "?([^"\s]+)"?\s*$', step["rest"], re.MULTILINE)
            if not found or found.group(1) != want:
                line = text[: step.start()].count("\n") + 1
                wrong.append(f"{workflow.name}:{line} -> {found.group(1) if found else 'unpinned'}")
    assert not wrong, f"setup-uv must install uv {want}: {wrong}"
