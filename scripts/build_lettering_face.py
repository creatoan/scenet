"""Complete Comic Neue: the letters it lacks, added to the ones it has (#389).

Comic Neue draws Western Europe's letters and little more. This writes the three faces Scenet
ships as `src/scenet/fonts/comic-neue/`, each the upstream file with what a comic written in
another language needs:

- **Latin letters with marks** -- `ğ`, `ō`, `ķ`, `ạ` -- are Comic Neue's own letter with its own
  mark, set on the anchor its designers drew for it. A mark below is its mark above, moved.
- **Vietnamese** needs three signs Comic Neue does not draw: the hook, the horn and the second
  of two stacked marks. They come from Playpen Sans, placed on the letter as Playpen places
  them on its own.
- **Greek, Cyrillic** and the Latin letters that are no letter with a mark (`ŋ`, `ə`) are Playpen
  Sans's, at the weight whose strokes are as thick as Comic Neue's, scaled to stand as high.
  They keep Playpen's kerning.
- **Signs**: arrows, hearts, shapes, currencies and the check mark from Shantell Sans, the eighth
  note from Comic Relief.
- **What can be made of those** is: figures over and under the line, fractions, Greek with the
  accents of before 1982, phonetic letters that are another turned or crossed, and the marks
  typed after a letter. `Assembly` does it, so that no character of Source Sans Pro is lost but
  the few that need a drawing of their own, which `tests/alphabets.yaml` lists.

Three characters the published files show wrong are put right, and nothing else upstream drew is
touched: in the italic, the bowl of `ð` is a crescent where the letter has a ring; in the italic
and the bold italic, `¾` is drawn as `¼`; in the regular, the small t with a cedilla (U+0163) is
drawn as a capital.

A letter with a mark takes the kerning of its letter, and room where its mark would lie on the
letter beside it, as upstream's `fî` does. Playpen Sans has no italic, so what is
taken from it for the italic faces is slanted by the 12 degrees Comic Neue's own are.

Nothing is fetched. The sources are committed as published, and each is checked against its
SHA-256 before it is read:

| Source | Version | In |
|---|---|---|
| Comic Neue | 2.003 | `examples/gallery/fonts/`, which the gallery letters in |
| Playpen Sans | 2.000 | `scripts/lettering_sources/playpen-sans/` |
| Shantell Sans | 1.011 | `scripts/lettering_sources/shantell-sans/` |
| Comic Relief | 1.200 | `scripts/lettering_sources/comic-relief/` |

`scripts/lettering_sources/README.md` gives the commit each was published at. All four are
under the SIL Open Font License 1.1, and none declares a Reserved Font Name, so a font made of
them may go by the name of one.

The same bytes come out on every machine and every run: no clock, no hinting, glyphs in the
order of their code, and tables packed by fontTools whatever else is installed.
`tests/test_comic_neue_completed.py` builds the faces and compares them with the committed ones.
A face is named in Panel Core by the digest of its file, so a change here is a new font to every
document already compiled: the file a release shipped keeps shipping beside the new one.

    uv run python scripts/build_lettering_face.py           # write the three files
    uv run python scripts/build_lettering_face.py --check   # exit 1 if one is stale
"""

import argparse
import functools
import hashlib
import io
import math
import sys
import tempfile
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

from fontTools.otlLib.builder import (
    buildAnchor,
    buildLookup,
    buildPairPosClassesSubtable,
    buildValue,
)
from fontTools.pens.basePen import decomposeQuadraticSegment
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple
from fontTools.ttLib.tables.otBase import USE_HARFBUZZ_REPACKER
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "scenet" / "fonts" / "comic-neue"
UPSTREAM = ROOT / "examples" / "gallery" / "fonts"
BORROWED = ROOT / "scripts" / "lettering_sources"

#: Which completion of Comic Neue this is. A new one is a new font, and a new number.
EXTENSION = 1

#: `head.modified`, in seconds since 1904: 2026-12-30, noon UTC. Never the clock.
MODIFIED = 3_881_476_800

#: The slant of a face, by the angle its file gives: the tangent of 12 degrees for the italics.
#: Written out: a mathematics library may round its last digit another way on another machine.
SLANTS = {0.0: 0.0, -12.0: 0.21255656167002213}

#: How far Comic Neue's italics stand to the left of its upright letters slanted from the
#: baseline, so that they lean about their middle and not about their foot.
LEAN = -51


class Source(NamedTuple):
    """An upstream file, and the digest it was read and checked at."""

    path: Path
    sha256: str


SOURCES = {
    "regular": Source(
        UPSTREAM / "ComicNeue-Regular.ttf",
        "a0ee5a37c8b27c4db0700137d928598b1e23b0089e1546a8961909176b779360",
    ),
    "italic": Source(
        UPSTREAM / "ComicNeue-Italic.ttf",
        "e06bfd1552f5c9464c5665733ffd69239b0593885dbb9e059688a5900f78cf98",
    ),
    "bold_italic": Source(
        UPSTREAM / "ComicNeue-BoldItalic.ttf",
        "5c312c2a2fa64eee82f3b87fcfab8f3b12a5e59b043124401d322eb323cfbf16",
    ),
    "playpen": Source(
        BORROWED / "playpen-sans" / "PlaypenSans-wght.ttf",
        "e083f9da8be210e08ea982ab510894641aab37590e70620d6db73f8de881ec4a",
    ),
    "shantell": Source(
        BORROWED / "shantell-sans" / "ShantellSans-BNCE-INFM-SPAC-wght.ttf",
        "d98a7913853f78d71aa0b86daf66b5eddb5a3266c07bfd51ef70632b88c41084",
    ),
    "relief": Source(
        BORROWED / "comic-relief" / "ComicRelief-Regular.ttf",
        "9ef4958ab06385d91f635f83a15569786b243f9d010cfb3f9a5cdda593c7bc22",
    ),
    "relief_bold": Source(
        BORROWED / "comic-relief" / "ComicRelief-Bold.ttf",
        "33aee007212b696afd57d50c901135cd723cd188f7ad98f3a1c572ea64e8f0d5",
    ),
}


class Recipe(NamedTuple):
    """One face: its upstream file, and the weights of the borrowed ones that match it.

    A weight matches when a hyphen, scaled, is as thick as Comic Neue's. Capitals are scaled
    down more than small letters are, to stand as high as Comic Neue's, so they are borrowed a
    little heavier.
    """

    source: str
    small: float
    capital: float
    signs: float
    relief: str
    #: The weights of the small figures and letters, and of the small capitals.
    tiny: float
    low: float


RECIPES = {
    "ComicNeue-Regular.ttf": Recipe("regular", 270, 290, 300, "relief", 490, 400),
    "ComicNeue-Italic.ttf": Recipe("italic", 260, 280, 300, "relief", 450, 380),
    "ComicNeue-BoldItalic.ttf": Recipe("bold_italic", 470, 500, 370, "relief_bold", 800, 690),
}

#: How much heavier than the small figures the still smaller letters of ℠ are, to match those of
#: ™; and the heaviest Playpen Sans is.
SMALLER, HEAVIEST = 150, 800

#: Comic Neue's x-height and cap height, which its three faces share.
X_HEIGHT, CAP_HEIGHT = 487, 670

#: Where a mark below hangs from: its top, under the baseline.
BELOW = -70

#: The room between two marks stacked over a letter.
STACKED = 42

#: The room Comic Neue leaves between a small letter and the mark over it.
MARK_ROOM = 66

#: The room a fraction's bar leaves on each side: it reaches over the figures.
FRACTION_ROOM = -60

#: The least room between a letter and the mark over it.
CLEAR = 20

#: What a horn takes to the right of its letter beside what Playpen Sans gives it, whose
#: letters stand further apart: without it, the horn of `ợ` touches the bar of the `t` of `vượt`.
HORN_ROOM = 54

#: Combining marks, by what they are drawn with.
GRAVE, ACUTE, CIRCUMFLEX, TILDE, MACRON, BREVE = "\u0300\u0301\u0302\u0303\u0304\u0306"
HOOK, HORN, COMMA_ABOVE, COMMA_BELOW, CEDILLA, OGONEK = "\u0309\u031b\u0312\u0326\u0327\u0328"
DOT_BELOW, DOUBLE_GRAVE, ARCH = "\u0323\u030f\u0311"

#: The mark above each mark below is: a dot below is the dot of `i`, lower down.
MOVED_BELOW = {
    DOT_BELOW: "\u0307",
    "\u0324": "\u0308",
    "\u0325": "\u030a",
    "\u032d": CIRCUMFLEX,
    "\u032e": BREVE,
    "\u0330": TILDE,
    "\u0331": MACRON,
}

#: The letters whose cedilla is a comma by custom: Latvian's, Livonian's, and Romanian's t, which
#: Comic Neue's italics draw so.
COMMA_FOR_CEDILLA = "gklnrdtGKLNRDT"

#: What a letter that is no letter with a mark is kerned as.
KERNED_AS = {"ŋ": "n", "Ŋ": "N", "ħ": "h", "Ħ": "H", "ŧ": "t", "Ŧ": "T", "ĸ": "x", "ẞ": "B"}

#: Characters set as others side by side, each drawn by Comic Neue.
SIDE_BY_SIDE = {
    "ĳ": "ij",
    "Ĳ": "IJ",
    "ŀ": "l·",
    "Ŀ": "L·",
    "ŉ": "\u2019n",
    "‼": "!!",
    "⁇": "??",
    "⁈": "?!",
    "⁉": "!?",
    "₧": "Pts",
    "ﬀ": "ff",
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
}

#: Skolt Sami's barred letters, which none of the fonts draws: the letter, and where on it,
#: standing upright, the middle of its bar is.
BARRED = {"ǥ": ("g", (414, -72)), "Ǥ": ("G", (612, 168))}

