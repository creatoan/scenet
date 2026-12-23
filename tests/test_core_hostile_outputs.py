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
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import pytest
from pydantic import ValidationError
from pypdf import PdfReader

import scenet
from scenet.core import PageCore, PanelCore
from scenet.emit.debug_svg import render_debug
from scenet.emit.export import render_conditioning
from scenet.emit.page import render_page
from scenet.emit.pdf import render_pdf
from scenet.emit.preview import render_boxes_preview, render_pose_preview
from scenet.emit.svg import render
from scenet.errors import CoreSyntaxError
from scenet.ir import HOLDABLE_PATTERN, IDENTIFIERS
from scenet.pipeline import Book
from scenet.schema import core_schema, page_core_schema
from tests.cores import book_of

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "examples" / "gallery"

#: Closes a text node and an attribute in either quote, opens a script and an event handler,
#: and closes a PDF string, a name and a dictionary, then shows text: whatever an output is
#: made of, written raw it breaks out of it.
HOSTILE = '"\'></text><script>alert(1)</script><g onload="alert(2)">&amp;(x)Tj/Im>>%'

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
    "23-emanata.scene.yaml",
    "24-page.scene.yaml",
    "26-insets.scene.yaml",
)


@cache
def _book(name: str) -> Book:
    return scenet.compile(GALLERY / name)


#: Where a string is in a document, by field: a list's members are `*`, an object's keys `key`.
Shape = tuple[str, ...]


def _string_fields(schema: dict[str, Any]) -> dict[Shape, bool]:
    """Every place the schema -- the models' own -- takes a string, and whether it is free text.

    Free text is any string an SVG can hold, and nothing more is asked of it.

    Walked from the models rather than read off documents, so a field no document in the
    corpus happens to set is still swept. `extras` and `extensions` are left out: never drawn.
    """
    definitions = schema["$defs"]
    found: dict[Shape, bool] = {}

    def walk(node: dict[str, Any], shape: Shape, depth: int) -> None:
        if depth > 30:
            return
        if "$ref" in node:
            name = node["$ref"].rsplit("/", maxsplit=1)[-1]
            if name != "JsonValue":
                walk(definitions[name], shape, depth + 1)
            return
        for branch in (*node.get("anyOf", ()), *node.get("oneOf", ()), *node.get("allOf", ())):
            walk(branch, shape, depth + 1)
        kinds = node.get("type")
        if kinds == "string" or (isinstance(kinds, list) and "string" in kinds):
            free = node.get("pattern") == HOLDABLE_PATTERN and "maxLength" not in node
            found.setdefault(shape, free)
        for name, member in node.get("properties", {}).items():
            if name not in {"extras", "extensions"}:
                walk(member, (*shape, name), depth + 1)
        if isinstance(node.get("items"), dict):
            walk(node["items"], (*shape, "*"), depth + 1)
        for member in node.get("prefixItems", ()):
            walk(member, (*shape, "*"), depth + 1)
        for pattern, member in node.get("patternProperties", {}).items():
            found.setdefault((*shape, "key"), pattern == HOLDABLE_PATTERN)
            walk(member, (*shape, "*"), depth + 1)
        if isinstance(node.get("additionalProperties"), dict):
            walk(node["additionalProperties"], (*shape, "*"), depth + 1)

    walk(schema, (), 0)
    return found


PANEL_FIELDS = _string_fields(core_schema())
PAGE_FIELDS = _string_fields(page_core_schema())


def _plant(payload: dict[str, Any], shape: Shape) -> dict[str, Any] | None:
    """The payload with a hostile string at the first place of that shape, or None if it has none.

    A field left out at its default is written in, and so is a list of strings; a key is
    renamed. A line is replaced together with its runs, so the runs still spell it.
    """
    payload = copy.deepcopy(payload)
    node: Any = payload
    for index, part in enumerate(shape[:-1]):
        if part == "*":
            if not node or not isinstance(node, list | dict):
                return None
            node = node[0] if isinstance(node, list) else next(iter(node.values()))
        elif isinstance(node, dict) and (part in node or shape[index + 1 :] == ("*",)):
            node = node.setdefault(part, [])
        else:
            return None
    if not _set(node, shape[-1]):
        return None
    if "lines" in shape or "runs" in shape:
        _spell(payload, shape[: shape.index("lines" if "lines" in shape else "runs")])
    return payload


