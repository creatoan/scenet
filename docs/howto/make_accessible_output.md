# Make a panel a screen reader can read

A screen reader is a program that reads the screen aloud, for people who cannot see it. Every SVG
that Scenet writes has words for it. It says what each panel shows, then everything that is said in
the panel, in reading order. You do not have to turn anything on.

This page explains what is in the file, how to write the description yourself, how to put the
picture in a web page so that the words are read, and how to check the result.

## What is in the file

Each panel is one image, marked `role="img"`. Its words are in one `<title>`, the first thing inside
it:

```xml
<svg xmlns="http://www.w3.org/2000/svg" role="img">
  <title>Long shot. A street at night, in the rain. Alice, left, pointing, looking at Bob; Bob, right, arms crossed. Caption: Midnight. The corner of Fifth. Alice: You forgot your umbrella!</title>
  <!-- the panel, drawn as ever -->
</svg>
```

**It starts with the description of the panel.** You can write it yourself. In a comic script, it is
the panel's prose. Otherwise Scenet generates it. It gives the shot, the place, the time of day and
the weather. Then it names each character in reading order, with its place, its pose, its expression
and marks, and whom it looks at.

The place is `left`, `centre` or `right`, each a third of the panel. When two characters are in the
same third, Scenet uses words that tell them apart, such as `far left` and `left of centre`, or
`centre left` and `centre right`. In a comic read right to left, Scenet names the characters from
the right, but `left` still means the left of the picture.

