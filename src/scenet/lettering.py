"""An author's lettering face, read from the font files a document declares.

The shipped face is Source Sans Pro, which `THIRD_PARTY_NOTICES.md` already calls a
placeholder; its files, and the display face's, are part of this package. The faces
letterers actually use -- Blambot's, Comicraft's -- are commercial or free only on their own
terms, so the project can never ship one; an author can declare one.
`lettering: {font: ...}` names the files, and this module reads them.

Two choices are made here and nowhere else:

- **A font is known by its bytes.** Files are cached by the digest of what is in them,
  not by where they are, so a file replaced in place -- the playground does it on every
  upload -- is read again; and Panel Core records the digest, so a drawing can refuse a
  file that merely shares a name with the one that was measured.
- **A face the document does not name stands in from one it does.** Italic captions fall
  back to the regular face, emphasis to the italic and then the regular: a family drawn
  from one file is a whole family, which a mix of the author's face and the shipped one
  would not be. The compiler says so when a stand-in is actually used. The display face
  is the exception: sound effects are not text, so an author's text faces never stand in
  for it, and it stays Bangers unless the document names one of its own.

Every failure -- a path that is absolute or has no folder to be read from, a file that is
missing, a file that is not a font -- is rule `font-file`, located at the face it names.
"""

from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from scenet import limits
from scenet.core import PanelCore
from scenet.errors import PanelSyntaxError, RenderError
from scenet.ir import Face, LetteringSpec
from scenet.paths import Folder, read_relative
from scenet.solve.text import FontMetrics, Typeface

__all__ = ["FONT_RULE", "Lettering", "load_font", "shipped_by_digest", "typeface_for"]

#: The rule every font fault is reported under.
FONT_RULE = "font-file"

#: How many faces a document declared are kept, parsed, for the next compile that
#: declares the same bytes. A server compiling documents from many users would otherwise
#: keep every face it was ever sent, for the life of the process.
FONT_CACHE_ENTRIES = 32

#: Fonts read lately, by the digest of their bytes, the one used last at the end.
_BY_CONTENT: OrderedDict[str, FontMetrics] = OrderedDict()


@dataclass(frozen=True, slots=True)
class Lettering:
    """A panel's lettering family, read.

    Attributes:
        typeface: Every face, the author's where they named one.
        declared: The faces the document named a file for. Empty when it named none and
            letters in the shipped family.
    """

    typeface: Typeface
    declared: frozenset[Face] = frozenset()

    def stands_in(self, face: Face) -> bool:
        """Whether `face` is set in another face, because the document named no file for it."""
        return bool(self.declared) and face not in self.declared


def load_font(declared: str, base: Folder | None, *, loc: tuple[str | int, ...]) -> FontMetrics:
    """Read one declared font file.

    Args:
        declared: The path as the document wrote it.
        base: The document's folder, or the files sent with it.
        loc: Where in the document it was written, for the finding.

    Returns:
        Its metrics, shared with every other document declaring the same bytes.

    Raises:
        PanelSyntaxError: Rule `font-file`. The message names the path as written, never
            as resolved: findings are output too, and an absolute path in one would make
            it differ between two checkouts.
    """
    data = read_relative(
        declared, base, what="font", rule=FONT_RULE, loc=loc, limit=limits.FONT_BYTES
    )

    digest = FontMetrics.digest(data)
    # Taken out and put back at the end, the one used last: each step alone, so that another
    # thread letting it go between them costs a parse, never an error.
    known = _BY_CONTENT.pop(digest, None)
    if known is not None:
        _BY_CONTENT[digest] = known
        return known
    try:
        metrics = FontMetrics(Path(declared), data=data)
        # What fontTools would read later, read now: a table that fails is this finding,
        # at the face, rather than a failure half way through a compile (#378).
        metrics.probe()
    # A file that is not a font can fail inside fontTools in more ways than it documents,
    # and the bytes came from whoever wrote the document. Whatever the failure, the
    # answer to the author is the same.
    except Exception as exc:
        raise PanelSyntaxError(
            f"font file {declared!r} is not a font that can be measured: a TrueType or "
            "OpenType file with a Unicode character map is needed",
            rule=FONT_RULE,
            loc=loc,
        ) from exc
    _BY_CONTENT[metrics.sha256] = metrics
    # The one used longest ago is first; another thread may have let it go already.
    while len(_BY_CONTENT) > FONT_CACHE_ENTRIES:
        try:
            del _BY_CONTENT[next(iter(_BY_CONTENT))]
        except (KeyError, StopIteration, RuntimeError):
            break
    return metrics


