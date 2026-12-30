"""An MCP server, so a model can check and render the panels it writes.

The spec pack tells a model what the language is; this lets it find out what it got
wrong. A model writes a document, calls `validate`, reads findings that each name a
rule, a line and a fix, corrects its own output and calls `render` -- with no human
copying error text between a terminal and a chat window. It is the only part of the
agent-facing surface that closes that loop.

Install it with the extra, and start it with the `scenet mcp` command:

.. code-block:: bash

    pip install 'scenet[mcp]'
    scenet mcp                             # stdio, for a local client
    scenet mcp --transport streamable-http # for a remote one

.. rubric:: The official SDK, and only as an extra

Built on the official `mcp <https://github.com/modelcontextprotocol/python-sdk>`__
package, which already speaks protocol revision 2026-07-28 -- the stateless core, the
extensions framework, cacheable list results -- and adds nothing FastMCP would have to
supply. Over HTTP the server keeps no session either: a request needs no session id, as
the revision that removed protocol-level sessions says. It is an extra rather than a
dependency because it brings an HTTP stack the compiler has no use for: the browser
playground installs the base wheel into Pyodide, and someone who only wants `scenet build`
should not have to put Starlette through their own licence review.

Transports are stdio and Streamable HTTP. Not SSE: the protocol has deprecated it, and
Streamable HTTP replaced it.

.. rubric:: Five tools, and a sixth with `--output`, shaped after compilers already served this way

`typst-mcp <https://github.com/johannesbrandenburger/typst-mcp>`__ serves its
documentation one chapter at a time, checks a snippet, and renders one;
`d2-mcp <https://github.com/h0rv/d2-mcp>`__ has a cheat sheet, `compile` to validate and
`render` to draw. The same shapes, rather than new ones:

- `get_spec` -- the spec pack, one part at a time, so a model need not read all of it
- `list_puppets` -- the characters it may cast, with their poses and expressions --
  the shipped ones, and any puppet file sent with a document
- `validate` -- every finding at once, shaped rather than dumped as raw SARIF
- `compile` -- the Panel Core: where the compiler put everything, and why
- `render` -- the SVG, byte-identical to what `scenet build --embed-images` writes

Each takes the document as **text**, not a path. A remote client shares no file
system with the server, and one calling convention for both transports is one less
thing to get wrong. Each of the five is read-only and closed-world, and says so in its
annotations: nothing here writes a file or reaches the network. The sixth, `build`, is the
one tool that is not read-only, and is listed only when the server has a folder to write.

A document that names a file -- a picture behind the cast, a lettering face, a puppet of
its own -- is sent with it: `files` maps the path the document writes to the file's
bytes, in base64. They stand in for the document's folder and are read in memory; unless
told otherwise, the server never reads a folder of its own, and never writes one.

.. rubric:: Sized for a model, and every failure as findings

A model pays for every character a tool returns. A structured result's text is its JSON,
compact and once; `render` returns the pages of a document with pages unless asked for its
panels, `compile` a summary unless asked for the whole Core, and `get_spec` the contents of a long
part, to be read by heading or by search; and a result over :data:`MAX_RESULT_CHARACTERS
<scenet.mcp.MAX_RESULT_CHARACTERS>` is a finding that says how to narrow the call. Every call
that fails -- a document that does not compile, an argument the tool does not take -- returns
the findings `validate` returns, as data.

.. rubric:: Two folders, for a model that cannot write base64

A chat model cannot write a 2 MB picture as base64, nor repeat a page of SVG to hand it
over. A server started on stdio may be given two folders, once, on its command line:
`--root DIR`, from which a document's files are read, under the containment of every other
entry point, through a `folder` argument the tools then take; and `--output DIR`, which lists a
sixth tool, `build`, that writes what `scenet build` writes and returns each file's path and
size, never its contents. `build` never replaces a file with other contents. Neither is
accepted over HTTP, and the server's instructions and tool schemas say which is active.

.. rubric:: Bounded, and local unless told otherwise

Over HTTP the server listens on this machine alone unless `scenet mcp --allow-remote` says
otherwise. A `Host` it does not serve is refused with 421, and an `Origin` other than its own
-- `http://localhost` at its own port -- with 403, so no web page can reach it by DNS
rebinding; `--allow-origin` adds one, for a client that runs in a browser. A request body
over :data:`MAX_REQUEST_BYTES <scenet.mcp.MAX_REQUEST_BYTES>` is refused with 413 before it
is read. It authenticates nobody and encrypts nothing: that is for whatever is put in front
of it.

On either transport, `scenet mcp` runs each tool call in a worker process of its own, and
stops it -- the process is killed, so its work stops too -- once it has run for
:data:`DEFAULT_TIMEOUT <scenet.mcp.DEFAULT_TIMEOUT>` seconds or `--timeout`, or once the
client cancels it; the call is answered with an error, and the server goes on serving. A
thread could not be stopped: the work of a call its client had given up on would go on
taking the server's processor. :func:`build_server <scenet.mcp.build_server>` runs calls in
process unless given a `timeout`.

.. rubric:: Keeping stdout clean

On stdio, stdout *is* the protocol stream, and one stray line corrupts it. That is why
nothing here goes through `cli.run_build`, which prints `wrote` and `note:` lines --
the easiest way there is to ship a broken stdio server. Notes travel in the tool
result instead. The SDK also points file descriptor 1 at stderr while it serves, which
catches a stray `print` from a dependency; the test suite drives a real stdio session
against the installed command to make sure neither ever matters.
"""

import base64
import binascii
import collections
import contextlib
import difflib
import errno
import functools
import hashlib
import inspect
import json
import logging
import multiprocessing
import os
import posixpath
import re
import secrets
import stat
import threading
import unicodedata
from collections.abc import Awaitable, Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn

# isort: off
# `mcp` before `anyio`, which comes with it: without the extra, the first import to fail is the
# one `scenet mcp` reads to say how to install it (#348).
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import (
    CallToolResult,
    EmbeddedResource,
    InputRequiredResult,
    ResourceLink,
    TextContent,
    TextResourceContents,
    ToolAnnotations,
)
import anyio
from anyio import to_thread

# isort: on
from pydantic import AfterValidator, BaseModel, Field, ValidationError, WithJsonSchema
from pydantic_core import PydanticCustomError

from scenet import __version__
from scenet.assets.contract import PuppetSpec, default_library, is_puppet_file, load_puppet_file
from scenet.build_files import build_outputs
from scenet.cli import describe_failure
from scenet.core import PageCore, PanelCore
from scenet.diagnostics import (
    RULE_NAMESPACE,
    Diagnostic,
    diagnose,
    help_uri,
    reference_uri,
    rule_named,
)
from scenet.emit.export import EXPORTS
from scenet.emit.page import render_page
from scenet.emit.pdf import print_notes, printed_panels, render_pdf
from scenet.emit.svg import render
from scenet.errors import ScenetError
from scenet.findings import allowed_shown, suggestion_shown
from scenet.frontends.positions import DOCUMENT_START
from scenet.frontends.registry import SYNTAXES, frontend_named
from scenet.ir import IDENTIFIERS
from scenet.limits import LIMIT_RULE, LIMITS, Limits, exceeded
from scenet.paths import OUTSIDE_HINT, Folder, check_relative, contained, within
from scenet.pipeline import Book, compile_text
from scenet.safe_yaml import echo, echo_few, echo_quoted
from scenet.spec_pack import SPEC_PARTS, part

__all__ = [
    "CONTENTS_OPENING",
    "DEFAULT_TIMEOUT",
    "MAX_REQUEST_BYTES",
    "MAX_RESULT_CHARACTERS",
    "SEARCH_MATCHES",
    "SECTION_CHARACTERS",
    "Box",
    "BuildReport",
    "CompileReport",
    "CompiledPage",
    "CompiledPanel",
    "Finding",
    "Frame",
    "PlacedActor",
    "PlacedLettering",
    "Puppet",
    "PuppetCatalogue",
    "RefusedError",
    "RenderReport",
    "RenderedExport",
    "RenderedPage",
    "RenderedPanel",
    "Server",
    "ValidationReport",
    "WrittenFile",
    "build",
    "build_server",
    "compile_panel",
    "fix_for",
    "get_spec",
    "list_puppets",
    "render_panel",
    "serve",
    "validate",
]

#: The documentation site, which the server names as its website.
WEBSITE = "https://creatoan.github.io/scenet/"

#: The most seconds one tool call may take, unless `scenet mcp --timeout` says otherwise:
#: well past what any document a person writes takes, and short of a client giving up.
DEFAULT_TIMEOUT = 60.0

#: How many tool calls run at once; a further one waits for a free worker.
WORKERS = 4

#: The largest HTTP request body accepted: a document and the files it names, in base64,
#: which makes a 12 MiB picture about 16 MiB. A bigger one is refused with 413, unread.
MAX_REQUEST_BYTES = 16 * 2**20

#: The most characters one tool result may hold, its text and every resource in it: about
#: 65,000 tokens. Every page of the gallery fits; a result past it is a `result-too-large`
#: finding that says how to narrow the call, never the result itself.
MAX_RESULT_CHARACTERS = 262_144

#: The most lines `get_spec` returns for one search; it says so when there were more.
SEARCH_MATCHES = 50

#: The most headings `get_spec` offers for a word none is named for.
MENTIONING_HEADINGS = 10

#: The most characters of the spec pack `get_spec` answers with at once: a longer section or
#: heading is answered with its contents, each entry to be read by `heading`. Past about this
#: much, Claude Code writes a tool's text to a file instead of showing it to the model. The
#: number is not part of the tool's promise; a text with no heading to divide it comes whole.
SECTION_CHARACTERS = 50_000

#: How an answer of `get_spec` begins when it is the contents of a part or heading and not its
#: text, and no other answer does: what a program tells them apart by. A field would not do:
#: Claude Code shows a model a result's structured content in place of its text.
CONTENTS_OPENING = "**Contents only, not the text of "

#: What a client is told when it connects. Many hosts hand this straight to the model,
#: so it says what to do first rather than what the server is.
INSTRUCTIONS = """\
Scenet compiles a semantic description of a comic panel -- who is in it, how they \
relate, what they say -- into SVG, deterministically. There is no image model, and you \
never write coordinates: the compiler decides every one.

Before writing a document, call get_spec with no arguments: it returns the agent core, \
enough to write a first valid panel; call it with a section, a heading or a search for the \
language, the comic-script format or worked examples; a long one answers with its \
contents, to read by heading. list_puppets names the \
characters you can cast.

Then validate the document, fix every finding -- each names its rule, line and fix -- \
and validate again until it is clean. Before rendering, validate with deep: true, which \
also compiles the document and reports the compiler's notes: clean then is clean in \
render. compile shows where everything was placed; render returns the SVG -- the pages \
of a document with pages, unless you ask for panels. A call that fails returns findings \
too, in the same shape. Pass the document's text, not a path; if it names a picture, \
a font or a puppet file of its own (reference: puppets/pip.puppet.yaml), pass that \
file's bytes in files, by the path the document writes, and list_puppets with the same \
files says what poses and expressions the puppet has. A cast of figure: members is \
drawn by its picture, whose artwork contract sits beside it, named after it \
(art/p01.png, art/p01.art.yaml): pass that file too."""

#: Added to the instructions when the server was started with `--root`.
ROOT_INSTRUCTIONS = """\
This server was started with a folder of files. A document may name a picture, a font or a \
puppet under it by its path, as a document saved in `folder` would: pass `folder`, not the \
bytes. Nothing outside the folder can be read, and nothing lists it: ask the user what the \
file is called."""

#: Added to the instructions when the server was started with `--output`.
OUTPUT_INSTRUCTIONS = """\
build writes the document's SVG files, and its print PDF when asked, into the output folder, \
and returns each file's path and size, never its contents: tell the user where they are \
rather than repeating them. It never replaces a file with other contents; choose a new name \
for a new version."""
#: Every tool here is a pure function of its arguments.
READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

#: `build` adds files and never replaces one with other contents, and a second call with
#: the same arguments changes nothing: so it is not destructive, and is idempotent.
WRITES = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

#: The parts of the spec pack, as the tool schema offers them. Spelled out because a
#: `Literal` must be; `tests/test_mcp.py` checks it against `SPEC_PARTS`.
Section = Literal[
    "core",
    "language",
    "shot-types",
    "comic-script",
    "characters",
    "diagnostics",
    "schema",
    "gallery",
]


def _known_syntax(name: str) -> str:
    """A syntax the registry names, or the error pydantic gives a value out of a set.

    Checked against :data:`SYNTAXES <scenet.frontends.registry.SYNTAXES>` when called, so a
    syntax there is one the server reads: YAML, for a single panel and a `panels:`
    sequence alike, which the document itself distinguishes; JSON, the same documents'
    second carrier; and a comic script.
    """
    if name not in SYNTAXES:
        raise PydanticCustomError(
            "literal_error",
            "Input should be {expected}",
            {"expected": _one_of([repr(known) for known in SYNTAXES])},
        )
    return name


def _one_of(values: list[str]) -> str:
    """`'a', 'b' or 'c'`, as pydantic lists the values of a set."""
    return values[0] if len(values) == 1 else f"{', '.join(values[:-1])} or {values[-1]}"


#: A syntax's name, which the registry decides.
Syntax = Annotated[
    str, AfterValidator(_known_syntax), WithJsonSchema({"enum": list(SYNTAXES), "type": "string"})
]