def _set(node: object, last: str) -> bool:
    """Put the hostile string at `last` of `node`: a member, a list's first, or its first key."""
    if last == "key" and isinstance(node, dict) and node:
        node[HOSTILE] = node.pop(next(iter(node)))
        return True
    if last == "*" and isinstance(node, list):
        node[:1] = [HOSTILE]
        return True
    if last not in {"key", "*"} and isinstance(node, dict):
        node[last] = HOSTILE
        return True
    return False


def _spell(payload: dict[str, Any], owner: Shape) -> None:
    """Make the first line of the balloon or caption at `owner` the hostile string, runs too.

    The line's setting is given a letter position for each of its new characters, 10 units
    apart, so the reader still accepts the Core and the hostile lettering is drawn.
    """
    node: Any = payload
    for part in owner:
        node = node[0] if part == "*" else node[part]
    node["lines"][0] = HOSTILE
    if node.get("runs"):
        node["runs"][0] = [{"text": HOSTILE, "face": node["runs"][0][0]["face"]}]
    if node.get("setting"):
        node["setting"][0]["offsets"] = [[10.0 * step for step in range(len(HOSTILE))]]
        node["setting"][0]["width"] = 10.0 * len(HOSTILE)


#: A drawing no compile writes yet (#462): the same field is one of each shape's, so each shape
#: is swept as the first of its own panel's.
PARTS: dict[str, dict[str, Any]] = {
    "disc": {"shape": "disc", "centre": [300, 200], "radius": 60},
    "capsule": {"shape": "capsule", "start": [300, 260], "end": [300, 500], "width": 40},
    "polygon": {"shape": "polygon", "points": [[250, 120], [350, 120], [300, 180]]},
}


def _drawn_from_parts(payload: dict[str, Any], shape: str) -> dict[str, Any]:
    """The panel with its first actor drawn from one part, in place of a mannequin."""
    payload = copy.deepcopy(payload)
    payload["actors"][0]["drawing"] = {"kind": "parts", "items": [PARTS[shape]]}
    return payload


class Case:
    """One hostile edit of one document, with what drawing it needs."""

    def __init__(
        self, document: str, panel: str, shape: Shape, payload: dict[str, Any], free: bool
    ) -> None:
        self.document = document
        self.panel = panel
        self.shape = shape
        self.payload = payload
        #: Whether the field takes any text an SVG can hold, so the hostile string must be read
        #: and drawn, not refused: a sweep that only saw refusals would prove nothing.
        self.free = free

    @property
    def name(self) -> str:
        return f"{self.document.split('.')[0]}:{self.panel}:{'.'.join(self.shape)}"


def _cases() -> list[Case]:
    """Each string field once, in the first document and panel it can be planted in."""
    cases: list[Case] = []
    for fields, kind in ((PANEL_FIELDS, "panel"), (PAGE_FIELDS, "page")):
        for shape, free in sorted(fields.items()):
            for document in DOCUMENTS:
                book = _book(document)
                documents = (
                    [
                        (name, json.loads(result.core.to_json()))
                        for name, result in book.panels.items()
                    ]
                    if kind == "panel"
                    else [
                        (f"page-{i}", json.loads(page.to_json()))
                        for i, page in enumerate(book.pages)
                    ]
                )
                planted = next(
                    (
                        (name, edited)
                        for name, payload in documents
                        if (edited := _plant(payload, shape)) is not None
                    ),
                    None,
                )
                if planted is not None:
                    cases.append(Case(document, planted[0], shape, planted[1], free))
                    break
    return cases


def _cases_of_parts() -> list[Case]:
    """Each string field of a part, once for each shape, in the first document."""
    document = DOCUMENTS[0]
    ((name, result),) = _book(document).panels.items()
    whole = json.loads(result.core.to_json())
    return [
        Case(document, f"{name}-{part}", shape, planted, free)
        for part in PARTS
        for shape, free in sorted(PANEL_FIELDS.items())
        if shape[:4] == ("actors", "*", "drawing", "items")
        if (planted := _plant(_drawn_from_parts(whole, part), shape)) is not None
    ]


CASES = _cases() + _cases_of_parts()


def _xml(text: str, what: str) -> None:
    """The text is one well-formed XML document, opening nothing the hostile string wrote."""
    try:
        root = ElementTree.fromstring(text)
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


