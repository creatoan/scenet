"""The fuzzing oracle: for any bytes, Scenet answers, and answers rightly (#378).

One oracle, shared by every engine that feeds it: the short Hypothesis run on every pull
request (`fuzz/test_fuzz.py`), the weekly coverage-guided run (`fuzz/atheris_fuzz.py`), and
the replay of every input either ever found, in the ordinary suite
(`tests/test_fuzz_regressions.py`). An input fails the oracle when an entry point:

- raises anything but a :exc:`ScenetError <scenet.errors.ScenetError>`, the documented
  error of every entry point -- a `KeyError`, a `RecursionError`, a `MemoryError` alike;
- prints a traceback, or exits other than 0, 1 or 2, on the command line;
- takes longer than :data:`SECONDS`, or allocates more than :data:`MEMORY` at its peak.

An answer in time can still be wrong, so what it says and draws is checked too, outside the
budget (:func:`finding_faults`, and :mod:`tests.print_pixels`):

- a finding is placed on lines and columns its document has, as that document counts them;
- a message is at most :data:`MESSAGE` characters, however long what it repeats;
- no two findings of one answer share a fingerprint, which is what one alert is;
- a PNG print carries or decodes has the pixels and the mask Pillow reads from the file.

Each entry point is one kind of input, read the way Scenet reads it: a panel or a scene, a
comic script, a puppet file and an artwork contract a document names, a Panel Core, a PNG or
JPEG picture and a font. The files a document names go in a mapping, as the MCP server and
the playground send them, so nothing here reads beyond the input.
"""

import contextlib
import io
import re
import tempfile
import time
import tracemalloc
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import scenet
from scenet.assets.contract import DEFAULT_LIBRARY_PATH
from scenet.cli import main
from scenet.core import PanelCore
from scenet.diagnostics import Diagnostic, diagnose_file, diagnose_source
from scenet.emit.pdf import render_pdf
from scenet.emit.pdf_images import embed
from scenet.emit.svg import render
from scenet.errors import RenderError, ScenetError
from scenet.frontends.positions import Position
from scenet.frontends.script_front import normalise_text
from scenet.pipeline import Book
from scenet.safe_yaml import _ECHO_LIMIT, is_json
from tests.print_pixels import SIGNATURE, disagreement

ROOT = Path(__file__).resolve().parents[1]
GALLERY = ROOT / "examples" / "gallery"
#: Every input either engine found, replayed by the ordinary suite: one folder per entry point.
REGRESSIONS = Path(__file__).resolve().parent / "fuzz_regressions"

#: The most one input may take, generous for a slow runner: a real document takes well under
#: a second. Longer is a finding of its own, whatever the answer.
SECONDS = 30.0
#: The most memory one input may allocate at its peak.
MEMORY = 1024 * 2**20

#: The most characters one message may hold. A message is Scenet's own words, a few pieces
#: of the document, each cut to `safe_yaml`'s echo limit, and at most a list of names, cut to
#: five of them: sixteen is room for all of it. `tests/test_bounded_messages.py` holds the
#: messages to the same length, and the longest in `tests/golden/findings.json` is a third of it.
MESSAGE = 16 * _ECHO_LIMIT

#: Where a line ends, for each reader: JSON at a CR or an LF, YAML at its separators too.
_JSON_LINE_END = re.compile("\r\n|\r|\n")
_YAML_LINE_END = re.compile("\r\n|[\r\n\x85\u2028\u2029]")

#: A cast and a line, for the inputs that are a file a document names.
_CAST = "cast: {alice: {reference: alice}}\nscript: [{say: {by: alice, text: Hello.}}]\n"


class OracleError(AssertionError):
    """An input the oracle refuses: what Scenet did that it may not."""


@dataclass
class _Answer:
    """One list of findings, and the text of each file they may be placed in."""

    findings: Sequence[Diagnostic]
    texts: Mapping[Path | None, str]
    syntax: str = "yaml"
    document: Path | None = None