# Parameter descriptions live in the annotations rather than in an `Args:` section,
# because the annotation is what reaches the tool's input schema -- which is the only
# documentation a model calling the tool ever sees.
SourceArg = Annotated[
    str,
    Field(
        description=(
            "The whole document as text: a panel or scene in YAML or JSON, or a comic script"
        )
    ),
]
FILES_DESCRIPTION = (
    "The files the document names -- a picture behind the cast, a font, a puppet "
    "file a cast member's `reference` names -- by the path it writes, such as "
    "`art/p01.png` or `puppets/pip.puppet.yaml`, each as base64, and the artwork "
    "contract beside a picture whose figures the cast names, such as "
    "`art/p01.art.yaml`. They stand in for the document's folder, which a server "
    "never reads; left out, a document that names a file is refused"
)
#: The same, on a server started with `--root`: the files are one way to send them.
FILES_DESCRIPTION_ROOT = (
    "The files the document names, by the path it writes, each as base64 -- for a file "
    "that is not in the server's folder. Sent, they are the whole of the document's folder "
    "and the server's folder is not read, so `folder` cannot be given with them; left out, "
    "the document's files are read from `folder` under the server's root"
)
FilesArg = Annotated[dict[str, str] | None, Field(description=FILES_DESCRIPTION)]
FolderArg = Annotated[
    str,
    Field(
        description=(
            "The folder under the server's root the document is read from, as if it were saved "
            "there: `art/p01.png` with folder `chapter-1` is `chapter-1/art/p01.png` under the "
            "root. Relative, with / between folders"
        )
    ),
]
PathsArg = Annotated[
    list[str] | None,
    Field(
        description=(
            "Puppet files under the server's folder to list as well, by the path a cast "
            "member's `reference` writes, such as `puppets/pip.puppet.yaml`"
        )
    ),
]
SyntaxArg = Annotated[
    Syntax,
    Field(
        description=(
            "`yaml` for a *.panel.yaml or *.scene.yaml document, `json` for the same in "
            "JSON, `script` for a *.script comic script"
        )
    ),
]


class Finding(BaseModel):
    """One thing wrong with a document: which rule, where, and what to do about it."""

    rule: str = Field(description="Stable rule id, such as `scenet/unknown-actor`")
    level: Literal["error", "note"] = Field(
        description="`error` stops the document compiling; a `note` reports a house limit, "
        "such as a balloon over the words a publisher asks for, and the document still compiles"
    )
    message: str = Field(description="What is wrong, naming the offending construct")
    fix: str = Field(description="What to do about it")
    help_uri: str = Field(
        description="Where the rule is explained, with a document that gives it and its fix"
    )
    where: str = Field(description="Path to the offending value, such as `script.0.say.by`")
    panel: str | None = Field(
        default=None,
        description=(
            "The panel it is in, by the name compile and render give it; null when it is "
            "about the whole document, or about the call"
        ),
    )
    argument: str | None = Field(
        default=None,
        description=(
            "The tool's argument at fault, when the fault is in the call and not the document"
        ),
    )
    allowed: list[str] | None = Field(
        default=None, description="Every value that would have been taken, when there is a set"
    )
    suggestion: str | None = Field(
        default=None, description="The allowed value nearest to what was sent, if one is near"
    )
    line: int = Field(description="1-based line the finding starts on")
    column: int = Field(description="1-based column the finding starts at")
    end_line: int = Field(description="1-based line the finding ends on")
    end_column: int = Field(description="1-based column the finding ends before")


class ValidationReport(BaseModel):
    """Everything wrong with a document, all at once."""

    valid: bool = Field(description="True when no finding is an error; notes may remain")
    findings: list[Finding] = Field(
        description="In source order; fix every error, and weigh each note"
    )


class Box(BaseModel):
    """A rectangle in the panel's or the page's units, from its top left corner."""

    x: float = Field(description="Its left edge, from the left of the panel or page")
    y: float = Field(description="Its top edge, from the top: y grows downwards")
    width: float = Field(description="Its width")
    height: float = Field(description="Its height")


class PlacedActor(BaseModel):
    """Where the compiler put one cast member."""

    id: str = Field(description="The cast member's id")
    reference: str = Field(description="The puppet it is drawn as")
    pose: str = Field(description="The pose it was drawn in")
    box: Box = Field(description="Around its whole figure, as drawn")


class PlacedLettering(BaseModel):
    """Where the compiler put one balloon or caption."""

    id: str = Field(description="As the Panel Core names it: `b0`, `c0`, ...")
    kind: str = Field(description="`speech`, `thought`, `whisper`, ...; a caption's kind")
    speaker: str | None = Field(description="Who says it; null for a caption that nobody says")
    order: int = Field(description="Its place in reading order, from 0")
    box: Box = Field(description="Where its box sits")


class CompiledPanel(BaseModel):
    """One compiled panel: a summary of where everything went, and its Core when asked for."""

    name: str = Field(description="`panel` for a single panel, else its name or number")
    width: float = Field(description="In the Core's units, tenths of a millimetre")
    height: float = Field(description="In the Core's units, tenths of a millimetre")
    description: str | None = Field(description="What the panel shows, as a sentence")
    actors: list[PlacedActor] = Field(description="Every cast member the compiler posed")
    lettering: list[PlacedLettering] = Field(
        description="Every balloon and caption, in reading order"
    )
    notes: list[Finding] = Field(
        description="Decisions the compiler made that the source did not literally ask for"
    )
    core: dict[str, Any] | None = Field(
        description=(
            "The Panel Core: every resolved coordinate, as `scenet build --core` writes it. "
            "Only with `detail: full`"
        )
    )


class Frame(Box):
    """Where one panel sits on its page."""

    panel: str = Field(description="The panel's name")


class CompiledPage(BaseModel):
    """One page: where each panel's frame is."""

    number: int = Field(description="The page's number, from 1")
    width: float = Field(description="In the Core's units, tenths of a millimetre")
    height: float = Field(description="In the Core's units, tenths of a millimetre")
    frames: list[Frame] = Field(description="One per panel, in reading order")
    core: dict[str, Any] | None = Field(
        description=(
            "The Page Core: the page's size, the type height its panels share, and one frame "
            "per panel in reading order, as `scenet build --core` writes it. Only with "
            "`detail: full`"
        )
    )


class CompileReport(BaseModel):
    """The panels and pages asked for, compiled."""

    panels: list[CompiledPanel] = Field(description="In reading order")
    pages: list[CompiledPage] = Field(
        default_factory=list, description="In order; empty when the document has no `pages:`"
    )
    notes: list[Finding] = Field(
        default_factory=list, description="Notes about the whole document rather than one panel"
    )


class RenderedPanel(BaseModel):
    """One panel's SVG, which follows as an embedded resource."""

    name: str = Field(description="`panel` for a single panel, else its name or number")
    uri: str = Field(description="The resource's URI: `scenet://panels/<name>.svg`")
    size: int = Field(description="The SVG's size, in bytes of UTF-8")
    description: str = Field(
        description=(
            "What a screen reader reads of it: what it shows, then every word said in it, in "
            "reading order. Empty when there is nothing to read"
        )
    )


class RenderedPage(BaseModel):
    """One page's SVG, which follows as an embedded resource."""

    number: int = Field(description="The page's number, from 1")
    uri: str = Field(description="The resource's URI: `scenet://pages/<n>.svg`")
    size: int = Field(description="The SVG's size, in bytes of UTF-8")
    panels: list[str] = Field(description="The panels on it, in reading order")


class RenderedExport(BaseModel):
    """One of a panel's exports for image models, which follows as an embedded resource."""

    panel: str = Field(description="The panel it is of")
    uri: str = Field(description="The resource's URI: `scenet://panels/<name>.pose.json`, ...")
    mime_type: str = Field(description="`application/json` or `image/svg+xml`")
    size: int = Field(description="In bytes of UTF-8")


class RenderReport(BaseModel):
    """What `render` returned: each resource, in the order the resources follow."""

    panels: list[RenderedPanel] = Field(description="The panels asked for, in reading order")
    pages: list[RenderedPage] = Field(description="The pages asked for, in order")
    exports: list[RenderedExport] = Field(
        description="Each panel's exports for image models, with `conditioning`"
    )
    notes: list[Finding] = Field(
        description=(
            "What the compiler decided that the source did not ask for, and every note "
            "validate reports, each naming its panel: the same as `validate` with `deep`"
        )
    )


class Puppet(BaseModel):
    """A character a cast member's `reference` can name."""

    name: str = Field(
        description="What `reference` writes: a shipped puppet's name, or a puppet file's path"
    )
    heads_tall: float = Field(description="Height in head-heights; taller reads as older")
    poses: list[str] = Field(description="Every value `pose` may take for this puppet")
    expressions: list[str] = Field(description="Every value `expression` may take")


class PuppetCatalogue(BaseModel):
    """The puppet library."""

    puppets: list[Puppet] = Field(description="Every puppet the library holds, by name")


class WrittenFile(BaseModel):
    """One file `build` wrote into the output folder, or found there already as it would be."""

    path: str = Field(description="In the output folder, named as `scenet build` names it")
    uri: str = Field(description="The file's `file://` URI, which a host can open")
    mime_type: str = Field(
        description="`image/svg+xml`, `application/pdf`, `application/json`, ..."
    )
    size: int = Field(description="In bytes")
    sha256: str = Field(description="Of the file's bytes, in lower-case hexadecimal")


class BuildReport(BaseModel):
    """What `build` wrote: each file, never its contents, and what the compiler noticed."""

    files: list[WrittenFile] = Field(description="In the order written")
    notes: list[Finding] = Field(
        description=(
            "What the compiler decided that the source did not ask for, as notes: each "
            "names its panel in `where`, and is no reason to build again"
        )
    )


def get_spec(
    section: Annotated[
        Section | None,
        Field(description="Which part to read. Omit it for the essentials and a list of parts"),
    ] = None,
    heading: Annotated[
        str | None,
        Field(
            description=(
                "Read only this heading of the section, down to the next heading of its level "
                "or above, such as `camera` in `language`. Case and backticks do not matter; "
                "without a section, every part is looked in"
            )
        ),
    ] = None,
    search: Annotated[
        str | None,
        Field(
            description=(
                "Return only the lines that hold this text, ignoring case, each under its part "
                f"and heading: at most {SEARCH_MATCHES}. With a section, only that part"
            )
        ),
    ] = None,
) -> str:
    """Read the Scenet language specification, one part, one heading or one search at a time.

    To write a panel, call it with no argument first: the agent core, under 6,000 tokens --
    the check-and-fix loop, the finding format, every enumeration and key, one panel, one
    scene and one script, the puppets, what cannot be drawn, and what every other part
    holds. It is enough to write a first valid document.

    With a section: that part -- `language` for every construct, `comic-script` for the
    script format, `gallery` for worked examples that are known to compile. A long section
    or heading, as `language` and `gallery` are, is answered with its contents instead of its
    text: the first line says so, always in the same words, and shows the call that reads one
    heading. Read the headings you need, or `search`.

    Returns:
        Markdown, exactly as it appears in the spec pack; the contents of a long section or
        heading; or the lines a search found.
    """
    if heading is not None and search is not None:
        raise RefusedError(
            [
                _refusal(
                    "bad-argument",
                    "heading and search cannot both be given",
                    "Read one heading, or search; leave out the other.",
                    argument="search",
                )
            ]
        )
    if search is not None:
        return _search(search, section)
    if heading is not None:
        return _heading(heading, section)
    if section is None:
        core = part("core").rstrip("\n")
        return f"{core}\n\nCall get_spec with a section to read any of these.\n"
    text = part(section)
    if len(text) <= SECTION_CHARACTERS:
        return text
    return _contents(section, None) or text


@dataclass(frozen=True)
class _Heading:
    """One heading of a part of the spec pack, and where its text is."""

    level: int
    text: str
    #: The line it is on, and the line its text ends before.
    start: int
    end: int


@functools.cache
def _headings(name: str) -> tuple[_Heading, ...]:
    """Every Markdown heading of a part, outside its fenced code: a `#` comment is none."""
    lines = part(name).split("\n")
    found: list[tuple[int, str, int]] = []
    fence: str | None = None
    for number, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker is not None:
            if fence is None:
                fence = marker.group(1)[0] * len(marker.group(1))
            elif marker.group(1).startswith(fence):
                fence = None
            continue
        if fence is None:
            title = re.match(r"^(#{1,6}) +(.+?) *#* *$", line)
            if title is not None:
                found.append((len(title.group(1)), title.group(2), number))
    headings = []
    for index, (level, text, start) in enumerate(found):
        end = next((other for depth, _, other in found[index + 1 :] if depth <= level), len(lines))
        headings.append(_Heading(level, text, start, end))
    return tuple(headings)


def _plain(heading: str) -> str:
    """A heading as it is matched: without its marks, its spacing or its case."""
    return " ".join(heading.replace("`", "").replace("#", " ").split()).casefold()


@functools.cache
def _named_headings(name: str) -> tuple[tuple[str, _Heading], ...]:
    """Every heading of a part with the name `heading` takes for it, unique within the part.

    A heading's name is its text. A later heading that would match an earlier name is
    numbered, `Errors (2)`, past any number a heading of the part already carries.
    """
    headings = _headings(name)
    taken = {_plain(heading.text) for heading in headings}
    seen: dict[str, int] = {}
    named = []
    for heading in headings:
        key = _plain(heading.text)
        seen[key] = number = seen.get(key, 0) + 1
        asked = heading.text
        if number > 1:
            while _plain(asked := f"{heading.text} ({number})") in taken:
                number += 1
            taken.add(_plain(asked))
        named.append((asked, heading))
    return tuple(named)