def typeface_for(spec: LetteringSpec, base: Folder | None) -> Lettering:
    """The family a panel letters in: the shipped one, or the files it declares.

    Args:
        spec: The panel's `lettering` block.
        base: The document's folder, the files sent with it, or `None` for text with
            neither.

    Returns:
        The family, and which faces were named.

    Raises:
        PanelSyntaxError: Rule `font-file`, for the first face that cannot be read.

    Example:
        >>> from scenet import LetteringSpec
        >>> from scenet.lettering import typeface_for
        >>> typeface_for(LetteringSpec(), None).declared
        frozenset()
    """
    font = spec.font
    if font is None:
        return Lettering(Typeface())
    where = ("lettering", "font")
    regular = load_font(font.regular, base, loc=(*where, "regular"))
    italic = load_font(font.italic, base, loc=(*where, "italic")) if font.italic else None
    bold_italic = (
        load_font(font.bold_italic, base, loc=(*where, "bold_italic")) if font.bold_italic else None
    )
    display = load_font(font.display, base, loc=(*where, "display")) if font.display else None
    declared = {Face.REGULAR}
    if display is not None:
        declared.add(Face.DISPLAY)
    if italic is not None:
        declared.add(Face.ITALIC)
    if bold_italic is not None:
        declared.add(Face.BOLD_ITALIC)
    return Lettering(
        Typeface(
            regular=regular,
            italic=italic or regular,
            bold_italic=bold_italic or italic or regular,
            display=display,
        ),
        frozenset(declared),
    )


def shipped_by_digest() -> dict[str, FontMetrics]:
    """The faces this Scenet ships, by the digest of their files: what a Core names them by.

    Example:
        >>> from scenet.lettering import shipped_by_digest
        >>> sorted(font.family for font in shipped_by_digest().values())
        ['Bangers', 'Source Sans Pro', 'Source Sans Pro', 'Source Sans Pro']
    """
    shipped = Typeface()
    return {metrics.sha256: metrics for metrics in map(shipped.face, Face)}


def typeface_of(
    core: PanelCore,
    *,
    metrics: FontMetrics | None = None,
    fonts: Mapping[str, FontMetrics] | None = None,
) -> Typeface:
    """The family a Core's lettering was measured in, found by the digest each face is named by.

    Args:
        core: The compiled panel.
        metrics: A regular face given by hand, as it was given to the compile.
        fonts: Declared fonts by digest.

    Returns:
        The family, with each face the Core names in the font of its digest -- one handed
        over, or one this Scenet ships.

    Raises:
        RenderError: A face the Core names is in none of the fonts given, and is not a face
            this Scenet ships -- an author's font not handed over, or a shipped face of
            another release.
    """
    family = Typeface(regular=metrics)
    available = dict(fonts or {})
    if metrics is not None:
        available.setdefault(metrics.sha256, metrics)
    shipped: dict[str, FontMetrics] | None = None
    for face, font in core.fonts.items():
        found = available.get(font.sha256)
        if found is None:
            shipped = shipped if shipped is not None else shipped_by_digest()
            found = shipped.get(font.sha256)
        if found is None:
            raise RenderError(
                f"this panel's {face.value.replace('_', ' ')} face was lettered in "
                f"{font.family} {font.style} (sha256 {font.sha256[:12]}), and that font was "
                "not given to the renderer, nor is it one this Scenet ships; pass the fonts "
                "its compile returned as `fonts=`, or compile the source again with this Scenet"
            )
        family = replace(family, **{face.value: found})
    return family
