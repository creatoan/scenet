"""Every exception Scenet raises, in one place.

A library that scatters its exception types across the modules that happen to raise
them forces callers to import from six places to write one `except` clause. Every error
Scenet raises is a :exc:`ScenetError`, and every one a caller can catch by name is
imported from `scenet`, so that ::

    except ScenetError:

catches every error a public function raises for bad input, a bad file or a call that
cannot be honoured, and nothing that is not Scenet's: a `ValueError` from elsewhere in
your program goes past it.

Two things are not covered, by design:

- Building a model yourself -- `PanelIR(...)`, `CameraSpec(...)` -- validates it as
  pydantic does, and raises pydantic's `ValidationError`, a `ValueError`. Scenet's own
  frontends turn that into a :exc:`PanelSyntaxError` with a location.
- A bug in Scenet -- an invariant of its own that fails -- is not your input's fault, and
  is not dressed up as if it were.

The hierarchy answers the question a caller actually has, which is *whose fault is it*::

    ScenetError
    |-- SourceError        the document is wrong -- report it to whoever wrote the panel
    |   |-- PanelSyntaxError, ScriptSyntaxError, CompositionError
    |   `-- CoreSyntaxError    a Panel or Page Core document that does not read back
    |-- SolverError        the document is fine, but no layout satisfies it
    |   `-- LayoutError, BalloonPlacementError, SfxPlacementError
    |-- AssetError         a puppet or a font is missing or malformed
    |   |-- UnknownPuppetError, UnknownPoseError, UnknownExpressionError
    |   `-- MalformedAssetError
    |-- FileReadError      a file a call names cannot be read
    |   `-- MissingFileError
    |-- RenderError        a renderer was not handed what the drawing needs
    |-- UnknownActorError  a Panel Core asked for an actor it does not hold
    |-- LimitsError        a host asked for limits that are none
    `-- RuleViolationError a rule broken inside validation, which pydantic wraps

Each also inherits the built-in exception a caller would have reached for before this
module existed -- `SourceError` is a `ValueError`, `UnknownPuppetError` a `KeyError`,
`MissingFileError` a `FileNotFoundError` -- so pre-existing `except ValueError` handlers
keep working unchanged.

.. rubric:: What every error says about itself

Every one is built knowing the whole account, and carries it as data as well as prose:

- `rule`, the id of the rule it broke, from :data:`RULES <scenet.diagnostics.RULES>`:
  `unknown-pose`, `balloon-placement`. An error about the call rather than the document
  has one too: `render-input`, `file-read`.
- `loc`, the path to the value at fault, from the top of the document, in pydantic's `loc`
  form: `("panels", "two", "cast", "a", "pose")`. Empty for the document as a whole, or for
  an error about the call.
- `source`, the file the document was read from; `None` for text compiled in memory.
- `panel`, the panel of a scene or a comic script being compiled when it was raised;
  `None` for a lone panel, and for an error raised reading the document.
- `findings`, every fault it stands for, as the
  :class:`Diagnostic <scenet.diagnostics.Diagnostic>` `scenet check` reports: one, built
  from the four above, unless validation found several.

No error is amended once raised: a compile names the file and the panel it is compiling
with `scenet.errors.compiling`, and every error built inside reads them from there.
"""

import dataclasses
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from scenet.findings import Diagnostic
from scenet.frontends.positions import Position, Region

__all__ = [
    "AssetError",
    "BalloonPlacementError",
    "CompositionError",
    "CoreSyntaxError",
    "FileReadError",
    "LayoutError",
    "LimitsError",
    "MalformedAssetError",
    "MissingFileError",
    "PanelSyntaxError",
    "RenderError",
    "RuleViolationError",
    "ScenetError",
    "ScriptSyntaxError",
    "SfxPlacementError",
    "SolverError",
    "SourceError",
    "UnknownActorError",
    "UnknownExpressionError",
    "UnknownPoseError",
    "UnknownPuppetError",
]


@dataclass(frozen=True, slots=True)
class _Compiling:
    """What is being compiled, for every error raised while it is."""

    source: Path | None = None
    panel: str | None = None
    place: Callable[[tuple[str | int, ...]], tuple[str | int, ...]] | None = None

    def placed(self, loc: tuple[str | int, ...]) -> tuple[str | int, ...]:
        """A path from the top of the panel, made one from the top of the document."""
        return loc if self.place is None else self.place(loc)