def _contents(name: str, within: tuple[str, _Heading] | None) -> str | None:
    """What answers for a part, or a heading of it, too long to give: what is under it.

    The text before the first heading below it, then each of those headings with its size.
    Nothing of the text is left out: it is that opening and what the headings answer.
    None when there is no heading below to divide it at.
    """
    lines = part(name).split("\n")
    named = _named_headings(name)

    def size(first_line: int, end_line: int) -> int:
        return len("\n".join(lines[first_line:end_line]))

    # The headings are looked for from `inner` on, past the heading that is itself answered.
    if within is None:
        start, end, inner, what = 0, len(lines), 0, f"`{name}`"
        title = named[0][1] if named else None
        if title and title.end == end and not any(line.strip() for line in lines[: title.start]):
            inner = title.start + 1  # a part's title spans it all
    else:
        asked, own = within
        start, end, inner, what = own.start, own.end, own.start + 1, f"`{asked}` in `{name}`"
    below: list[tuple[str, _Heading]] = []
    for asked, heading in named:
        if inner <= heading.start < end:
            below.append((asked, heading))
            inner = heading.end
    if not below:
        return None
    opening = "\n".join(lines[start : below[0][1].start]).rstrip("\n")
    # Backticks do not count when a heading is matched, and would end the code span.
    first = json.dumps(below[0][0].replace("`", ""), ensure_ascii=False)
    listed = "\n".join(
        f"- {size(heading.start, heading.end):,} characters: {asked}" for asked, heading in below
    )
    call = f"get_spec(section={json.dumps(name)}, heading={first})"
    return (
        f"{CONTENTS_OPENING}{what}.** Read one heading in full: `{call}`\n\n"
        f"It is {size(start, end):,} characters, too long for one answer. A heading that is "
        "itself too long answers with its contents. Or find a word with "
        f'`get_spec(section={json.dumps(name)}, search="...")`.\n\n'
        f"---\n\n{opening}\n\nHeadings to ask for:\n\n{listed}\n"
    )


def _parts_to_look_in(section: str | None) -> list[str]:
    """The part asked for, or every part with the core last.

    The core names what the others define, so a heading both hold, such as `staging`, is the
    language part's.
    """
    if section is not None:
        return [section]
    return [*(name for name in SPEC_PARTS if name != "core"), "core"]


def _heading(wanted: str, section: str | None) -> str:
    """The text under one heading, from its line to the next heading of its level or above."""
    names = _parts_to_look_in(section)
    for name in names:
        for asked, heading in _named_headings(name):
            if _plain(asked) == _plain(wanted):
                lines = part(name).split("\n")[heading.start : heading.end]
                text = "\n".join(lines).rstrip("\n") + "\n"
                if len(text) <= SECTION_CHARACTERS:
                    return text
                return _contents(name, (asked, heading)) or text
    where = f"the `{section}` part" if section is not None else "any part"
    message = f"{where} has no heading {_shortened(wanted)}"
    named = [entry for name in names for entry in _named_headings(name)]
    forms = _forms(wanted)
    offered = sorted({asked for asked, _ in named if _has_word(asked, forms)})
    if offered:
        message += "; the headings in `allowed` hold that word"
    elif offered := _mentioning(forms, names):
        message += ", and none holds that word; those in `allowed` mention it, the most first"
    else:
        offered = sorted({asked for asked, heading in named if heading.level <= 3})
    raise RefusedError(
        [
            _refusal(
                "bad-argument",
                message,
                "Ask for one of the headings in `allowed`, or `search` for the word instead.",
                argument="heading",
                allowed=offered,
                suggestion=_nearest(wanted, offered, key=_plain),
            )
        ]
    )


def _forms(wanted: str) -> set[str]:
    """The word asked for, its singular and its plural, as a heading is matched."""
    word = _plain(wanted)
    forms = {word, word.removesuffix("s"), word.removesuffix("es")}
    if word.endswith("ies"):
        forms.add(f"{word.removesuffix('ies')}y")
    # A form of one or two letters is in nearly every heading.
    return {form for form in forms if len(form) > 2}


def _has_word(text: str, forms: set[str]) -> bool:
    plain = _plain(text)
    return any(form in plain for form in forms)


def _mentioning(forms: set[str], names: list[str]) -> list[str]:
    """The headings whose own text mentions a word no heading is named for, the most first."""
    mentions: collections.Counter[str] = collections.Counter()
    for name in names:
        named = _named_headings(name)
        for number, line in enumerate(part(name).split("\n")):
            if _has_word(line, forms):
                under = [asked for asked, heading in named if heading.start <= number]
                mentions.update(under[-1:])
    return [asked for asked, _ in mentions.most_common(MENTIONING_HEADINGS)]


def _search(wanted: str, section: str | None) -> str:
    """Every line of the pack that holds `wanted`, under its part and heading, the first few."""
    needle = wanted.casefold()
    if not needle.strip():
        raise RefusedError(
            [_refusal("bad-argument", "search is empty", "Search for a word.", argument="search")]
        )
    matches: list[tuple[str, str, str]] = []
    for name in _parts_to_look_in(section):
        headings = _named_headings(name)
        for number, line in enumerate(part(name).split("\n")):
            if needle not in line.casefold():
                continue
            under = [(asked, heading) for asked, heading in headings if heading.start <= number]
            title = f"{'#' * under[-1][1].level} {under[-1][0]}" if under else ""
            matches.append((name, title, line))
    if not matches:
        return f"No match for {_shortened(wanted)}.\n"
    shown = matches[:SEARCH_MATCHES]
    count = f"{len(matches)} line{'' if len(matches) == 1 else 's'}"
    lines = [f"{count} hold {_shortened(wanted)}."]
    if len(matches) > len(shown):
        lines[0] += (
            f" Only the first {SEARCH_MATCHES} are shown: search for something longer, or "
            "give a section."
        )
    lines.append("Read a heading in full with get_spec(section, heading).")
    last = None
    for name, title, line in shown:
        if (name, title) != last:
            lines.extend(["", f"`{name}` {title}".rstrip()])
            last = (name, title)
        lines.append(f"> {line}")
    return "\n".join(lines) + "\n"


def list_puppets(
    files: FilesArg = None, paths: PathsArg = None, folder: FolderArg = "."
) -> PuppetCatalogue:
    """List the characters a panel can cast, with every pose and expression each declares.

    A cast member's `reference` names one of these; its `pose` and `expression` must be
    names that puppet declares. Anything else fails validation. A puppet of your own is a
    `*.puppet.yaml` file a cast member names by its path, `reference:
    puppets/pip.puppet.yaml`: send it in `files`, as validate, compile and render take
    it, and it is listed after the shipped ones, by that path.

    Returns:
        Every shipped puppet, by name, then every puppet file sent, by path -- each with
        its poses and expressions sorted.
    """
    library = default_library()
    puppets = [_puppet(name, library.get(name)) for name in library.names()]
    reading = _reading(files, folder)
    sent = reading.sent
    for name in sorted(sent):
        if not is_puppet_file(name):
            continue
        try:
            puppets.append(_puppet(name, load_puppet_file(name, sent)))
        except ScenetError as exc:
            raise _not_a_puppet("files", name, exc, reading.mode) from None
    if paths and reading.mode == "files":
        raise RefusedError(
            [
                _refusal(
                    "bad-argument",
                    "paths and files cannot both be given: `files` stands in for the server's "
                    "folder, so a puppet in it is listed by being sent",
                    "Leave out one of them.",
                    argument="paths",
                )
            ]
        )
    for name in sorted(set(paths or ())):
        try:
            check_relative(name, what="puppet", rule="puppet-file")
            with _reading_from(reading):
                puppets.append(_puppet(name, load_puppet_file(name, reading.base)))
        except ScenetError as exc:
            raise _not_a_puppet("paths", name, exc, reading.mode) from None
    return PuppetCatalogue(puppets=puppets)


def _not_a_puppet(argument: str, name: str, exc: ScenetError, mode: "Mode") -> "RefusedError":
    """A file sent or named to `list_puppets` that is no puppet, as a `puppet-file` finding."""
    return RefusedError(
        [
            Finding(
                rule=f"{RULE_NAMESPACE}/puppet-file",
                level="error",
                message=f"{argument}: {echo_quoted(name)} is not a puppet: {_said(exc)}",
                fix=fix_for("puppet-file", mode),
                help_uri=help_uri("puppet-file"),
                where="",
                argument=argument,
                line=1,
                column=1,
                end_line=1,
                end_column=1,
            )
        ]
    )


def _said(exc: ScenetError) -> str:
    """What the compiler said, less how to widen a root: over MCP that is not the model's to do."""
    return str(exc).replace(OUTSIDE_HINT, "")


def _puppet(name: str, puppet: PuppetSpec) -> Puppet:
    """One puppet, as a model is told about it: what to write, and what it can do."""
    return Puppet(
        name=name,
        heads_tall=round(puppet.heads_tall, 1),
        poses=sorted(puppet.poses),
        expressions=sorted(puppet.expressions),
    )


def validate(
    source: SourceArg,
    syntax: SyntaxArg = "yaml",
    deep: Annotated[
        bool,
        Field(
            description=(
                "Also compile it, as render does: the solver's layout and balloon-placement "
                "failures the cheap check cannot see, and the compiler's notes -- a camera "
                "that stepped back, a tail that bent. Clean with deep is clean in render. Slower"
            )
        ),
    ] = False,
    files: FilesArg = None,
    folder: FolderArg = ".",
) -> ValidationReport:
    """Check a document and report everything wrong with it.

    Runs the checks `scenet check` runs: the language, every actor id resolving to a
    cast member, staging order that does not loop, and every puppet, pose and
    expression existing. These are the faults no JSON Schema can catch. Each finding
    names its rule, its line and column, and the fix. Fix them all and validate again.
    With `deep`, the document is compiled too, and the findings are exactly those render
    would report: its failures, or its notes.

    Returns:
        Whether the document is valid, and every finding in source order.
    """
    reading = _reading(files, folder)
    if deep:
        found = _outcome(source, syntax, reading).findings
    else:
        found = [
            _finding(item, reading.mode) for item in _diagnose(source, syntax, reading=reading)
        ]
    return ValidationReport(valid=not any(item.level == "error" for item in found), findings=found)


Detail = Literal["summary", "full"]

PanelsArg = Annotated[
    list[str] | None,
    Field(
        description=(
            "Only these panels, by name: `panel` for a single panel, else as the document "
            "names them, or by number in a comic script. Left out: every panel, unless the "
            "document has pages"
        )
    ),
]
PagesArg = Annotated[
    list[int] | None,
    Field(
        description=(
            "Only these pages, by number from 1. Left out: every page, unless `panels` is "
            "given. A document with pages returns its pages and no panel unless `panels` asks "
            "for some"
        )
    ),
]


def compile_panel(
    source: SourceArg,
    syntax: SyntaxArg = "yaml",
    files: FilesArg = None,
    folder: FolderArg = ".",
    *,
    detail: Annotated[
        Detail,
        Field(
            description=(
                "`summary`: each panel's size, every actor's and balloon's box, and the notes. "
                "`full`: the whole Panel Core and Page Core as well, every coordinate -- "
                "several times the size"
            )
        ),
    ] = "summary",
    panels: Annotated[
        list[str] | None,
        Field(
            description="Only these panels, by name. Left out: every panel, unless `pages` is given"
        ),
    ] = None,
    pages: Annotated[
        list[int] | None,
        Field(
            description="Only these pages, by number. Left out: every page, unless `panels` is"
            " given"
        ),
    ] = None,
) -> CompileReport:
    """Compile a document and return where the compiler put everything.

    By default a summary for each panel: its size, every actor's box and every balloon's
    and caption's box, in reading order. Its notes say what the compiler did that the
    source did not literally ask for -- a camera that retreated so the cast would fit, a
    tail that bent around a face. With `detail: full`, each panel's whole Panel Core too:
    every figure's joints, every balloon's tail. A document that does not compile is an
    error carrying the same findings `validate` reports.

    A document with `pages:` also gets each page's frames: where every panel sits. A panel
    on a page is compiled at its frame's size.

    Returns:
        Every panel asked for, in reading order, then the pages.

    Raises:
        RefusedError: The document does not compile, or a panel or page asked for is not there.
            It carries every finding.
    """
    outcome = _outcome(source, syntax, _reading(files, folder))
    book = _compiled(outcome)
    names = _chosen_panels(book, panels, default=[] if pages is not None else list(book.panels))
    numbers = _chosen_pages(book, pages, alone=panels is None)
    full = detail == "full"
    return CompileReport(
        panels=[
            _compiled_panel(name, book.panels[name].core, outcome.notes, full=full)
            for name in names
        ],
        pages=[_compiled_page(number, book.pages[number - 1], full=full) for number in numbers],
        notes=[note for note in outcome.notes if note.panel is None],
    )


def _compiled_panel(
    name: str, core: PanelCore, notes: list[Finding], *, full: bool
) -> CompiledPanel:
    """One panel as `compile` returns it: where everything went, and the Core if asked for."""
    return CompiledPanel(
        name=name,
        width=core.width,
        height=core.height,
        description=core.description,
        actors=[
            PlacedActor(
                id=actor.id, reference=actor.reference, pose=actor.pose, box=_around(actor.hull)
            )
            for actor in core.actors
        ],
        lettering=[
            PlacedLettering(
                id=item.id,
                kind=item.kind,
                speaker=item.speaker,
                order=item.order,
                box=Box(x=item.box.x, y=item.box.y, width=item.box.width, height=item.box.height),
            )
            for item in sorted([*core.balloons, *core.captions], key=lambda item: item.order)
        ],
        notes=[note for note in notes if note.panel == name],
        core=json.loads(core.to_json()) if full else None,
    )


