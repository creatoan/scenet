# Errors and notes

When you compile a document, one of three things happens:

- The document compiles.
- The document compiles, but the compiler had to do something that the document did not ask for.
  It tells you in a **note**.
- The document cannot be compiled, and Scenet raises an exception.

In this chapter, your program handles all three. It recognises errors by their class and by the
name of the rule. It never looks at the words of a message, because a later release may change
them.

## What you will build

First, you write a function that tells the user where a problem comes from: the document, the
layout or a missing character. Then you find the line and the column of each mistake in a
document. At the end, you read the notes of a panel, and decide which ones your program does not
accept.

## The `ScenetError` tree

Every error that Scenet raises on purpose is a
[`ScenetError`](../../reference/api/public/errors.md). So `except ScenetError` catches every
problem with a document, a layout, a file or a call to a renderer. It does not hide the bugs of
your own program. `ScenetError` has more precise classes under it, and this script prints them
all:

```python
import scenet
from scenet import ScenetError


def show(kind: type, depth: int = 0) -> None:
    print("  " * depth + kind.__name__)
    for child in sorted(kind.__subclasses__(), key=lambda child: child.__name__):
        if child.__name__ in scenet.__all__:
            show(child, depth + 1)


show(ScenetError)
```

```text
ScenetError
  AssetError
    MalformedAssetError
    UnknownExpressionError
    UnknownPoseError
    UnknownPuppetError
  FileReadError
    MissingFileError
  LimitsError
  RenderError
  RuleViolationError
  SolverError
    BalloonPlacementError
    LayoutError
    SfxPlacementError
  SourceError
    CompositionError
    CoreSyntaxError
    PanelSyntaxError
      ScriptSyntaxError
  UnknownActorError
```

The classes in the middle tell you where the problem comes from:

- A [`SourceError`](../../reference/api/public/errors.md) means that the document has a mistake:
  something is misspelled, missing or badly formed. The person who wrote the document has to
  correct it.
- A [`SolverError`](../../reference/api/public/errors.md) means that the document is correct, but
  there is no room for everything. For example, a balloon has nowhere to go. The author has to
  change the panel, perhaps with less text.
- An [`AssetError`](../../reference/api/public/errors.md) means that a character, a pose or an
  expression does not exist, or that a character file or a font file is not valid.
- A [`FileReadError`](../../reference/api/public/errors.md) means that Scenet cannot read a file
  that your program named.
- A [`RenderError`](../../reference/api/public/errors.md) means that you called a renderer without
  something it needs.

```python
import scenet
from scenet import AssetError, ScenetError, SolverError, SourceError


def whose_fault(text: str) -> str:
    try:
        scenet.compile_panel(text)
    except SourceError as exc:
        return f"the document's: {type(exc).__name__}"
    except SolverError as exc:
        return f"the layout's: {type(exc).__name__}"
    except AssetError as exc:
        return f"a character's: {type(exc).__name__}"
    except ScenetError as exc:
        return f"something else: {type(exc).__name__}"
    return "nobody's: it compiled"


print(whose_fault("panel: {size: [0, 600]}"))
print(whose_fault("cast: {a: {reference: alice}}\nscript: [{say: {by: b, text: Hi.}}]"))
print(whose_fault("cast: {a: {reference: nobody}}"))
print(
    whose_fault(
        "lettering: {size: 400}\ncast: {a: {reference: alice}}\n"
        "script: [{say: {by: a, text: Hello.}}]"
    )
)
print(whose_fault("cast: {a: {reference: alice}}"))
```

```text
the document's: PanelSyntaxError
the document's: PanelSyntaxError
a character's: UnknownPuppetError
the layout's: BalloonPlacementError
nobody's: it compiled
```

Each of these errors is also one of Python's own exceptions. A `SourceError` is a `ValueError`, an
`UnknownPuppetError` is a `KeyError`, and a `MissingFileError` is a `FileNotFoundError`. So code
that already catches those exceptions still works:

```python
from pathlib import Path

import scenet
from scenet import MissingFileError

try:
    scenet.compile_panel("cast: {a: {reference: nobody}}")
except KeyError as exc:
    print(type(exc).__name__, "is a KeyError")

try:
    scenet.compile_panel(Path("no-such.panel.yaml"))
except FileNotFoundError as exc:
    print(isinstance(exc, MissingFileError), exc.filename)
```

```text
UnknownPuppetError is a KeyError
True no-such.panel.yaml
```

There is one exception to this. If you build a `PanelIR(...)` yourself and a value is wrong, you
get a `ValidationError` from pydantic, not a `ScenetError`. In [the
reference](../../reference/api/index.md), the page of each function lists the errors it can raise.

## Where the fault is

A [`PanelSyntaxError`](../../reference/api/public/errors.md) does not only have a message. It also
has attributes that your program can use:

- `rule` is the name of the rule that was broken, the same name that `scenet check` reports.
- `loc` is the path to the wrong value in the document.
- `detail` is the message without the name of the file.

For a comic script, the error is a [`ScriptSyntaxError`](../../reference/api/public/errors.md),
which also has the `line`:

```python
import scenet
from scenet import PanelSyntaxError, ScriptSyntaxError

try:
    scenet.compile_panel("cast: {a: {reference: alice}}\nscript: [{say: {by: b, text: Hi.}}]")
except PanelSyntaxError as exc:
    print(exc.rule, exc.loc)

try:
    scenet.compile("PANEL 1\n@shot: wide_screen\nSomeone, somewhere.\n", syntax="script")
except ScriptSyntaxError as exc:
    print("line", exc.line, exc.rule)
```

