# Outputs, batch and CI

In this last chapter, you work with many documents at once. You build a whole folder, and one bad
document does not stop the others. You use golden files to notice when a picture changes. You
check your documents automatically in CI, the service that tests a project each time you change
it. At the end, you use the tools of Scenet's MCP server in your own program.

## What you will build

- A script that builds every document in a folder. It writes an SVG for each panel, and says which
  documents failed and why.
- A check that compares the picture of a document with the one you saved before.
- A check for CI, first with the command `scenet check`, and then from Python.
- A program that calls the tools that Scenet offers to language models.

Save these three documents in a folder named `comics/`. The third one has a mistake on purpose:

```{code-block} yaml
:caption: comics/corner.panel.yaml

panel:
  size: [1000, 800]

camera:
  shot: medium_shot

cast:
  alice: {reference: alice, pose: pointing,     at: left_third}
  bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob
  - alice ground_shared_with bob

script:
  - say: {by: alice, text: "You forgot your umbrella!", prefer: top_left}
  - say: {by: bob,   text: "I know."}
```

```{code-block} yaml
:caption: comics/rain.scene.yaml

panel: {size: [700, 500]}
cast:
  alice: {reference: alice}
panels:
  wide:
    camera: {shot: full_shot}
    script:
      - say: {by: alice, text: "Rain again."}
  close:
    over: wide
    camera: {shot: close_up}
```

```{scenet-example}
:gives: unknown-actor
:file: comics/typo.panel.yaml

cast:
  alice: {reference: alice}
script:
  - say: {by: alcie, text: "Who am I?"}
```

## Many documents

This script compiles the documents one by one. If one fails, the script remembers the error and
goes on to the next. It prints all the failures at the end.
[`scenet.compile`](../../reference/api/public/compile.md) recognises the kind of each document by
its file name, as `scenet build` does. The script loads the puppets only once, and uses them for
every document:

```python
from pathlib import Path

import scenet
from scenet import ScenetError, default_library, render

library = default_library()
dist = Path("dist")
dist.mkdir(exist_ok=True)

failed: dict[str, str] = {}
for document in sorted(Path("comics").iterdir()):
    try:
        book = scenet.compile(document, library=library)
    except ScenetError as exc:
        failed[document.name] = getattr(exc, "rule", None) or type(exc).__name__
        continue
    stem = document.name.split(".")[0]
    for name, result in book.panels.items():
        svg = render(result.core, resources=result.resources, embed_images=True)
        (dist / f"{stem}.{name}.svg").write_text(svg, encoding="utf-8")

print(sorted(path.name for path in dist.iterdir()))
print("failed:", failed)
```

```text
['corner.panel.svg', 'rain.close.svg', 'rain.wide.svg']
failed: {'typo.panel.yaml': 'unknown-actor'}
```