def _around(points: Sequence[Sequence[float]]) -> Box:
    """The box around a figure's outline, rounded as the Core rounds a coordinate."""
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    if not xs:
        return Box(x=0, y=0, width=0, height=0)
    return Box(
        x=round(min(xs), 2),
        y=round(min(ys), 2),
        width=round(max(xs) - min(xs), 2),
        height=round(max(ys) - min(ys), 2),
    )


def _compiled_page(number: int, page: PageCore, *, full: bool) -> CompiledPage:
    """One page as `compile` returns it: its frames, and its Core if asked for."""
    return CompiledPage(
        number=number,
        width=page.width,
        height=page.height,
        frames=[
            Frame(
                panel=frame.panel,
                x=frame.x,
                y=frame.y,
                width=frame.width,
                height=frame.height,
            )
            for frame in page.frames
        ],
        core=json.loads(page.to_json()) if full else None,
    )


def render_panel(
    source: SourceArg,
    syntax: SyntaxArg = "yaml",
    live_text: Annotated[
        bool,
        Field(
            description=(
                "Emit selectable <text> rather than glyph outlines: about a third the size, "
                "but it depends on the viewer having a matching font"
            )
        ),
    ] = False,
    aria: Annotated[
        bool,
        Field(
            description=(
                "Make each panel an image a screen reader can read: named with what it shows, "
                "then everything said in it, in reading order. False writes none of it, for "
                "a pipeline that post-processes the SVG"
            )
        ),
    ] = True,
    files: FilesArg = None,
    *,
    folder: FolderArg = ".",
    mono: Annotated[
        bool,
        Field(
            description=(
                "Draw every value as its grey and ignore any palette's colour, as `scenet "
                "build --mono` does: a black-and-white edition, byte for byte what "
                "`palette: mono` draws"
            )
        ),
    ] = False,
    conditioning: Annotated[
        bool,
        Field(
            description=(
                "Also export the staging of each panel `panels` names, or of every panel when "
                "it is left out, for image models, as `scenet build --conditioning` does: an "
                "OpenPose pose, boxes with phrases, a depth map, a mask and the semantics, "
                "five more resources per panel after the pages"
            )
        ),
    ] = False,
    panels: PanelsArg = None,
    pages: PagesArg = None,
) -> Annotated[CallToolResult, RenderReport]:
    """Compile a document and return its panels or its pages as SVG.

    The SVG is exactly what `scenet build --embed-images` writes, one embedded
    `image/svg+xml` resource per panel, `scenet://panels/<name>.svg`. A picture the document
    is drawn over is written into it, since whoever reads the SVG has no folder to find a
    linked one in. A document that does not compile is an error carrying the same findings
    `validate` reports.

    A document with `pages:` returns one resource per page instead, `scenet://pages/<n>.svg`:
    each panel at its frame, exactly as `scenet build` writes the page. Ask for `panels` to
    have them too, or for some `pages` only. A result over the server's size cap is refused
    with a finding that says how to narrow it.

    With `conditioning`, each panel's exports for image models follow, five per panel:
    `scenet://panels/<name>.pose.json`, `.boxes.json`, `.depth.svg`, `.mask.svg` and
    `.semantics.json`, exactly as `scenet build --conditioning` writes them.

    Returns:
        What was rendered, as structured data -- each panel's URI, size and what a screen
        reader reads of it, each page's, each export's, and the notes. Then one SVG
        resource per panel, then one per page, then each export.

    Raises:
        RefusedError: The document does not compile, or a panel or page asked for is not there.
            It carries every finding.
    """
    outcome = _outcome(source, syntax, _reading(files, folder))
    book = _compiled(outcome)
    names = _chosen_panels(book, panels, default=_panels_by_default(book, pages))
    numbers = _chosen_pages(book, pages, alone=panels is None)
    exported = names if panels is not None else list(book.panels)
    report = RenderReport(panels=[], pages=[], exports=[], notes=outcome.notes)
    # SVG goes out as an embedded resource and never as an image block. Hosts pass image
    # blocks to the model, and model APIs that accept images do not accept SVG -- so an
    # image block would fail the whole turn rather than show a picture.
    resources: list[EmbeddedResource] = []
    for name in names:
        result = book.panels[name]
        svg = render(
            result.core,
            resources=book.resources,
            embed_images=True,
            live_text=live_text,
            mono=mono,
            aria=aria,
        )
        uri = f"scenet://panels/{name}.svg"
        resources.append(_resource(uri, "image/svg+xml", svg))
        report.panels.append(
            RenderedPanel(name=name, uri=uri, size=_size(svg), description=_read_aloud(result.core))
        )
    whole = book.core
    for number in numbers:
        page = whole.pages[number - 1]
        svg = render_page(
            whole,
            number - 1,
            live_text=live_text,
            mono=mono,
            resources=book.resources,
            embed_images=True,
            aria=aria,
        )
        uri = f"scenet://pages/{number}.svg"
        resources.append(_resource(uri, "image/svg+xml", svg))
        report.pages.append(
            RenderedPage(
                number=number,
                uri=uri,
                size=_size(svg),
                panels=[frame.panel for frame in page.frames],
            )
        )
    if conditioning:
        for name in exported:
            for suffix, export in EXPORTS:
                uri = f"scenet://panels/{name}{suffix}"
                kind = "application/json" if suffix.endswith(".json") else "image/svg+xml"
                text = export(book.panels[name].core)
                resources.append(_resource(uri, kind, text))
                report.exports.append(
                    RenderedExport(panel=name, uri=uri, mime_type=kind, size=_size(text))
                )
    return _structured(report, resources)


def _resource(uri: str, mime_type: str, text: str) -> EmbeddedResource:
    return EmbeddedResource(
        type="resource",
        resource=TextResourceContents(uri=uri, mime_type=mime_type, text=text),
    )


def _size(text: str) -> int:
    """A resource's size, in bytes of UTF-8: what it would take as a file."""
    return len(text.encode("utf-8"))


def _read_aloud(core: PanelCore) -> str:
    """What a screen reader reads of a panel: the words `render` writes into its `<title>`."""
    lettered = sorted([*core.balloons, *core.captions, *core.sfx], key=lambda item: item.order)
    said = [core.description] if core.description is not None else []
    said += [item.label for item in lettered if item.label]
    return " ".join(said)


def _panels_by_default(book: Book, pages: list[int] | None) -> list[str]:
    """The panels `render` returns when none is asked for: every one, unless there are pages.

    A document with pages returns them, and each holds its panels already; a panel on no
    page is returned all the same, since nothing else would show it.
    """
    if not book.pages:
        return list(book.panels)
    if pages is not None:
        return []
    framed = {frame.panel for page in book.pages for frame in page.frames}
    return [name for name in book.panels if name not in framed]


def _chosen_panels(book: Book, panels: list[str] | None, *, default: list[str]) -> list[str]:
    """The panels asked for, in reading order, or a finding naming each that is not there."""
    if panels is None:
        return default
    there = list(book.panels)
    missing = [name for name in panels if name not in book.panels]
    if missing:
        raise RefusedError(
            [
                _refusal(
                    "bad-argument",
                    f"the document has no panel {_shortened(name)}",
                    "Ask for panels by the names in `allowed`.",
                    argument="panels",
                    allowed=there,
                    suggestion=_nearest(name, there),
                )
                for name in missing
            ]
        )
    wanted = set(panels)
    return [name for name in there if name in wanted]


def _chosen_pages(book: Book, pages: list[int] | None, *, alone: bool) -> list[int]:
    """The pages asked for, in order, or a finding naming each that is not there.

    Left out, every page -- unless panels were asked for, which are then all there is.
    """
    there = list(range(1, len(book.pages) + 1))
    if pages is None:
        return there if alone else []
    missing = [number for number in pages if number not in there]
    if missing:
        count = f"{len(there)} page{'' if len(there) == 1 else 's'}" if there else "no pages"
        raise RefusedError(
            [
                _refusal(
                    "bad-argument",
                    f"the document has {count}, and no page {number}",
                    "Ask for pages by the numbers in `allowed`."
                    if there
                    else "Leave out `pages`, or ask for `panels`.",
                    argument="pages",
                    allowed=[str(page) for page in there],
                )
                for number in missing
            ]
        )
    wanted = set(pages)
    return [number for number in there if number in wanted]


def build(
    source: SourceArg,
    name: Annotated[
        str,
        Field(
            description=(
                "What the files are called: `<name>.svg`, `<name>.<panel>.svg`, "
                "`<name>.page-<n>.svg`, `<name>.pdf`. An identifier, and not a name Windows "
                "keeps for a device, such as `con` or `nul`"
            )
        ),
    ],
    syntax: SyntaxArg = "yaml",
    files: FilesArg = None,
    folder: FolderArg = ".",
    *,
    pdf: Annotated[
        bool,
        Field(description="Also write the print PDF, `<name>.pdf`, as `scenet build --pdf` does"),
    ] = False,
    strip: Annotated[
        bool, Field(description="Also write the panels side by side, `<name>.strip.svg`")
    ] = False,
    core: Annotated[
        bool, Field(description="Also write each panel's and page's Core, as `.core.json`")
    ] = False,
    conditioning: Annotated[
        bool, Field(description="Also write each panel's exports for image models")
    ] = False,
    live_text: Annotated[
        bool,
        Field(description="Emit selectable <text> rather than glyph outlines, as `render` does"),
    ] = False,
    mono: Annotated[
        bool, Field(description="Draw every value as its grey, a black-and-white edition")
    ] = False,
    aria: Annotated[
        bool, Field(description="Make each panel an image a screen reader can read")
    ] = True,
    embed_images: Annotated[
        bool,
        Field(
            description=(
                "Write a picture into each SVG, which then stands alone. Left out, the SVG "
                "links the picture by the path the document writes, and a copy of it is "
                "written beside the SVG"
            )
        ),
    ] = False,
) -> Annotated[CallToolResult, BuildReport]:
    """Compile a document and write its files into the server's output folder.

    Writes what `scenet build -o <output>/<name>.svg` writes: an SVG for each panel and
    page, and with the options the print PDF, the panels' Core and the exports for image
    models. It returns each file's path, size and checksum and a link to open it, never its
    contents: tell the user where the files are rather than repeating them.

    It never replaces a file whose contents differ: a name already used by another version
    is an `output-exists` finding, and nothing at all is written; choose another `name`.
    Building the same document under the same name again writes nothing and succeeds.

    Returns:
        A summary naming each file, a link to each, and the same as structured data.

    Raises:
        ~mcp.server.mcpserver.exceptions.ToolError: The document does not compile, the name is
            not one, or a file is already there with other contents.
    """
    return _commit(
        _prepare(
            source,
            name,
            syntax,
            files,
            folder,
            pdf=pdf,
            strip=strip,
            core=core,
            conditioning=conditioning,
            live_text=live_text,
            mono=mono,
            aria=aria,
            embed_images=embed_images,
        )
    )


@dataclass(frozen=True)
class _Prepared:
    """A build compiled and rendered, every file's bytes in hand, and nothing yet written.

    What a worker hands back to the server, which writes it: a worker can be stopped at any
    moment, and a build stopped half-way through writing would leave half its files.
    """

    files: list[tuple[Path, bytes]]
    notes: list[Finding]


def _prepare(
    source: str,
    name: str,
    syntax: Syntax = "yaml",
    files: dict[str, str] | None = None,
    folder: str = ".",
    *,
    pdf: bool = False,
    strip: bool = False,
    core: bool = False,
    conditioning: bool = False,
    live_text: bool = False,
    mono: bool = False,
    aria: bool = True,
    embed_images: bool = False,
) -> _Prepared:
    """Compile a document and render every file `build` writes, writing none of them."""
    output = _SERVED.output
    if output is None:
        raise _unwritable("build needs a server started with --output, and this one has none")
    _check_name(name)
    reading = _reading(files, folder)
    outcome = _outcome(source, syntax, reading)
    book = _compiled(outcome)
    base = output / f"{name}.svg"
    printed = printed_panels(
        book.pages, {panel: result.core for panel, result in book.panels.items()}
    )
    document = None
    if pdf:
        try:
            document = render_pdf(
                book.core,
                resources=book.resources,
                live_text=live_text,
                mono=mono,
            )
        except ValueError as exc:
            raise _bad("pdf", f"pdf: {exc}", "Build without `pdf`, or fix what it names.") from None
    planned = [
        (path, _bytes(content()))
        for path, content in build_outputs(
            book,
            base,
            single=len(book.panels) == 1 and "panel" in book.panels,
            pdf=document,
            embed_images=embed_images,
            live_text=live_text,
            mono=mono,
            aria=aria,
            core=core,
            conditioning=conditioning,
            strip=strip,
        )
    ]
    copy_notes: list[str] = []
    if not embed_images:
        copied, copy_notes = _copied_pictures(book, base)
        planned += copied
    notes = [
        *outcome.notes,
        *_print_notes(book, printed, pdf=pdf, live_text=live_text),
        *_copy_notes(copy_notes),
    ]
    return _Prepared(planned, notes)


#: Held while a build writes. One build writes at a time in a server, so two calls that name
#: the same files cannot interleave them, and a call that fails takes back only its own.
_WRITING = threading.Lock()


