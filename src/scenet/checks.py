"""Findings as data: what is wrong with a document, for a program to read.

:func:`check` is what `scenet check` runs, and is public as `scenet.check`. The checks
themselves are :mod:`scenet.diagnostics <scenet.diagnostics>`'s; here they are run on a text
or a file, joined by what the compiler decided, and written as JSON.
"""

import json
import os
from collections.abc import Sequence
from dataclasses import replace
from os import PathLike
from pathlib import Path
from typing import Any

from scenet.assets.contract import PuppetLibrary
from scenet.compose import ID_KEY
from scenet.diagnostics import diagnose
from scenet.errors import PanelSyntaxError, ScenetError, SourceError
from scenet.findings import Diagnostic, allowed_shown, suggestion_shown
from scenet.frontends.positions import DOCUMENT_START, KEY, Region, whole_line
from scenet.frontends.registry import Frontend, frontend_for, frontend_named
from scenet.frontends.script_front import normalise_text, parse_script_document
from scenet.paths import Folder, read_document
from scenet.pipeline import Book, compile_text

__all__ = ["check", "findings_json"]


def check(
    source: str | PathLike[str],
    /,
    *,
    syntax: str | None = None,
    path: str | PathLike[str] | None = None,
    base: Folder | None = None,
    root: Path | None = None,
    library: PuppetLibrary | None = None,
    deep: bool = False,
) -> list[Diagnostic]:
    r"""Check a document and return everything wrong with it, as `scenet check` reports it.

    Where :func:`compile <scenet.pipeline.compile>` raises at the first thing it cannot build
    past, this reads on, and returns every finding with its rule, its level, its message and
    its place. A document with a finding of level `error` does not compile; a `note` says
    something worth knowing of one that does.

    Args:
        source: The document, as :func:`compile <scenet.pipeline.compile>` takes it: a `str`
            is its text, a :class:`~pathlib.Path` -- or any path-like -- its file.
        syntax: What it is written in: `yaml`, `json` or `script`. Left out, it is guessed
            from the file's name -- the source's, or `path`. Text with no path is YAML.
        path: Where a text came from: the `source` of every finding, the folder it names files
            in, and the name its syntax is guessed from. Only with a text.
        base: The folder the files the document names are read from, in place of its own --
            or the files themselves, by the path the document writes.
        root: The folder every file the document names must be inside, and the document
            too. Defaults as it does for :func:`compile <scenet.pipeline.compile>`.
        library: Characters to draw from. Defaults to the two shipped puppets.
        deep: Also compile the document once the rest finds no error. This finds what only
            the solver can, such as a balloon with nowhere to go, and adds what the compiler
            decided: the notes of each panel's :attr:`CompileResult.notes
            <scenet.pipeline.CompileResult.notes>`. It costs a compile.

    Returns:
        Zero or more findings, those of the document in the order it is written, then the
        compiler's notes, panel by panel, each at the line that names its panel. A panel
        written alone is named nowhere, so the `region` of its compiler's notes is `None`.

    Raises:
        SourceError: The syntax is not one Scenet reads, or is guessed from a suffix none
            reads, or `path` is given with a file.
        FileReadError: The file cannot be read: a :exc:`MissingFileError
            <scenet.errors.MissingFileError>` when it is not there. A file the *document*
            names that cannot be read is a finding.

    Note:
        Nothing the document says raises: a text that is not even YAML is a finding too.

        A later release may add a rule, so keep a case for one you do not know: its `level`
        says whether it is an error.

    Example:
        >>> import scenet
        >>> (found,) = scenet.check("cast: {a: {reference: alice, facing: up}}")
        >>> found.rule, found.level, found.path
        ('invalid-field', 'error', ('cast', 'a', 'facing'))
        >>> found.region.start.line, found.allowed
        (1, ('left', 'right'))
        >>> scenet.check("cast: {a: {reference: alice}}", deep=True)
        []

    See Also:
        :class:`Diagnostic <scenet.diagnostics.Diagnostic>`, what each finding is.
        :func:`compile <scenet.pipeline.compile>`, to compile the document.
    """
    file = None if isinstance(source, str) else Path(os.fspath(source))
    if file is not None and path is not None:
        message = "check() takes path= with a text only: a Path is where it came from"
        raise SourceError(message, source=file)
    where = file if file is not None else None if path is None else Path(os.fspath(path))
    if syntax is not None:
        frontend = frontend_named(syntax)
    else:
        frontend = frontend_named("yaml") if where is None else frontend_for(where)
    if file is None:
        text = str(source)
    else:
        try:
            text = read_document(file, error=frontend.error)
        except PanelSyntaxError as exc:
            # Not UTF-8: a fault of the document, where a file no system reads is the call's.
            return list(exc.findings)

    def diagnosed(*, deep: bool) -> list[Diagnostic]:
        return diagnose(
            text,
            syntax=frontend.name,
            source=where,
            base=base,
            library=library,
            deep=deep,
            root=root,
        )

    found = diagnosed(deep=False)
    if not deep:
        return found
    if _has_error(found):
        # Not compiled whole: each panel with no fault of its own still is, by itself.
        return diagnosed(deep=True)
    try:
        book = compile_text(
            text, syntax=frontend.name, source=where, base=base, library=library, root=root
        )
    except ScenetError as exc:
        if frontend.name == "script" or (exc.panel is None and exc.loc):
            # All there is to find: a script stops at its first, and a lone panel has one.
            return [*found, _failure(exc, text, where, frontend)]
        # In a scene, each other panel has a fault of its own to look for. Were none found,
        # the compile's own word stands.
        placed = diagnosed(deep=True)
        return placed if _has_error(placed) else [*found, *exc.findings]
    # `book.notes`, what reading the document noticed, the check has already said.
    return [*found, *_compile_notes(book, text, frontend)]