If you need the description by itself, take it from the field `description` of the [Panel
Core](../reference/panel_core.md#the-words).

**Then comes everything that is said, in reading order.** Every balloon, caption and sound effect
says who speaks and how, as in `Bob, whispering: I know.` This is the order that the [Panel
Core](../reference/panel_core.md#the-words) keeps. A sound effect is read in its place in the story,
even though it is drawn behind the balloons.

When a caption is somebody's speech, the words depend on whether that character is drawn in the
panel. If so, it is `Maya, caption: Hello.` If not, it is `Maya, off panel: Hello.` A character is
drawn when the panel stages them, or when they speak in it. A character who appears only in a
`CAP/MAYA` line is not drawn. The playground's **Screen reader** tab and the semantics file for
image models use the same words.

Some details matter if you work with the SVG:

- **All the words are in the image's name, the `<title>`.** Screen readers always read the name of
  an image, and often skip its separate description. There is only one text on purpose: when we used
  a `<title>` and a `<desc>` through `aria-labelledby`, the NVDA screen reader read the words twice.
  See the results below.
- **The `<title>` needs no id.** In a web page with several SVGs, `getElementById` finds only the
  first element with an id. With ids, one panel could be read with the words of another.
- **Nothing inside the panel has a name.** A screen reader does not look inside an image, so it
  would never read the name of a balloon.
- **The letters are still drawn as shapes.** With `--live-text`, they are text, but inside the
  image, so they are not read a second time.
- **A PDF made with `--live-text`** has text you can search and copy. It does not have the structure
  that a tagged PDF, or PDF/UA, has.
- **The words also appear as a tooltip.** A browser shows the `<title>` of an SVG when you hold the
  pointer over it.

A [strip](compile_a_sequence.md#rendering-the-whole-thing) or a [page](compose_a_page.md) is a group
with a name, `role="group"`. It holds one image for each panel, in reading order. An inset is
included, and is read first if it has `read: before`. The background sheet and the white borders
around insets are hidden from the screen reader.

A page or a strip read right to left is drawn from the right, but the file still lists the panels in
reading order. So a screen reader reads them in the right order. We tested only pages read left to
right with a screen reader, but what it receives does not depend on the direction.

The debug overlay has none of these words. It is a tool for finding problems, and its labels are
ordinary text.

```python
from xml.etree import ElementTree

import scenet
from scenet import render

core = scenet.compile_panel("""
cast:
  alice: {reference: alice, at: left_third}
  bob: {reference: bob, at: right_third, facing: left}
script:
  - say: {by: alice, text: You forgot your umbrella!}
  - say: {by: bob, text: I know., kind: whisper}
""").core

root = ElementTree.fromstring(render(core))
assert root.get("role") == "img"
title = root.find("{http://www.w3.org/2000/svg}title")
assert title is not None
assert title.text.endswith("Alice: You forgot your umbrella! Bob, whispering: I know.")
```

## Write the description yourself

The description that Scenet generates says what is in the picture. Only you can say what is
happening. Write it in the panel:

```yaml
cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}
description: Alice tells Bob off on a rainy street corner. He will not meet her eye.
```

In a comic script, the panel's prose is its description. All the prose is read aloud, even a note to
the artist. If you want the reader to hear something else, write an `@description:` line; see [Prose
is never interpreted](write_a_comic_script.md#prose-is-never-interpreted).

A panel never inherits a description. A panel drawn `over:` another is a different picture and needs
its own.

Your own words matter most when the panel uses a [picture of yours](letter_over_your_own_art.md).
Scenet cannot see what the picture shows. The description it generates says nothing about the place
or the time of day, and mentions only the weather that Scenet drew on top.

The text that Scenet generates is always in **English**, made from fixed phrases. In a French
script, the prose and the dialogue are in French, but the words around the dialogue, such as `Alice,
whispering:`, are in English. The file does not say which language each part is in. If this matters
to you, write the descriptions yourself.

## Embed it so the words reach the reader

**Put the SVG code itself in your web page**, or open the SVG as a document. The screen reader then
finds its role and its title. You can put several panels in one page.

**If you use `<img src="panel.svg">`, the screen reader reads only the `alt` text**, and not what is
inside the SVG. So write the panel's words in `alt`: its description, a space, then its labels in
order. You find them in the Panel Core, which `scenet build --core` writes, as `description` and as
the `label` of each item.

Scenet does [not yet write EPUB 3 with a fixed layout](https://github.com/creatoan/scenet/issues/410),
or the guided navigation of Readium. Both describe whole pages, and would contain this same SVG.

## Leave it out

```bash
scenet build examples/gallery/01-two-characters.panel.yaml --no-aria
```

This writes the same file without the words: no `role`, no `<title>` and no `aria-` attribute.
Everything else in it is identical, byte for byte. Use it if another program processes the SVG
afterwards.

From Python, use `render(core, aria=False)`. `render_strip`, `render_page` and `render_pages` take
the same argument. With the MCP server, give `aria: false` to `render`.

## See what it says

In the [playground](https://creatoan.github.io/scenet/playground/), the **Screen reader** tab shows
what a screen reader receives: each image and each group with a name, one inside the other as in the
file, with the words of its `<title>`. It reads the SVG of the Panel tab as a screen reader does: it
skips what is marked `aria-hidden`, and never looks inside an image. It shows the words, but not how
a given screen reader says them. For that, follow the next section.

## Check it with a screen reader

Our automatic tests cannot tell what a screen reader says, so we check it by hand, or with a script.
The script ran a portable copy of NVDA with a silent voice, logged what it would say at the
"input/output" level, and sent key presses to the browser.

To check by hand:

1. Build a panel and a page. Make an HTML page that contains the code of both SVGs, and open it.
2. With **NVDA** and Firefox or Chrome, in browse mode, use the arrow keys to go to the panel. You
   should hear "graphic", then the description and every line in order, once. The words should not
   come a second time as a description.
3. Press `G` to go from one graphic to the next through the page. It should stop once at each panel,
   in reading order. An inset with `read: before` should be read before its panel.
4. With **VoiceOver** and Safari on macOS, go through the page with `VO`-right. On iOS, swipe
   through it, and touch a panel.
5. Write down anything that is read twice, cut short or out of order, with the versions of the
   screen reader, the browser and the operating system.

### Recorded results

| Date | Checked with | Result |
|---|---|---|
| 2026-10-18 | Edge 155.0.4283.45's UI Automation tree — the API Narrator reads, and one of NVDA's — on Windows 11, for two panels and the `26-insets` page inlined in one HTML page | Each panel is one **Image**, its **Name** the description then every line in order, sound effects in their place. The page is a **Group** named `A page of 5 panels.`, its panels in reading order, the clock (`read: before`) first. Nothing inside a panel is exposed. The `<title>` is also the image's tooltip (`HelpText`); its full description could not be read with the managed UIA client |
| 2026-10-18 | NVDA 2026.2 (portable, speech logged) with Edge 155.0.4283.45, Windows 11; the same page; down arrow in browse mode, then `G` | **As emitted now, one `<title>`:** each panel is announced as a graphic with the description and then every line in order, once, both ways; the page as `A page of 5 panels.`, a group, its panels in reading order, the clock first; nothing inside a panel is read |
| 2026-10-18 | The same, for the first version: `aria-labelledby` by a `<title>` and a `<desc>` | Browse mode read it once. **Moving by graphic, NVDA read the `<desc>` a second time as the description**, so every line was heard twice. Of six ways of naming the same panel, three read once: one `<title>` holding everything (now emitted, and needing no id), `aria-description=""`, and `aria-describedby` pointing at an empty element. An empty `aria-describedby` did not help, and a `<title>` beside a `<metadata>` was read again as the description |
| — | VoiceOver, JAWS, NVDA with Firefox | [Not yet checked](https://github.com/creatoan/scenet/issues/398) |