#: The three quarters of the italics, of their own superior three, fraction bar and four, and
#: where each goes: as published, the three is a one, and the sign reads as one quarter.
THREE_QUARTERS = (("³", 3, 0), ("\u2044", 340, 0), ("⁴", 265, -459))
THREE_QUARTERS_ADVANCE = 705

#: Spaces, in thousandths of the type size, or as wide as another character.
SPACES: dict[str, int | str] = {
    "\ufeff": 0,
    "\u2007": "0",
    "\u2009": 200,
    "\u200b": 0,
    "\u202f": 200,
    "\u2060": 0,
}

#: Characters Comic Neue has under another code.
SAME_AS = {
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "\u2013",
    "\u2015": "\u2014",
    "\u0261": "g",
    "\u02ca": "\u00b4",
    "\u02cb": "`",
}

#: Signs taken from Shantell Sans, and the one from Comic Relief.
SHANTELL_SIGNS = (range(0x2190, 0x2200), range(0x25A0, 0x2600), (0x2661, 0x2665, 0x2713, 0x2714))
RELIEF_SIGNS = (0x266A,)

#: Currencies, letters and signs of a line of text, which lean with an italic: Cyrillic's
#: letters of before 1918 and the rest.
SHANTELL_LETTERS = "\u0462\u0463\u0472\u0473\u0474\u0475₡₤₩₱₲₵\u2113\u212e"

#: What is taken from Playpen Sans where nothing above drew it. Not its pictograms: its skull
#: is a pirate's face and its aeroplane a paper one, which is not what was typed.
PLAYPEN = (
    range(0x00A0, 0x0300),
    range(0x0370, 0x0530),
    range(0x1E00, 0x1F00),
    range(0x2010, 0x2400),
    range(0x2C60, 0x2C80),
)

#: The Latin letters built of a letter and marks.
MARKED = (range(0x00C0, 0x0250), range(0x1E00, 0x1F00))

#: Vietnamese's second marks, which Playpen Sans draws beside or over the first.
SECOND_MARKS = (GRAVE, ACUTE, TILDE, HOOK)

#: What Greek and Cyrillic are kerned with beside their own letters.
BEFORE_A_WORD = "([-\u2013\u2014\u00ab\u201c\u201e\u2018"
AFTER_A_WORD = ".,:;!?\u2026-\u2013\u2014\u00bb\u201d\u2019)]"

#: Small figures and letters over the line, and under it: Comic Neue has 1 to 4 over it.
RAISED = dict(
    zip(
        "⁰⁵⁶⁷⁸⁹\u207d\u207eᵃᵇᶜᵈᵉᶠᵍʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛˣʸᶻ",
        "056789()abcdefgjklmnoprstuvxyz",
        strict=True,
    )
)
LOWERED = dict(zip("₀₁₂₃₄₅₆₇₈₉\u208d\u208eₔ", "0123456789()ə", strict=True))

#: How far under a raised figure the lowered one is.
DROP = 580

FRACTIONS = {
    "⅐": "1/7",
    "⅑": "1/9",
    "⅒": "1/10",
    "⅓": "1/3",
    "⅔": "2/3",
    "⅕": "1/5",
    "⅖": "2/5",
    "⅗": "3/5",
    "⅘": "4/5",
    "⅙": "1/6",
    "⅚": "5/6",
    "⅛": "1/8",
    "⅜": "3/8",
    "⅝": "5/8",
    "⅞": "7/8",
    "↉": "0/3",
}

#: Phonetic letters that are another seen in a mirror, or turned half round, or a capital as
#: small as a small letter.
MIRRORED = {"ɘ": "e", "ɜ": "ɛ", "ʕ": "\u0294", "ˁ": "ˀ", "\u2035": "\u2032"}
TURNED = {"ɒ": "\u0251", "ʍ": "w", "ɹ": "r"}
SMALL_CAPITALS = dict(zip("ɢɴʀʁʏʙʜʟɶ", "GNRRYBHLŒ", strict=True))

#: Letters with a bar across: the letter, and where the middle of the bar is, in parts of the
#: letter's own width and height.
CROSSED = {
    "ƀ": ("b", 0.12, 0.8),
    "Ƀ": ("B", 0.1, 0.5),
    "ɟ": ("ȷ", 0.65, 0.42),
    "ʡ": ("\u0294", 0.5, 0.3),
    "ʢ": ("ʕ", 0.5, 0.3),
}

#: What is made of straight strokes: from where to where each goes, for a mark in sixtieths of
#: the type size about the middle of the mark, and for a bracket in thousandths.
type Strokes = tuple[tuple[float, float, float, float], ...]
STROKES_BELOW: dict[str, Strokes] = {
    "\u0318": ((1, -1, 1, 1), (-1, 0, 1, 0)),
    "\u0319": ((-1, -1, -1, 1), (-1, 0, 1, 0)),
    "\u031d": ((-1, -1, 1, -1), (0, -1, 0, 1)),
    "\u031e": ((-1, 1, 1, 1), (0, -1, 0, 1)),
    "\u031f": ((-1, 0, 1, 0), (0, -1, 0, 1)),
    "\u0320": ((-1, 0, 1, 0),),
    "\u0329": ((0, -1, 0, 1),),
    "\u032a": ((-1, -1, -1, 0.6), (-1, 0.6, 1, 0.6), (1, 0.6, 1, -1)),
    "\u033a": ((-1, 1, -1, -0.6), (-1, -0.6, 1, -0.6), (1, -0.6, 1, 1)),
    "\u033b": ((-1, -1, -1, 1), (-1, 1, 1, 1), (1, 1, 1, -1), (1, -1, -1, -1)),
}
STROKES_ABOVE: dict[str, Strokes] = {
    "\u031a": ((-1, 0.8, 1, 0.8), (1, 0.8, 1, -1)),
    "\u033d": ((-1, -1, 1, 1), (-1, 1, 1, -1)),
}
CORNERS: dict[str, Strokes] = {
    "\u231c": ((90, 330, 90, 700), (90, 700, 250, 700)),
    "\u231d": ((210, 330, 210, 700), (50, 700, 210, 700)),
    "\u231e": ((90, -10, 90, 360), (90, -10, 250, -10)),
    "\u231f": ((210, -10, 210, 360), (50, -10, 210, -10)),
}
HALF_BRACKETS = {"⸢": "\u231c", "⸣": "\u231d", "⸤": "\u231e", "⸥": "\u231f"}

#: Greek's marks: the breathings, the circumflex, and the iota written under a vowel.
SMOOTH, ROUGH, PERISPOMENI, IOTA_BELOW, DIALYTIKA = "\u0313\u0314\u0342\u0345\u0308"

#: Greek with the marks it was written with until 1982, and those marks by themselves: what
#: stands beside and over what.
POLYTONIC = range(0x1F00, 0x2000)

#: The letters of each script that Playpen Sans's kerning is taken for.
GREEK, CYRILLIC = (range(0x0370, 0x0400), POLYTONIC), (range(0x0400, 0x0530),)
GREEK_MARKS = {
    "\u1fbd": SMOOTH,
    "\u1fbf": SMOOTH,
    "\u1fc0": PERISPOMENI,
    "\u1fc1": DIALYTIKA + PERISPOMENI,
    "\u1fcd": SMOOTH + GRAVE,
    "\u1fce": SMOOTH + ACUTE,
    "\u1fcf": SMOOTH + PERISPOMENI,
    "\u1fdd": ROUGH + GRAVE,
    "\u1fde": ROUGH + ACUTE,
    "\u1fdf": ROUGH + PERISPOMENI,
    "\u1fed": DIALYTIKA + GRAVE,
    "\u1ffe": ROUGH,
}

#: Where a mark is kept off the letter beside it: letters, and what stands before and after.
ROOM_FOR_MARKS = (
    ((range(0x41, 0x250), range(0x1E00, 0x1F00)), "'\u2019\u201c([", "'\u2019\u201d!?)]"),
    ((*GREEK,), "\u2019\u201c([", "\u2019\u201d!?)]"),
    ((*CYRILLIC,), "\u2019\u201c([", "\u2019\u201d!?)]"),
)

#: How near two letters are to touch, the steps room is made in, and the height of a band they
#: are measured in: all in thousandths of the type size.
TOUCHING, STEP, BAND = 10, 10, 20

#: What the phonetic marks that are no strokes are called here.
OVERLINE, TILDE_ACROSS, TIE = "\u0305\u0334\u0361"
LEFT_RING, RIGHT_RING, SEAGULL = "\u031c\u0339\u033c"
CARON, CARON_BELOW, ARCH_BELOW = "\u030c\u032c\u032f"

#: Combining marks, for text typed as letters followed by their marks.
COMBINING = (
    *(HOOK, HORN, COMMA_ABOVE, SMOOTH, ROUGH, DOUBLE_GRAVE, ARCH, *MOVED_BELOW),
    *(OVERLINE, TILDE_ACROSS, TIE, LEFT_RING, RIGHT_RING, SEAGULL, CARON_BELOW, ARCH_BELOW),
    *(*STROKES_ABOVE, *STROKES_BELOW, PERISPOMENI, IOTA_BELOW),
)

#: What is read of each variable font: what is taken, what it is measured by, and what the
#: marks are set on.
WANTED = {
    "playpen": frozenset(
        {code for codes in PLAYPEN for code in codes}
        | {ord(c) for c in "xHoOuUPSM" + HOOK + HORN + DOUBLE_GRAVE + ARCH}
        | {ord(c) for c in BEFORE_A_WORD + AFTER_A_WORD}
        | {ord(c) for drawn in (RAISED, LOWERED, SMALL_CAPITALS) for c in drawn.values()}
    ),
    "shantell": frozenset(
        {code for codes in SHANTELL_SIGNS for code in codes}
        | {ord(c) for c in "x" + SHANTELL_LETTERS}
    ),
}

type Drawing = list[Any]
#: What is added between any of some glyphs and any of others.
type Pairs = dict[tuple[tuple[str, ...], tuple[str, ...]], tuple[Any, None]]
type Box = tuple[float, float, float, float]