def _failure(exc: ScenetError, text: str, source: Path | None, frontend: Frontend) -> Diagnostic:
    """What a compile was refused with, where it is written: the nearest place above, if need be."""
    region = None
    if frontend.locate is not None:
        steps = (exc.loc[:end] for end in range(len(exc.loc), -1, -1))
        region = next((at for step in steps if (at := frontend.locate(text, step))), None)
    elif exc.panel is not None:
        region = _named_at(exc.panel, 0, text, frontend)
    return Diagnostic(
        rule=exc.rule,
        message=exc.detail,
        path=exc.loc,
        panel=exc.panel,
        source=source,
        region=region or DOCUMENT_START,
    )


def _compile_notes(book: Book, text: str, frontend: Frontend) -> list[Diagnostic]:
    """What the compiler decided in each panel, at the line that names the panel.

    A panel written alone is named nowhere, and its notes have no place in the text.
    """
    found: list[Diagnostic] = []
    for index, result in enumerate(book.panels.values()):
        notes = result.notes
        if notes and notes[0].panel is not None:
            region = _named_at(notes[0].panel, index, text, frontend)
            notes = tuple(replace(note, region=region) for note in notes)
        found += notes
    return found


def _named_at(panel: str, index: int, text: str, frontend: Frontend) -> Region | None:
    """Where a document names one of its panels: its key, its `id` in a list, its heading."""
    if frontend.locate is not None:
        named = frontend.locate(text, ("panels", panel, KEY))
        return named or frontend.locate(text, ("panels", index, ID_KEY))
    if frontend.name == "script":
        lines = normalise_text(text).split("\n")
        return whole_line(lines, parse_script_document(text).lines[panel].heading)
    return None


def _has_error(found: Sequence[Diagnostic]) -> bool:
    return any(item.level == "error" for item in found)


def findings_json(found: Sequence[Diagnostic]) -> str:
    r"""Findings as `scenet check --format json` writes them: a list, one flat object each.

    `scenet schema --findings` describes it. ASCII, whatever the
    document holds, so that a pipe or a console of another encoding does not change it.

    Args:
        found: The findings, in the order to write them.

    Returns:
        JSON, indented, ending in a line break.

    Example:
        >>> from scenet import check
        >>> from scenet.checks import findings_json
        >>> findings_json(check("cast: {a: {reference: alice}}"))
        '[]\n'
    """
    return f"{json.dumps([_as_data(item) for item in found], indent=2)}\n"


def _as_data(item: Diagnostic) -> dict[str, Any]:
    """A finding as one flat object, every key always there."""
    region = item.region
    return {
        "rule": item.rule,
        "level": item.level,
        "message": item.message,
        "panel": item.panel,
        "path": list(item.path),
        "file": None if item.source is None else item.source.as_posix(),
        "line": None if region is None else region.start.line,
        "column": None if region is None else region.start.column,
        "end_line": None if region is None else region.end.line,
        "end_column": None if region is None else region.end.column,
        "allowed": allowed_shown(item),
        "suggestion": suggestion_shown(item),
    }