# Frozen, so the default is never changed in place, which is what B039 guards against.
_COMPILING: ContextVar[_Compiling] = ContextVar("scenet_compiling", default=_Compiling())  # noqa: B039


@contextmanager
def compiling(
    *,
    source: Path | None = None,
    panel: str | None = None,
    place: Callable[[tuple[str | int, ...]], tuple[str | int, ...]] | None = None,
) -> Generator[None, None, None]:
    """Name what is being compiled, for every error built while it is.

    An error built inside takes its `source` and its `panel` from here, unless it was given
    its own, and its `loc`, a path in the panel, is the one `place` gives: where the document
    writes that value, in the panel or beside every panel. So an error raised deep in the
    solver, which knows its panel's actor and nothing of the document around it, still says
    which file, which panel and where -- and nobody writes any of it onto the error once
    raised.

    Args:
        source: The document's file, or `None` to keep the one already named.
        panel: The panel being compiled, or `None` to keep the one already named.
        place: What gives a path in that panel its place in the document, or `None` to keep
            the one already named.
    """
    outer = _COMPILING.get()
    token = _COMPILING.set(
        _Compiling(
            source=source if source is not None else outer.source,
            panel=panel if panel is not None else outer.panel,
            place=place if place is not None else outer.place,
        )
    )
    try:
        yield
    finally:
        _COMPILING.reset(token)


@contextmanager
def apart() -> Generator[None, None, None]:
    """Name nothing that is being compiled, for errors built about another file than the document.

    A validator of a file the document names says where in *that* file it is wrong. Placed in the
    panel being compiled, its path would lead nowhere there, and would name the panel.
    """
    token = _COMPILING.set(_Compiling())
    try:
        yield
    finally:
        _COMPILING.reset(token)


class ScenetError(Exception):
    """Root of every error Scenet raises.

    Catch this to handle anything the compiler can go wrong with, without having to
    enumerate the specific cases or accidentally swallowing an unrelated `ValueError`
    from elsewhere in your program.

    Example:
        >>> import scenet
        >>> from scenet import ScenetError
        >>> try:
        ...     scenet.compile_panel(
        ...         "{panel: {size: [1000, 1000]}, cast: {ghost: {reference: nobody}}}"
        ...     )
        ... except ScenetError as exc:
        ...     print(type(exc).__name__, exc.rule, exc.loc)
        UnknownPuppetError unknown-puppet ('cast', 'ghost', 'reference')

    See Also:
        :exc:`SourceError <scenet.errors.SourceError>`, for the "bad document" branch.
        :exc:`SolverError <scenet.errors.SolverError>`, for the "impossible layout" branch.
        :class:`Diagnostic <scenet.diagnostics.Diagnostic>`, what each of its findings is.

    Attributes:
        rule: The id of the rule it broke, from :data:`RULES <scenet.diagnostics.RULES>`:
            the one it was built with, else its class's :attr:`RULE`. Stable across
            releases, where the message is not.
        loc: Path to the value at fault from the top of the document, in pydantic's `loc`
            form. Empty for the document as a whole, or an error about the call.
        source: The file the document was read from, or `None` for text in memory.
        panel: The panel of a scene or a comic script being compiled when it was raised;
            `None` for a lone panel, and for an error raised reading the document.
        findings: Every fault it stands for, as `scenet check` reports it. The first has the
            error's own `rule`, and its `loc` for a path, but for a fault inside a puppet file
            or an artwork contract on disk: that finding is in that file, which is its `source`,
            with no path, while `loc` and `source` say where the document names the file. One,
            built from the error's own, unless validation found several. A compile stops at
            the first panel that has the fault, so for a value taken through `over:` the
            finding's `panel` may be the one that takes it where `scenet check` names the one
            that writes it, at the same path.
    """

    #: The rule an error of this class breaks, unless it is built with another.
    RULE: ClassVar[str] = "internal"

    rule: str
    loc: tuple[str | int, ...]
    source: Path | None
    panel: str | None
    findings: tuple[Diagnostic, ...]

    def __init__(
        self,
        *args: object,
        rule: str | None = None,
        loc: tuple[str | int, ...] = (),
        source: Path | None = None,
        panel: str | None = None,
        findings: Sequence[Diagnostic] = (),
    ) -> None:
        """Build the error, and everything it says about itself.

        Args:
            *args: What the built-in exception it also is takes: the message, for most.
            rule: The rule it broke, when not its class's.
            loc: Where in the document, when not the first finding's.
            source: The document's file, when not the one being compiled.
            panel: The panel, when not the one being compiled.
            findings: Every fault, when validation found several. Each is placed in the
                document and given its file as the error is.
        """
        super().__init__(*args)
        where = _COMPILING.get()
        first = findings[0] if findings else None
        self.rule = rule or (first.rule if first is not None else self.RULE)
        self.loc = where.placed(loc or (first.path if first is not None else ()))
        self.source = source if source is not None else where.source
        self.panel = panel if panel is not None else where.panel
        self.findings = tuple(
            dataclasses.replace(
                finding,
                path=where.placed(finding.path),
                source=finding.source if finding.source is not None else self.source,
            )
            for finding in findings
        ) or (
            Diagnostic(
                rule=self.rule,
                message=self.detail,
                path=self.loc,
                source=self.source,
                region=self._region(),
                # What the path cannot say of a panel written in a list: `("panels", 1)`. A
                # value at the top is in no one panel, whichever met it.
                panel=self.panel if self.loc[:1] == ("panels",) else None,
            ),
        )

    @property
    def detail(self) -> str:
        """The message alone: without a file before it, or `KeyError`'s quotes around it.

        What a finding says, since a finding names its file apart, and the path as typed
        could be absolute.
        """
        return str(self.args[0]) if self.args else ""

    def _region(self) -> Region | None:
        """Where in the text it is, for an error that knows: a line, say. Most do not."""
        return None