@dataclass
class Said:
    """What Scenet said and drew of one input, for the oracle to hold it to once it is done."""

    answers: list[_Answer] = field(default_factory=list)
    #: The pictures a print PDF was written over.
    pictures: list[bytes] = field(default_factory=list)
    #: The document being read, for the findings an error carries.
    texts: dict[Path | None, str] = field(default_factory=dict)
    syntax: str = "yaml"

    def findings(self, found: Sequence[Diagnostic], *, document: Path | None = None) -> None:
        texts = dict(self.texts)
        if document is not None and None in texts:
            texts[document] = texts[None]
        self.answers.append(_Answer(found, texts, self.syntax, document))

    def refused(self, exc: ScenetError) -> None:
        """An error that stands for no finding is its own message."""
        found = exc.findings or (Diagnostic(rule="render", message=str(exc)),)
        self.findings(found)


def _outside(item: Diagnostic, texts: Mapping[Path | None, str], syntax: str) -> str | None:
    """Why the region of a finding is not in the document it names, or `None`."""
    region = item.region
    if region is None:
        return None
    text = texts.get(item.source)
    if text is None:
        return f"names {item.source}, which was not sent"
    if syntax == "script":
        lines = normalise_text(text).split("\n")
    else:
        text = text.removeprefix("\ufeff")
        ends = _JSON_LINE_END if syntax == "json" or is_json(text) else _YAML_LINE_END
        lines = ends.split(text)
    # The lines the file has: a final line end closes the last one and starts none.
    closed = len(lines) > 1 and not lines[-1]
    if closed:
        lines.pop()
    start, end = region.start, region.end
    inside = start <= end and 1 <= start.line <= len(lines)
    if inside:
        inside = 1 <= start.column <= len(lines[start.line - 1]) + 1
    if inside and not (closed and end == Position(len(lines) + 1, 1)):
        # A region's end is not part of it: just past the final line end is where the last
        # line ends, and a mark of one character at the end of a line ends one past it.
        marker = end.line == start.line and end.column == start.column + 1
        inside = end.line <= len(lines) and 1 <= end.column <= len(lines[end.line - 1]) + 1 + marker
    if inside:
        return None
    return (
        f"is placed at {start.line}:{start.column} to {end.line}:{end.column} of a document "
        f"of {len(lines)} lines, the first of them it names "
        f"{len(lines[min(max(start.line, 1), len(lines)) - 1])} characters long"
    )


def finding_faults(
    findings: Sequence[Diagnostic],
    texts: Mapping[Path | None, str],
    *,
    syntax: str = "yaml",
    document: Path | None = None,
) -> list[str]:
    """What is wrong with one answer's findings, whatever they are about.

    Args:
        findings: One answer: the findings of one check, compile or error.
        texts: The text of each file a finding may be in, the document under `None`.
        syntax: The syntax the document is written in; a file it names is YAML or JSON.
        document: The path a finding in the document gives, when it gives one.
    """
    faults = []
    for item in findings:
        if len(item.message) > MESSAGE:
            faults.append(
                f"{item.rule}: a message of {len(item.message)} characters, past {MESSAGE}: "
                f"{item.message[:200]!r}..."
            )
        read_as = syntax if item.source in (None, document) else "yaml"
        if why := _outside(item, texts, read_as):
            faults.append(f"{item.rule}: {item.message[:200]!r} {why}")
    prints = Counter(item.fingerprint() for item in findings)
    faults.extend(
        f"{item.rule} at {item.path}: {prints[item.fingerprint()]} findings share one "
        f"fingerprint, and one says {item.message[:200]!r}"
        for item in findings
        if prints[item.fingerprint()] > 1
    )
    return faults


def _wrong(said: Said) -> str | None:
    """The first thing wrong in what Scenet said and drew, or `None`."""
    for answer in said.answers:
        faults = finding_faults(
            answer.findings, answer.texts, syntax=answer.syntax, document=answer.document
        )
        if faults:
            return faults[0]
    for data in said.pictures:
        try:
            embedded = embed(data, "image/png", "art/a.png")
        except RenderError:
            continue
        if why := disagreement(data, embedded):
            return f"print's picture: {why}"
    return None


