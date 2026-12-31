# Lettering and sound

The last chapter was about where the words go. This chapter is about how they look. You will see
how Scenet breaks text into lines, how to stress a word, and how to choose the size of the
letters. You will also use your own font, and draw sound effects.

## What you will make

![Full shot. Alice, centre left; Bob, centre right, arms crossed. Sound effect, from Bob: KRAK. Alice: What was that? Sound effect: tok tok tok. Sound effect, from Alice: WHOOSH. Bob: Nothing. Go back to sleep.](../images/gallery/30-sound-effects.svg)

There are three sounds in this panel: a crack next to Bob, somebody knocking at the top right, and
a whoosh as Alice turns. They are drawn in a special font for sounds, and they are not in
balloons. Scenet places the balloons around them.

## Where a line breaks

You never have to break a line yourself. Write everything the person says as one piece of text.
Scenet measures the words in the font it will draw them in, and chooses the line breaks as a
letterer would. (A letterer is the person who draws the words in a comic.) If the text fits on one
line, Scenet does not break it. It also avoids lines that are much shorter than the others.

```{code-block} yaml
:caption: breaks.panel.yaml

# Never break lines yourself. Where text breaks is decided during compilation,
# measured against the real metrics of the real font, and scored on how close the
# resulting block comes to the shape a letterer would choose.
#
# Two rules the scoring exists to enforce: a phrase that fits on one line is not
# split, even where splitting scores marginally better on aspect ratio; and no line is
# left stranded far shorter than its neighbours.

panel:
  size: [1100, 850]

camera:
  shot: medium_shot

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice ground_shared_with bob

script:
  - say: {by: alice, text: "You forgot your umbrella!", prefer: top_left}
  - say: {by: bob,   text: "I know."}
  - say: {by: alice, text: "It has been raining since six this morning and you knew that."}
```

![Medium shot. Alice, centre left; Bob, centre right. Alice: You forgot your umbrella! Bob: I know. Alice: It has been raining since six this morning and you knew that.](../images/gallery/14-lettering.svg)

## A stressed word

To stress a word, put an underscore on each side of it: `_word_`. Scenet draws it in bold italic,
which is how comics usually show stress. This works in balloons and in captions. Bold italic
letters are wider, and Scenet makes the balloon wider to fit them. An underscore inside a word, as
in `file_name`, stays an ordinary underscore.

```{code-block} yaml
:caption: stress.panel.yaml

# A word between underscores is stressed, the way a script underlines it, and lettered
# in bold italic -- the letterers' convention for emphasis, in balloons and captions
# alike.
#
# The stressed word is measured in bold italic as well as drawn in it. Bold italic is
# wider than roman, so a stressed word widens its balloon by exactly as much as it is
# drawn wider. An underscore inside a word, as in file_name, is just an underscore.

panel:
  size: [1100, 850]

camera:
  shot: cowboy_shot

cast:
  alice: {reference: alice, at: left_third, expression: angry}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob

script:
  - caption: {text: "_Later._ The same corner.", kind: locale}
  - say: {by: alice, text: "I _told_ you it would rain."}
  - say: {by: bob,   text: "You said it _might_."}
```

![Cowboy shot. Alice, centre left, angry; Bob, centre right. Caption: Later. The same corner. Alice: I told you it would rain. Bob: You said it might.](../images/gallery/28-emphasis.svg)

## The size of the type

