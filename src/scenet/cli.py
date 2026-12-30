"""Command-line entry point."""

import argparse
import importlib
import ipaddress
import json
import math
import os
import posixpath
import sys
import traceback
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from scenet import __version__, pipeline
from scenet.assets.artwork import CONTRACT_SUFFIX, JSON_CONTRACT_SUFFIX
from scenet.assets.contract import JSON_PUPPET_SUFFIX, PUPPET_SUFFIX
from scenet.build_files import Output, build_outputs
from scenet.compose import as_lists
from scenet.core import PanelCore
from scenet.errors import FileReadError, PanelSyntaxError, ScenetError
from scenet.findings import Diagnostic
from scenet.frontends.common import pointed_at
from scenet.frontends.positions import DOCUMENT_START
from scenet.frontends.registry import extensions, frontend_for, frontend_named
from scenet.limits import LIMITS
from scenet.paths import FileTooLargeError, document_text, read_document, within
from scenet.pipeline import Book
from scenet.safe_json import dump as dump_json
from scenet.safe_yaml import carrier, describe, echo, is_json_file, load
from scenet.safe_yaml import dump as dump_yaml
from scenet.watch import watch_loop

if TYPE_CHECKING:
    from scenet.checks import Checked

DESCRIPTION = "Compile a semantic comic-panel description into SVG."

EPILOGUE = """\
Scenet is a deterministic compiler: the same source always produces byte-identical
output. No generative image model is involved at any stage.

See https://creatoan.github.io/scenet/reference/language/ for the language.
"""

#: Where a bug is reported: what an internal error says to do.
ISSUES = "https://github.com/creatoan/scenet/issues"

#: The status of a fault in Scenet itself rather than in a document or a file:
#: `EX_SOFTWARE` from BSD's `sysexits.h`, which tells a script "not your input".
EXIT_INTERNAL = 70

#: The status of a command stopped by Ctrl-C: 128 plus `SIGINT`, as a shell reports it.
EXIT_INTERRUPTED = 130

#: Set to anything but empty or `0`, the same as `--traceback`.
DEBUG_VARIABLE = "SCENET_DEBUG"


#: Standard input, as a source of `build` and `check` and as a message names it. Known by
#: being this object, never by its text, which a file could have too.
STDIN = Path("<stdin>")

#: What `--stdin-kind` says standard input holds, and the syntax each is read in. YAML and
#: JSON hold a panel or a scene, which the document itself tells apart, as in a file.
STDIN_KINDS = {"panel": "yaml", "scene": "yaml", "script": "script"}
STDIN_KIND_HELP = (
    "what - holds: a panel or a scene, in YAML or JSON, which are told apart by what they say "
    "(default), or a comic script"
)

