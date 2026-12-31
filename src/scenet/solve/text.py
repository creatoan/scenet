"""Text measurement and line breaking.

Nothing downstream can proceed without this. A balloon's size is a function of its
text, wrapped at some measure, in a specific font -- and placement, occlusion and
reading order all depend on that size. So wrapping is decided here, during
compilation, and the result is carried through Panel Core as explicit lines. The
emitter never re-measures and therefore can never disagree with the solver.

Determinism demands the font be fixed. It is a file of this package rather than a
system lookup precisely because "whatever font this machine happens to have" is the
opposite of reproducible, and Panel Core names each face it was measured in by the digest
of that file, so a drawing in any other is refused.
"""

import contextlib
import functools
import hashlib
import io
import itertools
import math
import re
import struct
import threading
import unicodedata
import zlib
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from importlib.resources import files
from pathlib import Path
from typing import Any, NamedTuple, Protocol

from fontTools import cffLib
from fontTools.misc.psCharStrings import T2OutlineExtractor
from fontTools.pens.basePen import BasePen, NullPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont, getTableClass, woff2
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from scenet import limits
from scenet.emphasis import parse
from scenet.errors import MalformedAssetError
from scenet.ir import CaptionEvent, Face, ScriptEvent, SfxEvent
from scenet.paths import read_file
from scenet.solve.choice import cheapest

# Comic balloons are markedly wider than they are tall. Wrapping searches for the
# measure whose block lands nearest this ratio.
#
# 2.0 rather than something squarer: a lower target makes short dialogue break into
# too many lines, which is how "You forgot your umbrella!" ends up as
# "You forgot / your / umbrella!" with a word stranded alone. Letterers do not do
# that.
TARGET_ASPECT = 2.0

# Multiplied by font size to give the baseline-to-baseline distance.
LINE_HEIGHT_FACTOR = 1.25

# Space between the text block and the balloon outline, as a multiple of font size.
PADDING_FACTOR = 0.55

# Added to a block's shape score for each line beyond the first. Small, but enough
# that a marginally better aspect ratio cannot justify breaking a short phrase.
LINE_PENALTY = 0.08

#: How many other shapes `line_breaks` proposes after the best one. Each is a balloon to look
#: for a place for, so it bounds the work a panel with no room can ask for.
OTHER_BREAKS = 8

# Weight on line-length imbalance. Comic lettering balances lines; a short line
# stranded beneath a long one reads as an accident even when the block as a whole is
# well proportioned.
RAGGEDNESS_WEIGHT = 0.3

#: Where the shipped faces are: files of this package, one folder for each family with its
#: licence beside it, as the SIL Open Font License asks. Vendored rather than taken from a
#: font package on PyPI, which could publish other bytes under the same range: the faces
#: are part of what one release of Scenet is, so they ship in its wheel.
SHIPPED_FONTS = Path(str(files("scenet").joinpath("fonts")))

#: The regular face: Comic Neue, by Craig Rozynski and Hrant Papazian, version 2.003, with
#: the letters it lacks added by `scripts/build_lettering_face.py`. Drawn after the way
#: comics are lettered, in mixed case, with an italic and a bold italic of its own.
DEFAULT_FONT_PATH = SHIPPED_FONTS / "comic-neue" / "ComicNeue-Regular.ttf"

#: The italic face of the same family, for the caption kinds letterers set in italic.
#: A real font file rather than a skew transform: a synthetic oblique measures as the
#: roman face and draws as neither, which is exactly the disagreement between
#: measurement and rendering this module exists to prevent.
ITALIC_FONT_PATH = SHIPPED_FONTS / "comic-neue" / "ComicNeue-Italic.ttf"

#: The bold italic face of the same family, for emphasis. Blambot: "There's almost no
#: plain bold in comics dialogue. Typically, bold italic is used when emphasis is placed
#: on a word." A real file for the same reason the italic is one.
BOLD_ITALIC_FONT_PATH = SHIPPED_FONTS / "comic-neue" / "ComicNeue-BoldItalic.ttf"

#: The display face sound effects are lettered in: Bangers, by Vernon Adams, drawn in the
#: manner of mid-century comic cover lettering. Not of the same family, and not meant to
#: be -- a sound effect is letters treated as picture, not as text.
DISPLAY_FONT_PATH = SHIPPED_FONTS / "bangers" / "Bangers-Regular.ttf"

#: The family a document that names no font is lettered in, face by face.
SHIPPED_FACES: dict[Face, Path] = {
    Face.REGULAR: DEFAULT_FONT_PATH,
    Face.ITALIC: ITALIC_FONT_PATH,
    Face.BOLD_ITALIC: BOLD_ITALIC_FONT_PATH,
    Face.DISPLAY: DISPLAY_FONT_PATH,
}

#: The text faces a document that named no font was lettered in up to 0.17: Source Sans Pro,
#: by Paul D. Hunt for Adobe. Nothing is compiled in them now. They ship because a Panel Core
#: names its faces by the digest of their files, and one written then is drawn only in these.
FORMER_FACES: dict[Face, Path] = {
    Face.REGULAR: SHIPPED_FONTS / "source-sans-pro" / "SourceSansPro-Regular.ttf",
    Face.ITALIC: SHIPPED_FONTS / "source-sans-pro" / "SourceSansPro-It.ttf",
    Face.BOLD_ITALIC: SHIPPED_FONTS / "source-sans-pro" / "SourceSansPro-BoldIt.ttf",
}

#: A run of text in one face: what a line of lettering is made of.
Run = tuple[str, Face]

#: The quotation marks a `spoken` caption is lettered with: Scenet's, not the author's.
#: Added before measuring, not by the emitter, so the box drawn for the text fits them.
OPENING_QUOTE = "\u201c"
CLOSING_QUOTE = "\u201d"

#: Unicode's default-ignorable code points (`Default_Ignorable_Code_Point`, Unicode 16), as
#: first and last of each range: joiners, variation selectors, bidirectional controls, tags.
#: A face that lacks one letters it at no width and draws nothing, which is what a reader's
#: software does with it, so it is not a missing letter. Frozen here as literal ranges
#: rather than read from `unicodedata`, whose tables follow the Python version: what is
#: drawn must not. Not every format character is here: U+0600 to U+0605, U+06DD, U+070F
#: and U+08E2 are drawn, and a face must have them.
DEFAULT_IGNORABLE: tuple[tuple[int, int], ...] = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)


#: Unicode's spaces and line breaks (`White_Space`, Unicode 16), as first and last of each
#: range, but for U+1680 OGHAM SPACE MARK, which is drawn as a stroke. A face that lacks
#: one sets it as wide as its own word space and draws nothing, so it is not a missing
#: letter, and leaves no `.notdef` gap. Frozen here for the reason `DEFAULT_IGNORABLE` is:
#: Python's `str.isspace` follows the Python version, and what is drawn must not.
SPACES: tuple[tuple[int, int], ...] = (
    (0x0009, 0x000D),
    (0x0020, 0x0020),
    (0x0085, 0x0085),
    (0x00A0, 0x00A0),
    (0x2000, 0x200A),
    (0x2028, 0x2029),
    (0x202F, 0x202F),
    (0x205F, 0x205F),
    (0x3000, 0x3000),
)


def is_space(character: str) -> bool:
    """Whether a character is a space or a line break: one a face may lack, set as its space.

    Example:
        >>> from scenet.solve.text import is_space
        >>> is_space(" "), is_space("\u3000"), is_space("\u1680"), is_space("a")
        (True, True, False, False)
    """
    point = ord(character)
    return any(first <= point <= last for first, last in SPACES)


def ignorable(character: str) -> bool:
    """Whether a character is one a face may lack without a letter going missing.

    A default-ignorable code point: a zero-width joiner, a variation selector, a soft hyphen.
    One a face has is lettered as the face draws it; one it lacks takes no room and draws
    nothing.

    Example:
        >>> from scenet.solve.text import ignorable
        >>> ignorable("\u200d"), ignorable("\ufe0f"), ignorable("a"), ignorable("\u0600")
        (True, True, False, False)
    """
    point = ord(character)
    return any(first <= point <= last for first, last in DEFAULT_IGNORABLE)


#: The Unicode character database as it was in version 3.2, which every Python carries for
#: internet names. What a letter and a mark make has not changed since, by Unicode's own
#: stability policy, but for scripts added later; and what is drawn must not follow the
#: tables of the Python that runs it.
_UNICODE = unicodedata.ucd_3_2_0

#: The first combining mark. A text with nothing from here on is lettered as it stands.
_FIRST_MARK = "\u0300"


def _made_of(letter: str, mark: str) -> str | None:
    """The one letter a letter and a mark make, or `None` when they make none."""
    made = _UNICODE.normalize("NFC", letter + mark)
    # A newer Python composes letters 3.2 did not have, and says they had no category.
    return made if len(made) == 1 and _UNICODE.category(made) != "Cn" else None


#: GPOS lookup types, from the OpenType specification: pair adjustment, and the
#: extension that wraps a lookup of another type when a table outgrows 16-bit offsets.
PAIR_LOOKUP = 2
EXTENSION_LOOKUP = 9


@dataclass(frozen=True, slots=True)
class Styled:
    """Text with the face every character is set in.

    What lettering is measured and drawn as once emphasis is read: `I _told_ you` is the
    plain text `I told you` with `told` in bold italic. A string of one face is the same
    thing with every character in that face, and measures exactly as the string always
    did.

    Attributes:
        text: The characters, markers already removed.
        faces: One face per character.
    """

    text: str
    faces: tuple[Face, ...]

    def __post_init__(self) -> None:
        """Refuse a face list that does not match the text, which would misalign every run."""
        if len(self.faces) != len(self.text):
            raise ValueError(f"{len(self.text)} characters but {len(self.faces)} faces")

    @classmethod
    def of(cls, text: str, face: Face = Face.REGULAR) -> "Styled":
        """Text all in one face."""
        return cls(text, (face,) * len(text))

    def __add__(self, other: "Styled") -> "Styled":
        """The two, one after the other."""
        return Styled(self.text + other.text, self.faces + other.faces)

    def slice(self, start: int, end: int) -> "Styled":
        """The characters from `start` up to `end`, with their faces."""
        return Styled(self.text[start:end], self.faces[start:end])

    @property
    def runs(self) -> tuple[Run, ...]:
        """The text cut wherever the face changes, as `(text, face)` pairs."""
        runs: list[Run] = []
        start = 0
        for index in range(1, len(self.text) + 1):
            if index == len(self.text) or self.faces[index] != self.faces[start]:
                runs.append((self.text[start:index], self.faces[start]))
                start = index
        return tuple(runs)


def styled(text: str, base: Face = Face.REGULAR) -> Styled:
    """Read a line as written into the faces it is lettered in.

    Args:
        text: Dialogue or a caption, emphasis markers and all.
        base: The face the line is set in -- italic for most captions. Emphasis is bold
            italic whatever the base, which is the letterers' convention for a stressed
            word in an italic caption as much as in a roman balloon.

    Returns:
        The text without its markers, each character in its face.

    Raises:
        EmphasisError: A span was opened and never closed. The IR refuses such text, so
            this only happens to a caller building lettering by hand.

    Example:
        >>> from scenet.solve.text import styled
        >>> [(text, face.value) for text, face in styled("I _told_ you").runs]
        [('I ', 'regular'), ('told', 'bold_italic'), (' you', 'regular')]
    """
    result = Styled("", ())
    for span in parse(text):
        result += Styled.of(span.text, Face.BOLD_ITALIC if span.emphasised else base)
    return result


def caption_text(events: Sequence[ScriptEvent], index: int) -> str:
    """The text of a caption, with quotation marks where the kind calls for them.

    Blambot's rule for a run of one speaker's spoken captions: an opening quote on each, a
    closing quote **only on the last**. Consecutive boxes are one continuous line of
    off-panel speech, and closing each of them would read as four separate interruptions.

    Applied here, before measurement, and carried through Panel Core as part of the
    resolved lines. Adding the marks in the emitter would make the text wider than the
    box that was drawn for it.

    Args:
        events: The whole script, because whether this caption closes depends on what
            follows it.
        index: Which entry to render.

    Returns:
        The text to letter.

    Example:
        >>> from scenet import CaptionEvent, CaptionKind
        >>> from scenet.solve.text import caption_text
        >>> run = (
        ...     CaptionEvent(text="Get down!", kind=CaptionKind.SPOKEN),
        ...     CaptionEvent(text="All of you!", kind=CaptionKind.SPOKEN),
        ... )
        >>> caption_text(run, 0).endswith("”")
        False
        >>> caption_text(run, 1).endswith("”")
        True
    """
    event = events[index]
    if not isinstance(event, CaptionEvent) or not event.kind.is_quoted:
        return events[index].text

    # A run is one speaker's speech. Blambot again: "end quotes should appear as each
    # speaker finishes/before the next one begins" -- so a change of speaker closes it,
    # and a box naming nobody is not the same voice as one naming somebody.
    following = events[index + 1] if index + 1 < len(events) else None
    continues = (
        isinstance(following, CaptionEvent)
        and following.kind.is_quoted
        and following.by == event.by
    )
    return OPENING_QUOTE + event.text + ("" if continues else CLOSING_QUOTE)


def lettered(events: Sequence[ScriptEvent], index: int) -> Styled:
    """The characters one entry of a script is lettered as, each in the face that letters it.

    The one answer to "which face letters which character", which the solver measures and
    draws and the `missing-glyph` check reads: a balloon in the regular face, a caption in
    italic unless it is `spoken`, with the quotation marks Scenet adds, emphasis in bold
    italic in either, and a sound effect in the display face, its runs of space made one.
    The faces are the family's roles; which file letters each is the family's to say,
    standing in included.

    Args:
        events: The whole script, because a spoken caption's closing quote depends on what
            follows it.
        index: Which entry.

    Example:
        >>> from scenet import CaptionEvent, CaptionKind, SfxEvent
        >>> from scenet.solve.text import lettered
        >>> lettered((CaptionEvent(text="Run", kind=CaptionKind.SPOKEN),), 0).text
        '\u201cRun\u201d'
        >>> sorted({face.value for face in lettered((SfxEvent(text="BLAM  BLAM"),), 0).faces})
        ['display']
    """
    event = events[index]
    if isinstance(event, SfxEvent):
        return Styled.of(" ".join(event.text.split()), Face.DISPLAY)
    if isinstance(event, CaptionEvent):
        base = Face.ITALIC if event.kind.is_italic else Face.REGULAR
        return styled(caption_text(events, index), base)
    return styled(event.text)


