# Drive Scenet from a model

No model knows Scenet from its training, and none will for a long time: a niche language is not
in anybody's weights. That is not a gap to wait out. It is how every new library works with
models today — you hand the model the language — and Scenet is built to be handed over.

There are four ways in, each reaching a different kind of client. The first reaches the most
clients; further down, the model can do more for itself. Use the lowest row your client
supports.

| Your client | What to use | Can it check its own work? |
|---|---|---|
| A chat app that cannot run code | [The spec pack](#a-chat-app-that-cannot-run-code) | No — you run `scenet check` and paste the result back |
| An agent that loads skills | [The skill](#an-agent-that-loads-skills) | Yes, through the shell |
| An MCP client | [The MCP server](#an-mcp-client) | Yes, through tool calls |
| An API with structured output | [The JSON Schema](#an-api-with-structured-output) | Shape only; still validate |

Whichever you use, the model never writes a coordinate. It writes who is in the panel and what
they say; the compiler decides where everything goes, and gives the same answer every time.

## A chat app that cannot run code

NotebookLM, the Gemini app, ChatGPT without tools: anything you can give a document to but that
cannot call out. This is where most people actually work, so it is the path most likely to be
used.

**The agent core** is enough to write a first valid panel, in under 6,000 tokens — the loop,
the finding format, every enumeration and key, one panel, one scene, one script, the shipped
characters and what cannot be drawn. Give a model this first:

```
https://creatoan.github.io/scenet/scenet-core.md
```

**The spec pack** is everything, in one file — the language reference, the comic-script
format, the shipped characters, every diagnostic rule, the JSON Schema and the whole gallery —
and over 100,000 tokens: reference to search, not to give a chat app to read through. Use it
when the core is not enough:

```
https://creatoan.github.io/scenet/scenet-spec.md
```

It is generated from the compiler's own sources, so it describes the language the compiler
actually accepts — the latest release's, at that address. If you have an earlier release
installed, take its own from under its minor version, as in
`https://creatoan.github.io/scenet/v0.11/scenet-spec.md`; the one at `/dev/` describes `main`.
The same goes for `scenet-core.md`. The copy inside the package, which `scenet mcp` serves, is
always the installed version's.

**Ask for a comic script, not YAML.** A `.script` is the format comic writers already use —
`PANEL 1`, `@shot:`, a character cue, the dialogue under it — which is far closer to what a model
writes unprompted than a YAML document is, and it has no indentation to get wrong. Dark Horse's
published format is accepted as written, as are French scripts — `PLANCHE 1`, `CASE 2`,
`RÉCITATIF :` — so a model that learned either from published scripts needs no retraining.
See [write a panel as a comic script](write_a_comic_script.md).

### NotebookLM

As of 2026-08-25, NotebookLM has no code execution and no MCP client — the MCP servers built
around it query NotebookLM, rather than letting it call out. So it can develop a scenario well,
and cannot render any of it. The workflow:

1. Download `scenet-spec.md` and add it to a notebook as a source, alongside whatever you are
   developing the story from.
2. Ask for the scene as a Scenet comic script. Being specific about the constraints helps:

   ```
   Write this scene as a Scenet comic script (.script). Follow the spec pack exactly:
   declare the cast in the YAML front matter, cast only the puppets listed under
   Characters, and use only the poses and expressions each one declares. Lay it out as
   Dark Horse asks: PAGE ONE (n panels), then Panel 1. with its description, a cue in
   capitals with the dialogue under it, CAP: for captions. One panel per beat; name the
   shot with @shot:. Do not describe positions in prose — the compiler ignores prose.
   ```

3. Save the reply as `scene.script` and check it locally:

   <!--- skip: next -->

   ```bash
   scenet check scene.script
   ```

4. Paste anything it reports back into the chat. Each finding names its rule, its line and the
   fix, which is what a model needs to correct its own output. Repeat until it prints `ok`.
5. Compile:

   <!--- skip: next -->

   ```bash
   scenet build scene.script --strip
   ```

The same works in any chat app that accepts an uploaded file.

### Discovery, for crawlers

[`llms.txt`](https://creatoan.github.io/scenet/llms.txt) at the site root indexes the
documentation for retrieval systems. It lists the agent core first, and describes the spec pack
as reference to search.
[llms.txt](https://llmstxt.org/) is a community convention, not a standard with a body behind
it, so treat it as a distribution format rather than a protocol.

## An agent that loads skills

[Agent Skills](https://agentskills.io/home) is an open format that many coding agents load: Claude
Code, Codex, GitHub Copilot, Cursor, Antigravity CLI and more. A skill is a folder with a
`SKILL.md` in it. Scenet's is
[`skills/scenet`](https://github.com/creatoan/scenet/tree/main/skills/scenet) in the
repository.

Only the skill's name and description are loaded up front; the rest is read when the skill is
used, so it costs almost nothing to have installed. `SKILL.md` sends the agent to
`references/core.md`, the agent core, first. The language reference, the characters and the
diagnostic rules are in `references/` beside it, and the whole gallery is in `assets/`, read only
when needed.

Copy the folder into wherever your agent reads skills from. For Claude Code that is
`~/.claude/skills/` for every project or `.claude/skills/` for one:

```bash
git clone --depth 1 https://github.com/creatoan/scenet
cp -r scenet/skills/scenet ~/.claude/skills/
```

Other clients document their own location. Gemini CLI stopped working for individual accounts on
2026-06-18; its successor, Antigravity CLI (`agy`), kept Agent Skills.

The skill runs `scenet check` and `scenet build` through the shell, so the agent needs the
package:

```bash
pip install scenet
```

## An MCP client

The [MCP server](../reference/mcp.md) is the only way in that closes the loop with nobody in the
middle: the model validates, reads its own errors, fixes them and renders, all through tool
calls. It needs the optional extra.

Most clients that launch a local server take a command and arguments. With
[uv](https://docs.astral.sh/uv/), nothing needs installing first:

```json
{
  "mcpServers": {
    "scenet": {
      "command": "uvx",
      "args": ["--from", "scenet[mcp]", "scenet", "mcp"]
    }
  }
}
```

In Claude Code:

```bash
claude mcp add scenet -- uvx --from 'scenet[mcp]' scenet mcp
```

Or install it and point the client at the command directly:

```bash
pip install 'scenet[mcp]'
scenet mcp
```

For a remote client, serve Streamable HTTP and connect to `http://HOST:PORT/mcp`:

```bash
scenet mcp --transport streamable-http --port 8765
```

It binds to `127.0.0.1` and has no authentication. Put it behind something that provides both
before exposing it further.

A document that names a file — a [picture to letter over](letter_over_your_own_art.md), a
lettering face — goes with it: the tools take `files`, the file's bytes in base64 by the path the
document writes, and, unless the server was started with `--root`, never read a folder of the server's. A client with file access, such as an
agent in your project, reads the picture and sends it; a model that only sees an image in a chat
cannot, since it cannot reproduce the file's bytes.

For that model, give the server the folder instead, once, when you configure the client: the
`--root` folder is where the document's files are read from, and the `--output` folder is where
the `build` tool writes the SVG and the print PDF, which it reports by path and size and never
repeats.

```bash
claude mcp add scenet -- uvx --from 'scenet[mcp]' scenet mcp --root ~/comics --output ~/comics/out
```

The model then writes only the document, passes `folder` for the folder under the root the
document is saved in, and tells you where the files are. It cannot list the folder, so tell it
what the picture is called. Neither option works over Streamable HTTP. See
[Folders](../reference/mcp.md#folders).

To letter the people a picture already draws,
the client sends the picture's artwork contract too — see
[Letter the people in your own art](letter_the_figures_in_your_art.md#over-mcp).

## An API with structured output

APIs that constrain a model's output to a JSON Schema — Gemini's `responseSchema`, for one —
can take the panel schema directly, so the model emits a document with no formatting risk at
all:

```bash
scenet schema -o panel.schema.json
```

The schema describes the syntax people write, not an intermediate form, and the language reads
JSON as well as YAML, [Scenet JSON](../reference/language/json.md): save the output as
`name.panel.json` and it compiles as it is, `json.dumps` with tabs and escaped emoji included.
Have the model write `cast` and `panels` as [lists](../reference/language/scene.md#panels), each
item with its `id`, and no tool between it and Scenet that sorts keys can reorder the comic.
`scenet convert name.panel.json --to yaml` gives a person the same document to edit.

The published schema uses what an editor reads: conditions, patterns, bounds, a key a mapping may
leave out. A structured-output mode takes a smaller subset, and each provider's is different, so
for constrained decoding use the **strict schema** instead:

```bash
scenet schema --strict -o panel.strict.json
scenet schema --strict --scene -o scene.strict.json
```

It is the same language in the shape those modes decode: `cast` and `panels` as lists, each item
with its `id`; every key of every object written, `null` where nothing is meant, which Scenet reads
as a key not written; a staging relation, a font and a panel on a page in their mapping forms; text
as a string; and no condition, pattern or bound. A strict scene writes each panel whole, with no
defaults beside `panels` and no `over`, since a `null` on a key a panel inherits would take it
away. It uses only what OpenAI's, Anthropic's and Gemini's pages say they take, read on
2026-11-24 and recorded in [prior art](../explanation/prior_art.md#structured-outputs--what-openai-anthropic-and-gemini-take-of-json-schema).

The loop is then:

1. Give the model the strict schema as its response format, and the brief.
2. Save what it decodes as `page.scene.json`.
3. Run `scenet check page.scene.json`. Each finding names its rule, its place and the fix; give the
   findings back to the model, and have it write the document again.
4. When `check` is clean, `scenet build page.scene.json`.

Two caveats. **Schema conformance is not validity**: no schema can say that every actor id in
`staging` exists in `cast`, or that `left_of` does not loop, and those are exactly what a
generator gets wrong; nor does the strict schema state the limits, the identifier grammar or
which keys a cast member takes with a figure. Always run `scenet check`, or the `validate` tool, on
the result. And whether a provider accepts a schema of this size is for that provider to say:
Anthropic's page caps a request at 24 optional parameters and 16 with a union, which a whole panel
exceeds. Measuring that is [an open issue](https://github.com/creatoan/scenet/issues/11).