def _built(book: Book, *, pdf: bool = False, live_text: bool = False) -> None:
    """Draw everything a compiled document draws: each panel, and its print when asked."""
    for result in book.panels.values():
        render(result.core, resources=book.resources, embed_images=True, live_text=live_text)
    if pdf:
        render_pdf(
            book.core,
            resources=book.resources,
            live_text=live_text,
        )


def _on_the_command_line(data: bytes, suffix: str, said: Said) -> int:
    """`scenet check` on the bytes as a file: no traceback, and a documented status.

    The findings it printed are read again from `diagnose_file`, which it runs, for `said`.
    """
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"fuzz{suffix}"
        path.write_bytes(data)
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed), contextlib.redirect_stdout(io.StringIO()):
            status = main(["check", "--quiet", str(path)])
        if "Traceback" in printed.getvalue() or status not in (0, 1, 2):
            raise OracleError(f"`scenet check` exited {status}:\n{printed.getvalue()}")
        with contextlib.suppress(OSError):
            said.findings(diagnose_file(path), document=path)
    return status


def _document(data: bytes, suffix: str, said: Said) -> None:
    """A panel, a scene or a script: checked, and compiled and drawn when it checks clean."""
    said.syntax = "script" if suffix == ".script" else "yaml"
    with contextlib.suppress(UnicodeDecodeError):
        said.texts[None] = data.decode("utf-8")
    if _on_the_command_line(data, suffix, said) != 0:
        return
    text = data.decode("utf-8")
    book = scenet.compile(text, syntax="script") if suffix == ".script" else scenet.compile(text)
    said.findings(book.notes)
    _built(book)


def _named(
    document: str,
    files: dict[str, bytes],
    said: Said,
    *,
    pdf: bool = False,
    live_text: bool = False,
) -> bool:
    """A document naming a file it is sent with: checked, then compiled if it checks clean."""
    said.texts[None] = document
    for name, content in files.items():
        with contextlib.suppress(UnicodeDecodeError):
            said.texts[Path(name)] = content.decode("utf-8")
    found = diagnose_source(document, base=files)
    said.findings(found)
    if any(item.level == "error" for item in found):
        return False
    book = scenet.compile(document, base=files)
    said.findings(book.notes)
    _built(book, pdf=pdf, live_text=live_text)
    return True


def panel(data: bytes, said: Said) -> None:
    """A `*.panel.yaml` or `*.scene.yaml` document: YAML, or JSON, which YAML reads."""
    _document(data, ".panel.yaml", said)


def script(data: bytes, said: Said) -> None:
    """A `*.script` comic script."""
    _document(data, ".script", said)


def puppet(data: bytes, said: Said) -> None:
    """A puppet file a cast member names."""
    _named(
        "cast: {pip: {reference: puppets/p.puppet.yaml}}\nscript: [{say: {by: pip, text: Hi.}}]\n",
        {"puppets/p.puppet.yaml": data},
        said,
    )


def contract(data: bytes, said: Said) -> None:
    """An artwork contract, beside the gallery's picture of three figures."""
    _named(
        "setting: {image: art/figures.png}\ncast: {ana: {figure: ana}}\n"
        "script: [{say: {by: ana, text: Hi.}}]\n",
        {
            "art/figures.png": (GALLERY / "art" / "figures.png").read_bytes(),
            "art/figures.art.yaml": data,
        },
        said,
    )