class RuleViolationError(ScenetError, ValueError):
    """A named rule, broken at a known place in the document.

    Raised *inside* pydantic validators rather than out of them. pydantic wraps whatever
    a validator raises into its own `ValidationError`, and for a model-level validator
    it records the location as `()` -- the whole document -- because a validator has no
    way to say which field it was unhappy about. That is accurate and useless: the two
    checks that matter most here, `check_references_resolve` and
    `check_ordering_is_consistent`, both knew the exact path and had nowhere to put it,
    so every such diagnostic read `at <root>`.

    pydantic keeps the exception object it caught, under `ctx["error"]`, so a subclass
    carrying extra attributes survives validation intact and can be recovered on the
    other side. That is the whole trick.

    A `ValueError` so that a validator raising one behaves exactly as before for anybody
    not looking for the extra attributes; and a :exc:`ScenetError`, carrying the same
    account as every other, for the one place it escapes as itself: laying a page out,
    which no validator wraps.

    Example:
        >>> from scenet import RuleViolationError
        >>> exc = RuleViolationError("no such panel", rule="page-layout", loc=("pages", 0))
        >>> exc.rule, exc.loc
        ('page-layout', ('pages', 0))

    See Also:
        :data:`RULES <scenet.diagnostics.RULES>`, the catalogue its `rule` is from.
    """

    RULE = "invalid-field"


class SourceError(ScenetError, ValueError):
    """A document that could not be understood.

    Raised whenever the input is at fault: malformed YAML, an unknown predicate, a
    reference to a panel that does not exist, a negative panel size. The message names
    the location and the reason, and is written to be shown directly to whoever wrote
    the document -- no traceback required.

    Also a `ValueError`, since that is what a malformed value has always been.

    Attributes:
        source: Path the document was read from, or `None` for a string compiled in
            memory. Prefixed to the message when present, so a diagnostic never loses
            the file it came from.

    Example:
        >>> import scenet
        >>> from scenet import SourceError
        >>> try:
        ...     scenet.compile_panel("panel: {size: [0, 100]}")
        ... except SourceError as exc:
        ...     print(exc.detail.splitlines()[0])
        invalid panel:

    See Also:
        :exc:`PanelSyntaxError <scenet.errors.PanelSyntaxError>`, which most document faults are.
        :exc:`SolverError <scenet.errors.SolverError>`, for a document that is valid and impossible.
    """

    RULE = "invalid-field"

    def __str__(self) -> str:
        """The message, after the file it is about when there is one."""
        return f"{self.source}: {self.detail}" if self.source else self.detail


