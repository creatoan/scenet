"""An author's lettering face, read from the font files a document declares.

The shipped face is Comic Neue; its files, and the display face's, are part of this package,
as are those of Source Sans Pro, the default up to 0.17, for the Cores that name them. The faces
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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from scenet import limits
from scenet.core import PanelCore
from scenet.errors import MalformedAssetError, PanelSyntaxError, RenderError
from scenet.ir import (
    CaptionEvent,
    Face,
    FontSpec,
    LetteringSpec,
    ScriptEvent,
    SfxEvent,
    font_written_at,
)
from scenet.paths import Folder, read_relative
from scenet.safe_yaml import echo, echo_quoted
from scenet.solve.text import (
    CLOSING_QUOTE,
    FORMER_FACES,
    OPENING_QUOTE,
    SHIPPED_FACES,
    ExtendedOutlinesError,
    FontMetrics,
    TooLargeError,
    Typeface,
    VariableCompositesError,
    ignorable,
    is_space,
    lettered,
    load_metrics,
)

__all__ = [
    "FONT_RULE",
    "MISSING_GLYPH_RULE",
    "Font",
    "Lettering",
    "load_font",
    "missing_glyphs",
    "shipped_by_digest",
    "typeface_for",
]

#: The rule every font fault is reported under.
FONT_RULE = "font-file"

#: The rule for a character the face that letters it has no glyph for.
MISSING_GLYPH_RULE = "missing-glyph"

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
    known = _recalled(digest)
    if known is not None:
        return known
    try:
        return _parsed(data, Path(declared))
    # A file that is not a font can fail inside fontTools in more ways than it documents,
    # and the bytes came from whoever wrote the document. Whatever the failure, the
    # answer to the author is the same.
    except Exception as exc:
        why = (
            exc.why
            if isinstance(exc, TooLargeError | VariableCompositesError | ExtendedOutlinesError)
            else "is not a font that can be measured: a TrueType or OpenType file with a "
            "Unicode character map is needed"
        )
        raise PanelSyntaxError(
            f"font file {echo_quoted(declared)} {why}", rule=FONT_RULE, loc=loc
        ) from exc


def draw_lettering(
    script: Sequence[ScriptEvent],
    family: Typeface,
    font: FontSpec | None,
    *,
    given: bool = False,
) -> None:
    """Draw each letter the script sets in a face Scenet does not ship.

    Reading a face draws the letters of most lettering. Any other was first drawn by a
    renderer, where one past a bound or damaged was no finding about the document: it is
    drawn here, and kept, so that `check` refuses what `build` would. Each file's letters
    are counted against its budget before any is drawn.

    Called once no character of the script is missing from its face, which is said first.

    Args:
        script: A panel's script.
        family: The family it is lettered in.
        font: The faces the document declares, whose keys a finding names.
        given: Whether a caller gave the regular face, which no key names.

    Raises:
        PanelSyntaxError: Rule `font-file`, at the key that declared the face.
        MalformedAssetError: Rule `font-file`, for a face no key of the document declared.
    """
    # Each letter of each face once, in the order first met: a panel says most of them often.
    met: dict[tuple[Face, str], None] = {}
    for index in range(len(script)):
        text = lettered(script, index)
        met.update(dict.fromkeys(zip(text.faces, family.letters(text), strict=True)))
    # By the bytes of its file, as print embeds it: each letter with the face first setting it.
    shipped = set(SHIPPED_FACES.values())
    files: dict[str, tuple[FontMetrics, dict[str, Face]]] = {}
    for face, character in met:
        # No renderer draws any other white space: a line breaks there, or a space is drawn.
        # Nor a mark its letter has taken.
        if not character or (character.isspace() and character != " "):
            continue
        metrics = family.face(face)
        if metrics.path not in shipped:
            files.setdefault(metrics.sha256, (metrics, {}))[1].setdefault(character, face)
    for metrics, letters in files.values():
        found = metrics.unbounded("".join(letters))
        if found is not None:
            character, refusal = found
            face = letters[character] if character else next(iter(letters.values()))
            raise _undrawn(refusal, character, face, font, given=given)
    for metrics, letters in files.values():
        for character, face in letters.items():
            try:
                metrics.outline(character)
            except MalformedAssetError as exc:
                raise _undrawn(exc, character, face, font, given=given) from exc


def _undrawn(
    refusal: MalformedAssetError,
    character: str,
    face: Face,
    font: FontSpec | None,
    *,
    given: bool,
) -> MalformedAssetError | PanelSyntaxError:
    """The finding for a face that cannot draw a letter of a panel, or all of its letters.

    Args:
        refusal: What the face said.
        character: The letter it is of, or `""` for what the letters add up to.
        face: The face that set it.
        font: The faces the document declares.
        given: Whether a caller gave the regular face.
    """
    why = (
        refusal.why
        if isinstance(refusal, TooLargeError)
        else "cannot be drawn: its outlines cannot be read"
    )
    if character:
        why += f" (drawing {character!r}, U+{ord(character):04X})"
    if font is None or (given and face is Face.REGULAR):
        return MalformedAssetError(f"this font {why}", rule=FONT_RULE)
    # A face no key names is standing in: italic for bold italic, or regular.
    role = face if getattr(font, face.value) is not None else Face.REGULAR
    if face is Face.BOLD_ITALIC and font.bold_italic is None and font.italic:
        role = Face.ITALIC
    return PanelSyntaxError(
        f"font file {echo_quoted(getattr(font, role.value))} {why}",
        rule=FONT_RULE,
        loc=font_written_at(font, role),
    )


def _recalled(digest: str) -> FontMetrics | None:
    """The font of these bytes, if one was read lately: parsed once, whoever reads it next."""
    # Taken out and put back at the end, the one used last: each step alone, so that another
    # thread letting it go between them costs a parse, never an error.
    known = _BY_CONTENT.pop(digest, None)
    if known is not None:
        _BY_CONTENT[digest] = known
    return known


def _parsed(data: bytes, name: Path | None = None) -> FontMetrics:
    """Read a font's bytes, probe them, and keep them for the next to ask by their digest.

    Args:
        data: The font file's bytes.
        name: The path a document wrote for them; `None` for bytes handed over in Python,
            which go by their family and style instead.

    Raises:
        MalformedAssetError: The bytes are not a font that can be measured. So can
            anything fontTools raises on bytes that are none.
    """
    metrics = FontMetrics(name if name is not None else Path("font"), data=data)
    if name is None:
        # Only a name, for a message about the face: no path reaches any output.
        metrics.path = Path(f"{metrics.family} {metrics.style}")
    # What fontTools would read later, read now: a table that fails is a finding about the
    # face, rather than a failure half way through a compile (#378).
    metrics.probe()
    _BY_CONTENT[metrics.sha256] = metrics
    # The one used longest ago is first; another thread may have let it go already.
    while len(_BY_CONTENT) > FONT_CACHE_ENTRIES:
        try:
            del _BY_CONTENT[next(iter(_BY_CONTENT))]
        except (KeyError, StopIteration, RuntimeError):
            break
    return metrics


@dataclass(frozen=True, slots=True, kw_only=True)
class Font:
    r"""A font file, read: what a compile letters in when `font=` gives it one.

    Opaque: it says what it is, and is otherwise only handed to a compile. Read one with
    :meth:`from_bytes`; Scenet never looks a font up on the system, because what is measured
    has to be what is drawn, everywhere. A font is its bytes: two read from the same bytes
    are equal, and a Core names the face by their digest. The compile hands the bytes back in
    :attr:`CompileResult.resources <scenet.pipeline.CompileResult.resources>`, where every
    renderer finds them.

    Attributes:
        family: The family name from the font's `name` table; for a font with none, the first
            twelve characters of its digest.
        style: The style within the family: `Regular`, `Italic`, `Bold Italic`.
        sha256: The digest of the bytes, in hex: what Panel Core names the face by.

    Example:
        >>> import scenet
        >>> from scenet import Font, render
        >>> from scenet.solve.text import DEFAULT_FONT_PATH
        >>> font = Font.from_bytes(DEFAULT_FONT_PATH.read_bytes())
        >>> font.family, font.style
        ('Comic Neue', 'Regular')
        >>> said = "cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: Hi.}}]"
        >>> result = scenet.compile_panel(said, font=font)
        >>> result.core.fonts["regular"].sha256 == font.sha256
        True
        >>> svg = render(result.core, resources=result.resources)

    See Also:
        :class:`FontSpec <scenet.ir.FontSpec>`, a font a document declares instead.
    """

    family: str
    style: str
    sha256: str
    #: The font read for measuring: internal, set by `from_bytes` alone and never an argument,
    #: so a font cannot name one file and measure another.
    _metrics: FontMetrics = field(init=False, repr=False, compare=False)

    @classmethod
    def from_bytes(cls, data: bytes, /) -> "Font":
        """Read a font from its file's bytes.

        Args:
            data: A TrueType or OpenType file, read whole. Read once: the same bytes read
                again, or declared by a document, are not parsed a second time while they
                stay among the faces read lately.

        Returns:
            The font.

        Raises:
            MalformedAssetError: Rule `font-file`: the bytes are not a TrueType or OpenType
                font with a Unicode character map, a table or a glyph of it cannot be read,
                a glyph or its letters are too large to letter with, it draws letters
                from variable composites, or its only outlines are in `GLYF` and the
                installed fontTools is older than 4.68. Also a `ValueError`.

        Example:
            >>> from scenet import Font, MalformedAssetError
            >>> try:
            ...     Font.from_bytes(b"not a font")
            ... except MalformedAssetError as exc:
            ...     print(exc.rule)
            font-file
        """
        digest = FontMetrics.digest(data)
        metrics = _recalled(digest)
        if metrics is None:
            try:
                metrics = _parsed(bytes(data))
            # Whatever fontTools raises on bytes that are no font, the answer is the same.
            except Exception as exc:
                why = (
                    f"this font {exc.why}"
                    if isinstance(
                        exc, TooLargeError | VariableCompositesError | ExtendedOutlinesError
                    )
                    else "these bytes are not a font that can be measured: a TrueType or "
                    "OpenType file with a Unicode character map is needed"
                )
                raise MalformedAssetError(why, rule=FONT_RULE) from exc
        font = cls(family=metrics.family, style=metrics.style, sha256=digest)
        object.__setattr__(font, "_metrics", metrics)
        return font


def measured(font: Font) -> FontMetrics:
    """The font read for measuring, inside a :class:`Font`: what a compile letters with.

    Raises:
        MalformedAssetError: Rule `font-file`: the font was built by hand, not read with
            :meth:`Font.from_bytes`, so there is nothing to measure with.
    """
    # Opaque to callers, not to this module, which made it.
    metrics: FontMetrics | None = getattr(font, "_metrics", None)
    if metrics is None:
        raise MalformedAssetError(
            "this Font was built field by field, and has no font file behind it to measure "
            "with: read one from the file's bytes, with Font.from_bytes",
            rule=FONT_RULE,
        )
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
    regular = load_font(font.regular, base, loc=font_written_at(font, Face.REGULAR))
    italic = (
        load_font(font.italic, base, loc=font_written_at(font, Face.ITALIC))
        if font.italic
        else None
    )
    bold_italic = (
        load_font(font.bold_italic, base, loc=font_written_at(font, Face.BOLD_ITALIC))
        if font.bold_italic
        else None
    )
    display = (
        load_font(font.display, base, loc=font_written_at(font, Face.DISPLAY))
        if font.display
        else None
    )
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

    The faces of the default family, and those of the one before it, which a Core compiled by
    an earlier release names.

    Example:
        >>> from scenet.lettering import shipped_by_digest
        >>> sorted({font.family for font in shipped_by_digest().values()})
        ['Bangers', 'Comic Neue', 'Source Sans Pro']
    """
    shipped = Typeface()
    former = (load_metrics(str(path)) for path in FORMER_FACES.values())
    return {metrics.sha256: metrics for metrics in (*map(shipped.face, Face), *former)}