@dataclass(frozen=True, slots=True)
class TextBlock:
    """Wrapped text, measured."""

    lines: tuple[str, ...]
    width: float
    height: float
    font_size: float
    line_height: float

    line_widths: tuple[float, ...] = ()
    #: Each line cut into runs of one face. A line with no emphasis is one run.
    runs: tuple[tuple[Run, ...], ...] = ()

    @property
    def aspect(self) -> float:
        """Width divided by height, or `0.0` for an empty block.

        The quantity the line breaker optimises. Lettering convention wants a balloon
        wider than it is tall -- see `TARGET_ASPECT`.
        """
        return self.width / self.height if self.height else 0.0

    @property
    def raggedness(self) -> float:
        """How unbalanced the lines are, from 0 (equal) to nearly 1 (one line tiny)."""
        if len(self.line_widths) < 2 or self.width <= 0:
            return 0.0
        return 1.0 - min(self.line_widths) / max(self.line_widths)


class _PairTable(Protocol):
    """One subtable of kerning pairs."""

    def adjust(self, left: str, right: str) -> int | None:
        """The adjustment for a pair of glyphs, in font units.

        `None` means the subtable does not cover the pair, and the next one in its lookup
        is asked. Zero is an answer: a covered pair with no adjustment stops the search.
        """
        ...

    def read(self) -> None:
        """Read now whatever is otherwise read when a pair first needs it."""
        ...


@dataclass(frozen=True, slots=True)
class _GlyphPairs:
    """Pairs listed one by one: GPOS PairPos format 1, or a legacy `kern` table.

    Attributes:
        pairs: First glyph to second glyph to adjustment.
    """

    pairs: dict[str, dict[str, int]]

    def adjust(self, left: str, right: str) -> int | None:
        """The listed adjustment, or `None` for a pair not listed."""
        return self.pairs.get(left, {}).get(right)

    def read(self) -> None:
        """Nothing to read: the pairs were read when the subtable was."""


@dataclass(slots=True)
class _ClassPairs:
    """Pairs by class: GPOS PairPos format 2.

    A glyph a class definition does not list is in class 0, and that is a real class: a
    first glyph the subtable covers always gets an answer from it, zero or not, and no
    later subtable is asked. Getting that wrong is invisible on a famous pair and wrong on
    thousands of others, which is why `tests/test_kerning.py` checks every pair against
    HarfBuzz.

    A first class's row is read from the font when a pair first needs it, then kept: a
    face's class pairs can be hundreds of rows of hundreds of cells, and a document
    letters a few dozen letters. Reading a row is reading the font, so it can fail, and
    its caller maps whatever it raises to the font being damaged.

    Attributes:
        coverage: The first glyphs this subtable answers for.
        first: First glyph to its class.
        second: Second glyph to its class.
        records: The rows as fontTools holds them, one per first class: read when asked for.
        rows: Each row read so far, as its adjustments by second class. Never more than
            `records` has.
    """

    coverage: frozenset[str]
    first: dict[str, int]
    second: dict[str, int]
    records: Sequence[Any]
    rows: dict[int, tuple[int, ...]] = field(default_factory=dict)

    def adjust(self, left: str, right: str) -> int | None:
        """The adjustment for the pair's classes, or `None` for an uncovered first glyph.

        Raises:
            IndexError: The first glyph's class has no row: a damaged font. So can whatever
                fontTools raises on a row it cannot read.
        """
        if left not in self.coverage:
            return None
        row = self._row(self.first.get(left, 0))
        column = self.second.get(right, 0)
        return row[column] if column < len(row) else None

    def _row(self, index: int) -> tuple[int, ...]:
        row = self.rows.get(index)
        if row is None:
            row = tuple(_x_advance(cell.Value1) for cell in self.records[index].Class2Record)
            self.rows[index] = row
        return row

    def read(self) -> None:
        """Read every row now, then the row of every glyph it covers.

        Raises:
            IndexError: A glyph the subtable covers is in a class it has no row for. So can
                whatever fontTools raises on a row it cannot read.
        """
        for index in range(len(self.records)):
            self._row(index)
        for glyph in sorted(self.coverage):
            self._row(self.first.get(glyph, 0))


def _x_advance(value: object) -> int:
    """What a value record does to the advance: all a kern pair changes in a line of text."""
    return int(getattr(value, "XAdvance", 0) or 0)


class _Work:
    """What a face's tables expand to, added up before fontTools expands them."""

    def __init__(self, bound: int, past: str) -> None:
        self.total = 0
        self._bound = bound
        self._past = past

    def add(self, count: int) -> None:
        """Count more, and refuse the face as soon as it is past the bound.

        Raises:
            TooLargeError: It is.
        """
        self.total += count
        if self.total > self._bound:
            raise TooLargeError(f"{self._past} {self._bound:,} entries")


class _KerningWork(_Work):
    """What a face's kerning tables expand to.

    A table reaches its parts by offsets, so a few kilobytes can name one subtable thirty
    thousand times over, a range of six bytes names 65,536 glyphs, and 65,535 by 65,535 class
    cells that move nothing take no bytes at all.
    """

    def __init__(self) -> None:
        super().__init__(MAX_KERNING_WORK, "its kerning tables expand to more than")


class _CmapWork(_Work):
    """What a face's character maps expand to.

    A subtable declares ranges of code points, so a group of twelve bytes declares all of
    Unicode, and segments, selectors and listed subtables can declare the same ones again.
    """

    def __init__(self) -> None:
        super().__init__(MAX_CMAP_WORK, "its character maps list more than")


class _CffWork(_Work):
    """What a face's `CFF ` or `CFF2` table holds.

    The table says how many items each of its lists has, in up to four bytes, and fontTools
    makes room for as many before it reads one. Its dictionaries may share their parts.
    """

    def __init__(self, tag: str) -> None:
        super().__init__(MAX_CFF_WORK, f"its `{tag.strip()}` table holds more than")


def _uint(data: bytes, at: int, size: int = 2) -> int:
    """An unsigned number of a table. One cut short is left for fontTools to refuse."""
    return int.from_bytes(data[at : at + size], "big")


def _count_glyphs(table: Any, font: TTFont, work: _KerningWork, *, classes: bool) -> None:  # noqa: ANN401 -- fontTools builds these dynamically
    """Count the glyphs a coverage, or a class definition, names, before fontTools names them.

    Read from the bytes fontTools has not read yet: a range names every glyph between its
    ends, and its formats 3 and 4 write those ends in three bytes. A range of class 0 is
    one fontTools names nothing for.

    fontTools does not run from one id to the other: it turns each into the glyph's name and
    the name back, and a font's names can lead elsewhere: an id the font has no glyph of is
    named `glyph60000`, say, which a glyph may really be called. So each end is taken the
    same way here.
    """
    data, at = table.reader.data, table.reader.pos
    form = _uint(data, at)
    width = 2 if form < 3 else 3
    if form in (1, 3):
        # A coverage lists its glyphs after their number; a class definition says its first.
        work.add(_uint(data, at + 2 + (width if classes else 0), width))
    elif form in (2, 4):
        ranges = _uint(data, at + 2, width)
        work.add(ranges)  # first, as it bounds the loop
        step = 2 * width + (2 if classes else width)
        for record in range(at + 2 + width, at + 2 + width + ranges * step, step):
            if classes and not _uint(data, record + 2 * width):
                continue
            first, last = (
                font.getGlyphID(font.getGlyphName(_uint(data, end, width)))
                for end in (record, record + width)
            )
            work.add(max(0, last - first + 1))


#: The bits of a value format that are offsets to a device table.
_DEVICE_BITS = (0x0010, 0x0020, 0x0040, 0x0080)


def _count_devices(
    data: bytes,
    records: range,
    values: Sequence[tuple[int, int]],
    base: int,
    work: _KerningWork,
) -> None:
    """Count the sizes of each hinting device table the value records name, each time named.

    Args:
        data: The GPOS table's bytes.
        records: Where each record starts.
        values: Each value of a record, as where it starts in one and its value format.
        base: Where the offsets of the device tables start from.
        work: Added to.
    """
    fields = [
        start + 2 * (form & (bit - 1)).bit_count()
        for start, form in values
        for bit in _DEVICE_BITS
        if form & bit
    ]
    if not fields:
        return
    for record in records:
        for field_at in fields:
            offset = _uint(data, record + field_at)
            if offset:
                device = base + offset
                first, last = _uint(data, device), _uint(data, device + 2)
                # Format 0x8000, a variable font's, names no sizes.
                sizes = last - first + 1 if _uint(data, device + 4) in (1, 2, 3) else 0
                work.add(1 + max(0, sizes))


def _count_pairs(subtable: Any, font: TTFont, work: _KerningWork) -> bool:  # noqa: ANN401 -- fontTools builds these dynamically
    """Count what one PairPos subtable expands to, before `_pair_table` asks fontTools for it.

    fontTools reads a table when it is first asked for, from the reader it left on it, and
    with it each array of at most eight records, their device tables too: so the cells of the
    classes are counted from the subtable's bytes before anything is asked of it. Its
    coverage, class definitions and pair sets are left unread until they are asked for, and
    counted from their own readers first.

    Returns:
        Whether to ask fontTools for its pairs. Nothing letters a format other than 1 and 2,
        and formats 3 and 4 are not read at all.

    Raises:
        TooLargeError: The kerning is past the bound.
    """
    reader = subtable.reader  # gone once anything is asked of the subtable
    data, base = reader.data, reader.pos
    form = _uint(data, base)
    if form in (3, 4):
        return False
    first, second = _uint(data, base + 4), _uint(data, base + 6)
    sizes = 2 * first.bit_count(), 2 * second.bit_count()
    if form == 2:
        rows, columns = _uint(data, base + 12), _uint(data, base + 14)
        work.add(rows * (columns + 1))
        if step := sum(sizes):
            _count_devices(
                data,
                range(base + 16, base + 16 + rows * columns * step, step),
                ((0, first), (sizes[0], second)),
                base,
                work,
            )
    # fontTools reads the subtable here, and refuses one cut short of its format.
    if subtable.Format not in (1, 2):
        return False  # a format OpenType has not: no more of it is read
    _count_glyphs(subtable.Coverage, font, work, classes=False)
    if form == 1:
        work.add(len(subtable.PairSet))
        for pair_set in subtable.PairSet:
            start = pair_set.reader.offset
            pairs = _uint(data, pair_set.reader.pos)
            work.add(pairs)
            step = 2 + sum(sizes)  # the second glyph, then its two values
            _count_devices(
                data,
                range(start + 2, start + 2 + pairs * step, step),
                ((2, first), (2 + sizes[0], second)),
                start,
                work,
            )
    else:
        for classes in (subtable.ClassDef1, subtable.ClassDef2):
            if classes is not None:
                _count_glyphs(classes, font, work, classes=True)
    return True


def _count_legacy(data: bytes, work: _KerningWork) -> None:
    """Count a legacy `kern` table's subtables and pairs before fontTools reads them.

    fontTools reads as many subtables as the header says, each from what the one before left:
    one that says it has no length is read again and again, and each step copies the rest of
    the table.

    Raises:
        TooLargeError: The kerning is past the bound.
    """
    # As fontTools has it: a first number of 1 says both numbers of the header are of four
    # bytes, and each subtable is then read as Apple writes it. Where each one ends and which
    # format it is, it takes from Apple's header only if the whole first number is 1.0.
    long = len(data) >= 8 and _uint(data, 0) == 1
    count, at = (_uint(data, 4, 4), 8) if long else (_uint(data, 2), 4)
    apple = long and not _uint(data, 2)
    copied = len(data) // 256
    for _ in range(count):
        if len(data) - at < 6:
            return  # fontTools refuses the table here
        work.add(_SUBTABLE_WORK + copied)
        length = _uint(data, at, 4) if apple else _uint(data, at + 2)
        if not data[at + (5 if apple else 4)]:  # format 0: its pairs
            work.add(_uint(data, at + (8 if long else 6)))
        at += length