class SolverError(ScenetError, ValueError):
    r"""A document that is valid but cannot be laid out.

    The distinction from :exc:`SourceError <scenet.errors.SourceError>` matters: nothing is
    misspelled and nothing is missing, but the panel as described has no solution --
    a cast with nowhere left to stand, or a balloon with no legal position. The fix is
    an editorial change to the panel, not a correction to its syntax.

    Also a `ValueError`.

    Example:
        >>> import scenet
        >>> from scenet import SolverError
        >>> try:
        ...     scenet.compile_panel(
        ...         "lettering: {size: 400}\ncast: {a: {reference: alice}}\n"
        ...         "script: [{say: {by: a, text: Hello.}}]"
        ...     )
        ... except SolverError as exc:
        ...     print(type(exc).__name__)
        BalloonPlacementError

    See Also:
        :exc:`LayoutError <scenet.errors.LayoutError>`, :exc:`BalloonPlacementError
        <scenet.errors.BalloonPlacementError>` and :exc:`SfxPlacementError
        <scenet.errors.SfxPlacementError>`, its three kinds.
    """

    RULE = "layout"


class AssetError(ScenetError):
    """A puppet or a font that is missing, unreadable or self-inconsistent.

    Not itself a `ValueError`: a puppet the library does not hold is a
    :exc:`UnknownPuppetError`, a `KeyError`, and an `except ValueError` written for bad
    values should not catch a lookup miss. A file that is there and wrong is a
    :exc:`MalformedAssetError`, which is a `ValueError`.

    Example:
        >>> import scenet
        >>> from scenet import AssetError
        >>> try:
        ...     scenet.compile_panel("cast: {a: {reference: nobody}}")
        ... except AssetError as exc:
        ...     print(type(exc).__name__)
        UnknownPuppetError

    See Also:
        :exc:`UnknownPuppetError <scenet.errors.UnknownPuppetError>`, for a puppet not there.
        :exc:`MalformedAssetError <scenet.errors.MalformedAssetError>`, for a file that is wrong.
    """

    RULE = "puppet-file"


class MalformedAssetError(AssetError, ValueError):
    """A puppet or a font file that is there, and is not what it says it is.

    Raised for a puppet file that is not YAML, not a mapping, or not a well-formed puppet
    -- an out-of-order landmark, a skeleton that is not a tree; for a folder of puppets
    that declares one name twice; and for a font file that cannot be measured, because it
    is not a TrueType or OpenType font or has no Unicode character map.

    Also a `ValueError`, as each of those was before it had a name: a malformed puppet was
    pydantic's `ValidationError`, and a font with no character map a plain `ValueError`.

    Example:
        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> from scenet import MalformedAssetError, load_puppet
        >>> with TemporaryDirectory() as folder:
        ...     path = Path(folder) / "x.puppet.yaml"
        ...     _ = path.write_text("name: x", encoding="utf-8")
        ...     try:
        ...         load_puppet(path)
        ...     except MalformedAssetError as exc:
        ...         print(exc.detail.splitlines()[0])
        invalid puppet:

    Its rule is `puppet-file` for a puppet and `font-file` for a font.

    Attributes:
        source: The file at fault, or `None` for bytes read from no file.

    See Also:
        :func:`load_puppet <scenet.assets.contract.load_puppet>`, which raises it.
        :exc:`PanelSyntaxError <scenet.errors.PanelSyntaxError>`, what a malformed file a
        *document* names is instead: the fault is then the document's.
    """

    def __str__(self) -> str:
        """The message, after the file it is about when there is one."""
        return f"{self.source}: {self.detail}" if self.source else self.detail