#: Each schema `scenet schema` writes in place of a panel's, by its flag, and what it is.
SCHEMA_KINDS = (
    ("--scene", "emit the multi-panel scene schema instead of the single-panel one"),
    ("--artwork", "emit the schema for an artwork contract, the *.art.yaml beside a picture"),
    ("--puppet", "emit the schema for a puppet file, the *.puppet.yaml a cast member names"),
    ("--core", "emit the schema for a Panel Core, the *.core.json a build writes"),
    ("--page-core", "emit the schema for a Page Core, the *.core.json a page writes"),
    (
        "--book-core",
        "emit the schema for a Book Core, the *.book.core.json a build writes with --core",
    ),
    ("--findings", "emit the schema for what `scenet check --format json` writes"),
)


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the `scenet` command.

    Exposed separately from :func:`main <scenet.cli.main>` so that tests, shell-completion
    generators and documentation tooling can inspect the interface without running it.

    Returns:
        A parser with the `build`, `check`, `schema` and `mcp` subcommands defined.
    """
    parser = argparse.ArgumentParser(
        prog="scenet",
        description=DESCRIPTION,
        epilog=EPILOGUE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"scenet {__version__}")
    parser.add_argument(
        "--traceback",
        action="store_true",
        help=(
            f"print the traceback of an internal error, for its report; {DEBUG_VARIABLE}=1 "
            "does the same"
        ),
    )

    subcommands = parser.add_subparsers(dest="command")
    build = subcommands.add_parser("build", help="compile a panel source to SVG")
    build.add_argument(
        "source",
        type=_source,
        nargs="+",
        help=(
            "a *.panel.yaml or *.scene.yaml document, or *.panel.json or *.scene.json, or a "
            "*.script comic script; or - for standard input; several may be given, each built "
            "as it is alone, in the order given"
        ),
    )
    build.add_argument("--stdin-kind", choices=tuple(STDIN_KINDS), help=STDIN_KIND_HELP)
    build.add_argument(
        "-o",
        "--output",
        help=(
            "the SVG to write, a name ending in .svg; or a folder to write into under the "
            "default name: one that exists, or a name ending in / or with no extension "
            "(default: alongside the source); a folder when several sources are given"
        ),
    )
    build.add_argument(
        "--core",
        action="store_true",
        help="also write the resolved Panel Core JSON, the inspectable intermediate tier",
    )
    build.add_argument(
        "--debug",
        action="store_true",
        help="also write a diagnostic overlay showing hulls, face zones, anchors and gaze",
    )
    build.add_argument(
        "--conditioning",
        action="store_true",
        help=(
            "also export each panel's staging for image models: an OpenPose pose, boxes "
            "with phrases, a depth map, a mask and the semantics, beside its SVG"
        ),
    )
    build.add_argument(
        "--live-text",
        action="store_true",
        help=(
            "emit selectable <text> instead of glyph outlines; smaller, but the SVG depends "
            "on the reader having a metrically compatible font installed; the print PDF "
            "embeds its faces, where their licences allow"
        ),
    )
    build.add_argument(
        "--mono",
        action="store_true",
        help=(
            "draw every value as its grey, ignoring any palette's colour: a black-and-white "
            "edition, byte for byte what palette: mono draws"
        ),
    )
    build.add_argument(
        "--no-aria",
        dest="aria",
        action="store_false",
        help=(
            "write no accessibility markup -- no role, title, desc or aria attributes -- "
            "for a pipeline that post-processes the SVG; it is otherwise byte-identical"
        ),
    )
    build.add_argument(
        "--embed-images",
        action="store_true",
        help=(
            "write each supplied picture into the SVG as a data: URI, so the file stands "
            "alone; by default it links the picture by the path the document wrote"
        ),
    )
    build.add_argument(
        "--strip",
        action="store_true",
        help="for a multi-panel document, also lay the panels out as a strip",
    )
    build.add_argument(
        "--pdf",
        action="store_true",
        help=(
            "also write the document as a print PDF beside the SVGs: lettering on the black "
            "plate, a page unit printed as 0.1 mm, a page's bleed around its trim"
        ),
    )
    build.add_argument("--quiet", action="store_true", help="suppress diagnostic notes")
    build.add_argument(
        "--watch",
        action="store_true",
        help="rebuild when a source or compilation dependency changes",
    )
    build.add_argument(
        "--root",
        type=Path,
        metavar="DIR",
        help=(
            "the folder every file a document names must be inside, through .. or a symbolic "
            "link; by default, the nearest folder above the document holding a scenet.toml, "
            "else the document's own"
        ),
    )

    check = subcommands.add_parser(
        "check",
        help="validate documents without compiling them",
        description=(
            "Report everything wrong with one or more documents, and exit non-zero if "
            "anything is an error. A note -- a balloon over a publisher's word limit, say "
            "-- is reported but does not fail the check. Nothing is written unless you ask "
            "for it.\n\n"
            "The default output is the same prose the compiler prints. `--format json` "
            "writes the findings as a list of flat objects, for a program or a model. "
            "`--format sarif` emits SARIF 2.1.0, which GitHub code scanning ingests "
            "directly. The checks that matter most here, such as an actor id that does not "
            "resolve to a cast member, cannot be expressed in the published JSON Schema, "
            "so these are the only machine-readable forms of them."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    check.add_argument(
        "sources",
        type=_source,
        nargs="+",
        help=(
            "documents to check, or - for standard input; several may be given, and all are "
            "reported together"
        ),
    )
    check.add_argument("--stdin-kind", choices=tuple(STDIN_KINDS), help=STDIN_KIND_HELP)
    check.add_argument(
        "--format",
        choices=("text", "json", "sarif"),
        default="text",
        dest="format",
        help="text for people (default), json for programs, sarif for code scanning",
    )
    check.add_argument(
        "-o",
        "--output",
        type=Path,
        help="write the report to a file instead of stdout",
    )
    check.add_argument(
        "--quiet",
        action="store_true",
        help="suppress the per-file success line; findings are always reported",
    )
    check.add_argument(
        "--deep",
        action="store_true",
        help=(
            "also run the full compiler on documents that pass every cheap check, to "
            "additionally catch layout and balloon-placement failures and to report the "
            "compiler's notes; costs a real compile, including font metrics, so off by "
            "default"
        ),
    )
    check.add_argument(
        "--root",
        type=Path,
        metavar="DIR",
        help=(
            "the folder every file a document names must be inside, through .. or a symbolic "
            "link; by default, the nearest folder above the document holding a scenet.toml, "
            "else the document's own"
        ),
    )

    schema = subcommands.add_parser(
        "schema",
        help="print the JSON Schema for a panel document",
        description=(
            "Emit the JSON Schema describing a panel, derived from the same models the "
            "compiler validates against. Editors use it for completion and inline "
            "validation, so what the editor suggests cannot drift from what compiles."
        ),
    )
    schema.add_argument("-o", "--output", type=Path, help="write to a file instead of stdout")
    which = schema.add_mutually_exclusive_group()
    for flag, said in SCHEMA_KINDS:
        which.add_argument(flag, action="store_true", help=said)
    schema.add_argument(
        "--strict",
        action="store_true",
        help=(
            "emit the schema a structured-output mode can decode against: cast and panels as "
            "lists, every key present, null where nothing is meant, a scene's panels each whole"
        ),
    )

    convert = subcommands.add_parser(
        "convert",
        help="write a document in JSON, or in YAML",
        description=(
            "Write a panel, a scene, a puppet file or an artwork contract in the other carrier "
            "of the language: JSON, which programs and models write, or Scenet YAML. The two "
            "hold one data model, so the document converted builds what it built. Its keys "
            "stay in the order written, a number is written as it was, an extension key is "
            "kept; a comment is not. --lists writes `panels` and every `cast` as lists, "
            "which no tool that sorts keys can reorder."
        ),
    )
    convert.add_argument("file", type=Path, help="the document to convert")
    convert.add_argument(
        "--to", choices=("json", "yaml"), required=True, help="the carrier to write it in"
    )
    convert.add_argument(
        "--lists",
        action="store_true",
        help="write `panels` and every `cast` as lists, each item with its `id`",
    )
    convert.add_argument("-o", "--output", type=Path, help="write to a file instead of stdout")

    mcp = subcommands.add_parser(
        "mcp",
        help="serve the compiler to a model over the Model Context Protocol",
        description=(
            "Run an MCP server whose tools read the specification, list the characters, "
            "validate, compile and render -- so a model can check its own panel and fix "
            "what it got wrong, with nobody relaying error text. Needs the optional "
            "extra: pip install 'scenet[mcp]'.\n\n"
            "stdio is for a client that launches the server itself; streamable-http "
            "listens for remote clients, and has no authentication, so it binds to "
            "localhost unless told otherwise."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mcp.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="stdio (default) or streamable-http",
    )
    mcp.add_argument(
        "--host", default="127.0.0.1", help="address to listen on, for streamable-http"
    )
    mcp.add_argument("--port", type=int, default=8000, help="port, for streamable-http")
    mcp.add_argument(
        "--allow-remote",
        action="store_true",
        help=(
            "let streamable-http listen beyond this machine, on a --host that is not a "
            "loopback address; the server has no authentication and no encryption, so put "
            "something that provides both in front of it first"
        ),
    )
    mcp.add_argument(
        "--allow-origin",
        action="append",
        default=[],
        metavar="ORIGIN",
        help=(
            "an Origin a browser client may call streamable-http from, such as "
            "http://localhost:6274, beyond the server's own; may be repeated"
        ),
    )
    mcp.add_argument(
        "--timeout",
        type=_seconds,
        metavar="SECONDS",
        help="the most seconds one tool call may take before it is stopped (default: 60)",
    )
    mcp.add_argument(
        "--root",
        type=Path,
        metavar="DIR",
        help=(
            "a folder a stdio server's documents may name files in, which a document's "
            "tools read and nothing else; refused over streamable-http"
        ),
    )
    mcp.add_argument(
        "--output",
        type=Path,
        metavar="DIR",
        help=(
            "a folder a stdio server's build tool writes new files in, and never over "
            "other contents; refused over streamable-http"
        ),
    )
    return parser


def _source(written: str) -> Path:
    """A document to read: a file, or standard input for `-`, which `./-` is not."""
    return STDIN if written == "-" else Path(written)


def _refuse_stdin(sources: Sequence[Path], args: argparse.Namespace) -> bool:
    """Report a use of standard input that means nothing, and say whether there was one."""
    dashes = sum(source is STDIN for source in sources)
    if dashes > 1:
        said = "standard input can be read only once; give - once"
    elif dashes and getattr(args, "watch", False):
        said = "--watch rebuilds when a file changes, and standard input is not one"
    elif dashes and args.command == "build" and args.output is None:
        said = (
            "standard input has no name to call the SVG after; say where to write it, as -o out.svg"
        )
    elif dashes and sys.stdin is None:
        said = "standard input is closed, and a source is -"
    elif not dashes and args.stdin_kind is not None:
        said = "--stdin-kind says what - holds, and no source is -"
    else:
        return False
    print(f"scenet: {said}", file=sys.stderr)
    return True


@dataclass(frozen=True)
class _Piped:
    """A document read from standard input."""

    #: Its text.
    text: str
    #: The syntax it is read in.
    syntax: str


def _read_stdin(kind: str | None) -> _Piped:
    """The document on standard input, read as a file is: UTF-8, and no larger than one may be.

    Raises:
        FileReadError: It is larger than the most Scenet reads of a document, or the system
            will not read it.
        PanelSyntaxError: Rule `syntax`: it is not UTF-8.
    """
    syntax = STDIN_KINDS[kind or "panel"]
    limit = LIMITS.document_bytes
    try:
        data = sys.stdin.buffer.read(limit + 1)
    except OSError as exc:
        raise FileReadError(exc.errno, exc.strerror, str(STDIN)) from exc
    if len(data) > limit:
        raise FileReadError.of(FileTooLargeError(STDIN, limit, "a document"))
    return _Piped(document_text(data, STDIN, error=frontend_named(syntax).error), syntax)


def _seconds(written: str) -> float:
    """A number of seconds greater than nought, for `--timeout`."""
    try:
        seconds = float(written)
    except ValueError:
        seconds = 0.0
    if not (math.isfinite(seconds) and seconds > 0):
        raise argparse.ArgumentTypeError(f"{written!r} is not a number of seconds above 0")
    return seconds


def _refuse_unsupported(paths: Sequence[Path]) -> bool:
    """Report every path no frontend reads, and say whether there were any.

    `build` dispatches on the extension, so a file it has no frontend for is a mistake in
    the invocation rather than in a panel -- the same class as a missing file, and
    reported the same way rather than escaping as a traceback.
    """
    known = extensions()
    expected = ", ".join(known)
    paths = [path for path in paths if path is not STDIN]
    refused = [path for path in paths if path.suffix.lower() not in known]
    for path in refused:
        print(
            f"scenet: {path}: unsupported extension '{path.suffix}'; expected one of {expected}",
            file=sys.stderr,
        )
    # A contract is YAML, and read as a panel it would be a page of unknown keys. It is
    # checked through a panel that casts its figures, which is what knows its picture.
    contracts = [
        path
        for path in paths
        if path.name.lower().endswith((CONTRACT_SUFFIX, JSON_CONTRACT_SUFFIX))
    ]
    for path in contracts:
        print(
            f"scenet: {path}: an artwork contract is not a document; it is checked through "
            "the panel that casts its figures, beside its picture",
            file=sys.stderr,
        )
    # A puppet is YAML too, and is checked the same way: through a document that casts it.
    puppets = [
        path for path in paths if path.name.lower().endswith((PUPPET_SUFFIX, JSON_PUPPET_SUFFIX))
    ]
    for path in puppets:
        print(
            f"scenet: {path}: a puppet is not a document; it is checked through a document "
            "whose cast names it, with reference: and its path",
            file=sys.stderr,
        )
    return bool(refused or contracts or puppets)


def run_build(args: argparse.Namespace) -> int:
    """Run a one-shot build or keep rebuilding while compilation inputs change."""
    if _refuse_stdin(args.source, args):
        return 2
    if not args.watch:
        return _run_build_once(args)

    sources: list[Path] = args.source
    dependencies: set[Path] = {source.resolve() for source in sources}
    try:
        try:
            status = _run_build_once(args, dependencies)
        except Exception as exc:
            print(f"scenet: initial watch build failed: {describe_failure(exc)}", file=sys.stderr)
            status = 1

        # A bad initial save, missing source or output-name clash is recoverable in watch
        # mode. Keep watching until the source is fixed or the user stops the command.
        def rebuild() -> None:
            # Keep the previous dependency set if this build fails. Add dependencies seen
            # by the new attempt as well, so a partial failure cannot blind the watcher.
            attempted: set[Path] = {source.resolve() for source in sources}
            try:
                _run_build_once(args, attempted)
            except Exception as exc:
                print(f"scenet: watch rebuild failed: {describe_failure(exc)}", file=sys.stderr)
            finally:
                dependencies.update(attempted)

        watch_loop(dependencies, rebuild)
    except KeyboardInterrupt:
        return 0
    return status


def _run_build_once(args: argparse.Namespace, dependencies: set[Path] | None = None) -> int:
    """Run the `build` subcommand: compile each document and write its outputs.

    Args:
        args: Parsed arguments from :func:`build_parser <scenet.cli.build_parser>`.
        dependencies: Optional set to populate with compilation inputs for watch mode.

    Returns:
        A process exit status -- `0` on success, `1` when a document could not be
        compiled, `2` when a source file does not exist or has an extension no frontend
        reads, or when its outputs would clash. With several sources, the highest of
        theirs: a document that fails does not stop the others from being built.

    Every error the compiler can raise inherits `ScenetError`, and all of them mean
    "your panel cannot be compiled" rather than "scenet broke" -- so they are reported
    as a plain one-line message rather than a traceback.
    """
    sources: list[Path] = args.source
    missing = [source for source in sources if source is not STDIN and not source.exists()]
    for source in missing:
        print(f"scenet: no such file: {source}", file=sys.stderr)
    if missing:
        return 2
    if (
        _refuse_unsupported(sources)
        or _refuse_several_outputs(args.output, sources)
        or _refuse_output(args.output)
        or _refuse_root(args.root, sources)
    ):
        return 2

    if len(sources) == 1:
        # One document is built as it always was: what it reads is recorded only when
        # watched, and no path of it is resolved, which can fail where a write did not.
        done = _build_one(sources[0], args, dependencies, several=False, position=0)
        if isinstance(done, int):
            return done
        _finish(done, done.outputs, quiet=args.quiet)
        return 0
    return _build_several(sources, args, dependencies)


def _build_several(
    sources: list[Path], args: argparse.Namespace, dependencies: set[Path] | None
) -> int:
    """Build several documents, each as it is alone; the highest of their statuses.

    Every document is compiled before anything is written, so that two documents that
    would write the same file, or one that would replace a file another reads, are
    refused before either has written anything.
    """
    status = 0
    built: list[_Built] = []
    readers: dict[str, list[tuple[int, Path]]] = {}
    for position, source in enumerate(sources):
        # Every file the document reads, its own text included; recording them does not
        # change what it compiles to.
        read: set[Path] = {source.resolve()}
        try:
            done = _build_one(source, args, read, several=True, position=position)
        finally:
            if dependencies is not None:
                dependencies.update(read)
        for path in sorted(read):
            readers.setdefault(_where(path), []).append((position, source))
        if isinstance(done, int):
            status = max(status, done)
        else:
            built.append(done)
    writes = _refuse_shared(built, readers)
    if writes is None:
        return 2
    for each, outputs in zip(built, writes, strict=True):
        _finish(each, outputs, quiet=args.quiet)
    return status


@dataclass(frozen=True)
class _Built:
    """A document compiled and checked, and what writing it does and says."""

    #: The document, as it was typed.
    source: Path
    #: Where it was given among the sources, from 0.
    position: int
    #: Every file it writes, in the order it writes them, the pictures it copies last.
    outputs: list["_Output"]
    #: The pictures among `outputs`, which another document may write as well.
    pictures: list["_Output"]
    #: What to say, whatever `--quiet` asked, of each file a copy replaces, by that file.
    replaced: list[tuple[Path, str]]
    #: Each `note:` line to print, empty under `--quiet`.
    notes: list[str]


def _build_one(
    source: Path,
    args: argparse.Namespace,
    dependencies: set[Path] | None,
    *,
    several: bool,
    position: int,
) -> "_Built | int":
    """Compile one document and check its outputs; or the status it fails with, said.

    Among several documents, a message that does not start with the document's name says
    it first, and so does each note.
    """
    named = f"{source}: " if several else ""
    piped: _Piped | None = None
    try:
        if source is STDIN:
            piped = _read_stdin(args.stdin_kind)
            book = pipeline.compile(
                piped.text,
                syntax=piped.syntax,
                path=source,
                dependencies=dependencies,
                root=args.root,
            )
        else:
            book = pipeline.compile(source, dependencies=dependencies, root=args.root)
    except ScenetError as exc:
        said = _compile_failure(exc, source, args.root, piped)
        print(f"scenet: {'' if said.startswith(f'{source}:') else named}{said}", file=sys.stderr)
        return 1

    # `foo.panel.yaml` becomes `foo.svg`, not `foo.panel.svg`.
    written = next(
        (source.name.removesuffix(known) for known in extensions() if source.name.endswith(known)),
        source.name,
    )
    stem = "stdin" if source is STDIN else written.removesuffix(".panel").removesuffix(".scene")
    base = _output_base(args.output, source, f"{stem}.svg")

    single = len(book.panels) == 1 and "panel" in book.panels
    printed = _printed(book) if args.pdf else {}
    pdf = (
        _print(book, base, live_text=args.live_text, mono=args.mono, named=named)
        if args.pdf
        else None
    )
    outputs = [] if isinstance(pdf, int) else _outputs(book, base, args, single=single, pdf=pdf)
    copies = _Copies() if args.embed_images else _copies(book, source, base)
    outputs += copies.outputs
    refused = pdf if isinstance(pdf, int) else 2 if _refuse_clashes(outputs) else 0
    if refused:
        return refused

    notes: list[str] = []
    if not args.quiet:
        # What reading the document noticed, each naming its line, then what the compiler
        # decided in each panel, then what print leaves out.
        notes = [*(note.message for note in book.notes), *copies.notes]
        for name, result in book.panels.items():
            said = [note.message for note in result.notes]
            notes += said if single else [f"{name}: {message}" for message in said]
        if args.pdf:
            from scenet.emit.pdf import print_notes  # noqa: PLC0415 -- loaded only by the command that needs it

            notes += print_notes(
                printed, live_text=args.live_text, resources=book.resources, pages=book.pages
            )
    return _Built(
        source,
        position,
        outputs,
        copies.outputs,
        copies.replaced,
        [f"{named}{note}" for note in notes],
    )


def _where(path: Path) -> str:
    """One file however it is spelled: through `..` and symbolic links, ignoring case."""
    try:
        resolved = path.resolve()
    except RuntimeError:
        # A symbolic link that loops, which Python 3.12 will not follow even when not
        # strict. Writing there fails later, and says so, as it does for one document.
        resolved = Path(os.path.abspath(path))  # noqa: PTH100 -- resolving is what failed
    return os.path.normcase(resolved).casefold()


def _refuse_shared(
    built: list[_Built], readers: dict[str, list[tuple[int, Path]]]
) -> list[list["_Output"]] | None:
    """What each document writes, unless that would lose a file; then `None`, said.

    Two documents may not write the same file, and none may write over a file another
    document reads: its text, a picture, a font. A file is the same however its path is spelled
    -- absolute or relative, through `..` or a symbolic link -- and ignoring case, as
    :func:`_refuse_clashes` compares one document's. A picture two documents link at the
    same path is the same file twice, and is written once, by the first; two different
    pictures there, or the same picture at links that differ in case, are a clash.

    Args:
        built: The documents that compiled, in the order given.
        readers: Each file any document read, by :func:`_where`, and which read it.
    """
    claimed: dict[str, tuple[Path, _Built]] = {}
    writes: list[list[_Output]] = []
    for each in built:
        kept: list[_Output] = []
        for path, content in each.outputs:
            key = _where(path)
            reader = next(
                (source for at, source in readers.get(key, []) if at != each.position), None
            )
            if reader is not None:
                print(
                    f"scenet: {each.source} would write {path}, which {reader} reads; build "
                    "them into different folders, or one at a time",
                    file=sys.stderr,
                )
                return None
            if key not in claimed or claimed[key][1] is each:
                claimed.setdefault(key, (path, each))
                kept.append((path, content))
                continue
            first, other = claimed[key]
            picture = dict(each.pictures).get(path)
            earlier = dict(other.pictures).get(first)
            # Compared as written, not resolved: Windows resolves a folder that is there to
            # its own case, and its paths are equal ignoring case; a link that differs in
            # case is not found on every system.
            if (
                picture is not None
                and earlier is not None
                and os.path.abspath(path) == os.path.abspath(first)  # noqa: PTH100 -- as written
                and picture() == earlier()
            ):
                continue
            print(
                f"scenet: {other.source} and {each.source} would both write {path}"
                + (f" (and {first})" if str(first) != str(path) else "")
                + "; build them into different folders, or one at a time",
                file=sys.stderr,
            )
            return None
        writes.append(kept)
    return writes


def _finish(built: _Built, outputs: list["_Output"], *, quiet: bool) -> None:
    """Write a document's outputs, then say what was written and noticed."""
    for path, content in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(path, content())
    # Said whatever `--quiet` asked: a file that was there is gone. Not of a copy another
    # document made first, which said it.
    written = {path for path, _ in outputs}
    for target, replaced in built.replaced:
        if target in written:
            print(f"scenet: {replaced}", file=sys.stderr)

    if not quiet:
        for path, _ in outputs:
            print(f"wrote {path}")
        for note in built.notes:
            print(f"note: {note}")


