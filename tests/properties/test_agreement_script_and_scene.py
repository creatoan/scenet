"""A comic script and the YAML scene it stands for compile to the same Core (#383, item 5).

`docs/howto/write_a_comic_script.md` promises that both frontends produce the same IR,
and that nothing downstream knows a second syntax exists. So a script, written back out
as the YAML scene its panels and pages are, must compile to the same Panel Cores and Page
Cores, byte for byte. A compiler step that looked at which syntax a document was written
in, a default the script frontend fills that YAML would leave to the compiler, a page the
script's headings lay out differently from the `pages:` that says the same: each is a
difference here.

The scene is written from the IR the script frontend made, through the IR's own fields,
so no hand-written twin can drift from its script: every gallery script, and every script
:func:`tests.strategies.scripts` draws.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given

import scenet
from scenet.errors import ScenetError
from scenet.frontends.registry import frontend_named, load_document
from scenet.ir import DocumentIR, PanelIR
from scenet.pipeline import Book
from tests.plain_ids import plain
from tests.strategies import LIBRARY, DrawnScript, scripts

GALLERY = Path(__file__).resolve().parents[2] / "examples" / "gallery"
SCRIPTS = sorted(GALLERY.glob("*.script"))


def _written(panel: PanelIR) -> dict[str, Any]:
    """A panel as YAML writes it: its fields less their defaults, each script entry under
    its verb, each relation as the sentence it is written as."""
    written = panel.model_dump(mode="json", exclude_defaults=True, by_alias=True)
    written["script"] = [
        {event.verb: event.model_dump(mode="json", exclude_defaults=True, by_alias=True)}
        for event in panel.script
    ]
    if "staging" in written:
        written["staging"] = [
            f"{relation['subject']} {relation['predicate']} {relation['object']}"
            for relation in written["staging"]
        ]
    return written


def as_scene(document: DocumentIR) -> str:
    """The YAML scene a read script stands for: its panels, its direction, its pages."""
    panels = {name: _written(panel) for name, panel in document.panels.items()}
    # Read once for the whole comic: every panel carries it, and a scene writes it once.
    directions = {panel.pop("direction", None) for panel in panels.values()} - {None}
    scene: dict[str, Any] = {"panels": panels}
    if directions:
        (scene["direction"],) = directions
    if document.layout.pages:
        scene.update(document.layout.model_dump(mode="json", exclude_defaults=True))
    return yaml.safe_dump(scene, sort_keys=False, allow_unicode=True)


def _cores(book: Book) -> tuple[list[tuple[str, str]], list[str]]:
    return (
        [(name, result.core.to_json()) for name, result in book.panels.items()],
        [page.to_json() for page in book.pages],
    )


def _assert_same_core(script: Book, scene: Book) -> None:
    script_panels, script_pages = _cores(script)
    scene_panels, scene_pages = _cores(scene)
    assert [name for name, _ in script_panels] == [name for name, _ in scene_panels]
    for (name, written), (_, read) in zip(script_panels, scene_panels, strict=True):
        assert written == read, f"panel {name}: the script and its scene compile apart"
    assert script_pages == scene_pages


@pytest.mark.parametrize("path", SCRIPTS, ids=[plain(path.stem) for path in SCRIPTS])
def test_every_gallery_script_compiles_as_its_scene(path: Path):
    scene = as_scene(load_document(path))
    _assert_same_core(
        scenet.compile(path),
        # Beside the script, so the files either names are read from the same folder.
        scenet.compile(scene, path=path.with_name(f"{path.stem}.scene.yaml")),
    )


def test_the_gallery_has_scripts():
    """Eleven were there when this was written: none would make the test above vacuous."""
    assert len(SCRIPTS) >= 11


@given(scripts())
def test_every_drawn_script_compiles_as_its_scene(drawn: DrawnScript):
    scene = as_scene(frontend_named("script").parse(drawn.text))
    script = _compiled(drawn.text, syntax="script")
    as_written = _compiled(scene, syntax="yaml")
    if isinstance(script, Book) and isinstance(as_written, Book):
        _assert_same_core(script, as_written)
    else:
        # Room is the solver's to find, and the scene must find none either, under the
        # same rule: what a document cannot fit is no matter of its syntax.
        assert script == as_written


def _compiled(text: str, *, syntax: str) -> Book | str:
    """The book, or the rule it fails under."""
    try:
        return scenet.compile(text, syntax=syntax, library=LIBRARY)
    except ScenetError as exc:
        return exc.rule