def read(name: str) -> TTFont:
    """A source, checked against its digest before fontTools opens it."""
    source = SOURCES[name]
    if hashlib.sha256(source.path.read_bytes()).hexdigest() != source.sha256:
        sys.exit(f"{source.path.name} is not the file this was written for: its SHA-256 differs")
    return TTFont(str(source.path), recalcTimestamp=False)


class Borrowed:
    """A font letters are taken from, at one weight and one scale."""

    def __init__(self, font: TTFont, scale: float) -> None:
        """Read the font's characters, to be drawn at `scale`."""
        self.font = font
        self.scale = scale
        self.cmap: dict[int, str] = font.getBestCmap() or {}
        self._glyphs: Any = font.getGlyphSet()

    def draw(self, glyph: str) -> Drawing:
        """A glyph's outline, its parts drawn out."""
        pen = DecomposingRecordingPen(self._glyphs)
        self._glyphs[glyph].draw(pen)
        return pen.value

    def advance(self, glyph: str) -> float:
        """A glyph's advance, scaled."""
        return self.font["hmtx"][glyph][0] * self.scale

    def character(self, character: str) -> Drawing:
        """A character's outline."""
        return self.draw(self.cmap[ord(character)])


def box(drawing: Drawing, slant: float = 0.0) -> Box:
    """What an outline spans; with a slant, what it would span standing upright."""
    bounds: Any = BoundsPen(None)
    pen = TransformPen(bounds, (1, 0, -slant, 1, 0, 0))
    for operation, points in drawing:
        getattr(pen, operation)(*points)
    if bounds.bounds is None:
        raise ValueError("an empty outline spans nothing")
    return bounds.bounds


def contours(drawing: Drawing) -> list[Drawing]:
    """An outline's contours, each an outline."""
    found: list[Drawing] = [[]]
    for step in drawing:
        found[-1].append(step)
        if step[0] == "closePath":
            found.append([])
    return found[:-1]


def moved(
    drawing: Drawing, at: tuple[float, float], to: tuple[float, float], scale: float, slant: float
) -> Drawing:
    """An outline scaled and slanted about the point `at`, which lands on `to`."""
    pen = DecomposingRecordingPen({})
    x, y = at
    transform = (
        scale,
        0,
        slant * scale,
        scale,
        to[0] - scale * x - slant * scale * y,
        to[1] - scale * y,
    )
    through = TransformPen(pen, transform)
    for operation, points in drawing:
        getattr(through, operation)(*points)
    return pen.value


@dataclass
class Added:
    """A character to add: its outline, its advance, and the characters it is kerned as."""

    drawing: Drawing
    advance: float
    #: What it is kerned as by the character after it, and by the one before it.
    left: str | None = None
    right: str | None = None
    #: Whether its contours may lie over one another.
    overlaps: bool = False
    #: For a combining mark, the kind of anchor it goes to and its own.
    mark: tuple[int, tuple[float, float]] | None = None


@dataclass
class Completion:
    """One face as it is completed."""

    font: TTFont
    small: Borrowed
    capital: Borrowed
    slant: float
    added: dict[int, Added] = field(default_factory=dict[int, Added])
    #: The characters upstream draws wrong, as they should be.
    repaired: dict[int, Added] = field(default_factory=dict[int, Added])

    def __post_init__(self) -> None:
        """Read Comic Neue's own letters, and where its designers set a mark on each."""
        self.own = Borrowed(self.font, 1.0)
        self.bases, self.marks = _anchors(self.font)

    # -------------------------------------------------------------- letters with marks

    def anchor(self, letter: str, glyph: str, kind: int) -> tuple[float, float]:
        """Where `letter` carries a mark of `kind`, on Comic Neue's anchor when it has one.

        A letter it gives none has its marks over, or under, its middle: at the height of the
        capitals when it is as tall as one, and at that of the small letters otherwise.
        """
        for name in (glyph, _undotted(letter) or glyph):
            anchor = self.bases.get(name, {}).get(kind)
            if anchor is not None:
                return anchor
        left, _, right, _ = box(self.own.draw(glyph), self.slant)
        height = 0 if kind != ABOVE else CAP_HEIGHT if self._tall(letter) else X_HEIGHT
        return (left + right) / 2 + self.slant * height, height

    def _tall(self, letter: str) -> bool:
        return letter not in "ij" and box(self.own.character(letter))[3] > X_HEIGHT + 50

    def _own_mark(self, letter: str, glyph: str, mark: str) -> Drawing:
        """One of Comic Neue's marks, on its anchor on a letter."""
        name = self.own.cmap[ord(mark)]
        if self._tall(letter) and f"{name}.case" in self.marks:
            name = f"{name}.case"
        kind, at = self.marks[name]
        to = self.anchor(letter, glyph, kind)
        return moved(self.own.draw(name), at, to, 1, 0)

    def hung(self, letter: str, glyph: str, mark: str) -> Drawing:
        """A mark below, which is Comic Neue's mark above, hung under the baseline."""
        drawing = self.own.character(MOVED_BELOW[mark])
        left, bottom, right, top = box(drawing, self.slant)
        middle = (bottom + top) / 2
        x, _ = self.anchor(letter, glyph, UNDER)
        if letter == "y":
            # Under the anchor is the tail: the dot goes to its right, as it does in Playpen.
            x += 90
        y = BELOW - (top - bottom) / 2
        at = ((left + right) / 2 + self.slant * middle, middle)
        return moved(drawing, at, (x + self.slant * y, y), 1, 0)

    def turned_comma(self, letter: str, glyph: str) -> Drawing:
        """The comma of `ģ`, which has no room below: Comic Neue's, turned, above."""
        drawing = self.own.character(COMMA_BELOW)
        left, bottom, right, top = box(drawing, self.slant)
        middle = (bottom + top) / 2
        x, height = self.anchor(letter, glyph, ABOVE)
        y = height + 75 + (top - bottom) / 2
        at = ((left + right) / 2 + self.slant * middle, middle)
        return moved(drawing, at, (x + self.slant * (y - height), y), -1, 0)

    def borrowed_mark(self, letter: str, glyph: str, mark: str) -> Drawing:
        """A mark above only Playpen Sans has, as high over the letter as it is over its own."""
        source = self.capital if self._tall(letter) else self.small
        # A mark by itself is drawn over small letters. The hook has another for capitals.
        drawing, under = source.character(mark), "x"
        if mark == HOOK and letter.isupper():
            drawing, under = _last_part(source, "Ỏ"), "H"
        left, _, right, _ = box(drawing)
        height = box(source.character(under))[3]
        to = self.anchor(letter, glyph, ABOVE)
        return moved(drawing, ((left + right) / 2, height), to, source.scale, self.slant)

    def _clear(self, mark: Drawing, glyph: str) -> Drawing:
        """A mark raised off a letter that reaches past its anchor, as the bar of `Ø` does."""
        lift = max(0, box(self.own.draw(glyph))[3] + CLEAR - box(mark)[1])
        return moved(mark, (0, 0), (self.slant * lift, lift), 1, 0) if lift else mark

    def horn(self, letter: str) -> tuple[Drawing, float]:
        """The horn of `ơ` and `ư`, set on Comic Neue's letter; and the room it takes."""
        source = self.capital if letter.isupper() else self.small
        horned = unicodedata.normalize("NFC", letter + HORN)
        horn = contours(source.character(horned))[0]
        _, _, right, top = box(source.character(letter))
        _, _, own_right, own_top = box(self.own.character(letter), self.slant)
        to = (own_right + self.slant * own_top, own_top)
        room = (
            HORN_ROOM
            + source.advance(source.cmap[ord(horned)])
            - source.advance(source.cmap[ord(letter)])
        )
        return moved(horn, (right, top), to, source.scale, self.slant), room

    def _second(self, letter: str, first: str, mark: str, below: Drawing) -> Drawing:
        """The second of two marks above: where Playpen Sans sets it, or straight over the first."""
        left, bottom, right, top = box(below, self.slant)
        middle = (bottom + top) / 2
        centre = ((left + right) / 2 + self.slant * middle, middle)
        if first in (CIRCUMFLEX, BREVE) and mark in SECOND_MARKS:
            source = self.capital if letter.isupper() else self.small
            both = _last_part(source, unicodedata.normalize("NFC", letter + first + mark))
            under, over = sorted(contours(both), key=lambda contour: box(contour)[1])
            l, b, r, t = box(under)  # noqa: E741 -- a box's four sides
            return moved(over, ((l + r) / 2, (b + t) / 2), centre, source.scale, self.slant)
        drawing = self.own.character(mark)
        l, b, r, t = box(drawing, self.slant)  # noqa: E741 -- as above
        height = top + STACKED + (t - b) / 2
        at = ((l + r) / 2 + self.slant * (b + t) / 2, (b + t) / 2)
        return moved(drawing, at, (centre[0] + self.slant * (height - middle), height), 1, 0)

    def letter(self, character: str) -> Added | None:
        """A letter with marks, from Comic Neue's letter; `None` when a mark is nobody's."""
        letter, *marks = unicodedata.normalize("NFD", character)
        if not marks or ord(letter) not in self.own.cmap:
            return None
        if letter in COMMA_FOR_CEDILLA and marks == [CEDILLA]:
            marks = [COMMA_ABOVE if letter == "g" else COMMA_BELOW]
        above = [mark for mark in marks if unicodedata.combining(mark) == 230]
        glyph = (_undotted(letter) if above else None) or self.own.cmap[ord(letter)]
        drawing = list(self.own.draw(glyph))
        advance = self.own.advance(self.own.cmap[ord(letter)])
        first: tuple[str, Drawing] | None = None
        for mark in marks:
            if mark == HORN:
                part, room = self.horn(letter)
                advance += room
            elif mark in MOVED_BELOW:
                part = self.hung(letter, glyph, mark)
            elif mark == COMMA_ABOVE:
                part = self.turned_comma(letter, glyph)
            elif mark in above and first is not None:
                if mark not in SECOND_MARKS and ord(mark) not in self.own.cmap:
                    return None
                part = self._second(letter, first[0], mark, first[1])
            elif ord(mark) in self.own.cmap:
                part = self._own_mark(letter, glyph, mark)
            elif ord(mark) in self.small.cmap:
                part = self.borrowed_mark(letter, glyph, mark)
            else:
                return None
            if mark in above and first is None:
                part = self._clear(part, glyph)
                first = (mark, part)
            drawing += part
        return Added(drawing, advance, letter, letter, overlaps=HORN in marks or OGONEK in marks)

    def barred(self, letter: str, at: tuple[float, float]) -> Added:
        """A letter with a short bar across it, as `ǥ` has: Comic Neue's hyphen, shortened."""
        bar = self.own.character("-")
        left, bottom, right, top = box(bar, self.slant)
        middle = (bottom + top) / 2
        pen = DecomposingRecordingPen({})
        x = at[0] + self.slant * at[1] + (LEAN if self.slant else 0)
        # Shortened along the line only, so that it stays as thick as the letter.
        centre = (left + right) / 2 + self.slant * middle
        through = TransformPen(pen, (0.65, 0, 0, 1, x - 0.65 * centre, at[1] - middle))
        for operation, points in bar:
            getattr(through, operation)(*points)
        advance = self.own.advance(self.own.cmap[ord(letter)])
        drawing = self.own.character(letter) + pen.value
        return Added(drawing, advance, letter, letter, overlaps=True)

    # ------------------------------------------------------------- everything else

    def side_by_side(self, characters: str) -> Added:
        """Characters of Comic Neue's set in one, as far apart as they are when typed."""
        drawing: Drawing = []
        x = 0.0
        for character in characters:
            drawing += moved(self.own.character(character), (0, 0), (x, 0), 1, 0)
            x += self.own.advance(self.own.cmap[ord(character)])
        return Added(drawing, x, left=characters[-1], right=characters[0])

    def taken(self, source: Borrowed, character: str, *, slanted: bool) -> Added:
        """A character as another font draws it, scaled, and slanted in an italic."""
        slant = self.slant if slanted else 0.0
        glyph = source.cmap[ord(character)]
        drawing = moved(source.draw(glyph), (0, 0), (LEAN if slant else 0, 0), source.scale, slant)
        same = KERNED_AS.get(character)
        return Added(drawing, source.advance(glyph), same, same)

    def repair(self, eth: Borrowed | None) -> None:
        """Put right the italics' `¾` and, from the regular's, the italic's `ð`."""
        fraction: Drawing = []
        for character, x, y in THREE_QUARTERS:
            fraction += moved(self.own.character(character), (0, 0), (x, y), 1, 0)
        self.repaired[ord("¾")] = Added(fraction, THREE_QUARTERS_ADVANCE)
        if eth is not None:
            drawing = moved(eth.character("ð"), (0, 0), (LEAN, 0), 1, self.slant)
            self.repaired[ord("ð")] = Added(drawing, self.own.advance(self.own.cmap[ord("ð")]))

    def add(self, code: int, added: Added | None) -> None:
        """Add a character, unless the face has it already."""
        if added is not None and code not in self.own.cmap and code not in self.added:
            self.added[code] = added