#: Rules `build` finds without a line, and `check` places at the key that is wrong.
_PLACED_BY_CHECK = frozenset({"conflicting-setting", "missing-glyph"})


def _compile_failure(
    exc: ScenetError,
    source: Path | None = None,
    root: Path | None = None,
    piped: _Piped | None = None,
) -> str:
    """What `build` says of a document it could not compile, in one line.

    Every ScenetError is "your panel cannot be compiled" rather than "scenet broke", so
    they all get a plain message instead of a traceback.
    """
    # Read only on a failure, which is rare, and not at every start.
    from scenet.diagnostics import diagnose, diagnose_file, named_file_finding  # noqa: PLC0415 -- loaded only by the command that needs it

    # A file that cannot be read is an `OSError` too, and says which and why as any other
    # file the system refuses does.
    if isinstance(exc, OSError):
        return describe_failure(exc)
    # KeyError stringifies as repr(args[0]), which wraps the message in whichever quote
    # style avoids escaping -- so a message containing an apostrophe comes out
    # double-quoted. Reading args[0] directly sidesteps that entirely.
    if isinstance(exc, KeyError) and exc.args:
        return str(exc.args[0])
    # A failure that knows its line says it as `check` does, and a fault in a file the
    # document names is said in that file; one that knows neither keeps its message.
    first = named_file_finding(exc, source=source, base=source.parent if source else None)
    first = first or (exc.findings[0] if exc.findings else None)
    if first is not None and first.source is not None and first.region is not None:
        return _located(first)
    # A failure that knows no line is placed as `check --deep` places the same rule, which
    # reads the text and so can: at the key that is wrong, in the panel that wrote it. Only
    # for the rules that need it, so that a solver failure is not compiled twice; and when a
    # document has two faults of the rule, the first is the one said.
    if source is not None and exc.rule in _PLACED_BY_CHECK:
        try:
            checked = (
                diagnose_file(source, deep=True, root=root)
                if piped is None
                else diagnose(piped.text, syntax=piped.syntax, source=source, deep=True, root=root)
            )
        except OSError:
            checked = []
        for item in checked:
            if item.rule == exc.rule and item.level == "error":
                return _located(item)
    # A fault validation found in the document has its path but no line: it is placed
    # where its frontend says the path is written, as `check` places the same fault.
    placed = _placed(first, source, piped) if first is not None else None
    if placed is not None:
        return _located(placed)
    return str(exc)