def _panel_outputs(core: PanelCore, book: Book) -> None:
    for live in (False, True):
        _xml(
            render(core, live_text=live, resources=book.resources, embed_images=True),
            f"svg live={live}",
        )
    _xml(render_debug(core), "debug svg")
    for suffix, text in render_conditioning(core).files():
        if suffix.endswith(".svg"):
            _xml(text, suffix)
        else:
            json.loads(text)
    _xml(render_pose_preview(core), "pose preview")
    _xml(render_boxes_preview(core), "boxes preview")
    for live in (False, True):
        pdf = render_pdf(book_of((), {"panel": core}), resources=book.resources, live_text=live)
        _pdf(pdf, f"pdf live={live}")


def _page_outputs(page: PageCore, book: Book) -> None:
    panels = {name: result.core for name, result in book.panels.items()}
    for frame in page.frames:
        if frame.panel not in panels:
            # The hostile string is now this frame's panel's name.
            original = next(name for name in panels if name not in {f.panel for f in page.frames})
            panels[frame.panel] = panels.pop(original)
    try:
        whole = book_of((page,), panels)
    except ValidationError:
        # A panel's id in a book is an id, or ids joined by `/`: a book cannot hold a panel
        # named by this string, so no renderer is ever handed one.
        assert any(IDENTIFIERS.problem(frame.panel) for frame in page.frames)
        return
    for debug in (False, True):
        _xml(
            render_page(whole, 0, resources=book.resources, debug=debug),
            f"page debug={debug}",
        )
    pdf = render_pdf(whole, resources=book.resources)
    _pdf(pdf, "page pdf")


def test_the_sweep_reaches_every_string_field_the_models_have():
    """Every field, not every field the corpus sets: generated from the schema, and all planted."""
    swept = {("panel", case.shape) for case in CASES if not case.panel.startswith("page-")} | {
        ("page", case.shape) for case in CASES if case.panel.startswith("page-")
    }
    expected = {("panel", shape) for shape in PANEL_FIELDS} | {
        ("page", shape) for shape in PAGE_FIELDS
    }
    assert expected - swept == set()
    for shape in (
        ("actors", "*", "marks", "*"),
        ("actors", "*", "drawing", "emanata", "*", "id"),
        ("actors", "*", "anchors", "key"),
        ("balloons", "*", "lines", "*"),
    ):
        assert shape in PANEL_FIELDS, shape
    assert ("frames", "*", "inset_of") in PAGE_FIELDS


#: Where a balloon's or a caption's lettering is: a line, or a run of one.
LETTERING = (
    ("balloons", "*", "lines", "*"),
    ("captions", "*", "lines", "*"),
    ("balloons", "*", "runs", "*", "*", "text"),
    ("captions", "*", "runs", "*", "*", "text"),
)


@pytest.mark.parametrize(
    "case", [case for case in CASES if case.shape in LETTERING], ids=lambda case: case.name
)
def test_hostile_lettering_is_read_and_drawn_where_the_core_places_it(case: Case):
    """A line of lettering is free text: hand-edited, it is read, and drawn as a value."""
    assert case.free
    book = _book(case.document)
    core = PanelCore.from_json(json.dumps(case.payload))
    lettered = [*core.balloons, *core.captions]
    assert any(item.lines and item.lines[0] == HOSTILE for item in lettered)
    _panel_outputs(core, book)
    live = render(core, live_text=True, resources=book.resources, embed_images=True)
    texts = [
        "".join(element.itertext())
        for element in ElementTree.fromstring(live).iter()
        if element.tag.endswith("}text")
    ]
    assert HOSTILE in texts


def test_every_kind_of_lettering_is_swept():
    assert {case.shape for case in CASES} >= set(LETTERING)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_hostile_string_is_refused_or_drawn_as_a_value(case: Case):
    book = _book(case.document)
    model = PageCore if case.panel.startswith("page-") else PanelCore
    text = json.dumps(case.payload)
    if not case.free:
        try:
            model.from_json(text)
        except CoreSyntaxError:
            return
    # A field that takes any text must read it: a sweep that saw only refusals proves nothing.
    read = model.from_json(text)
    if isinstance(read, PageCore):
        _page_outputs(read, book)
    else:
        _panel_outputs(read, book)
