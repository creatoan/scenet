"""Compiles in several threads share the parsed faces, and fontTools reads a face lazily.

fontTools puts a table in place before it has read it, fills the reverse glyph map in place,
and drops a glyph's bytes before unpacking them: a second thread that comes by meanwhile
reads something half made, and either raises or, worse, answers wrongly and keeps the answer.
So nothing here is left to chance. Each test holds one thread inside a read and looks at what
another is handed meanwhile. One lock a face holds its reads apart, since they all go through
one `TTFont`, and never holds up another face, whose glyph may take any time at all.
"""

import contextlib
import copy
import pickle
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from fontTools.ttLib import TTFont

from scenet.errors import MalformedAssetError
from scenet.lettering import Font
from scenet.solve import text
from scenet.solve.text import DEFAULT_FONT_PATH, ITALIC_FONT_PATH, FontMetrics, _ClassPairs

#: How long a read waits for a second one to join it. Only a test that passes waits this out;
#: a second thread has to be slower than this to start for an unsafe read to go unseen.
MEETING = 0.5

#: Far longer than any read here takes: a thread still running then will not end.
STUCK = 10.0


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

    threads = [_started(run, index) for index in range(len(work))]
    for thread in threads:
        _ended(thread)
    return results


def _started(target: Callable[..., object], *args: object) -> threading.Thread:
    """A thread that is running, and that cannot keep the test run alive if it never ends."""
    thread = threading.Thread(target=target, args=args, daemon=True)
    thread.start()
    return thread


def _ended(thread: threading.Thread) -> None:
    thread.join(STUCK)
    assert not thread.is_alive(), "a thread never ended: two locks held in turn, or one kept"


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

    first = _started(ask)
    reached.wait(5)
    try:
        assert face.has("B")
    finally:
        finish.set()
        _ended(first)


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


def _rows(around: Callable[..., Any]) -> _ClassPairs:
    """Class pairs of two first glyphs, one row each, whose reading is wrapped."""

    def row(value: int) -> object:
        cells = [SimpleNamespace(Value1=SimpleNamespace(XAdvance=value))]

        class Row:
            @property
            def Class2Record(self) -> list[SimpleNamespace]:  # noqa: N802 -- fontTools' name
                return around(lambda: cells)()

        return Row()

    return _ClassPairs(
        coverage=frozenset({"A", "B"}), first={"A": 1}, second={}, records=(row(-10), row(-80))
    )


def test_two_threads_never_read_two_kerning_rows_at_once():
    """fontTools reads the rows of a lazy array through one cursor."""
    meeting = _Meeting()
    face = FontMetrics(DEFAULT_FONT_PATH)
    face._kerning = [(_rows(meeting.around),)]
    results = _together(lambda: face._pair("A", "A"), lambda: face._pair("B", "A"))
    assert not meeting.met
    assert results == [-80, -10]


def test_two_threads_cannot_pass_the_cap_on_pairs_together(monkeypatch: pytest.MonkeyPatch):
    """Both would find room for the last pair, unless the room is looked at under the lock."""
    meeting = _Meeting()
    monkeypatch.setattr(text, "MAX_KERNED_PAIRS", 1)

    class Counted(dict[tuple[str, str], int]):
        __len__ = meeting.around(dict.__len__)

    face = FontMetrics(DEFAULT_FONT_PATH)
    face._kerned = Counted()
    _together(lambda: face.kerning("A", "V"), lambda: face.kerning("T", "o"))
    assert not meeting.met
    assert list(face._kerned.values()) != []
    assert dict.__len__(face._kerned) == 1


@pytest.mark.parametrize("kerning", ["lookups", "row"])
def test_a_face_is_never_read_for_its_kerning_and_a_glyph_at_once(
    kerning: str, monkeypatch: pytest.MonkeyPatch
):
    """Both go through the face's one `TTFont`: a lock each would let them run together."""
    meeting = _Meeting()
    face = FontMetrics(DEFAULT_FONT_PATH)
    if kerning == "lookups":
        monkeypatch.setattr(text, "_gpos_kerning", meeting.around(text._gpos_kerning))
    else:
        face._kerning = [(_rows(meeting.around),)]
    monkeypatch.setattr(text, "_svg_path", meeting.around(text._svg_path))
    results = _together(lambda: face.kerning("A", "V"), lambda: face.outline("B"))
    assert not meeting.met
    assert meeting.calls == 2
    assert not any(isinstance(result, Exception) for result in results)


def test_a_face_being_read_does_not_hold_up_another(monkeypatch: pytest.MonkeyPatch):
    """A declared font's glyph can take any time at all: forty levels of nested composites."""
    slow, other = FontMetrics(DEFAULT_FONT_PATH), FontMetrics(ITALIC_FONT_PATH)
    inside, release = threading.Event(), threading.Event()
    draw = text._svg_path

    def held(glyph_set: Any, name: str) -> str:
        if threading.current_thread() is first:
            inside.set()
            release.wait(STUCK)
        return draw(glyph_set, name)

    monkeypatch.setattr(text, "_svg_path", held)
    first = threading.Thread(target=slow.outline, args=("A",), daemon=True)
    first.start()
    try:
        assert inside.wait(STUCK)
        second = _started(lambda: (other.kerning("A", "V"), other.outline("A")))
        second.join(MEETING * 4)
        assert not second.is_alive(), "one face's read holds up another's"
    finally:
        release.set()
        _ended(first)


def _pickled[T](value: T) -> T:
    """The value as another process would receive it."""
    return pickle.loads(pickle.dumps(value))  # noqa: S301 -- this process's own object


def _used() -> FontMetrics:
    face = FontMetrics(DEFAULT_FONT_PATH)
    face.measure("AV To", 20)
    face.outline("A")
    return face


@pytest.mark.parametrize(
    "copied",
    [
        lambda: copy.deepcopy(FontMetrics(DEFAULT_FONT_PATH)),
        lambda: copy.deepcopy(_used()),
        lambda: _pickled(FontMetrics(DEFAULT_FONT_PATH)),
    ],
    ids=["deepcopy", "deepcopy-used", "pickle"],
)
def test_a_copied_face_reads_with_a_lock_of_its_own(copied: Callable[[], FontMetrics]):
    """A lock can be neither pickled nor copied: a copy, which has its own `TTFont`, makes one."""
    face = copied()
    assert face.measure("Wavy, To.", 20) == FontMetrics(DEFAULT_FONT_PATH).measure("Wavy, To.", 20)
    assert face.outline("B")


@pytest.mark.parametrize("how", [copy.deepcopy, _pickled])
def test_a_font_still_goes_to_another_process(how: Callable[[Font], Font]):
    font = Font.from_bytes(DEFAULT_FONT_PATH.read_bytes())
    assert how(font) == font


def test_a_shallow_copy_shares_the_lock_as_it_shares_the_font():
    """Two locks over one `TTFont` would let the two copies read it together."""
    face = FontMetrics(DEFAULT_FONT_PATH)
    assert copy.copy(face)._reading is face._reading