def _placed(
    finding: Diagnostic, source: Path | None, piped: _Piped | None = None
) -> Diagnostic | None:
    """A finding in `source` with a path and no line, at the line its path is written on.

    `None` for one in another file, one with no path, or a document whose frontend cannot
    place a path.
    """
    if source is None or finding.source != source or not finding.path:
        return None
    try:
        frontend = frontend_for(source) if piped is None else frontend_named(piped.syntax)
        if frontend.locate is None:
            return None
        text = read_document(source) if piped is None else piped.text
        region = frontend.locate(text, pointed_at(finding.rule, finding.path))
    except (OSError, ScenetError):
        return None
    return replace(finding, region=region or DOCUMENT_START)


def _write(path: Path, content: str | bytes) -> None:
    """One output: text with LF line endings everywhere, or a PDF's bytes as they are."""
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8", newline="\n")


def _print(book: Book, base: Path, *, live_text: bool, mono: bool, named: str = "") -> bytes | int:
    """The print PDF, built before anything is written; or the status a refusal exits with.

    A picture print cannot carry fails the document's build, and leaves no half-built set
    of its files behind; among several documents, the message names it first. An `-o`
    naming a PDF never gets here: `-o` names the SVG, or a folder, and the PDF goes beside
    it.
    """
    # Print is the heavy part of a build, and only `--pdf` needs it.
    from scenet.emit.pdf import render_pdf  # noqa: PLC0415 -- loaded only by the command that needs it

    try:
        return render_pdf(
            book.core,
            resources=book.resources,
            live_text=live_text,
            mono=mono,
        )
    except ValueError as exc:
        print(f"scenet: {named}{exc}", file=sys.stderr)
        return 1


