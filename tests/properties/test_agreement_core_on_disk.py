"""A Core read back from disk renders the same bytes as the Core compiled (#383, item 7).

Panel Core and Page Core are formats: `scenet build --emit core` writes one, and anything
may render it later -- another process, another machine, another release. The round trip
tests already hold `from_json(to_json(core)) == core`. That is not this: equality is
blind to whatever the renderer reads that equality does not compare -- `-0.0` against
`0.0`, a field kept out of the comparison, a cached value, the type of a number. What
reaches the reader is the SVG, so the SVG is what is compared.
"""

from collections.abc import Mapping

from hypothesis import event, given

import scenet
from scenet import PageCore, PanelCore, render, render_page
from scenet.errors import ScenetError
from tests.cores import book_of
from tests.strategies import LIBRARY, Drawn, DrawnScene, panels, scenes


def _read_back(core: PanelCore) -> PanelCore:
    return PanelCore.from_json(core.to_json())


@given(panels())
def test_a_panel_core_read_back_renders_the_same_bytes(drawn: Drawn):
    try:
        core = scenet.compile_panel(drawn.text, library=LIBRARY, base=drawn.base).core
    except ScenetError as exc:
        event(f"no Core: {exc.rule}")
        return  # no room for something: no Core to write
    restored = _read_back(core)
    resources = drawn.files_by_digest
    assert render(restored, resources=resources, embed_images=True) == render(
        core, resources=resources, embed_images=True
    )
    assert render(restored, live_text=True) == render(core, live_text=True)


@given(scenes())
def test_a_page_core_read_back_renders_the_same_bytes(drawn: DrawnScene):
    try:
        book = scenet.compile(drawn.text, library=LIBRARY)
    except ScenetError as exc:
        event(f"no book: {exc.rule}")
        return
    event(f"pages: {len(book.pages)}")
    cores: Mapping[str, PanelCore] = {name: result.core for name, result in book.panels.items()}
    restored = {name: _read_back(core) for name, core in cores.items()}
    for page in book.pages:
        again = PageCore.from_json(page.to_json())
        assert render_page(
            book_of((again,), restored), 0, resources=book.resources, embed_images=True
        ) == render_page(book_of((page,), cores), 0, resources=book.resources, embed_images=True)
