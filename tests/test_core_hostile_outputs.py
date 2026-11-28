"""Every string a hand-edited Core holds is only ever a value, in every output drawn from it.

A `.core.json` is read back and drawn, and since #433 several of its strings are open: a mass's
`kind`, a place, a pose. The reader refuses what an output cannot hold -- a control character,
a digest that is not one -- and every emitter writes what it was given as text, never as markup
or PDF syntax. This sweep puts one hostile string in each string of a set of compiled panels, a
field at a time, and draws every output from each document the reader accepts: every SVG must
parse and hold no element or event handler the string tried to open, every JSON export must
parse, and no PDF may hold the string as written.
"""

import copy
import io
import json
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest
from pypdf import PdfReader

from scenet.core import PageCore, PanelCore
from scenet.emit.debug_svg import render_debug
from scenet.emit.export import render_conditioning
from scenet.emit.page import render_page
from scenet.emit.pdf import render_pdf
from scenet.emit.preview import render_boxes_preview, render_pose_preview
from scenet.emit.svg import render
from scenet.errors import CoreSyntaxError
from scenet.pipeline import Book, compile_book_file
from scenet.solve.text import FontMetrics

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "examples" / "gallery"

#: Closes a text node and an attribute in either quote, opens a script and an event handler,
#: and closes a PDF string, a name and a dictionary, then shows text: whatever an output is
#: made of, written raw it breaks out of it.
HOSTILE = "\"'></text><script>alert(1)</script><g onload=\"alert(2)\">&amp;(x)Tj/Im>>%"

#: The documents swept: between them they hold every kind of string a Core has -- masses
#: and their kinds, the air, a supplied picture and its figures, a declared font, captions,
#: emphasis, a sound effect, an off-panel speaker, a description, and a page.
DOCUMENTS = (
    "01-two-characters.panel.yaml",
    "16-captions.panel.yaml",
    "21-atmosphere.scene.yaml",
    "28-emphasis.panel.yaml",
    "30-sound-effects.panel.yaml",
    "32-off-panel.scene.yaml",
    "35-figures.scene.yaml",
    "39-warm-caption.panel.yaml",
    "42-your-own-font.scene.yaml",
    "45-a-description.panel.yaml",
    "24-page.scene.yaml",
)

#: The objects whose keys are names a Core writes out, as well as their values.
NAMED = ("anchors", "joints", "features")


@cache
def _book(name: str) -> Book:
    return compile_book_file(GALLERY / name)


def _strings(node: object, path: tuple[str | int, ...] = ()) -> Iterator[tuple[str | int, ...]]:
    """Every string in a JSON value, by its path; a key of a named object as `(..., key, None)`."""
    if isinstance(node, str):
        yield path
    elif isinstance(node, list):
        for index, item in enumerate(node):
            yield from _strings(item, (*path, index))
    elif isinstance(node, dict):
        for key, value in node.items():
            if path and path[-1] in NAMED:
                yield (*path, f"key:{key}")
            yield from _strings(value, (*path, key))


def _shape(path: tuple[str | int, ...]) -> str:
    """A path with its list indices and its keys of named objects taken out, for deduplication."""
    return ".".join(
        "*" if isinstance(part, int) else "key" if str(part).startswith("key:") else str(part)
        for part in path
    )


def _with(payload: dict[str, Any], path: tuple[str | int, ...]) -> dict[str, Any]:
    """The payload with the string at `path` -- or that key -- made hostile.

    A line with emphasis is replaced with its runs, so the runs still spell it.
    """
    payload = copy.deepcopy(payload)
    node: Any = payload
    for part in path[:-1]:
        node = node[part]
    last = path[-1]
    if isinstance(last, str) and last.startswith("key:"):
        key = last.removeprefix("key:")
        node[HOSTILE] = node.pop(key)
        return payload
    node[last] = HOSTILE
    if len(path) >= 2 and path[-2] == "lines" and isinstance(last, int) and node is not None:
        owner: Any = payload
        for part in path[:-2]:
            owner = owner[part]
        runs = owner.get("runs") or []
        if runs:
            runs[last] = [{"text": HOSTILE, "face": runs[last][0]["face"]}]
    return payload


class Case:
    """One hostile edit of one document, with what drawing it needs."""

    def __init__(self, document: str, panel: str, path: tuple[str | int, ...]) -> None:
        self.document = document
        self.panel = panel
        self.path = path

    @property
    def name(self) -> str:
        return f"{self.document.split('.')[0]}:{self.panel}:{'.'.join(map(str, self.path))}"