def _printed(book: Book) -> dict[str, PanelCore]:
    """The panels a print PDF draws, which :func:`printed_panels` decides."""
    from scenet.emit.pdf import printed_panels  # noqa: PLC0415 -- loaded only by the command that needs it

    return printed_panels(book.pages, {name: result.core for name, result in book.panels.items()})


@dataclass(frozen=True)
class _Copies:
    """The pictures a build copies beside its SVGs, and what it says about them."""

    #: Each picture to write, where its SVG links it.
    outputs: list["_Output"] = field(default_factory=list)
    #: What to say of each picture linked, copied or not.
    notes: list[str] = field(default_factory=list)
    #: What to say, whatever `--quiet` asked, of each file a copy replaces, by that file.
    replaced: list[tuple[Path, str]] = field(default_factory=list)


def _copies(book: Book, source: Path, base: Path) -> _Copies:
    """The pictures to copy beside the SVGs, so that each link finds its picture there.

    A link is the path the document wrote, which a viewer reads from beside the SVG. Beside
    the document -- where `build` writes by default -- that finds the picture already;
    anywhere else, the picture is copied to that path beside the SVG, so the SVG shows it
    wherever it was written. The path is not rewritten instead: librsvg refuses a link out of
    the SVG's folder, so that would only move the failure. For the same reason a picture
    the document reaches with `..` is not copied, since its copy would land outside the
    folder the build writes in; a note says so.

    A file already where a copy goes is left alone when it is the picture, and replaced when
    it is not -- which the build says, since nothing is lost silently.
    """
    linked = sorted(
        {
            (result.core.backdrop.image.href, result.core.backdrop.image.sha256)
            for result in book.panels.values()
            if result.core.backdrop is not None and result.core.backdrop.image is not None
        }
    )
    copies = _Copies()
    for href, digest in linked:
        target = base.parent / href
        if target.resolve() == (source.parent / href).resolve():
            continue
        if posixpath.normpath(href).startswith(".."):
            copies.notes.append(
                f"{href} is linked, and is outside the document's folder, so it was not copied "
                f"beside the SVG, in {base.parent}; build with --embed-images, or beside the "
                "document"
            )
            continue
        data = book.resources[digest]
        if target.is_file():
            if target.stat().st_size == len(data) and target.read_bytes() == data:
                continue
            copies.replaced.append(
                (target, f"replaced {target}, which was not the picture {href} the document links")
            )
        copies.outputs.append((target, partial(bytes, data)))
        copies.notes.append(
            f"{href} is linked, so it was copied beside the SVG, to {target}; build with "
            "--embed-images for an SVG that stands alone"
        )
    return copies


