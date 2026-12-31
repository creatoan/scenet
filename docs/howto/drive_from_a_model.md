# Drive Scenet from a model

A language model can write Scenet documents for you. No model has learned the Scenet language in its
training, because it is too new and too rarely used. So you give the model a description of the
language, and Scenet provides one made for that.

There are four ways to do it, depending on the program you use the model in. The lower in this
table, the more the model can do alone. Use the lowest row that your program supports.

| Your client | What to use | Can it check its own work? |
|---|---|---|
| A chat app that cannot run code | [The spec pack](#a-chat-app-that-cannot-run-code) | No — you run `scenet check` and paste the result back |
| An agent that loads skills | [The skill](#an-agent-that-loads-skills) | Yes, through the shell |
| An MCP client | [The MCP server](#an-mcp-client) | Yes, through tool calls |
| An API with structured output | [The JSON Schema](#an-api-with-structured-output) | Shape only; still validate |

In every case, the model writes who is in the panel and what they say. It never writes a coordinate.
Scenet decides where everything goes, and gives the same result every time for the same document.

## A chat app that cannot run code

This is for apps such as NotebookLM, the Gemini app, or ChatGPT without tools. You can give them a
document to read, but they cannot run a program. Most people use a model this way.

Give the model **the agent core** first. In under 6,000 tokens, it has what is needed to write a
first correct panel: the steps to follow, how to read a finding, every key and every fixed list of
values, one panel, one scene, one script, the characters that come with Scenet, and what cannot be
drawn.

```
https://creatoan.github.io/scenet/scenet-core.md
```

**The spec pack** has everything in one file: the reference of the language, the comic-script
format, the characters, every diagnostic rule, the JSON Schema and the whole gallery. It is over
100,000 tokens long, so it is something to search in, and too much for a chat app to read through.
Use it when the core is not enough:

```
https://creatoan.github.io/scenet/scenet-spec.md
```

Scenet generates both files from its own source code, so they describe the language as Scenet really
reads it. At these addresses, they are those of the latest release. If you have an earlier release,
put its version in the address, as in `https://creatoan.github.io/scenet/v0.11/scenet-spec.md`. The
files under `/dev/` describe the `main` branch. The copy inside the package, which `scenet mcp`
gives to its clients, is always the one of the version you installed.

**Ask for a comic script, not YAML.** A `.script` file is in the format comic writers already use:
`PANEL 1`, `@shot:`, the name of a character, and the dialogue under it. Models write this more
naturally than YAML, and there is no indentation to get wrong. Scenet accepts the format that Dark
Horse publishes, and French scripts with `PLANCHE 1`, `CASE 2` and `RÉCITATIF :`. So a model that
has seen published scripts already knows most of it. See [write a panel as a comic
script](write_a_comic_script.md).

### NotebookLM

As of 2026-08-25, NotebookLM cannot run code and cannot connect to an MCP server. (The MCP servers
made for it do the opposite: they let other programs ask NotebookLM questions.) So it can write your
story, but it cannot check it or make the pictures. You do that part:

1. Download `scenet-spec.md` and add it to a notebook as a source, with whatever you are developing
   the story from.
2. Ask for the scene as a Scenet comic script. It helps to say exactly what you want:

   ```
   Write this scene as a Scenet comic script (.script). Follow the spec pack exactly:
   declare the cast in the YAML front matter, cast only the puppets listed under
   Characters, and use only the poses and expressions each one declares. Lay it out as
   Dark Horse asks: PAGE ONE (n panels), then Panel 1. with its description, a cue in
   capitals with the dialogue under it, CAP: for captions. One panel per beat; name the
   shot with @shot:. Do not describe positions in prose — the compiler ignores prose.
   ```

3. Save the reply as `scene.script` and check it on your computer:

   <!--- skip: next -->

   ```bash
   scenet check scene.script
   ```

4. Paste what `scenet check` reports into the chat. Each finding gives its rule, its line and how to
   correct it, so the model can correct its own text. Repeat until the command prints `ok`.
5. Build the pictures:

   <!--- skip: next -->

   ```bash
   scenet build scene.script --strip
   ```

The same steps work in any chat app that accepts a file.

### Discovery, for crawlers

[`llms.txt`](https://creatoan.github.io/scenet/llms.txt), at the top of the site, is a list of the
documentation for programs that search the web for a model. It puts the agent core first, and
presents the spec pack as a reference to search in. [llms.txt](https://llmstxt.org/) is a habit that
many sites share, and not an official standard.

## An agent that loads skills

A skill is a folder with instructions that an agent reads when it needs them. [Agent
Skills](https://agentskills.io/home) is an open format for them, which many coding agents read:
Claude Code, Codex, GitHub Copilot, Cursor, Antigravity CLI and others. Scenet's skill is the folder
[`skills/scenet`](https://github.com/creatoan/scenet/tree/main/skills/scenet) in the repository.

Copy that folder to the place where your agent looks for skills. For Claude Code, this is
`~/.claude/skills/` for all your projects, or `.claude/skills/` for one:

```bash
git clone --depth 1 https://github.com/creatoan/scenet
cp -r scenet/skills/scenet ~/.claude/skills/
```

For another agent, look in its documentation. Gemini CLI stopped working for individual accounts on
2026-06-18. The program that replaced it, Antigravity CLI (`agy`), also reads Agent Skills.

The skill runs `scenet check` and `scenet build`, so the agent needs Scenet installed:

```bash
pip install scenet
```

An installed skill costs almost nothing until it is used, because the agent first loads only its
name and description. When the agent uses the skill, it reads `SKILL.md`, which tells it to read
`references/core.md`, the agent core, first. The language reference, the characters and the
diagnostic rules are in `references/` too, and the whole gallery is in `assets/`. The agent reads
those only if it needs them.

## An MCP client

MCP is a protocol that lets a model call tools. With Scenet's [MCP server](../reference/mcp.md), the
model can do everything without you: it checks its document, reads the errors, corrects them and
makes the picture.

Most programs that start an MCP server ask for a command and its arguments. With
[uv](https://docs.astral.sh/uv/), you do not have to install anything first:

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

You can also install Scenet with its optional MCP part, and give your program the command:

```bash
pip install 'scenet[mcp]'
scenet mcp
```

If the program that uses the server is on another computer, use Streamable HTTP, and connect to
`http://HOST:PORT/mcp`:

```bash
scenet mcp --transport streamable-http --port 8765
```

The server listens on `127.0.0.1` only, so other computers cannot reach it, and it does not ask who
is connecting. Before you make it available to others, put it behind something that handles the
connections and checks who is allowed.

**If the document uses other files**, such as a [picture to letter
over](letter_over_your_own_art.md) or a font, the model has to send them. The tools take them in
`files`: the contents of each file in base64, under the path the document writes. An agent that can
read your files, such as one working in your project, can do this. A model that only sees a picture
in a chat cannot, because it does not have the contents of the file. Unless you use `--root`,
described next, the server never reads a folder on its own computer.

For a model that cannot send files, give the server two folders when you set it up:

- `--root` is the folder the server reads the document's files from.
- `--output` is the folder where the `build` tool writes the SVG and the PDF for print. The tool
  tells the model the path and the size of each file, and does not send back what is in it.

```bash
claude mcp add scenet -- uvx --from 'scenet[mcp]' scenet mcp --root ~/comics --output ~/comics/out
```

The model then writes only the document. In `folder`, it says which folder under the root the
document belongs to, and it tells you where the results are. It cannot see what is in the folder, so
tell it the name of the picture. These two options do not work over Streamable HTTP. See
[Folders](../reference/mcp.md#folders).

If the balloons are for people who are already in the picture, the model must also send the artwork
contract, the file that says where they are. See [Letter the people in your own
art](letter_the_figures_in_your_art.md#over-mcp).

## An API with structured output

Some APIs can force the model to answer in a form that you describe with a JSON Schema. Gemini's
`responseSchema` is one example. Give such an API the schema of a panel, and the answer always has
the right form:

```bash
scenet schema -o panel.schema.json
```

This schema describes what people write in a document. Scenet reads JSON as well as YAML (see
[Scenet JSON](../reference/language/json.md)), so save the answer as `name.panel.json` and compile
it as it is. What Python's `json.dumps` writes works too, with its tabs and its escaped emoji. If a
person wants to edit the document, `scenet convert name.panel.json --to yaml` turns it into YAML.

Ask the model to write `cast` and `panels` as [lists](../reference/language/scene.md#panels), where
each item has its `id`. Some tools sort the keys of a JSON file, which could change the order of
your panels. A list keeps its order.

That schema is made for editors, and uses conditions, patterns, limits and optional keys. The APIs
accept fewer of these things, and each provider accepts a different set. So for structured output,
use the **strict schema** instead:

```bash
scenet schema --strict -o panel.strict.json
scenet schema --strict --scene -o scene.strict.json
```

The strict schema describes the same language in a simpler form:

- `cast` and `panels` are lists, and each item has its `id`.
- Every object has all its keys. Where there is nothing to say, the value is `null`, and Scenet
  treats the key as if it were not there.
- A staging relation, a font and a panel on a page are written as mappings, with a name for each
  value.
- Text is always a string.
- There are no conditions, patterns or limits.
- In a scene, every panel is written in full, with no defaults beside `panels` and no `over`.
  Otherwise, the `null` of an empty key would remove what the panel inherits.

It uses only what the documentation of OpenAI, Anthropic and Gemini says they accept. We read those
pages on 2026-11-24, and [prior
art](../explanation/prior_art.md#structured-outputs--what-openai-anthropic-and-gemini-take-of-json-schema)
records what they say.

Then follow these steps:

1. Give the model the strict schema as its response format, and tell it what you want in the comic.
2. Save its answer as `page.scene.json`.
3. Run `scenet check page.scene.json`. Each finding gives its rule, its place and how to correct it.
   Give the findings to the model, and ask it to write the document again.
4. When `check` finds nothing more, run `scenet build page.scene.json`.

**Always check the answer**, with `scenet check` or the `validate` tool, even though it has the
right form. No schema can say that every character in `staging` is also in `cast`, or that the
`left_of` relations do not go round in a circle, and models often get these wrong. The strict schema
also leaves out the limits on sizes, the rules for identifiers, and which keys are allowed for a
character that is a figure in a picture.

**The API may refuse the schema because it is too large.** This depends on the provider. Anthropic's
documentation allows at most 24 optional parameters in a request, and 16 with a union type, and a
whole panel has more. We have [not measured this yet](https://github.com/creatoan/scenet/issues/11).
