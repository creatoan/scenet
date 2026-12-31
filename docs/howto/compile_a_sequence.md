# Compile a sequence of panels

Panels that follow each other are often almost the same: the same characters, in the same places,
with one thing changed. If you write everything again for each panel, it takes time, and sooner or
later a detail differs where it should not. Readers notice those mistakes.

Instead, write one panel in full, and in the next one write only what changes.

## `over:` — sparse override

```yaml
panels:
  establishing:
    camera: {shot: full_shot}
    cast:
      alice: {reference: alice, at: left_third}
      bob:   {reference: bob,   at: right_third, facing: left}
    staging:
      - alice left_of bob

  reaction:
    over: establishing        # same cast, same staging
    camera: {shot: close_up}  # move in
```

`reaction` is drawn over `establishing`: it has the same cast and the same staging, and only the
camera is different.

Scenet took the word `over` from [OpenUSD](../explanation/prior_art.md), a format for 3D scenes,
where it means the same: name a parent, then write the difference. In a comic script, you write
`@over:`; see [Write a panel as a comic script](write_a_comic_script.md#one-panel-over-another).

```python
import scenet

panels = scenet.compile("""
panels:
  establishing:
    camera: {shot: full_shot}
    cast:
      alice: {reference: alice, at: left_third}
      bob:   {reference: bob,   at: right_third, facing: left}
    staging: [alice left_of bob]
  reaction:
    over: establishing
    camera: {shot: close_up}
""").panels

# The cast came through untouched.
assert len(panels["reaction"].core.actors) == 2

# The camera did not: a close-up draws everybody larger.
establishing = panels["establishing"].core.actor("alice").transform.scale
reaction = panels["reaction"].core.actor("alice").transform.scale
assert reaction > establishing
```

## Merge rules

Scenet combines a panel with its parent by two rules:

- **Settings with names are combined one by one.** If you change the pose of one character, the rest
  of that character stays as it was, and so do the other characters.
- **A list is replaced as a whole.** If you write a `staging:` in a panel, it replaces the parent's
  entire list. You cannot add to the parent's list, because its items have no names by which Scenet
  could tell which one you mean.

```python
import scenet

panels = scenet.compile("""
panels:
  base:
    cast:
      alice: {reference: alice, pose: pointing, at: left_third}
      bob:   {reference: bob,   at: right_third}
    staging: [alice left_of bob]
  changed:
    over: base
    cast:
      alice: {pose: arms_crossed}
""").panels

alice = panels["changed"].core.actor("alice")

# `pose` was overridden; `reference` and `at` survived the merge.
assert alice.pose == "arms_crossed"
assert alice.reference == "alice"
```

### Leaving something out

A third rule removes something: **write `null` to leave out what the panel would inherit**. It works
for what comes from the panel it is `over:`, and for what comes from the scene's defaults. The rule
is the one of JSON Merge Patch ([RFC 7396](https://www.rfc-editor.org/rfc/rfc7396.html)).

When you leave out a character, Scenet also leaves out the staging lines that name them, since those
lines mean nothing without them. `scenet check` tells you about each one, with a `dropped-relation`
note.

```python
import scenet

panels = scenet.compile("""
cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third}
staging: [alice left_of bob]
panels:
  both: {}
  alone:
    cast: {bob: null}
""").panels

assert [actor.id for actor in panels["alone"].core.actors] == ["alice"]
```

There is one exception: a character who is left out but still heard. In the next example, Carol is
not drawn but speaks `off_panel`. The line `bob looking_at carol` still applies, and Bob turns
toward her side of the panel. The tail of her balloon also points to that side, the side where she
would have stood. In a comic script, `CAROL (OP)` does the same.

```python
import scenet

panels = scenet.compile("""
cast:
  bob:   {reference: bob,   at: right_third}
  carol: {reference: alice, at: left_third}
staging: [bob looking_at carol]
panels:
  both:
    script: [{say: {by: carol, text: Hello.}}]
  heard:
    cast: {carol: null}
    script: [{say: {by: carol, text: Over here!, off_panel: true}}]
""").panels

(bob,) = panels["heard"].core.actors
assert bob.gaze_aim[0] < 0  # toward the left, where she stood
```

A `null` inside a list has no special meaning, because Scenet replaces a list as a whole.

## Shared defaults

Whatever you write beside `panels:` is a default that every panel inherits. You can give the size of
the panels once, for example:

```python
import scenet

panels = scenet.compile("""
panel: {size: [1200, 500]}
camera: {shot: medium_shot}

panels:
  first:  {cast: {a: {reference: alice}}}
  second: {cast: {a: {reference: bob}}}
""").panels

assert all(result.core.width == 1200.0 for result in panels.values())
```

Three things are not inherited this way:

- **A `script`.** It is what one panel says, so Scenet refuses it beside `panels:`.
- **A [`description`](../reference/language/description.md#description).** It tells a reader who
  cannot see the picture what one panel shows. Scenet refuses it beside `panels:` too.
- **The [document's own keys](../reference/language/document.md)**, such as `scenet: 1`. They are
  about the file, not about a panel.

A panel drawn `over:` another does not take its parent's description either, because it is a
different picture. Write one for it, or Scenet generates one:

```python
from scenet import parse_scene

panels = parse_scene("""
cast: {a: {reference: alice}}
panels:
  first:  {description: Alice waits in the rain.}
  second: {over: first}
""")

assert panels["first"].description == "Alice waits in the rain."
assert panels["second"].description is None
```

[`direction`](../reference/language/direction.md#direction), which says which way the comic is read,
is for the whole document. Write it beside `panels:`, and every panel is read that way. If you write
it in a panel, Scenet refuses it as `panel-direction`, since a sequence is read in one direction
throughout:

```python
from scenet import Direction, parse_scene

panels = parse_scene("""
direction: rtl
cast: {a: {reference: alice}}
panels:
  first: {}
  second: {over: first}
""")

assert {panel.direction for panel in panels.values()} == {Direction.RTL}
```

## Chains and cycles

A panel can be over a panel that is itself over another, as many times as you like. If the panels go
round in a circle, Scenet reports an error:

```python
import scenet
from scenet import CompositionError

try:
    scenet.compile("panels: {a: {over: b}, b: {over: a}}").panels
except CompositionError as exc:
    assert "cyclic" in str(exc)
```

## Panels are compiled independently

Scenet compiles each panel on its own. The panels beside it do not change how it is laid out. So you
can use the same panel in another sequence and get the same picture.

## Rendering the whole thing

```bash
scenet build examples/gallery/12-sequence.scene.yaml --strip
```

This writes an SVG for each panel. With `--strip`, it also writes one more file with all the panels
side by side in reading order. If the sequence is read right to left, the first panel is on the
right. From Python, use {func}`render_strip <scenet.emit.strip.render_strip>`:

```python
import scenet
from scenet import render_strip

panels = scenet.compile("""
panels:
  one: {cast: {a: {reference: alice}}}
  two: {over: one, camera: {shot: close_up}}
""").panels

strip = render_strip([(name, result.core) for name, result in panels.items()])
assert strip.lstrip().startswith("<?xml")
```

The panels come in the order you wrote them, which is the order they are read in. Each one looks the
same in the strip as on its own. A character cropped by the edge of a panel does not run into the
space between the panels.

## What this is not

`over:` does not make an animation. There is nothing between two panels, and Scenet has no notion of
time. A sequence is a set of separate panels that share most of their description.

To arrange the same panels on a page, in rows and at different sizes, see [Compose a
page](compose_a_page.md).