_Output = Output


def _outputs(
    book: Book, base: Path, args: argparse.Namespace, *, single: bool, pdf: bytes | None = None
) -> list[_Output]:
    """Every file a build writes, in the order it writes them: :func:`build_outputs`'s."""
    return build_outputs(
        book,
        base,
        single=single,
        pdf=pdf,
        embed_images=args.embed_images,
        live_text=args.live_text,
        mono=args.mono,
        aria=args.aria,
        core=args.core,
        debug=args.debug,
        conditioning=args.conditioning,
        strip=args.strip,
    )


def _refuse_clashes(outputs: list[_Output]) -> bool:
    r"""Report two outputs that would be written to the same file.

    A panel named `page-1` or `strip` would otherwise silently replace a page or the strip
    -- exactly the kind of loss Scenet refuses everywhere else. Paths are compared ignoring
    case, because Windows and macOS do, and a document should build the same set of files
    everywhere.

    A name that would climb out of the folder, or end in `.debug`, is no panel's: `.`, `/`
    and `\` are never part of an identifier, and validation refuses it before anything
    is built.

    Returns:
        Whether a clash was refused.
    """
    seen: dict[str, Path] = {}
    for path, _ in outputs:
        key = str(path).casefold()
        if key in seen:
            print(
                f"scenet: two outputs would both be written to {path}"
                # As text: Windows' paths are equal ignoring case.
                + (f" (and {seen[key]})" if str(seen[key]) != str(path) else "")
                + "; rename the panel that clashes",
                file=sys.stderr,
            )
            return True
        seen[key] = path
    return False


def _output_base(written: str | None, source: Path, default: str) -> Path:
    """Where `build` writes its main output, from what `-o` said.

    A path naming a folder -- one that exists, one written with a trailing separator, as
    `out/`, or one with no extension, as `out` -- takes the default name inside it, as `cp`
    does, and is made if it is not there. Anything else is the SVG to write, and ends in
    `.svg`: :func:`_refuse_output <scenet.cli._refuse_output>` has refused the rest.

    Args:
        written: The `-o` argument exactly as given, or `None` when there was none.
        source: The document being built.
        default: The name the output takes beside its source.

    Returns:
        The path of the main SVG; every other output is named after it.
    """
    if written is None:
        return source.with_name(default)
    path = Path(written)
    return path / default if _names_folder(written) else path


def _names_folder(written: str) -> bool:
    """Whether an `-o` is a folder: one there, or a name ending in a separator or bare."""
    separators = tuple(separator for separator in (os.sep, os.altsep) if separator)
    path = Path(written)
    return written.endswith(separators) or path.is_dir() or not path.suffix


def _refuse_output(written: str | None) -> bool:
    """Report an `-o` for `build` that is neither a folder nor an SVG's name.

    Every SVG a build writes ends in `.svg`, and every other output is named after the
    main SVG, so `-o out.pdf` would put an SVG in a file named for a PDF -- and the PDF
    `--pdf` writes beside it on top of it.

    Returns:
        Whether it was refused.
    """
    if written is None or _names_folder(written) or Path(written).suffix.lower() == ".svg":
        return False
    print(
        f"scenet: -o names the SVG, which ends in .svg, or a folder; {written} is neither: "
        f"write {Path(written).with_suffix('.svg')} for the file, or {written}/ for a folder",
        file=sys.stderr,
    )
    return True


def _refuse_several_outputs(written: str | None, sources: Sequence[Path]) -> bool:
    """Report an `-o` that is not a folder, for a build of several sources.

    Each document's outputs are named after its own SVG, so one name for all of them would
    have the second document write over the first.

    Returns:
        Whether it was refused.
    """
    if written is None or len(sources) < 2 or _names_folder(written):
        return False
    print(
        f"scenet: -o names a folder when several sources are built, as "
        f"{Path(written).with_suffix('')}/; {written} names one file",
        file=sys.stderr,
    )
    return True


def _refuse_root(root: Path | None, sources: Sequence[Path]) -> bool:
    """Report a `--root` that is not a folder, or that does not hold every document.

    Returns:
        Whether it was refused.
    """
    if root is None:
        return False
    if not root.is_dir():
        print(f"scenet: --root {root} is not a folder", file=sys.stderr)
        return True
    outside = [source for source in sources if not within(source, root)]
    for source in outside:
        print(f"scenet: {source} is outside --root {root}, which must hold it", file=sys.stderr)
    return bool(outside)


def _refuse_directory(output: Path | None) -> bool:
    """Report an `-o` that names a directory, for a command that writes one file.

    Returns:
        Whether it was refused.
    """
    if output is not None and output.is_dir():
        print(f"scenet: {output} is a directory; -o names the file to write", file=sys.stderr)
        return True
    return False


def _checked(source: Path, args: argparse.Namespace) -> "Checked":
    """Everything `check` finds in one source, standard input included.

    One that cannot be read is a finding too, so that it hides nothing of the others.
    """
    from scenet.checks import Checked, checked  # noqa: PLC0415 -- loaded only by the command that needs it

    try:
        if source is not STDIN:
            return checked(source, deep=args.deep, root=args.root)
        piped = _read_stdin(args.stdin_kind)
    except (PanelSyntaxError, FileReadError) as exc:
        return Checked(list(exc.findings), [item.path for item in exc.findings])
    return checked(piped.text, syntax=piped.syntax, path=source, deep=args.deep, root=args.root)