```text
unknown-actor ('script', 0, 'say', 'by')
line 2 invalid-field
```

One exception can report several mistakes. The compiler checks a document in several steps. All
the mistakes found in one step are in `exc.findings`, and `exc.rule` and `exc.loc` describe the
first of them:

```python
import scenet
from scenet import PanelSyntaxError

try:
    scenet.compile("camera: {shot: wide}\ncast: {alice: {reference: alice, at: middle}}")
except PanelSyntaxError as exc:
    for finding in exc.findings:
        print(finding.rule, ".".join(str(step) for step in finding.path))
```

```text
invalid-field camera.shot
invalid-field cast.alice.at
```

But the compiler stops at the first step that fails. You will not see the mistakes of a later
step, or of a later panel, until you correct these and compile again.

To find all the mistakes at once, call [`scenet.check`](../../reference/api/public/check.md). It
checks the document as the command `scenet check` does. It does not raise an error for a mistake.
It returns a list with one [`Diagnostic`](../../reference/api/public/Diagnostic.md) for each, with
the line and the column. Like `scenet.compile`, it accepts text or a `Path`:

```python
import scenet
from scenet.diagnostics import help_uri

text = """panel: {size: [900, 600]}
camera: {shot: very_wide}
cast:
  alice: {reference: alice, at: middle}
"""

for finding in scenet.check(text):
    assert finding.region is not None
    start = finding.region.start
    where = ".".join(str(step) for step in finding.path)
    print(f"{start.line}:{start.column}", finding.level, finding.rule, where)
    assert help_uri(finding.rule).endswith(f"/reference/diagnostics.html#{finding.rule}")
```

```text
2:16 error invalid-field camera.shot
4:33 error invalid-field cast.alice.at
```

Lines and columns are counted from 1.
[`help_uri`](../../reference/api/errors.md#scenetdiagnostics) gives the web address of a rule in
[the list of messages](../../reference/diagnostics.md), for the version of Scenet that you have
installed. That page explains why the problem happens and how to fix it. You can show this link to
the users of your program.

## Notes, matched by their codes

A note is not an error: the panel was compiled. The note tells you that the compiler did something
that the document did not ask for. For example, the camera stepped back so that everybody fits, or
a tail had to bend to go around a face.

The notes are in the [`notes`](../../reference/api/public/CompileResult.md) of the result. Each
one is a [`Diagnostic`](../../reference/api/public/Diagnostic.md), like the results of
`scenet.check`, and its `level` is `note`. Use its `rule` to recognise it, because this name never
changes from one release to the next. Its `message` may change. Save this as `behind.panel.yaml`:

```{code-block} yaml
:caption: behind.panel.yaml

panel: {size: [900, 600]}
camera: {shot: medium_close_up}
cast:
  bob: {reference: bob, at: center}
script:
  - say: {by: carol, text: "Behind you!", off_panel: left, prefer: top_right}
```

```python
from pathlib import Path

import scenet

result = scenet.compile_panel(Path("behind.panel.yaml"))
for note in result.notes:
    print(note.rule, "--", note.message)

if any(note.rule == "curved-tail" for note in result.notes):
    print("a tail bends: worth a second look")
```

```text
curved-tail -- balloon b0 needed a curved tail to clear a face
a tail bends: worth a second look
```

You decide which notes matter to your program. If it publishes comics, it could refuse a panel in
which the mouth of a speaker is cut off, but accept a tail that bends. If it only makes drafts, it
could accept both. `COMPILE_NOTES` contains the names of all the notes that the compiler can give:

```python
from pathlib import Path

import scenet
from scenet.diagnostics import COMPILE_NOTES

REFUSED = {"cropped-mouth", "cropped-marks", "inset-covers-face"}
assert REFUSED <= set(COMPILE_NOTES)

result = scenet.compile_panel(Path("behind.panel.yaml"))
refused = [note.rule for note in result.notes if note.rule in REFUSED]
print("refused" if refused else "accepted", sorted(COMPILE_NOTES))
```

```text
accepted ['bold-italic-stand-in', 'camera-retreated', 'cropped-feet', 'cropped-marks', 'cropped-mouth', 'crowded-lettering', 'curved-tail', 'inset-covers-face', 'italic-stand-in', 'slant-cuts-face']
```

In a [`Book`](../../reference/api/public/Book.md), the result of each panel has its own notes.
`book.notes` has the notes about reading the document itself. They are all of the same type, so
one function can print them all. Each note says where it comes from:

- `note.panel` is the name of the panel. It is `None` if the document is a single panel.
- `note.source` is the file. It is `None` if you compiled text and gave no `path=`.

## What you learned

- **Catch `ScenetError`** to handle every problem with a document, a layout, a file or a renderer.
  Catch `SourceError`, `SolverError` or `AssetError` to tell your user where the problem comes
  from. Python's own exceptions, such as `ValueError`, also work.
- **An error says where the mistake is**, with `rule`, `loc` and `detail`, and with `line` for a
  comic script. `scenet.check` finds all the mistakes at once, with their lines and columns.
- **A note means that the panel was compiled**, but that you should know something about it.
  Recognise a note by its `rule`, never by its message.

## Where to go next

- [Bring your own](bring_your_own.md) shows how to use your own characters, fonts, pictures and
  files.
- [The list of messages](../../reference/diagnostics.md) has an entry for every rule and every
  note, with an example of the problem and the same example corrected.
- [The errors page](../../reference/api/public/errors.md) of the reference describes every error.
  [What Scenet tells you](../what_scenet_tells_you.md) explains the same messages for authors.