def core(data: bytes, said: Said) -> None:
    """A Panel Core, read back and drawn, as a hand-edited `.core.json` is."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return
    said.texts[None], said.syntax = text, "json"
    render(PanelCore.from_json(text))


def picture(data: bytes, said: Said) -> None:
    """A picture to letter over, drawn into the SVG and the print PDF."""
    document = f"setting: {{image: art/a.png}}\n{_CAST}"
    if _named(document, {"art/a.png": data}, said, pdf=True) and data.startswith(SIGNATURE):
        said.pictures.append(data)


def font(data: bytes, said: Said) -> None:
    """A lettering face, in print as live text too, which subsets it to embed it."""
    _named(
        f"lettering: {{font: fonts/a.ttf}}\n{_CAST}",
        {"fonts/a.ttf": data},
        said,
        pdf=True,
        live_text=True,
    )


#: Each entry point by name: the name of its folder of regressions, and of its seeds.
ENTRY_POINTS: dict[str, Callable[[bytes, Said], None]] = {
    "panel": panel,
    "script": script,
    "puppet": puppet,
    "contract": contract,
    "core": core,
    "picture": picture,
    "font": font,
}


def check(entry: str, data: bytes) -> None:
    """Feed one input to one entry point, and refuse anything the oracle does not allow.

    Args:
        entry: The entry point's name, a key of :data:`ENTRY_POINTS`.
        data: The input.

    Raises:
        OracleError: Scenet raised something other than a `ScenetError`, printed a
            traceback, took longer than :data:`SECONDS` or allocated more than
            :data:`MEMORY`, or said or drew something wrong. Its cause is what was raised,
            if anything.
    """
    said = Said()
    started = time.monotonic()
    tracing = not tracemalloc.is_tracing()
    if tracing:
        tracemalloc.start()
    tracemalloc.reset_peak()
    try:
        ENTRY_POINTS[entry](data, said)
    except ScenetError as exc:
        said.refused(exc)
    except OracleError:
        raise
    except Exception as exc:
        raise OracleError(f"{entry}: {type(exc).__name__}: {exc}") from exc
    finally:
        _, peak = tracemalloc.get_traced_memory()
        if tracing:
            tracemalloc.stop()
    seconds = time.monotonic() - started
    if seconds > SECONDS:
        raise OracleError(f"{entry}: took {seconds:.1f} s, past the {SECONDS:g} s budget")
    if peak > MEMORY:
        raise OracleError(f"{entry}: allocated {peak / 2**20:.0f} MiB, past the budget")
    if why := _wrong(said):
        raise OracleError(f"{entry}: {why}")


#: What each entry point is seeded with: real inputs of its kind, which a mutation bends.
_SEEDS: dict[str, Callable[[], Iterator[Path]]] = {
    "panel": lambda: (
        path
        for path in sorted(GALLERY.iterdir())
        if path.name.endswith((".panel.yaml", ".scene.yaml"))
    ),
    "script": lambda: (path for path in sorted(GALLERY.iterdir()) if path.suffix == ".script"),
    "puppet": lambda: iter(
        [
            GALLERY / "puppets" / "pip.puppet.yaml",
            *sorted(DEFAULT_LIBRARY_PATH.glob("*.puppet.yaml")),
        ]
    ),
    "contract": lambda: iter([GALLERY / "art" / "figures.art.yaml"]),
    "core": lambda: iter(sorted((ROOT / "tests" / "golden" / "core").glob("*.core.json"))[:12]),
    "picture": lambda: iter(
        [
            GALLERY / "art" / "street.png",
            GALLERY / "art" / "harbour.jpg",
            GALLERY / "art" / "figures.png",
        ]
    ),
    "font": lambda: iter([GALLERY / "fonts" / "ComicNeue-Regular.ttf"]),
}


def seeds(entry: str) -> list[bytes]:
    """The real inputs an entry point is seeded with, as bytes."""
    return [path.read_bytes() for path in _SEEDS[entry]()]


def seed(corpus: Path) -> None:
    """Start an empty corpus from every entry point's real inputs, each behind its byte.

    The byte is the entry point's place in the sorted `ENTRY_POINTS`, as the weekly run
    reads it. A corpus already grown is left as it is, and so is a file: a crash being
    minimised or replayed is named where a corpus would be, and is not one (#547).
    """
    if corpus.exists() and (not corpus.is_dir() or any(corpus.iterdir())):
        return
    corpus.mkdir(parents=True, exist_ok=True)
    for index, entry in enumerate(sorted(ENTRY_POINTS)):
        for number, data in enumerate(seeds(entry)):
            (corpus / f"{entry}-{number}").write_bytes(bytes([index]) + data)


def regressions() -> list[tuple[str, Path]]:
    """Every input kept in :data:`REGRESSIONS`, by its entry point."""
    return sorted(
        (folder.name, path)
        for folder in REGRESSIONS.iterdir()
        if folder.is_dir()
        for path in folder.iterdir()
        if path.is_file() and not path.name.startswith(".")
    )