def stroke(lines: Iterable[tuple[float, float, float, float]], width: float) -> Drawing:
    """Straight strokes with round ends, as wide as asked."""
    pen = DecomposingRecordingPen({})
    half = width / 2
    for x, y, to_x, to_y in lines:
        length = ((to_x - x) ** 2 + (to_y - y) ** 2) ** 0.5
        along = ((to_x - x) * half / length, (to_y - y) * half / length)
        across = (-along[1], along[0])

        def at(
            end: tuple[float, float],
            forward: float,
            left: float,
            along: tuple[float, float] = along,
            across: tuple[float, float] = across,
        ) -> tuple[float, float]:
            return (
                end[0] + forward * along[0] + left * across[0],
                end[1] + forward * along[1] + left * across[1],
            )

        start, stop = (x, y), (to_x, to_y)
        pen.moveTo(at(start, 0, 1))
        pen.lineTo(at(stop, 0, 1))
        pen.qCurveTo(at(stop, 0.55, 1), at(stop, 1, 0.55), at(stop, 1, 0))
        pen.qCurveTo(at(stop, 1, -0.55), at(stop, 0.55, -1), at(stop, 0, -1))
        pen.lineTo(at(start, 0, -1))
        pen.qCurveTo(at(start, -0.55, -1), at(start, -1, -0.55), at(start, -1, 0))
        pen.qCurveTo(at(start, -1, 0.55), at(start, -0.55, 1), at(start, 0, 1))
        pen.closePath()
    return pen.value


def shifted(drawing: Drawing, x: float, y: float) -> Drawing:
    """An outline moved."""
    return moved(drawing, (0, 0), (x, y), 1, 0)


def reshaped(
    drawing: Drawing, to: tuple[float, float], matrix: tuple[float, float, float, float]
) -> Drawing:
    """An outline stretched, turned or mirrored about its middle, which lands on `to`."""
    left, bottom, right, top = box(drawing)
    a, b, c, d = matrix
    x, y = (left + right) / 2, (bottom + top) / 2
    pen = DecomposingRecordingPen({})
    # A mirror turns every contour the other way round, and one that lies over a contour that
    # was not mirrored would cut a hole in it.
    around = ReverseContourPen(pen) if a * d - b * c < 0 else pen
    through = TransformPen(around, (a, b, c, d, to[0] - a * x - c * y, to[1] - b * x - d * y))
    for operation, points in drawing:
        getattr(through, operation)(*points)
    return pen.value


#: What `reshaped` is given; the other quarter turn is one seen in a mirror.
MIRROR, HALF_TURN, UPSIDE_DOWN = (-1, 0, 0, 1), (-1, 0, 0, -1), (1, 0, 0, -1)
QUARTER_TURN, OTHER_QUARTER = (0, 1, -1, 0), (0, 1, 1, 0)
SMALL_QUARTER, SMALL_OTHER = (0, 0.55, -0.8, 0), (0, 0.55, 0.8, 0)


