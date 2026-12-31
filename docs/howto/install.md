# Install Scenet

## Requirements

You need Python **3.12 or newer**. There are no system libraries or fonts to install, and nothing to
configure. Scenet does not support older versions of Python: see
[why 3.12](../explanation/design_decisions.md#the-floor-is-python-312-so-forward-references-are-quoted).

To try Scenet before you install it, open the
[playground](https://creatoan.github.io/scenet/playground/) in your browser.

## As a tool

Choose this if you want to run the `scenet` command in a terminal:

```bash
uv tool install scenet
```

or

```bash
pipx install scenet
```

Both make the `scenet` command available everywhere, and keep it apart from your other Python
packages.

## As a library

Choose this if you want to use Scenet in a Python program of your own:

```bash
uv add scenet
```

or

```bash
pip install scenet
```

## Extras

Two features need an additional package, which is not installed by default. To install it, add the
name of the extra in square brackets to any of the commands above:

| Extra | Adds | For |
|---|---|---|
| `mcp` | the `mcp` package | [`scenet mcp`](../reference/mcp.md), which lets a language model or an AI agent use Scenet. Without the package, the command says that it is missing and exits with code 2 |
| `watch` | `watchfiles` | [`scenet build --watch`](../reference/cli.md#scenet-build), which builds the picture again each time you save the file. Without the package, `--watch` still works, by looking at the file at regular intervals |

```bash
uv tool install "scenet[mcp,watch]"
```

or, in a project:

```bash
uv add "scenet[watch]"
```

Keep the quotation marks: without them, some shells give the brackets a meaning of their own.

## Check that it works

In a terminal:

```bash
scenet --version
```

Or from Python:

```python
import scenet

assert scenet.__version__
assert "compile" in scenet.__all__
```

## Types

If you check the types in your program with mypy, pyright, ty or basedpyright, they find Scenet's
types in the installed package. There is nothing else to install or configure.

```python
import scenet
from scenet import CompileResult

result: CompileResult = scenet.compile_panel("cast: {a: {reference: alice}}")
assert result.core.actors[0].id == "a"
```

## What gets installed with it

Scenet uses six other packages, which are installed with it. All of them have permissive licences.
An automatic check on every change to Scenet fails if one of them moves to a licence that is not on
the allowed list.

| Dependency | What for |
|---|---|
| `pydantic` | Checking your file for mistakes, and generating the JSON Schema that editors use |
| `pyyaml` | Reading YAML |
| `kiwisolver` | Working out where the characters stand |
| `shapely` | Measuring how much of a character a balloon would cover |
| `fonttools` | Measuring text in its font, and drawing its letters as shapes |
| `numpy` | Needed by shapely |

The fonts come with Scenet itself. If Scenet used the fonts on your computer, the same file could
give different pictures on two machines. It includes three:

- Comic Neue, for the text.
- Bangers, for sound effects.
- Source Sans Pro, which was the font for the text up to version 0.17. Layouts saved by those versions
  still need it.

The fonts are under the SIL Open Font License, and each has its licence beside it. If you pass the
fonts on to others, you must include that licence: see `THIRD_PARTY_NOTICES.md`.

## Without installing anything

The [playground](https://creatoan.github.io/scenet/playground/) runs Scenet in your
browser, and gives the same pictures as the command line. [Use the playground](use_the_playground.md)
explains what it can do.
