"""Findings as data: what is wrong with a document, for a program to read.

:func:`check` is what `scenet check` runs, and is public as `scenet.check`. The checks
themselves are :mod:`scenet.diagnostics <scenet.diagnostics>`'s; here they are run on a text
or a file, joined by what the compiler decided, and written as JSON.
"""

import json
import os
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from os import PathLike
from pathlib import Path
from typing import Any

from scenet.assets.contract import PuppetLibrary
from scenet.compose import ID_KEY
from scenet.diagnostics import diagnose
from scenet.errors import PanelSyntaxError, ScenetError, SourceError
from scenet.findings import Diagnostic, allowed_shown, reported_path, suggestion_shown
from scenet.frontends.positions import DOCUMENT_START, KEY, Region, as_written, whole_line
from scenet.frontends.registry import Frontend, frontend_for, frontend_named
from scenet.frontends.script_front import PanelLines, normalise_text, parse_script_document
from scenet.lettering import Font
from scenet.limits import LIMIT_RULE, Limits, exceeded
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
    font: Font | None = None,
    limits: Limits | None = None,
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
        font: A font to letter in, as :func:`compile <scenet.pipeline.compile>` takes it. A
            letter it lacks is a finding.
        limits: Limits tighter than the language's, as :func:`compile
            <scenet.pipeline.compile>` takes them. A value past one is a finding.
        deep: Also compile the document once the rest finds no error. This finds what only
            the solver can, such as a balloon with nowhere to go, and adds what the compiler
            decided: the notes of each panel's :attr:`CompileResult.notes
            <scenet.pipeline.CompileResult.notes>`. It costs a compile.

    Returns:
        Zero or more findings, those of the document in the order it is written, then the
        compiler's notes, panel by panel, each where what it is about is written: the line of
        a balloon, a cast member, a mark, in the panel or at the top of its scene. One about a
        whole panel is at the line that names the panel; a panel written alone is named
        nowhere, and there its `region` is `None`.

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
    return checked(
        source,
        syntax=syntax,
        path=path,
        base=base,
        root=root,
        library=library,
        font=font,
        limits=limits,
        deep=deep,
    ).found


@dataclass(frozen=True)
class Checked:
    """What a check found, and where the document writes each finding.

    A finding's own `path` may go by a name the document does not write there: a note of the
    compiler's names a mark, and a cast member of a panel that takes it from its scene. That
    is what tells two notes apart, so it stays; a reader who follows a path into the document
    is given the one here.
    """

    found: list[Diagnostic]
    #: For each of `found`, the path to it in the document as written.
    paths: list[tuple[str | int, ...]]


def checked(
    source: str | PathLike[str],
    /,
    *,
    syntax: str | None = None,
    path: str | PathLike[str] | None = None,
    base: Folder | None = None,
    root: Path | None = None,
    library: PuppetLibrary | None = None,
    font: Font | None = None,
    limits: Limits | None = None,
    deep: bool = False,
) -> Checked:
    """:func:`check`, with where the document writes each finding: what the command runs."""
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
            return _as_found(exc.findings)

    def diagnosed(*, deep: bool) -> list[Diagnostic]:
        return diagnose(
            text,
            syntax=frontend.name,
            source=where,
            base=base,
            library=library,
            font=font,
            deep=deep,
            root=root,
        )

    found = diagnosed(deep=False)
    if limits is not None:
        found += _past(limits, text, where, frontend)
    if not deep:
        return _as_found(found)
    if _has_error(found):
        # Not compiled whole: each panel with no fault of its own still is, by itself.
        over = [item for item in found if limits is not None and item.rule == LIMIT_RULE]
        placed = diagnosed(deep=True)
        return _as_found([*placed, *(item for item in over if item not in placed)])
    try:
        book = compile_text(
            text,
            syntax=frontend.name,
            source=where,
            base=base,
            library=library,
            font=font,
            root=root,
        )
    except ScenetError as exc:
        if frontend.name == "script" or (exc.panel is None and exc.loc):
            # All there is to find: a script stops at its first, and a lone panel has one.
            return _as_found([*found, _failure(exc, text, where, frontend)])
        # In a scene, each other panel has a fault of its own to look for. Were none found,
        # the compile's own word stands.
        placed = diagnosed(deep=True)
        if not _has_error(placed):
            placed = [*found, *_indexed(exc.findings, text, frontend)]
        return _as_found(placed)
    # `book.notes`, what reading the document noticed, the check has already said.
    notes = _compile_notes(book, text, frontend)
    return Checked([*found, *notes.found], [*(item.path for item in found), *notes.paths])


def notes_on(
    book: Book, text: str, *, syntax: str, path: Path | None, root: Path | None
) -> list[Diagnostic]:
    """Every note on a document that compiled: what :func:`check` with `deep` finds in it.

    For `scenet build`, which has the document compiled already and compiles it no more.

    Args:
        book: What it compiled to.
        text: The document.
        syntax: What it is written in.
        path: Where it came from.
        root: The folder every file it names must be inside.
    """
    found = diagnose(text, syntax=syntax, source=path, root=root)
    return [*found, *_compile_notes(book, text, frontend_named(syntax)).found]


def _as_found(found: Sequence[Diagnostic]) -> Checked:
    """Findings of the check itself, which are at the path the document writes."""
    return Checked(list(found), [item.path for item in found])


def _failure(exc: ScenetError, text: str, source: Path | None, frontend: Frontend) -> Diagnostic:
    """What a compile was refused with, where it is written: the nearest place above, if need be."""
    region = None
    if frontend.locate is not None:
        steps = (exc.loc[:end] for end in range(len(exc.loc), -1, -1))
        region = next((at for step in steps if (at := frontend.locate(text, step))), None)
    elif exc.panel is not None:
        region = _named_at(exc.panel, 0, text, frontend, _script(text, frontend))
    return Diagnostic(
        rule=exc.rule,
        message=exc.detail,
        path=exc.loc,
        panel=exc.panel,
        source=source,
        region=region or DOCUMENT_START,
    )


def _past(limits: Limits, text: str, source: Path | None, frontend: Frontend) -> list[Diagnostic]:
    """What a document asks for past tighter limits than the language's, as a compile says it."""
    try:
        document = frontend.parse(text, source=source)
    except ScenetError:
        # What stops it from being read is a finding already.
        return []
    found = [
        Diagnostic(
            rule=LIMIT_RULE,
            message=item.message,
            path=item.loc,
            source=source,
            region=(frontend.locate(text, item.loc) if frontend.locate else None) or DOCUMENT_START,
        )
        for item in exceeded(document.panels, limits, scene=document.form != "panel")
    ]
    return _indexed(found, text, frontend)


def _indexed(found: Sequence[Diagnostic], text: str, frontend: Frontend) -> list[Diagnostic]:
    """Findings of a compile, a list's items at their index, as the check's own have them."""
    if frontend.locate is None:
        return list(found)
    return [replace(item, path=as_written(text, item.path)[0]) for item in found]


def _compile_notes(book: Book, text: str, frontend: Frontend) -> Checked:
    """What the compiler decided in each panel, where the document writes what it is about.

    A note about a whole panel is at the line that names the panel. A panel written alone is
    named nowhere, so such a note has no place in the text.
    """
    found: list[Diagnostic] = []
    paths: list[tuple[str | int, ...]] = []
    # Once for the document: read for each note, a long script took minutes.
    script = _script(text, frontend) if any(each.notes for each in book.panels.values()) else None
    for index, result in enumerate(book.panels.values()):
        for note in result.notes:
            whole = () if note.panel is None else ("panels", note.panel)
            path, region = note.path, None
            if frontend.locate is not None:
                path = _where_written(text, note.path, whole)
                if path not in ((), whole, ("panels", index)):
                    region = frontend.locate(text, path)
            elif script is not None and note.panel is not None:
                path = _without_names(note.path)
                region = _event_at(note.panel, note.path[len(whole) :], script)
            if region is None and note.panel is not None:
                region = _named_at(note.panel, index, text, frontend, script)
            found.append(replace(note, region=region))
            paths.append(path)
    return Checked(found, paths)


def _where_written(
    text: str, path: tuple[str | int, ...], whole: tuple[str | int, ...]
) -> tuple[str | int, ...]:
    """The path to what a note is about, every step of it in the document.

    In the panel; else at the top of the document, where a panel takes its cast and its
    setting from when it writes none; else at the last step there is, which for the figure of
    a picture is the picture.
    """
    written, held = as_written(text, path)
    if held == len(path):
        return written
    shared, above = as_written(text, path[len(whole) :])
    if whole and (above == len(shared) or (above and held <= len(whole))):
        return shared[:above]
    return written[:held]


def _without_names(path: tuple[str | int, ...]) -> tuple[str | int, ...]:
    """A script's path to a mark or to a figure of its picture, stopped at what holds them."""
    match path[2:]:
        case ("cast", _, "marks", _) | ("setting", "image", _):
            return path[:-1]
        case _:
            return path


@dataclass(frozen=True)
class _Script:
    """A comic script's lines, and which of them each panel is on."""

    lines: list[str]
    panels: dict[str, PanelLines]


def _script(text: str, frontend: Frontend) -> _Script | None:
    """Where a comic script's panels are written; `None` for a document that is not one."""
    if frontend.name != "script":
        return None
    return _Script(normalise_text(text).split("\n"), parse_script_document(text).lines)


def _event_at(panel: str, path: tuple[str | int, ...], script: _Script) -> Region | None:
    """The line of a comic script a path within a panel names: a cue, and nothing else."""
    match path:
        case ("script", int(index)):
            return whole_line(script.lines, script.panels[panel].events[index])
        case _:
            return None


def _named_at(
    panel: str, index: int, text: str, frontend: Frontend, script: _Script | None
) -> Region | None:
    """Where a document names one of its panels: its key, its `id` in a list, its heading."""
    if frontend.locate is not None:
        named = frontend.locate(text, ("panels", panel, KEY))
        return named or frontend.locate(text, ("panels", index, ID_KEY))
    return None if script is None else whole_line(script.lines, script.panels[panel].heading)


def _has_error(found: Sequence[Diagnostic]) -> bool:
    return any(item.level == "error" for item in found)


def findings_json(
    found: Sequence[Diagnostic],
    *,
    paths: Sequence[tuple[str | int, ...]] | None = None,
    documents: Collection[Path] | None = None,
) -> str:
    r"""Findings as `scenet check --format json` writes them: a list, one flat object each.

    `scenet schema --findings` describes it. ASCII, whatever the
    document holds, so that a pipe or a console of another encoding does not change it.

    Args:
        found: The findings, in the order to write them.
        paths: Where the document writes each. `None` when that is each finding's own path.
        documents: The files that were checked, as they were named. A finding in any other
            file -- a puppet, a contract, a `scenet.toml` -- is written with no `path`, whose
            keys would be that file's own words, and with no absolute path that was not
            typed. `None` when every finding is in a document.

    Returns:
        JSON, indented, ending in a line break.

    Example:
        >>> from scenet import check
        >>> from scenet.checks import findings_json
        >>> findings_json(check("cast: {a: {reference: alice}}"))
        '[]\n'
    """
    at = zip(found, [item.path for item in found] if paths is None else paths, strict=True)
    return f"{json.dumps([_as_data(*item, documents) for item in at], indent=2)}\n"


def _file(source: Path, documents: Collection[Path] | None) -> str:
    """The file a finding is in, as it was named: never absolute when nobody typed it so."""
    typed = documents is None or any(
        source == document or (document.is_absolute() and source.is_relative_to(document.parent))
        for document in documents
    )
    return (
        source.as_posix() if typed or not source.is_absolute() else reported_path(source, root=None)
    )


def _as_data(
    item: Diagnostic, path: tuple[str | int, ...], documents: Collection[Path] | None
) -> dict[str, Any]:
    """A finding as one flat object, every key always there."""
    region = item.region
    elsewhere = documents is not None and item.source is not None and item.source not in documents
    return {
        "rule": item.rule,
        "level": item.level,
        "message": item.message,
        "panel": item.panel,
        "path": [] if elsewhere else list(path),
        "file": None if item.source is None else _file(item.source, documents),
        "line": None if region is None else region.start.line,
        "column": None if region is None else region.start.column,
        "end_line": None if region is None else region.end.line,
        "end_column": None if region is None else region.end.column,
        "allowed": allowed_shown(item),
        "suggestion": suggestion_shown(item),
    }