In CI, end the script with `sys.exit(1)` if a document failed, so that the CI job fails too. The
script prints the name of the rule that was broken, here `unknown-actor`. `scenet check` uses the
same name, and you can look it up in [the list of
messages](../../reference/diagnostics.md#unknown-actor).

You can also compile several documents at the same time, in threads. All the threads can use the
same puppet library. The only other things they share are caches: fonts that were already read,
and contracts that were already checked. Each document gives the same result, whichever thread
finishes first. Only the order in which they finish can change, so sort what you print:

```python
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import scenet
from scenet import default_library

library = default_library()
documents = [path for path in sorted(Path("comics").iterdir()) if "typo" not in path.name]


def panels_of(path: Path) -> list[str]:
    return list(scenet.compile(path, library=library).panels)


with ThreadPoolExecutor() as pool:
    compiled = dict(zip(documents, pool.map(panels_of, documents), strict=True))

for document, panels in compiled.items():
    print(document.name, panels)
```

```text
corner.panel.yaml ['panel']
rain.scene.yaml ['wide', 'close']
```

## Golden files

The same document always gives the same bytes, on every computer. You can use this to test your
comics. When you are happy with a picture, save its SVG next to the document. This is a **golden
file**. Later, compare each new SVG with it. If they are different, something changed:

```python
from pathlib import Path

import scenet
from scenet import render


def matches_golden(document: Path, golden: Path, *, update: bool = False) -> bool:
    """Whether a panel draws what its golden file holds; writes it when asked to."""
    svg = render(scenet.compile_panel(document).core)
    if update or not golden.exists():
        golden.parent.mkdir(parents=True, exist_ok=True)
        golden.write_text(svg, encoding="utf-8", newline="\n")
    return golden.read_text(encoding="utf-8") == svg


golden = Path("golden/corner.svg")
print("first run writes it:", matches_golden(Path("comics/corner.panel.yaml"), golden))
print("an unchanged document matches:", matches_golden(Path("comics/corner.panel.yaml"), golden))

changed = Path("comics/corner.panel.yaml").read_text(encoding="utf-8").replace("I know.", "I do.")
Path("changed.panel.yaml").write_text(changed, encoding="utf-8")
print("a changed one does not:", matches_golden(Path("changed.panel.yaml"), golden))
```

```text
first run writes it: True
an unchanged document matches: True
a changed one does not: False
```

In your test suite, write one test for each document and call this function in it. When you change
a document on purpose, you need to write its golden file again, so add an option such as
`--update` to your tests. Keep `newline="\n"` when you write the file. Without it, Windows would
write different line endings, and the files would not match.

A golden file is a picture. When one changes, open it and look at it before you commit it.

## `scenet check` in CI

`scenet check` looks for mistakes in documents without drawing them. If it finds an error, it
exits with the code 1, and the CI step fails. So these commands are all you need:

```bash
scenet check comics/corner.panel.yaml comics/rain.scene.yaml
scenet check comics/typo.panel.yaml  # exits 1
```

The first command prints `ok` for each document. The second one prints
`comics/typo.panel.yaml:4:15: unknown-actor: ...` and exits with 1. The format is
`file:line:column: rule: message`, which editors and CI services can read.

[Build and check a comic in CI](../../howto/build_in_ci.md) gives a complete workflow for GitHub
Actions. It sends the mistakes to GitHub in SARIF, a standard format for the results of such
checks. You can also make a SARIF file from Python.
[`diagnose_file`](../../reference/api/errors.md#scenetdiagnostics) finds all the mistakes in a
document without raising an error, and `to_sarif` puts them in the SARIF format:

```python
import json
from pathlib import Path

from scenet.diagnostics import diagnose_file, to_sarif

found = [finding for path in sorted(Path("comics").iterdir()) for finding in diagnose_file(path)]
sarif = to_sarif(found)
Path("scenet.sarif").write_text(json.dumps(sarif, indent=2), encoding="utf-8")

(run,) = sarif["runs"]
for result in run["results"]:
    location = result["locations"][0]["physicalLocation"]
    print(result["ruleId"], location["artifactLocation"]["uri"], location["region"]["startLine"])
```

```text
scenet/unknown-actor comics/typo.panel.yaml 4
```

## The MCP server, inside your own tool

MCP is a standard way for a language model to use tools. `scenet mcp` starts a server that offers
five tools to a model: `get_spec`, `list_puppets`, `validate`, `compile` and `render`. In Python,
each tool is an ordinary function in [`scenet.mcp`](../../reference/api/mcp.md#scenetmcp). You can
call these functions without a server, and they return what a model would receive. You need to
install one more part of Scenet:

```bash
pip install 'scenet[mcp]'
```

```python
from scenet.mcp import compile_panel, list_puppets, validate

report = validate("cast: {a: {reference: alice}}\nscript: [{say: {by: b, text: Hi.}}]")
print(report.valid, [(finding.rule, finding.line, finding.column) for finding in report.findings])

compiled = compile_panel("cast: {a: {reference: alice}}", detail="full")
print([panel.name for panel in compiled.panels], sorted(compiled.panels[0].core)[:4])

print([puppet.name for puppet in list_puppets().puppets])
```

```text
False [('scenet/unknown-actor', 2, 21)]
['panel'] ['$schema', 'actors', 'camera', 'description']
['alice', 'bob']
```

You can also run the server inside your own server or agent.
[`build_server`](../../reference/api/mcp.md#scenetmcp) returns a server that is ready to use but
not started. In this example, a client connects to it inside the same program. It uses the tools
as a model would:

```python
import anyio
from mcp import Client

from scenet.mcp import build_server


async def main() -> None:
    async with Client(build_server()) as client:
        tools = await client.list_tools()
        print(sorted(tool.name for tool in tools.tools))
        result = await client.call_tool("validate", {"source": "cast: {a: {reference: nobody}}"})
        print(result.structured_content["valid"])


anyio.run(main)
```

```text
['compile', 'get_spec', 'list_puppets', 'render', 'validate']
False
```

[The MCP reference](../../reference/mcp.md) says what each tool accepts and returns. [Drive Scenet
from a model](../../howto/drive_from_a_model.md) shows how to connect a model to the server.

## What you learned

- **To build many documents, compile them one by one.** Catch `ScenetError` for each, and print
  the failures at the end. You can use threads, and they can share one puppet library.
- **A golden file is a test.** It works because the same document always gives the same bytes.
- **`scenet check` is all you need for a CI step.** From Python, use `diagnose_file` and
  `to_sarif`.
- **The MCP tools are ordinary functions.** To run the server inside your own program, use
  `build_server`.

## Where to go next

- [The Python reference](../../reference/api/index.md) lists every public name, the errors it can
  raise, and the release in which it appeared. [The Guarantees
  page](../../reference/api/guarantees.md) covers threads, files and speed.
- [Use Scenet as a library](../../howto/use_as_a_library.md) is a short guide to the same
  subjects. [Build and check a comic in CI](../../howto/build_in_ci.md) covers CI in full.
- [The author's tour](../index.md) teaches you to write the documents that your program compiles.