def run_check(args: argparse.Namespace) -> int:
    """Run the `check` subcommand: validate documents and report what is wrong.

    Args:
        args: Parsed arguments from :func:`build_parser <scenet.cli.build_parser>`.

    Returns:
        A process exit status -- `0` when no document has an error (notes may have been
        printed), `1` when any has one, `2` when a file does not exist or has an
        extension no frontend reads.

    Unlike `build`, this never stops at the first fault. pydantic reports every field
    error at once and a run over several files reports all of them, because a caller
    fixing them -- a person or an agent -- wants the whole list, not one round trip per
    mistake.
    """
    sources: list[Path] = args.sources
    if _refuse_stdin(sources, args):
        return 2
    missing = [path for path in sources if path is not STDIN and not path.exists()]
    for path in missing:
        print(f"scenet: no such file: {path}", file=sys.stderr)
    if missing:
        return 2
    # Checked as `build` would read it, or not at all: calling a file `build` refuses
    # "ok" would be a confident false clean.
    if (
        _refuse_unsupported(sources)
        or _refuse_directory(args.output)
        or _refuse_root(args.root, sources)
    ):
        return 2

    # Only `check` reads a document as a diagnostic, so only it pays for the modules.
    from scenet.checks import findings_json  # noqa: PLC0415 -- loaded only by the command that needs it
    from scenet.diagnostics import to_sarif  # noqa: PLC0415 -- as above

    reports = [_checked(source, args) for source in sources]
    found = [item for report in reports for item in report.found]
    # A note reports a house limit, and the document still compiles: only an error fails.
    status = 1 if any(item.level == "error" for item in found) else 0

    if args.format != "text":
        # SARIF's paths are relative to the working directory, which is the repository root
        # under CI and is what code scanning matches results against. Each ends in a newline
        # because this is a text file people will `cat`, and JSON without one is a nuisance
        # in a terminal and in a diff.
        report = (
            findings_json(
                found,
                paths=[path for report in reports for path in report.paths],
                documents=sources,
            )
            if args.format == "json"
            else f"{json.dumps(to_sarif(found, root=Path.cwd()), indent=2, ensure_ascii=False)}\n"
        )
        if args.output:
            _write_report(args.output, report, quiet=args.quiet)
        else:
            # stdout carries the document and nothing else, so that
            # `scenet check --format sarif x > results.sarif` produces a parseable file.
            _print_document(report)
        return status

    lines = [f"{_located(item)}\n" for item in found]
    if args.output:
        # The report and nothing else, as for SARIF: empty when every document is valid.
        _write_report(args.output, "".join(lines), quiet=args.quiet)
        return status
    sys.stderr.write("".join(lines))

    if not status and not args.quiet:
        for path in sources:
            print(f"{path}: ok")
    return status


def _located(item: Diagnostic) -> str:
    """A finding as a compiler prints one: `file:line:column: rule: message`.

    What `check` reports, and what `build` reports of a failure that has a place. A note says
    so after the position, and a finding in a panel of a scene names the panel after the
    rule, as `[panel three] `, before its message. A note with no place in the text has no
    line and no column.
    """
    where = item.source if item.source else "<string>"
    start = item.region.start if item.region else DOCUMENT_START.start
    place = "" if item.region is None and item.level == "note" else f"{start.line}:{start.column}:"
    level = "note: " if item.level == "note" else ""
    panel = f"[panel {echo(item.panel)}] " if item.panel is not None else ""
    return f"{where}:{place} {level}{item.rule}: {panel}{item.message}"


def _write_report(output: Path, report: str, *, quiet: bool) -> None:
    """Write a report where `-o` said, and say so unless asked to be quiet."""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8", newline="\n")
    if not quiet:
        print(f"wrote {output}")


def run_schema(args: argparse.Namespace) -> int:
    """Emit the panel JSON Schema.

    Generated from the pydantic models rather than hand-written, so editor completion
    is derived from the compiler's own definition of the language and the two cannot
    disagree. It describes the syntax as written, not the IR it normalises into; see
    :mod:`scenet.schema <scenet.schema>`.
    """
    if _refuse_directory(args.output):
        return 2
    which = next(
        (
            kind
            for kind in (
                "scene",
                "artwork",
                "puppet",
                "core",
                "page_core",
                "book_core",
                "findings",
            )
            if getattr(args, kind)
        ),
        "panel",
    )
    if args.strict and which not in ("panel", "scene"):
        # A model writes documents; a puppet file or a contract is written by an artist, and
        # a Core by a compile.
        print(
            f"scenet: --strict is for a panel or a scene, not --{which.replace('_', '-')}",
            file=sys.stderr,
        )
        return 2
    # Only `schema` needs the models turned into JSON Schema, which is not cheap to load.
    from scenet.schema import (  # noqa: PLC0415 -- loaded only by the command that needs it
        artwork_schema,
        book_core_schema,
        core_schema,
        findings_schema,
        page_core_schema,
        panel_schema,
        puppet_schema,
        scene_schema,
        strict_schema,
    )

    schema = (
        strict_schema(scene=which == "scene")
        if args.strict
        else {
            "panel": panel_schema,
            "scene": scene_schema,
            "artwork": artwork_schema,
            "puppet": puppet_schema,
            "core": core_schema,
            "page_core": page_core_schema,
            "book_core": book_core_schema,
            "findings": findings_schema,
        }[which]()
    )
    document = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    if args.output is None:
        _print_document(document)
    else:
        _write_document(args.output, document)
        print(f"wrote {args.output}")
    return 0


def _write_document(output: Path, document: str) -> None:
    """Write a document where `-o` said, creating its folder."""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(document.encode())


def run_convert(args: argparse.Namespace) -> int:
    """Write a document in JSON or in Scenet YAML: the canonical form, in the order written.

    Only read, never validated: converting is a change of syntax, and a document that
    does not compile converts to one that does not compile, at the same place.
    """
    if _refuse_directory(args.output):
        return 2
    source: Path = args.file
    if source.suffix.lower() == ".script":
        print(
            f"scenet: {source}: a comic script has no JSON form; it is lowered to panels "
            "when it is built",
            file=sys.stderr,
        )
        return 2
    try:
        text = read_document(source)
    except ScenetError as exc:
        print(f"scenet: {exc}", file=sys.stderr)
        return 2
    try:
        written = load(text, as_json=is_json_file(source))
    except yaml.YAMLError as exc:
        print(
            f"scenet: {source}: invalid {carrier(text, as_json=is_json_file(source))}: "
            f"{describe(exc)}",
            file=sys.stderr,
        )
        return 1
    if not isinstance(written, dict):
        print(f"scenet: {source}: expected a mapping at the top level", file=sys.stderr)
        return 1
    if args.lists:
        written = as_lists(written)
    document = dump_json(written) if args.to == "json" else dump_yaml(written)
    if args.output is None:
        _print_document(document)
    else:
        _write_document(args.output, document)
        print(f"wrote {args.output}")
    return 0