class FileReadError(ScenetError, OSError):
    """A file a call names that cannot be read: a document, a puppet, a font.

    Raised by the functions that take a path -- `compile`, `load_panel`,
    `load_puppet` and the rest -- when the system refuses to read it. A file a *document*
    names, beside it, is the document's fault instead: a
    :exc:`PanelSyntaxError <scenet.errors.PanelSyntaxError>` that says where it was named.

    Also an `OSError`, carrying what the system said: `errno`, `strerror` and `filename`
    are those of the system's own error, which is kept as `__cause__`. A file that is not
    there at all is a :exc:`MissingFileError`, which is also a `FileNotFoundError`.

    Example:
        >>> from pathlib import Path
        >>> import scenet
        >>> from scenet import FileReadError
        >>> try:
        ...     scenet.compile_panel(Path("no-such.panel.yaml"))
        ... except FileReadError as exc:
        ...     print(exc.filename, "--", exc.strerror)
        no-such.panel.yaml -- No such file or directory

    Its rule is `file-read`, and its `source` the file, as `filename` names it.

    See Also:
        :exc:`MissingFileError <scenet.errors.MissingFileError>`, for a file that is not there.
    """

    RULE = "file-read"

    def __init__(
        self,
        *args: object,
        rule: str | None = None,
        loc: tuple[str | int, ...] = (),
        source: Path | None = None,
        panel: str | None = None,
        findings: Sequence[Diagnostic] = (),
    ) -> None:
        """Build the error from what the system said, and name the file as its source.

        Args:
            *args: As `OSError` takes them: `errno`, `strerror` and `filename`.
            rule: The rule it broke, when not `file-read`.
            loc: Where in a document the file was named, when one named it.
            source: The file, when not the one `filename` names.
            panel: The panel, when not the one being compiled.
            findings: Every fault, when there are several.
        """
        named = args[2] if len(args) > 2 and isinstance(args[2], str | Path) else None
        super().__init__(
            *args,
            rule=rule,
            loc=loc,
            source=source if source is not None else Path(named) if named is not None else None,
            panel=panel,
            findings=findings,
        )

    @property
    def detail(self) -> str:
        """What the system said, without the file, which is the error's `source`."""
        return self.strerror or super().detail

    @staticmethod
    def of(error: OSError) -> "FileReadError":
        """The Scenet error for one the system raised, keeping what it said.

        Args:
            error: What reading the file raised.

        Returns:
            A :exc:`MissingFileError` for a file that is not there, and a
            :exc:`FileReadError` for any other reason.
        """
        kind = MissingFileError if isinstance(error, FileNotFoundError) else FileReadError
        if error.errno is None:
            return kind(str(error))
        return kind(error.errno, error.strerror, error.filename)


class MissingFileError(FileReadError, FileNotFoundError):
    """A file a call names that is not there.

    Also a `FileNotFoundError`, which is what reading it raised before, so an
    `except FileNotFoundError` around a compile keeps working.

    Example:
        >>> from pathlib import Path
        >>> from scenet import MissingFileError, load_panel
        >>> try:
        ...     load_panel(Path("no-such.panel.yaml"))
        ... except FileNotFoundError as exc:
        ...     print(isinstance(exc, MissingFileError), exc.filename)
        True no-such.panel.yaml

    See Also:
        :exc:`FileReadError <scenet.errors.FileReadError>`, for any other reason a file is unread.
    """


class LimitsError(ScenetError, ValueError):
    """Limits a host asked for that are no limits: one not above zero, or past the language's.

    A `Limits` may only tighten the language's limits, so a document valid under it is valid
    everywhere; asking for more would make a document one host builds and the next refuses.

    Example:
        >>> from scenet import Limits, LimitsError
        >>> try:
        ...     Limits(actors_per_panel=500)
        ... except LimitsError as exc:
        ...     print(exc)
        actors_per_panel must be above 0 and at most the language's 50, not 500

    See Also:
        :class:`Limits <scenet.limits.Limits>`, what the limits are.
    """

    RULE = "host-limits"