def _count_cmap(data: bytes, work: _CmapWork) -> None:
    """Count what a `cmap` table, or a `DMAP`, expands to before fontTools reads it.

    fontTools names every code point a subtable declares the first time it is asked about:
    one subtable for its characters, and every one of them for a font with no glyph names,
    or when print cuts a subset. So each listed is counted, and each at another place in the
    table is expanded. A table cut short is left for fontTools to refuse.

    Raises:
        TooLargeError: The maps are past the bound.
    """
    expanded: set[int] = set()
    for record in range(4, 4 + 8 * _uint(data, 2), 8):
        if len(data) < record + 8:
            return  # fontTools refuses the table here
        # Signed, as the lowest fontTools allowed reads it: a negative one counts from the
        # end of the table. A newer one refuses it, past the end.
        offset = int.from_bytes(data[record + 4 : record + 8], "big", signed=True)
        form = _uint(data, offset)
        if form in (8, 10, 12, 13):
            length = _uint(data, offset + 4, 4)
        elif form in (14, 15):
            length = _uint(data, offset + 2, 4)
        else:
            length = _uint(data, offset + 2)
        if not length:
            continue  # fontTools skips it
        subtable = data[offset : offset + length]
        work.add(_SUBTABLE_WORK + len(subtable) // _CMAP_BYTES)
        if offset not in expanded:
            expanded.add(offset)
            _CMAP_FORMATS.get(form, _count_bytes)(subtable, form, work)


def _count_bytes(subtable: bytes, _form: int, work: _CmapWork) -> None:
    """Formats 0 and 6 map no more codes than their bytes; any other is not expanded."""
    work.add(len(subtable))


def _count_subheaders(subtable: bytes, _form: int, work: _CmapWork) -> None:
    """Format 2: each subheader's codes, and again for each first byte that reads it."""
    data = subtable[6:]
    keys = [_uint(data, 2 * byte) // 8 for byte in range(256)]
    held = min(max(keys) + 1, (len(data) - 512) // 8)  # fontTools refuses the rest
    entries = [_uint(data, 512 + 8 * index + 2) for index in range(held)]
    work.add(sum(entries) + sum(entries[key] for key in keys if key < held))


def _count_segments(subtable: bytes, _form: int, work: _CmapWork) -> None:
    """Format 4: every code of every segment but the last, however they overlap."""
    segments = _uint(subtable, 6) // 2
    # fontTools cuts both arrays from the words after the search fields: short if it is.
    words = (len(subtable) - 14) // 2
    starts = max(0, min(segments, words - segments - 1))
    work.add(starts)  # first, as it bounds the loop
    for index in range(starts - 1):
        last = _uint(subtable, 14 + 2 * index)
        first = _uint(subtable, 16 + 2 * (segments + index))
        work.add(max(0, last - first + 1))


def _count_groups(subtable: bytes, _form: int, work: _CmapWork) -> None:
    """Formats 12 and 13: every code of every group, as the lowest fontTools allowed does."""
    groups = min(_uint(subtable, 12, 4), max(0, len(subtable) - 16) // 12)
    work.add(groups)  # first, as it bounds the loop
    for at in range(16, 16 + 12 * groups, 12):
        work.add(max(0, _uint(subtable, at + 4, 4) - _uint(subtable, at, 4) + 1))


def _count_sequences(subtable: bytes, form: int, work: _CmapWork) -> None:
    """Formats 14 and 15: each selector's ranges and mappings, shared or not."""
    data = subtable[10:]
    places = range(len(data))  # sliced to measure what follows a list, without copying it
    records = min(_uint(subtable, 6, 4), len(data) // 11)
    work.add(records)  # first, as it bounds the loop
    size = 5 if form == 14 else 6
    for record in range(0, 11 * records, 11):
        # Each offset is from the start of the subtable, ten bytes before `data`. One that
        # points before it is sliced as fontTools slices it.
        default = _uint(data, record + 3, 4)
        if default:
            start = default - 10
            for _ in range(_uint(data, start, 4)):
                start += 4
                piece = data[start : start + 4]
                if len(piece) < 4:
                    break  # fontTools refuses the table here
                work.add(piece[3] + 1)
        other = _uint(data, record + 7, 4)
        if other:
            start = other - 10
            listed = _uint(data, start, 4)
            work.add(min(listed, len(places[start + 4 :]) // size))


#: How the codes each format declares are counted: any other is counted by its bytes.
_CMAP_FORMATS = {
    2: _count_subheaders,
    4: _count_segments,
    12: _count_groups,
    13: _count_groups,
    14: _count_sequences,
    15: _count_sequences,
}


def _count_cff(font: TTFont, tag: str) -> None:
    """Count what a `CFF ` or a `CFF2` table holds before fontTools makes room for it.

    Each list is counted from its own bytes, and where one is comes from the dictionary that
    names it, read by fontTools once its size is counted. A table cut short, or one that
    points outside itself, is left for fontTools to refuse.

    Raises:
        TooLargeError: The table is past the bound.
    """
    data = font.getTableData(tag)
    work = _CffWork(tag)
    if tag == "CFF2":
        wide, start, subroutines = 4, data[2], data[2] + _uint(data, 3)
        first = data[start:subroutines]
    else:
        # The names, the dictionaries, the strings, then the subroutines: each a list.
        wide, start = 2, _index_end(data, data[2])
        first = _first_item(data, start)
        subroutines = _index_end(data, _index_end(data, start))
    work.add(len(first))
    work.add(_uint(data, subroutines, wide))
    # Not through the table: opening its dictionary has fontTools read the glyphs' list.
    reader = cffLib.TopDictDecompiler(_NoStrings())
    reader.decompile(first)
    held: dict[str, Any] = reader.getDict()
    if "CharStrings" in held:
        work.add(_uint(data, held["CharStrings"], wide))
    regions = _count_store(data, held["VarStore"] + 2, work) if "VarStore" in held else 0
    if "FDSelect" in held:
        _count_selected(data, held["FDSelect"], work)
    if "FDArray" in held:
        at = held["FDArray"]
        work.add(_SUBTABLE_WORK * _uint(data, at, wide))
        work.add(sum(_item_sizes(data, at, wide)))
    table: Any = font[tag]
    if tag == "CFF " and held.get("charset", 0) > _LAST_SHARED_CHARSET:
        _refuse_repeated_names(data, held, table.cff.strings)
    top = table.cff[0]
    for each in top.FDArray if "FDArray" in held else [top]:
        if "Private" in each.rawDict:
            size, at = each.rawDict["Private"]
            # A `blend` in it makes a row of every number before it, as long as the regions.
            work.add(size * (1 + regions))
            private: dict[str, Any] = each.Private.rawDict
            if "Subrs" in private:
                work.add(_uint(data, at + private["Subrs"], wide))


def _refuse_repeated_names(data: bytes, held: dict[str, Any], strings: Any) -> None:  # noqa: ANN401 -- fontTools builds these dynamically
    """Refuse a `CFF ` table whose glyphs' names take too long to tell apart.

    A name may be given to many glyphs. fontTools then makes each one after the first unique,
    and goes through every name of the face to do it.

    Raises:
        TooLargeError: They do.
    """
    file = io.BytesIO(data)
    file.seek(held["charset"] + 1)
    form, glyphs, numbered = data[held["charset"]], _uint(data, held["CharStrings"]), "ROS" in held
    if form == 0:
        names = cffLib.parseCharset0(glyphs, file, strings, numbered)
    else:
        names = cffLib.parseCharset(glyphs, file, strings, numbered, form)
    again = Counter(names)
    again.subtract(again.keys())  # the first of each keeps its name
    if again.total() * len(names) > MAX_NAME_WORK:
        raise TooLargeError(
            f"telling the repeated names of its {len(names):,} glyphs apart takes more than "
            f"{MAX_NAME_WORK:,} steps"
        )
    if sum(len(name) * times for name, times in again.items()) > MAX_NAME_BYTES:
        raise TooLargeError(
            f"the repeated names of its glyphs spell out more than {MAX_NAME_BYTES:,} bytes"
        )


class _NoStrings:
    """The strings of a `CFF ` table, for a dictionary read only for where its lists are."""

    def __getitem__(self, _: int) -> str:
        return ""


def _index_bytes(data: bytes, at: int, wide: int = 2) -> int:
    """How many bytes the items of a list of a `CFF ` or `CFF2` table are, together."""
    count = _uint(data, at, wide)
    if not count:
        return 0
    size = data[at + wide]
    # Where each item starts, and the last one ends, from one byte before the first.
    return _uint(data, at + wide + 1 + size * count, size) - 1


def _item_sizes(data: bytes, at: int, wide: int) -> Iterator[int]:
    """How many bytes each item of a list of a `CFF ` or `CFF2` table is.

    Each from its own places: the last one may run back before the others.
    """
    size, first = data[at + wide], at + wide + 1
    for place in range(first, first + size * _uint(data, at, wide), size):
        yield max(0, _uint(data, place + size, size) - _uint(data, place, size))


def _index_end(data: bytes, at: int) -> int:
    """Where a list of a `CFF ` table ends: after its count when it is empty."""
    count = _uint(data, at)
    if not count:
        return at + 2
    return at + 3 + data[at + 2] * (count + 1) + _index_bytes(data, at)


def _first_item(data: bytes, at: int) -> bytes:
    """The first item of a list of a `CFF ` table that has one."""
    size = data[at + 2]
    items = at + 2 + size * (_uint(data, at) + 1)  # one byte before them
    return data[items + _uint(data, at + 3, size) : items + _uint(data, at + 3 + size, size)]


def _count_store(data: bytes, at: int, work: _CffWork) -> int:
    """Count the regions of a variation store and every subtable it names, shared or not.

    Returns:
        The most regions one of the subtables names.
    """
    most = 0
    regions = at + _uint(data, at + 2, 4)
    work.add(_REGION_WORK * _uint(data, regions + 2) * (_uint(data, regions) + 1))
    for place in range(at + 8, at + 8 + 4 * _uint(data, at + 6), 4):
        subtable = at + _uint(data, place, 4)
        items, named = _uint(data, subtable), _uint(data, subtable + 4)
        work.add(1 + named + items * (named + 1))
        most = max(most, named)
    return most


def _count_selected(data: bytes, at: int, work: _CffWork) -> None:
    """Count the glyphs the ranges of an `FDSelect` go through, forwards or not."""
    form = data[at]
    if form not in (3, 4):
        return
    wide, step = (2, 3) if form == 3 else (4, 6)
    ranges = _uint(data, at + 1, wide)
    work.add(ranges)  # first, as it bounds the loop
    start = at + 1 + wide
    for place in range(start, start + step * ranges, step):
        work.add(max(0, _uint(data, place + step, wide) - _uint(data, place, wide)))


def _refuse_overfull(font: TTFont) -> None:
    """Refuse a face whose tables hold more than fontTools should be asked to read.

    Before anything asks for a glyph's name: that names every glyph the face says it has, and
    can have fontTools read the maps, or the `CFF ` table.

    Raises:
        TooLargeError: One of them does.
    """
    _refuse_rebuilding(font)
    if "MAXP" in font and _uint(font.getTableData("MAXP"), 4, 3) > MAX_GLYPHS:
        raise TooLargeError(f"it has more than {MAX_GLYPHS:,} glyphs")
    _refuse_variations(font)
    for index, outlines in (("loca", "glyf"), ("LOCA", "GLYF")):
        if index in font and outlines in font:
            _refuse_long_composites(font, index, outlines)
    if "name" in font:
        _refuse_long_names(font.getTableData("name"))
    work = _CmapWork()
    for tag in ("cmap", "DMAP"):
        if tag in font:
            _count_cmap(font.getTableData(tag), work)
    for tag in ("CFF ", "CFF2"):
        if tag in font:
            _count_cff(font, tag)


def _refuse_variations(font: TTFont) -> None:
    """Refuse a variable face whose places along its axes are more than :data:`MAX_PLACES`.

    Those its named instances and its glyphs share are each read for every axis, as the face
    is, though Scenet draws at none but the first.

    Raises:
        TooLargeError: They are.
    """
    places = 0
    if "fvar" in font:
        axes = font.getTableData("fvar")
        places += _uint(axes, 8) * _uint(axes, 12)
    for tag in ("gvar", "GVAR"):
        if tag in font:
            shared = font.getTableData(tag)
            places += _uint(shared, 4) * _uint(shared, 6)
    if places > MAX_PLACES:
        raise TooLargeError(f"it names more than {MAX_PLACES:,} places along its axes")


def _refuse_long_composites(font: TTFont, index: str, outlines: str) -> None:
    """Refuse a face with a composite glyph too long to be read part by part.

    fontTools copies all that follows a part to read the next, before any part is counted.

    Raises:
        TooLargeError: It has one.
    """
    head = font.getTableData("head")
    kind, size = ("I", 4) if _uint(head, 50) else ("H", 2)
    data, glyphs = font.getTableData(index), font.getTableData(outlines)
    places = struct.unpack_from(f">{len(data) // size}{kind}", data)
    # A short place is half of where the outline is. A composite has less than no contour.
    longest = MAX_COMPOSITE_BYTES * size // 4
    for start, end in itertools.pairwise(places):
        at = start * 4 // size
        if end - start > longest and _uint(glyphs, at, 1) >= _NEGATIVE:
            raise TooLargeError(
                f"a composite glyph of it is longer than {MAX_COMPOSITE_BYTES:,} bytes"
            )


def _refuse_long_names(data: bytes) -> None:
    """Refuse a `name` table whose records spell out more than :data:`MAX_NAME_BYTES`.

    Any number of them may name the same bytes, and fontTools copies them for each. It copies
    what is left of the table for each as well, to read the next.

    Raises:
        TooLargeError: They do.
    """
    if _uint(data, 2) * len(data) > MAX_NAME_COPIED:
        raise TooLargeError(
            f"reading the records of its `name` table copies more than {MAX_NAME_COPIED:,} bytes"
        )
    lengths = (_uint(data, 14 + 12 * record) for record in range(_uint(data, 2)))
    if sum(lengths) > MAX_NAME_BYTES:
        raise TooLargeError(f"its `name` table spells out more than {MAX_NAME_BYTES:,} bytes")


def _refuse_unpacked(data: bytes) -> None:
    """Refuse a web font that unpacks to more than a font file may hold.

    fontTools unpacks a table whole, and only then looks at how large it was said to be: 64
    KiB may be 64 MiB. So the file is unpacked here first, a piece at a time and none kept.

    Raises:
        TooLargeError: It does.
    """
    if data[:4] == b"wOFF":
        pieces = _woff_pieces(data)
    elif data[:4] == b"wOF2" and woff2.haveBrotli:
        pieces = _woff2_pieces(data)
    else:
        return
    if any(total > limits.FONT_BYTES for total in itertools.accumulate(pieces)):
        raise TooLargeError(f"it unpacks to more than {limits.FONT_BYTES:,} bytes")


def _woff_pieces(data: bytes) -> Iterator[int]:
    """How large each piece of a `WOFF` is, unpacked: its tables, then its metadata.

    Raises:
        TooLargeError: Its tables are more bytes together than the file, so that some share
            theirs, and each of them would be unpacked apart.
    """
    left = len(data)
    for entry in range(44, 44 + 20 * _uint(data, 12), 20):
        at, size, whole = (_uint(data, entry + field, 4) for field in (4, 8, 12))
        packed = data[at : at + size]
        left -= len(packed)
        if left < 0:
            raise TooLargeError("its packed tables are larger together than the file is")
        if size == whole:
            yield len(packed)
        else:
            yield from _inflated(packed)
    at, size = _uint(data, 24, 4), _uint(data, 28, 4)
    yield from _inflated(data[at : at + size])


def _woff2_pieces(data: bytes) -> Iterator[int]:
    """How large each piece of a `WOFF2` is, unpacked: its tables are one, then its metadata."""
    file = io.BytesIO(data)
    file.seek(woff2.woff2DirectorySize)
    for _ in range(_uint(data, 12)):
        woff2.WOFF2DirectoryEntry().fromFile(file)  # each takes as many bytes as it needs
    tables, at = file.tell(), _uint(data, 28, 4)
    for packed in (data[tables : tables + _uint(data, 20, 4)], data[at : at + _uint(data, 32, 4)]):
        yield from _unbrotlied(packed)


def _refuse_rebuilding(font: TTFont) -> None:
    """Refuse a `WOFF2` whose outlines fontTools would take too long to rebuild.

    They are packed apart, all the points of the face in one list, all its contours' sizes in
    another, and so on, and how long each list is comes first. fontTools rebuilds them for the
    table of places as well, whether or not the outlines' own table says they are packed.

    Raises:
        TooLargeError: One of the lists, or the work of going through them, is past its bound.
    """
    reader: Any = font.reader
    if not isinstance(reader, woff2.WOFF2Reader):
        return
    if not any(reader.tables[tag].transformed for tag in ("glyf", "loca") if tag in font):
        return
    outlines = reader.tables["glyf"].loadData(reader.transformBuffer)
    # After the number of glyphs and the kind of places, how many bytes each list is.
    glyphs = _uint(outlines, 4)
    contours, points, moves, parts, boxes, hints = (
        _uint(outlines, at, 4) for at in range(12, 36, 4)
    )
    copied = glyphs * (points + 3 * moves + boxes + hints)
    for held, most, what in (
        (contours, MAX_WOFF2_CONTOURS, "contours"),
        (points, MAX_WOFF2_POINTS, "points"),
        (parts, MAX_WOFF2_PART_BYTES, "bytes of composite parts"),
        (copied, MAX_WOFF2_COPIED, "bytes to copy"),
    ):
        if held > most:
            raise TooLargeError(
                f"its outlines are packed as WOFF2 with more than {most:,} {what}, too many to "
                "rebuild; use the same face as a TTF or an OTF file"
            )


def _inflated(packed: bytes) -> Iterator[int]:
    """How large each piece of a table is as it is inflated, up to where it cannot be."""
    unpack = zlib.decompressobj()
    # One that cannot be is left for fontTools, which may never read it.
    with contextlib.suppress(zlib.error):
        while piece := len(unpack.decompress(packed, _UNPACKED_AT_ONCE)):
            yield piece
            packed = unpack.unconsumed_tail


def _unbrotlied(packed: bytes) -> Iterator[int]:
    """The same of what Brotli packed, which not every version of it can be told to stop."""
    brotli: Any = woff2.brotli
    unpack = brotli.Decompressor()
    with contextlib.suppress(brotli.error):
        for at in range(0, len(packed), _BROTLI_AT_ONCE):
            yield len(unpack.process(packed[at : at + _BROTLI_AT_ONCE]))


def _pair_table(subtable: Any) -> _PairTable | None:  # noqa: ANN401 -- fontTools builds these dynamically
    """One PairPos subtable, indexed for lookup by glyph name."""
    if subtable.Format == 1:
        pairs: dict[str, dict[str, int]] = {}
        for first, pair_set in zip(subtable.Coverage.glyphs, subtable.PairSet, strict=True):
            seconds = pairs.setdefault(first, {})
            for record in pair_set.PairValueRecord:
                seconds.setdefault(record.SecondGlyph, _x_advance(record.Value1))
        return _GlyphPairs(pairs)
    if subtable.Format == 2:
        return _ClassPairs(
            coverage=frozenset(subtable.Coverage.glyphs),
            first=dict(subtable.ClassDef1.classDefs) if subtable.ClassDef1 else {},
            second=dict(subtable.ClassDef2.classDefs) if subtable.ClassDef2 else {},
            records=subtable.Class1Record,
        )
    return None  # pragma: no cover -- OpenType defines PairPos formats 1 and 2 only


def _gpos_kerning(font: TTFont, work: _KerningWork) -> list[tuple[_PairTable, ...]]:
    """The `kern` feature's lookups, each as its subtables in order.

    Read from the `latn` script's default language system, or `DFLT` when there is none:
    the lookups a shaper applies to Latin text, which is what lettering is.

    Raises:
        TooLargeError: The tables expand to more than :data:`MAX_KERNING_WORK`.
    """
    if "GPOS" not in font:
        return []
    table: Any = font["GPOS"].table
    if table.ScriptList is None or table.FeatureList is None or table.LookupList is None:
        return []
    scripts = {record.ScriptTag: record.Script for record in table.ScriptList.ScriptRecord}
    script = scripts.get("latn", scripts.get("DFLT"))
    if script is None or script.DefaultLangSys is None:
        return []
    features = table.FeatureList.FeatureRecord
    indices: set[int] = set()
    for feature in script.DefaultLangSys.FeatureIndex:
        if features[feature].FeatureTag == "kern":
            listed = features[feature].Feature.LookupListIndex
            work.add(len(listed))  # as often as the feature is named
            indices.update(listed)
    lookups: list[tuple[_PairTable, ...]] = []
    for index in sorted(indices):
        lookup = table.LookupList.Lookup[index]
        work.add(_SUBTABLE_WORK * (1 + len(lookup.SubTable)))
        subtables: list[_PairTable] = []
        for subtable in lookup.SubTable:
            kind, body = lookup.LookupType, subtable
            if kind == EXTENSION_LOOKUP:
                kind, body = subtable.ExtensionLookupType, subtable.ExtSubTable
            counted = kind == PAIR_LOOKUP and _count_pairs(body, font, work)
            if counted and (pairs := _pair_table(body)) is not None:
                subtables.append(pairs)
        if subtables:
            lookups.append(tuple(subtables))
    return lookups


def _legacy_kerning(font: TTFont, work: _KerningWork) -> list[tuple[_PairTable, ...]]:
    """A legacy `kern` table's horizontal pair lists, each its own lookup.

    Only for a font with no GPOS kerning, which is what a shaper does too. Format 0 is the
    only format OpenType defines for it; a subtable for minimum values or cross-stream
    adjustment is not a pair adjustment, and is skipped.
    """
    if "kern" not in font:
        return []
    _count_legacy(font.getTableData("kern"), work)
    lookups: list[tuple[_PairTable, ...]] = []
    for subtable in getattr(font["kern"], "kernTables", []):
        if getattr(subtable, "format", None) != 0:
            continue
        coverage = int(getattr(subtable, "coverage", 1))
        # Apple's format flags vertical and cross-stream in the high bits; OpenType's wants
        # horizontal set, and neither minimum values nor cross-stream.
        apple = bool(getattr(subtable, "apple", False))
        horizontal = not (coverage & 0xC0) if apple else (coverage & 0b0111) == 1
        if not horizontal:
            continue
        pairs: dict[str, dict[str, int]] = {}
        for (left, right), value in sorted(subtable.kernTable.items()):
            pairs.setdefault(left, {})[right] = int(value)
        lookups.append((_GlyphPairs(pairs),))
    return lookups


#: `name` table entries: the family and the style within it, as a font's own four-face
#: (regular, italic, bold, bold italic) naming gives them. The legacy pair rather than
#: the typographic one, because it is what a renderer matches `font-family` against
#: across the most systems.
FAMILY_NAME = 1
STYLE_NAME = 2

#: How much of a font's digest names it when its `name` table gives no family.
ANONYMOUS_FAMILY_DIGITS = 12


def _name(font: TTFont, name_id: int) -> str:
    """A `name` table entry, cut to what may be written into an SVG, or empty."""
    if "name" not in font:
        return ""
    table: Any = font["name"]
    found = table.getDebugName(name_id) or ""
    # A font is untrusted input like a document: a name holding a control character
    # would make an SVG no parser accepts, so only printable characters are kept.
    return "".join(character for character in found if character.isprintable()).strip()


class _FaceLock:
    """Held while one face is read for something it did not read when it was opened.

    Compiles in several threads share the parsed faces, and fontTools reads lazily in place:
    a table is there before it is filled, a glyph gives up its bytes before it is unpacked,
    the rows of an array come through one cursor. A second thread would read something half
    made, and raise or measure wrongly. So a face's kerning, its class rows and its glyphs,
    all read through its one `TTFont`, are read by one thread at a time, and then looked up
    without it. Each face has a lock of its own: a declared font's glyph can take any time at
    all, and must not hold up a document that does not use it.

    A lock can be neither pickled nor copied. A copied face has its own `TTFont`, so it is
    given a new one; a shallow copy shares the `TTFont`, and so shares this.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def __enter__(self) -> None:
        self._lock.acquire()

    def __exit__(self, *_raised: object) -> None:
        self._lock.release()

    def __reduce__(self) -> tuple[type["_FaceLock"], tuple[()]]:
        return (_FaceLock, ())


#: The most one glyph may expand to before its face is refused, counted over everything it
#: draws: the points and parts of a TrueType composite, or the numbers, operators and calls
#: of a CFF charstring with its subroutines. The largest glyph of the fonts a Mac
#: comes with counts 6,022. How long fontTools takes over one contour, which grows with the
#: square of its points, is :data:`MAX_CONTOUR_POINTS`'s to bound.
MAX_GLYPH_WORK = 16_384

#: How deep a glyph's parts, or its subroutines, may nest: HarfBuzz's `HB_MAX_NESTING_LEVEL`.
MAX_GLYPH_NESTING = 64

#: The most points one contour of a TrueType glyph may hold. fontTools draws a contour in time
#: that grows with the square of its points: at this bound a glyph takes some 0.1 s, and at
#: 16,000 points in one contour 0.5 s. The longest contour in the 1,033,436 simple glyphs of
#: every TrueType face on a Mac has 1,439.
MAX_CONTOUR_POINTS = 3_000


#: What the letters a face is read with, or those print embeds from it, may add up to. Each
#: distinct glyph counts its points and parts, and for a contour its points squared over 256
#: too, after the time it takes to draw. The 10,000 heaviest characters of the heaviest CJK
#: face on a Mac add up to about 6,000,000, and no document letters as many.
MAX_FACE_WORK = 8_000_000

#: The divisor of a contour's squared points.
_CONTOUR = 256

#: The most a face's kerning tables may expand to before it is refused, counted before
#: fontTools makes any of it: the lookups the `kern` feature lists, and in them the glyphs a
#: coverage or a class definition names, the pairs, the cells of the classes and the sizes of
#: a hinting device; or a legacy `kern` table's pairs. The heaviest found on a Windows 11 PC
#: and in its programs, a Calibri Light, counts some 470,000; a face made to reach the bound
#: takes tens of seconds to read.
MAX_KERNING_WORK = 2_000_000

#: What each lookup and each subtable counts of that: a pair is looked up in every one.
_SUBTABLE_WORK = 256

#: The most a face's character maps, `cmap` and `DMAP`, may list before it is refused,
#: counted from their bytes before fontTools reads one: every code point each subtable
#: declares, 256 for each subtable listed and one for each 16 of its bytes. The widest real
#: face found, of some 700 on a Mac, counts about 176,000; at the bound a face holds some 35
#: to 60 MiB. One font a Mac comes with is past it: LastResort, which maps every code point
#: to a box that names its block.
MAX_CMAP_WORK = 500_000

#: How many bytes of a listed subtable count one of that: fontTools copies each.
_CMAP_BYTES = 16

#: The most a face's CFF or CFF2 table may hold before it is refused, counted before
#: fontTools makes room for it: its glyphs, its subroutines, the bytes of its dictionaries, and
#: what its variation store and its choice of dictionaries expand to. fontTools keeps up to 48
#: bytes of each. The fullest of 327 such faces on a Mac, Hiragino Sans GB, comes to 179,202.
MAX_CFF_WORK = 1_000_000

#: The most steps making the names of a CFF face's glyphs unique may take, a step for every
#: glyph each time a name is said again. A face of 10,000 glyphs may give them all one name.
#: None of 318 such faces on a Mac repeats one.
MAX_NAME_WORK = 100_000_000

#: The last of the charsets every CFF face shares, which a table names by a number that
#: would otherwise be a place.
_LAST_SHARED_CHARSET = 2

#: The most bytes fontTools may copy to read the records of a `name` table: what is left of the
#: table, for each. The most of any face on a Mac is 77,419,552, an ADT Numeric's.
MAX_NAME_COPIED = 4 * 2**30

#: The most places along its axes a variable face may name, each axis counted: those of its
#: named instances, and those its glyphs share. fontTools keeps some 80 bytes of each. The most
#: of any face on a Mac is 1,772, an ADT Numeric's.
MAX_PLACES = 500_000

#: The most bytes one composite glyph may be: as many parts as a glyph may have, 17 bytes each
#: at most, and the longest hints. The longest of any face on a Mac is 588.
MAX_COMPOSITE_BYTES = MAX_GLYPH_WORK * 17 + 2**16

#: The first byte of a number below zero.
_NEGATIVE = 0x80

#: What each axis of a variation store's region counts of that: fontTools makes an object of
#: some 500 bytes for each.
_REGION_WORK = 8

#: The most glyphs a face may say it has: every character Unicode 17 gives a meaning is
#: 159,801. A classic face says so in two bytes and has 65,535 at most; an extended one says
#: it in three, and fontTools makes a name for each before it looks for one.
MAX_GLYPHS = 200_000

#: How many more places a `loca` table may have than its glyphs need. fontTools makes a glyph
#: of each. None of the 965 TrueType faces of a Mac has one to spare.
MAX_SPARE_PLACES = 1_024

#: The most bytes the records of a face's `name` table may spell out together. The longest of
#: 1,293 faces on a Mac, an ADT Numeric, spells out 53,234.
MAX_NAME_BYTES = 4 * 2**20

#: How much of a web font is unpacked at once to see how large it is.
_UNPACKED_AT_ONCE = 2**20

#: How many packed bytes of a `WOFF2` are unpacked at once. Six or so of them may be 16 MiB.
_BROTLI_AT_ONCE = 16

#: The most contours a `WOFF2` may have, counted by the bytes that give their points: one for a
#: contour of up to 252. fontTools copies all the bytes after a contour's to read the next, so
#: the time grows with their square: some 7 s at the bound. The fullest TrueType face of a Mac,
#: STHeiti Light, has 350,670 contours.
MAX_WOFF2_CONTOURS = 700_000

#: The most points a `WOFF2` may have. fontTools keeps some 30 bytes of each as it rebuilds
#: them. The most of any TrueType face on a Mac is Xingkai SC's, 15,389,899.
MAX_WOFF2_POINTS = 20_000_000

#: The most bytes fontTools may copy to go through the lists of a `WOFF2`'s outlines, of which
#: it copies what is left for each glyph, some three times: some 90 s at the bound. The most
#: of any TrueType face on a Mac is STHeiti Light's, 3,600,000,000,000.
MAX_WOFF2_COPIED = 5 * 10**12

#: The most bytes the parts of a `WOFF2`'s composite glyphs may be, at least six for each, read
#: the same way: some 6 s at the bound. Of the faces of a Mac only DecoType Nastaleeq Urdu,
#: 6.8 MB of them, is past it, and took fontTools 97 s; the next has 238 KB.
MAX_WOFF2_PART_BYTES = 2**20

#: The most pairs of glyphs a face keeps the kerning of. A face is kept across documents, and
#: the pairs it can be asked about are the square of its glyphs. The pairs met first are
#: kept and any other is looked up each time it is met, which in the shipped faces takes
#: under a microsecond. The whole gallery, built in one process, meets 481 pairs in its
#: busiest face.
MAX_KERNED_PAIRS = 16_384


class TooLargeError(MalformedAssetError):
    """A face past a bound: a contour, a glyph, or its letters together.

    Raised as the `MalformedAssetError` it is. A class of its own only so that a finding can
    say the face is too large, where any other says it cannot be read.
    """

    def __init__(self, what: str, *, source: Path | None = None) -> None:
        """Say what of the face is past which bound, and keep that for a finding's words."""
        why = f"is too large to letter with: {what}"
        super().__init__(f"this font {why}", source=source, rule="font-file")
        #: What a message about the font says of it.
        self.why = why
        self.what = what

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled from what it was built with, not from its message."""
        return (type(self), (self.what,), self.__dict__)


class VariableCompositesError(MalformedAssetError):
    """A face with a `VARC` table, refused as it is opened, the table unread.

    Its glyphs may be drawn from others moved along the face's axes, which leaves their own
    outlines empty, and what fontTools does for one is not told by the parts it names.
    """

    #: What a message about the font says of it.
    why = (
        "draws letters from variable composites (its `VARC` table), which Scenet does not "
        "draw: use a version of the font without them"
    )

    def __init__(self, *, source: Path | None = None) -> None:
        """Refuse the face read from `source`."""
        super().__init__(f"this font {self.why}", source=source, rule="font-file")

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled with no argument: it takes none but where the face was read."""
        return (type(self), (), self.__dict__)


class ExtendedOutlinesError(MalformedAssetError):
    """A face whose only outlines are in `GLYF`, under a fontTools that cannot read it.

    fontTools reads the extended tables from 4.68, and the range Scenet declares admits an
    older one, which Pyodide ships.
    """

    #: What a message about the font says of it.
    why = (
        "has its letters only in the extended `GLYF` table, which needs fontTools 4.68 or "
        "later: update fontTools, or use a version of the font with a `glyf` table"
    )

    def __init__(self, *, source: Path | None = None) -> None:
        """Refuse the face read from `source`."""
        super().__init__(f"this font {self.why}", source=source, rule="font-file")

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled with no argument: it takes none but where the face was read."""
        return (type(self), (), self.__dict__)


class DamagedOutlinesError(MalformedAssetError):
    """A face that says it has more glyphs than it has outlines, or misplaces one.

    fontTools draws a glyph past the last outline as nothing, so its letter would take its
    room and not be there. A class of its own so that a finding can say what is wrong.
    """

    def __init__(self, what: str, *, source: Path | None = None) -> None:
        """Say what of the outlines is wrong, and keep that for a finding's words."""
        why = f"is damaged: {what}; use an undamaged copy of it"
        super().__init__(f"this font {why}", source=source, rule="font-file")
        #: What a message about the font says of it.
        self.why = why
        self.what = what

    def __reduce__(self) -> tuple[Any, ...]:
        """Copied and pickled from what it was built with, not from its message."""
        return (type(self), (self.what,), self.__dict__)


def _misplaced(font: TTFont) -> str | None:
    """What is wrong with where a face says its outlines are, if anything is.

    By the rule of the table they are read from, once for the face: every glyph it says it
    has has a place, and the places run forwards to no further than the outlines do. A glyph
    whose place is empty is one the font itself leaves blank, as a space is.

    A `CFF ` face needs no such look: that table names its own glyphs, so a letter past the
    last of them is one the face does not have, and is refused as it is opened.
    """
    if "CFF2" in font:
        cff: Any = font["CFF2"]
        maxp: Any = font["maxp"]
        # The outlines themselves: under fontTools 4.62 its names are the glyphs the face says
        # it has, one for each whether drawn or not.
        drawn = len(cff.cff[0].CharStrings.charStringsIndex)
        if drawn >= maxp.numGlyphs:
            return None
        return f"its `CFF2` table draws only {drawn:,} of its {maxp.numGlyphs:,} glyphs"
    if "CFF " in font:
        return None
    # The extended tables where fontTools reads them, as it draws from them first.
    extended = "GLYF" in font and getTableClass("GLYF") is not DefaultTable
    index, outlines, counted = ("LOCA", "GLYF", "MAXP") if extended else ("loca", "glyf", "maxp")
    if any(tag not in font for tag in (index, outlines, counted)):
        return None
    return _misplaced_by(font, index, outlines, counted)


def _misplaced_by(font: TTFont, index: str, outlines: str, counted: str) -> str | None:
    """What is wrong with a table of places, against the outlines and the glyphs it is for."""
    head: Any = font["head"]
    said: Any = font[counted]
    glyphs: int = said.numGlyphs
    kind, size = ("I", 4) if head.indexToLocFormat else ("H", 2)
    data = font.getTableData(index)
    # One place for each glyph, and where the last one ends.
    held = max(len(data) // size - 1, 0)
    if held > glyphs + MAX_SPARE_PLACES:
        raise TooLargeError(
            f"its `{index}` table has more than {MAX_SPARE_PLACES:,} places to spare"
        )
    if held < glyphs:
        return f"its `{index}` table places only {held:,} of its {glyphs:,} glyphs"
    places = struct.unpack_from(f">{glyphs + 1}{kind}", data)
    for glyph, (start, end) in enumerate(itertools.pairwise(places)):
        if end < start:
            return f"its `{index}` table runs backwards at glyph {glyph:,}"
    # A short place is half of where the outline is.
    if places[-1] * (4 // size) > len(font.getTableData(outlines)):
        return f"its `{index}` table points past the end of its `{outlines}` table"
    return None


class _Size(NamedTuple):
    """What one glyph expands to."""

    #: Its points and parts, or its charstring's numbers and operators.
    work: int
    #: How deep its parts go.
    height: int
    #: What it counts against the face's budget.
    charge: int


class _Expansion:
    """What each glyph of one face expands to, counted without drawing it.

    fontTools follows a glyph's parts and subroutines each time it meets them, so a file of
    two kilobytes whose forty levels each name the next twice is a million million parts.
    Parts are counted once each and remembered; subroutines are run for their length alone.
    Either stops as soon as it is past the bound, however much is left to expand.
    """

    def __init__(self, font: TTFont) -> None:
        self._font = font
        #: What each glyph looked at expands to.
        self._parts: dict[str, _Size] = {}

    def check(self, name: str) -> int:
        """What a glyph counts against the face's budget, refusing one past the bounds.

        Raises:
            TooLargeError: It is past them. A glyph fontTools cannot read raises what it raises.
        """
        return self._glyph(name, 0).charge

    def _glyph(self, name: str, level: int) -> _Size:
        """What a glyph expands to, met `level` parts below the glyph being checked."""
        known = self._parts.get(name)
        if known is None:
            _within(0, level)
            known = self._outline(name, level)
            self._parts[name] = known
        _within(known.work, level + known.height)
        return known

    def _outline(self, name: str, level: int) -> _Size:
        """A glyph of the outline table `getGlyphSet` draws from: CFF2, CFF, then TrueType."""
        for tag in ("CFF2", "CFF "):
            if tag in self._font:
                return self._charstring(tag, name, level)
        # fontTools reads the extended `GLYF` from 4.68 and draws it first. An older one
        # hands back its bytes and draws `glyf`, so that is what is measured.
        glyphs: Any = self._font.get("GLYF")
        if glyphs is None or type(glyphs) is DefaultTable:
            glyphs = self._font["glyf"]
        glyph = glyphs[name]
        if glyph.isComposite():
            total = _Size(0, 0, 0)
            for part in glyph.components:
                total = _with(total, self._glyph(part.glyphName, level + 1), level)
            return total
        if glyph.numberOfContours <= 0:
            return _Size(0, 0, 0)
        ends = [-1, *glyph.endPtsOfContours]
        contours = [end - before for before, end in itertools.pairwise(ends)]
        if max(contours) > MAX_CONTOUR_POINTS:
            raise TooLargeError(
                f"one contour of a glyph of it has more than {MAX_CONTOUR_POINTS:,} points"
            )
        points = len(glyph.coordinates)
        return _Size(points, 0, points + sum(held**2 for held in contours) // _CONTOUR)

    def _charstring(self, tag: str, name: str, level: int) -> _Size:
        """A charstring run for its length, and the glyphs `seac` accents are made of."""
        table: Any = self._font[tag]
        charstring = table.cff[0].CharStrings[name]
        run = _Measured(charstring)
        run.execute(charstring)
        total = _Size(run.work, 0, run.work)
        for part in run.accents.names:
            total = _with(total, self._glyph(part, level + 1), level)
        return total


def _with(total: _Size, part: _Size, level: int) -> _Size:
    """A glyph's size with one more part, refused as soon as it is past the bounds."""
    grown = _Size(
        total.work + 1 + part.work,
        max(total.height, part.height + 1),
        total.charge + 1 + part.charge,
    )
    _within(grown.work, level)
    return grown


def _within(work: int, level: int) -> None:
    """Refuse work, or a depth, past the bounds."""
    if work > MAX_GLYPH_WORK or level > MAX_GLYPH_NESTING:
        raise TooLargeError(
            f"a glyph of it expands to more than {MAX_GLYPH_WORK:,} points and parts, "
            f"or nests more than {MAX_GLYPH_NESTING} deep"
        )


class _Accents(NullPen):
    """Draws nothing, and keeps the glyphs `endchar` names as a base and its accent."""

    def __init__(self) -> None:
        self.names: list[str] = []

    def addComponent(self, glyphName: str, transformation: Any) -> None:  # noqa: ANN401, N802, N803 -- fontTools' signature
        self.names.append(glyphName)


class _Measured(T2OutlineExtractor):
    """Runs a charstring and its subroutines to count them.

    fontTools' own drawing interpreter, so that what is counted is what is drawn: the same
    operators, the same stack and every `endchar`. It runs at the face's default location,
    where Scenet draws: only a `VARC` component draws elsewhere, reading `blend` another
    way, and a face with that table is refused.
    """

    def __init__(self, charstring: Any) -> None:  # noqa: ANN401 -- fontTools builds these dynamically
        self.accents = _Accents()
        private = charstring.private
        super().__init__(
            self.accents,
            getattr(private, "Subrs", []),
            charstring.globalSubrs,
            private.nominalWidthX,
            private.defaultWidthX,
            private,
        )
        self.work = 0
        #: What the charstrings still running are at least, by their length.
        self.running = 0

    def execute(self, charString: Any) -> None:  # noqa: ANN401, N803 -- fontTools' signature
        # A number or an operator is at most eight bytes, a hint mask included, so a
        # charstring too long for the bound is refused before a byte of it is read.
        size = (
            len(charString.bytecode) // 8
            if charString.needsDecompilation()
            else len(charString.program)
        )
        # The charstring itself, then one level for each subroutine called inside another.
        _within(self.work + self.running + size, len(self.callingStack))
        self.running += size
        super().execute(charString)
        self.running -= size
        self.work += 1 + len(charString.program)
        _within(self.work, 0)


class FontMetrics:
    """Advance widths and pair kerning, read straight from the font's own tables.

    Kerning is applied, in measurement and in the outlines alike. It used to be ignored,
    because SVG renderers do not agree on whether to kern `<text>`, and a measurement the
    renderer will not reproduce is worse than a slightly generous one. That holds for
    the SVG's `--live-text` and not for the default: outlines are positioned here, glyph by
    glyph, so no renderer has a say and every pair adjustment is reproduced exactly. So is
    the print PDF's live text, whose glyphs are placed here too.

    Attributes:
        path: The file it was read from, or the path a document wrote for bytes it was
            handed. Used to open it and nothing else: no path reaches any output.
        sha256: The digest of the file's bytes, which is what Panel Core names a face by.
        family: The family name from the font's `name` table. A font with none is called by
            the first twelve characters of its digest, never by its file's name: a font is
            its bytes, and the same bytes must be named alike whichever document, path or
            earlier compile in the process they were read through.
        style: The style within the family: `Regular`, `Italic`, `Bold Italic`.

    Pairs come from the GPOS `kern` feature, or from a legacy `kern` table in a font that
    has no GPOS kerning -- read with fontTools rather than shaped with HarfBuzz, which
    Pyodide does not ship. HarfBuzz is the test oracle instead. Only pair adjustments are
    applied: no ligatures, no contextual alternates, no mark positioning, which is all a
    Latin line of lettering needs and all that measurement can promise to reproduce.

    Internal: the solver's measuring class. A font is handed to a compile as an opaque
    :class:`Font <scenet.lettering.Font>`, which holds one of these.

    Example:
        >>> from scenet.solve.text import DEFAULT_FONT_PATH, FontMetrics
        >>> font = FontMetrics(DEFAULT_FONT_PATH)
        >>> font.family
        'Comic Neue'

    See Also:
        :class:`Font <scenet.lettering.Font>`, the font a compile is given.
        :class:`FontSpec <scenet.ir.FontSpec>`, a font a document declares instead.
    """

    def __init__(self, path: Path = DEFAULT_FONT_PATH, *, data: bytes | None = None) -> None:
        """Open a font and read the tables needed for measurement.

        Args:
            path: A TrueType or OpenType file. Defaults to the regular face that ships
                inside this package -- never a system font lookup, because determinism
                requires the same metrics everywhere.
            data: The file's bytes, already read -- from beside a document, or sent with
                one. `path` is then only the name it goes by, for a finding about the file: it
                never names the font.

        Raises:
            FileReadError: The file cannot be read: a
                :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
                `FileNotFoundError`, when it is not there.
            MalformedAssetError: The file is not a TrueType or OpenType font, or has no
                usable Unicode character map, so no text could be measured against it at
                all, or it has a `VARC` table, or fewer outlines than glyphs. Also a
                `ValueError`.
        """
        self.path = path
        # Read whole, once. What a font *is* is its bytes: Panel Core names a face by
        # their digest, so a drawing can be refused a file that merely shares a name.
        # It also means no file stays open behind a lazily read font.
        if data is None:
            data = read_file(Path(path), limit=limits.FONT_BYTES, what="a font")
        self.sha256 = self.digest(data)
        self._data = data
        try:
            self._open(data)
        # A file that is not a font can fail inside fontTools in more ways than it
        # documents. Whatever the failure, it is the same answer: this is no font.
        except MalformedAssetError:
            raise
        except Exception as exc:
            raise MalformedAssetError(
                "not a TrueType or OpenType font that can be measured",
                source=Path(path),
                rule="font-file",
            ) from exc
        # Read on first use, then answered pair by pair: expanding every class pair up
        # front would be millions of entries for a font with a full Latin set.
        self._kerning: list[tuple[_PairTable, ...]] | None = None
        #: What the kerning was too large by, once it was: fontTools has read part of the
        #: tables by then, so they are not counted again.
        self._overkerned: str | None = None
        self._reading = _FaceLock()
        # Each drawing is a pure function of the font's bytes, so it is kept on the face it
        # was drawn from, by glyph name: never more than the face has glyphs, however many
        # characters its cmap sends to one. So is each glyph that could not be drawn.
        self._outlines: dict[str, str] = {}
        self._pdf_paths: dict[str, str] = {}
        self._undrawable: dict[str, str | None] = {}
        self._expansion = _Expansion(self._font)
        self._kerned: dict[tuple[str, str], int] = {}
        # By glyph name, never by character: a cmap can send every code point there is to
        # one glyph, and a face is kept across documents.
        self._present: dict[str, bool] = {}
        self.family = _name(self._font, FAMILY_NAME) or self.sha256[:ANONYMOUS_FAMILY_DIGITS]
        self.style = _name(self._font, STYLE_NAME) or "Regular"

    def _open(self, data: bytes) -> None:
        """Parse the font and read the tables every measurement needs."""
        try:
            _refuse_unpacked(data)
        except TooLargeError as exc:
            raise self._too_large(exc.what) from exc
        self._font = TTFont(io.BytesIO(data), lazy=True)
        if "VARC" in self._font:
            raise VariableCompositesError(source=Path(self.path))
        if (
            "GLYF" in self._font
            and getTableClass("GLYF") is DefaultTable
            and not any(tag in self._font for tag in ("glyf", "CFF ", "CFF2"))
        ):
            raise ExtendedOutlinesError(source=Path(self.path))
        try:
            _refuse_overfull(self._font)
        except TooLargeError as exc:
            raise self._too_large(exc.what) from exc
        # fontTools builds table objects dynamically, so `unitsPerEm` exists at runtime
        # but not in any stub. Both checkers are told, each in its own dialect.
        head = self._font["head"]
        self._units_per_em: float = head.unitsPerEm  # ty: ignore[missing-attribute]  # pyright: ignore[reportAttributeAccessIssue]
        # A font with no usable Unicode cmap cannot be measured against text at all,
        # so this is worth failing on loudly rather than limping along with no glyphs.
        # fontTools raises KeyError for a font with no `cmap` table at all, rather than
        # returning None, so that case is asked about first.
        cmap = self._font.getBestCmap() if "cmap" in self._font else None
        if cmap is None:
            raise MalformedAssetError(
                "font has no usable Unicode character map", source=self.path, rule="font-file"
            )
        self._cmap: dict[int, str] = cmap
        self._widths: dict[str, int] = {
            name: advance for name, (advance, _lsb) in self._font["hmtx"].metrics.items()
        }
        self._missing = self._widths.get(".notdef", 0)
        try:
            misplaced = _misplaced(self._font)
        except TooLargeError as exc:
            raise self._too_large(exc.what) from exc
        if misplaced is not None:
            raise DamagedOutlinesError(misplaced, source=Path(self.path))
        # fontTools fills this map in place when first asked for it, and `has` would take a
        # glyph another thread has not come to yet for one the face lacks.
        self._font.getReverseGlyphMap()

    @property
    def extent(self) -> tuple[float, float]:
        """How far the face reaches above and below the baseline, in em units.

        The `hhea` ascender and descender, both as positive distances: what a line of
        this face can occupy, which is what a sound effect's footprint is built from.
        """
        table: Any = self._font["hhea"]
        return table.ascent / self._units_per_em, -table.descent / self._units_per_em

    def probe(self) -> None:
        """Read now what is otherwise read on first use: its kerning and its outlines.

        fontTools reads a table, and a glyph, when it is first asked for, so a file that
        opens can still fail half way through a compile -- or a render, long after its
        check was clean. An author's face is probed when it is read, so that a file that is
        not a font is the `font-file` finding at the face it names, and the shipped faces
        are not paid for. What the probe does not reach is refused when it is, as
        :exc:`MalformedAssetError <scenet.errors.MalformedAssetError>`.

        Raises:
            MalformedAssetError: A table or a glyph cannot be read.
        """
        lookups = self._lookups()
        try:
            with self._reading:
                for lookup in lookups:
                    for subtable in lookup:
                        subtable.read()
        except Exception as exc:
            raise self._unreadable("kerning") from exc
        # Every letter of the probe is counted before the first is drawn.
        self._count(_PROBED)
        self.glyph_outlines(_PROBED)

    def _lookups(self) -> list[tuple["_PairTable", ...]]:
        """The kerning lookups, read on first use: GPOS, or else a legacy `kern` table.

        Indexed once into tables of this module's own. A class-pair subtable reads a row of
        the font when a pair first needs it, which can fail as reading the lookups can:
        :meth:`_pair` refuses the font the same way.
        """
        if self._kerning is None:
            with self._reading:
                if self._kerning is None:  # another thread may have read it meanwhile
                    if self._overkerned is not None:
                        raise self._too_large(self._overkerned)
                    work = _KerningWork()
                    try:
                        self._kerning = _gpos_kerning(self._font, work) or _legacy_kerning(
                            self._font, work
                        )
                    except TooLargeError as exc:
                        self._overkerned = exc.what
                        raise self._too_large(exc.what) from exc
                    except Exception as exc:
                        raise self._unreadable("kerning") from exc
        return self._kerning

    def _unreadable(self, part: str) -> MalformedAssetError:
        return MalformedAssetError(
            f"not a TrueType or OpenType font that can be drawn: its {part} cannot be read",
            source=Path(self.path),
            rule="font-file",
        )

    @staticmethod
    def digest(data: bytes) -> str:
        """What a font file is known by: the SHA-256 of its bytes, in hex."""
        return hashlib.sha256(data).hexdigest()

    @property
    def data(self) -> bytes:
        """The font file's bytes, as they were read: what print embeds for live text."""
        return self._data

    @property
    def units_per_em(self) -> float:
        """The font's design grid size, from its `head` table."""
        return self._units_per_em

    def has(self, character: str) -> bool:
        """Whether the face has a glyph for a character: one it draws, not `.notdef`.

        The one test of presence, which measuring, drawing, print and the `missing-glyph`
        check all ask: the character maps to a glyph, and that glyph is not glyph 0.

        Example:
            >>> from scenet.solve.text import load_metrics
            >>> load_metrics().has("A"), load_metrics().has("\u6f22")
            (True, False)
        """
        # `""` is what a mark drawn with its letter is drawn as: nothing.
        name = self._cmap.get(ord(character)) if character else None
        if name is None:
            return False
        known = self._present.get(name)
        if known is not None:
            return known
        try:
            found = bool(self._font.getReverseGlyphMap().get(name))
        except Exception as exc:
            raise self._unreadable("glyph order") from exc
        self._present[name] = found
        return found

    def letters(self, text: str) -> tuple[str, ...]:
        r"""What each character of a text is drawn as: itself, but for a mark its letter takes.

        `é` may be written as one character or as `e` and U+0301. The two are the same text,
        and the face draws the first as one glyph, its accent where the designer put it. So a
        letter and the marks after it are drawn as the one letter they make, when the face
        has it: that letter in the letter's place, and `""`, nothing, in each mark's. As many
        marks are taken as the face has a letter for; any other stays a character of its own.

        The one answer to what is drawn, which measuring, drawing, print and the
        `missing-glyph` check all ask. The text itself is left as it was written.

        Args:
            text: The characters, all in this face.

        Returns:
            One entry for each character of `text`.

        Example:
            >>> from scenet.solve.text import load_metrics
            >>> load_metrics().letters("Cafe\u0301!")
            ('C', 'a', 'f', '\xe9', '', '!')
        """
        letters = list(text)
        if not text or max(text) < _FIRST_MARK:
            return tuple(letters)
        start = 0
        while start < len(text):
            end = start + 1
            while end < len(text) and _UNICODE.combining(text[end]):
                end += 1
            if end - start > 1:
                letters[start], taken = self._composed(text[start:end])
                for index in taken:
                    letters[start + index] = ""
            start = end
        return tuple(letters)

    def _composed(self, cluster: str) -> tuple[str, tuple[int, ...]]:
        """The letter of this face that takes the most of the marks written after a letter.

        Marks on different sides of a letter may be written in either order, so they are
        tried in Unicode's canonical one; a mark never passes another on its own side.

        Returns:
            The letter, and where the marks it takes are in `cluster`.
        """
        # Every letter reached: the marks it took, and the side of the last one it left.
        reached: dict[str, tuple[tuple[int, ...], int]] = {cluster[0]: ((), 0)}
        for index in sorted(
            range(1, len(cluster)), key=lambda index: _UNICODE.combining(cluster[index])
        ):
            side = _UNICODE.combining(cluster[index])
            for letter, (taken, left) in list(reached.items()):
                made = None if left == side else _made_of(letter, cluster[index])
                reached[letter] = (taken, side)
                if made is not None:
                    reached.setdefault(made, ((*taken, index), left))
        return max(
            (
                (letter, taken)
                for letter, (taken, _) in reached.items()
                if not taken or self.has(letter)
            ),
            key=lambda found: len(found[1]),
        )

    def _raw_advance(self, character: str) -> int:
        if self.has(character):
            return self._widths.get(self._cmap[ord(character)], self._missing)
        # A joiner or a selector the face lacks is drawn as nothing, so it takes no room; a
        # space it lacks is as wide as its own word space.
        if ignorable(character):
            return 0
        if is_space(character) and character != " " and self.has(" "):
            return self._widths.get(self._cmap[ord(" ")], self._missing)
        return self._missing

    def _pair(self, left: str, right: str) -> int:
        """The kerning between two glyphs, in font units: each lookup's first answer, summed."""
        known = self._kerned.get((left, right))
        if known is not None:
            return known
        total = 0
        lookups = self._lookups()
        try:
            with self._reading:  # a subtable may read a row of the font to answer
                for lookup in lookups:
                    for subtable in lookup:
                        value = subtable.adjust(left, right)
                        if value is not None:
                            total += value
                            break
                # Under the lock, so that threads cannot pass the cap together. Nothing is
                # let go to make room: what is kept only spares a look-up.
                if len(self._kerned) < MAX_KERNED_PAIRS:
                    self._kerned[(left, right)] = total
        except Exception as exc:
            raise self._unreadable("kerning") from exc
        return total

    def advance(self, character: str) -> float:
        """Advance width of one character, in em units, before any kerning."""
        return self._raw_advance(character) / self._units_per_em

    def kerning(self, left: str, right: str) -> float:
        """The adjustment between two neighbouring characters, in em units.

        Negative tightens. Zero for a pair the font does not kern, and for a character the
        font has no glyph for.

        Example:
            >>> from scenet.solve.text import load_metrics
            >>> load_metrics().kerning("A", "V") < 0
            True
        """
        first, second = self._cmap.get(ord(left)), self._cmap.get(ord(right))
        if first is None or second is None:
            return 0.0
        return self._pair(first, second) / self._units_per_em

    def step(self, character: str, following: str | None = None) -> float:
        """How far one character moves the pen, in em units.

        Its advance, plus the kerning between it and the character after it, summed in
        font units before dividing -- so a pair the font does not kern steps exactly as
        far as its advance.

        Args:
            character: The character being set.
            following: The one after it in the same face, or `None` at the end of a run.

        Returns:
            The distance to the next character's origin.
        """
        raw = self._raw_advance(character)
        if following is not None:
            first, second = self._cmap.get(ord(character)), self._cmap.get(ord(following))
            if first is not None and second is not None:
                raw += self._pair(first, second)
        return raw / self._units_per_em

    def steps(self, text: str) -> list[float]:
        """How far each character of a text moves the pen, in em units.

        The :meth:`step` of what it is drawn as, kerned to the next one drawn. A mark drawn
        with its letter moves it by nothing: the letter has moved it already.

        Args:
            text: The characters, all in this face.

        Returns:
            One distance for each character of `text`.
        """
        steps: list[float] = []
        following: str | None = None
        for letter in reversed(self.letters(text)):
            if letter:
                steps.append(self.step(letter, following))
                following = letter
            else:
                steps.append(0.0)
        steps.reverse()
        return steps

    def measure(self, text: str, font_size: float) -> float:
        """Width of a string set at a given size, kerned.

        Args:
            text: The string to measure. Not wrapped; measured as one run.
            font_size: Type size in panel units.

        Returns:
            Width in panel units -- the sum of every character's `step`, which is exactly
            how far the outlines advance when they are drawn.

        Example:
            >>> from scenet.solve.text import load_metrics
            >>> metrics = load_metrics()
            >>> metrics.measure("mm", 100) > metrics.measure("ii", 100)
            True
        """
        return sum(self.steps(text)) * font_size

    def line_height(self, font_size: float) -> float:
        """Baseline-to-baseline distance for a given type size.

        Args:
            font_size: Type size in panel units.

        Returns:
            `font_size * LINE_HEIGHT_FACTOR`. A fixed multiple rather than the font's
            own ascent-plus-descent, because comics lettering is set to a chosen
            leading rather than to whatever the typeface suggests.
        """
        return font_size * LINE_HEIGHT_FACTOR

    def glyph_outlines(self, text: str) -> list[tuple[str, float]]:
        """Each character's outline as SVG path data, with its `step` in em units.

        The step is the advance plus the kerning to the next character, so the outlines
        advance by exactly what `measure` summed. A mark drawn with its letter has no
        outline of its own, and a step of nothing.

        Converting lettering to outlines rather than emitting `<text>` is what makes
        the output genuinely self-contained: no font to embed, no font to be missing,
        and the rendered shapes are by construction the ones that were measured. The
        cost is that the text is no longer selectable, which is why `--live-text`
        exists -- in the print PDF with the face embedded, so exactly.
        """
        return [
            (self.outline(letter), step)
            for letter, step in zip(self.letters(text), self.steps(text), strict=True)
        ]

    def outline(self, character: str) -> str:
        """A character's outline as SVG path data, in font units, y up: a look-up, nothing more.

        What a renderer draws from once Panel Core has said where each letter goes. It
        reads no advance and no kerning, so it cannot move a letter.

        A glyph is drawn the first time its face is asked for it, then looked up: lettering
        asks for the same few thousands of times. What is kept is kept by glyph, so it never
        outgrows the face's glyphs; a character the face lacks is answered and not kept.

        Returns:
            Path data, or `""` for a character the face has no outline for.

        Raises:
            MalformedAssetError: The glyph cannot be drawn: each time it is asked for.
        """
        return self._drawing(character, self._outlines, _svg_path)

    def glyph_id(self, character: str) -> int | None:
        """The id of the glyph a character is drawn with, or `None` for one the face lacks.

        What print letters live text by: a face goes into the PDF with its glyphs at
        their own ids, so the code for a glyph is its id.
        """
        if not self.has(character):
            return None
        return self._font.getReverseGlyphMap()[self._cmap[ord(character)]]

    def glyph_pdf_path(self, character: str) -> str:
        """A character's outline as PDF path operators, in font units, y up.

        The same outline :meth:`glyph_outlines` writes for SVG, drawn from the same glyph
        set -- so a composite glyph, an accented letter, is decomposed the same way -- for
        the print emitter. PDF has only cubic curves, so a TrueType outline's
        quadratics are written as the cubics that draw exactly the same curves.

        Returns:
            `m`, `l`, `c` and `h` operators, or `""` for a character with no outline.

        Raises:
            MalformedAssetError: The glyph cannot be drawn: each time it is asked for.
        """
        return self._drawing(character, self._pdf_paths, _pdf_path)

    def refuse_unbounded(self, characters: str) -> None:
        """Refuse the face if the glyphs these characters are set with are past its bounds.

        Each glyph is counted, without drawing it, and together against the face's budget.
        `.notdef` goes into every subset print makes, so it is counted too. This is what
        print asks before a face's glyphs go into a PDF, where nothing draws them:
        fontTools' subsetter runs every subroutine of a CFF glyph.

        Raises:
            MalformedAssetError: A glyph or the face is past a bound, or a glyph cannot
                be read.
        """
        self._count(characters, notdef=True)

    def unbounded(
        self, characters: str, *, notdef: bool = False
    ) -> tuple[str, MalformedAssetError] | None:
        """Why the glyphs of these characters are past the face's bounds, if they are.

        Each glyph is counted, without drawing it, in the order its character is first
        given, `.notdef` last, and no further than past the face's budget.

        Returns:
            `None` within the bounds. Else the refusal, and the character refused by itself:
            `""` when it is `.notdef`, or what the glyphs add up to.
        """
        total = 0
        character = ""
        with self._reading:
            try:
                named: dict[str, str] = {}
                for each in characters:
                    if self.has(each):
                        named.setdefault(self._cmap[ord(each)], each)
                if notdef:
                    named.setdefault(self._font.getGlyphOrder()[0], "")
                for name, first in named.items():
                    character = first  # what a refusal from here on is of
                    total += self._expansion.check(name)
                    if total > MAX_FACE_WORK:
                        break
            except TooLargeError as exc:
                return character, self._too_large(exc.what)
            except Exception:
                return character, self._unreadable("outlines")
        if total > MAX_FACE_WORK:
            return "", self._too_large(
                f"its letters add up to more than {MAX_FACE_WORK:,} points and parts"
            )
        return None

    def _count(self, characters: str, *, notdef: bool = False) -> None:
        found = self.unbounded(characters, notdef=notdef)
        if found is not None:
            raise found[1]

    def _too_large(self, what: str) -> TooLargeError:
        return TooLargeError(what, source=Path(self.path))

    def _drawing(self, character: str, kept: dict[str, str], draw: "_Draw") -> str:
        """A character's glyph as `draw` writes it, drawn once and then kept by glyph name.

        A glyph is counted before it is drawn: see :class:`_Expansion`.

        fontTools fails on a damaged glyph once and then hands back a drawing of whatever it
        read, so a glyph that could not be drawn is remembered and refused each time,
        whichever way it is asked for.
        """
        try:
            if not self.has(character):
                return ""
        except Exception as exc:
            raise self._unreadable("outlines") from exc
        name = self._cmap[ord(character)]
        found = kept.get(name)
        if found is not None:
            return found
        with self._reading:
            if name in self._undrawable:
                raise self._refusal(self._undrawable[name])
            try:
                self._expansion.check(name)
                path = draw(self._font.getGlyphSet(), name)
            except Exception as exc:
                what = exc.what if isinstance(exc, TooLargeError) else None
                self._undrawable[name] = what
                raise self._refusal(what) from exc
        kept[name] = path
        return path

    def _refusal(self, too_large: str | None) -> MalformedAssetError:
        """The refusal of a glyph: that it is too large, or that it cannot be read."""
        return self._unreadable("outlines") if too_large is None else self._too_large(too_large)


class _Draw(Protocol):
    def __call__(self, glyph_set: Any, name: str) -> str: ...  # noqa: ANN401 -- fontTools builds glyph sets dynamically


def _svg_path(glyph_set: Any, name: str) -> str:  # noqa: ANN401 -- fontTools builds glyph sets dynamically
    """A glyph as SVG path data, in font units, y up."""
    pen = SVGPathPen(glyph_set)
    glyph_set[name].draw(pen)
    return pen.getCommands()


def _pdf_path(glyph_set: Any, name: str) -> str:  # noqa: ANN401 -- fontTools builds glyph sets dynamically
    """A glyph as PDF path operators, in font units, y up."""
    pen = _PdfPen(glyph_set)
    glyph_set[name].draw(pen)
    return " ".join(pen.parts)


#: What :meth:`FontMetrics.probe` draws: the letters, figures and marks of most lettering.
_PROBED = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    ".,;:!?'\"-()&*/ \u2014\u2026\u2019"
)


class _PdfPen(BasePen):
    """Writes an outline as PDF path operators; fontTools turns quadratics into cubics."""

    def __init__(self, glyph_set: object) -> None:
        super().__init__(glyph_set)  # pyright: ignore[reportArgumentType]
        self.parts: list[str] = []

    def _moveTo(self, pt: tuple[float, float]) -> None:  # noqa: N802 -- fontTools' name
        self.parts.append(f"{_number(pt[0])} {_number(pt[1])} m")

    def _lineTo(self, pt: tuple[float, float]) -> None:  # noqa: N802 -- fontTools' name
        self.parts.append(f"{_number(pt[0])} {_number(pt[1])} l")

    def _curveToOne(  # noqa: N802 -- fontTools' name
        self, pt1: tuple[float, float], pt2: tuple[float, float], pt3: tuple[float, float]
    ) -> None:
        points = " ".join(f"{_number(x)} {_number(y)}" for x, y in (pt1, pt2, pt3))
        self.parts.append(f"{points} c")

    def _closePath(self) -> None:  # noqa: N802 -- fontTools' name
        self.parts.append("h")


def _number(value: float) -> str:
    """A coordinate at a hundredth of a font unit, as the emitters write every number."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


@functools.lru_cache(maxsize=8)
def load_metrics(path: str | None = None) -> FontMetrics:
    """Cached metrics. Parsing a 300 KB font per balloon would be absurd."""
    return FontMetrics(Path(path) if path else DEFAULT_FONT_PATH)


@dataclass(frozen=True, slots=True)
class Typeface:
    """A lettering family: one font file per face.

    A face left as `None` is the shipped one, loaded only when something is set in it --
    a panel with no emphasis never opens the bold italic file.

    Attributes:
        regular: Dialogue, and `spoken` captions.
        italic: Every other caption kind.
        bold_italic: Emphasis, in either.
        display: Sound effects. Bangers when not given, whatever the other faces are.

    Example:
        >>> from scenet.ir import Face
        >>> from scenet.solve.text import Typeface
        >>> Typeface().face(Face.BOLD_ITALIC).path.name
        'ComicNeue-BoldItalic.ttf'
    """

    regular: FontMetrics | None = None
    italic: FontMetrics | None = None
    bold_italic: FontMetrics | None = None
    display: FontMetrics | None = None

    def face(self, face: Face) -> FontMetrics:
        """The metrics for one face of the family."""
        chosen = {
            Face.REGULAR: self.regular,
            Face.ITALIC: self.italic,
            Face.BOLD_ITALIC: self.bold_italic,
            Face.DISPLAY: self.display,
        }[face]
        if chosen is not None:
            return chosen
        # The regular face goes through the cache key every caller has always used.
        return load_metrics(None if face is Face.REGULAR else str(SHIPPED_FACES[face]))

    def letters(self, text: Styled) -> tuple[str, ...]:
        """What each character is drawn as, in its own face: see :meth:`FontMetrics.letters`.

        A mark is taken by a letter of its own face only: two faces are two fonts.
        """
        return tuple(letter for run, face in text.runs for letter in self.face(face).letters(run))

    def steps(self, text: Styled) -> list[float]:
        """How far each character moves the pen, in em units, each in its own face.

        Kerned within a face and never across a change of face: two faces are two fonts,
        and a pair adjustment belongs to one font's pairs.
        """
        return [step for run, face in text.runs for step in self.face(face).steps(run)]

    def measure(self, text: Styled, font_size: float) -> float:
        """Width of styled text, each character measured in its own face.

        The same sum, in the same order, as
        :meth:`FontMetrics.measure <scenet.solve.text.FontMetrics.measure>`, so text in one
        face measures to the last bit exactly as the plain string does.
        """
        return sum(self.steps(text)) * font_size


def former_typeface() -> Typeface:
    """The family a document that named no font was lettered in up to 0.17: Source Sans Pro.

    For what was drawn then and does not say in what: a Core of format 1 names no face.

    Example:
        >>> from scenet.ir import Face
        >>> from scenet.solve.text import former_typeface
        >>> former_typeface().face(Face.REGULAR).family
        'Source Sans Pro'
    """
    return Typeface(
        regular=load_metrics(str(FORMER_FACES[Face.REGULAR])),
        italic=load_metrics(str(FORMER_FACES[Face.ITALIC])),
        bold_italic=load_metrics(str(FORMER_FACES[Face.BOLD_ITALIC])),
    )


def _words(text: Styled) -> tuple[list[Styled], list[Face]]:
    """Split styled text at whitespace, as `str.split` does.

    Returns:
        The words, and for each break between two of them the face of the space that
        joins them when they share a line: bold italic inside a span that runs across
        words, the line's own face anywhere else.
    """
    words: list[Styled] = []
    gaps: list[Face] = []
    start: int | None = None
    gap = Face.REGULAR
    for index, character in enumerate(text.text):
        if character.isspace():
            if start is not None:
                words.append(text.slice(start, index))
                start = None
                gap = text.faces[index]
        elif start is None:
            if words:
                gaps.append(gap)
            start = index
    if start is not None:
        words.append(text.slice(start, len(text.text)))
    return _keep_marks_with_their_words(words, gaps)


#: A double dash, a dash or an ellipsis standing as a word of its own: `out --`, `... maybe`.
_MARK = re.compile(r"^(?:-{2,}|[\u2013\u2014]+|\.{3,}|\u2026+)$")


def _keep_marks_with_their_words(
    words: list[Styled], gaps: list[Face]
) -> tuple[list[Styled], list[Face]]:
    """Join a dash or an ellipsis written apart to the word it belongs to.

    Blambot: "There should also be no space before or after an ellipsis or double dash".
    A script may still write one apart -- `the lamp is out --` -- and the space is kept
    as written. But it is never a place to break: a mark set at the start of a line, or
    alone on one, reads as a stray. So it joins the word before it, or the word after it
    when it opens the text.
    """
    if len(words) < 2:
        return words, gaps
    joined: list[Styled] = [words[0]]
    joints: list[Face] = []
    for word, gap in zip(words[1:], gaps, strict=True):
        if _MARK.match(word.text) or (len(joined) == 1 and _MARK.match(joined[0].text)):
            joined[-1] = joined[-1] + Styled.of(" ", gap) + word
        else:
            joined.append(word)
            joints.append(gap)
    return joined, joints


def wrap_styled(text: Styled, typeface: Typeface, font_size: float, measure: float) -> list[Styled]:
    """Greedy word wrap of styled text at a given measure.

    Greedy rather than Knuth-Plass: balloons hold a handful of words, where the
    optimal-fit algorithm's advantage vanishes, and greedy is trivially deterministic.

    A single word longer than the measure is left to overflow rather than being
    hyphenated or broken. Breaking a word mid-way in comic lettering looks like a
    mistake, and the balloon widening to fit is the correct outcome.

    Each line is measured in the faces it is set in, so a stressed word is wider here
    exactly as it will be drawn wider -- and can push its neighbour onto the next line.
    Each character's step is looked up once, and a line's width carried on a word at a
    time, so a text is wrapped in time proportional to its length.
    """
    words, gaps = _words(text)
    if not words:
        return []
    runs = _Runs(words, gaps, typeface, font_size)
    spans, _, _ = runs.breaks(measure)
    return [runs.line(start, end) for start, end in spans]


def wrap_to_width(text: str, metrics: FontMetrics, font_size: float, measure: float) -> list[str]:
    """Greedy word wrap of plain text at a given measure; see `wrap_styled`."""
    family = Typeface(regular=metrics)
    return [line.text for line in wrap_styled(Styled.of(text), family, font_size, measure)]


def candidate_measures(words: list[str], metrics: FontMetrics, font_size: float) -> list[float]:
    """Every line measure at which the wrapping can change.

    A line is always some contiguous run of words, so the widths of all such runs are
    exactly the measures worth trying. Anything between two of them produces the same
    break points as the lower one.

    The obvious shortcut -- dividing total width by the desired line count -- looks
    equivalent and is not. For "You forgot your umbrella!" it never proposes the
    measure that fits "You forgot your", so the good two-line break is unreachable and
    the search settles for a ragged three-line block instead. There are as many runs as
    pairs of words, but each is measured from the narrower one before it, not glyph by
    glyph again. `layout_text` itself tries only the measures at which the
    wrapping changes.
    """
    runs = _Runs(
        [Styled.of(word) for word in words],
        [Face.REGULAR] * max(len(words) - 1, 0),
        Typeface(regular=metrics),
        font_size,
    )
    return sorted(set(runs.every_width()))


def _added(total: float, compensation: float, item: float) -> tuple[float, float]:
    """One float added to a running sum exactly as the builtin `sum` adds it.

    `sum` of floats compensates its rounding (Neumaier's improvement on Kahan's method), so
    a width summed some other way can differ from `measure`'s in its last bit, and a line
    that just fits would not. Kept as `sum` keeps it, a run's sum can be carried on a word
    at a time, and still finish bit for bit where `measure` does.
    """
    sum_ = total + item
    if abs(total) >= abs(item):
        compensation += (total - sum_) + item
    else:
        compensation += (item - sum_) + total
    return sum_, compensation


def _summed(total: float, compensation: float) -> float:
    """The running sum's value, as `sum` returns it."""
    return total + compensation if compensation and math.isfinite(compensation) else total


class _Runs:
    """Every run of a text's words, set on one line, and measured as `Typeface.measure` does.

    Each character's step is looked up once, and each run's width carried on from the
    narrower run that starts with the same word, so a run costs what its last word adds to
    it, not what its every glyph does.
    """

    def __init__(
        self, words: Sequence[Styled], gaps: Sequence[Face], typeface: Typeface, font_size: float
    ) -> None:
        self._begins: list[int] = []
        ends: list[int] = []
        text: list[str] = []
        faces: list[Face] = []
        for index, word in enumerate(words):
            if index:
                text.append(" ")
                faces.append(gaps[index - 1])
            self._begins.append(len(faces))
            text.append(word.text)
            faces.extend(word.faces)
            ends.append(len(faces))
        #: Every word on one line, of which each run is a slice.
        self.whole = Styled("".join(text), tuple(faces))
        #: Where each word ends in it.
        self._stops = tuple(ends)
        letters = typeface.letters(self.whole)
        # Where each word's last letter ends: the marks drawn with it move nothing.
        for index, begin in enumerate(self._begins):
            while ends[index] > begin and not letters[ends[index] - 1]:
                ends[index] -= 1
        self._ends = ends
        # As `Typeface.measure` steps each.
        self._ahead = typeface.steps(self.whole)
        # A line's last letter, which nothing follows on the line.
        # An empty word ends a run on the space before it, and a run of it alone is empty.
        self._alone = {
            end - 1: typeface.face(faces[end - 1]).step(letters[end - 1], None)
            for end in ends
            if end
        }
        self._font_size = font_size
        #: By first word: how far its sum has been carried, and the sum up to there.
        self._carried: dict[int, tuple[int, float, float]] = {}
        self._widths: dict[tuple[int, int], float] = {}
        #: By first word: the most words that fit the last measure, their width, and the
        #: width with one more, which did not fit -- infinite when every word did.
        self._fits: dict[int, tuple[int, float, float]] = {}
        self._measure = -math.inf

    def line(self, start: int, end: int) -> Styled:
        """Words `start` up to `end` set on one line, a single space between each."""
        return self.whole.slice(self._begins[start], self._stops[end - 1])

    def every_width(self) -> Iterator[float]:
        """The width of every run, by first word and then by last, as `width` gives each.

        Each first word's sum carried on across the runs it starts, and none of them kept:
        there are as many runs as pairs of words.
        """
        ahead, alone, ends, size = self._ahead, self._alone, self._ends, self._font_size
        for start in range(len(ends)):
            reached, total, compensation = self._begins[start], 0.0, 0.0
            for end in range(start, len(ends)):
                final = ends[end] - 1
                if final < reached:
                    # One empty word: `sum` of no steps, the integer `0`.
                    yield 0 * size
                    continue
                for index in range(reached, final):
                    total, compensation = _added(total, compensation, ahead[index])
                reached = final
                yield _summed(*_added(total, compensation, alone[final])) * size

    def width(self, start: int, end: int) -> float:
        """The width of words `start` up to `end` on one line, as `Typeface.measure` gives it."""
        known = self._widths.get((start, end))
        if known is not None:
            return known
        final = self._ends[end - 1] - 1
        if final < self._begins[start]:
            # One empty word: `sum` of no steps, the integer `0`.
            return 0 * self._font_size
        reached, total, compensation = self._carried.get(start, (self._begins[start], 0.0, 0.0))
        if reached > final:
            # Asked for a narrower run than already carried: summed again from its first word.
            reached, total, compensation = self._begins[start], 0.0, 0.0
        for index in range(reached, final):
            total, compensation = _added(total, compensation, self._ahead[index])
        self._carried[start] = (final, total, compensation)
        width = _summed(*_added(total, compensation, self._alone[final])) * self._font_size
        self._widths[start, end] = width
        return width

    def breaks(self, measure: float) -> tuple[list[tuple[int, int]], list[float], float]:
        """Greedy breaks at a measure, as `(start, end)` spans of words.

        Each line takes words while it is no wider than the measure with the next one, and
        always takes its first: a word wider than the measure overflows on a line of its own.

        Asked for in widening measures, as the search asks, a line that overflowed the last
        measure and still overflows this one costs one comparison: no word that fitted a
        narrower measure is measured again.

        Returns:
            The spans of words, each line's width, and the narrowest measure at which the
            breaks change, which is the width of the narrowest line that overflowed:
            infinite once nothing overflowed, and every word is on one line.
        """
        if measure < self._measure:
            self._fits.clear()
        self._measure = measure
        count = len(self._ends)
        spans: list[tuple[int, int]] = []
        widths: list[float] = []
        overflow = math.inf
        start = 0
        while True:
            fit = self._fits.get(start)
            if fit is None or fit[2] <= measure:
                fit = self._fit(start, measure, fit)
                self._fits[start] = fit
            end, width, wider = fit
            spans.append((start, end))
            widths.append(width)
            if end == count:
                return spans, widths, overflow
            overflow = min(overflow, wider)
            start = end

    def _fit(
        self, start: int, measure: float, fit: tuple[int, float, float] | None
    ) -> tuple[int, float, float]:
        """The most words from `start` that fit a measure, carried on from a narrower one.

        Returns:
            Where the line ends, its width, and its width with the next word, which did not
            fit: infinite when it reaches the last word.
        """
        end, width = (start + 1, self.width(start, start + 1)) if fit is None else fit[:2]
        ahead, alone, ends, size = self._ahead, self._alone, self._ends, self._font_size
        reached, total, compensation = self._carried.get(start, (self._begins[start], 0.0, 0.0))
        wider = math.inf
        while end < len(ends):
            final = ends[end] - 1
            if reached > final:
                reached, total, compensation = self._begins[start], 0.0, 0.0
            # `_added`, inlined: this runs for every glyph of every line tried.
            for index in range(reached, final):
                item = ahead[index]
                sum_ = total + item
                if abs(total) >= abs(item):
                    compensation += (total - sum_) + item
                else:
                    compensation += (item - sum_) + total
                total = sum_
            reached = final
            item = alone[final]
            sum_ = total + item
            if abs(total) >= abs(item):
                last = compensation + ((total - sum_) + item)
            else:
                last = compensation + ((item - sum_) + total)
            wider = (sum_ + last if last and math.isfinite(last) else sum_) * size
            if wider > measure:
                break
            end, width, wider = end + 1, wider, math.inf
        self._carried[start] = (reached, total, compensation)
        return end, width, wider


#: One way of breaking a text: each line's first word and the word after its last, and how
#: wide each line is.
type _Wrapping = tuple[list[tuple[int, int]], list[float]]


def layout_text(
    text: str | Styled,
    *,
    font_size: float,
    metrics: FontMetrics | None = None,
    typeface: Typeface | None = None,
    target_aspect: float = TARGET_ASPECT,
) -> TextBlock:
    """Wrap text into the best-shaped block for a balloon.

    Scored on how close the block comes to the target aspect ratio, plus a penalty per
    line. The penalty is what stops a three-word phrase being split: purely on aspect,
    breaking "I know." into two lines scores marginally better than leaving it alone,
    which is not something any letterer would do.

    Args:
        text: Plain text, set in the regular face, or styled text from `styled`.
        font_size: Type size in panel units.
        metrics: The regular face, in place of the family's.
        typeface: The family to measure in. Defaults to the shipped one.
        target_aspect: The width-to-height ratio the block aims for.

    Returns:
        The best block -- its lines as plain text, and its runs the faces they are set in.
    """
    family = typeface or Typeface()
    if metrics is not None:
        family = replace(family, regular=metrics)
    return next(
        line_breaks(text, font_size=font_size, typeface=family, target_aspect=target_aspect)
    )


def line_breaks(
    text: str | Styled,
    *,
    font_size: float,
    typeface: Typeface,
    target_aspect: float = TARGET_ASPECT,
) -> Iterator[TextBlock]:
    """Every shape worth trying for a text, the best first.

    The first is the one `layout_text` sets. After it comes the best shaped block of each
    other number of lines, best first and at most `OTHER_BREAKS` of them: a crowded panel may
    have room for a wide balloon or a narrow one where it has none for the best shaped.

    Args:
        text: Plain text, set in the regular face, or styled text from `styled`.
        font_size: Type size in panel units.
        typeface: The family to measure in.
        target_aspect: The width-to-height ratio the blocks aim for.

    Yields:
        The blocks, each worked out only when it is asked for.

    Example:
        >>> from scenet.solve.text import Typeface, line_breaks
        >>> for block in line_breaks("We have to go.", font_size=24.0, typeface=Typeface()):
        ...     print(block.lines)
        ('We have to', 'go.')
        ('We have to go.',)
        ('We', 'have to', 'go.')
        ('We', 'have', 'to', 'go.')
    """
    content = Styled.of(text) if isinstance(text, str) else text
    words, gaps = _words(content)
    base = content.faces[0] if content.faces else Face.REGULAR
    line_height = typeface.face(base).line_height(font_size)
    if not words:
        yield TextBlock((), 0.0, 0.0, font_size, line_height, ())
        return

    runs = _Runs(words, gaps, typeface, font_size)
    widest_word = max(runs.width(index, index + 1) for index in range(len(words)))

    def block(
        spans: Sequence[tuple[int, int]], widths: Sequence[float], *, faces: bool
    ) -> TextBlock:
        lines = [runs.line(start, end) for start, end in spans]
        return TextBlock(
            tuple(line.text for line in lines),
            max(widths),
            len(lines) * line_height,
            font_size,
            line_height,
            tuple(widths),
            # The score reads no face: only the block chosen is cut into runs of one.
            tuple(line.runs for line in lines) if faces else (),
        )

    # What was tried, by its number of lines: the measure, and what the block costs.
    tried: dict[int, list[tuple[float, float]]] = {}

    def wrapping_costs() -> Iterator[tuple[_Wrapping, float]]:
        # Every run's width is a measure at which the wrapping may change, and between two
        # of them it cannot: those are the measures worth trying (`candidate_measures`).
        # Tried in order from the widest word up, as the search always did, but only where
        # the wrapping does change -- at the narrowest line that overflowed -- since the same
        # wrapping again is the same block at the same cost, which `cheapest` never takes
        # over the first. An 83-word caption tried 3,858 measures, each wrapped afresh and
        # each line measured glyph by glyph again, and took a minute to letter (#547).
        measure = widest_word
        while True:
            spans, widths, overflow = runs.breaks(measure)
            cost = _shape_score(block(spans, widths, faces=False), target_aspect)
            tried.setdefault(len(spans), []).append((measure, cost))
            yield (spans, widths), cost
            if overflow == math.inf:
                return
            measure = overflow

    best = cheapest(wrapping_costs())
    if best is None:
        # Only reachable when every wrapping scores as no shape at all: a text whose letters
        # have no width. It is set on one line.
        whole = runs.line(0, len(words))
        yield TextBlock(
            (whole.text,),
            widest_word,
            line_height,
            font_size,
            line_height,
            (widest_word,),
            (whole.runs,),
        )
        return
    yield block(*best, faces=True)

    # The others come from what the search noted, and are wrapped again alone: a crowded panel
    # asks for them all, and searching a long text twice is most of what refusing it costs.
    del tried[len(best[0])]
    others = [
        other for found in tried.values() if (other := cheapest((each, each[1]) for each in found))
    ]
    for _ in range(OTHER_BREAKS):
        following = cheapest((each, each[1]) for each in others)
        if following is None:
            return
        others.remove(following)
        spans, widths, _overflow = runs.breaks(following[0])
        yield block(spans, widths, faces=True)


class Shapes:
    """The shapes of a panel's texts, each worked out once however often it is asked for.

    A panel is laid out again when it is full, and part of it when a balloon covers somebody,
    and what a text's lines are depends on neither: only on its words, faces and type size.

    Example:
        >>> from scenet.solve.text import Shapes, Styled, Typeface
        >>> shapes = Shapes(Typeface())
        >>> text = Styled.of("We have to go.")
        >>> next(shapes.of(text, 24.0)) is next(shapes.of(text, 24.0))
        True
    """

    def __init__(self, typeface: Typeface) -> None:
        """None yet, of texts set in this family."""
        self._typeface = typeface
        self._known: dict[tuple[Styled, float], tuple[list[TextBlock], Iterator[TextBlock]]] = {}

    def of(self, text: Styled, font_size: float) -> Iterator[TextBlock]:
        """What `line_breaks` gives for a text at a type size, worked out as it is asked for."""
        known = self._known.get((text, font_size))
        if known is None:
            known = [], line_breaks(text, font_size=font_size, typeface=self._typeface)
            self._known[text, font_size] = known
        found, more = known
        index = 0
        while True:
            if index == len(found):
                block = next(more, None)
                if block is None:
                    return
                found.append(block)
            yield found[index]
            index += 1


def _shape_score(block: TextBlock, target: float) -> float:
    """How poorly a block is shaped. Lower is better.

    Aspect error is measured in log space so that being twice as wide as wanted is
    penalised equally with being half as wide. In linear space the search drifts toward
    tall narrow blocks, because a ratio can fall only to zero but rise without bound.
    """
    if block.height <= 0 or block.width <= 0:
        return math.inf
    aspect_error = abs(math.log(block.aspect / target))
    return (
        aspect_error + LINE_PENALTY * (len(block.lines) - 1) + RAGGEDNESS_WEIGHT * block.raggedness
    )


def balloon_size(block: TextBlock, padding_factor: float = PADDING_FACTOR) -> tuple[float, float]:
    """Outer dimensions of a balloon holding this text block."""
    padding = block.font_size * padding_factor
    return block.width + 2 * padding, block.height + 2 * padding
