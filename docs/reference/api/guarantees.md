# Guarantees

What the Python API promises beyond each function's own entry: what stays stable, what is
deterministic, what is safe to share between threads, and which files a compile reads.
The performance section gives indicative timings. For input from someone you do not trust,
see the [security model](../../explanation/security_model.md).

## Stability

Every name in `scenet.__all__` is public. Each one's entry gives the release it appeared in.

- **Public names follow semantic versioning.** Below 1.0, as the
  [CHANGELOG](https://github.com/creatoan/scenet/blob/main/CHANGELOG.md) says, a minor release
  may change one. When it does, the CHANGELOG says how.
- **Internal names are outside semantic versioning.** That means every name outside
  `__all__`, including the whole of a module such as `scenet.solve.balloons`. A minor release
  may rename, move or remove one without notice. They are documented, by module, under
  [Internals](index.md#internals).
- **The Panel Core types are returned, not exported.** `CoreActor`, `CoreBalloon`, `CoreFrame`
  and the rest are imported from `scenet.core`. Their fields are the Panel Core format's, which
  changes only as [the format](../panel_core.md) says: a minor version adds fields a reader may
  leave out, a field an old document lacks reads as its default, and anything else bumps the
  major of `CORE_FORMAT_VERSION`.
- **An error keeps its class, and its built-in base.** `except ScenetError` catches every
  error a public function raises for bad input, a bad file or a call it cannot honour, and
  `except ValueError` keeps catching what it caught. See {py:mod}`scenet.errors` for the
  exceptions: a model you build yourself raises pydantic's `ValidationError`.

## Determinism

**The same input gives byte-identical output.** The same document, puppets and fonts, compiled
with the same release of Scenet and dependency versions inside the ranges it declares, as
PyPI's wheels or Pyodide's builds of them, give the same Panel Core, SVG and PDF on every
platform and every run:

```python
import scenet
from scenet import render

source = "cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: Same.}}]"
first, second = scenet.compile_panel(source), scenet.compile_panel(source)
assert first.core.to_json() == second.core.to_json()
assert render(first.core) == render(second.core)
```

Several things are never read: the clock, unseeded randomness, the order of a set, the
working directory, or a font installed on the machine. No absolute path reaches any output. Nor does a file name: a font is named by its own `name` table, or, with none, by the first twelve characters of the digest of its bytes, so the same font has the same family whichever document or earlier compile it came through.

Every choice among candidate places -- for a balloon, a caption, a sound effect, a line break --
compares costs with a margin: a candidate replaces the best so far only if it is cheaper by
more than 10⁻⁹. A symmetric panel ties two places in theory, and maths libraries differ in the
last digit, so a tie goes to the candidate tried first, whatever the digit: for a balloon, the
side of its speaker that reading starts from. What is quantised is the comparison of costs.
Which candidates are legal at all -- a sound effect inside the frame, clear of every face and
of every other sound effect -- is decided first, by the geometry's own tests, and those are
not.

What is compared with the golden files, byte for byte, on every pull request:

| Platform | Python | Dependencies |
|---|---|---|
| Linux | 3.12, 3.13, 3.14 | Those `uv.lock` pins |
| Windows | 3.14 | Those `uv.lock` pins |
| Linux | 3.12 | Each one's floor |
| Linux | 3.14 | The newest each one's ceiling admits |
| Pyodide, in Node | 3.14 | The builds Pyodide ships, as the playground runs them |

**The ranges are closed.** Each runtime dependency in `pyproject.toml` has a floor and a ceiling.
A version past either may write other bytes: fontTools 4.69 subsets fonts differently from
4.68, so a PDF lettered in its embedded faces changes. The ceiling is the next minor after the
version the goldens were generated with, and is raised on purpose, with the goldens. The floor
is the build the playground's Pyodide ships. CI compiles three points of each range, not every
version inside it: **a difference found inside a range is a bug**, closed by narrowing the
range to exclude it.

Determinism does not cover:

- **Another release.** A release may move a balloon. The CHANGELOG says when layout changes,
  and the golden files in the repository show by how much.
- **A dependency outside its range.** An environment that forces one past a ceiling, or below a
  floor, is outside the promise, whatever the output looks like.
- **Another build of a dependency.** A version number does not fix the native code it runs on:
  shapely 2.1.2 from conda-forge or a Linux distribution links that distribution's GEOS, which
  is one of the libraries whose last digits differ. The promise is made of PyPI's wheels and of
  Pyodide's builds.
- **Pixels.** Two SVG renderers may rasterise the same file differently. What is promised is
  the file. Lettering is drawn as glyph outlines by default so that no renderer chooses a font.
- **Another puppet or font.** These are inputs like the document. A puppet file or a font with
  different bytes is a different input. The shipped faces are files of the `scenet` package
  itself, so one release letters in the same faces everywhere, and Panel Core names every face
  it was measured in by the digest of its file: a renderer refuses a Core in a face it does not
  hold, including a shipped face of another release.

## Threads and caches

A compile keeps no global state between calls, except the caches below. Each is shared by
every thread in the process:

| Cache | What it holds | Bounded | Safe to share |
|---|---|---|---|
| `load_metrics`, an `lru_cache` in `scenet.solve.text` | The shipped fonts, parsed | 8 entries | Yes. Each entry is read only, apart from the cache inside it (below) |
| `_composed` and `_document_end`, `lru_cache`s in `scenet.frontends.positions` | The texts a fault was last placed in, a document or a file it names, and where each value is in them, so that a document is read once however many findings it has | 2 texts each (`scenet.frontends.positions.TEXTS_KEPT`), a document and the file it names that is wrong. A text takes up to 250 times its size: about 2 GiB for one of 8 MiB, the most a document may be | Yes. What is kept is only read; two threads that miss together each read the text, and find the same |
| `_BY_CONTENT` in `scenet.lettering` | The fonts read lately, parsed, by the digest of their bytes: those documents declared, those read by `Font.from_bytes`, and those a renderer was handed in `resources=`. A renderer called again on the same Core parses no font again | 32 entries, the one used longest ago let go first (`scenet.lettering.FONT_CACHE_ENTRIES`); a face let go and read again is the same font, measured alike. A message about a face names it as it was first read, while it stays: the path a document wrote, or its family and style when `Font.from_bytes` read it | Yes. Two threads that miss together each parse the font, and one entry wins. Both are the same font |
| Inside each parsed font | Its character map, read when the font is, and, on first use, glyph outlines, the glyphs it has and the kerning of pairs of them | Yes. A font whose character maps list more than 500,000 entries is refused; outlines and glyphs are at most the font's own; kerned pairs at most 16,384 (`scenet.solve.text.MAX_KERNED_PAIRS`), after which a pair is looked up each time | Yes: what is read from a font on first use is read by one thread at a time, each font on its own, and after that it is only looked up |
| `_remembered` in `scenet.assets.artwork` | The artwork contracts checked lately, or what is wrong with one, by the digest of their bytes, so that a scene checks a picture's contract once and not once a panel. The file itself is read each time | 8 entries, the one used longest ago let go first (`scenet.assets.artwork.REMEMBERED_CONTRACTS`); none with more than 100,000 characters of figures' names, or of a message and the keys that lead to it (`REMEMBERED_CHARACTERS`). The contract with the most corners takes about 12 MiB | Yes. Two threads that miss together each check the contract, and both find the same |
| The PDF writer's and the turbulence `lru_cache`s, in `scenet.emit` | Fonts subset for print, and noise fields | 32 to 64 entries | Yes |

Some things are not cached, or not shared:

- **{py:func}`~scenet.assets.contract.default_library` caches nothing.** It reads the shipped
  puppet files again on every call. A program that compiles many panels should call it once,
  and pass the library to each compile as `library=`.
- **The set of files a compile read** is collected in a `ContextVar` in `scenet.paths`. Each
  thread, and each `asyncio` task, collects its own, so two compiles running at once never mix
  up their dependencies.

**So compiles may run in parallel threads.** Under CPython's GIL they take turns. For real
parallelism, use processes. Start them with the `spawn` or `forkserver` method, or fork them
while no other thread is compiling: a child forked while a thread is reading a font inherits
the read half done, and may wait for it for ever. A server compiling documents from many users holds at most 32
of the fonts they declare at once.

## Which files a compile reads

A document can name files beside it: a lettering font, a picture to letter over and its artwork contract, a puppet file. Where they are read from depends on `base=`, and on the function, and every one must stay inside the **root**:

| You pass | A file the document names is read from | It must stay inside |
|---|---|---|
| A path: `scenet.compile(Path(...))`, or `path=` with a text | The document's folder | `root=`; else the nearest folder at or above the document's that holds a `scenet.toml`; else the document's folder |
| `base=Path(...)` | That folder | `root=`, or else that folder |
| `base={"fonts/a.ttf": b"..."}`, a mapping | That mapping, and never the disk | The mapping |
| Text, with neither | Nowhere: a document that names a file is refused | — |

A path that a document writes is relative: not absolute, without a backslash or a control character, and **it may not leave the root**. `../fonts/a.ttf` is read only when the root holds the folder above the document, and a symbolic link is followed only to a file inside it. A path that leaves is refused under the rule of the file it names (`font-file`, say), before anything outside the root is opened, so the refusal says nothing of what is there. Only a regular file is read: a folder, a device or a pipe is refused. A `root=` that does not hold the document is refused too.

`scenet build`, `scenet check` and `scenet build --watch` take `--root DIR`. To share a folder of fonts or puppets between documents, put an empty `scenet.toml` at the top of the project, or pass `--root` that folder; `--root /` reads anything your account can, as 0.13 did. A `scenet.toml` holds nothing yet: a key in it is refused, kept for a later version.

Each file is read up to a bound, and one larger is refused by its size before it is read: 8 MiB for a document, a puppet file or an artwork contract, 128 MiB for a picture, 64 MiB for a font. The bounds are {py:mod}`scenet.limits`. A PNG whose header gives a colour type and bit depth PNG does not define is refused under `image-file`. A PNG's image data is inflated as the picture is read, a piece at a time, counted and dropped, so the inflated picture is never held: data cut short of the size its header gives, data zlib cannot read, or a row filtered by anything but PNG's filters 0 to 4 is refused, under `image-file` where the document names the picture. It is inflated no further than that size, nor past 160 MiB, beyond which it is not looked at; data longer than the size is accepted. Neither the zlib check value (Adler-32) at the end of the data nor a chunk's CRC is compared: a picture with every byte there is accepted whatever they say. Print asks the same of a picture it carries as its own data, and one picture is inflated once for both, what was found being remembered for 64 pictures, as is whether a JPEG has its end marker. A PNG that print has to inflate to carry (one with alpha, a palette with transparency, or an interlaced one) is inflated in the same way, as far as the size its header gives and no further, so longer data is accepted there too. Its header is read first: one whose data would inflate past 160 MiB is refused before print inflates any of it, and so is one print decodes itself (an interlaced one, or a palette with transparency) whose decoded samples, colour and alpha, each row counted as six bytes, would be past 16 MiB, which a palette picture of one bit a pixel with transparency reaches with image data a thirty-second as large. A PNG with more than one IHDR chunk, or one that is not first, is refused too. From print each is a `RenderError`, and the size ones say how to save the picture instead. The 160 MiB and the 16 MiB ceilings are fixed in the product, not in `Limits`.

Nothing decodes a JPEG, and its header does not say how long its data is, so only the end marker (the bytes `FF D9`, after the segments before it) is looked for: a JPEG without it, as a file cut short is, is refused under `image-file` and by print. A JPEG that lacks nothing but the marker is refused too, although some readers draw it whole: others do not, Chromium leaving the last rows of a baseline one unpainted and Pillow refusing most. A JPEG that lost or damaged data and still ends with the marker is accepted, and what comes after the marker is not looked at.

**To compile documents you do not trust, pass their files as a mapping**, or pass `root=` a folder that holds nothing but theirs; do not rely on the default root, which a `scenet.toml` above their folder widens. A mapping is how `scenet mcp` and the playground are sent files. The playground never reads a folder; `scenet mcp` reads a folder only when it was started with `--root`, and that folder is then the root. A picture's bytes reach the SVG from `resources=` with `embed_images=True`, and the PDF; no message quotes the contents of a file the document names.

Every read file is recorded, and `scenet.compile(..., dependencies=set())` hands you the set; `scenet build --watch` rebuilds when one changes, or when a `scenet.toml` does.

## Performance

These timings are indicative measurements on one core of a 2020s laptop. Hardware,
the document and the state of the caches affect how long each operation takes.

| Work | Time |
|---|---|
| Importing `scenet` | Under a second: no optional extra is imported |
| Compiling a two-actor panel with one balloon | About 40 ms |
| Rendering it to SVG | About 7 ms |
| Compiling a five-panel page | About 0.1 s |

The first compile in a process is slower, because the shipped fonts and puppets are read. How
long a compile takes is driven by the balloon placement, which tries a fixed set of candidate
positions for each balloon. A panel with many lines of dialogue takes longer. A panel whose
balloons do not fit fails with `BalloonPlacementError`; it never searches without end.

What a document can ask for is bounded too: every size, count and length in the language has a
limit, listed in [the language's limits](../language/limits.md), and a document past one is the
finding `limit` before anything is compiled. `scenet.limits.Limits` holds them; a host may pass a
tighter one to `scenet.mcp.build_server(limits=...)`.

A font is bounded in what it expands to as well as in its bytes: a glyph of more than 16 384
points and parts, or nested more than 64 deep, a contour of more than 3 000 points, and probed or
embedded letters that add up to more than 8 000 000, are refused under `font-file`. See
[what a font may expand to](../language/limits.md#what-a-font-may-expand-to).