def _commit(prepared: _Prepared) -> CallToolResult:
    """Write a prepared build into the output folder, all of it or none, and say what it wrote.

    Run by the server itself, never by a worker it may stop: once writing has begun it ends,
    with every file written or every file this call wrote taken back.
    """
    output = _SERVED.output
    if output is None:  # pragma: no cover -- `_prepare` refused it already
        raise _unwritable("build needs a server started with --output, and this one has none")
    with _WRITING:
        written = _write_planned(_check_targets(prepared.files, output), output)
    report = BuildReport(files=written, notes=prepared.notes)
    # The text names each file by its path in the output folder, never where that folder is:
    # its `file://` URI is in the structured content, and in each link.
    shown = report.model_dump(mode="json", exclude={"files": {"__all__": {"uri"}}})
    result = _structured(report)
    result.content[0] = TextContent(type="text", text=_compact(shown))
    result.content.extend(
        ResourceLink(
            type="resource_link",
            name=item.path,
            uri=item.uri,
            mime_type=item.mime_type,
            size=item.size,
        )
        for item in written
    )
    return result


#: A name Windows keeps for a device, which no file there may be called, with or without an
#: extension: a build named `con` would work here and fail on a colleague's machine.
_DEVICES = frozenset(
    {"con", "prn", "aux", "nul", *(f"{kind}{n}" for kind in ("com", "lpt") for n in range(1, 10))}
)


def _check_name(name: str) -> None:
    """Refuse a `name` that is no identifier, or that Windows keeps for a device."""
    problem = IDENTIFIERS.problem(name)
    if problem is None and name.casefold() in _DEVICES:
        problem = (
            f"{echo_quoted(name)} is a name Windows keeps for a device, and no file there can "
            "have it"
        )
    if problem is not None:
        raise _bad("name", f"name: {problem}", "Choose a `name` that is an identifier.")


def _bytes(content: str | bytes) -> bytes:
    """What a file holds: text as UTF-8 with LF line endings, as `scenet build` writes it."""
    return content if isinstance(content, bytes) else content.encode("utf-8")


def _copied_pictures(book: Book, base: Path) -> tuple[list[tuple[Path, bytes]], list[str]]:
    """The pictures an SVG links, to write beside it so that each link finds its picture.

    The same as `scenet build` does, for the same reason: a link is the path the document
    wrote, which a viewer reads from beside the SVG. One reached with `..` would land outside
    the folder, so it is not copied, and a note says so.
    """
    linked = sorted(
        {
            (result.core.backdrop.image.href, result.core.backdrop.image.sha256)
            for result in book.panels.values()
            if result.core.backdrop is not None and result.core.backdrop.image is not None
        }
    )
    copies: list[tuple[Path, bytes]] = []
    notes: list[str] = []
    for href, digest in linked:
        if posixpath.normpath(href).startswith(".."):
            notes.append(
                f"{echo(href)} is linked, and is outside the document's folder, so it was not "
                "copied beside the SVG; build with embed_images"
            )
            continue
        copies.append((base.parent / href, book.resources[digest]))
        notes.append(
            f"{echo(href)} is linked, so it was copied beside the SVG; build with embed_images for "
            "an SVG that stands alone"
        )
    return copies, notes


#: The most bytes one name in a path may have: NAME_MAX on Linux and macOS, and NTFS's 255
#: UTF-16 units are never fewer.
NAME_BYTES = 255


@dataclass(frozen=True)
class _Planned:
    """One file `build` will write, checked."""

    path: Path
    #: Its path in the output folder, with `/`: the only path a message names.
    shown: str
    data: bytes
    #: A file with exactly these bytes is there already, which counts as written.
    there: bool


def _same_name(shown: str) -> str:
    """What a file system that ignores case and Unicode form takes a name for: APFS, NTFS."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", shown).casefold())


def _check_targets(planned: list[tuple[Path, bytes]], output: Path) -> list[_Planned]:
    """Check every file `build` would write before any is: everything that would refuse one.

    Two files a file system could take for one, a name too long for one, a folder on the way
    that is a symbolic link, a file or out of reach, and a file there with other contents: each
    is refused here, so a failure leaves nothing written. No message names a path outside the
    output folder.
    """
    seen: dict[str, str] = {}
    for path, _ in planned:
        shown = path.relative_to(output).as_posix()
        key = _same_name(shown)
        if key in seen:
            raise _unwritable(
                f"two files would both be written to {shown} (and {seen[key]!a}, which "
                f"{shown!a} a file system may take for the same name, ignoring case and "
                "how an accent is written)",
                "Rename the panel that clashes.",
            )
        seen[key] = shown
        long = [step for step in shown.split("/") if len(step.encode("utf-8")) > NAME_BYTES]
        if long:
            raise _unwritable(
                f"{shown} would be a file name of {len(long[0].encode('utf-8'))} bytes, and a "
                f"file system takes at most {NAME_BYTES} bytes",
                "Choose a shorter `name`, or shorten the panel's name.",
            )
    checked: list[_Planned] = []
    obstacles: list[str] = []
    for path, data in planned:
        shown = path.relative_to(output).as_posix()
        try:
            obstacle = _obstacle(output, shown, data)
        except OSError as exc:
            raise _unwritable(_failure(shown, exc)) from None
        if isinstance(obstacle, str):
            obstacles.append(obstacle)
        else:
            checked.append(_Planned(path, shown, data, there=obstacle))
    if obstacles:
        _refuse(obstacles)
    return checked


def _obstacle(output: Path, shown: str, data: bytes) -> str | bool:
    """What stands in the way of writing one file: a reason, or whether it is there already.

    Every folder on the way is looked at without following links: one that is a link is
    refused, inside the output folder or not, so nothing is written through one. A file there
    is compared by size first, and only one of the same size is read, a piece at a time.
    """
    *folders, _ = shown.split("/")
    place = output
    for step in folders:
        place /= step
        try:
            found = place.lstat()
        except FileNotFoundError:
            break
        named = place.relative_to(output).as_posix()
        if _is_link(found):
            return f"{named} is a symbolic link, and build writes through none"
        if not stat.S_ISDIR(found.st_mode):
            return f"{named} is already in the output folder, and is not a folder"
    else:
        # And once every link is followed, whatever kind of link it is, the file's folder is
        # still the output folder or in it: a kind no check above knows is refused all the same.
        if not within((output / shown).parent, output):
            return f"{shown} would be written outside the output folder, through a link"
        return _file_there(output / shown, shown, data)
    _writable(place.parent, shown)
    return False


def _writable(folder: Path, shown: str) -> None:
    """Refuse a folder this process may not add a file to, before anything is written."""
    if not os.access(folder, os.W_OK | os.X_OK):
        raise _unwritable(f"{shown} cannot be written: {os.strerror(errno.EACCES)}")


def _file_there(path: Path, shown: str, data: bytes) -> str | bool:
    """Whether the file is there with these bytes; a reason, if something else is."""
    try:
        found = path.lstat()
    except FileNotFoundError:
        _writable(path.parent, shown)
        return False
    if _is_link(found):
        return f"{shown} is already in the output folder, as a symbolic link"
    if not stat.S_ISREG(found.st_mode):
        return f"{shown} is already in the output folder, and is not a file"
    if found.st_size != len(data) or not _holds(path, data):
        return f"{shown} is already in the output folder, with other contents"
    return True


#: How much of a file is read at once to compare it with what would be written.
_PIECE = 2**20


def _holds(path: Path, data: bytes) -> bool:
    """Whether a regular file holds exactly `data`: read a piece at a time, and no further."""
    with path.open("rb") as handle:
        for start in range(0, len(data), _PIECE):
            if handle.read(_PIECE) != data[start : start + _PIECE]:
                return False
        return handle.read(1) == b""


def _refuse(obstacles: list[str]) -> NoReturn:
    """Refuse a build with `output-exists`, naming each file in the way: nothing was written."""
    raise RefusedError(
        [
            _refusal("output-exists", f"{message}, so nothing was written", _OUTPUT_EXISTS_FIX)
            for message in obstacles
        ]
    )


_OUTPUT_EXISTS_FIX = (
    "build never replaces a file: choose another `name` for this version, or build the same "
    "document again for the same files."
)


def _failure(shown: str, exc: OSError) -> str:
    """What the system refused, naming the file by its path in the output folder alone."""
    return f"{shown} cannot be written: {exc.strerror or type(exc).__name__}"


class _TakenError(Exception):
    """A file another call wrote, with other contents, between the check and the write."""

    def __init__(self, shown: str) -> None:
        super().__init__(shown)
        self.shown = shown


def _write_planned(checked: list[_Planned], output: Path) -> list[WrittenFile]:
    """Write every file not there yet; on any failure, take back what this call wrote.

    Each file is written to a temporary name beside it and linked into place, which fails if
    a file of that name appeared since the check: that one is then compared, never assumed.
    """
    created: list[Path] = []
    made: list[Path] = []
    current = ""
    try:
        for item in checked:
            current = item.shown
            if not item.there and _write_one(item, output, made):
                created.append(item.path)
    except BaseException as exc:
        for path in reversed(created):
            with contextlib.suppress(OSError):
                path.unlink()
        for folder in reversed(made):
            with contextlib.suppress(OSError):
                folder.rmdir()
        if isinstance(exc, _TakenError):
            _refuse([f"{exc.shown} appeared in the output folder as it was written"])
        if isinstance(exc, OSError):
            raise _unwritable(_failure(current, exc)) from None
        raise
    return [_written(item) for item in checked]


def _write_one(item: _Planned, output: Path, made: list[Path]) -> bool:
    """Write one file: whether this call wrote it, rather than finding the same bytes there.

    Raises:
        _TakenError: Another file took its name, or a folder on the way, since the check.
    """
    _make_folders(item.path.parent, output, made)
    if _place(item.path, item.data):
        return True
    if not _holds_regular(item.path, item.data):
        raise _TakenError(item.shown)
    return False


def _holds_regular(path: Path, data: bytes) -> bool:
    found = path.lstat()
    return stat.S_ISREG(found.st_mode) and found.st_size == len(data) and _holds(path, data)


def _make_folders(folder: Path, output: Path, made: list[Path]) -> None:
    """Make each folder on the way that is not there, and refuse one that is a link."""
    place = output
    for step in folder.relative_to(output).parts:
        place /= step
        try:
            place.mkdir()
            made.append(place)
        except FileExistsError:
            pass
        if _is_link(place.lstat()):
            raise _TakenError(place.relative_to(output).as_posix())


def _is_link(found: Any) -> bool:  # noqa: ANN401 -- an `os.stat_result`, or one like it
    """Whether `lstat` found a link: a symbolic one, or any other reparse point Windows has.

    A junction is a link to a folder that `S_ISLNK` does not report, and nor does
    `Path.is_symlink`: Windows marks it, and every link, as a reparse point.
    """
    # Absent off Windows, and `None` on Windows in a `stat_result` made rather than found.
    attributes = getattr(found, "st_file_attributes", None) or 0
    return stat.S_ISLNK(found.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _place(target: Path, data: bytes) -> bool:
    """Write one file, whole or not at all, unless one of that name is there: whether it did.

    The bytes go to a temporary file beside it, which is then linked to the name: a link
    fails if the name is taken, and never leaves half a file under it. A file system with no
    hard links gets the file created exclusively instead.
    """
    temporary, descriptor = _temporary(target)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        try:
            os.link(temporary, target)
        except FileExistsError:
            return False
        except OSError as exc:
            if exc.errno not in _NO_HARD_LINKS:
                raise
            try:
                with target.open("xb") as handle:
                    handle.write(data)
            except FileExistsError:
                return False
        return True
    finally:
        with contextlib.suppress(OSError):
            temporary.unlink()


def _temporary(target: Path) -> tuple[Path, int]:
    """A file of a new name beside `target`, made by this call and by nothing else.

    Created exclusively: a name already taken is never opened, and so never deleted.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    while True:
        temporary = target.with_name(f".scenet-{secrets.token_hex(8)}.tmp")
        try:
            return temporary, os.open(temporary, flags, 0o666)
        except FileExistsError:
            continue


#: What `os.link` fails with on a file system that has no hard links: FAT, some shares.
_NO_HARD_LINKS = frozenset(
    {
        errno.EPERM,
        errno.EXDEV,
        errno.EMLINK,
        errno.ENOTSUP,
        getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
    }
)


def _written(item: _Planned) -> WrittenFile:
    return WrittenFile(
        path=item.shown,
        uri=item.path.as_uri(),
        mime_type=_MEDIA_TYPES.get(item.path.suffix.lower(), "application/octet-stream"),
        size=len(item.data),
        sha256=hashlib.sha256(item.data).hexdigest(),
    )