def typeface_of(core: PanelCore, resources: Mapping[str, bytes] | None = None) -> Typeface:
    """The family a Core's lettering was measured in, found by the digest each face is named by.

    A face is looked up in `resources` first, then among the faces this Scenet ships. Bytes
    are parsed once per digest, while they stay among the faces read lately: a renderer
    called again on the same Core reads no font again.

    Args:
        core: The compiled panel.
        resources: The files its compile handed back, by digest.

    Returns:
        The family, with each face the Core names in the font of its digest -- one handed
        over, or one this Scenet ships.

    Raises:
        RenderError: A face the Core names is in none of the resources given, and is not a
            face this Scenet ships -- an author's font not handed over, or a shipped face of
            another release; or the bytes given under its digest are not the font of that
            digest.
    """
    family = Typeface()
    given = resources or {}
    shipped: dict[str, FontMetrics] | None = None
    for face, font in core.fonts.items():
        named = face.value.replace("_", " ")
        data = given.get(font.sha256)
        found: FontMetrics | None = None
        # Only what was handed over, and checked on every call: a font read earlier in the
        # process saves a parse, never a check, so what a call draws or refuses depends on its
        # arguments and on nothing before it.
        if data is not None:
            if FontMetrics.digest(data) != font.sha256:
                raise RenderError(
                    f"this panel's {named} face was lettered in {echo(font.family)} "
                    f"{echo(font.style)} (sha256 {font.sha256[:12]}), and the bytes given under "
                    "that digest in `resources=` are another file; pass the resources its compile "
                    "returned"
                )
            found = _recalled(font.sha256)
            if found is None:
                try:
                    found = _parsed(bytes(data))
                except (TooLargeError, VariableCompositesError, ExtendedOutlinesError) as exc:
                    raise RenderError(
                        f"this panel's {named} face names sha256 {font.sha256[:12]}, and the "
                        f"font given under that digest in `resources=` {exc.why}"
                    ) from exc
                # A Core edited by hand can name the digest of bytes that are no font; whatever
                # fontTools raises on them, the call is what is wrong.
                except Exception as exc:
                    raise RenderError(
                        f"this panel's {named} face names sha256 {font.sha256[:12]}, and the "
                        "bytes given under that digest in `resources=` are not a font that can "
                        "be measured; pass the resources its compile returned"
                    ) from exc
        if found is None:
            shipped = shipped if shipped is not None else shipped_by_digest()
            found = shipped.get(font.sha256)
        if found is None:
            raise RenderError(
                f"this panel's {named} face was lettered in {echo(font.family)} {echo(font.style)} "
                f"(sha256 {font.sha256[:12]}), and that font is not in `resources=`, nor is it one "
                "this Scenet ships; pass the resources its compile returned as `resources=`, or "
                "compile the source again with this Scenet"
            )
        family = replace(family, **{face.value: found})
    return family


