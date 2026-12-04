"""Every syntax Scenet reads, in one place: its name, its extensions, and its frontend.

A frontend turns text into a :class:`DocumentIR <scenet.ir.DocumentIR>` and nothing past it
knows which syntax a document was written in. The pipeline, the CLI, `scenet check`, the
MCP server and the playground each find a frontend here, by name or by a file's extension,
so a syntax added to :data:`SYNTAXES` is one every one of them reads.

Internal in 1.0: there is no plugin entry point. What a user extends Scenet with is data --
puppet files, artwork contracts, fonts, `x-` keys -- never a frontend.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from scenet.assets.contract import PuppetLibrary
from scenet.errors import PanelSyntaxError, ScriptSyntaxError, SourceError
from scenet.findings import Diagnostic
from scenet.frontends.positions import Region, locate
from scenet.frontends.script_front import parse_script_ir
from scenet.frontends.yaml_front import parse_scene_document
from scenet.ir import DocumentIR
from scenet.paths import Folder, read_document

__all__ = [
    "SYNTAXES",
    "Check",
    "Frontend",
    "Parse",
    "extensions",
    "frontend_for",
    "frontend_named",
    "load_document",
]


class Parse(Protocol):
    """What a frontend is: text in, the document's IR out, or an error saying what is wrong."""

    def __call__(self, text: str, *, source: Path | None = None) -> DocumentIR:
        """Read `text`, which came from `source` if a file: what every error is prefixed with.

        Raises:
            SourceError: The text is not a valid document of this syntax.
        """
        ...


class Check(Protocol):
    """A syntax's own `scenet check`: every finding, in source order, without raising."""

    def __call__(
        self,
        text: str,
        *,
        source: Path | None,
        base: Folder | None,
        library: PuppetLibrary | None,
        deep: bool,
        root: Path | None,
    ) -> list[Diagnostic]:
        """Check `text`, as :func:`diagnose <scenet.diagnostics.diagnose>` documents."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class Frontend:
    """One syntax: what it is called, which files are written in it, and how to read one.

    Attributes:
        name: What the syntax is called wherever one is chosen by name: `yaml`, `json`,
            `script`.
        extensions: The file extensions written in it, lower case with their dot. A file is
            read as the syntax whose extensions hold its last suffix.
        parse: Text to IR.
        check: Its own checks, which find more than a parse does -- every field at fault
            rather than the first, a pose its puppet lacks. `None` checks by parsing, and
            with `deep` by compiling too.
        locate: Where in the text a path into the document is written, for a finding with a
            path and no place. `None` places such a finding at the start.
        error: What a file of this syntax that cannot be read as text is refused with.
    """

    name: str
    extensions: tuple[str, ...]
    parse: Parse
    check: Check | None = None
    locate: Callable[[str, tuple[str | int, ...]], Region | None] | None = None
    error: type[PanelSyntaxError] = PanelSyntaxError


def _check_yaml(
    text: str,
    *,
    source: Path | None,
    base: Folder | None,
    library: PuppetLibrary | None,
    deep: bool,
    root: Path | None,
) -> list[Diagnostic]:
    """`scenet check` of a YAML or JSON document."""
    # Imported when called: the checker compiles, and the compiler finds its frontend here.
    from scenet.diagnostics import diagnose_source  # noqa: PLC0415 -- see above

    return diagnose_source(text, source=source, base=base, library=library, deep=deep, root=root)


def _check_script(
    text: str,
    *,
    source: Path | None,
    base: Folder | None,
    library: PuppetLibrary | None,
    deep: bool,
    root: Path | None,
) -> list[Diagnostic]:
    """`scenet check` of a comic script."""
    from scenet.diagnostics import diagnose_script  # noqa: PLC0415 -- as in `_check_yaml`

    return diagnose_script(text, source=source, base=base, library=library, deep=deep, root=root)


#: Syntax name to its frontend: the one registry. YAML reads a lone panel and a scene
#: alike, which the document itself tells apart; JSON is the same documents' second
#: carrier, read by the same frontend, which knows a JSON file by its name.
SYNTAXES: dict[str, Frontend] = {
    frontend.name: frontend
    for frontend in (
        Frontend(
            name="yaml",
            extensions=(".yaml", ".yml"),
            parse=parse_scene_document,
            check=_check_yaml,
            locate=locate,
        ),
        Frontend(
            name="json",
            extensions=(".json",),
            parse=parse_scene_document,
            check=_check_yaml,
            locate=locate,
        ),
        Frontend(
            name="script",
            extensions=(".script",),
            parse=parse_script_ir,
            check=_check_script,
            error=ScriptSyntaxError,
        ),
    )
}


def frontend_named(name: str) -> Frontend:
    """The frontend of the syntax called `name`.

    Raises:
        SourceError: No syntax is called that; the message names those there are.

    Example:
        >>> from scenet.frontends.registry import frontend_named
        >>> frontend_named("script").extensions
        ('.script',)
    """
    frontend = SYNTAXES.get(name)
    if frontend is None:
        raise SourceError(f"unknown syntax {name!r}; expected one of {', '.join(SYNTAXES)}")
    return frontend


def extensions() -> list[str]:
    """Every extension some frontend reads, sorted: what an error lists as expected."""
    return sorted(extension for frontend in SYNTAXES.values() for extension in frontend.extensions)


def frontend_for(path: Path) -> Frontend:
    """The frontend of the syntax `path` is written in, by its last suffix.

    `.panel.yaml` and `.scene.yaml` are read through `.yaml`: the document says which it is.

    Raises:
        SourceError: No frontend reads the extension; the message names those that do.

    Example:
        >>> from pathlib import Path
        >>> from scenet.frontends.registry import frontend_for
        >>> frontend_for(Path("intro.scene.YAML")).name
        'yaml'
    """
    suffix = path.suffix.lower()
    for frontend in SYNTAXES.values():
        if suffix in frontend.extensions:
            return frontend
    raise SourceError(
        f"unsupported extension '{path.suffix}'; expected one of {', '.join(extensions())}",
        source=path,
    )


def load_document(path: Path) -> DocumentIR:
    """Read a document from disk with the frontend its extension names.

    Raises:
        SourceError: No frontend reads the extension.
        FileReadError: The file cannot be read.
        PanelSyntaxError: The document is not valid -- a
            :exc:`ScriptSyntaxError <scenet.errors.ScriptSyntaxError>` for a script.
    """
    frontend = frontend_for(path)
    return frontend.parse(read_document(path, error=frontend.error), source=path)