@dataclass
class Assembly:
    """The characters made of others the face has by now, put together standing upright.

    Everything in here is upright, an italic's letters straightened; `_add` slants what comes
    out. So a mark goes over a letter, and a stroke across one, the same way in every face.
    """

    face: Completion
    tiny: Borrowed
    low: Borrowed
    #: The letters of ℠, as high as those of ™.
    sign: Borrowed

    def __post_init__(self) -> None:
        """Measure what the parts are placed by."""
        _, bottom, _, top = box(self.of("\u2010"))
        self.thick = top - bottom
        _, self.over, _, _ = box(self.of("²"))
        self.o = self.advance("o")

    # ------------------------------------------------------------------------- the parts

    def advance(self, character: str) -> float:
        """How wide a character of the face is."""
        added = self.face.added.get(ord(character))
        own = self.face.own
        return own.advance(own.cmap[ord(character)]) if added is None else added.advance

    def of(self, character: str) -> Drawing:
        """A character of the face, standing upright."""
        added = self.face.added.get(ord(character))
        drawing = self.face.own.character(character) if added is None else added.drawing
        if not self.face.slant:
            return list(drawing)
        return moved(drawing, (0, 0), (-LEAN, 0), 1, -self.face.slant)

    def _add(self, character: str, drawing: Drawing, advance: float, **more: Any) -> None:  # noqa: ANN401 -- what `Added` takes
        slant = self.face.slant
        leaning = moved(drawing, (0, 0), (LEAN if slant else 0, 0), 1, slant)
        self.face.add(ord(character), Added(leaning, advance, overlaps=True, **more))

    def _small(self, character: str) -> tuple[Drawing, float]:
        """A small figure or letter over the line, and its advance: Comic Neue's when it has it."""
        ours = {"1": "¹", "2": "²", "3": "³", "4": "⁴"}.get(character)
        if ours is not None:
            return self.of(ours), self.advance(ours)
        glyph = self.tiny.cmap[ord(character)]
        drawing = moved(self.tiny.draw(glyph), (0, 0), (0, self.over), self.tiny.scale, 0)
        return drawing, self.tiny.advance(glyph)

    # -------------------------------------------------------------------- the characters

    def assemble(self) -> None:
        """Make them all."""
        for character, small in RAISED.items():
            self._add(character, *self._small(small))
        for character, small in LOWERED.items():
            drawing, advance = self._small(small)
            self._add(character, shifted(drawing, 0, -DROP), advance)
        for character, parts in FRACTIONS.items():
            self._fraction(character, *parts.split("/"))
        self._letters()
        self._signs()
        for mark in COMBINING:
            drawing, kind, at = self._combining(mark)
            slant = self.face.slant
            lean = (at[0] + (LEAN if slant else 0) + slant * at[1], at[1])
            self._add(mark, drawing, 0, mark=(kind, lean))
        self._greek()

    def _fraction(self, character: str, above: str, below: str) -> None:
        drawing: Drawing = []
        x = 0.0
        top = box(self._small("1")[0])[3]
        for digit in above:
            part, advance = self._small(digit)
            drawing += shifted(part, x, CAP_HEIGHT - top)
            x += advance
        # Comic Neue's fraction bar reaches over the figures on both sides, as a font's does.
        slash = self.of("\u2044")
        left, bottom, right, highest = box(slash)
        x += FRACTION_ROOM + (right - left) / 2
        drawing += reshaped(slash, (x, CAP_HEIGHT / 2), (1, 0, 0, CAP_HEIGHT / (highest - bottom)))
        x += FRACTION_ROOM + (right - left) / 2 - box(self._small(below[0])[0])[0]
        for digit in below:
            part, advance = self._small(digit)
            drawing += shifted(part, x, -self.over)
            x += advance
        self._add(character, drawing, x)

    def _letters(self) -> None:
        """Phonetic letters, and the two barred ones."""
        for character, other in MIRRORED.items():
            advance, drawing = self.advance(other), self.of(other)
            left, bottom, right, top = box(drawing)
            to = (advance - (left + right) / 2, (bottom + top) / 2)
            self._add(character, reshaped(drawing, to, MIRROR), advance)
        for character, other in TURNED.items():
            advance, drawing = self.advance(other), self.of(other)
            left, bottom, right, top = box(drawing)
            to = (advance - (left + right) / 2, X_HEIGHT - (bottom + top) / 2)
            self._add(character, reshaped(drawing, to, HALF_TURN), advance)
        for character, capital in SMALL_CAPITALS.items():
            glyph = self.low.cmap[ord(capital)]
            drawing = moved(self.low.draw(glyph), (0, 0), (0, 0), self.low.scale, 0)
            if character == "ʁ":
                left, bottom, right, top = box(drawing)
                to = ((left + right) / 2, (bottom + top) / 2)
                drawing = reshaped(drawing, to, UPSIDE_DOWN)
            self._add(character, drawing, self.low.advance(glyph))
        for character, (letter, across, up) in CROSSED.items():
            drawing = self.of(letter)
            left, bottom, right, top = box(drawing)
            x, y = left + across * (right - left), bottom + up * (top - bottom)
            bar = stroke([(x - 105, y, x + 105, y)], self.thick)
            same = letter if ord(letter) in self.face.own.cmap else None
            self._add(character, drawing + bar, self.advance(letter), left=same, right=same)
        ring = self.of("o")
        left, _, right, _ = box(ring)
        stem = stroke([((left + right) / 2, -170, (left + right) / 2, CAP_HEIGHT)], self.thick)
        self._add("ɸ", ring + stem, self.o)
        self._add("\u03d5", ring + stem, self.o)
        for character, letter in (("\u04c1", "Ж"), ("\u04c2", "ж")):
            drawing = self.of(letter)
            left, _, right, top = box(drawing)
            breve = self._over(BREVE, (left + right) / 2, top)
            advance = self.advance(letter)
            self._add(character, drawing + breve, advance, left=letter, right=letter)

    def _signs(self) -> None:
        for character, lines in CORNERS.items():
            self._add(character, stroke(lines, self.thick), 300)
        for character, corner in HALF_BRACKETS.items():
            self._add(character, stroke(CORNERS[corner], self.thick), 300)
        self._add("\u02cc", shifted(self.of("\u02c8"), 0, -CAP_HEIGHT), self.advance("\u02c8"))
        for character, turn in (("\u02bf", QUARTER_TURN), ("\u02be", OTHER_QUARTER)):
            ring = reshaped(self.of("\u02d8"), (90, 600), turn)
            self._add(character, ring, 180)
        down, up = (
            reshaped(self.of(c), (110, y), (0.2, 0, 0, 0.2)) for c, y in (("▼", 400), ("▲", 90))
        )
        self._add("\u02d0", down + up, 220)
        self._add("\u02d1", down, 220)
        bar = self.of("|")
        apart = 2.6 * self.thick
        self._add("\u2016", bar + shifted(bar, apart, 0), self.advance("|") + apart)
        for character, bracket, apart in (("\u27e6", "[", 1.9), ("\u27e7", "]", -1.9)):
            drawing = self.of(bracket)
            beside = drawing + shifted(drawing, apart * self.thick, 0)
            to = -min(0, apart) * self.thick
            self._add(character, shifted(beside, to, 0), self.advance(bracket) + 1.9 * self.thick)
        ask, cry = self.of("?"), self.of("!")
        dot, exclaimed = (min(contours(d), key=lambda c: box(c)[1]) for d in (ask, cry))
        to = (box(dot)[0] + box(dot)[2] - box(exclaimed)[0] - box(exclaimed)[2]) / 2
        self._add("\u203d", ask + shifted(cry, to, 0), self.advance("?"))
        self._add("\u203e", stroke([(30, 640, 470, 640)], self.thick), 500)
        cup = self.of("\u02d8")
        wide = 860 / (box(cup)[2] - box(cup)[0])
        self._add("\u203f", reshaped(cup, (0, -150), (wide, 0, 0, 1.2)), 0)
        dash = self.of("\u2014")
        for character, ems in (("\u2e3a", 2), ("\u2e3b", 3)):
            length = ems * 1000
            _, bottom, _, top = box(dash)
            y = (bottom + top) / 2
            line = stroke([(top - y, y, length - top + y, y)], top - bottom)
            self._add(character, line, length)
        self._copyright()
        letters: Drawing = []
        x, foot = 0.0, box(self.of("™"))[1]
        for letter in "SM":
            glyph = self.sign.cmap[ord(letter)]
            letters += moved(self.sign.draw(glyph), (0, 0), (x, foot), self.sign.scale, 0)
            x += self.sign.advance(glyph)
        self._add("\u2120", letters, x)
        self._boxes()

    def _copyright(self) -> None:
        """The P in a ring: Comic Neue's ring of ©, with a P where its C is."""
        parts = sorted(contours(self.of("©")), key=lambda c: box(c)[0])
        rings, inner = parts[:2], box(parts[2])
        glyph = self.tiny.cmap[ord("P")]
        letter = moved(self.tiny.draw(glyph), (0, 0), (0, 0), self.tiny.scale, 0)
        size = (inner[3] - inner[1]) * 1.15 / (box(letter)[3] - box(letter)[1])
        middle = ((inner[0] + inner[2]) / 2 + 8, (inner[1] + inner[3]) / 2)
        inside = reshaped(letter, middle, (size, 0, 0, size))
        self._add("\u2117", rings[0] + rings[1] + inside, self.advance("©"))

    def _boxes(self) -> None:
        """Shapes made of the shapes there are, which stand upright in an italic too."""
        add, face = self.face.add, self.face

        def shape(character: str) -> Drawing:
            return face.added[ord(character)].drawing

        square, advance = shape("□"), face.added[ord("□")].advance
        left, bottom, right, top = box(square)
        middle = ((left + right) / 2, (bottom + top) / 2)
        add(0x2610, Added(square, advance))
        check = reshaped(shape("✓"), (middle[0] + 40, middle[1] + 60), (0.95, 0, 0, 0.95))
        add(0x2611, Added(square + check, advance, overlaps=True))
        shadow = [
            (right + 45, bottom + 60, right + 45, top + 45),
            (left + 60, top + 45, right + 45, top + 45),
        ]
        add(0x2752, Added(square + stroke(shadow, 90), advance + 60, overlaps=True))
        ring = shape("○")
        left, bottom, right, top = box(ring)
        disc = shape("●")
        size = 0.5 * (right - left) / (box(disc)[2] - box(disc)[0])
        inside = reshaped(disc, ((left + right) / 2, (bottom + top) / 2), (size, 0, 0, size))
        add(0x25C9, Added(ring + inside, face.added[ord("○")].advance))

    # ------------------------------------------------------------------------- the marks

    def _mark(self, mark: str) -> Drawing:
        """A mark by itself, wherever it is drawn."""
        if mark in (SMOOTH, ROUGH):
            comma = self.of("\u2019")
            _, bottom, _, top = box(comma)
            size = 150 / (top - bottom)
            return reshaped(comma, (0, 0), (size if mark == SMOOTH else -size, 0, 0, size))
        return self.of(TILDE if mark == PERISPOMENI else mark)

    def _over(self, mark: str, x: float, y: float) -> Drawing:
        """A mark over the point given, with the room Comic Neue leaves under one."""
        drawing = self._mark(mark)
        _, bottom, _, top = box(drawing)
        return reshaped(drawing, (x, y + MARK_ROOM + (top - bottom) / 2), (1, 0, 0, 1))

    def _under(self, drawing: Drawing, x: float) -> Drawing:
        _, bottom, _, top = box(drawing)
        return reshaped(drawing, (x, BELOW - (top - bottom) / 2), (1, 0, 0, 1))

    def _combining(self, mark: str) -> tuple[Drawing, int, tuple[float, float]]:
        """A mark as it is typed after a letter: over or under an `o` before it.

        Also the kind of anchor it is set on, and where its own is, for whatever places a mark
        by the anchors of the letter before it.
        """
        x = -self.o / 2
        below = self._below(mark)
        if below is not None:
            return self._under(below, x), UNDER, (x, 0)
        above = self._above(mark, x)
        if above is not None:
            return above, ABOVE, (x, X_HEIGHT)
        return self._as_on_o(mark)

    def _below(self, mark: str) -> Drawing | None:
        """A mark below, wherever it is drawn; `None` for another."""
        cup = self.of(BREVE)
        drawing: Drawing | None = None
        if mark in STROKES_BELOW:
            drawing = self._strokes(STROKES_BELOW[mark])
        elif mark == LEFT_RING:
            drawing = reshaped(cup, (0, 0), SMALL_QUARTER)
        elif mark == RIGHT_RING:
            drawing = reshaped(cup, (0, 0), SMALL_OTHER)
        elif mark == SEAGULL:
            drawing = reshaped(cup, (-70, 0), (0.55, 0, 0, -0.8))
            drawing += reshaped(cup, (70, 0), (0.55, 0, 0, -0.8))
        elif mark == CARON_BELOW:
            drawing = self.of(CARON)
        elif mark == ARCH_BELOW:
            drawing = reshaped(cup, (0, 0), UPSIDE_DOWN)
        elif mark == IOTA_BELOW:
            drawing = self._iota()
        return drawing

    def _above(self, mark: str, x: float) -> Drawing | None:
        """A mark over, or across, a small letter whose middle is at `x`; `None` for another."""
        drawing: Drawing | None = None
        if mark in STROKES_ABOVE:
            across = self._strokes(STROKES_ABOVE[mark])
            drawing = reshaped(across, (x, X_HEIGHT + 150), (1, 0, 0, 1))
        elif mark == OVERLINE:
            drawing = stroke([(x - 200, 640, x + 200, 640)], 0.8 * self.thick)
        elif mark == TILDE_ACROSS:
            drawing = reshaped(self.of(TILDE), (x, X_HEIGHT / 2), (1.5, 0, 0, 1))
        elif mark == TIE:
            # Over the letter before it and the one after.
            cup = self.of(BREVE)
            wide = 560 / (box(cup)[2] - box(cup)[0])
            drawing = reshaped(cup, (0, 680), (wide, 0, 0, -1.1))
        elif mark in (SMOOTH, ROUGH, PERISPOMENI):
            drawing = self._over(mark, x, X_HEIGHT)
        return drawing

    def _strokes(self, lines: Strokes) -> Drawing:
        """A mark of straight strokes, thinner than a letter's."""
        apart = [(60 * a, 60 * b, 60 * c, 60 * d) for a, b, c, d in lines]
        return stroke(apart, 0.8 * self.thick)

    def _as_on_o(self, mark: str) -> tuple[Drawing, int, tuple[float, float]]:
        """A mark as a letter with it has it, without the letter."""
        face, glyph = self.face, self.face.own.cmap[ord("o")]
        kind = UNDER if mark in MOVED_BELOW else ABOVE
        if mark == HORN:
            drawing, _ = face.horn("o")
        elif mark in MOVED_BELOW:
            drawing = face.hung("o", glyph, mark)
        elif mark == COMMA_ABOVE:
            drawing = face.turned_comma("o", glyph)
        else:
            drawing = face.borrowed_mark("o", glyph, mark)
        x, y = face.anchor("o", glyph, kind)
        slant = face.slant
        back = -LEAN if slant else 0
        upright = moved(drawing, (0, 0), (back - self.o, 0), 1, -slant)
        return upright, kind, (x + back - self.o - slant * y, y)

    # --------------------------------------------------------------- Greek with its accents

    def _iota(self) -> Drawing:
        """The iota under a vowel."""
        iota = self.of("\u03b9")
        _, bottom, _, top = box(iota)
        size = 170 / (top - bottom)
        wide = (size + 1) / 2
        return reshaped(iota, (0, 0), (wide, 0, 0, size))

    def _group(self, marks: str) -> Drawing:
        """Greek's marks as they stand together, from zero up: beside, or over, each other."""
        drawing: Drawing = []
        for mark in marks:
            part = self._over(mark, 0, -MARK_ROOM)
            if not drawing:
                drawing = part
                continue
            _, _, right, top = box(drawing)
            if mark == PERISPOMENI or DIALYTIKA in marks:
                drawing += shifted(part, 0, top + STACKED - 10)
            else:
                drawing += shifted(part, right + 34 - box(part)[0], 0)
        left, _, right, _ = box(drawing)
        return shifted(drawing, -(left + right) / 2, 0)

    def _greek(self) -> None:
        add = self.face.added
        for character, marks in GREEK_MARKS.items():
            group = self._group(marks)
            left, _, right, _ = box(group)
            self._add(character, shifted(group, 40 - left, X_HEIGHT + MARK_ROOM), right - left + 80)
        iota = self._iota()
        self._add("\u037a", self._under(iota, 100), 200)
        for code in POLYTONIC:
            character = chr(code)
            if unicodedata.category(character) == "Cn" or character in GREEK_MARKS:
                continue
            same = unicodedata.normalize("NFC", character)
            if same != character:
                # Unicode has the acute twice, and says the two are one character.
                self.face.add(code, add.get(ord(same)) or self.face.side_by_side(same))
                continue
            letter, *marks = unicodedata.normalize("NFD", character)
            if marks:
                self._polytonic(character, letter, "".join(marks))
        self.face.add(0x1FBE, add[ord("\u03b9")])

    def _polytonic(self, character: str, letter: str, marks: str) -> None:
        """A Greek letter with its marks: over a small one, and before a capital."""
        drawing, advance = self.of(letter), self.advance(letter)
        left, _, right, top = box(drawing)
        middle = (left + right) / 2
        above = marks.replace(IOTA_BELOW, "")
        capital = letter.isupper()
        before_it: str | None = letter
        after_it: str | None = letter
        if capital and above and above not in (MACRON, BREVE):
            group = self._group(above)
            width = box(group)[2] - box(group)[0]
            before = max(0, width + 45 - left)
            before_it = None
            high = CAP_HEIGHT - 150
            drawing = shifted(drawing, before, 0) + shifted(
                group, left + before - 30 - width / 2, high
            )
            advance += before
        elif above:
            drawing += shifted(
                self._group(above), middle, max(top if capital else 0, X_HEIGHT) + MARK_ROOM
            )
        if IOTA_BELOW in marks and capital:
            # Beside a capital the iota is on the line, as small letters are.
            beside = self.of("\u03b9")
            drawing += shifted(beside, advance - box(beside)[0] - 10, 0)
            advance += self.advance("\u03b9") - 20
            after_it = "\u03b9"
        elif IOTA_BELOW in marks:
            drawing += self._under(self._iota(), middle)
        self._add(character, drawing, advance, left=after_it, right=before_it)


