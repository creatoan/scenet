# MCP server

`scenet mcp` serves the compiler over the [Model Context Protocol](https://modelcontextprotocol.io/),
targeting revision [2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28). It is
the one way of driving Scenet from a model that closes the loop: the model writes a document,
validates it, reads findings that name the rule, the line and the fix, corrects its own output,
and renders it — with no person copying error text from a terminal into a chat window.

Starting it, transports and exit status are in the [command-line reference](cli.md#scenet-mcp);
connecting a client is in [driving Scenet from a model](../howto/drive_from_a_model.md). This
page is the tools.

## Tools

Five, deliberately, and a sixth, `build`, only when the server was started with `--output`. Each
extra tool is more for a model to read before it can choose one.

| Tool | Takes | Returns |
|---|---|---|
| `get_spec` | `section`, `heading`, `search` (all optional) | The spec pack, one part, one heading or one search at a time, as Markdown; a long part or heading answers with its contents |
| `list_puppets` | `files`, and with `--root` `paths` and `folder` (all optional) | Every shipped character, then every puppet file sent, with each pose and expression it declares |
| `validate` | `source`, `syntax`, `deep`, `files`, and with `--root` `folder` | `{valid, findings}`, every finding at once; `valid` when none is an error |
| `compile` | `source`, `syntax`, `files`, `detail`, `panels`, `pages`, and with `--root` `folder` | Each panel's size, actors' and balloons' boxes and notes, then each page's frames; with `detail: full`, each [Panel Core](panel_core.md) and [Page Core](panel_core.md#page-core) too |
| `render` | `source`, `syntax`, `live_text`, `aria`, `files`, `mono`, `conditioning`, `panels`, `pages`, and with `--root` `folder` | What was rendered, as data, then one SVG per panel asked for, then one per page, then each panel's exports for image models when asked |
| `build` | `source`, `name`, `syntax`, `files`, `pdf`, `strip`, `core`, `conditioning`, `live_text`, `mono`, `aria`, `embed_images`, and with `--root` `folder` | Each file written into the output folder: its path, `file://` URI, media type, size and SHA-256, never its contents; then the notes. Listed only with `--output` |

The five are annotated **read-only, idempotent and closed-world**: none writes a file, reaches
the network, or answers differently on a second call. A client can run them without asking.
`build` is annotated `readOnlyHint: false`, `destructiveHint: false`, `idempotentHint: true` and
`openWorldHint: false`: it adds files and never replaces one with other contents, and a second
identical call changes nothing. `render` never writes, with or without `--output`.

### Arguments

`source`
: The whole document, **as text**. Not a path: a remote client shares no file system with the
  server, and one calling convention for both transports is one less thing to get wrong.

`files`
: The files the document names — a [picture behind the cast](language/setting.md#settingimage),
  a [lettering face](language/lettering.md#lettering), a [puppet of its own](language/cast.md#castidreference)
  — by the path it writes, each as base64: `{"art/p01.png": "iVBORw0KGgo…"}`. They stand in for
  the document's folder, which the server never reads, and are read in memory, so nothing is
  written to the server's disk. A path is held to a document's own rules — relative, `/` between
  folders — and a value that is not base64 is a tool error naming it. Left out, a document that
  names a file gets `image-file`, `font-file` or `puppet-file`, as text with no folder does
  anywhere. A cast of [figures a picture draws](language/cast.md#castidfigure)
  also needs the picture's artwork contract, beside it and named after it —
  `{"art/p01.png": "…", "art/p01.art.yaml": "…"}`; without it the finding is `artwork-contract`,
  at the line naming the picture. Given to `list_puppets`, each `*.puppet.yaml` among them is
  listed after the shipped puppets, by its path — what `reference` writes — and one that is not a
  puppet is a tool error saying why. On a server started with `--root`, `files` is one way to send
  a file and the folder is the other, and the two are exclusive in one call: see
  [Folders](#folders).

`folder`, `paths`
: Only on a server started with `--root`; the schemas of a server without it do not have them,
  and a call that sends one is refused. See [Folders](#folders).

`name`
: Only on `build`: what the files are called, an [identifier](language/identifiers.md) that is not a
  name Windows keeps for a device, such as `con` or `nul`. See [The build tool](#the-build-tool).

`syntax`
: `yaml` (default) for a `*.panel.yaml` or `*.scene.yaml` document — a top-level `panels:` key
  is what makes it a scene, so there is no third value — or `script` for a comic script.

`section`
: One of `core`, `language`, `shot-types`, `comic-script`, `characters`, `diagnostics`,
  `schema`, `gallery`. Omitted, `get_spec` returns [the agent core](agent_core.md), under 6,000
  tokens — the check-and-fix loop, the finding format, every enumeration and key, one panel, one
  scene, one script, the puppets and what cannot be drawn — and a list of the other parts. To
  write a panel, read that first. A part too long for one answer gives
  [its contents](#long-parts-answer-with-their-contents).

`heading`
: Only on `get_spec`: the text under one heading, from its line down to the next heading of its
  level or above, such as `` `camera` `` in `language`. It is matched without its backticks, its
  spacing or its case; a `#` line inside a code block is no heading. Without `section`, every part
  is looked in, in order, with the core last. A heading that is not there is a `bad-argument` finding whose `allowed`
  offers what may have been meant, not every heading: those that hold the word asked for, or its
  singular or plural; when none does, the ten whose text mentions it most; and when nothing
  does, the part's headings down to the third level. The nearest is `suggestion`. A later
  heading with the same words as an earlier one of its part is asked for with a number, `(2)`
  and up, as the contents list it.

`search`
: Only on `get_spec`: every line that holds the text, ignoring case, each under its part and its
  heading, in the pack's order with the core last: at most 50, and the first line says how many there were and
  that the rest were left out. With `section`, only that part. `heading` and `search` are not
  given together.

`deep`
: Also compile the document, as `render` does, so that `validate` reports what `render` would:
  the `layout` and `balloon-placement` failures the cheap pass cannot see, and the compiler's
  notes — a camera that stepped back, a tail that bent. The findings of `validate` with `deep`,
  of a failed `render` and of a failed `compile` are the same; so are the notes of `render` once
  it succeeds. It stays off by default until the deep check is bounded in time; the
  server's instructions tell a model to pass it before rendering.

`panels`, `pages`
: On `render` and `compile`: only these panels, by name — `panel` for a single panel, the name a
  scene gives, a comic script's panel number — and only these pages, by number from 1. Left out,
  `render` returns every panel of a document without pages, and only the pages of a document with
  them, each of which holds its panels already: a page of six panels sent beside its six panels
  was every picture twice. `compile` returns every panel and every page. Given one of the two,
  the other defaults to none. A name or number the document does not have is a `bad-argument`
  finding listing those it has.

`detail`
: Only on `compile`. `summary`, the default, gives each panel's size and description, every
  actor's id, puppet, pose and box, every balloon's and caption's id, kind, speaker, reading order
  and box, and its notes; and each page's size and frames. `full` adds each panel's whole Panel
  Core and each page's Page Core, as `scenet build --core` writes them: every joint and every
  tail, several times the size.

`live_text`
: Emit selectable `<text>` instead of glyph outlines, as `scenet build --live-text` does. About
  a third the size, which matters inside a model's context, but it depends on the viewer having
  a matching font.

`aria`
: `true` (default): each panel is an image a screen reader can read, named with what it shows and
  then everything said in it, in reading order, as `scenet build` writes it — which also gives a
  model reading the SVG back the panel's words. `false` leaves that out, as `--no-aria` does.

`mono`
: `true` draws every value as its grey and ignores a palette's colour, as `scenet build --mono`
  does: byte for byte what the same document draws with `palette: mono`. `false` (default) draws
  each colour the palette gave.

### Long parts answer with their contents

`language` is several times what a host shows a model in one tool result, and grows with the
language. So a part, or a heading, of more than **50,000 characters** — about where Claude Code
[writes a result to a file instead](https://code.claude.com/docs/en/mcp#mcp-output-limits-and-warnings)
— is not returned as text. The answer is its contents:

- its first line says that it holds the contents and not the text, and shows the call that
  reads one heading, to be copied;
- then the size of the whole, and the call that searches it;
- the text before the first heading below, so that nothing is missing: it and the headings
  together are the whole part;
- and every heading directly under it, each with its size and by the name `heading` takes.

A heading that is itself too long answers the same way. A text with no heading to divide it, as
the JSON Schema of `schema`, comes whole.

What a client can rely on is the arguments, that there are these two kinds of answer, the text
or the contents, and how to tell them apart: an answer that is contents begins with the words
`**Contents only, not the text of`, and no other answer does. A program that keeps what
`get_spec` returned as the text of a part should look for them. The 50,000, which parts are
long, how one is divided and the rest of that first line are not part of that promise, and
change as the language grows.

### Findings

`validate` returns every finding, in source order, and every refusal returns findings of the same
shape:

| Field | |
|---|---|
| `rule` | Stable rule id, such as `scenet/unknown-actor` — the [same catalogue](diagnostics.md) `scenet check` reports |
| `level` | `error`, which stops the document compiling, or `note`, a house limit such as a balloon over the words a publisher asks for, which does not |
| `message` | What is wrong, naming the offending construct |
| `fix` | What to do about it |
| `help_uri` | Where the rule is explained: its [entry](diagnostics.md), with a document that gives it and the same document fixed, in the documentation of the server's [version](cli.md#rules) |
| `where` | Path to the offending value, such as `script.0.say.by`; empty for the whole document |
| `panel` | The panel it is in, by the name `compile` and `render` give it; `null` for the whole document, or the call |
| `argument` | The tool's argument at fault, for a finding about the call rather than the document |
| `allowed` | Every value that would have been taken, when there is a set of them: for an unknown key, each key the mapping takes, and for a value out of a closed set, each value of the set, in the order the language declares them. Absent when the language has no closed set there, or one of more than a hundred; an empty list says the mapping takes no keys. Each value is cut to 80 characters |
| `suggestion` | The one of `allowed` nearest to what was sent, when one is near; otherwise absent. Never a value `allowed` does not hold |
| `line`, `column`, `end_line`, `end_column` | 1-based; `1` for a finding about the call |

A document whose only findings are notes is `valid`: it compiles as it is. Weigh each note,
and fix it if the panel should read better.

A `fix` is written for a model over MCP. None names a `scenet` command or a flag, since the model
has none to run, and none gives a cast member a pronoun the document never gave it. A fix about
a picture, a font, a puppet file or an artwork contract says where this call reads files from:
see [Folders](#folders).

### Refusals

Every call that fails — a document that does not compile, an argument the tool does not take, a
result over the cap, a build in the way — is a result with `isError` whose structured content is
`{"findings": [...]}`, every finding as `validate` gives it, and whose text is the same, as
compact JSON. `compile` and `render` refuse a document with exactly the findings `validate` with
`deep` gives it, notes included. A solver failure is located as well as a syntax one: the cheap
check runs first, and only a document it finds a fault in, or a compile that fails, pays for the
deep check, which locates it and compiles every panel that passes its own checks, as
`scenet check --deep` does. A server built with limits tighter than the language's,
`build_server(limits=...)`, compiles nothing for a document the cheap check finds a fault in:
its findings are the cheap check's, so a document past the server's limits is never compiled.

A finding about the call rather than the document has one of these rules, each explained below:

### unknown-argument

An argument the tool does not take: `sytnax` for `syntax`. Every input schema says
`additionalProperties: false`, and a call that sends one anyway is refused rather than run without
it, naming it in `argument`, every argument the tool takes in `allowed`, and the nearest as
`suggestion`. `folder` or `paths` sent to a server started without `--root` is refused under this
rule too, with a fix that says to send the files in `files`.

### bad-argument

An argument the tool cannot take as it was sent: a value of the wrong type, a value out of its
set (`allowed` lists the set), a required one left out, a file in `files` that is not base64, a
`folder` outside the server's, a panel or a page the document does not have, a `heading` the part
does not have.

### result-too-large

A result over the cap: see [Result size](#result-size).

### cannot-write

A build that cannot be written as asked: two files whose names a file system could take for
one, a name longer than 255 bytes, or the system refusing a write. Nothing was written. A file
already there is [`output-exists`](#output-exists).

### timeout

A call that ran past `--timeout`, and was stopped.

### internal-error

A crash: a bug in Scenet, said as the command line says one, with where to report it.

### Rendering

`render` returns what it rendered as structured content, declared by its output schema: each
panel's `name`, `uri`, `size` in bytes and `description` — what a screen reader reads of it, the
panel's description and then every word said in it, in reading order; each page's `number`,
`uri`, `size` and `panels`; each export's `panel`, `uri`, `mime_type` and `size`; and the `notes`,
findings of level `note` each naming its rule and its panel. Then one embedded resource per
panel, `scenet://panels/NAME.svg`, of type `image/svg+xml`, and one per page,
`scenet://pages/N.svg` — by default the pages of a document with pages, and the panels of one
without: see [`panels`, `pages`](#arguments). The SVG is
**byte-identical** to what `scenet build --embed-images` writes for the same document: a picture
it is drawn over is written into it as a `data:` URI, since whoever reads the SVG has no folder to
find a linked one in. A document with no picture is byte-identical to plain `scenet build`.

With `conditioning: true`, the [exports for image
models](../howto/export_for_image_models.md) of each panel `panels` names, or of every panel
when it is left out, follow the pages, five per panel and exactly as
`scenet build --conditioning` writes them: `scenet://panels/NAME.pose.json`, `.boxes.json` and
`.semantics.json` as `application/json`, `.depth.svg` and `.mask.svg` as `image/svg+xml`. A
parameter rather than a sixth tool, which keeps the server at five.

It is never sent as an image content block. Hosts forward image blocks to the model, and model
APIs that accept images do not accept SVG, so an image block would fail the whole turn instead
of showing a picture. There is no PNG either: rasterising would put a renderer in the runtime
dependencies for one tool.

## Result size

A model pays for every character a tool returns. Each tool's result is shaped for that:

- A structured result's text is its structured content as **compact JSON**, once. It is not
  indented, and a client that shows a model only a result's text — Cursor does — still has all of
  it. `build`'s text leaves out each file's `file://` URI, which its links carry, so that the
  text never names where the output folder is.
- `get_spec` returns Markdown and no structured content: there is no `{"result": ...}` copy of it.
  A long part answers with [its contents](#long-parts-answer-with-their-contents).
- `render`'s structured content describes the SVG and never holds it: each resource comes once.
- `compile` summarises unless `detail: full` asks for every coordinate.

No result is over **262,144 characters** — about 65,000 tokens — counting its text and every
resource it embeds. Every page of the gallery renders well under it. A result past it is refused
with a `result-too-large` finding that states its size and the cap, and names each resource or
panel and its size, so that a model knows what to leave out. Its fix says how to narrow the call:
`panels` and `pages`, or `live_text`, about a third the size, for `render`; the summary for
`compile`; a `heading` or a `search` for `get_spec`. On a server started with `--output` it also
says to call `build`, which writes the files and returns their paths and sizes: `render` never
writes. `build_server(max_result=…)` sets another cap.

## Instructions

On connecting, the server sends instructions that many hosts hand straight to the model. They
say what to do rather than what the server is: read `get_spec` first, cast only what
`list_puppets` lists, validate until clean — with `deep: true` before rendering, so that clean
there is clean in `render` — and pass text rather than paths — with the bytes
of any picture, font or puppet file the document names in `files`, and of the artwork contract
beside a picture whose figures the cast names. A puppet file of the document's own needs no tool
either: `list_puppets` given the same `files` describes it. Figures have no tool of their own,
which keeps the server at five: their names are the contract's, and `get_spec`'s characters part
says where they come from.

## Bounds and transport security

Each tool call runs in a worker process of its own and is stopped — the process is killed, so
the work stops too — once it has run for `scenet mcp --timeout` seconds, 60 by default, or once
its client cancels it. The call is answered with an error that says so, and the server goes on
serving; the next call has a fresh worker, and a worker's start is not counted in any call's
time. A call that fails to compile is explained by the same worker, under the same clock: the
cheap check first, then the deep one. At most four calls run at once; a further one waits for a
free worker. `build_server()` runs calls in process unless given `timeout=`.

Over Streamable HTTP the server:

- keeps no session, as revision 2026-07-28 removed protocol-level sessions: a request needs no
  `Mcp-Session-Id`;
- listens on a loopback address unless `--allow-remote` says otherwise;
- answers only a `Host` that names it, and refuses any other with 421;
- answers only an `Origin` of its own — `http://localhost`, `http://127.0.0.1` or
  `http://[::1]` at its own port — or one `--allow-origin` names, and refuses any other with
  403, as the specification requires of every server, so that no web page reaches it by DNS
  rebinding. A request with no `Origin`, which no browser sends, is answered;
- refuses a request body over 16 MiB with 413, before reading it.

It authenticates nobody and encrypts nothing. Expose it beyond the machine only behind something
that does both: a reverse proxy on the same machine reaches it on `127.0.0.1` and needs no
`--allow-remote`.

Started with neither `--root` nor `--output`, a document sent to the server, and the files it
names, are read in memory: a call opens no file but the package's own, and writes none, and a
path in either that climbs out of the files sent is refused like any other path that leaves its
root. `--root` and `--output`, which give a server on stdio a folder, are the only way that
changes; both are refused over Streamable HTTP, exit 2.

## Folders

A chat model can write a document and cannot write a 2 MB picture as base64, and cannot repeat a
page of SVG to hand it over. So a server started over stdio may be given two folders, once, on
its command line; whoever configures the client chooses them, and nothing a document or a model
says widens them:

```bash
scenet mcp --root ~/comics --output ~/comics/out
```

Each names an existing folder, or the command exits 2. It is resolved once, at start-up.

`--root DIR`
: The root of every document a call sends as text. Its files are read from `DIR/<folder>`, where
  `folder` is a new argument (default `.`): `art/p01.png` with `folder` set to `chapter-1` is
  `chapter-1/art/p01.png` under the root. `folder` is held to a document's path rules —
  relative, `/` between folders — and to the root. `..`, an absolute path and a symbolic link
  that leads out are refused, under the rule of the file named, before anything outside the root
  is opened; only regular files are read, each up to the limits of
  [every file a document names](language/limits.md). `files` and the disk are exclusive in one
  call: with `files` the mapping is the root, as without `--root`, and `files` with `folder` is
  refused, naming both. Nothing lists the folder: the model asks the user what a file is called.

`--output DIR`
: Lists the `build` tool, which writes there.

A server's instructions and its tools' descriptions say which of the two is active, so a model
knows whether it can name a file or write one. The `fix` of a finding about a picture, a font, a
puppet file or an artwork contract says which of `files` or the root applies, and names no
`scenet` command: with text alone, send the file in `files`; with `files` sent, the path must be
one of its keys; with a root, put the file at `<folder>/<path>` under the server's folder, or send
it in `files`.

## The build tool

`build` writes into the output folder what `scenet build -o OUTPUT/<name>.svg` writes, with the
same flags, under the same names — `<name>.svg`, `<name>.<panel>.svg`, `<name>.page-<n>.svg`, and
`<name>.pdf` with `pdf` — and byte for byte the same files. A picture the SVG links is copied
beside it, unless `embed_images` writes it into the SVG.

It returns no file's bytes. `structuredContent` carries each file's `path`, `uri` (a `file://`
URI), `mime_type`, `size` and `sha256`, then the `notes`; its text is the same as compact JSON,
less each `uri`, so that it names each file by its path in the output folder alone; and every file
is also a `resource_link`. The server answers no `resources/read`: the host shares the disk.

### output-exists

`build` never replaces a file whose bytes differ. Every file is checked before any is written, and
one already there with other contents is a finding, `output-exists`, that names the file and says
to choose another `name`: nothing is written. A file already there with the same bytes counts as
written, so a second identical call succeeds and changes nothing. A model makes the call,
possibly at the request of a document it was handed, and the page it replaces might exist
nowhere else.

What else is in the way is refused the same way, before anything is written: a link where a file
or a folder goes — a symbolic link, or a junction or any other reparse point on Windows — inside
the output folder or not, since `build` writes through none, and a folder that once every link is
followed is not in the output folder; a file where a folder goes; and a folder it may not write
in. So are two files whose names a file system could take for one — differing only in case, or in
how an accent is encoded — and a name longer than 255 bytes.

The document is compiled and every file rendered first, in a worker that `--timeout` or a
cancellation may stop: stopped then, the call has written nothing. The server then writes the
files itself, one build at a time, and a cancellation waits for the writing to end. Each file is
written to a temporary name of its own beside it and linked into place, so no file is ever
half-written under its name, and a file that appeared under the same name in the meantime is
compared, never assumed. A failure while writing takes back every file the call wrote, and only
those. Builds are one at a time per server: two servers given the same output folder still never
replace each other's files, but one may fail with `output-exists` part-way and take back its own.
A message names a file by its path in the output folder, never by where that folder is.

### Notes

What the compiler decided that the document did not ask for, what `validate` notes, and what
print leaves out, come back as `notes`: findings of level `note`, each naming its panel in `where`
and `panel`. A decision the compiler names, such as `camera-retreated`, has that name as its rule,
and what reading a comic script noticed, such as `looks-like-dialogue`, its check's rule, once;
any other note's rule is `scenet/build-note`. `render`'s notes and `compile`'s are the same
findings.

## Keeping stdout clean

On the stdio transport, stdout *is* the protocol stream, and one stray line corrupts it. Nothing
in the server goes through the code `scenet build` uses to print its `wrote` lines and its notes; the
compiler's notes travel inside tool results instead. The SDK additionally points file descriptor
1 at stderr while it serves, which catches a stray `print` from a dependency. The test suite
drives a real stdio session against the installed command, so neither can regress quietly.

## From Python

The tools are plain functions, importable without starting a server:

```python
from scenet.mcp import list_puppets, validate

report = validate("""
cast:
  alice: {reference: alice}
script:
  - say: {by: bpb, text: Hello}
""")

assert not report.valid
finding = report.findings[0]
assert finding.rule == "scenet/unknown-actor"
assert finding.where == "script.0.say.by"
assert (finding.line, finding.column) == (5, 15)

assert [puppet.name for puppet in list_puppets().puppets] == ["alice", "bob"]
```

`build_server()` returns the configured server without running it, for a host that wants to
connect in process or mount it inside a server of its own.

## Publishing

[`server.json`](https://github.com/creatoan/scenet/blob/main/server.json) at the repository root
describes the server for the [official MCP registry](https://github.com/modelcontextprotocol/registry),
which holds metadata only and points at the package on PyPI. Ownership of the
`io.github.creatoan/scenet` namespace is proved by the `mcp-name` marker in the README, which
becomes the PyPI project description. Listing a release is done by a workflow; see
[releasing](../maintainer/releasing.md#listing-in-the-mcp-registry).
