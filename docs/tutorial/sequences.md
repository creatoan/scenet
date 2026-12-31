# Sequences

A comic is made of panels that follow one another. From one panel to the next, most things stay
the same: the people, the place, and who stands where. In a **scene** file, you write the shared
parts once, and then only what is different in each panel. You have already used several scenes in
this tour. This chapter explains how they work.

## What you will make

![A strip of 3 panels. Full shot. Alice, left, pointing; Bob, right, arms crossed. Alice: We need to talk. Medium close-up. Alice, left, pointing; Bob, right, arms crossed. Bob, whispering: Do we. Close-up, from a low angle. Bob, centre, hands on hips. Bob, shouting: Fine. Talk.](../images/gallery/12-sequence.strip.svg)

In each of the three panels, the camera is closer than in the one before. Alice says that they
need to talk. In a medium close-up, Bob whispers "Do we." Then, in a close-up from a low angle, he
puts his hands on his hips and shouts "Fine. Talk."

## A scene, panel by panel

A scene has a key named [`panels`](../reference/language/scene.md#panels). Under it, you give each
panel a name, in reading order.

You can write almost any key beside `panels:` instead of inside a panel. Every panel then uses it.
We say that the panels **inherit** it. Only two keys cannot be shared, `description` and `script`,
because they say what one panel shows and what is said in it.

A panel can also inherit from another panel. Name that panel in
[`over`](../reference/language/scene.md#over), and write only what is different.

```{code-block} yaml
:caption: talk.scene.yaml

# Consecutive panels share nearly everything. `over:` names a parent and states only
# the difference -- borrowed from OpenUSD composition arcs, where it means exactly
# this.
#
# Mappings merge recursively; lists replace wholesale. Anything alongside `panels:` is
# a default every panel inherits -- but the document's own keys at the top, which say
# which language it is written in and that it is a scene.
#
# The last panel is Bob's alone: `alice: null` leaves Alice out, and `staging: []` empties
# the list of relations, which all name her.

scenet: 1
kind: scene

panel: {size: [700, 560]}

cast:
  alice: {reference: alice, pose: pointing,     at: left_third}
  bob:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice ground_shared_with bob

panels:
  establishing:
    camera: {shot: full_shot}
    script:
      - say: {by: alice, text: "We need to talk."}

  reaction:
    over: establishing
    camera: {shot: medium_close_up}
    script:
      - say: {by: bob, text: "Do we.", kind: whisper}

  closer:
    over: reaction
    camera: {shot: close_up, angle: low}
    cast:
      alice: null
      bob: {pose: hands_on_hips, at: center}
    staging: []
    script:
      - say: {by: bob, text: "Fine. Talk.", kind: shout}
```

```bash
scenet build talk.scene.yaml --strip
```

```text
wrote talk.establishing.svg
wrote talk.reaction.svg
wrote talk.closer.svg
wrote talk.strip.svg
talk.scene.yaml:31:3: note: camera-retreated: [panel reaction] camera retreated to 56% of the requested 'medium_close_up' framing so the cast would fit across the panel
```

Scenet writes one SVG for each panel. The name of the SVG is the name of the file, followed by the
name of the panel. Because of `--strip`, Scenet also writes `talk.strip.svg`: a **strip**, with
all the panels side by side in reading order, as above.

## What a panel inherits

Scenet builds each panel in three steps. When the same key appears twice, the later step wins:

1. Scenet takes what you wrote beside `panels:`.
2. If the panel has an `over`, Scenet adds everything from the panel it names. That panel was
   built in the same three steps.
3. Scenet adds what you wrote in the panel itself.

Look at the panel `closer`, which writes `cast: {alice: null, bob: {pose: hands_on_hips, at:
center}}`. Bob keeps his puppet and his direction from the panel `reaction`. Only his pose and his
place change. `alice: null` takes Alice out of this panel.

Lists work differently. When a panel writes a list, such as `staging:` or `script:`, the new list
replaces the old one completely. This is why `reaction` has only Bob's line, and not Alice's line
as well. It is also why `staging: []` in `closer` leaves no relation at all. In short, **mappings
merge and lists replace**. (A mapping is a group of keys with their values, like `cast`.)

Two keys describe the file itself, so panels do not inherit them. `scenet: 1` is the version of
the language, and [`kind: scene`](../reference/language/document.md#kind) says that the file is a
scene. You write them at the top of the file. The language reference lists [a document's own
keys](../reference/language/document.md).

## Leaving something out

Sometimes a panel must not have something that it would inherit. Write `null` as its value, and it
is gone. In this example, Bob leaves the room. The second panel is `over` the first, and says
`bob: null`:

```{code-block} yaml
:caption: alone.scene.yaml

# Leaving someone out of a panel that would inherit them.
#
# Everything beside `panels:` is a default every panel takes, and a panel `over:` another
# takes all of it. To take something away, write it as `null`: JSON Merge Patch's rule.
# Here Bob leaves, and `cast: {bob: null}` leaves him out of the last panel.
#
# A staging relation naming him would go with him, and `scenet check` would note it, as
# the example "A relation left out" shows. This scene places its cast with `at:` alone, so
# there is none to lose.

panel: {size: [900, 600]}
camera: {shot: medium_shot}
setting: {place: office, time: day}

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

panels:
  meeting:
    script:
      - say: {by: bob, text: "I'll leave you to it."}
      - say: {by: alice, text: "Thanks, Bob."}

  alone:
    over: meeting
    cast:
      bob: null
    script:
      - say: {by: alice, text: "Finally.", kind: whisper}
```

![A strip of 2 panels. Medium shot. An office by day. Alice, centre left; Bob, centre right. Bob: I'll leave you to it. Alice: Thanks, Bob. Medium shot. An office by day. Alice, centre. Alice, whispering: Finally.](../images/gallery/49-leaving-someone-out.strip.svg)

You can use `null` with any key. `camera: null` removes an inherited camera, and `place: null`
removes an inherited place. [Chapter 10](your_own_art.md) uses both.

## The same scene, as lists

Order matters in two places in a scene. The panels are read in the order you write them, and the
camera is set for the first person in the cast. But some programs sort the keys of a file, and
would change both orders without telling you. The items of a list keep their order, so you can
write the panels and the cast as lists. Each item then gives its name as its
[`id`](../reference/language/scene.md#panelsid).

In a list, you cannot write `bob: null`. Write
[`remove: true`](../reference/language/cast.md#castremove) next to the person's
[`id`](../reference/language/cast.md#castid) instead:

```{code-block} yaml
:caption: alone-as-lists.scene.yaml

panel: {size: [900, 600]}
camera: {shot: medium_shot}
setting: {place: office, time: day}

cast:
  - {id: alice, reference: alice, at: left_third}
  - {id: bob, reference: bob, at: right_third, facing: left}

panels:
  - id: meeting
    script:
      - say: {by: bob, text: "I'll leave you to it."}
      - say: {by: alice, text: "Thanks, Bob."}

  - id: alone
    over: meeting
    cast: [{id: bob, remove: true}]
    script:
      - say: {by: alice, text: "Finally.", kind: whisper}
```

This is the same scene as above, and Scenet draws the same panels.

## What the compiler decided

**Each panel has its own camera.** Each of the three panels asks for a closer shot than the one
before. In `reaction`, both people are still in the picture, and they do not fit side by side in a
medium close-up. So the camera steps back. In `closer`, Bob is alone, and the camera stays as
close as the shot asks. The note gives the name of the panel, so you know which camera moved and
by how much. If you remove Alice from `reaction`, as shown in [Leaving something
out](#leaving-something-out), the camera of that panel does not need to step back.

**Scenet completes each panel before it places anything.** First, it writes out every panel in
full, with everything the panel inherits. Then it compiles each one like a file with a single
panel. The result is the same as if you had typed every key in every panel.

**`over` must name a panel that exists.** If you misspell the name, you get the error
[`composition`](../reference/diagnostics.md#composition), which lists the panels that exist:

```{scenet-example}
:gives: composition

cast:
  alice: {reference: alice}
panels:
  first: {}
  second: {over: frist}
```

**A sentence about somebody who is gone is left out.** Suppose a panel removes Bob but inherits
`alice left_of bob`. Scenet drops that sentence, and tells you with a
[`dropped-relation`](../reference/diagnostics.md#dropped-relation) note.

## Try it

- [A sequence](https://creatoan.github.io/scenet/playground/#example=sequence): this is the scene
  you built. Add a fourth panel with `over: closer` and an extreme close-up.
- [Leaving someone
  out](https://creatoan.github.io/scenet/playground/#example=leaving-someone-out): give the second
  panel its own shot, with `camera: {shot: close_up}`.

## Check it

```bash
scenet check talk.scene.yaml alone.scene.yaml
```

```text
talk.scene.yaml: ok
alone.scene.yaml: ok
```

`check` works out everything that each panel inherits. So it also finds the mistakes in inherited
parts, without drawing anything.

## What you learned

- The `panels` of a scene are written in reading order. What you write beside `panels:` is shared
  by all of them.
- With `over`, a panel inherits from another panel. Mappings merge, and lists replace.
- `null` removes something that a panel would inherit.
- `scenet build` writes one file for each panel. `--strip` also puts them side by side in one
  picture.

## Where to go next

- The next chapter, [Pages and print](pages_and_print.md), puts panels on a page.
- [Compile a sequence](../howto/compile_a_sequence.md) is a short guide to the same subject.
- The language reference has a page about [scenes](../reference/language/scene.md), which
  describes [`panels`](../reference/language/scene.md#panels) and
  [`over`](../reference/language/scene.md#over).