[`lettering.size`](../reference/language/lettering.md#letteringsize) sets the size of the
dialogue, in the same units as the size of the panel. It is the only lettering measurement you can
set. The size of captions changes in proportion.

If you do not set it, Scenet chooses the size:

- In a single panel, the letters are 3.5% of the height of the panel.
- On a page, the letters are 3.5% of the height of one tier of a page with three tiers. A **tier**
  is a row of panels. So all the panels of a page have letters of the same size, whether they are
  tall or short.
- The size Scenet chooses is never less than 21 units or more than 35. In print, this is 6 to 10
  points.

```{code-block} yaml
:caption: type-size.scene.yaml

# Type size: the one lettering measurement you set.
#
# Left alone, dialogue is lettered at 3.5% of the height a panel letters against -- on a
# page, one tier of a three-tier page. `lettering: {size: N}` chooses instead: the
# dialogue size, in the same units as the page and its panels. Captions keep their
# proportion to it.
#
# Set beside `panels:`, as here, every panel inherits it, so the whole page letters at
# one size: a short tier and a tall one alike. Set on one panel, it letters that panel
# alone.

lettering: {size: 26}

palette: tinted
page: {size: [1500, 2250], margin: 75, gutter: 30, tier_gutter: 45}

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob

pages:
  - tiers:
      - panels: [door]
      - {height: 2, panels: [inside]}

panels:
  door:
    setting: {place: street, time: night, weather: rain}
    cast: {bob: {at: right_edge}}
    camera: {shot: long_shot}
    script:
      - caption: {text: "The same evening.", kind: locale}
      - say: {by: alice, text: "Can I come in?"}

  inside:
    setting: {place: room, time: night}
    camera: {shot: medium_shot}
    script:
      - say: {by: bob, text: "You're letting the rain in."}
      - say: {by: alice, text: "Then let me in faster."}
```

![A page of 2 panels. Long shot. A street at night, in the rain. Alice, centre; Bob, right. Caption: The same evening. Alice: Can I come in? Medium shot. A room at night. Alice, centre left; Bob, centre right. Bob: You're letting the rain in. Alice: Then let me in faster.](../images/gallery/29-type-size.page-1.svg)

Here the size is written beside `panels:`, so every panel uses it. If you write it inside one
panel, only that panel uses it. You can still make a single line smaller with `size: small`, as in
the last chapter.

## A font of your own

With [`lettering.font`](../reference/language/lettering.md#letteringfont), you give the font files
to use. Write their paths starting from the folder of your document. Scenet only uses font files
that you name. It never uses a font installed on your computer, because another computer might not
have it, and the picture would be different there.

You can name one file, which is then used for all the text. Or you can name a file for each
**face**. A face is one style of a font, such as regular or italic:

| Face | What it is used for | If you leave it out |
|---|---|---|
| [`regular`](../reference/language/lettering.md#letteringfontregular) | dialogue and `spoken` captions | Scenet uses its own font |
| [`italic`](../reference/language/lettering.md#letteringfontitalic) | all other captions | Scenet uses the regular face |
| [`bold_italic`](../reference/language/lettering.md#letteringfontbold_italic) | stressed words | Scenet uses another face |
| [`display`](../reference/language/lettering.md#letteringfontdisplay) | sound effects | Scenet uses its own font for sounds |

The next example uses Comic Neue, a font under the SIL Open Font License. Its four files are in
[`examples/gallery/fonts/`](https://github.com/creatoan/scenet/tree/main/examples/gallery/fonts).
Save them in a folder named `fonts/`, next to your document. In the playground, they are already
there.

```{code-block} yaml
:caption: own-font.scene.yaml

# Your own font: lettering in a face you supply, instead of the one Scenet ships.
#
# A font is always a file you name, never one installed on the machine: what the compiler
# measures has to be the same everywhere. Paths are relative to this document -- these are
# in fonts/, beside it, and the playground writes them there for you.
#
# `font:` may name one file, which then letters every face, as in the first panel. Or it
# names a file for each face, as in the second: `regular` for dialogue, `italic` for
# captions, `bold_italic` for a stressed word, `display` for sound effects. The face is
# Comic Neue, under the SIL Open Font License, which is in fonts/OFL.txt.
#
# The second panel also sets its own type size. Written there, `size` letters that panel
# alone; written beside `panels:`, it would letter every panel.

panel: {size: [1000, 650]}
camera: {shot: full_shot}

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left}

staging:
  - alice left_of bob
  - alice looking_at bob

panels:
  one-file:
    lettering: {font: fonts/ComicNeue-Regular.ttf}
    script:
      - say: {by: alice, text: "Is that a new font?"}
      - say: {by: bob, text: "One file, for everything I say."}

  four-faces:
    lettering:
      size: 30
      font:
        regular: fonts/ComicNeue-Regular.ttf
        italic: fonts/ComicNeue-Italic.ttf
        bold_italic: fonts/ComicNeue-BoldItalic.ttf
        display: fonts/ComicNeue-Bold.ttf
    script:
      - caption: {text: "Later, at the type foundry.", kind: locale}
      - say: {by: alice, text: "Now every face is _yours_."}
      - sfx: {text: CLUNK, from: bob, size: medium}
```

![A strip of 2 panels. Full shot. Alice, left, looking at Bob; Bob, right. Alice: Is that a new font? Bob: One file, for everything I say. Full shot. Alice, left, looking at Bob; Bob, right. Caption: Later, at the type foundry. Alice: Now every face is yours. Sound effect, from Bob: CLUNK.](../images/gallery/42-your-own-font.strip.svg)

```bash
scenet build own-font.scene.yaml
```

```text
wrote own-font.one-file.svg
wrote own-font.four-faces.svg
```

## Capitals

Comics are usually lettered in capitals. Scenet draws exactly what you type, so if you want
capitals, type capitals. Scenet does not convert the text for you, because that is hard to do
well. For example, in comics the word "I" has small bars at the top and bottom, but a capital I
inside another word does not. [Capitals are yours to
set](../reference/language/lettering.md#capitals-are-yours-to-set) explains this in more detail.

## Sound effects

An [`sfx`](../reference/language/script.md#sfx) line draws a sound, without a balloon. These are
its keys:

| Key | What it does |
|---|---|
| [`text`](../reference/language/script.md#sfxtext) | The sound. Scenet draws it exactly as you write it, and does not add an exclamation mark. |
| [`from`](../reference/language/script.md#sfxfrom) | The person the sound comes from. Scenet places the sound near them. |
| [`prefer`](../reference/language/script.md#sfxprefer) | The zone where you would like the sound. You can use it alone or together with `from`. |
| [`size`](../reference/language/script.md#sfxsize) | How loud the sound is: `small`, `medium` or `large`. |
| [`rotate`](../reference/language/script.md#sfxrotate) | Turns the sound clockwise, by an angle from -45 to 45 degrees. |
| [`arc`](../reference/language/script.md#sfxarc) | Bends the line of letters, by an angle from -120 to 120 degrees. |
| [`hollow`](../reference/language/script.md#sfxhollow) | Draws only the outline of the letters, so you can see the picture through them. |

Save the panel from the top of this chapter:

```{code-block} yaml
:caption: sounds.panel.yaml

# Sound effects: letters that are part of the picture.
#
# `- sfx:` letters a sound in the display face, Bangers, with no balloon. It goes near
# the actor it comes `from:`, or in the zone it prefers, chosen by candidate scoring like
# everything else -- never at a coordinate -- and it never covers a face. It can turn,
# bend along an arc, and be `hollow`: all outline, so the art shows through.
#
# It takes its turn in the script's reading order, but sits where the sound is. Balloons
# pay to cover it, so they settle around it; nobody moves for it. No exclamation mark is
# added: sound effects are not exclamations.

panel:
  size: [1200, 800]
  margin: 20

camera:
  shot: full_shot

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left, pose: arms_crossed}

staging:
  - alice left_of bob

script:
  - sfx: {text: KRAK, from: bob, size: large, rotate: -14}
  - say: {by: alice, text: "What was that?"}
  - sfx: {text: tok tok tok, prefer: top_right, size: small, arc: 30}
  - sfx: {text: WHOOSH, from: alice, size: medium, arc: -40, hollow: true}
  - say: {by: bob, text: "Nothing. Go back to sleep."}
```

```bash
scenet build sounds.panel.yaml
```

```text
wrote sounds.svg
```

You can use `from` and `prefer` together. The sound then stays near the person, and leans a
little toward the zone:

```{code-block} yaml
:caption: ringing.panel.yaml

# A sound pulled toward a zone.
#
# A sound effect `from:` somebody is placed near them. Give it a `prefer:` too and it leans
# a little toward that zone, still by its source. With no source at all, `prefer:` alone
# says where it would like to sit.
#
# `rotate` turns it clockwise, in degrees from -45 to 45: positive leans its top to the
# right, negative to the left. Like everything about a sound, it is applied to the letters'
# outlines, so it comes out the same in every viewer.

panel: {size: [1200, 800]}
camera: {shot: full_shot}

cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third, facing: left, pose: arms_crossed}

staging:
  - alice left_of bob

script:
  - sfx: {text: RING RING, from: bob, prefer: top_right, rotate: 12, size: large}
  - say: {by: alice, text: "Your phone."}
  - sfx: {text: tap tap, from: alice, prefer: bottom_left, rotate: -10, size: small}
  - say: {by: bob, text: "Let it ring."}
```

## What the compiler decided

**Scenet compared many ways to break each line.** It tried every width that some of the words
could fill, and kept the result with the shape closest to what a letterer would choose. It
measured the words with the same font that it draws them in, so the text always fits its balloon.

**The letters are drawn as shapes.** In the SVG, every letter is an outline, not a character of a
font. So the picture looks the same everywhere, even on a computer that does not have the font.
When you turn or bend a sound, Scenet turns or bends these outlines.

**A sound is part of the picture.** It has its turn in the reading order, but Scenet places it
where the sound comes from. A sound never covers a face, and nobody moves to make room for it.
Scenet avoids putting balloons over it, so they usually go around it.

**When a face is missing, another one replaces it.** Suppose you name a `regular` font but no
`italic`. Scenet then draws the captions in the regular face, and `scenet build` tells you with an
[`italic-stand-in`](../reference/diagnostics.md#italic-stand-in) note. If there is no
`bold_italic`, the [`bold-italic-stand-in`](../reference/diagnostics.md#bold-italic-stand-in) note
says which face is used for stressed words. If a font file does not exist, you get the error
[`font-file`](../reference/diagnostics.md#font-file).

**Underscores go in pairs.** If you write `_told you` and forget the second underscore, nothing is
stressed. You get the error
[`unbalanced-emphasis`](../reference/diagnostics.md#unbalanced-emphasis):

```{scenet-example}
:gives: unbalanced-emphasis

cast:
  alice: {reference: alice}
script:
  - say: {by: alice, text: "I _told you it would rain."}
```

## Try it

- [How lines break](https://creatoan.github.io/scenet/playground/#example=lettering): make the
  panel narrower, with `size: [700, 850]`, and see how the breaks of the long line change.
- [Emphasis](https://creatoan.github.io/scenet/playground/#example=emphasis): stress every word of
  a line.
- [Type size](https://creatoan.github.io/scenet/playground/#example=type-size): set
  `lettering: {size: 40}`.
- [Your own font](https://creatoan.github.io/scenet/playground/#example=your-own-font): delete the
  `italic` line, and read the note.
- [Sound effects](https://creatoan.github.io/scenet/playground/#example=sound-effects): this is
  the panel you built. Give the KRAK `hollow: true`.
- [A sound pulled to a
  zone](https://creatoan.github.io/scenet/playground/#example=sound-pulled-to-a-zone): change
  `prefer: top_right` to `prefer: bottom_right`.

## Check it

```bash
scenet check sounds.panel.yaml own-font.scene.yaml
```

```text
sounds.panel.yaml: ok
own-font.scene.yaml: ok
```

`check` makes sure that every font file you name exists and is really a font. If a file is
missing, you get the error [`font-file`](../reference/diagnostics.md#font-file), with the line and
the column where you named it.

`check` does not place any text. `scenet check --deep` does: it places every line, as `build`
would. If there is no room for a balloon anywhere, it reports a
[`balloon-placement`](../reference/diagnostics.md#balloon-placement) error.

## What you learned

- Write what a person says as one piece of text. Scenet measures it in its font and chooses the
  line breaks.
- `_word_` stresses a word, in bold italic.
- `lettering.size` sets the size of the letters, for one panel or for all of them.
- `lettering.font` lets you use your own font files, one for all the text or one for each face.
- Scenet draws the capitals and small letters that you type.
- `sfx` draws a sound in the picture. You can place it near a person or in a zone, choose its
  size, turn it, bend it, or draw only its outline.

## Where to go next

- The next chapter is [Faces and marks](faces_and_marks.md).
- [Letter in your own font](../howto/letter_in_your_own_font.md) explains fonts step by step.
- The language reference describes [`lettering`](../reference/language/lettering.md) and
  [`sfx`](../reference/language/script.md#sfx).
