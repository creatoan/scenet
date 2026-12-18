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
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal

from scenet.frontends.positions import Region
from scenet.safe_yaml import echo

__all__ = ["Diagnostic"]

#: The most values `Diagnostic.allowed` holds: a longer set is stored as `None`.
MAX_ALLOWED = 100


@dataclass(frozen=True, slots=True, kw_only=True)
class Diagnostic:
    r"""One finding: what is wrong, which rule it breaks, and where.

    Attributes:
        rule: Key into :data:`RULES <scenet.diagnostics.RULES>`.
        message: The same text the prose diagnostic shows, so the two renderings of a
            finding cannot drift apart.
        path: Location within the document, in pydantic's `loc` form. Structural rather
            than positional, which is what lets a fingerprint survive an edit above it.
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

    def __post_init__(self) -> None:
        """Say no set longer than `MAX_ALLOWED`, and no suggestion the set does not hold."""
        if self.allowed is not None and len(self.allowed) > MAX_ALLOWED:
            object.__setattr__(self, "allowed", None)
        elif self.allowed is not None and self.suggestion not in {*self.allowed, None}:
            object.__setattr__(self, "suggestion", None)

    @property
    def level(self) -> Literal["error", "note"]:
        """Its rule's level: a property, so a finding cannot disagree with its rule."""
        # The catalogue is read when asked for, not when this module is imported: every
        # error is built with its findings, and the catalogue's module runs the compiler.
        from scenet.diagnostics import RULES  # noqa: PLC0415 -- see above

        return RULES[self.rule].level

    @property
    def panel(self) -> str | None:
        """The panel of a scene it is in, by name; `None` for anything else.

        Read from the path, so that it is said beside the message and never in it: the
        path is what a fingerprint is made of, and the message is not.
        """
        if len(self.path) > 1 and self.path[0] == "panels":
            return str(self.path[1])
        return None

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
        dot is never taken for two steps.

        The file enters as the uri the result reports, not as the path was typed: an
        editor passes absolute paths and CI relative ones, and one file under one uri
        has to be one alert.

        Args:
            root: Directory the reported uri is relative to, as given to `to_sarif`.

        Returns:
            A hex digest, stable across runs, platforms and releases.
        """
        parts = [
            self.rule,
            json.dumps(list(self.path), ensure_ascii=False, separators=(",", ":")),
            uri_for(self.source, root=root) if self.source else "",
        ]
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]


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


def uri_for(source: Path | None, *, root: Path | None) -> str:
    """A relative, forward-slashed URI for a source file.

    Absolute paths are forbidden in Scenet's output -- they break determinism and, here,
    they also break code scanning's matching of a result to a file in the repository.

    Args:
        source: The file, or `None` for in-memory text.
        root: Directory to make the path relative to, usually the working directory.

    Returns:
        A relative POSIX-style path.
    """
    if source is None:
        return "<string>"
    path = source
    if root is not None:
        try:
            path = source.resolve().relative_to(root.resolve())
        except ValueError:
            # Outside the root -- fall back to the bare name rather than leaking an
            # absolute path into the document.
            path = Path(source.name)
    return PurePosixPath(*path.parts).as_posix() if path.parts else source.name
