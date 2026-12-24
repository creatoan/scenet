"""Compiles in several threads share the parsed faces, and fontTools reads a face lazily.

fontTools puts a table in place before it has read it, fills the reverse glyph map in place,
and drops a glyph's bytes before unpacking them: a second thread that comes by meanwhile
reads something half made, and either raises or, worse, answers wrongly and keeps the answer.
So nothing here is left to chance. Each test holds one thread inside a read and looks at what
another is handed meanwhile. The class rows of the kerning are in `tests/test_kerning.py`.
"""

import contextlib
import threading
from collections.abc import Callable
from typing import Any

import pytest
from fontTools.ttLib import TTFont

from scenet.errors import MalformedAssetError
from scenet.solve import text
from scenet.solve.text import DEFAULT_FONT_PATH, FontMetrics

#: How long a read waits for a second one to join it. Only a test that passes waits this out;
#: a second thread has to be slower than this to start for an unsafe read to go unseen.
MEETING = 0.5


class _Meeting:
    """A read that waits a moment for another to run beside it, and notes whether one did."""

    def __init__(self) -> None:
        self._barrier = threading.Barrier(2, timeout=MEETING)
        self.calls = 0
        self.met = False

    def around(self, read: Callable[..., Any]) -> Callable[..., Any]:
        def slowed(*args: Any) -> Any:
            self.calls += 1
            with contextlib.suppress(threading.BrokenBarrierError):  # nothing else being read
                self._barrier.wait()
                self.met = True
            return read(*args)

        return slowed


def _together(*work: Callable[[], object]) -> list[object]:
    """Run each in a thread of its own, and return what each returned or raised."""
    results: list[object] = [None] * len(work)

    def run(index: int) -> None:
        try:
            results[index] = work[index]()
        except Exception as exc:
            results[index] = exc

    threads = [threading.Thread(target=run, args=(index,)) for index in range(len(work))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_the_glyph_order_is_never_seen_half_read(monkeypatch: pytest.MonkeyPatch):
    """A half filled glyph map says the face lacks a letter it has, and `has` keeps that."""
    face = FontMetrics(DEFAULT_FONT_PATH)
    reached, finish = threading.Event(), threading.Event()
    build = TTFont._buildReverseGlyphOrderDict  # fontTools fills it in place

    def held(font: TTFont) -> object:
        font._reverseGlyphOrderDict = {}
        reached.set()
        finish.wait(5)
        return build(font)

    monkeypatch.setattr(TTFont, "_buildReverseGlyphOrderDict", held)

    def ask() -> None:
        face.has("A")
        reached.set()  # nothing was left to read

    first = threading.Thread(target=ask)
    first.start()
    reached.wait(5)
    try:
        assert face.has("B")
    finally:
        finish.set()
        first.join()


def test_two_threads_never_read_the_kerning_at_once(monkeypatch: pytest.MonkeyPatch):
    expected = FontMetrics(DEFAULT_FONT_PATH).kerning("A", "V")
    meeting = _Meeting()
    monkeypatch.setattr(text, "_gpos_kerning", meeting.around(text._gpos_kerning))
    face = FontMetrics(DEFAULT_FONT_PATH)
    results = _together(lambda: face.kerning("A", "V"), lambda: face.kerning("T", "o"))
    assert not meeting.met
    assert meeting.calls == 1, "the second thread uses what the first read"
    assert results[0] == expected


def test_two_threads_never_draw_two_glyphs_at_once(monkeypatch: pytest.MonkeyPatch):
    """Drawing unpacks a glyph, and a composite one the glyphs it is made of."""
    meeting = _Meeting()
    monkeypatch.setattr(text, "_svg_path", meeting.around(text._svg_path))
    monkeypatch.setattr(text, "_pdf_path", meeting.around(text._pdf_path))
    face = FontMetrics(DEFAULT_FONT_PATH)
    results = _together(lambda: face.outline("é"), lambda: face.glyph_pdf_path("e"))
    assert not meeting.met
    assert all(isinstance(path, str) and path for path in results)


def test_a_thread_waiting_for_a_glyph_that_failed_does_not_draw_it(monkeypatch: pytest.MonkeyPatch):
    """fontTools hands a second reader whatever it got of a damaged glyph, as if it were whole."""

    def damaged(*_args: object) -> str:
        raise ValueError("fontTools failed somewhere")

    meeting = _Meeting()
    monkeypatch.setattr(text, "_svg_path", meeting.around(damaged))
    face = FontMetrics(DEFAULT_FONT_PATH)
    results = _together(lambda: face.outline("A"), lambda: face.outline("A"))
    assert [type(result) for result in results] == [MalformedAssetError] * 2
    assert meeting.calls == 1