def _cases() -> list[Case]:
    """Each kind of string once, in the first document and panel that has it."""
    seen: set[str] = set()
    cases: list[Case] = []
    for document in DOCUMENTS:
        book = _book(document)
        for panel, result in book.panels.items():
            for path in _strings(json.loads(result.core.to_json())):
                shape = f"panel:{_shape(path)}"
                if shape not in seen:
                    seen.add(shape)
                    cases.append(Case(document, panel, path))
        for index, page in enumerate(book.pages):
            for path in _strings(json.loads(page.to_json())):
                shape = f"page:{_shape(path)}"
                if shape not in seen:
                    seen.add(shape)
                    cases.append(Case(document, f"page-{index}", path))
    return cases


CASES = _cases()


def _xml(text: str, what: str) -> None:
    """The text is one well-formed XML document, opening nothing the hostile string wrote."""
    try:
        root = ElementTree.fromstring(text)  # noqa: S314 -- our own output, read to check it
    except ElementTree.ParseError as exc:
        pytest.fail(f"{what} is not well-formed XML: {exc}")
    for element in root.iter():
        assert not element.tag.endswith("script"), f"{what} holds a <script>"
        handlers = [name for name in element.attrib if name.lower().startswith("on")]
        assert not handlers, f"{what} holds an event handler: {handlers}"


def _pdf(data: bytes, what: str) -> None:
    assert HOSTILE.encode() not in data, f"{what} holds the hostile string as written"
    assert b"Tj/Im" not in data, f"{what} holds PDF syntax a string wrote"
    assert PdfReader(io.BytesIO(data)).pages, what


def _fonts(book: Book) -> dict[str, FontMetrics]:
    return dict(book.fonts)


def _panel_outputs(core: PanelCore, book: Book) -> None:
    fonts = _fonts(book)
    for live in (False, True):
        _xml(render(core, fonts=fonts, live_text=live, embed=book.images), f"svg live={live}")
    _xml(render_debug(core), "debug svg")
    for suffix, text in render_conditioning(core).files():
        if suffix.endswith(".svg"):
            _xml(text, suffix)
        else:
            json.loads(text)
    _xml(render_pose_preview(core), "pose preview")
    _xml(render_boxes_preview(core), "boxes preview")
    for live in (False, True):
        pdf = render_pdf((), {"panel": core}, fonts=fonts, images=book.images, live_text=live)
        _pdf(pdf, f"pdf live={live}")


def _page_outputs(page: PageCore, book: Book) -> None:
    panels = {name: result.core for name, result in book.panels.items()}
    for frame in page.frames:
        if frame.panel not in panels:
            # The hostile string is now this frame's panel's name.
            original = next(name for name in panels if name not in {f.panel for f in page.frames})
            panels[frame.panel] = panels.pop(original)
    for debug in (False, True):
        _xml(render_page(page, panels, fonts=_fonts(book), debug=debug), f"page debug={debug}")
    pdf = render_pdf((page,), panels, fonts=_fonts(book), images=book.images)
    _pdf(pdf, "page pdf")


def test_the_sweep_reaches_every_kind_of_string():
    shapes = {_shape(case.path) for case in CASES}
    for expected in (
        "backdrop.masses.*.kind",
        "backdrop.place",
        "backdrop.image.href",
        "backdrop.image.sha256",
        "actors.*.pose",
        "actors.*.anchors.key",
        "balloons.*.lines.*",
        "balloons.*.runs.*.*.text",
        "captions.*.lines.*",
        "sfx.*.text",
        "sfx.*.glyphs.*.char",
        "fonts.regular.sha256",
        "figures.*.figure",
        "description",
        "frames.*.panel",
        "camera.shot",
    ):
        assert expected in shapes, expected


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_hostile_string_is_refused_or_drawn_as_a_value(case: Case):
    book = _book(case.document)
    if case.panel.startswith("page-"):
        page = book.pages[int(case.panel.removeprefix("page-"))]
        text = json.dumps(_with(json.loads(page.to_json()), case.path))
        try:
            read = PageCore.from_json(text)
        except CoreSyntaxError:
            return
        _page_outputs(read, book)
        return
    payload = _with(json.loads(book.panels[case.panel].core.to_json()), case.path)
    try:
        core = PanelCore.from_json(json.dumps(payload))
    except CoreSyntaxError:
        return
    _panel_outputs(core, book)
