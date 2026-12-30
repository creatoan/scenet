"""A finding: what is wrong, which rule it breaks, and where.

The one type every report of a fault is made of. `scenet check` returns a list of them, an
error carries the ones it stands for as :attr:`ScenetError.findings
<scenet.errors.ScenetError.findings>`, and SARIF and MCP are written from them.

Here, apart from :mod:`scenet.diagnostics <scenet.diagnostics>`, which runs the checks: an
error is built with its findings wherever it is raised, and so the type cannot depend on the
compiler that runs the checks. It is documented, and imported, as
:class:`scenet.diagnostics.Diagnostic`.
"""

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import Literal
from urllib.parse import quote

from scenet.frontends.positions import Region
from scenet.safe_yaml import echo

__all__ = ["Diagnostic"]

#: The most values `Diagnostic.allowed` holds: a longer set is stored as `None`.
MAX_ALLOWED = 100


@dataclass(frozen=True, slots=True, kw_only=True)
class Diagnostic:
    r"""One finding: what is wrong, which rule it breaks, and where.

    Attributes:
        rule: Key into :data:`RULES <scenet.diagnostics.RULES>`, or, for a note on what the
            compiler decided, :data:`COMPILE_NOTES <scenet.diagnostics.COMPILE_NOTES>`.
        message: The same text the prose diagnostic shows, so the two renderings of a
            finding cannot drift apart.
        path: Location within the document, in pydantic's `loc` form. Structural rather
            than positional, which is what lets a fingerprint survive an edit above it. In a
            panel of a scene or a comic script it starts `("panels", name, ...)`; a list of
            panels, a fault `scenet check` finds has the panel's index for its name, and a
            note on what the compiler decided has the name. Such a note goes by name to a
            cast member and to a mark too, wherever the document writes them; `scenet check
            --format json` writes the path that leads there. It ends in `"[key]"` when the
            fault is in the key the step before names, and not in its value.
            Empty for a fault inside a file the document names: `source` is that file, and
            `region` the place in it.
        source: File the finding is in, or `None` for a string compiled in memory.
        region: Where in the text it is, if that could be determined.
        allowed: Every value that would have been taken where the fault is, when the
            language has a closed set there. In the order the language declares them -- a
            model's fields, then the keys written in a form the frontend rewrites, then
            the document's own keys -- never from a set, so the order is the same in every
            process. `None` means no closed set is known, an empty tuple that the mapping
            takes no keys at all. A set of more than 100 is stored as `None`: a list that
            long says nothing a reader could use. How a message words it is not part of
            this contract.
        suggestion: The one of `allowed` nearest to what was written, if one is near. When
            `allowed` is set and does not hold it, it is not kept.
        panel: The panel of a scene or a comic script it is in, by the name the compiler
            gives it; `None` for anything else, and for a panel written under a name no panel
            can have, or in a list with none. Said beside the message and not in it. Read
            from the path when that holds the name, `("panels", "two", ...)`; a panel
            written in a list is at an index there, which is not a name, so whoever finds a
            fault in one gives it. Read when the finding is built, and stored:
            `dataclasses.replace(found, path=...)` keeps the panel it had, so give
            `panel=None` with the new path to have it read again.
            A fault in a value a panel takes through `over:` is at the panel that writes it; when
            only panels that take it have the fault, `panel` is the first of them, and the
            message says which have it.

    Example:
        >>> import scenet
        >>> from scenet import Diagnostic
        >>> script = "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\nA\n"
        >>> book = scenet.compile(script, syntax="script")
        >>> [(note.rule, note.level) for note in book.notes]
        [('looks-like-dialogue', 'note')]
        >>> isinstance(book.notes[0], Diagnostic)
        True

    See Also:
        :attr:`Book.notes <scenet.pipeline.Book.notes>`, what reading a document noticed.
        :attr:`CompileResult.notes <scenet.pipeline.CompileResult.notes>`, what the compiler
        decided in a panel.
        :attr:`ScenetError.findings <scenet.errors.ScenetError.findings>`, every fault an
        error stands for.
        :class:`Region <scenet.frontends.positions.Region>`, where in the text it is.
    """

    rule: str
    message: str
    path: tuple[str | int, ...] = ()
    source: Path | None = None
    region: Region | None = field(default=None, compare=False)
    allowed: tuple[str, ...] | None = field(default=None, compare=False)
    suggestion: str | None = field(default=None, compare=False)
    panel: str | None = field(default=None, compare=False)
    #: Where in `source` the fault is, when that is a file the document names and `path` is
    #: empty. Its keys are the file's own words: the fingerprint reads them, so that two faults
    #: of one file are two, and neither `repr` nor any output of Scenet says them. A program
    #: that dumps the dataclass itself, as `dataclasses.asdict` does, still gets them.
    _inner: tuple[str | int, ...] = field(default=(), compare=False, repr=False)

    def __post_init__(self) -> None:
        """Say no set longer than `MAX_ALLOWED`, and no suggestion the set does not hold.

        The panel is read from the path when it was not given. One that moves to another
        path is built with `panel=None`, or it would keep the name of the panel it left.
        """
        if self.panel is None and len(self.path) > 1 and self.path[0] == "panels":
            # Imported when a finding is built: the grammar reserves the language's words,
            # whose module builds errors, and so findings.
            from scenet.ir import IDENTIFIERS  # noqa: PLC0415 -- see above

            name = self.path[1]
            named = isinstance(name, str) and IDENTIFIERS.problem(name) is None
            object.__setattr__(self, "panel", name if named else None)
        if self.allowed is not None and len(self.allowed) > MAX_ALLOWED:
            object.__setattr__(self, "allowed", None)
        elif self.allowed is not None and self.suggestion not in {*self.allowed, None}:
            object.__setattr__(self, "suggestion", None)

    @property
    def level(self) -> Literal["error", "note"]:
        """Its rule's level: a property, so a finding cannot disagree with its rule."""
        # The catalogue is read when asked for, not when this module is imported: every
        # error is built with its findings, and the catalogue's module runs the compiler.
        from scenet.diagnostics import rule_named  # noqa: PLC0415 -- see above

        return rule_named(self.rule).level

    def fingerprint(self, *, root: Path | None = None) -> str:
        """A stable identity for this finding, for `partialFingerprints`.

        Deliberately **not** derived from the line number. A fingerprint that moves when
        a comment is added at the top of the file turns one long-standing alert into a
        new alert on every edit, which is precisely what `partialFingerprints` exists to
        prevent. The path is structural, so it survives the finding moving down the file
        but still distinguishes the same fault in two different places.

        Not derived from the message either: its wording is not a contract, and a
        reworded message would re-raise every alert it stands for. The rule and the path
        say what is wrong and where; the path enters as JSON, so that a name holding a
        dot is never taken for two steps. For a fault inside a file the document names, whose
        `path` is empty, the place in that file enters in its stead.

        The file enters as the path the result reports, not as it was typed: an editor
        passes absolute paths and CI relative ones, and one file under one uri has to be
        one alert. It is that path before it is percent-encoded, which is how a uri is
        spelled and not which file it is.

        Args:
            root: Directory the reported path is relative to, as given to `to_sarif`:
                the working directory when it is `None`.

        Returns:
            A hex digest, stable across runs, platforms and releases.
        """
        return fingerprint_of(self, reported_path(self.source, root=root) if self.source else "")