def _print_document(document: str) -> None:
    """Write a document to stdout as UTF-8 with LF line endings, whatever the platform.

    A text-mode stdout translates each line ending to the platform's and encodes with
    the console's code page, so on Windows `scenet schema > schema.json` came out with
    CRLF, unlike the same command on Linux, and a SARIF report naming a character outside
    cp1252 could not be printed at all. A document redirected to a file is held to the same
    rule as one written with `-o`: the same bytes everywhere.
    """
    sys.stdout.flush()
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        # Replaced by something with no bytes underneath, such as a `StringIO`; there is
        # no translation to avoid.
        sys.stdout.write(document)
        return
    buffer.write(document.encode("utf-8"))
    buffer.flush()


def run_mcp(args: argparse.Namespace) -> int:
    """Run the `mcp` subcommand: serve the tools until the client disconnects.

    Args:
        args: Parsed arguments from :func:`build_parser <scenet.cli.build_parser>`.

    Returns:
        A process exit status -- `0` once the client has gone, `2` when the optional `mcp`
        dependency is not installed.

    Nothing is printed to stdout, before or after: on the stdio transport stdout is the
    protocol stream. The server module is imported here rather than at the top of the
    file, so every other command works without the extra installed.
    """
    try:
        server = importlib.import_module("scenet.mcp")
    except ImportError as exc:
        # Only a missing `mcp` package means a missing extra. Anything else is a real
        # fault inside Scenet, and dressing it up as an installation hint would hide it.
        if not (exc.name or "").partition(".")[0] == "mcp":
            raise
        print(
            "scenet: the MCP server needs the optional 'mcp' dependency: pip install 'scenet[mcp]'",
            file=sys.stderr,
        )
        return 2

    folders = {option: getattr(args, option[2:]) for option in ("--root", "--output")}
    named = [option for option, folder in folders.items() if folder is not None]
    if named and args.transport == "streamable-http":
        print(
            f"scenet: {' and '.join(named)} would let any client of an HTTP server read or "
            "write a folder of the server's; they are for a server on stdio, which only its "
            "client talks to",
            file=sys.stderr,
        )
        return 2
    options: dict[str, Any] = {}
    for option in named:
        folder: Path = folders[option]
        if not folder.is_dir():
            print(f"scenet: {option} {folder} is not a folder", file=sys.stderr)
            return 2
        options[option[2:]] = folder.resolve()
    timeout = server.DEFAULT_TIMEOUT if args.timeout is None else args.timeout
    if args.transport == "stdio":
        server.serve("stdio", timeout=timeout, **options)
        return 0
    if not args.allow_remote and not _loopback(args.host):
        print(
            f"scenet: --host {args.host} listens beyond this machine, and the server has no "
            "authentication; put one in front of it, then pass --allow-remote",
            file=sys.stderr,
        )
        return 2
    server.serve(
        "streamable-http",
        host=args.host,
        port=args.port,
        timeout=timeout,
        origins=tuple(args.allow_origin),
    )
    return 0


def _loopback(host: str) -> bool:
    """Whether an address is this machine's alone: `localhost`, `127.0.0.0/8` or `::1`."""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the `scenet` command.

    Args:
        argv: Arguments to parse. Defaults to `sys.argv[1:]`, which is what happens
            when the installed console script runs; pass a list explicitly from tests.

    Returns:
        A process exit status. `0` on success, `1` for a document that will not
        compile or a file the system will not read or write, `2` for a usage error or a
        missing file, `70` for a fault in Scenet itself, `130` when stopped by Ctrl-C.

    No traceback reaches the terminal unless asked for: a document's fault and a file's
    are one line each, and anything else is one line saying it is a bug and where to
    report it, with the traceback under `--traceback` or `SCENET_DEBUG=1`.

    Example:
        >>> from scenet.cli import main
        >>> main(["--definitely-not-a-flag"])
        Traceback (most recent call last):
          ...
        SystemExit: 2
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return _dispatch(parser, args)
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    except BrokenPipeError:
        # The reader of stdout left, as `head` does once it has its lines: there is
        # nobody to tell. stdout is pointed at the null device so that the interpreter's
        # own flush at exit does not fail all over again.
        _silence_stdout()
        return 1
    except Exception as exc:
        if _debugging(args):
            traceback.print_exception(exc)
        print(f"scenet: {describe_failure(exc)}", file=sys.stderr)
        if not isinstance(exc, OSError):
            print(
                f"scenet: run it again with --traceback, or with {DEBUG_VARIABLE}=1, to see "
                "where it happened",
                file=sys.stderr,
            )
            return EXIT_INTERNAL
        return 1


def describe_failure(exc: Exception) -> str:
    """One line saying what went wrong, for an exception no command handled.

    An `OSError` is the system refusing a file, and says which file and why. Anything else
    is a bug in Scenet, and says so, with where to report it.

    Args:
        exc: The exception.

    Returns:
        The line, without the program's name that every message starts with.

    Example:
        >>> from scenet.cli import describe_failure
        >>> describe_failure(PermissionError(13, "Permission denied", "out/a.svg"))
        'out/a.svg: Permission denied'
    """
    if isinstance(exc, OSError):
        reason = exc.strerror or str(exc) or type(exc).__name__
        if exc.filename is None:
            return reason
        if exc.filename2 is None:
            return f"{exc.filename}: {reason}"
        return f"{exc.filename} -> {exc.filename2}: {reason}"
    said = " ".join(str(exc).split())
    what = f"{type(exc).__name__}: {said}" if said else type(exc).__name__
    return f"internal error ({what}) -- this is a bug; please report it at {ISSUES}"


def _debugging(args: argparse.Namespace) -> bool:
    """Whether a traceback was asked for, by flag or by the environment."""
    return bool(args.traceback) or os.environ.get(DEBUG_VARIABLE, "") not in ("", "0")


def _silence_stdout() -> None:
    """Point stdout at the null device, where a closed pipe can no longer fail a write."""
    try:
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, sys.stdout.fileno())
    except (OSError, ValueError):
        # No descriptor underneath, as under a test's capture: nothing will flush to it.
        return


def _dispatch(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    """Run the command the arguments name."""
    if args.command == "build":
        return run_build(args)
    if args.command == "check":
        return run_check(args)
    if args.command == "schema":
        return run_schema(args)
    if args.command == "convert":
        return run_convert(args)
    if args.command == "mcp":
        return run_mcp(args)
    # No subcommand. Help goes to stderr and the status is 2, matching the convention
    # argparse itself uses for a usage error -- a bare `scenet` did not do anything,
    # and a script that runs it should not read that as success.
    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