class RenderError(ScenetError, ValueError):
    """A renderer that was not handed what the drawing needs.

    The Core is fine; the call is not. Raised when:

    - the Core names a face by a digest the renderer holds no font for: a font not handed
      back in `resources=`, or a shipped face of another release -- drawing its lettering in
      another face would draw text that does not fit the balloons measured for it; or the
      bytes under that digest are another file;
    - a supplied picture is to be embedded or printed, and its bytes are not in `resources=`,
      or the bytes under its digest are another file;
    - a page places a panel that was not given;
    - there is nothing to draw: no panels for a strip, no pages for a spread;
    - panels or pages read in two directions are laid side by side;
    - a picture is one the print PDF cannot carry: a lossless or 12-bit JPEG, a JPEG with no
      end marker, a PNG whose data is cut short, has a row filtered in a way PNG does not
      define, or has more than one IHDR chunk or one that is not first, or a PNG whose image
      data would inflate past what print reads (160 MiB, or 16 MiB once decoded, each row
      counted as six bytes, for an interlaced one or a palette with transparency).

    Also a `ValueError`, as each of these was before it had a name.

    Example:
        >>> from scenet import RenderError, render_strip
        >>> try:
        ...     render_strip([])
        ... except RenderError as exc:
        ...     print(exc)
        a strip needs at least one panel

    See Also:
        :attr:`Book.resources <scenet.pipeline.Book.resources>`, what a renderer is handed
        back.
    """

    RULE = "render-input"


class UnknownActorError(ScenetError, KeyError):
    """A Panel Core asked for an actor or a speaker it does not hold.

    Raised by :meth:`PanelCore.actor <scenet.core.PanelCore.actor>` and
    :meth:`PanelCore.speaker <scenet.core.PanelCore.speaker>`. Also a `KeyError`, as a
    lookup miss has always been.

    Note:
        `KeyError` stringifies as `repr(args[0])`, so `str(exc)` comes out quoted.
        Read `exc.args[0]` for the bare message.

    Example:
        >>> import scenet
        >>> from scenet import UnknownActorError
        >>> core = scenet.compile_panel("cast: {a: {reference: alice}}").core
        >>> try:
        ...     core.actor("b")
        ... except UnknownActorError as exc:
        ...     print(exc.args[0])
        no actor 'b' in panel

    See Also:
        :attr:`PanelCore.actors <scenet.core.PanelCore.actors>`, every actor a panel holds.
    """

    RULE = "unknown-actor"


class PanelSyntaxError(SourceError):
    """A panel document that could not be parsed or validated.

    Carries the source path when one is known, so the message reads
    `path/to/duel.panel.yaml: invalid panel: ...` rather than losing the file it came
    from.

    Its rule is `invalid-field` unless the frontend knows a more exact one -- a place
    that does not exist, a setting that names one and lists masses too. When validation
    found several faults, the message lists each, `findings` holds each, and `rule` and
    `loc` are the first's.

    Example:
        >>> import scenet
        >>> from scenet import PanelSyntaxError
        >>> try:
        ...     scenet.compile_panel("panel: {size: [0, 100]}")
        ... except PanelSyntaxError as exc:
        ...     print(exc)
        invalid panel:
          at panel: panel size must be positive

    See Also:
        :data:`RULES <scenet.diagnostics.RULES>`, the catalogue `rule` is from.
        :exc:`ScriptSyntaxError <scenet.errors.ScriptSyntaxError>`, the same for a comic script.
    """


class ScriptSyntaxError(PanelSyntaxError):
    """A comic script that could not be parsed.

    A subclass of :exc:`PanelSyntaxError <scenet.errors.PanelSyntaxError>` rather than a
    sibling, because both frontends produce the same IR and a caller handling "bad
    input" should not have to care which syntax it was written in.

    Attributes:
        line: One-based line the fault is on, when the parser knows it. The comic-script
            frontend is line-oriented, so it usually does -- but it had only ever put
            the number into the message text, which is fine to read and useless to an
            editor drawing a squiggle. Structured diagnostics need it as a number.
            There is no column: a script line is prose, and pointing at a character
            within it would imply a precision the parser does not have.
        columns: One-based first column and the column just past the last, for a fault
            in the front matter, which is YAML and is located as exactly as a YAML
            document's: a tag or an anchor the profile refuses. `None` everywhere else.

    Example:
        >>> import scenet
        >>> from scenet import ScriptSyntaxError
        >>> try:
        ...     scenet.compile("No panel heading anywhere.", syntax="script")
        ... except ScriptSyntaxError as exc:
        ...     print(exc.line, exc.rule)
        None invalid-field

    See Also:
        :func:`parse_script <scenet.frontends.script_front.parse_script>`, which raises it.
    """

    def __init__(
        self,
        message: str,
        *,
        source: Path | None = None,
        line: int | None = None,
        rule: str | None = None,
        columns: tuple[int, int] | None = None,
        loc: tuple[str | int, ...] = (),
        panel: str | None = None,
    ) -> None:
        """Build the error, keeping the line number as data as well as prose.

        Args:
            message: What went wrong, phrased for whoever wrote the script.
            source: Path the script came from, if it was read from disk.
            line: One-based line the fault is on, if known.
            rule: Catalogue identifier, when the parser knows which rule was broken.
            columns: Where on that line the fault is, for one in the front matter.
            loc: Where in the script, when the parser knows: `("panels", "1", ...)` in a
                panel, by its label, and from its top in the front matter.
            panel: The label of the panel it was found in, when it was found reading one.
        """
        self.line = line
        self.columns = columns
        super().__init__(message, source=source, rule=rule, loc=loc, panel=panel)

    def _region(self) -> Region | None:
        """The line it is on, and the columns when it knows them."""
        if self.line is None:
            return None
        if self.columns is None:
            return Region(
                start=Position(line=self.line, column=1), end=Position(line=self.line, column=2)
            )
        return Region(
            start=Position(line=self.line, column=self.columns[0]),
            end=Position(line=self.line, column=self.columns[1]),
        )