def fingerprint_of(item: Diagnostic, file: str) -> str:
    """:meth:`Diagnostic.fingerprint`, for a caller that has the file's reported path.

    Args:
        item: The finding.
        file: What `reported_path` gives its `source`, or `""` when it has none.

    Returns:
        The finding's fingerprint.
    """
    where = item.path or item._inner  # pyright: ignore[reportPrivateUsage]  # its own module's
    place = json.dumps(list(where), ensure_ascii=False, separators=(",", ":"))
    said = f"{item.rule}\n{place}\n".encode("utf-8", "surrogatepass")
    return hashlib.sha256(said + _name_bytes(file)).hexdigest()[:32]


def allowed_shown(item: Diagnostic) -> list[str] | None:
    """What a finding says it allows, over MCP and in SARIF: each value cut as a message is.

    A value may be text an author wrote, so none is said whole (:func:`echo
    <scenet.safe_yaml.echo>`); `None` for no set.
    """
    return None if item.allowed is None else [echo(value) for value in item.allowed]


def suggestion_shown(item: Diagnostic) -> str | None:
    """What a finding says it suggests, cut as `allowed_shown` cuts each value."""
    return None if item.suggestion is None else echo(item.suggestion)


# Documented, and imported, from where `scenet check` is: this module is where it is defined
# only so that an error can be built with one without importing the checks.
Diagnostic.__module__ = "scenet.diagnostics"