#: The kinds of anchor Comic Neue's letters have, as its `mark` feature numbers them.
UNDER, _TAIL, ABOVE, _BESIDE = range(4)


def _undotted(letter: str) -> str | None:
    return {"i": "dotlessi", "j": "uni0237"}.get(letter)


def _anchors(
    font: TTFont,
) -> tuple[dict[str, dict[int, tuple[int, int]]], dict[str, tuple[int, tuple[int, int]]]]:
    """Each letter's anchors by kind, and each mark's kind and anchor.

    Read from the second lookup of `mark`, which has all four kinds; the first repeats two of
    them for marks typed after a letter's own.
    """
    table: Any = font["GPOS"].table
    subtable = table.LookupList.Lookup[-1].SubTable[0]
    bases = {
        glyph: {
            kind: (anchor.XCoordinate, anchor.YCoordinate)
            for kind, anchor in enumerate(record.BaseAnchor)
            if anchor is not None
        }
        for glyph, record in zip(
            subtable.BaseCoverage.glyphs, subtable.BaseArray.BaseRecord, strict=True
        )
    }
    marks = {
        glyph: (record.Class, (record.MarkAnchor.XCoordinate, record.MarkAnchor.YCoordinate))
        for glyph, record in zip(
            subtable.MarkCoverage.glyphs, subtable.MarkArray.MarkRecord, strict=True
        )
    }
    return bases, marks


def _last_part(source: Borrowed, character: str) -> Drawing:
    """The last part a letter of Playpen Sans is made of: its marks above, stacked or not."""
    table: Any = source.font["glyf"]
    return source.draw(table[source.cmap[ord(character)]].components[-1].glyphName)


def _codes(ranges: Iterable[Iterable[int]]) -> Iterator[int]:
    for codes in ranges:
        yield from codes


@functools.cache
def _wanted(name: str, kerned: bool) -> bytes:
    """A variable font with only the glyphs taken from it, and its kerning when that is used."""
    font = read(name)
    options = Options()
    options.layout_features = ["kern"] if kerned else []
    options.glyph_names = True
    options.hinting = False
    options.drop_tables += ["meta"]
    subsetter = Subsetter(options)
    subsetter.populate(unicodes=WANTED[name])
    subsetter.subset(font)
    data = io.BytesIO()
    font.save(data)
    return data.getvalue()


@functools.cache
def _borrow(
    name: str, weight: float, letter: str, height: float, *, kerned: bool = False
) -> Borrowed:
    """A variable font at one weight, scaled so that `letter` stands `height` high."""
    font = TTFont(io.BytesIO(_wanted(name, kerned)), recalcTimestamp=False)
    limits = {axis.axisTag: 0.0 for axis in font["fvar"].axes} | {"wght": weight}
    instantiateVariableFont(font, limits, inplace=True)
    return Borrowed(font, height / box(Borrowed(font, 1).character(letter))[3])


def complete(recipe: Recipe) -> TTFont:
    """One face of Comic Neue, completed."""
    font = read(recipe.source)
    own = Borrowed(font, 1)
    x_height, cap_height = (box(own.character(c))[3] for c in "xH")
    small = _borrow("playpen", recipe.small, "x", x_height, kerned=True)
    capital = _borrow("playpen", recipe.capital, "H", cap_height)
    post: Any = font["post"]
    face = Completion(font, small, capital, SLANTS[post.italicAngle])

    for code in _codes(MARKED):
        face.add(code, face.letter(chr(code)))
    for character, characters in SIDE_BY_SIDE.items():
        face.add(ord(character), face.side_by_side(characters))
    for character, (letter, at) in BARRED.items():
        face.add(ord(character), face.barred(letter, at))
    for character, same in SAME_AS.items():
        face.add(ord(character), face.side_by_side(same))
    for character, wide in SPACES.items():
        room = own.advance(own.cmap[ord(wide)]) if isinstance(wide, str) else wide
        face.add(ord(character), Added([], room))

    shantell = _borrow("shantell", recipe.signs, "x", x_height)
    for code in _codes(SHANTELL_SIGNS):
        if code in shantell.cmap:
            face.add(code, face.taken(shantell, chr(code), slanted=False))
    for character in SHANTELL_LETTERS:
        face.add(ord(character), face.taken(shantell, character, slanted=True))
    relief = read(recipe.relief)
    note = Borrowed(relief, x_height / box(Borrowed(relief, 1).character("x"))[3])
    for code in RELIEF_SIGNS:
        face.add(code, face.taken(note, chr(code), slanted=False))
    # Skolt Sami's soft sign, which Unicode holds the same as Greek's numeral sign.
    face.add(0x02B9, face.taken(small, "\u0374", slanted=True))
    for code in _codes(PLAYPEN):
        if code in small.cmap:
            source = capital if chr(code).isupper() else small
            face.add(code, face.taken(source, chr(code), slanted=True))

    _, foot, _, head = box(own.character("²"))
    tiny = _borrow("playpen", recipe.tiny, "2", head - foot)
    low = _borrow("playpen", recipe.low, "H", X_HEIGHT)
    _, foot, _, head = box(own.character("™"))
    sign = _borrow("playpen", min(recipe.tiny + SMALLER, HEAVIEST), "H", head - foot)
    Assembly(face, tiny, low, sign).assemble()

    if face.slant:
        face.repair(Borrowed(read("regular"), 1) if recipe.source == "italic" else None)
    _write(face)
    return font


