# Scenet

**The comic compiler. Script in, lettered pages out.**

Write what is in a comic panel. Scenet works out where everything goes, and draws it.

[![CI](https://github.com/creatoan/scenet/actions/workflows/ci.yml/badge.svg)](https://github.com/creatoan/scenet/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/scenet.svg)](https://pypi.org/project/scenet/)
[![Python](https://img.shields.io/pypi/pyversions/scenet.svg)](https://pypi.org/project/scenet/)
[![License: 0BSD](https://img.shields.io/badge/License-0BSD-brightgreen.svg)](https://github.com/creatoan/scenet/blob/main/LICENSE)

![A comic page of four panels. In the rain, Alice shouts at Bob: You forgot your umbrella! Bob smiles: We can share yours. Alice, sweating, thinks: Mine? Thunder: KRAKOOM. They run off together, laughing, and Bob shouts: RUN!](https://raw.githubusercontent.com/creatoan/scenet/main/docs/images/gallery/80-umbrella-for-two.page-1.svg)

*[An umbrella for two](https://github.com/creatoan/scenet/blob/main/examples/gallery/80-umbrella-for-two.scene.yaml),
exactly as `scenet build` draws it from one YAML file.
[Open it in the playground](https://creatoan.github.io/scenet/playground/#example=umbrella-for-two).*

- **Comics from text**, for developers and models: describe a panel, a sequence or a page in
  YAML or JSON, and Scenet lays it out and letters it, the same way every time.
- **Lettering for art you already have**: say where the faces and mouths are, and Scenet adds
  balloons in reading order, left to right or right to left, with a PDF for print and output a
  screen reader can read.
- **Storyboards from scripts**: give it a comic script and say who is who, and it draws the
  panels and pages with the dialogue lettered.

No image model is involved; Scenet can export each panel for one, and runs none.

**[Try the playground](https://creatoan.github.io/scenet/playground/)** ·
**[See the gallery](https://creatoan.github.io/scenet/gallery.html)** ·
**[Install](https://creatoan.github.io/scenet/howto/install.html)**

**This project is deliberately AI-generated.** Its architecture, code, tests and documentation
are almost entirely written by AI, under human direction, checked by automated tests and AI
review. It is a personal training ground for learning to work with AI coding tools, so treat it
accordingly.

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

![Alice points at Bob, saying "You forgot your umbrella!"; Bob, arms crossed, answers "I know."](https://raw.githubusercontent.com/creatoan/scenet/main/docs/images/gallery/01-two-characters.svg)

Scenet decided how large to draw Alice and Bob for a medium shot, and where exactly they stand. It
made each balloon large enough for its words, kept it off the faces, and pointed its tail at the
mouth of the person speaking.
[Open this panel in the playground](https://creatoan.github.io/scenet/playground/#example=two-characters)
and change it.

## Where to start

- **Discover**: [the gallery](https://creatoan.github.io/scenet/gallery.html) shows every example
  next to the text it was made from. There is also a list of [what Scenet does today](https://creatoan.github.io/scenet/explanation/status.html).
- **Write comics**: [the author's tour](https://creatoan.github.io/scenet/tutorial/index.html),
  twelve chapters that go from a first panel to a printed page, then
  [the language reference](https://creatoan.github.io/scenet/reference/language/index.html).
- **Build with Python**: [Learn Scenet from Python](https://creatoan.github.io/scenet/tutorial/python/index.html),
  then [the Python API](https://creatoan.github.io/scenet/reference/api/index.html).
- **Drive from a model**: [how to have a chat model or an AI agent write the panels](https://creatoan.github.io/scenet/howto/drive_from_a_model.html).
- **Accept files from other people**: [the security model](https://creatoan.github.io/scenet/explanation/security_model.html)
  says what is safe, what is not, and which precautions to take.
- **Contribute**: [the contributor's guide](https://github.com/creatoan/scenet/blob/main/CONTRIBUTING.md)
  and [the maintainer's documentation](https://creatoan.github.io/scenet/maintainer/index.html).

## Install

```bash
pip install scenet
```

You need Python 3.12 or newer. There are no system libraries and no fonts to install.
[The install guide](https://creatoan.github.io/scenet/howto/install.html) covers the other ways to
install Scenet, and its optional parts.

<!-- mcp-name: io.github.creatoan/scenet -->

## Why

[Why Scenet](https://creatoan.github.io/scenet/explanation/why.html) explains who Scenet is for,
when to use it rather than a drawing program or an image model, and what it does not do.
[What's new](https://creatoan.github.io/scenet/explanation/whats_new.html) lists the changes in
each release.

## License

[0BSD](https://github.com/creatoan/scenet/blob/main/LICENSE): use Scenet for anything, with no
notice to keep. Anyone may write another program that reads the same files. Third-party components are listed in
[THIRD_PARTY_NOTICES.md](https://github.com/creatoan/scenet/blob/main/THIRD_PARTY_NOTICES.md).
The pages you build are yours, to sell or print with no credit owed:
[who owns what you build](https://creatoan.github.io/scenet/explanation/licensing.html).
