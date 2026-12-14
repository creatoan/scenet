"""`scenet check` and `scenet build` agree about which documents are valid (#383, item 1).

#22 and #25 were documents `check` passed and `build` crashed on, and #117 one `check
--deep` and `build` disagreed about: every tier correct on its own, and the seam between
them untested. `tests/test_diagnostics.py` holds the seam over a fixed corpus; this holds
it over every document :func:`tests.strategies.mutants` draws -- valid, or broken in up to
three places by mutations that know nothing about the language -- and every mistake of
the catalogue.

Two promises, one per pass:

- **`check --deep` agrees with `build` exactly.** No error from the deep check exactly when
  the build succeeds, and when the build fails, the rule it fails under is one the deep
  check reported as an error.
- **The cheap `check` never calls a document clean that `build` refuses for a reason it
  could have seen.** An error from it means the build fails, and a clean check means the
  build succeeds -- unless it fails under one of :data:`ONLY_THE_SOLVER_SEES`, which only
  running the solver finds, and which is what `--deep` is for.
"""

from pathlib import Path

import pytest
from hypothesis import currently_in_test_context, event, given
from hypothesis import strategies as st

import scenet
from scenet.diagnostics import Diagnostic, diagnose
from scenet.errors import ScenetError
from tests.strategies import (
    LIBRARY,
    MISTAKES,
    Drawn,
    DrawnScript,
    Mutant,
    mistakes,
    mutants,
    panels,
    scenes,
    scripts,
)

#: The rules only the solver finds, which the cheap check is documented not to run:
#: `docs/reference/cli.md`, `check --deep`.
ONLY_THE_SOLVER_SEES = frozenset({"layout", "balloon-placement", "sfx-placement"})

#: Where every generated document says it came from: a name, so findings and failures
#: are located alike, and no folder of files, since a mutant names none.
PANEL = Path("agreement.panel.yaml")
SCENE = Path("agreement.scene.yaml")
SCRIPT = Path("agreement.script")


def _event(value: str) -> None:
    """`hypothesis.event`, or nothing in a plain test, where Hypothesis refuses one."""
    if currently_in_test_context():
        event(value)


def _errors(found: list[Diagnostic]) -> set[str]:
    return {item.rule for item in found if item.level == "error"}


def _build(text: str, path: Path, base: dict[str, bytes] | None = None) -> ScenetError | None:
    """The failure `scenet build` would report, or `None` when it succeeds.

    Anything but a :class:`ScenetError` escapes: a traceback is no agreement with anything.
    """
    try:
        scenet.compile(text, path=path, library=LIBRARY, base=base)
    except ScenetError as exc:
        return exc
    return None


def _assert_agree(
    text: str, path: Path, *, syntax: str, base: dict[str, bytes] | None = None
) -> None:
    cheap = _errors(diagnose(text, syntax=syntax, source=path, library=LIBRARY, base=base))
    deep = _errors(
        diagnose(text, syntax=syntax, source=path, library=LIBRARY, base=base, deep=True)
    )
    failure = _build(text, path, base)
    _event(f"build: {failure.rule if failure is not None else 'succeeds'}")

    # The deep check, exactly.
    if failure is None:
        assert not deep, f"check --deep found {sorted(deep)}, but build succeeds"
    else:
        assert failure.rule in deep, (
            f"build fails under {failure.rule!r} ({failure}), but check --deep "
            f"reports {sorted(deep) or 'nothing'}"
        )

    # The cheap check, short of the solver.
    if cheap:
        assert failure is not None, f"check found {sorted(cheap)}, but build succeeds"
    elif failure is not None:
        assert failure.rule in ONLY_THE_SOLVER_SEES, (
            f"check calls it clean, but build fails under {failure.rule!r}: {failure}"
        )


@given(mutants())
def test_check_and_build_agree_about_a_panel(mutant: Mutant):
    for mutation in mutant.mutations:
        event(mutation)
    _assert_agree(mutant.text, PANEL, syntax="yaml")


@given(mutants(scenes()))
def test_check_and_build_agree_about_a_scene(mutant: Mutant):
    for mutation in mutant.mutations:
        event(mutation)
    _assert_agree(mutant.text, SCENE, syntax="yaml")


def test_a_broken_panels_does_not_hide_a_broken_page():
    """#369, fixed by #597, which this property found: with `panels: null`, `check` reported
    `invalid-field` at `panels` alone, and `build` failed `missing-field` at `pages.0.tiers`."""
    _assert_agree("panels: null\npages: [{}]\n", SCENE, syntax="yaml")


@given(panels())
def test_check_and_build_agree_about_a_panel_over_a_picture(drawn: Drawn):
    """A panel that names files: the mutants name none, and a file is read twice."""
    _assert_agree(drawn.text, PANEL, syntax="yaml", base=drawn.base)


@pytest.mark.parametrize("kind", sorted(MISTAKES))
@given(data=st.data())
def test_check_and_build_agree_about_every_mistake(kind: str, data: st.DataObject):
    """Every mistake of the catalogue is one `check` finds, so `build` must refuse it too."""
    mistake = data.draw(mistakes(kind))
    path = SCRIPT if mistake.text.startswith("---") else PANEL
    _assert_agree(
        mistake.text,
        path,
        syntax="script" if path is SCRIPT else "yaml",
        base=mistake.files or None,
    )


@given(scripts(), st.data())
def test_check_and_build_agree_about_a_script(drawn: DrawnScript, data: st.DataObject):
    """A script, as written or with one line taken out: a cue left without its speech,
    a heading lost so two panels run together, a fence of the front matter gone."""
    lines = drawn.text.splitlines(keepends=True)
    if data.draw(st.booleans(), label="cut a line"):
        del lines[data.draw(st.integers(0, len(lines) - 1), label="line cut")]
    _assert_agree("".join(lines), SCRIPT, syntax="script")
