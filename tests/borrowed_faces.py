"""Fonts that are not the shipped family's, standing in for an author's own in tests.

Comic Neue, from the gallery's *Your own font* example: real files, measurably different from
the shipped faces, with their licence beside them, and already committed. Tests used to borrow
Source Sans Pro Semibold from the package that supplied the shipped family; that package is
no longer a dependency, since the shipped faces are vendored in Scenet itself (#435).
"""

from pathlib import Path

#: Where the gallery keeps the fonts its *Your own font* example declares.
GALLERY_FONTS = Path(__file__).resolve().parents[1] / "examples" / "gallery" / "fonts"

#: A regular face that is not the shipped one: `Comic Neue` `Regular`.
OTHER_REGULAR = GALLERY_FONTS / "ComicNeue-Regular.ttf"

#: An italic face that is not the shipped one: `Comic Neue` `Italic`.
OTHER_ITALIC = GALLERY_FONTS / "ComicNeue-Italic.ttf"