# -------------------------------------------------------------------------- the font's tables


def _write(face: Completion) -> None:
    """Put the added characters in the font: glyphs, widths, codes, kerning, names."""
    font = face.font
    order = list(font.getGlyphOrder())
    table: Any = font["glyf"]
    named: dict[int, str] = {}
    for code, added in sorted(face.added.items()):
        name = f"uni{code:04X}"
        if name in order:
            raise ValueError(f"Comic Neue has a glyph called {name} already")
        named[code] = name
        order.append(name)
        _set(font, name, added)
    for code, repaired in sorted(face.repaired.items()):
        _set(font, face.own.cmap[code], repaired)
    font.setGlyphOrder(order)
    table.glyphOrder = order
    repairs = len(face.repaired)
    if face.own.cmap[0x0163] != face.own.cmap[0x021B]:
        repairs += 1
    for subtable in font["cmap"].tables:
        subtable.cmap.update(named)
        # The regular gives U+0163 the glyph of U+021A, a capital. The italics give it U+021B's.
        subtable.cmap[0x0163] = subtable.cmap[0x021B]
    classes: Any = font["GDEF"].table.GlyphClassDef
    # A letter is of class 1, and a mark set on one of class 3.
    classes.classDefs.update(
        {name: 1 if face.added[code].mark is None else 3 for code, name in named.items()}
    )
    _anchor_marks(face, named)

    _kern_as_letters(face, named)
    _kern_other_scripts(face, named)
    _room_for_marks(font)

    for tag in ("DSIG", "fpgm", "prep", "cvt ", "gasp"):
        if tag in font:
            del font[tag]
    for name in order:
        table[name].removeHinting()
    _describe(font, repairs)


def _anchor_marks(face: Completion, named: dict[int, str]) -> None:
    """Set the combining marks on the anchors of Comic Neue's letters, as its own are."""
    table: Any = face.font["GPOS"].table
    subtable = table.LookupList.Lookup[-1].SubTable[0]
    for code, name in named.items():
        mark = face.added[code].mark
        if mark is not None:
            kind, (x, y) = mark
            record = type(subtable.MarkArray.MarkRecord[0])()
            record.Class, record.MarkAnchor = kind, buildAnchor(round(x), round(y))
            subtable.MarkCoverage.glyphs.append(name)
            subtable.MarkArray.MarkRecord.append(record)
    subtable.MarkArray.MarkCount = len(subtable.MarkArray.MarkRecord)


def _set(font: TTFont, name: str, added: Added) -> None:
    """Give a glyph its outline and its advance."""
    table: Any = font["glyf"]
    pen = TTGlyphPen(None)
    for operation, points in added.drawing:
        getattr(pen, operation)(*points)
    glyph = pen.glyph(dropImpliedOnCurves=False)
    if added.overlaps:
        glyph.flags[0] |= flagOverlapSimple
    table.glyphs[name] = glyph
    glyph.recalcBounds(table)
    font["hmtx"][name] = (round(added.advance), getattr(glyph, "xMin", 0))


def _kerning(font: TTFont) -> list[Any]:
    """The `kern` feature's lookups, each once: a font may list the feature for each script."""
    table: Any = font["GPOS"].table
    features = [r.Feature for r in table.FeatureList.FeatureRecord if r.FeatureTag == "kern"]
    indices = {index for feature in features for index in feature.LookupListIndex}
    return [table.LookupList.Lookup[index] for index in sorted(indices)]


def _kern_as_letters(face: Completion, named: dict[int, str]) -> None:
    """Kern each added character as the letter it is made of, on both sides."""
    cmap = face.own.cmap
    before: dict[str, list[str]] = {}
    after: dict[str, list[str]] = {}
    for code, name in named.items():
        added = face.added[code]
        if added.left is not None and ord(added.left) in cmap:
            before.setdefault(cmap[ord(added.left)], []).append(name)
        if added.right is not None and ord(added.right) in cmap:
            after.setdefault(cmap[ord(added.right)], []).append(name)
    ids = face.font.getReverseGlyphMap(rebuild=True)
    for lookup in _kerning(face.font):
        for subtable in lookup.SubTable:
            covered = list(subtable.Coverage.glyphs)
            if subtable.Format == 1:
                _kern_by_glyph(subtable, covered, before, after, ids)
            else:
                _kern_by_class(subtable, covered, before, after)


def _kern_by_glyph(
    subtable: Any,  # noqa: ANN401 -- fontTools builds its tables dynamically
    covered: list[str],
    before: dict[str, list[str]],
    after: dict[str, list[str]],
    ids: dict[str, int],
) -> None:
    for pairs in subtable.PairSet:
        by_id = {ids[record.SecondGlyph]: record for record in pairs.PairValueRecord}
        for record in list(by_id.values()):
            for name in after.get(record.SecondGlyph, ()):
                same = type(record)()
                same.SecondGlyph = name
                same.Value1, same.Value2 = record.Value1, getattr(record, "Value2", None)
                by_id[ids[name]] = same
        pairs.PairValueRecord = [by_id[number] for number in sorted(by_id)]
        pairs.PairValueCount = len(by_id)
    rows = dict(zip(covered, subtable.PairSet, strict=True))
    for letter in covered:
        for name in before.get(letter, ()):
            rows[name] = rows[letter]
    subtable.Coverage.glyphs = sorted(rows, key=ids.__getitem__)
    subtable.PairSet = [rows[name] for name in subtable.Coverage.glyphs]
    subtable.PairSetCount = len(rows)


def _kern_by_class(
    subtable: Any,  # noqa: ANN401 -- fontTools builds its tables dynamically
    covered: list[str],
    before: dict[str, list[str]],
    after: dict[str, list[str]],
) -> None:
    added = [name for letter in covered for name in before.get(letter, ())]
    for definition, dressed in ((subtable.ClassDef1, before), (subtable.ClassDef2, after)):
        classes = definition.classDefs
        for letter, number in list(classes.items()):
            classes.update(dict.fromkeys(dressed.get(letter, ()), number))
    # Glyph identifiers rise with the code, and every added glyph is after Comic Neue's own.
    subtable.Coverage.glyphs = covered + sorted(added, key=lambda name: int(name[3:], 16))


def _pair_values(font: TTFont, firsts: list[str], seconds: list[str]) -> dict[str, list[int]]:
    """What a font's kerning adds between each of `firsts` and each of `seconds`.

    In each lookup, the first subtable that covers a pair decides it, a class pair of zero
    included: the rule of the format, which `scenet.solve.text` reads a face by too.
    """
    totals = {first: [0] * len(seconds) for first in firsts}
    for lookup in _kerning(font):
        tables = [getattr(table, "ExtSubTable", table) for table in lookup.SubTable]
        rows = [
            {glyph: number for number, glyph in enumerate(table.Coverage.glyphs)}
            if table.LookupType == 2
            else {}
            for table in tables
        ]
        for first in firsts:
            covering = [
                _row(table, first, row[first])
                for table, row in zip(tables, rows, strict=True)
                if first in row
            ]
            for index, second in enumerate(seconds):
                values = (row(second) for row in covering)
                totals[first][index] += next((v for v in values if v is not None), 0)
    return totals


def _row(table: Any, first: str, index: int) -> Callable[[str], int | None]:  # noqa: ANN401 -- fontTools builds its tables dynamically
    """One subtable's value for a glyph and each after it; `None` for a pair it does not cover."""
    if table.Format == 1:
        listed = {p.SecondGlyph: _advance(p.Value1) for p in table.PairSet[index].PairValueRecord}
        return listed.get
    records = table.Class1Record[table.ClassDef1.classDefs.get(first, 0)].Class2Record
    values = [_advance(record.Value1) for record in records]
    classes: dict[str, int] = table.ClassDef2.classDefs
    return lambda second: values[classes.get(second, 0)]


def _advance(value: Any) -> int:  # noqa: ANN401 -- as above
    return getattr(value, "XAdvance", 0) or 0


def _kern_other_scripts(face: Completion, named: dict[int, str]) -> None:
    """Kern Greek and Cyrillic, and what stands before and after a word, as Playpen Sans does.

    Each script has a lookup of its own. Comic Neue's kerns its quotation marks, and says that
    it adds nothing between one and a letter it does not know: a table after it in the same
    lookup would never be read for them, and so would the second script's after the first's.
    """
    source = face.small
    cmap = {**face.own.cmap, **named}
    before, after = ([ord(c) for c in codes] for codes in (BEFORE_A_WORD, AFTER_A_WORD))
    for script in GREEK, CYRILLIC:
        letters = [c for c in _codes(script) if c in named]
        # A letter with marks has the kerning of its letter, on the sides where it is that one.
        firsts = {c: ord(face.added[c].left or chr(c)) for c in letters}
        seconds = {c: ord(face.added[c].right or chr(c)) for c in letters}
        firsts = {c: d for c, d in firsts.items() if _cased(d) and d in source.cmap}
        seconds = {c: d for c, d in seconds.items() if _cased(d) and d in source.cmap}
        values = _pair_values(
            source.font,
            [source.cmap[c] for c in {*firsts.values(), *before}],
            [source.cmap[c] for c in [*seconds.values(), *after]],
        )
        # After an opening mark, only the letters: the rest is as Comic Neue has it.
        rows = {
            first: tuple(
                round(value * source.scale) if first not in before or place < len(seconds) else 0
                for place, value in enumerate(values[source.cmap[as_]])
            )
            for first, as_ in [*firsts.items(), *((c, c) for c in before)]
        }
        kerned = [*seconds, *after]
        _add_kerning(face.font, [_classes(rows, kerned, cmap)])