_MEDIA_TYPES = {
    ".svg": "image/svg+xml",
    ".pdf": "application/pdf",
    ".json": "application/json",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def _print_notes(
    book: Book, printed: dict[str, Any], *, pdf: bool, live_text: bool
) -> list[Finding]:
    """What print leaves out, each as a note."""
    if not pdf:
        return []
    return [
        _note(message, "", None)
        for message in print_notes(
            printed, live_text=live_text, resources=book.resources, pages=book.pages
        )
    ]


def _copy_notes(messages: list[str]) -> list[Finding]:
    return [_note(message, "", None) for message in messages]


#: The rule of a note that is not one of the compiler's named decisions.
BUILD_NOTE = "build-note"


def _note(message: str, panel: str, rule: str | None) -> Finding:
    """A note as a finding of level `note`: it names its panel, and has no place in the text.

    `rule` is a compile note's, which `COMPILE_NOTES` holds, or `None` for another note.
    """
    return Finding(
        rule=f"{RULE_NAMESPACE}/{rule or BUILD_NOTE}",
        level="note",
        message=message,
        fix=rule_named(rule).help if rule else "",
        help_uri=help_uri(rule) if rule else reference_uri("mcp.html#notes"),
        where=panel,
        panel=panel or None,
        line=1,
        column=1,
        end_line=1,
        end_column=1,
    )


#: Tool name, title and function. `compile` is the name a client sees; the Python
#: function is `compile_panel`, so as not to shadow the builtin.
TOOLS: tuple[tuple[str, str, Callable[..., Any]], ...] = (
    ("get_spec", "Read the Scenet specification", get_spec),
    ("list_puppets", "List the characters", list_puppets),
    ("validate", "Check a panel document", validate),
    ("compile", "Compile a panel to Panel Core", compile_panel),
    ("render", "Render a panel to SVG", render_panel),
)


#: The tool `--output` adds. Listed only then, for a client to see which mode is active.
BUILD_TOOL: tuple[str, str, Callable[..., Any]] = ("build", "Build a panel into files", build)

#: The tools whose input says where a document's files are read from, and the parameters
#: that exist only on a server started with `--root`.
_READING_TOOLS = ("validate", "compile", "render", "list_puppets", "build")
_ROOT_ONLY = ("folder", "paths")

_LOG = logging.getLogger(__name__)


class Server(MCPServer[Any]):
    """The SDK's server, with a crash in a tool reported as the bug it is, and closable.

    The SDK already turns any exception a tool raises into an error result, so a crash
    never ends the session; but the result says only "Error executing tool render",
    which nobody can act on. Here it says what the command line says of the same crash:
    an internal error, its type and message, and where to report it. The traceback goes
    to the server's log, on stderr, and never to the client.
    """

    def __init__(
        self,
        *,
        workers: "_Workers | None" = None,
        reads_a_folder: bool = False,
        writes: bool = False,
        max_result: int = MAX_RESULT_CHARACTERS,
        **options: Any,  # noqa: ANN401 -- the SDK's own options
    ) -> None:
        """Build the server.

        Args:
            workers: The worker processes its calls run in, when they are bounded in time.
            reads_a_folder: Whether it was started with a root, so its tools take `folder`.
            writes: Whether it was started with an output folder, so it lists `build`.
            max_result: The most characters one result may hold.
            **options: The SDK's: its name, title, version, instructions and website.
        """
        super().__init__(**options)
        self._workers = workers
        self._reads_a_folder = reads_a_folder
        self._writes = writes
        self._max_result = max_result

    def close(self) -> None:
        """Stop every worker process the server started, idle or not."""
        if self._workers is not None:
            self._workers.close()

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> CallToolResult | InputRequiredResult:
        """Call a tool: a refusal, of the call or of the document, comes back as findings.

        Every argument is checked first, and one the tool does not take, or of a value it
        cannot take, is a finding naming it. A crash in a tool is reported as the command line
        reports one. A result over the size cap is a finding that says how to narrow the call.

        :meta private:

        Args:
            name: The tool.
            arguments: Its arguments.
            context: The SDK's request context.

        Returns:
            The tool's result; or a refusal, with `isError` and `{"findings": [...]}`.
        """
        found = self._refused_arguments(name, arguments)
        if found:
            return _refused(found)
        try:
            result = await super().call_tool(name, arguments, context)
        except UnexpectedToolError as exc:
            crash = exc.__cause__ if isinstance(exc.__cause__, Exception) else exc
            try:
                _LOG.error("tool %r crashed", name, exc_info=crash)
                found = [_crash(describe_failure(crash))]
            finally:
                # The crash's frames hold the thread it came from: let go of it here.
                del crash
            return _refused(found)
        except ToolError as exc:
            # The SDK wraps what a tool raised in an error of its own.
            refusal = exc if isinstance(exc, RefusedError) else exc.__cause__
            if not isinstance(refusal, RefusedError):
                raise
            found = refusal.findings
            del refusal
            return _refused(found)
        if isinstance(result, CallToolResult) and not result.is_error:
            over = _over_the_cap(name, result, cap=self._max_result, writes=self._writes)
            if over is not None:
                return _refused([over])
        return result

    def _refused_arguments(self, name: str, arguments: dict[str, Any]) -> list[Finding]:
        """A finding for every argument the tool does not take, or cannot take as it is sent."""
        tool = self._tool_manager.get_tool(name)
        if tool is None:
            return []  # the SDK answers an unknown tool
        found: list[Finding] = []
        rest = dict(arguments)
        if name in _READING_TOOLS and not self._reads_a_folder:
            for argument in sorted(set(arguments) & set(_ROOT_ONLY)):
                # Named, rather than refused as any unknown argument is: a model that sends one
                # has a file to hand, and should be told how it can send it.
                found.append(
                    _refusal(
                        "unknown-argument",
                        f"{argument}: this server was started without --root, so it reads no "
                        "folder",
                        "Send the files the document names in `files`, as base64.",
                        argument=argument,
                    )
                )
                del rest[argument]
        try:
            tool.fn_metadata.arg_model.model_validate(tool.fn_metadata.pre_parse_json(rest))
        except ValidationError as exc:
            found.extend(_argument_findings(name, tool.parameters, exc))
        return found


def build_server(
    *,
    timeout: float | None = None,
    limits: Limits = LIMITS,
    root: Path | None = None,
    output: Path | None = None,
    max_result: int = MAX_RESULT_CHARACTERS,
) -> "Server":
    """Build the server with every tool registered, without starting it.

    Separate from :func:`serve <scenet.mcp.serve>` so that a test, or a host embedding
    Scenet in a server of its own, can connect to it in process.

    Args:
        timeout: The most seconds one tool call may take. Given, each call runs in a
            worker process that is stopped once it runs past it, or once the client
            cancels it. `None`, the default, runs every call in process, unbounded.
        limits: The limits every tool holds a document to: the language's, or tighter, for
            a server that compiles documents it does not trust. A document past one
            is a `limit` finding, and is not compiled.
        root: A folder a document's files are read from, for a server on stdio: its tools
            take a `folder` under it, and nothing outside it is read. `None`, the default,
            reads no folder: every file arrives in `files`.
        output: A folder `build` writes into, for a server on stdio, which lists the tool
            only then. It never replaces a file with other contents.
        max_result: The most characters one tool result may hold, its text and every
            resource in it. A result past it is a `result-too-large` finding instead.

    Returns:
        The server, ready to run on any transport. Its `close()` stops the worker
        processes it started; :func:`serve` calls it once the server has stopped.
    """
    _SERVED.limits = limits
    _SERVED.root = None if root is None else root.resolve()
    _SERVED.output = None if output is None else output.resolve()
    workers = None if timeout is None else _Workers(timeout)
    instructions = "\n\n".join(
        [
            INSTRUCTIONS,
            *([ROOT_INSTRUCTIONS] if root is not None else []),
            *([OUTPUT_INSTRUCTIONS] if output is not None else []),
        ]
    )
    server = Server(
        workers=workers,
        reads_a_folder=root is not None,
        writes=output is not None,
        max_result=max_result,
        name="scenet",
        title="Scenet",
        version=__version__,
        instructions=instructions,
        website_url=WEBSITE,
    )
    for name, title, function in [*TOOLS, *([BUILD_TOOL] if output is not None else [])]:
        shaped = function if root is not None else _without(function, _ROOT_ONLY)
        if name == "build":
            run = _built(shaped, workers)
        elif workers is None:
            run = _threaded(shaped)
        else:
            run = _bounded(name, shaped, workers)
        annotations = WRITES if name == "build" else READ_ONLY
        server.tool(
            name=name,
            title=title,
            description=_describe(function) + _mode(name, root=root, output=output),
            annotations=annotations,
            # The spec is Markdown, and nothing else: no `{"result": ...}` copy of it.
            structured_output=False if name == "get_spec" else None,
        )(run)
        _refuse_unknown_arguments(server, name)
        if root is not None and name in _READING_TOOLS:
            _describe_files_for_a_root(server, name)
    return server


def _without(function: Callable[..., Any], names: tuple[str, ...]) -> Callable[..., Any]:
    """The tool with some parameters left out of its signature, so its schema is without them.

    A call never sends them, so each keeps the default the function gives it.
    """
    signature = inspect.signature(function)
    if not any(name in signature.parameters for name in names):
        return function

    @functools.wraps(function)
    def call(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 -- whatever the tool takes and returns
        return function(*args, **kwargs)

    # `inspect.signature` reads it before anything else: it is what the SDK builds the schema from.
    call.__dict__["__signature__"] = signature.replace(
        parameters=[p for p in signature.parameters.values() if p.name not in names]
    )
    return call


def _mode(name: str, *, root: Path | None, output: Path | None) -> str:
    """A sentence on a tool's description that says which mode the server is in."""
    if name == "render" and output is not None:
        return "\n\nIt never writes a file: build does."
    if root is not None and name in _READING_TOOLS:
        return (
            "\n\nThe server's folder is read for the files the document names, under `folder`, "
            "unless they are sent in `files`."
        )
    return ""


def _describe_files_for_a_root(server: MCPServer[Any], name: str) -> None:
    """Say, in a tool's schema, that `files` is one way to send a file and not the only one."""
    tool = server._tool_manager.get_tool(name)  # pyright: ignore[reportPrivateUsage] -- as above
    if tool is None:  # pragma: no cover -- registered just above
        return
    files = tool.parameters.get("properties", {}).get("files")
    if files is not None:
        files["description"] = FILES_DESCRIPTION_ROOT


def _refuse_unknown_arguments(server: MCPServer[Any], name: str) -> None:
    """Refuse an argument a tool does not take, and say so in its input schema.

    A misspelt `sytnax: script` was dropped without a word, and the document read as YAML.
    The SDK builds each tool's arguments as a model that ignores what it does not know; this
    closes it, as every model of the language is closed.
    """
    # The SDK registers a tool through a decorator and keeps it in its manager.
    tool = server._tool_manager.get_tool(name)  # pyright: ignore[reportPrivateUsage] -- no public handle to it
    if tool is None:  # pragma: no cover -- registered just above
        return
    arguments = tool.fn_metadata.arg_model
    tool.fn_metadata.arg_model = type(
        arguments.__name__,
        (arguments,),
        {"model_config": {**arguments.model_config, "extra": "forbid"}},
    )
    tool.parameters["additionalProperties"] = False


def serve(
    transport: Literal["stdio", "streamable-http"],
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    timeout: float = DEFAULT_TIMEOUT,
    origins: Sequence[str] = (),
    root: Path | None = None,
    output: Path | None = None,
) -> None:
    """Run the server until the client disconnects.

    Over Streamable HTTP it keeps no session, refuses a body over
    :data:`MAX_REQUEST_BYTES`, and serves only a `Host` naming it and an `Origin` of its own
    -- or one of `origins`. Whether it may listen beyond this machine is the caller's to
    decide: `scenet mcp` refuses to without `--allow-remote`.

    Args:
        transport: `stdio` for a local client that launches the server itself, or
            `streamable-http` to listen for remote ones.
        host: Where Streamable HTTP listens.
        port: Its port.
        timeout: The most seconds one tool call may take.
        origins: Origins a browser client may call from, beyond the server's own.
        root: A folder a document's files are read from. Over stdio only.
        output: A folder `build` writes new files into. Over stdio only.

    Raises:
        ScenetError: A folder was given with Streamable HTTP, whose clients share no disk with
            the server and which authenticates none of them.
    """
    if transport != "stdio" and (root is not None or output is not None):
        raise ScenetError("--root and --output are for a server on stdio", rule="server-options")
    server = build_server(timeout=timeout, root=root, output=output)
    try:
        if transport == "stdio":
            server.run("stdio")
            return
        server.run(
            "streamable-http",
            host=host,
            port=port,
            stateless_http=True,
            max_request_body_size=MAX_REQUEST_BYTES,
            transport_security=_security(host, port, origins),
        )
    finally:
        server.close()


def _security(host: str, port: int, origins: Sequence[str]) -> TransportSecuritySettings:
    """Which `Host` and `Origin` headers the server answers: its own, at its own port.

    The SDK's own default for a local server accepts an `Origin` of `http://localhost` at
    any port, which is any local web page; here it is the server's port alone, and whatever
    `origins` adds.
    """
    local = ["127.0.0.1", "localhost", "[::1]"]
    named = f"[{host}]" if ":" in host else host
    hosts = [*local, *([] if named in local else [named])]
    # DNS-rebinding protection is the settings' own default, and stays on.
    return TransportSecuritySettings(
        allowed_hosts=[f"{name}:{port}" for name in hosts],
        allowed_origins=[*(f"http://{name}:{port}" for name in local), *origins],
    )


def _built(
    function: Callable[..., Any], workers: "_Workers | None"
) -> Callable[..., Awaitable[CallToolResult]]:
    """The `build` tool: prepared in a worker when there are workers, written by the server.

    A worker stopped for its time or cancelled is stopped while it compiles, before a file is
    written. The writing runs in a thread that a cancellation waits for rather than abandons,
    so it ends with every file written or every file this call wrote taken back.
    """

    @functools.wraps(function)
    async def call(**arguments: Any) -> CallToolResult:  # noqa: ANN401 -- the tool's arguments
        if workers is None:
            prepared = await _in_a_thread(functools.partial(_prepare, **arguments))
        else:
            prepared = await workers.call("build", arguments)
        return await _in_a_thread(functools.partial(_commit, prepared), abandon_on_cancel=False)

    return call


def _threaded(function: Callable[..., Any]) -> Callable[..., Awaitable[Any]]:
    """A tool that runs `function` in a worker thread, with its signature.

    Handed a plain function, the SDK runs it in a worker thread itself, and an exception it
    raises comes out as anyio raises it, holding the thread: see :func:`_in_a_thread`.
    """

    @functools.wraps(function)
    async def call(**arguments: Any) -> Any:  # noqa: ANN401 -- whatever the tool returns
        return _answer(await _in_a_thread(functools.partial(function, **arguments)))

    return call


def _answer(value: Any) -> Any:  # noqa: ANN401 -- whatever the tool returns
    """A tool's return value as its result: a report becomes its compact JSON, once."""
    if isinstance(value, BaseModel) and not isinstance(value, CallToolResult):
        return _structured(value)
    return value


async def _in_a_thread[T](work: Callable[[], T], *, abandon_on_cancel: bool = False) -> T:
    """Run `work` in a worker thread, and raise here what it raised, holding nothing of it.

    anyio raises a worker thread's exception again in a frame that holds the future it came
    in and the thread itself. That is a cycle -- the exception, its traceback, the frame, the
    future -- and only the garbage collector breaks one. Since Python 3.13 a thread can be
    joined, and an ended thread's stack, `ulimit -s` of address space, is unmapped only once
    its handle is let go. A run of refused calls each held one, 16 MiB on CI's runners, and a
    test shard under a 2 GiB cap could start no more threads. Caught in the thread and raised
    from here, an exception is freed as soon as it has been answered.

    Args:
        work: What to run.
        abandon_on_cancel: Return at once when cancelled, and let the thread finish alone,
            rather than wait for it.

    Returns:
        What `work` returned.
    """
    outcome = await to_thread.run_sync(_caught, work, abandon_on_cancel=abandon_on_cancel)
    if isinstance(outcome, _Raised):
        try:
            raise outcome.error
        finally:
            # The traceback holds this frame: holding the exception too would be the cycle.
            del outcome
    return outcome


@dataclass(frozen=True, slots=True)
class _Raised:
    """What a call in a worker thread raised, carried out of it as a value."""

    error: Exception


def _caught[T](work: Callable[[], T]) -> "T | _Raised":
    """What `work` returned, or what it raised, without letting an exception leave the thread."""
    try:
        return work()
    except Exception as error:
        return _Raised(error)


def _bounded(
    name: str, function: Callable[..., Any], workers: "_Workers"
) -> Callable[..., Awaitable[Any]]:
    """A tool that runs `function` in a worker, with its signature, so its schema is its own."""

    @functools.wraps(function)
    async def call(**arguments: Any) -> Any:  # noqa: ANN401 -- whatever the tool returns
        return _answer(await workers.call(name, arguments))

    return call


class _Worker:
    """One process that runs tool calls, one at a time, until it is stopped."""

    def __init__(self) -> None:
        context = multiprocessing.get_context("spawn")
        self._connection, theirs = context.Pipe()
        # A spawned process starts with the language's limits: it is sent the server's.
        self._process = context.Process(
            target=_serve_calls,
            args=(theirs, _SERVED.limits, _SERVED.root, _SERVED.output),
            daemon=True,
        )
        self._process.start()
        theirs.close()
        self._starting = True

    async def ready(self) -> None:
        """Wait until it has started, imported the compiler and read the shipped files.

        Not part of any call's time: a call is timed from when a worker can take it.
        """
        if self._starting:
            await _in_a_thread(self._connection.recv, abandon_on_cancel=True)
            self._starting = False

    async def run(self, name: str, arguments: dict[str, Any]) -> tuple[str, Any]:
        """Send one call, and wait, without holding the event loop, for what came of it."""
        self._connection.send((name, arguments))
        return await _in_a_thread(self._connection.recv, abandon_on_cancel=True)

    def stop(self) -> None:
        """Kill the process, whatever it is doing."""
        self._process.kill()
        self._process.join()
        self._connection.close()


class _Workers:
    """Tool calls in worker processes: at most `WORKERS` at once, each bounded in time."""

    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        self._idle: list[_Worker] = []
        self._slots = anyio.CapacityLimiter(WORKERS)

    def close(self) -> None:
        """Stop every idle worker; a busy one is stopped by the call that holds it."""
        while self._idle:
            self._idle.pop().stop()

    async def call(self, name: str, arguments: dict[str, Any]) -> Any:  # noqa: ANN401
        async with self._slots:
            worker = self._idle.pop() if self._idle else _Worker()
            try:
                await worker.ready()
                with anyio.fail_after(self.timeout):
                    outcome, value = await worker.run(name, arguments)
            except TimeoutError:
                worker.stop()
                # The next call should not wait for a worker to start: one starts now.
                self._idle.append(_Worker())
                raise RefusedError(
                    [
                        _refusal(
                            "timeout",
                            f"the call took longer than {self.timeout:g} seconds, the most "
                            "this server gives one, and was stopped",
                            "A balloon of hundreds of words is the usual cause: shorten it, "
                            "or split it into several.",
                        )
                    ]
                ) from None
            except BaseException:
                # Cancelled by the client, or the server is stopping: the work stops too.
                worker.stop()
                raise
            self._idle.append(worker)
        if outcome == "refused":
            raise RefusedError([Finding.model_validate(item) for item in value])
        if outcome == "crash":
            raise RefusedError([_crash(value)])
        if outcome != "done":
            raise ToolError(value)
        return value


#: A panel whose compile reads every shipped file a first call would.
_WARM = "cast: {alice: {reference: alice}}\nscript: [{say: {by: alice, text: Hello.}}]\n"


def _serve_calls(
    connection: Connection,
    limits: Limits = LIMITS,
    root: Path | None = None,
    output: Path | None = None,
) -> None:
    """A worker's loop: run each call it is sent, and send back what came of it.

    A refusal comes back as its findings, a tool's own error as its message, and any other
    failure as the line the command line prints for one, since an exception need not survive
    the trip back.
    """
    _SERVED.limits = limits
    _SERVED.root = root
    _SERVED.output = output
    # A worker prepares a build and never writes one: the server does, so that stopping a
    # worker can never stop a build half-way through its files.
    functions = {name: function for name, _, function in TOOLS} | {"build": _prepare}
    # The first compile in a process reads the shipped fonts and puppets: done here, before
    # the worker says it is ready, so that no call's time is spent on it.
    compile_text(_WARM, syntax="yaml")
    connection.send(("ready", None))
    while True:
        try:
            name, arguments = connection.recv()
        except EOFError:
            return
        try:
            connection.send(("done", functions[name](**arguments)))
        except RefusedError as exc:
            connection.send(("refused", [item.model_dump() for item in exc.findings]))
        except ToolError as exc:
            connection.send(("error", str(exc)))
        except Exception as exc:
            connection.send(("crash", describe_failure(exc)))


def _describe(function: Callable[..., Any]) -> str:
    """A tool's description: its docstring, up to the first Google-style section.

    `Returns:` and `Raises:` are for Python readers; the schema already says what comes
    back. Everything before them is written for the model.
    """
    doc = inspect.getdoc(function) or ""
    match = re.search(r"^(Args|Returns|Raises|Example|Examples):$", doc, re.MULTILINE)
    return (doc[: match.start()] if match else doc).strip()


def _files(sent: dict[str, str] | None) -> dict[str, bytes] | None:
    """The files sent beside a document, decoded, or a tool error saying which one is bad.

    A path is held to the rules a document's own paths are -- relative, `/` between
    folders -- so a file sent is one a document could have named.
    """
    if not sent:
        return None
    decoded: dict[str, bytes] = {}
    for name, encoded in sent.items():
        try:
            check_relative(name, what="file", rule="image-file")
            decoded[name] = base64.b64decode(encoded, validate=True)
        except (ScenetError, binascii.Error, ValueError) as exc:
            raise _bad(
                "files",
                f"files: {echo_quoted(name)} cannot be taken: {exc}",
                "Send each file as base64, under the relative path the document writes, such "
                "as `art/p01.png`.",
            ) from None
    return decoded


#: Where a document's files come from: sent beside it as text, sent in `files`, or read from
#: the folder the server was started with.
Mode = Literal["text", "files", "root"]


@dataclass(frozen=True)
class _Reading:
    """Where one call's document reads the files it names."""

    mode: Mode
    #: The files sent, decoded; empty unless `mode` is `files`.
    sent: dict[str, bytes]
    #: What the document's files are read from: the files sent, or a folder under the root.
    base: Folder | None = None
    #: The root a file must be inside, with the server's folder.
    root: Path | None = None


def _reading(files: dict[str, str] | None, folder: str) -> _Reading:
    """Where a call reads its files from, or a tool error saying what was asked wrong.

    `files` and the disk are exclusive in one call: with `files` the mapping is the root, as
    it was before the server could have one, and `folder` beside it is refused.
    """
    sent = _files(files)
    if sent is not None:
        if folder != ".":
            raise _bad(
                "folder",
                f"files and folder cannot both be given: `files` is the whole of the "
                f"document's folder, so a `folder` of {echo_quoted(folder)} has nothing to "
                "be read from",
                "Leave out one of them.",
            )
        return _Reading("files", sent, base=sent)
    root = _SERVED.root
    if root is None:
        if folder != ".":
            raise _bad(
                "folder",
                "folder needs a server started with --root",
                "Send the files in `files` instead.",
            )
        return _Reading("text", {})
    return _Reading("root", {}, base=_folder(folder, root), root=root)


def _folder(folder: str, root: Path) -> Path:
    """A folder under the server's root, held to a document's path rules and to the root."""
    try:
        check_relative(folder, what="folder", rule="image-file")
    except ScenetError as exc:
        raise _bad("folder", f"folder: {exc}", _FOLDER_FIX) from None
    shown = _shortened(folder)
    # Before the disk is asked: a name past the bound is refused by some systems with an
    # error that names the whole path, and on others not at all.
    if any(len(step.encode("utf-8")) > NAME_BYTES for step in folder.split("/")):
        raise _bad(
            "folder",
            f"folder: {shown} has a name of more than {NAME_BYTES} bytes, and no folder can",
            _FOLDER_FIX,
        )
    wanted = posixpath.normpath(folder)
    path = root / wanted
    try:
        # Lexical first: nothing outside the root is so much as looked at unless the path
        # says it is inside; then links are followed, and one that leads out is no way in.
        if wanted == ".." or wanted.startswith("../") or not within(path, root):
            raise _bad(
                "folder",
                f"folder: {shown} is outside the server's folder, the only one it reads",
                _FOLDER_FIX,
            )
        if not path.is_dir():
            raise _bad(
                "folder", f"folder: {shown} is not a folder under the server's folder", _FOLDER_FIX
            )
    except (OSError, ValueError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else None
        raise _bad(
            "folder", f"folder: {shown} cannot be read: {reason or type(exc).__name__}", _FOLDER_FIX
        ) from None
    return path


_FOLDER_FIX = (
    "Give a folder under the server's folder, relative, with / between folders; nothing lists "
    "it, so ask the user what it is called."
)


def _shortened(written: str) -> str:
    """A value the caller wrote, quoted, and cut short if it is long: it is theirs already."""
    return repr(written if len(written) <= 80 else written[:77] + "...")


@contextmanager
def _reading_from(reading: _Reading) -> Generator[None, None, None]:
    """Hold every file read inside to the root, when the call has one."""
    if reading.root is None:
        yield
        return
    with contained(reading.root):
        yield


def _diagnose(
    source: str, syntax: Syntax, *, deep: bool = False, reading: _Reading | None = None
) -> list[Diagnostic]:
    reading = reading or _Reading("text", {})
    found = diagnose(source, syntax=syntax, deep=deep, base=reading.base, root=reading.root)
    if _SERVED.limits == LIMITS or any(item.level == "error" for item in found):
        return found
    return found + _past_the_servers_limits(source, syntax)


def _past_the_servers_limits(source: str, syntax: Syntax) -> list[Diagnostic]:
    """What a valid document asks for past the limits the server was built with."""
    frontend = frontend_named(syntax)
    try:
        document = frontend.parse(source)
    except ScenetError:  # pragma: no cover -- the check above found no error
        return []
    written = document._origins.as_written  # pyright: ignore[reportPrivateUsage]  # as a compile places it
    return [
        Diagnostic(
            rule=LIMIT_RULE,
            message=item.message,
            path=written(item.loc),
            panel=str(item.loc[1]) if item.loc[0] == "panels" and len(item.loc) > 1 else None,
            region=(frontend.locate(source, item.loc) if frontend.locate else None)
            or DOCUMENT_START,
        )
        for item in exceeded(document.panels, _SERVED.limits, scene=document.form != "panel")
    ]


@dataclass
class _Served:
    """What the server was built with: its limits, and the two folders it was given."""

    limits: Limits = LIMITS
    #: `--root`: where a document's files are read from, resolved; `None` reads none.
    root: Path | None = None
    #: `--output`: where `build` writes, resolved; `None` lists no `build`.
    output: Path | None = None


#: The server's own settings, which `build_server` sets. One server is served per process.
_SERVED = _Served()


#: What to do about a file that is not found, by where the call reads its files from. None
#: names a command: over MCP there is none to run, and the model has these arguments.
_WHERE_FILES: dict[Mode, str] = {
    "text": "Send the file in `files`, by the path the document writes.",
    "files": "The path the document writes must be one of the keys of `files`.",
    "root": (
        "Put the file at `<folder>/<path>` under the server's folder, or send it in `files`; "
        "nothing lists the folder, so ask the user what the file is called."
    ),
}

#: What else a rule that names a file asks of it, in words that name no command.
_FILE_FIXES = {
    "image-file": "The picture must be a PNG or JPEG with its pixels upright.",
    "artwork-contract": (
        "A picture whose figures the cast names has its artwork contract beside it, named "
        "after it (`art/p01.png` has `art/p01.art.yaml`): its `size`, its `figures` and its "
        "`keep_out` regions, in the picture's own pixels."
    ),
    "font-file": "The font must be a .ttf or .otf file with a Unicode character map.",
    "puppet-file": "The file must be a puppet: its landmarks, joints, parts, anchors and face.",
}

#: A rule's fix, over MCP, where the command line's would send a model to a command it cannot
#: run, or would give a cast member a sex the document never stated.
_MCP_FIXES = {
    "missing-field": (
        "Add the field. get_spec with section `schema` gives the full shape the compiler accepts."
    ),
    "dropped-relation": (
        "Nothing to do if that is what the panel means; otherwise put that cast member in it."
    ),
}


def fix_for(rule: str, mode: Mode = "text") -> str:
    """What to do about a finding over MCP: the rule's fix, in words that name no command.

    A rule about a file says where this call reads its files from: text alone, `files`, or
    the server's folder. A compile note's fix is its own.

    Args:
        rule: The rule, without its namespace: a key of :data:`RULES <scenet.diagnostics.RULES>`
            or of :data:`COMPILE_NOTES <scenet.diagnostics.COMPILE_NOTES>`.
        mode: Where the call reads the document's files from.

    Returns:
        One or two sentences, for a model.
    """
    if rule in _FILE_FIXES:
        return f"{_WHERE_FILES[mode]} {_FILE_FIXES[rule]}"
    if rule in _MCP_FIXES:
        return _MCP_FIXES[rule]
    return rule_named(rule).help


def _finding(item: Diagnostic, mode: Mode = "text") -> Finding:
    region = item.region or DOCUMENT_START
    return Finding(
        rule=f"{RULE_NAMESPACE}/{item.rule}",
        level=item.level,
        # Over MCP the root is the operator's, not the model's, to widen: a finding that says
        # how would send a model to ask for more than it was given. The fix says what it can do.
        message=item.message.replace(OUTSIDE_HINT, ""),
        fix=fix_for(item.rule, mode),
        help_uri=help_uri(item.rule),
        where=".".join(str(step) for step in item.path),
        panel=item.panel,
        line=region.start.line,
        column=region.start.column,
        end_line=region.end.line,
        end_column=region.end.column,
        allowed=allowed_shown(item),
        suggestion=suggestion_shown(item),
    )


@dataclass(frozen=True)
class _Outcome:
    """A document compiled, or why not: what `validate` with `deep` and `render` both say."""

    #: Every panel and page, or `None` when the document did not compile.
    book: Book | None
    #: Every finding: the failure's, errors and notes; or, once compiled, every note.
    findings: list[Finding]

    @property
    def notes(self) -> list[Finding]:
        return [item for item in self.findings if item.level == "note"]


def _outcome(source: str, syntax: Syntax, reading: _Reading | None = None) -> _Outcome:
    """Compile every panel and page, and say what `validate` with `deep` would say of it.

    The cheap check first, which costs no compile: a document it finds an error in is not
    compiled whole, but explained by the deep check, which compiles each panel that passes
    its own checks, as `scenet check --deep` does -- a fault in `pages:` does not hide a
    balloon that cannot be placed. A server of tighter limits skips that deep check: it
    would compile against the language's limits. A clean document is compiled once: its
    notes join the check's. Only a compile that fails pays for the deep check, which is what
    turns "the solver gave up" into a located finding with a rule and a fix. Either runs in
    the same worker, under the same clock.
    """
    reading = reading or _Reading("text", {})
    found = _diagnose(source, syntax, deep=False, reading=reading)
    if _errors(found):
        if _SERVED.limits != LIMITS:
            # The deep check compiles against the language's limits, not the server's,
            # and a document past the server's is never compiled: the cheap findings.
            return _Outcome(None, [_finding(item, reading.mode) for item in found])
        deep = _diagnose(source, syntax, deep=True, reading=reading)
        return _Outcome(None, [_finding(item, reading.mode) for item in deep])
    try:
        book = compile_text(
            source,
            syntax=syntax,
            library=default_library(),
            base=reading.base,
            root=reading.root,
        )
    except ScenetError as exc:
        deep = _diagnose(source, syntax, deep=True, reading=reading)
        if not _errors(deep):
            # A clean deep check means a successful build -- the diagnostics tests hold
            # the two to that -- so this is a disagreement between them, and is reported
            # as one rather than hidden behind an empty list.
            raise RefusedError(
                [
                    _refusal(
                        "internal-error",
                        f"the document did not compile, but no rule explains why: {exc}",
                        _REPORT_IT,
                    )
                ]
            ) from None
        return _Outcome(None, [_finding(item, reading.mode) for item in deep])
    checked = [_finding(item, reading.mode) for item in found]
    return _Outcome(book, [*checked, *_compiled_notes(book)])


def _compiled_notes(book: Book) -> list[Finding]:
    """What compiling decided in each panel, each as a note naming its panel.

    What reading the document noticed is not here: `Book.notes` holds the very findings the
    check before the compile reported, rule and line included, and they are already in.
    """
    return [
        _note(note.message, panel, note.rule)
        for panel, result in book.panels.items()
        for note in result.notes
    ]


def _compiled(outcome: _Outcome) -> Book:
    """The book compiled, or a refusal carrying every finding of why not."""
    if outcome.book is None:
        raise RefusedError(outcome.findings)
    return outcome.book


def _errors(found: list[Diagnostic]) -> list[Diagnostic]:
    """The findings that are errors: a note is a house limit a document can exceed."""
    return [item for item in found if item.level == "error"]


def _report(found: Sequence[Finding]) -> str:
    """Findings as prose, for a Python caller that reads an exception's message."""
    count = f"{len(found)} finding{'' if len(found) == 1 else 's'}"
    entries = []
    for finding in found:
        # The field holds the whole place; the prose shows each step of it cut.
        place = ".".join(echo_few(finding.where.split(".")))
        where = f" at {place}" if place else ""
        if finding.argument is not None:
            where = f" in argument {finding.argument}"
        entries.append(
            f"{finding.line}:{finding.column} {finding.rule}{where}\n"
            f"  {finding.message}\n"
            f"  fix: {finding.fix}"
        )
    return f"The call was refused, with {count}.\n\n" + "\n\n".join(entries)


class RefusedError(ToolError):
    """A call refused, with every finding of why: what `validate` returns, as an error.

    Over MCP it is a result with `isError`, whose structured content is `{"findings": [...]}`
    and whose text is the same, as compact JSON. From Python its message is the findings in
    prose, and its `findings` the findings themselves.
    """

    def __init__(self, findings: Sequence[Finding]) -> None:
        """Refuse a call.

        Args:
            findings: Why, each naming its rule and its fix.
        """
        super().__init__(_report(findings))
        self.findings = list(findings)


#: Rules that are about the call rather than the document: each is explained on the MCP page.
CallRule = Literal[
    "unknown-argument",
    "bad-argument",
    "result-too-large",
    "output-exists",
    "cannot-write",
    "timeout",
    "internal-error",
]

_REPORT_IT = "This is a bug in Scenet: report it with the document, at " + (
    "https://github.com/creatoan/scenet/issues"
)


def _refusal(
    rule: CallRule,
    message: str,
    fix: str,
    *,
    argument: str | None = None,
    allowed: list[str] | None = None,
    suggestion: str | None = None,
) -> Finding:
    """A finding about the call: an argument, the result's size, the output folder."""
    return Finding(
        rule=f"{RULE_NAMESPACE}/{rule}",
        level="error",
        message=message,
        fix=fix,
        help_uri=reference_uri(f"mcp.html#{rule}"),
        where="",
        argument=argument,
        allowed=allowed,
        suggestion=suggestion,
        line=1,
        column=1,
        end_line=1,
        end_column=1,
    )


def _bad(argument: str, message: str, fix: str) -> RefusedError:
    """A refusal of one argument's value."""
    return RefusedError([_refusal("bad-argument", message, fix, argument=argument)])


def _unwritable(message: str, fix: str = "Tell the user what stands in the way.") -> RefusedError:
    """A refusal of a build that cannot be written: nothing was."""
    return RefusedError([_refusal("cannot-write", message, fix)])


def _crash(described: str) -> Finding:
    """A crash in a tool, as the command line describes one, as a finding."""
    return _refusal("internal-error", described, _REPORT_IT)


def _nearest(
    wanted: str, offered: Sequence[str], *, key: Callable[[str], str] = str.casefold
) -> str | None:
    """The offered value nearest to what was sent, if one is near enough to be meant."""
    by_key = {key(item): item for item in reversed(offered)}
    near = difflib.get_close_matches(key(wanted), list(by_key), n=1, cutoff=0.6)
    return by_key[near[0]] if near else None


def _structured(report: BaseModel, resources: Sequence[EmbeddedResource] = ()) -> CallToolResult:
    """A result whose text is its structured content as compact JSON, once, then resources.

    Indented, the same data was several times the size; and a client that shows a model a
    result's text alone -- Cursor does -- still has all of it.
    """
    data = report.model_dump(mode="json")
    return CallToolResult(
        content=[TextContent(type="text", text=_compact(data)), *resources],
        structured_content=data,
    )


def _compact(data: Any) -> str:  # noqa: ANN401 -- any JSON value
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _refused(found: Sequence[Finding]) -> CallToolResult:
    """A refusal as a tool result: an error, whose findings are its text and its structure."""
    data = {"findings": [item.model_dump(mode="json") for item in found]}
    return CallToolResult(
        content=[TextContent(type="text", text=_compact(data))],
        structured_content=data,
        is_error=True,
    )


def _argument_findings(tool: str, schema: dict[str, Any], exc: ValidationError) -> list[Finding]:
    """One finding per argument a call got wrong, naming it, and what it could have been."""
    properties: dict[str, Any] = schema.get("properties", {})
    taken = list(properties)
    errors: dict[str, Any] = {}
    for error in exc.errors(include_url=False):
        argument = str(error["loc"][0]) if error["loc"] else ""
        # A value in no branch of a union fails each; the set of values is the one to name.
        if argument not in errors or error["type"] == "literal_error":
            errors[argument] = error
    found: list[Finding] = []
    for argument, error in errors.items():
        if error["type"] == "extra_forbidden":
            found.append(
                _refusal(
                    "unknown-argument",
                    f"{tool} takes no argument {_shortened(argument)}, and would have ignored it",
                    "Leave it out, or send it under one of the names in `allowed`.",
                    argument=argument,
                    allowed=taken,
                    suggestion=_nearest(argument, taken),
                )
            )
        elif error["type"] == "missing":
            found.append(
                _refusal(
                    "bad-argument",
                    f"{tool} needs {_shortened(argument)}",
                    f"Send `{argument}`.",
                    argument=argument,
                )
            )
        else:
            allowed = _values(properties.get(argument, {}))
            value = error.get("input")
            found.append(
                _refusal(
                    "bad-argument",
                    f"{argument}: {error['msg']}",
                    "Send one of the values in `allowed`."
                    if allowed
                    else f"Send `{argument}` as its schema describes it.",
                    argument=argument,
                    allowed=allowed,
                    suggestion=_nearest(value, allowed)
                    if allowed and isinstance(value, str)
                    else None,
                )
            )
    return found


def _values(schema: dict[str, Any]) -> list[str] | None:
    """The values an argument's schema allows, when it is a set of them."""
    for branch in [schema, *schema.get("anyOf", [])]:
        if "enum" in branch:
            return [str(value) for value in branch["enum"]]
    return None


#: How to narrow each tool's call, for a result over the cap.
_NARROW = {
    "render": (
        "Ask for fewer at once with `panels` and `pages`, or pass `live_text: true`, about a "
        "third the size."
    ),
    "compile": "Leave `detail` at `summary`, or ask for fewer with `panels` and `pages`.",
    "get_spec": "Read one `heading` of the section, or `search` it.",
}


def _cost(result: CallToolResult) -> int:
    """What a result costs a model, in characters: its text and every resource it embeds."""
    total = 0
    for block in result.content:
        if isinstance(block, TextContent):
            total += len(block.text)
        elif isinstance(block, EmbeddedResource):
            resource = block.resource
            total += len(
                resource.text if isinstance(resource, TextResourceContents) else resource.blob
            )
    return total


def _over_the_cap(name: str, result: CallToolResult, *, cap: int, writes: bool) -> Finding | None:
    """A `result-too-large` finding for a result past the cap, naming what made it so big."""
    size = _cost(result)
    if size <= cap:
        return None
    parts = [
        f"{block.resource.uri} ({len(block.resource.text):,})"
        for block in result.content
        if isinstance(block, EmbeddedResource) and isinstance(block.resource, TextResourceContents)
    ]
    if not parts and result.structured_content is not None:
        parts = [
            f"panel {panel['name']} ({len(_compact(panel)):,})"
            for panel in result.structured_content.get("panels", [])
        ]
    message = (
        f"the result would be {size:,} characters, over the {cap:,} this server returns at once"
    )
    if parts:
        message += ": " + ", ".join(parts)
    fix = _NARROW.get(name, "Ask for less at once.")
    if name == "render" and writes:
        fix += " Or call `build`, which writes the files and returns their paths and sizes."
    return _refusal("result-too-large", message, fix)