def missing_glyphs(
    script: Sequence[ScriptEvent], family: Typeface
) -> list[tuple[tuple[str | int, ...], str]]:
    """Every lettered text with a character its face has no glyph for, and what to say.

    Each text is read as :func:`lettered <scenet.solve.text.lettered>` reads it for the
    solver: every character in the face that letters it, the quotation marks Scenet adds to
    a spoken caption included. A character is there when the face has a glyph for it, not
    `.notdef`. A space may be missing, for the face sets it as wide as its word space; so
    may a default-ignorable character such as a joiner or a variation selector, which takes
    no room. Neither is drawn. A letter
    and the marks after it are read as the one letter they make, when the face has it, as
    :meth:`FontMetrics.letters <scenet.solve.text.FontMetrics.letters>` says; any other mark
    is a character of its own.

    Args:
        script: A panel's script.
        family: The family it is lettered in, with any face standing in for another.

    Returns:
        One `(path, message)` for each text that misses any, in script order: its path
        within the panel, and a message naming each missing character once, with its code
        point, and the face.

    Example:
        >>> from scenet import SayEvent
        >>> from scenet.lettering import missing_glyphs
        >>> from scenet.solve.text import Typeface
        >>> [(path, message)] = missing_glyphs((SayEvent(by="a", text="Kanji \u6f22"),), Typeface())
        >>> path
        ('script', 0, 'say', 'text')
        >>> "U+6F22" in message and "Comic Neue Regular" in message
        True
    """
    found: list[tuple[tuple[str | int, ...], str]] = []
    for index, event in enumerate(script):
        text = lettered(script, index)
        lacking: dict[Face, list[str]] = {}
        for character, face in zip(family.letters(text), text.faces, strict=True):
            if not character or is_space(character) or ignorable(character):
                continue
            if family.face(face).has(character):
                continue
            missing = lacking.setdefault(face, [])
            if character not in missing:
                missing.append(character)
        if not lacking:
            continue
        what = (
            "sound effect"
            if isinstance(event, SfxEvent)
            else "caption"
            if isinstance(event, CaptionEvent)
            else "balloon"
        )
        added = isinstance(event, CaptionEvent) and event.kind.is_quoted
        said = "; ".join(
            _lacking(characters, family.face(face), face, what, event.text if added else None)
            for face, characters in lacking.items()
        )
        found.append((("script", index, event.verb, "text"), said))
    return found


#: How many of the characters a face lacks a finding names, before it says how many more.
_GLYPHS_NAMED = 20


def _lacking(
    characters: list[str], metrics: FontMetrics, face: Face, what: str, quoted: str | None
) -> str:
    """What to say of the characters one face of a text lacks."""
    named = []
    for character in characters:
        name = f"{character!r} (U+{ord(character):04X})"
        scenets = character in (OPENING_QUOTE, CLOSING_QUOTE) and character not in (quoted or "")
        if quoted is not None and scenets:
            name += ", a quotation mark Scenet adds to a spoken caption"
        named.append(name)
    if len(named) > _GLYPHS_NAMED:
        named[_GLYPHS_NAMED:] = [f"{len(named) - _GLYPHS_NAMED} more"]
    listed = named[0] if len(named) == 1 else f"{', '.join(named[:-1])} and {named[-1]}"
    verb = "has" if len(named) == 1 else "have"
    role = face.value.replace("_", " ")
    return (
        f"{listed} {verb} no glyph in {echo(metrics.family)} {echo(metrics.style)}, the {role} "
        f"face this {what} is lettered in, so {'it' if len(named) == 1 else 'they'} would not be "
        "drawn"
    )