class CompositionError(SourceError):
    """A `panels:` document whose `over:` inheritance cannot be resolved.

    Raised for a panel inheriting from one that does not exist, and for a cycle --
    `a` over `b` over `a` -- which has no fixed point to resolve to.

    Example:
        >>> import scenet
        >>> from scenet import CompositionError
        >>> try:
        ...     scenet.compile("panels: {a: {over: b}, b: {over: a}}").panels
        ... except CompositionError as exc:
        ...     print(exc)
        'over' chain is cyclic: a -> b -> a

    Its `loc` is the `over:` at fault, such as `("panels", "b", "over")`, so a finding can
    point at the key rather than the whole `panels:` block.

    See Also:
        :func:`compile <scenet.pipeline.compile>`, which resolves `over:`.
    """

    RULE = "composition"


class CoreSyntaxError(SourceError):
    """A Panel Core or Page Core document that does not read back.

    Raised by :meth:`PanelCore.from_json <scenet.core.PanelCore.from_json>` and
    :meth:`PageCore.from_json <scenet.core.PageCore.from_json>` for text that is not
    JSON, or JSON that is not a Core of that kind. The message names each field at fault.

    Also a `ValueError`, as both of those were: `json.JSONDecodeError` and pydantic's
    `ValidationError`.

    Example:
        >>> from scenet import CoreSyntaxError, PanelCore
        >>> try:
        ...     PanelCore.from_json('{"width": 100}')
        ... except CoreSyntaxError as exc:
        ...     print(exc)
        invalid Panel Core:
          at height: the document needs 'height'

    See Also:
        :meth:`PanelCore.to_json <scenet.core.PanelCore.to_json>`, what reads back.
    """

    RULE = "core-document"


class LayoutError(SolverError):
    r"""A panel whose required constraints cannot all be satisfied.

    Actor placement runs a Cassowary solver in which non-overlap and declared
    left-to-right ordering are *required* constraints. If those genuinely conflicted,
    there would be no solution and this would be raised. No valid document is known to
    raise it: every order a staging gives, left to right and front to back, is checked
    before the solver runs, as `ordering-cycle`, and a crowded panel makes the camera step
    back. Panel bounds are deliberately not required, so a crowded panel lets figures
    bleed off the edge instead of failing.

    Example:
        >>> from scenet import LayoutError, SolverError
        >>> issubclass(LayoutError, SolverError)
        True

    See Also:
        :class:`Relation <scenet.ir.Relation>`, the staging a layout must satisfy.
    """

    RULE = "layout"


