"""`scenet check` reports the faults `scenet build` stops on, whatever else is wrong.

`check` used to return early at several faults in a scene -- `panels:` not a mapping, too
many panels, a panel that is not a mapping, an `over:` that does not resolve, `pages:`
without `panels:` -- and so skipped checks `build` runs before reaching that fault. A
document `check` called fixed could then still stop `build` on a fault never mentioned.
Each case here is one `build` stops on first, and the fault `check` stopped at is still
reported beside it.
"""

import pytest

from scenet import parse_scene_document
from scenet.diagnostics import diagnose_source
from scenet.errors import ScenetError
from scenet.ir import LIMITS

TOO_MANY = (
    "panels: {"
    + ", ".join(f"p{index}: {{}}" for index in range(LIMITS.panels_per_document + 1))
    + "}\n"
)

#: A document, and the (rule, path) of the fault `check` found already.
CASES: dict[str, tuple[str, tuple[str, tuple[str | int, ...]]]] = {
    "panels-null": ("panels: null\npages: [{}]\n", ("invalid-field", ("panels",))),
    "panels-a-list": ("panels: [a]\npages: [{}]\n", ("invalid-field", ("panels", 0))),
    "a-panel-not-a-mapping": (
        "panels: {a: 3}\npages: [{}]\n",
        ("invalid-field", ("panels", "a")),
    ),
    "too-many-panels": (TOO_MANY + "pages: [{}]\n", ("limit", ("panels",))),
    "an-over-unresolved": (
        "panels: {a: {over: nope}}\npages: [{}]\n",
        ("composition", ("panels", "a", "over")),
    ),
    "a-bad-name-beside-an-over": (
        "panels: {'../a': {over: nope}}\n",
        ("composition", ("panels", "../a", "over")),
    ),
    "a-direction-beside-an-over": (
        "panels: {a: {direction: rtl, over: nope}}\n",
        ("composition", ("panels", "a", "over")),
    ),
    "a-description-beside-an-over": (
        "description: x\npanels: {a: {over: nope}}\n",
        ("composition", ("panels", "a", "over")),
    ),
    "a-bad-name-beside-a-panel-not-a-mapping": (
        "panels: {'../a': {}, b: 3}\n",
        ("invalid-field", ("panels", "b")),
    ),
}


def _build_fault(text: str) -> tuple[str, tuple[str | int, ...]]:
    with pytest.raises(ScenetError) as raised:
        parse_scene_document(text)
    return raised.value.rule, tuple(raised.value.loc or ())


def _checked(text: str, *, deep: bool) -> set[tuple[str, tuple[str | int, ...]]]:
    return {(item.rule, tuple(item.path)) for item in diagnose_source(text, deep=deep)}


@pytest.mark.parametrize(("text", "already"), CASES.values(), ids=CASES.keys())
@pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
def test_check_reports_the_fault_build_stops_on(
    text: str, already: tuple[str, tuple[str | int, ...]], deep: bool
) -> None:
    checked = _checked(text, deep=deep)
    assert _build_fault(text) in checked
    assert already in checked


def test_pages_without_panels_do_not_hide_the_panels_own_faults() -> None:
    """`build` refuses the pages first; once they are gone it refuses the panel."""
    text = "panel: {size: [0, 10]}\npages: [{}]\n"
    rule, _ = _build_fault(text)
    checked = _checked(text, deep=False)
    assert (rule, ("pages",)) in checked
    assert ("panel-geometry", ("panel",)) in checked
    assert _build_fault("panel: {size: [0, 10]}\n") in checked


def test_a_good_panels_still_agrees() -> None:
    text = "panels: {a: {}}\npages: [{}]\n"
    assert _build_fault(text) in _checked(text, deep=False)
