"""What a puppet's part is filled with and outlined by, as the numbers a Core holds.

A puppet file names a value, a hue and a line, never a colour code or a width: `fill: dark`,
`hue: red`, `line: thin`. This is where a name becomes the grey, its twin colour and the panel
units that are drawn. It is artwork, so it runs after everything has been placed and nothing in
the solver reads it.

The values are fixed, unlike a backdrop's, which move with the hour: a character's hair is as
dark at noon as at midnight.
"""

from collections.abc import Mapping
from types import MappingProxyType

from scenet.assets.contract import HUED_FILLS, Fill, Hue, LineWeight

#: The grey each fill is drawn in, from pale to dark. `figure` is what every part was filled
#: with before a part could say, and `paper` and `ink` are the panel's own.
GREYS: Mapping[Fill, str] = MappingProxyType(
    {
        Fill.PAPER: "#ffffff",
        Fill.FIGURE: "#e8e6e1",
        Fill.LIGHT: "#bebebe",
        Fill.MID: "#808080",
        Fill.DARK: "#4a4a4a",
        Fill.INK: "#111111",
    }
)

#: Each hue's colours, one for each of `HUED_FILLS` in order: the twins of those greys, of the
#: same OKLab lightness, so a part is as light in colour as it is in grey. Made by
#: `scripts/make_palette.py`, never edited by hand.
HUED: Mapping[Hue, tuple[str, str, str, str]] = MappingProxyType(
    {
        Hue.RED: ("#ffdddb", "#fda29f", "#c65959", "#861c25"),
        Hue.ORANGE: ("#ffdfc8", "#ffa760", "#bc670c", "#703a00"),
        Hue.YELLOW: ("#ffe772", "#d6bf46", "#948001", "#564a01"),
        Hue.GREEN: ("#d3efd5", "#8ed197", "#489355", "#025a21"),
        Hue.BLUE: ("#d4e9ff", "#96c3f1", "#4284c5", "#004c85"),
        Hue.PURPLE: ("#ece0fe", "#c8b4e3", "#906db8", "#5a357d"),
        Hue.PINK: ("#ffdbeb", "#f89ec9", "#b4608a", "#772853"),
        Hue.BROWN: ("#f3e3d7", "#d9b79c", "#99795f", "#5e442f"),
    }
)

#: How wide each line is, in panel units: the same at every shot, as a pen's is, so a face in
#: close-up is not outlined with a brush. `regular` is what every figure was outlined with.
LINES: Mapping[LineWeight, float] = MappingProxyType(
    {
        LineWeight.NONE: 0.0,
        LineWeight.THIN: 1.5,
        LineWeight.REGULAR: 3.0,
        LineWeight.BOLD: 5.0,
    }
)


def twin(fill: Fill, hue: Hue | None) -> str:
    """The colour a fill turns to in a hue.

    Args:
        fill: The part's fill, one of `HUED_FILLS` when there is a hue.
        hue: Its hue, or `None`.

    Returns:
        A `#rrggbb` colour as light as the fill's grey, or `""` for a part of no hue, which is
        drawn in its grey whatever the palette.
    """
    return "" if hue is None else HUED[hue][HUED_FILLS.index(fill)]
