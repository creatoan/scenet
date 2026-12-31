# Add your own character

A character in Scenet is described in a text file, not drawn as a picture. The file gives a skeleton
and the simple shapes that go on its bones, and Scenet draws the figure from them. A pose is a set
of angles for the joints. So you describe the character once, and Scenet can draw it in any pose,
with any expression, facing either way.

We call this description a puppet. It is a file whose name ends in `.puppet.yaml`. Scenet comes with
two, `alice` and `bob`. This page explains a third, `pip`, which is in the gallery. Then it shows
how to use a puppet in a document, on the command line, in the playground, over MCP and from Python.

## The file

This is `examples/gallery/puppets/pip.puppet.yaml`, in full:

```{literalinclude} ../../examples/gallery/puppets/pip.puppet.yaml
:language: yaml
```

Your editor can check the file as you write it. The [VS Code
extension](editor_support.md#the-vs-code-extension) does this for every `*.puppet.yaml`. In another
editor that uses the YAML language server, put this on the first line:

```{code-block} yaml
:caption: Part of puppets/pip.puppet.yaml

# yaml-language-server: $schema=https://creatoan.github.io/scenet/schemas/puppet.schema.json
```

The editor then suggests the keys, the landmarks, the features of the face and their states. It
underlines a misspelt key, a missing landmark, a missing `standing_neutral`, and a part that is not
a complete bone, blob or shape. `scenet schema --puppet` prints the schema it uses.

Some mistakes your editor cannot see, such as landmarks in the wrong order or a joint that does not
exist. `scenet check` finds those. The table further down lists them all.

## Section by section

**`units_per_head`** sets the scale. You write every size in the file in the puppet's own units,
where one head is
100. Scenet converts them to the size of the panel. You do not write the height of the character:
     Scenet calculates it, in units and in heads.

```python
from pathlib import Path

from scenet import default_library, load_puppet

pip = load_puppet(Path("examples/gallery/puppets/pip.puppet.yaml"))
assert pip.total_height == 500.0
assert pip.heads_tall == 5.0
assert default_library().get("alice").heads_tall == 7.5
```

**`landmarks`** say how far down each part of the body is, measured from the top of the head. A shot
uses them to know where to crop: a medium shot, for example, cuts at the waist. You must give all
nine, because any shot may need any of them. `head_top` must be `0`, and the others must increase as
you go down.

**`joints`** are the points where the skeleton bends. Each joint has a parent, except the first,
called `root`. `root` is at the waist, unless you name another landmark in `root_landmark`.

The angle of a joint turns the bone that ends at it, and everything further along. If you bend
`elbow_r`, the upper arm turns, and the forearm and the hand go with it. A positive angle turns
toward the left of the screen. This is before Scenet mirrors the figure to make it face the other
way.

**`parts`** are what Scenet draws. A part is one of these:

- a bone: a rounded bar between two joints;
- a blob: a round shape at one joint, or beside it with an `offset`, like pip's knot of hair;
- a shape, for hair, an ear or clothes such as the hem of a coat: `at` a joint, with the `points` of its outline.
  Add `smooth: true` to round it.

Any part can have a `fill`, from `paper` to `ink`, and a `line`, from `none` to `bold`:

```{code-block} yaml
:caption: Part of a puppet file

parts:
  - {at: head, points: [[-54, -10], [0, -70], [54, -10], [0, -34]], smooth: true, fill: dark, line: thin}
```

In a panel with `palette: tinted`, a part with a `hue` is drawn in colour. The hues are `red`,
`orange`, `yellow`, `green`, `blue`, `purple`, `pink` and `brown`, and the part's `fill` says how
light the colour is. For skin, use `brown` and choose the fill.

Do not rely on hue alone to tell two characters apart. In black and white, two hues with the same
fill look the same, and some readers see no difference in colour either. Give the characters
different fills and different outlines.

When Scenet places characters and balloons, it uses only the outline around the parts. It spaces the
characters by that outline, and tries not to cover it with balloons.

**`anchors`** are points with a name. Scenet uses two of them for the layout: a balloon's tail aims
at `mouth`, and a character's look starts from `eyes`. `head_top` and `feet` are where the figure
begins and ends. You can add others for your own use.

**`face`** is the circle that no balloon may cover. A head is not exactly round, but a circle is
close enough, and much faster to check. Its `features` are what is drawn in it: brows, eyes, a nose,
a mouth. Each one follows a joint, at an offset, and has a size. Give those your character has, and
give both of a pair, such as the two eyes. See [faces](../reference/asset_contract.md#faces).

**`poses`** are sets of joint angles with a name. A joint you leave out keeps its angle at rest.
Every puppet must have the [core poses](../reference/language/puppet.md#the-core-vocabulary), so
that a document that uses only those works with any puppet. For a person, they are
`standing_neutral`, `arms_crossed`, `hands_on_hips`, `pointing`, `walking`, `running`, `sitting`,
`waving`, `shrugging` and `thinking`.

If your skeleton has the same joints as alice and bob, start from their angles. Then correct any
hand that has to touch something, such as the lap or the chin. To check a pose, imagine the figure
filled in black: you should still be able to tell it from the others. You can add more poses of your
own.

**`expressions`** are states of the face with a name: a brow raised, eyes wide, a mouth open. Every
puppet must have the core ones too, so it must have a face that can move: `neutral`, `happy`, `sad`,
`angry`, `surprise`, `scared`, `bored`, `coy`, `laughing` and `shouting`. A character with no
expression in the document gets `neutral`. The [asset
contract](../reference/asset_contract.md#the-expression-vocabulary-is-a-drawing-convention) lists
the states of each feature.

## Cast it in a document

Write the path of the file as the character's `reference`. The path starts from the folder the
document is in, as for a [font](../reference/language/lettering.md#letteringfont) or a
[picture](../reference/language/setting.md#settingimage):

```{code-block} yaml
:caption: Part of a panel beside puppets/pip.puppet.yaml

cast:
  alice: {reference: alice, at: left_third}
  pip:   {reference: puppets/pip.puppet.yaml, pose: waving, expression: happy}
```

- **If the reference ends in `.puppet.yaml`, it is a file.** Otherwise it is the name of a puppet
  that comes with Scenet. So `reference: alice` is always Scenet's own alice, whatever files are
  beside the document.
- **Write `/` between folders, and do not use an absolute path.** Scenet refuses an absolute path,
  so that you can move the document and its puppets together. It does not matter which folder you
  run `scenet` from. You do not have to call the folder `puppets/`.
- **Several documents can share a folder of characters**, with a path such as
  `../puppets/pip.puppet.yaml`. Scenet must then know the folder that contains them all. Put an
  empty file named `scenet.toml` in it, or name the folder with `--root`.
- **Scenet reads only the files that the cast names.** It ignores other puppet files beside the
  document. If several characters use the same file, it reads it once.
- **A character has only the poses and expressions of its own file.** `pip` can throw its arms up,
  with `arms_up`. Alice cannot, because her file has no such pose. If you ask for one that does not
  exist, `scenet check` lists those that do.
- **The Panel Core, the compiled panel, records the reference as you wrote it**:
  `puppets/pip.puppet.yaml`. Messages use the `name:` inside the file.

The gallery's `69-a-puppet-of-your-own.scene.yaml` shows pip beside alice, in every pose and with
every expression it has: [open it in the
playground](https://creatoan.github.io/scenet/playground/#example=a-puppet-of-your-own).

### On the command line

You have nothing to add. `scenet check` and `scenet build` read the puppet beside the document, as
they read fonts and pictures. `scenet build --watch` builds again when the puppet changes.

```bash
scenet check examples/gallery/69-a-puppet-of-your-own.scene.yaml
scenet build examples/gallery/69-a-puppet-of-your-own.scene.yaml -o out/
```

You cannot check a puppet file alone: `scenet check puppets/pip.puppet.yaml` is refused. Check a
document that uses the puppet.

### In the playground

**Puppet…** adds a `.puppet.yaml` file to the document's `puppets/` folder, and shows you the
`reference:` to write. The playground keeps the file only while the tab is open. The gallery's `pip`
is already there, and any document can use it.

### Over MCP

Send the file in `files`, under the path the document writes, as you send a picture. `validate`,
`compile` and `render` read it from there. If you give the same `files` to `list_puppets`, it lists
your puppet after Scenet's own, with its poses and expressions. See the [MCP
server](../reference/mcp.md).

### From Python

When you compile a document from text, give the puppet file in `base`, under the path the document
writes. The playground and the MCP server do the same:

```python
import scenet
from scenet.assets.contract import DEFAULT_LIBRARY_PATH

mine = (DEFAULT_LIBRARY_PATH / "bob.puppet.yaml").read_bytes()
result = scenet.compile_panel(
    "cast: {a: {reference: puppets/mine.puppet.yaml}}",
    base={"puppets/mine.puppet.yaml": mine},
)
assert result.core.actors[0].reference == "puppets/mine.puppet.yaml"
```

You can also build a library of puppets and use them by name. Load one file, read a whole folder, or
make the mapping yourself:

```python
import scenet
from scenet import PuppetLibrary, load_puppet
from scenet.assets.contract import DEFAULT_LIBRARY_PATH

alice = load_puppet(DEFAULT_LIBRARY_PATH / "alice.puppet.yaml")
assert alice.name == "alice"

library = PuppetLibrary.from_directory(DEFAULT_LIBRARY_PATH)
assert library.names() == ("alice", "bob")

result = scenet.compile_panel("cast: {a: {reference: alice}}", library=library)
assert result.core.actors[0].reference == "alice"
```

{meth}`from_directory <scenet.assets.contract.PuppetLibrary.from_directory>` reads every
`*.puppet.yaml` file in a folder. In such a library, a character's `reference` is the `name:`
written inside the file, and not the name of the file.

## Validation catches the mistakes you will actually make

A small mistake in a puppet file would give a figure that looks slightly wrong, and you would not
know why. So Scenet checks the whole file when it reads it:

| Mistake | Caught as |
|---|---|
| A landmark missing | "is missing landmarks [...]" |
| Landmarks out of order | "must increase downward from head_top to feet" |
| `head_top` not zero | "head_top must be 0, it is the origin" |
| The root joint not declared | "is not defined" |
| The root joint with a parent | "the root joint must have no parent" |
| Another joint with none | "every joint but the root must name its `parent`" |
| A joint naming a parent that does not exist | "names unknown parent" |
| Joints whose parents go round in a circle | "sits in a cycle" |
| A part, anchor, feature or pose naming a joint that does not exist | "references unknown joint" |
| `gaze.origin` not among the anchors | "is not a declared anchor" |
| A core pose or expression missing | "the puppet declares no 'pointing' of the poses every person declares" |
| One of a pair of features without the other | "is declared without its pair" |
| Expressions with no features to move | "declares expressions but no face features" |
| A part written with the keys of two kinds, or of none | "a part is a bone, ... or a shape" |
| A key misspelt, or written twice | "not a key a puppet has here", "appears twice" |
| Two files in one directory declaring the same `name:` | "duplicate puppet name" |

`scenet check` reports each of these as `puppet-file`. It also reports a path that is absolute, or
that leads to no file, in the same way. When you check a file, the finding is in the puppet file, at
the key that is wrong. When you check text, as the playground and the MCP server do, the finding is
on the line of the document that names the puppet, and its message gives the line of the puppet
file.

```python
import pydantic
import pytest

from scenet import PuppetSpec

with pytest.raises(pydantic.ValidationError, match="missing landmarks"):
    PuppetSpec.model_validate(
        {
            "name": "incomplete",
            "units_per_head": 100,
            "landmarks": {"head_top": 0, "feet": 700},
            "joints": {"root": {"parent": None, "offset": [0, 0]}},
            "face": {"joint": "root", "radius": 10},
        }
    )
```

## Make them different from each other

If you add several characters, give them different builds. Readers tell them apart more easily, and
you see layout problems that two identical figures would hide.

Scenet's own puppets are different for that reason. Both are 7.5 heads tall, but bob's head is 4%
larger, his shoulders are broader and his limbs are heavier. Pip is five heads tall. If the camera
scaled a figure wrongly, or if heads were aligned instead of feet, these differences would show it.

When characters of different heights stand together, use `ground_shared_with`, as example 69 does
with alice and pip. It puts their feet at the same level. Without it, Scenet frames each figure on
its own, with its head near the top of the panel. A child beside an adult would then float, with
both heads at the same height.

## What is not modelled

You can draw hair and clothes as shapes, each attached to a joint, with a fill, a line and a hue.
But a shape is rigid. It turns with its joint, and does not bend or fold as cloth does. A long coat
attached at the waist, for example, still hangs straight when the character sits.

The gallery's `80-umbrella-for-two.scene.yaml` has two dressed puppets, Alice in a raincoat and Bob
in a pullover:
[open it in the playground](https://creatoan.github.io/scenet/playground/#example=umbrella-for-two).

A puppet has no fingers: an arm ends where its last bone ends. It holds no objects. The face is a
circle with brows, eyes, a nose and a mouth, and its expressions use a fixed list of states.

This is enough for Scenet to place the characters and draw figures that are easy to read. The part
of Scenet that places things uses only outlines and points, and never the drawing. So more detailed
artwork could later replace these figures without changing how the panels are laid out.
