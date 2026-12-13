"""`scenet check` reports the faults `scenet build` stops on, even past a bad `panels`.

While `panels:` was not a mapping, `check` returned at once and never looked at the page
layout, so it said one thing and `build`, which validates the layout first, said another.
"""

from typing import Any

import pytest

from scenet import parse_scene_document
from scenet.diagnostics import diagnose_source
from scenet.errors import PanelSyntaxError

BAD_PANELS: dict[str, str] = {
    "null": "panels: null\n",
    "list": "panels: [a]\n",
    "panel-not-a-mapping": "panels: {a: 3}\n",
}


def _build_fault(text: str) -> tuple[str, tuple[str | int, ...]]:
    with pytest.raises(PanelSyntaxError) as raised:
        parse_scene_document(text)
    return raised.value.rule, tuple(raised.value.loc or ())


@pytest.mark.parametrize("panels", BAD_PANELS.values(), ids=BAD_PANELS.keys())
@pytest.mark.parametrize("deep", [False, True])
def test_a_bad_panels_does_not_hide_a_bad_page_layout(panels: str, deep: bool) -> None:
    text = panels + "pages: [{}]\n"
    rule, loc = _build_fault(text)
    found: list[Any] = diagnose_source(text, deep=deep)
    assert (rule, loc) in {(item.rule, tuple(item.path)) for item in found}
    # and the fault in `panels` is still reported
    assert any(item.path[:1] == ("panels",) for item in found)


def test_a_good_panels_still_agrees() -> None:
    text = "panels: {a: {}}\npages: [{}]\n"
    rule, loc = _build_fault(text)
    found = diagnose_source(text)
    assert (rule, loc) in {(item.rule, tuple(item.path)) for item in found}
