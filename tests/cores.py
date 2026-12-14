"""Helpers for tests that read a Panel Core's actors, or draw Cores made by hand."""

from collections.abc import Iterable, Mapping

from scenet.core import BookCore, BookPanel, CoreActor, CoreMannequin, PageCore, PanelCore


def drawn(actor: CoreActor) -> CoreMannequin:
    """The mannequin an actor is drawn as, which every compiled puppet is."""
    drawing = actor.mannequin
    assert drawing is not None, f"{actor.id} is not drawn as a mannequin"
    return drawing


def book_of(pages: Iterable[PageCore], panels: Mapping[str, PanelCore]) -> BookCore:
    """A Book Core of these pages and these panels, by name: what a renderer takes.

    For a test that draws Cores it has changed -- greyed, edited, left out -- where a
    compiled book's own `Book.core` would draw them as they were compiled.
    """
    return BookCore(
        panels=tuple(BookPanel(id=name, core=core) for name, core in panels.items()),
        pages=tuple(pages),
    )
