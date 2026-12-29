"""Fonts that are not the default family's, standing in for an author's own in tests.

Both are measurably different from the faces dialogue and captions are lettered in when a
document names no font. The regular one is not shipped either, so a renderer that is not handed
it has to refuse it: Comic Neue Bold, from the gallery's *Your own font* example, already
committed with its licence beside it. The family is the default's own, and the file is not.
"""

from pathlib import Path

from scenet.ir import Face
from scenet.solve.text import FORMER_FACES

#: Where the gallery keeps the fonts its *Your own font* example declares.
GALLERY_FONTS = Path(__file__).resolve().parents[1] / "examples" / "gallery" / "fonts"

#: A face that Scenet does not ship: `Comic Neue` `Bold`.
OTHER_REGULAR = GALLERY_FONTS / "ComicNeue-Bold.ttf"

#: An italic face that is not the default one: `Source Sans Pro` `Italic`, which Scenet
#: ships for the Cores that name it.
OTHER_ITALIC = FORMER_FACES[Face.ITALIC]
