# Scenet

**The comic compiler. Script in, lettered pages out.**

Write what is in a comic panel. Scenet works out where everything goes, and draws it.

![A comic page of four panels. In the rain, Alice shouts at Bob: You forgot your umbrella! Bob smiles: We can share yours. Alice, sweating, thinks: Mine? Thunder: KRAKOOM. They run off together, laughing, and Bob shouts: RUN!](images/gallery/80-umbrella-for-two.page-1.svg)

*[An umbrella for two](gallery.md#an-umbrella-for-two), exactly as `scenet build` draws it from one YAML file.
[Open it in the playground](https://creatoan.github.io/scenet/playground/#example=umbrella-for-two).*

- **Comics from text**, for developers and models: describe a panel, a sequence or a page in
  YAML or JSON, and Scenet lays it out and letters it, the same way every time.
- **Lettering for art you already have**: say where the faces and mouths are, and Scenet adds
  balloons in reading order, left to right or right to left, with a PDF for print and output a
  screen reader can read.
- **Storyboards from scripts**: give it a comic script and say who is who, and it draws the
  panels and pages with the dialogue lettered.

No image model is involved; Scenet can export each panel for one, and runs none.

:::{div} scenet-hero-buttons
```{button-link} https://creatoan.github.io/scenet/playground/
:color: primary
:shadow:

Try the playground
```

```{button-ref} gallery
:ref-type: doc
:color: secondary
:outline:

See the gallery
```

```{button-ref} howto/install
:ref-type: doc
:color: secondary
:outline:

Install
```
:::

:::{div} scenet-notice
**This project is deliberately AI-generated.** Its architecture, code, tests and documentation
are almost entirely written by AI, under human direction, checked by automated tests and AI
review. It is a personal training ground for learning to work with AI coding tools, so treat it
accordingly.
:::

## See it work

You write what is in the panel. You never have to work out a position in numbers:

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

This is the picture `scenet build` makes from it:

![Alice points at Bob, saying "You forgot your umbrella!"; Bob, arms crossed, answers "I know."](images/gallery/01-two-characters.svg)

Scenet decided how large to draw Alice and Bob for a medium shot, and where exactly they stand. It
made each balloon large enough for its words, kept it off the faces, and pointed its tail at the
mouth of the person speaking.

```{button-link} https://creatoan.github.io/scenet/playground/#src=XZBBboQwDEX3OYXLmlZ0V3GDHqGqqsiAgWgAI8doSivuXoeMqmmziv39X_yz4kJT7QBi-KIa3p-rqirhpao-nGtxJsFTHFlrmKkL2-xTkcSoScIptGb8FupJaEn3s1XCytGKlcOiYRlKSAcNM1GvXscg3WH-hpvahHu_tdJ09qPM0bfCMVJXnn4Jw3gDlNBja_AMPZyLikOqDfyY98jPcZ-o913miw161H_CILwtnYVEoc5fg47ngIuthFUzOOJuiZv9N6rSpy1WvPEGPcvACjtvAtvcCE0TPhT2G2fAGpRXn5f9S7qFvpFe4bLw9ak43A8
:color: primary
:shadow:

Open this panel in the playground, and change it
```

## Where to start

::::{grid} 1 1 2 3
:gutter: 3

:::{grid-item-card} Discover
:link: gallery
:link-type: doc

[The gallery](gallery.md) shows every example next to the text it was made from. You can change
any of them in the [playground](https://creatoan.github.io/scenet/playground/). There is also a
list of [what Scenet does today](explanation/status.md).
:::

:::{grid-item-card} Write comics
:link: tutorial/index
:link-type: doc

[The author's tour](tutorial/index.md) has twelve chapters, from a first panel to a printed page.
[The guides](howto/index.md) each explain one job. [The language reference](reference/language/index.md)
describes everything you can write in a file.
:::

:::{grid-item-card} Build with Python
:link: tutorial/python/index
:link-type: doc

[Learn Scenet from Python](tutorial/python/index.md) has five chapters, from `pip install` to
pictures that are built automatically. [The Python API](reference/api/index.md) describes every
function and class.
:::

:::{grid-item-card} Drive from a model
:link: howto/drive_from_a_model
:link-type: doc

[Drive Scenet from a model](howto/drive_from_a_model.md) explains how to have a chat model or an
AI agent write the panels. Scenet tells the model about its mistakes, so the model can fix them.
:::

:::{grid-item-card} Contribute
:link: maintainer/index
:link-type: doc

Read [the contributor's guide](https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md), then
[how the project is built and tested](maintainer/index.md).
:::
::::

## Why it exists

[Why Scenet](explanation/why.md) explains who Scenet is for, when to use it rather than a drawing
program or an image model, and what it does not do. [What's new](explanation/whats_new.md) lists the
changes in each release.

Scenet is free to use for anything, under the
[0BSD licence](https://github.com/creatoan/scenet/blob/main/LICENSE). The pages you make with it are
yours: see [Who owns what you build](explanation/licensing.md).

```{toctree}
:hidden:
:maxdepth: 2

Learn <tutorial/index>
Guides <howto/index>
Language <reference/index>
Python API <reference/api/index>
Gallery <gallery>
Playground <https://creatoan.github.io/scenet/playground/>
About <explanation/index>
```
