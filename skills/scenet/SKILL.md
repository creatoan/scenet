---
name: scenet
description: >-
  Writes and compiles Scenet documents: semantic descriptions of a comic panel (who is
  in it, how they stand, the camera shot, what they say) that a deterministic compiler
  turns into SVG, with no image model involved. Use when the user wants a comic panel,
  comic strip, storyboard frame or a scene of characters talking drawn as SVG; when
  they hand you a comic script (PAGE ONE, PANEL 1, character cues and dialogue) to turn
  into pictures; or when editing *.panel.yaml, *.scene.yaml or *.script files. Not for
  photorealistic, painted or freely drawn images.
license: 0BSD
compatibility: >-
  Writing a document needs nothing. Checking and compiling it needs Python 3.12+ and the
  scenet package (pip install scenet); the optional MCP server needs pip install
  'scenet[mcp]'.
---

# Scenet

> **This project is deliberately AI-generated.** Its architecture, code, tests and documentation
> are almost entirely written by AI, under human direction, checked by automated tests and AI
> review. It is a personal training ground for learning to work with AI coding tools, so treat it
> accordingly.

Scenet compiles a description of **what is in** a comic panel into SVG. You never place
anything — no coordinates, no pixel sizes, no balloon positions. The compiler decides
every one of them, deterministically: the same document always gives the same picture.

The pages you build are the user's: they may sell or print them with no credit owed, and the
bundled puppets, backdrops and fonts carry no restriction on a comic made with them. The
licences the package ships are listed at
https://creatoan.github.io/scenet/explanation/licensing.html.

## Start here

**Read `references/core.md` first**, and only that to begin with: under 6,000 tokens, it is
the loop, the finding format, every enumeration and key, one panel, one scene, one comic
script, the shipped puppets and what cannot be drawn. It is enough to write a first valid
panel. The other references are large; read one heading of them when the core is not enough,
and search them rather than reading them through:

| When you need | Read |
|---|---|
| What a key means, its type and default | `references/language.md`, the heading of the key |
| What the camera frames | `references/shot-types.md` |
| The comic-script format, French scripts, pages | `references/comic-script.md` |
| What a rule means, and its fix | `references/diagnostics.md`, the heading of the rule |
| Which poses and expressions a puppet has | `references/characters.md` |

Start from the closest worked example in `assets/gallery/` rather than from nothing;
`assets/gallery/manifest.yaml` lists them by theme, with a one-sentence summary each. Every
one is known to compile. An entry's `notes:` names the notes it gives, which are no fault;
those grouped under "What Scenet tells you" give theirs on purpose, so start from another.

## The loop

1. Write the document: YAML (`name.panel.yaml`, or `name.scene.yaml` for several panels) for
   the whole language, or a comic script (`name.script`) when the story comes first.
2. Run `scenet check FILE`. Each finding is `FILE:LINE:COLUMN: RULE: MESSAGE`, or
   `FILE:LINE:COLUMN: note: RULE: MESSAGE` for a note. `--format json` gives them as a list of
   flat objects, with `allowed` and `suggestion`. `-` reads the document from standard input;
   add `--stdin-kind script` for a comic script.
3. Fix the findings and check again, until it prints `FILE: ok`. A later stage runs only
   when the earlier ones pass, so one run may not show every fault.
4. Run `scenet build FILE` to write the SVG. `--core` also writes the resolved layout as
   JSON; `--debug` writes an overlay showing why things went where they did; `--pdf` writes a
   print PDF, lettering on the black plate.

`scenet check --deep` also runs the solver, which catches layout and balloon-placement
failures the cheap check cannot see, and reports what the compiler decided, as notes.

When the Scenet MCP tools are connected — `get_spec`, `list_puppets`, `validate`,
`compile`, `render` — use them instead of the shell. They run the same checks, on text
rather than files, and `get_spec` with no argument returns the core.

If `scenet` is not installed: `pip install scenet`, or run it once with
`uvx scenet check FILE`.

## A minimal panel

```yaml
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
