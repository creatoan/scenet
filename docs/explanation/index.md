# About Scenet

These pages explain why Scenet exists, what it does today, what changed in each release, and why it
is built the way it is. You do not need them to use Scenet.

| | |
|---|---|
| [Why Scenet](why.md) | What Scenet is, who it is for, why you might use it, and what it does not do |
| [What Scenet does today](status.md) | Every feature, with the release it arrived in |
| [What's new](whats_new.md) | The changes in each release |
| [Design decisions](design_decisions.md) | The important choices, by theme, with the reason for each and what it costs |
| [Security model](security_model.md) | What is safe when a file comes from a stranger, what is not, and the test behind each guarantee |
| [Who owns what you build](licensing.md) | The pages you build are yours. The licences of what Scenet ships, in plain words |
| [Lettering faces, side by side](lettering_faces.md) | The same comic page lettered in three free fonts, to compare them |
| [Prior art](prior_art.md) | Earlier work that Scenet learned from, and what it chose not to use |
| [Design notes](design_notes/index.md) | Notes written while a decision was being made, kept as they were |

## How Scenet works

Scenet turns your file into a picture in three steps:

```
*.panel.yaml  →  checked description  →  layout (.core.json)  →  picture (.svg)
 you write it      1. read                2. place                3. draw
```

1. **Read.** Scenet reads your file and checks it for mistakes. Nothing has a position yet.
2. **Place.** Scenet works out the position and size of everything. In this step it knows each
   character only as a few shapes and points, such as an outline, a face and a mouth. It never looks
   at a drawing.
3. **Draw.** Scenet draws what the second step decided, and changes none of it.

The result of the second step is called **[Panel Core](../reference/panel_core.md)**. It is a file
of numbers and names, which Scenet can write out for you. This has three uses:

- **You can read the layout** without having to read SVG.
- **You can adjust the layout by hand**, for example move one balloon, and have Scenet draw it again.
- **The project's tests can compare layouts.** The numbers change only when something in the picture
  really moves or changes size. The text of an SVG file also changes for reasons nobody can see.

The idea comes from Vega-Lite, a language for charts, which also translates a short description into
a detailed one before it draws.

## What Scenet leaves out on purpose

- **It uses no image model**, at any step. You can always find out why a picture looks as it does,
  and an image model would end that. Scenet can
  [export files for image models](../howto/export_for_image_models.md), but it never runs one.
- **It does not interpret descriptions.** Scenet keeps the descriptions in a comic script and draws
  nothing from them. If it guessed what "a rainy street corner" looks like, you could not predict
  the picture.
- **It does not search for a path for balloon tails.** Path-finding methods such as A\* give a line
  with corners. A tail drawn by hand is one short stroke that gets thinner, so Scenet draws that.
- **There is no second compiler for the browser.** The playground runs the same Python program as
  the command line. [Use the playground](../howto/use_the_playground.md#the-compiler-it-runs) says
  how.

[Design decisions](design_decisions.md) and [Prior art](prior_art.md) give the full reasons.

```{toctree}
:hidden:
:maxdepth: 1

why
status
whats_new
design_decisions
security_model
licensing
lettering_faces
prior_art
design_notes/index
```
