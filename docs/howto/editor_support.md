# Get completion and validation in your editor

Your editor can suggest what to write in a Scenet document, explain each key when you point at it,
and underline mistakes as you type. It needs a description of the language that it can read, called
a JSON Schema, and Scenet publishes one. Any editor that supports YAML schemas can use it, without a
special extension.

## Any editor, via a schema comment

Put this comment on the first line of a panel document:

```yaml
# yaml-language-server: $schema=https://creatoan.github.io/scenet/schemas/panel.schema.json
panel:
  size: [1000, 800]
cast:
  alice: {reference: alice}
```

The schema addresses that start with `https://azias.github.io/scenet/schemas/` no longer work. If
your document starts with this old line, replace it with the first line of the example above:

```text
# yaml-language-server: $schema=https://azias.github.io/scenet/schemas/panel.schema.json
```

For the other schemas, replace `azias.github.io` with `creatoan.github.io` and keep the rest of the
address.

The example uses the schema for a single panel. Other files have their own, at the same address:

- `scene.schema.json`, for a document with several panels;
- `artwork.schema.json`, for an [artwork
  contract](../reference/asset_contract.md#artwork-contracts), the `*.art.yaml` file beside a
  picture that says who is in it;
- `puppet.schema.json`, for a [character of your own](add_your_own_character.md), described in a
  `*.puppet.yaml` file.

This address always gives the schema of the **latest release**. If you have an older release
installed, put its version in the address. The schemas of every release stay available:

```{code-block} yaml
:caption: Part of a panel document

# yaml-language-server: $schema=https://creatoan.github.io/scenet/v0.11/schemas/panel.schema.json
```

Write `dev/` in place of the version to get the schema of the `main` branch, which has features that
are not released yet.

The comment works with the YAML language server, a program used by VS Code, Neovim, Helix, Emacs
(lsp-mode), IntelliJ, Zed and others. You get:

- Suggestions for every key, and for every value that comes from a fixed list: the nine shot types,
  the four balloon kinds, the nine placement zones and so on.
- **An explanation of every key** when you point at it. For `shot:`, it says that this is the
  tightest the camera may go, and that the camera steps back when the cast does not fit. The
  language reference starts its card for the key with the same text.
- Errors underlined as you type: unknown keys, wrong types and values that are out of range.

## The VS Code extension

Scenet has a small extension for VS Code. It includes the same schemas, and shows the picture beside
the document.

1. Download `scenet.vsix` from the [latest
   release](https://github.com/creatoan/scenet/releases/latest).
2. In VS Code: **Extensions** → **⋯** → **Install from VSIX…**

VS Code offers to install the Red Hat YAML extension, which this one needs. You must also have
Scenet itself installed, because the extension runs the `scenet` command. If the command is not on
your PATH, write where it is in the setting `scenet.executable`: an absolute path works, and so does
`uv run scenet`. If the extension cannot run the command, or the command fails, a notification tells
you once.

The extension gives you:

- **Schemas without the comment.** It applies the right schema to `*.panel.yaml`, `*.scene.yaml`,
  `*.art.yaml` and `*.puppet.yaml`.
- **Colours in `.script` comic scripts**, the same as in the playground. It colours page and panel
  headings, in Dark Horse's layout and in French; `@` directives; captions and `CAP/NAME`; sound
  effects; the names of speakers and the words in parentheses after them; balloon numbers; dialogue,
  in a different colour from prose; and the front matter as YAML. It reads each line as Scenet does,
  so a line coloured as dialogue is compiled as dialogue.
- **The findings of `scenet check`**, when you open or save a panel, a scene or a comic script. It
  underlines each one and lists it under **Problems**. Examples are a character who is not in the
  cast, an order that contradicts itself, or a pose the character does not have. Click the name of
  the rule to open its entry in [the catalogue](../reference/diagnostics.md), which says why it
  happens and how to fix it, with an example.
- **Scenet: Preview panel**, a command that compiles the document and shows the SVG beside it.

A few details about the findings:

- In a comic script, the whole line is underlined.
- A note is shown as information and not as an error, because the document still compiles. The
  playground does the same. One such note says that a balloon has more words than a publisher asks
  for.
- If you have no workspace folder open, and a finding is in a file outside the document's own
  folder, such as a puppet in a folder beside it, the finding is shown on the first line of the
  document and names the file.
- Turn on `scenet.checkDeep` to check with `--deep` as well. This compiles the document at every
  save, so it is slower.
- Use `scenet.checkOnSave` to turn checking off.

## Findings the schema cannot see

The schema finds misspelt keys and wrong types. It cannot see that `staging` names a character who
is not in `cast`, that an order contradicts itself, or that a character does not have the pose you
wrote. For those, use [`scenet check`](../reference/cli.md#scenet-check).

You can see its findings in VS Code without Scenet's extension. Install Microsoft's [SARIF
Viewer](https://marketplace.visualstudio.com/items?itemName=MS-SarifVSCode.sarif-viewer), and write
the findings to a file:

```bash
scenet check --format sarif -o scenet.sarif examples/gallery/01-two-characters.panel.yaml
```

Then open `scenet.sarif` in VS Code. The viewer opens its results panel, underlines each finding in
its document, and lists it under **Problems** with its rule. You can open a report written by CI in
the same way.

The viewer shows the findings as they were when you ran the command. After you correct something,
run the command again.

## Generating the schema yourself

```bash
scenet schema -o panel.schema.json
scenet schema --scene -o scene.schema.json
scenet schema --artwork -o artwork.schema.json
scenet schema --puppet -o puppet.schema.json
scenet schema --core -o core.schema.json
scenet schema --page-core -o page-core.schema.json
scenet schema --book-core -o book-core.schema.json
scenet schema --findings -o findings.schema.json
```

Without `-o`, the command prints the schema. The copies in the extension are made with this same
command, and CI runs it too.

From Python:

```python
import json

from scenet.schema import panel_schema, scene_schema

schema = panel_schema()

assert schema["$defs"]["ShotType"]["enum"][0] == "long_shot"

# Each key says what it means -- which is where the hover text comes from.
assert "steps back" in schema["$defs"]["CameraSpec"]["properties"]["shot"]["description"]

document = json.dumps(schema, indent=2, sort_keys=True)
```

Use these functions and not `PanelIR.model_json_schema()`. `PanelIR` is the form Scenet gives a
document after reading it, and a schema made from it would reject nearly every document people
write. For example, it does not accept the sentence `alice left_of bob`, which by then has become an
object, and it does not know `- say:`.

## Why it is generated and not written

Scenet generates the schema from the Python classes that it uses to read documents, its pydantic
models. So your editor suggests what Scenet really accepts. If we wrote the schema by hand, we would
have two descriptions of the language, and sooner or later they would disagree. When we add
something to the language, your editor gets the new key, its explanation and its list of values from
the same place.

The models do not contain everything you can write. Some forms are shortcuts that Scenet rewrites as
it reads: staging sentences, script entries such as `- say:`, `place:`, and panels that say only
what they change. `scenet.schema` adds these to the schema, and beside each a comment names the code
that reads it.

Two tests keep the schema right. One fails if the published copy is out of date. The other checks
every document in `examples/` against that copy. We added the second because an early schema was
consistent with itself and still rejected 21 of the 22 gallery documents.
