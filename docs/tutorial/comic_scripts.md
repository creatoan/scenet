# Comic scripts

Before anybody draws a comic, a writer usually writes a script. It has a heading for each page and
each panel, a few words that tell the artist what the panel shows, and then the dialogue. Scenet
can read a script written in this way and make the panels and pages from it. In this chapter, you
write a story like the ones in the last two chapters, but as a script.

## What you will make

![A page of 2 panels. Alice and Bob face each other on a rainy street corner. She is exasperated. ALICE: You forgot your umbrella! BOB: I know. Closer now. Bob will not meet her eye. BOB, whispering: I left it on purpose. ALICE, shouting: You what?!](../images/gallery/13-comic-script.page-1.svg)

This page has two panels. Alice and Bob stand on a street corner. In the second panel the camera
is closer: Bob whispers that he left his umbrella on purpose, and Alice shouts at him.

## A script

Save this in a file whose name ends in `.script`. The part between the two `---` lines is called
the **front matter**. It is written in YAML, and it holds what all the panels share, like the part
beside `panels:` in a scene. The script itself comes after it.

```{code-block} scenet-script
:caption: umbrella.script

---
panel:
  size: [900, 640]
cast:
  ALICE: {reference: alice, pose: pointing,     at: left_third}
  BOB:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}
setting: {place: street, weather: rain}
staging:
  - ALICE left_of BOB
  - ALICE looking_at BOB
  - ALICE ground_shared_with BOB
---

PAGE ONE

PANEL 1
@shot: full_shot
Alice and Bob face each other on a rainy street corner. She is exasperated.

ALICE
You forgot your umbrella!

BOB
I know.

PANEL 2
@shot: medium_close_up
Closer now. Bob will not meet her eye.

BOB (whisper)
I left it on purpose.

ALICE (shouting)
You what?!
```

```bash
scenet build umbrella.script
```

```text
wrote umbrella.1.svg
wrote umbrella.2.svg
wrote umbrella.page-1.svg
umbrella.script:26:1: note: camera-retreated: [panel 2] camera retreated to 59% of the requested 'medium_close_up' framing so the cast would fit across the panel
```

The panels are named after their numbers, `1` and `2`. You see these names in the files and in the
notes.

This is what each line means:

| Line | What it means |
|---|---|
| `PAGE ONE` | A new page starts. The panels that follow are on this page. |
| `PANEL 1` | A new panel starts. Its name is its number. |
| `@shot: full_shot` | This is a **directive**: it sets a key of the panel. This one sets the [`camera.shot`](../reference/language/camera.md#camerashot). |
| `Alice and Bob face each other...` | This text is for the artist. Scenet draws nothing from it, and keeps it as the [`description`](../reference/language/description.md) of the panel. |
| `ALICE` | This is a **cue**: the name of somebody in the cast, alone on its line. Alice says the lines that follow. |
| `BOB (whisper)` | This cue has a word in brackets, which gives the [`kind`](../reference/language/script.md#saykind) of the balloon. |

A cue must be in capitals, so the names in the front matter are in capitals too: `ALICE` and
`BOB`. This is how Scenet knows which lines are dialogue and which are for the artist.

## Directives

A line that starts with `@` sets one key of the panel it is in. `@shot` and `@angle` set the
camera, like `camera: {shot: ...}` and `camera: {angle: ...}` in a scene. For any other key at the
top level of a panel, write `@`, the name of the key, and its value in YAML. For example:
`@setting: {place: shore, time: dusk}`, `@lettering: {size: 30}` or `@palette: tinted`.

Three directives have a special meaning in a script:

| Directive | What it does |
|---|---|
| `@tiers: 2 1` | Write it just after a PAGE heading. It says how many panels each row of the page has, from the top. |
| `@over: 1` | This panel inherits from panel 1, like `over:` in a scene. |
| `@cast: {BOB: null}` | This changes the cast for this panel only. Here, it removes Bob. |

In [the language reference](../reference/language/index.md), the description of each key has a row
named "Where", which gives its directive.

A script can also have captions, sounds and other kinds of line:

- `CAPTION: Midnight.` is a caption.
- `SFX: KRAK` is a sound.
- `ALICE (OP)` is a voice from off panel.
- `BOB (small)` is a line that Bob mutters.

[Write a comic script](../howto/write_a_comic_script.md#the-rules) gives all the rules.

## A script as publishers ask for it

Some publishers ask for a particular format. In the format of Dark Horse, every piece of text has
a number. The description of a panel is on the same line as its heading, and the heading of a page
says how many panels the page has:

```{code-block} scenet-script
:caption: lighthouse.script

---
panel:
  size: [900, 640]
cast:
  MAYA: {reference: alice, pose: pointing,     at: left_third}
  THEO: {reference: bob,   pose: arms_crossed, at: right_third, facing: left}
staging:
  - MAYA left_of THEO
  - MAYA looking_at THEO
  - MAYA ground_shared_with THEO
---
Margo Wren
14 Harbour Lane, Port Ellis

The Lighthouse, Issue 1

PAGE ONE (three panels)

Panel 1. Dusk on the cliff path. Maya has climbed the last of the steps; Theo waits by the door.
@shot: full_shot
@setting: {place: shore, time: dusk}

CAP:
Port Ellis. The night the lamp went out.

MAYA:
Theo? The lamp is out --

THEO:
-- because somebody forgot the oil.

KEEPER (OP):
Who's up there?

Panel 2. Closer. Maya points back down the path, furious.
@shot: medium_shot
@setting: {place: shore, time: dusk}

1. MAYA (burst):
Somebody!

2. THEO (whisper): I was going to fetch it.

Panel 3. Inside, the lamp blazes again. Both of them squint into the light.
@cast: {MAYA: {}}
@shot: medium_shot
@setting: {place: room, time: night}

SFX (THEO, large): FWOOMP

CAP/MAYA
“-- and that was how the harbour got its light back.”
```

![A page of 3 panels. Dusk on the cliff path. Maya has climbed the last of the steps; Theo waits by the door. Caption: Port Ellis. The night the lamp went out. MAYA: Theo? The lamp is out -- THEO: -- because somebody forgot the oil. KEEPER, off panel: Who's up there? Closer. Maya points back down the path, furious. MAYA, shouting: Somebody! THEO, whispering: I was going to fetch it. Inside, the lamp blazes again. Both of them squint into the light. Sound effect, from THEO: FWOOMP. MAYA, caption: -- and that was how the harbour got its light back.](../images/gallery/31-dark-horse.page-1.svg)

The lines before the first PAGE heading are the title page, with the name of the writer and the
title. Scenet keeps them, but does nothing with them. `KEEPER (OP)` speaks from off panel. `CAP:`
starts a caption, whose text is on the next line.

## What the compiler decided

**A script becomes a scene.** The front matter is the part that all the panels share. Each panel
heading makes a panel, and each page heading makes a page. After that, Scenet does exactly what it
did in the last two chapters, with the same layout and the same lettering.

**Scenet does not interpret the text for the artist.** The script says "She is exasperated", but
that draws nothing. To make Alice look angry, give her an expression:
`@cast: {ALICE: {expression: angry}}`. The text for the artist becomes the description of the
panel, which a screen reader says aloud.

**A cue must name somebody in the cast.** Suppose a line has a name in capitals that is not in the
cast of the panel, and there is no `(OP)` after it. Scenet keeps it as text for the artist. It
also gives you a [`looks-like-dialogue`](../reference/diagnostics.md#looks-like-dialogue) note,
because you may have meant it as dialogue.

**Scenet counts the panels of a page.** If the heading says `PAGE ONE (three panels)` but the page
has two, you get a [`panel-count`](../reference/diagnostics.md#panel-count) note:

```{scenet-example}
:kind: script
:gives: panel-count

---
cast:
  ALICE: {reference: alice}
---
PAGE ONE (three panels)

PANEL 1
ALICE
One.

PANEL 2
ALICE
Two.
```

## Try it

- [A comic script](https://creatoan.github.io/scenet/playground/#example=comic-script): this is
  the script you wrote. Add `@angle: low` under `PANEL 2`.
- [Dark Horse format](https://creatoan.github.io/scenet/playground/#example=dark-horse): in one of
  the cues, change `(burst)` to `(whisper)`.
- [Une planche](https://creatoan.github.io/scenet/playground/#example=planche): this is the same
  story as a French script. The panels are called `CASE`, and the shots have French names.
- [A script in Markdown](https://creatoan.github.io/scenet/playground/#example=a-markdown-script):
  the headings start with `#` and the labels are in bold, as in many note-taking apps.
- [A manga script](https://creatoan.github.io/scenet/playground/#example=a-manga-script): this one
  is read from right to left, which is the subject of [chapter 11](right_to_left.md).
- [French shots,
  abbreviated](https://creatoan.github.io/scenet/playground/#example=french-shots-abbreviated):
  this script uses the short French names of the shots, such as PE, PM and PA.
- [French shots in
  full](https://creatoan.github.io/scenet/playground/#example=french-shots-in-full): the panels
  are called `VIGNETTE`, and the captions `CARTOUCHE`.
- [Written like a
  screenplay](https://creatoan.github.io/scenet/playground/#example=written-like-a-screenplay):
  this script has scene headings, `(V.O.)` and `(O.S.)`, as in a film script.
- [A letterer's script](https://creatoan.github.io/scenet/playground/#example=a-letterers-script):
  every piece of text has a number, in reading order, and every caption says what kind it is.

## Check it

```bash
scenet check umbrella.script lighthouse.script
```

```text
umbrella.script: ok
lighthouse.script: ok
```

When something is wrong in a script, the message gives the line of the script that caused it.

## What you learned

- A comic script starts with the front matter, in YAML. Then come the pages, the panels, the text
  for the artist and the dialogue.
- A cue is the name of somebody in the cast, in capitals. After it, you can give the kind of the
  balloon in brackets, or write `(small)` or `(OP)`.
- A directive starts with `@` and sets a key of the panel. `@tiers`, `@over` and `@cast` have a
  special meaning in scripts.
- The text for the artist becomes the description of the panel. Scenet draws nothing from it.
- Scenet also reads scripts in the Dark Horse format, in Markdown, in French, for manga, in the
  style of a screenplay, and with numbered text for a letterer.

## Where to go next

- The next chapter is [Your own art and characters](your_own_art.md).
- [Write a comic script](../howto/write_a_comic_script.md) shows every form that a script can
  take.
- The language reference has a page about the [`script`](../reference/language/script.md). For
  each kind of line, it shows how to write it in a comic script.