class BalloonPlacementError(SolverError):
    r"""No legal position exists for a balloon or a caption.

    Every candidate position was rejected: it covered a face, left the panel,
    overlapped a box already placed, or would have broken reading order. Usually this
    means too many words for the panel size -- widen the panel, shorten the line, letter
    smaller with `lettering.size`, or split it across two panels.

    Captions raise this too. They obey the same hard rules and are placed in the same
    pass, so the failure is the same failure; the name is kept because the rule id
    `balloon-placement` is stable across releases.

    Example:
        >>> import scenet
        >>> from scenet import BalloonPlacementError
        >>> try:
        ...     scenet.compile_panel(
        ...         "lettering: {size: 400}\ncast: {a: {reference: alice}}\n"
        ...         "script: [{say: {by: a, text: Hello.}}]"
        ...     )
        ... except BalloonPlacementError as exc:
        ...     print(type(exc).__name__)
        BalloonPlacementError

    See Also:
        :exc:`SfxPlacementError <scenet.errors.SfxPlacementError>`, the same for a sound effect.
    """

    RULE = "balloon-placement"


class SfxPlacementError(SolverError):
    """No legal position exists for a sound effect.

    Every candidate covered a face, left the panel, lay under an inset or over another
    sound effect. Usually the effect is too big for the panel: make it `small`, shorten
    it, or give the panel more room. Rule `sfx-placement`.

    Example:
        >>> from scenet import SfxPlacementError, SolverError
        >>> issubclass(SfxPlacementError, SolverError)
        True

    See Also:
        :class:`SfxEvent <scenet.ir.SfxEvent>`, whose `size` is usually the fix.
    """

    RULE = "sfx-placement"


class UnknownPuppetError(AssetError, KeyError):
    """A cast member referencing a puppet the library does not contain.

    Also a `KeyError`, because that is what a lookup miss has always been, and because
    the library is a mapping in all but name.

    Note:
        `KeyError` stringifies as `repr(args[0])`, so `str(exc)` comes out quoted.
        Read `exc.args[0]` for the bare message -- which is what the CLI does.

    Example:
        >>> import scenet
        >>> from scenet import UnknownPuppetError
        >>> try:
        ...     scenet.compile_panel("cast: {a: {reference: nobody}}")
        ... except UnknownPuppetError as exc:
        ...     print(exc.args[0])
        unknown character 'nobody'; the library has ['alice', 'bob']

    See Also:
        :meth:`PuppetLibrary.names <scenet.assets.contract.PuppetLibrary.names>`, the puppets
        a library holds.
    """

    RULE = "unknown-puppet"


class UnknownPoseError(AssetError, KeyError):
    """A cast member's `pose` naming one its puppet does not declare.

    Also a `KeyError`, for the same reason as
    :exc:`UnknownPuppetError <scenet.errors.UnknownPuppetError>`: a pose lookup has
    always failed this way, and `PuppetSpec.pose_angles`'s documented `Raises: KeyError`
    stays true. `except KeyError` keeps working; a caller that wants the rule and
    location this now carries catches `UnknownPoseError` (or `AssetError`) instead.

    Note:
        `KeyError` stringifies as `repr(args[0])`, so `str(exc)` comes out quoted.
        Read `exc.args[0]` for the bare message.

    Example:
        >>> import scenet
        >>> from scenet import UnknownPoseError
        >>> try:
        ...     scenet.compile_panel("cast: {a: {reference: alice, pose: cartwheel}}")
        ... except UnknownPoseError as exc:
        ...     print(type(exc).__name__)
        UnknownPoseError

    See Also:
        :meth:`PuppetSpec.pose_angles <scenet.assets.contract.PuppetSpec.pose_angles>`, which
        raises it.
    """

    RULE = "unknown-pose"


class UnknownExpressionError(AssetError, KeyError):
    """A cast member's `expression` naming one its puppet does not declare.

    The counterpart of :exc:`UnknownPoseError <scenet.errors.UnknownPoseError>` for
    `PuppetSpec.expression_states`, and deliberately identical in shape -- an
    expression is selected by name exactly as a pose is.

    Note:
        `KeyError` stringifies as `repr(args[0])`, so `str(exc)` comes out quoted.
        Read `exc.args[0]` for the bare message.

    Example:
        >>> import scenet
        >>> from scenet import UnknownExpressionError
        >>> try:
        ...     scenet.compile_panel("cast: {a: {reference: alice, expression: smug}}")
        ... except UnknownExpressionError as exc:
        ...     print(type(exc).__name__)
        UnknownExpressionError

    See Also:
        :meth:`PuppetSpec.expression_states
        <scenet.assets.contract.PuppetSpec.expression_states>`, which raises it.
    """

    RULE = "unknown-expression"
