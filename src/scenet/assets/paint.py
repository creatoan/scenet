"""What a puppet's part is filled with and outlined by, as the numbers a Core holds.

A puppet file names a value and a line, never a colour code or a width: `fill: dark`,
`line: thin`. This is where a name becomes the grey and the panel units that are drawn. It is
artwork, so it runs after everything has been placed and nothing in the solver reads it.

The values are fixed, unlike a backdrop's, which move with the hour: a character's hair is as
dark at noon as at midnight.
"""

from collections.abc import Mapping
from types import MappingProxyType

from scenet.assets.contract import Fill, LineWeight

#: The grey each fill is drawn in, from pale to dark. `figure` is what every part was filled
#: with before a part could say, and `paper` and `ink` are the panel's own.
GREYS: Mapping[Fill, str] = MappingProxyType(
    {
        Fill.PAPER: "#ffffff",
        Fill.LIGHT: "#f5f5f5",
        Fill.FIGURE: "#e8e6e1",
        Fill.MID: "#a6a6a6",
        Fill.DARK: "#555555",
        Fill.INK: "#111111",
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
