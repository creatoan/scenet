# Install Scenet

## Requirements

Python **3.12 or newer**. No system libraries, no fonts to install, no configuration.

The 3.12 floor is not arbitrary — see [why 3.12](../explanation/design_decisions.md#the-floor-is-python-312-so-forward-references-are-quoted) if
you are curious, but the short version is that a bug only reproducible on older Pythons
made it worth testing against them.

## As a tool

To use the `scenet` command without adding it to a project:

```bash
uv tool install scenet
```

or

```bash
pipx install scenet
```

Either puts `scenet` on your PATH in its own isolated environment.

## As a library

```bash
uv add scenet
```

or

```bash
pip install scenet
```

## Extras

Two features need a package the plain install leaves out. Ask for it as an extra, in square
brackets, with any of the commands above:

| Extra | Adds | For |
|---|---|---|
| `mcp` | the `mcp` package | [`scenet mcp`](../reference/mcp.md), which serves the compiler to a model or an agent. Without it, the command says so and exits 2 |
| `watch` | `watchfiles` | [`scenet build --watch`](../reference/cli.md#scenet-build), which rebuilds on every save. Without it, `--watch` still works, by polling |

```bash
uv tool install "scenet[mcp,watch]"
```

or, in a project:

```bash
uv add "scenet[watch]"
```

The quotation marks keep a shell from reading the brackets as a pattern.

## Verify

```bash
scenet --version
```

And from Python:

```python
import scenet

assert scenet.__version__
assert "compile" in scenet.__all__
```

## Types

Scenet ships a `py.typed` marker, so mypy, pyright, ty and basedpyright all read its
annotations directly from the installed package. There is no separate stubs package to
install and nothing to configure.

```python
import scenet
from scenet import CompileResult

result: CompileResult = scenet.compile_panel("cast: {a: {reference: alice}}")
assert result.core.actors[0].id == "a"
```

## What gets installed with it

Scenet has six runtime dependencies, all under permissive licenses, all checked by a
CI gate that fails if any dependency ever changes to a license outside the allowed set:

| Dependency | What for |
|---|---|
| `pydantic` | Validating the scene graph, and generating the JSON Schema |
| `pyyaml` | The YAML surface syntax |
| `kiwisolver` | The Cassowary constraint solver behind actor placement |
| `shapely` | Polygon intersection for the balloon occlusion cost |
| `fonttools` | Reading real font metrics, and extracting glyph outlines |
| `numpy` | A transitive requirement of shapely |

None of them supplies the lettering faces. Determinism requires that text measures identically
everywhere, and a system font lookup cannot promise that, nor can a font package that may publish
other glyphs: so the faces are files of Scenet's own package, Comic Neue for the text,
Bangers for sound effects and Source Sans Pro, the text face up to 0.17, for the Panel Cores that name
it, each with its licence beside it. They are under the SIL Open Font
License, whose notice must travel with redistribution; see `THIRD_PARTY_NOTICES.md`.

## Without installing anything

The [playground](https://creatoan.github.io/scenet/playground/) runs the same compiler in
your browser under WebAssembly; [Use the playground](use_the_playground.md) says what it can do,
and why it cannot drift from what the command line does.
