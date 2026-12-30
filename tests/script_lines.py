"""What the script frontend made of each line of a comic script (#358).

A line's class is read from what it changed: the panel, the event or the directive it added,
the speech it joined, the label it left waiting. Nothing in the frontend says a class of its
own, so a line that changed nothing cannot claim one: it is `lost`.

The corpus in `tests/script_corpus/` holds scripts with the class each of their lines is to
have, one line a row, `class | the line`. `+ rule` after a class is the note the line gets.
"""

from pathlib import Path

from scenet.frontends.script_front import (
    ASIDE,
    CONTINUES,
    EXTENSION_DIRECTIVE,
    HORIZONTAL_RULE,
    _cue_words,
    _folded,
    _panel_casts,
    _Reader,
    _split_front_matter,
    normalise_text,
)

CORPUS = Path(__file__).parent / "script_corpus"

#: Every class a line may have, and what it says the line is.
CLASSES = {
    "front matter": "YAML, between the fences",
    "blank": "nothing, or a Markdown rule: it ends a speech",
    "page": "a PAGE heading",
    "panel": "a PANEL heading, with its description or without",
    "page and panel": "both headings on one line",
    "directive": "a key of the panel, or the page's `@tiers:`",
    "extension": "a tool's own `@x-` line",
    "cue": "a speaker, whose line is under it",
    "speech": "a speaker and their line",
    "caption label": "a caption, whose text is under it",
    "caption": "a caption and its text",
    "sound label": "a sound effect, whose sound is under it",
    "sound": "a sound effect and its sound",
    "delivery": "a parenthetical under a cue that says how its line is lettered",
    "aside": "a parenthetical for the artist, or a pause, or `(CONT'D)`: nothing is lettered for "
    "it, unless it is all that is said",
    "silence": "`NO COPY`: nothing is lettered in the panel, on purpose",
    "text": "what the label above it was waiting for",
    "more text": "a line wrapped onto the speech or the caption above it",
    "description": "prose in a panel",
    "title page": "prose before the first heading",
    "page note": "prose between a PAGE heading and its first panel",
}

_WAITING = {"say": "cue", "caption": "caption label", "sfx": "sound label"}
_WHOLE = {"say": "speech", "caption": "caption", "sfx": "sound"}


def classes(script: str) -> list[tuple[str, str]]:
    """Each line of a script with its class, and the rule of its note if it has one."""
    text = normalise_text(script)
    front, body, offset = _split_front_matter(text, None)
    reader = _Reader(None, frozenset(front.get("cast", {})), _panel_casts(body))
    found = ["front matter"] * offset
    lines = body.split("\n")
    for number, raw in enumerate(lines, start=offset + 1):
        found.append(_class_of(reader, raw.strip(), number))
    reader.end_of_item()
    reader.end_of_page()
    for note in reader.reading().notes:
        found[note.line - 1] += f" + {note.rule}"
    written = text.split("\n")
    if written[-1] == "":
        written.pop()
        found.pop()
    return list(zip(found, written, strict=True))


def _class_of(reader: _Reader, line: str, number: int) -> str:
    """The class of the next line, from what reading it changes."""
    panels, pages, waiting = len(reader.drafts), len(reader.pages), reader.pending
    before, noted = _state(reader), len(reader.notes.made)
    reader.line(line, number)
    after = _state(reader)
    if not line or HORIZONTAL_RULE.match(line):
        return "blank"
    if EXTENSION_DIRECTIVE.match(line) and before == after:
        return "extension"
    if len(reader.drafts) > panels:
        return "page and panel" if len(reader.pages) > pages else "panel"
    if len(reader.pages) > pages:
        return "page"
    name = _inside(reader, waiting, [name for name in after if after[name] != before[name]], number)
    if name == "lost" and ASIDE.match(line):
        words = [word for group in _cue_words(line) for word in group]
        on_the_line = [note.rule for note in reader.notes.made[noted:] if note.line == number]
        if "unread-parenthetical" in on_the_line or {_folded(word) for word in words} <= CONTINUES:
            return "aside"
    return name


def _inside(reader: _Reader, waited: object, changed: list[str], number: int) -> str:
    """The class of a line that is no heading, from what it changed."""
    if "directives" in changed:
        return "directive"
    if "events" in changed and reader.current is not None:
        verb = next(iter(reader.current.events[-1]))
        return _WHOLE[verb] if reader.current.event_lines[-1] == number else "text"
    if reader.pending is not None and reader.pending is not waited:
        return _WAITING[reader.pending.verb]
    return next((name for name in _SAID if name in changed), "lost")


_SAID = ("silence", "delivery", "aside", "more text", "description", "title page", "page note")


def _state(reader: _Reader) -> dict[str, object]:
    """What reading a line may change, less the headings and the labels."""
    current = reader.current
    writing = reader.writing
    return {
        "directives": (
            len(current.directive_lines) if current is not None else 0,
            reader.pages[-1].tiers if reader.pages else None,
        ),
        "events": len(current.events) if current is not None else 0,
        "more text": writing["text"] if writing is not None else None,
        "delivery": tuple(reader.pending.words or ()) if reader.pending is not None else (),
        "aside": len(reader.held),
        "silence": len(current.silent) if current is not None else 0,
        "description": len(current.description) if current is not None else 0,
        "title page": len(reader.title_page),
        "page note": sum(len(lines) for lines in reader.page_notes.values()),
    }


def read_corpus(path: Path) -> list[tuple[str, str]]:
    """The rows of a corpus file: the class each line is to have, and the line."""
    rows = path.read_text(encoding="utf-8").splitlines()
    pairs = [row.partition("|") for row in rows]
    return [(name.strip(), line.removeprefix(" ")) for name, _, line in pairs]


def as_corpus(rows: list[tuple[str, str]]) -> str:
    """Rows as a corpus file holds them, the bars in one column."""
    width = max(len(name) for name, _ in rows)
    return "".join(f"{name:<{width}} | {line}".rstrip() + "\n" for name, line in rows)