def _name_bytes(path: str) -> bytes:
    """A path's name on the disk, as bytes: UTF-8, but for a name that is not.

    Linux names a file in bytes, and Python reads them in the locale's encoding, so the text
    of one name depends on the locale and its bytes do not. A name the locale cannot write
    is no file's, only what a caller called a text, and is in UTF-8.
    """
    try:
        return os.fsencode(path)
    except UnicodeEncodeError:
        return path.encode("utf-8", "surrogatepass")


def outside_folder(folder: PurePath, root: PurePath) -> str:
    """What a folder outside the root is called in a report: `outside/` and a digest.

    The digest tells two folders apart without saying where either is: a path that climbs
    out of the root can spell a home folder, and a SARIF consumer should reject a path that
    holds `..` (section 3.10.2). It is of the way from the root to the folder, and so is the
    same on every machine where the two lie alike.

    Args:
        folder: The folder, absolute, its links followed.
        root: The root, likewise.

    Returns:
        `outside/` and twelve hex digits.
    """
    try:
        way = folder.relative_to(root, walk_up=True)
    except ValueError:
        # Another Windows drive: there is no way to it from the root.
        way = folder
    return f"outside/{hashlib.sha256(_name_bytes(way.as_posix())).hexdigest()[:12]}"


def _identity(path: Path) -> object:
    """What two spellings of one file or folder have in common; the path if it is not there."""
    try:
        found = path.stat()
    except (OSError, ValueError):
        return path
    # Some network file systems number nothing, and there every file would be the same one.
    return (found.st_dev, found.st_ino) if found.st_ino else path


def _spelled_as(root: Path, path: Path) -> Path:
    """The root, with the folders it shares with a path spelled as the path spells them.

    macOS takes `COMICS` for `comics`, and a path typed in full keeps the case it was typed
    in, links followed or not, while the working directory has the disk's: spelling alone
    would put a file outside the root it is in.
    """
    shared = {_identity(folder): folder for folder in reversed([path, *path.parents])}
    for folder in (root, *root.parents):
        found = shared.get(_identity(folder))
        if found is not None:
            return found / root.relative_to(folder)
    return root


def reported_path(source: Path, *, root: Path | None) -> str:
    """The path a report gives a file, forward-slashed, and never absolute.

    Absolute paths are forbidden in Scenet's output -- they break determinism and, here,
    they also break code scanning's matching of a result to a file in the repository.

    Args:
        source: The file.
        root: Directory to make the path relative to; the working directory when `None`.

    Returns:
        The path from the root of a file inside it, its links followed. For a file a link
        inside the root leads out to, the path of the link. For any other, its name in the
        folder `outside_folder` gives. A file whose path, or whose root, cannot be looked
        up, one holding a NUL, is its name, or its path from `outside_folder`.
    """
    try:
        path = source.resolve()
        base = (Path.cwd() if root is None else root).resolve()
    except ValueError:
        return source.name
    top = _spelled_as(base, path)
    if path.is_relative_to(top):
        return path.relative_to(top).as_posix()
    # Taking `..` out of what was written can name another file, when it follows a link.
    written = Path(os.path.abspath(source))  # noqa: PTH100 -- `resolve` follows the link
    if _identity(written) == _identity(path):
        there = _spelled_as(base, written)
        if written.is_relative_to(there):
            return written.relative_to(there).as_posix()
    return f"{outside_folder(path.parent, top)}/{path.name}"


def uri_of(path: str) -> str:
    """A reported path as a SARIF `uri` writes it: percent-encoded.

    SARIF 2.1.0 section 3.10 asks for a URI as RFC 3986 writes one, so a space, a `#` or a
    letter out of ASCII is its UTF-8 in percent-encoding. A byte of a name that is not
    Unicode is that byte, as `Path.as_uri` writes it.

    Args:
        path: What `reported_path` gives a file, or the name of a text that has none.

    Returns:
        A relative URI reference.
    """
    return quote(_name_bytes(path), safe="/")