def _classes(rows: dict[int, tuple[int, ...]], seconds: list[int], cmap: dict[int, str]) -> Pairs:
    """A table of kerning, a row for each first character, as pairs of classes of glyphs."""
    places = {second: place for place, second in enumerate(seconds)}
    columns = {
        second: tuple(row[place] for row in rows.values()) for second, place in places.items()
    }
    pairs: Pairs = {}
    for first in _alike(rows):
        for second in _alike(columns):
            value = rows[first[0]][places[second[0]]]
            if value:
                together = (tuple(cmap[c] for c in first), tuple(cmap[c] for c in second))
                pairs[together] = (buildValue({"XAdvance": value}), None)
    return pairs


def _add_kerning(font: TTFont, tables: list[Pairs]) -> None:
    """Add a lookup of class pairs, whose values are added to those of the lookups before it."""
    table: Any = font["GPOS"].table
    glyphs = font.getReverseGlyphMap(rebuild=True)
    for record in table.FeatureList.FeatureRecord:
        if record.FeatureTag == "kern":
            record.Feature.LookupListIndex.append(len(table.LookupList.Lookup))
            record.Feature.LookupCount = len(record.Feature.LookupListIndex)
    subtables = [buildPairPosClassesSubtable(pairs, glyphs) for pairs in tables]
    table.LookupList.Lookup.append(buildLookup(subtables))
    table.LookupList.LookupCount = len(table.LookupList.Lookup)


def _room_for_marks(font: TTFont) -> None:
    """Set two letters further apart where a mark of one would lie on the other.

    A mark can be wider than the letter it is on: the tilde of `ĩ` reaches over the `f` before
    it, and Comic Neue's own `î` does too. Two letters stay as near as they are without marks.
    """
    cmap: dict[int, str] = font.getBestCmap() or {}
    tables: list[Pairs] = []
    for script, before, after in ROOM_FOR_MARKS:
        # Two codes can have one glyph, as `ţ` and `ț` do.
        by_glyph = {cmap[c]: c for c in _codes(script) if c in cmap and chr(c).isalpha()}
        letters = list(by_glyph.values())
        spacing = Spacing(
            font, [*letters, *(ord(c) for c in before)], [*letters, *(ord(c) for c in after)]
        )
        rows = {
            first: tuple(spacing.wanted(first, second) for second in spacing.seconds)
            for first in spacing.firsts
        }
        tables.append(_classes(rows, spacing.seconds, cmap))
    _add_kerning(font, tables)


class Spacing:
    """How near the characters of a line come to each other."""

    def __init__(self, font: TTFont, firsts: list[int], seconds: list[int]) -> None:
        """Measure every character, by itself."""
        cmap: dict[int, str] = font.getBestCmap() or {}
        source = Borrowed(font, 1)
        self.firsts, self.seconds = firsts, seconds
        self._places = {code: place for place, code in enumerate(seconds)}
        kerning = _pair_values(font, [cmap[c] for c in firsts], [cmap[c] for c in seconds])
        self._after = {
            c: [source.advance(cmap[c]) + value for value in kerning[cmap[c]]] for c in firsts
        }
        sides = {c: _sides(source.draw(cmap[c])) for c in {*firsts, *seconds}}
        self._starts = {c: lefts for c, (lefts, _) in sides.items()}
        self._ends = {c: rights for c, (_, rights) in sides.items()}
        self._leftmost = {c: min(lefts.values()) for c, lefts in self._starts.items()}
        self._rightmost = {c: max(rights.values()) for c, rights in self._ends.items()}
        letters = {c: ord(unicodedata.normalize("NFD", chr(c))[0]) for c in sides}
        self._bare = {c: letter if letter in sides else c for c, letter in letters.items()}

    def _gap(self, first: int, second: int) -> float:
        """The least room between two characters set side by side, `TOUCHING` or more alike."""
        along = self._after[first][self._places[second]]
        if along + self._leftmost[second] - self._rightmost[first] >= TOUCHING:
            return TOUCHING
        starts, ends = self._starts[second], self._ends[first]
        shared = (starts[band] - ends[band] for band in starts if band in ends)
        return min(TOUCHING, along + min(shared, default=TOUCHING))

    def wanted(self, first: int, second: int) -> int:
        """What to add between two characters for no mark to bring them nearer."""
        bare = self._bare[first], self._bare[second]
        # No word has a capital after a small letter often enough to be worth a pair.
        if bare == (first, second) or (chr(first).islower() and chr(second).isupper()):
            return 0
        there = self._gap(first, second)
        if there >= TOUCHING:
            return 0
        return STEP * max(0, math.ceil((self._gap(*bare) - there) / STEP))


def _sides(drawing: Drawing) -> tuple[dict[int, float], dict[int, float]]:
    """How far left, and how far right, an outline reaches in each band of its height."""
    lefts: dict[int, float] = {}
    rights: dict[int, float] = {}
    for contour in contours(drawing):
        points = _along(contour)
        for (x, y), (to_x, to_y) in zip(points, points[1:] + points[:1], strict=True):
            steps = max(1, math.ceil(2 * abs(to_y - y) / BAND))
            for step in range(steps + 1):
                at, band = x + (to_x - x) * step / steps, y + (to_y - y) * step / steps
                band = math.floor(band / BAND)
                lefts[band] = min(lefts.get(band, at), at)
                rights[band] = max(rights.get(band, at), at)
    # A band of room above and below, so that what is near a corner counts as beside it.
    wide = dict(rights)
    for band, x in rights.items():
        for near in (band - 1, band + 1):
            wide[near] = max(wide.get(near, x), x)
    return lefts, wide


def _along(contour: Drawing) -> list[tuple[float, float]]:
    """Points along a contour, near enough to each other to measure it by."""
    points: list[tuple[float, float]] = []
    for operation, given in contour:
        if operation in ("moveTo", "lineTo"):
            points.append(given[0])
        elif operation == "qCurveTo":
            curve = given
            if given[-1] is None:
                # A contour of curves alone starts midway between two of its handles.
                x, y = given[-2]
                points.append(((x + given[0][0]) / 2, (y + given[0][1]) / 2))
                curve = (*given[:-1], points[-1])
            for control, end in decomposeQuadraticSegment(curve):
                x, y = points[-1]
                for step in range(1, 5):
                    t = step / 4
                    a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
                    points.append(
                        (a * x + b * control[0] + c * end[0], a * y + b * control[1] + c * end[1])
                    )
    return points


def _cased(code: int) -> bool:
    return unicodedata.category(chr(code)) in ("Lu", "Ll")


def _alike(lines: dict[int, tuple[int, ...]]) -> list[list[int]]:
    """The codes whose whole line of kerning is the same, together; those with none left out."""
    groups: dict[tuple[int, ...], list[int]] = {}
    for code, line in lines.items():
        if any(line):
            groups.setdefault(line, []).append(code)
    return list(groups.values())


def _describe(font: TTFont, repairs: int) -> None:
    """Say in the font that it is an extended Comic Neue, by whom, and from what."""
    names: Any = font["name"]
    postscript = names.getDebugName(6)
    borrowed = [
        (path / "OFL.txt").read_text(encoding="utf-8").splitlines()[0]
        for path in sorted(BORROWED.iterdir())
        if path.is_dir()
    ]
    repaired = {1: "one character", 2: "two characters"}[repairs]
    said = {
        3: f"2.003;scenet {EXTENSION};{postscript}",
        5: f"Version 2.003; extended by Scenet contributors, {EXTENSION}",
        10: "Comic Neue with the Latin, Greek and Cyrillic letters and the signs it lacks, added "
        f"by Scenet contributors, and {repaired} put right. Portions: " + "; ".join(borrowed) + ".",
    }
    for number, text in said.items():
        names.removeNames(nameID=number)
        names.setName(text, number, 3, 1, 0x409)
    os2: Any = font["OS/2"]
    os2.recalcUnicodeRanges(font)
    os2.recalcCodePageRanges(font)
    os2.recalcAvgCharWidth(font)
    # What Windows clips to: the capital with two marks is taller than any upstream drew. The
    # line metrics, which set type, stay upstream's.
    glyphs: Any = font["glyf"]
    tops = [getattr(glyphs[name], "yMax", 0) for name in font.getGlyphOrder()]
    lows = [getattr(glyphs[name], "yMin", 0) for name in font.getGlyphOrder()]
    os2.usWinAscent = max(os2.usWinAscent, *tops)
    os2.usWinDescent = max(os2.usWinDescent, -min(lows))
    head: Any = font["head"]
    head.modified = MODIFIED
    # Bits 0 and 1: the baseline and the left bearings are at zero. The others are of hinting.
    head.flags &= 0b11


def build(folder: Path) -> None:
    """Write the three faces in a folder."""
    for name in SOURCES:
        read(name)
    folder.mkdir(parents=True, exist_ok=True)
    for name, recipe in RECIPES.items():
        font = complete(recipe)
        # fontTools packs the kerning with HarfBuzz where that is installed, into other bytes.
        font.cfg[USE_HARFBUZZ_REPACKER] = False
        font.save(str(folder / name))


def main(argv: list[str] | None = None) -> int:
    """Write the faces, or with `--check`, exit 1 when a committed one is stale."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a face is stale")
    args = parser.parse_args(argv)
    if not args.check:
        build(OUT)
        return 0
    with tempfile.TemporaryDirectory() as folder:
        build(Path(folder))
        stale = [n for n in RECIPES if (Path(folder) / n).read_bytes() != (OUT / n).read_bytes()]
    for name in stale:
        print(f"{name} is stale; run {Path(__file__).name}")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
