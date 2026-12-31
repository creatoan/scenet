# Write a panel as a comic script

People who write comics already have a format for their scripts, and have used it for decades.
Scenet reads that format, so you do not have to learn YAML to write your comic.

```{code-block} scenet-script
:caption: umbrella.script

---
cast:
  ALICE: {reference: alice, at: left_third}
  BOB:   {reference: bob,   at: right_third, facing: left}
---

PAGE ONE

PANEL 1
@shot: full_shot
CAPTION: Midnight. The docks.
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

The lines between the two `---` are the [front matter](#front-matter). They say which drawn
characters play `ALICE` and `BOB`, because a script has no way to say that. Below them is the
script, as a writer writes it.

Save this as `umbrella.script`, and build it like any other document:

```bash
scenet build umbrella.script --strip
```

The gallery has a similar script, `examples/gallery/13-comic-script.script`: [open it in the
playground](https://creatoan.github.io/scenet/playground/#example=comic-script). The gallery also
has an example for each of the ways of writing described below.

## The rules

In this table, a cue is the name of a character on a line of its own, with their dialogue under it.
A note is a message from `scenet check` or `scenet build` that does not stop the script from
compiling.

| Line | Means |
|---|---|
| `PANEL 1` | Starts a new panel. `PANEL 1:`, `PANEL 1.` and `Panel One` are the same panel. |
| `Panel 1. Alice and Bob on a corner.` | The form Dark Horse uses: the panel, and its description on the same line. |
| `PANEL 1 (wide)` | The panel, with a note to the artist. The note becomes the start of the description. You can also write `PANEL 1 (wide). Maya waits.` |
| `PAGE 1, PANEL 1` | Both headings on one line. If that page is already open, the line only starts the panel. |
| `@shot: full_shot` | A directive, which is an instruction to Scenet. `@shot` and `@angle` set the camera. Any other name sets that key of the panel. Write each only once in a panel: Scenet reports a second one. |
| `ALICE` (in capitals, alone) | A cue. The lines after it, up to a blank line, are one speech by `ALICE`. |
| `BOB (small)` | Bob mutters: the letters are smaller, and the white space around them stays as wide as for normal letters. `(weak)` does the same. |
| `BOB (whisper)` | A cue with a kind of balloon: `(whisper)` or `(whispering)`, `(shout)`, `(shouting)`, `(yell)` or `(yelling)`, `(thought)` or `(thinking)`. `(burst)` is a shout. You can write several, each in its own parentheses or separated by commas. |
| `(whispering)` (alone, under a cue) | The same as on the line of the cue. If Scenet has no lettering for the word, as for `(wearily)`, it leaves the word to the artist and gives an `unread-parenthetical` note. |
| `ALICE: (whispering) Hello.` | The same as `ALICE (whispering): Hello.`, if Scenet has a lettering for every word in the parentheses. Otherwise the words are part of the speech: `ALICE: (sigh) I know.` |
| `ALICE: Hello.` | A cue and its dialogue on one line. This works when `ALICE` is in the panel's cast; see below. |
| `ALICE (V.O.)` | A voice over: Alice's words are in a caption and not in a balloon. You can also write `(VO)` or `(VOICE OVER)`. |
| `ALICE (OP)` | Alice speaks from outside the panel. She is not drawn, and the tail of her balloon ends at the frame. This is Dark Horse's form. You can also write `(OFF)`, `(off-panel)`, `(O.S.)` or `(O.C.)`. |
| `ALICE (OP, left)` | The same, from the side you name: `left`, `right`, `top` or `bottom`. A side without `OP` is only a note for the artist. |
| `CAPTION: Midnight.`, `CAP: Midnight.` | A caption, with its text on the same line. |
| `CAP:` or `CAPTION` (alone) | Dark Horse's form: the text of the caption is on the lines under it, up to a blank line. |
| `CAPTION (monologue): ...` | A caption of a given kind: `(locale)`, `(monologue)`, `(spoken)` or `(editorial)`. `(voice over)` is the same as `(spoken)`. |
| `NARRATION: Midnight.` | The same as `CAPTION:`, in all its forms, unless a character in the cast is called `NARRATION`. |
| `CAP/ALICE` | Dark Horse's form for a caption that contains a character's speech: a spoken caption by `ALICE`. |
| `1. ALICE:`, `2) CAP:` | Blambot's form, where each piece of text has a number. Scenet ignores the number. If `ZED` is not in the cast, `1. ZED` is prose, with a `looks-like-dialogue` note. |
| `SFX: BLAM` | A sound effect. The sound is on the same line. |
| `SFX (BOB, large): KRAK` | A sound that comes from `BOB`, in a given size. |
| `SFX:` (alone) | Dark Horse's form: the sound is on the next line. |
| `FX: BLAM`, `SOUND: BLAM` | The same as `SFX:`, in all its forms, unless a character in the cast is called `FX` or `SOUND`. |
| `NO COPY`, `SILENT`, `MUETTE` | The panel has no text, on purpose. The words are kept in its description. |
| Anything else | Prose. Scenet keeps it and does not interpret it. |
| `PAGE ONE` | Starts a page, which holds the panels under it. See [Pages](#pages). |
| `PAGE ONE (five panels)` | Dark Horse's form: the page, and how many panels it has. If the number is wrong, you get a `panel-count` note. |
| `PANEL 2` right under `ALICE: Hello.` | A new panel. A heading made only of a word and a number ends the speech. |
| `PANEL 2 (wide)` right under `ALICE: Hello.` | Part of the speech, with a `looks-like-heading` note. Put a blank line above it to make it a panel. |
| `PAGES TWO-THREE` | Two pages that face each other. For now they are laid out as one page, with a `pages-as-one-page` note. See [Pages](#pages). |
| `@tiers: 2 1 2` | Write it just after a PAGE heading. It says how many panels are in each row of the page, from the top. |
| `## PANEL 2`, `**PANEL 2**`, `---` | Markdown. Scenet removes the marks and reads the heading. A horizontal rule counts as a blank line. |
| Before the first heading | The title page: the writer's name and address, the title. Scenet keeps it and does not interpret it. |

**You can write the name of a shot or an angle as you would say it.** `@shot: Close Up`, `close-up`
and `close_up` are the same shot. So are `Plan d'ensemble` and `plan d'ensemble`.

**If a line only looks like a heading or a directive, it is prose, and a note tells you.** `PANEL 2
Maya climbs.` has no full stop after the number, so it does not start a panel, and you get a
`looks-like-heading` note. `@shot medium_shot` has no colon, and `@shot:` alone has no value.
Neither sets the shot, and you get a `looks-like-directive` note. For a sentence that names a panel,
such as `Panel 2 mirrors it.`, there is no note.

**A heading can look like the end of a sentence that you continued on a new line.** So Scenet also
looks at how the line is written, and at what is above it:

| Written | Read as |
|---|---|
| `PANEL 2`, `Panel two. It is dark.`, `Page 3` | A heading everywhere, even just under a speech. |
| `PANEL 2 (wide)`, `PANEL TWENTY ONE`, `PAGES 2-3`, `PAGE 2 AND 3`, `PAGE 1, PANEL 2` | A heading, but not in a speech. Under a cue, `Case six (the empty one).` is spoken. |
| `panel 2`, `pages 4 and 5.` | In small letters, a heading only when the line above is blank, a rule or another heading. |
| `## panel 2`, `**panel 2**` | A heading, because the Markdown marks say so. |
| `Page IV`, `Panel II. The sea.` | A heading. A Roman numeral is a number, and the page or panel gets the name as you wrote it. |
| `PAGE ALPHA`, `PANEL A` | A heading. When the name is a word, `PAGE` or `PANEL` must be in capitals: `Page turn.` is prose. |

When Scenet does not read such a line as a heading, the words stay where you wrote them. A
`looks-like-heading` note says what to change, which is usually to add a blank line above.

**In a cue, the name must be in capitals, but not the whole line.** `BOB (whisper)` is a cue,
because `BOB` is in capitals. Letters with accents count too: `HÉLÈNE` and `ZOË` are cues. Some
editors store an accent as a separate character. Scenet joins the two (Unicode NFC), so the name
still matches the one in the front matter. It also ignores a byte-order mark, an invisible character
that some editors put at the start of a file.

**A speech goes on until a blank line.** You can break a long speech into several lines, and Scenet
joins them with a space into one balloon. If a line looks like another cue, it ends the speech and
starts the next, so you do not need a blank line between two speeches.

After a blank line, the text is description again. A second paragraph of the speech would look the
same, so the first such line in a panel gets a `looks-like-dialogue` note.

**If a line is nearly a cue but not quite, it is not read as one, and a note tells you.** Examples
are `Maya` alone on its line, `@MAYA`, `MAYA ^`, `MAYA [whisper]` and `MAYA & THEO`. Scenet does not
letter them, or takes them as part of the speech above. The `looks-like-dialogue` note says how to
write the cue. A balloon has only one speaker, so when two people speak together, write a cue for
each. If you write `MAYA` and the cast has `maya`, you get an error that names `maya`: write both in
the same way.

**To stress a word, put it between underscores**: `I _told_ you.` Writers underline such words in a
script, and letterers set them in bold italic. Scenet does the same, in dialogue and in captions.
The rules are in [the language reference](../reference/language/script.md#saytext). Stars stay in
the balloon as you typed them, because comics use them, as in `*sigh*`. So `I *told* you.` gets a
`looks-like-emphasis` note.

**You can start the panel numbers again on each page**, as publishers ask. The name of each panel
then includes its page: `PANEL 1` under `PAGE TWO` is panel `2-1`, and `scenet build` writes it to
`name.2-1.svg`. If you write the number of a page in English words, its name uses digits: `PAGE TWO`
is page `2`, and `PAGE TWENTY-ONE` is page `21`. Otherwise the name stays as you wrote it, as in
`PAGE 3A`. If your numbers go straight through the whole script, the names stay simple. If two
panels still have the same name, such as `PANEL 1` twice on one page, Scenet reports
`duplicate-panel`.

**Write a sound effect on an `SFX` line, at the point where it happens.** Publishers ask for
everything in reading order. In parentheses, you can say who or what it comes from, with a name from
the cast, and how loud it is: `small`, `medium` or `large`. The order does not matter.

In Dark Horse's form, `SFX:` is alone on its line, with the sound under it. That next line is always
the sound, even `BLAM`, which would otherwise look like a character's name. If there is nothing
under `SFX:`, Scenet reports it. To turn a sound, bend it or make its letters hollow, use YAML; see
[`sfx`](../reference/language/script.md#sfx).

**`CAP`, `CAPTION` and `SFX` are reserved words**, and so are their French equivalents, in a script
and in YAML. No character can have one of them as an id, because a caption would look like a cue.

The id of a character follows the same [rules for identifiers](../reference/language/identifiers.md)
as in YAML: letters, digits, `_` and `-`. So write `DR_NO` and not `DR. NO`, because the full stop
is reserved.

If a caption or a sound effect comes just after a cue, it is still a caption or a sound effect.
After `BOB (whisper)`, `CAPTION: Later.` is a caption, and a note says that Bob had nothing to say.

**You can write a cue and its dialogue on one line**, `ALICE: Hello.`, as Dark Horse's guide does. A
note to the artist looks the same: `NOTE: redraw the rain`. So the line is dialogue only if the name
is in the panel's cast. The cast is the one of the front matter, with any `@cast:` in the panel,
wherever it is.

If a name in capitals is not in the cast, the line is prose, or part of the speech above. You also
get a `looks-like-dialogue` note, because you may have misspelt the name.

A name in small letters, as in `Junior: Die, you dirty rat!`, starts dialogue only if it is exactly
the id of somebody in the cast. Otherwise the line is prose. You get a `looks-like-dialogue` note
when only the capitals differ from a name in the cast, as in `Alice: Hello.`, or when the panel has
no text at all. If a panel is silent on purpose, write `NO COPY` in it.

**A caption can contain somebody's speech.** Dark Horse writes `CAP/ALICE`, with the words in
quotation marks. For Scenet, this is a `spoken` caption by `ALICE`. Scenet adds the quotation marks
itself: one at the start of each box, and one at the end of the speaker's last box. So it removes
yours, to avoid having two. It also removes a pair of quotation marks around the whole text of a
balloon.

A voice over, `ALICE (V.O.)`, is the same thing written as a cue.
[Blambot](https://blambot.com/pages/comic-script-basics) defines `CAPTION (VOICE OVER)` as a
character "speaking, but … not in the location shown".

## A script as publishers ask for it

[Dark Horse's script
format](https://images.darkhorse.com/darkhorse08/company/submissions/DHScriptFormatGuides.pdf) is
the one that many writers follow. Scenet reads a script in this format as it is:

```{code-block} scenet-script
:caption: Part of a script in Dark Horse's format, less its front matter

Margo Wren
14 Harbour Lane, Port Ellis

PAGE ONE (two panels)

Panel 1. A lighthouse on a cliff at dusk. Maya climbs the last of the steps.

MAYA:
Theo? The lamp is out --

Panel 2. Inside. Theo kneels by the dead lamp.

THEO (whisper):
-- because somebody forgot the oil.
```

- **The title page** is everything before the first heading. Scenet keeps it and does not interpret
  it. A name in capitals with a line under it looks like a cue, so you get a `looks-like-dialogue`
  note. If the name is in the cast, you get an error, because a PANEL heading is probably missing.
  You also get an error for a directive, a caption or a sound effect here, because it belongs to no
  panel.
- **A line between a PAGE heading and its first PANEL** belongs to that page.
- **`PAGE ONE (five panels)`** says how many panels the page has. If the number is different, one of
  the headings was probably not recognised, so you get a `panel-count` note. Other words in the
  parentheses, such as `(splash)`, are a note to the artist. Scenet keeps them with the prose under
  the heading.
- **`Panel 1.` with its description on the same line** is a heading if a number follows the word
  `Panel`. The number can be digits, digits and a letter, one letter, or a number in words. So
  `Panel shows Alice.` stays a sentence.
- **`--`** is Dark Horse's mark for a speech that goes on in the next balloon. Scenet keeps it as
  you wrote it. It never puts it at the start of a line or alone on one.
- **A cue with nothing under it** gets a `looks-like-dialogue` note.

`examples/gallery/31-dark-horse.script` is a complete script in this format, with its title page:
[open it in the playground](https://creatoan.github.io/scenet/playground/#example=dark-horse).

## A script kept in Markdown

Some writers keep their scripts in Markdown. Scenet accepts its marks: `#` to `######` before a
heading, `**` or `__` around a heading or a name, and a horizontal rule. It removes the marks and
reads the line by the same rules as above. It does not change the words.

```{code-block} scenet-script
:caption: Part of a comic script kept in Markdown

## PAGE ONE

### PANEL 2
**Alice** waits on the corner, soaked.

**alice:** You forgot your _umbrella_.

---

**PANEL 3**
```

- **A rule, `---`, `***` or `___`, counts as a blank line.**
- **A name in small letters is a cue if it is the id of somebody in the cast**, and its dialogue is
  on the same line after a colon. So `alice:` speaks when the front matter has `alice`. Alone on its
  line, a name must be in capitals.
- **A word between underscores is stressed** in balloons and captions. In prose, Scenet removes the
  marks around a word from the description that a screen reader reads.

`examples/gallery/63-a-markdown-script.script` is a script in Markdown, with a cover panel before
its first PAGE heading: [open it in the
playground](https://creatoan.github.io/scenet/playground/#example=a-markdown-script).

## A letterer's script

A letterer is the person who puts the text in a comic. [Blambot's comic script
basics](https://blambot.com/pages/comic-script-basics) asks writers to number each piece of text in
reading order, and to say what each one is. Scenet reads this:

- **`1.` or `2)` before a name or a label** is the number of the piece of text. Scenet ignores it.
- **The kind of a caption is in parentheses**: `(locale)`, `(monologue)`, `(spoken)`, `(editorial)`.
  Blambot's `CAPTION (VOICE OVER)` is the spoken kind.
- **The kind of a balloon is in parentheses too**: `(OFF)` for somebody outside the panel, with the
  side they are on; `(WEAK)` for faint speech, in smaller letters; `(BURST)` for a shout.
- **A sound is written where it happens**: `SFX:`, with the sound on the line under it. Its size
  goes in parentheses: `SFX (small):`.

`examples/gallery/68-a-letterers-script.script` is a page of such a script: [open it in the
playground](https://creatoan.github.io/scenet/playground/#example=a-letterers-script).

## Written like a screenplay

If you come from film, you can write cues as in a screenplay: the name in capitals, alone on its
line, followed by an extension in parentheses. Scenet reads these:

- **`(V.O.)`** or `(VOICE OVER)` is a voice over: a spoken caption by that character. `CAPTION
  (V.O.)` is one that names no speaker.
- **`(O.S.)`**, or the older `(O.C.)`, is somebody we hear but do not see. You can add the side they
  are on: `KEEPER (O.S., left)`.
- **Parentheses at the start of the dialogue**, as in `ALICE: (whispering) Hello.`, are read as if
  they were in the cue, if Scenet has a lettering for every word in them. Otherwise they are part of
  the dialogue.
- **Parentheses on the line under the cue**, `(whispering)`, are also read as if they were in the
  cue. But if nothing follows them, or if they contain a whole sentence, as in `(He's lying.)`, they
  are the dialogue.
- **`(CONT'D)`** has no effect.
- **`(beat)`**, `(pause)` or `(un temps)` is never put in the balloon, whether it is on its own line
  or inside the dialogue. Other words that Scenet has no lettering for, such as `(angrily)`, are
  left to the artist. An `unread-parenthetical` note tells you. To show a beat, end the speech
  there, and write a new cue for what follows.

You have to change one habit. In a screenplay, the line that sets a scene is in capitals, alone on
its line, and here it would look like a cue. Write the panel's description after it, on the same
line: `INT. LIGHTHOUSE - NIGHT. Maya by the dead lamp.`

`examples/gallery/67-written-like-a-screenplay.script` is an example. Its last panel changes who is
in the scene, with `@cast` and `@staging`: [open it in the
playground](https://creatoan.github.io/scenet/playground/#example=written-like-a-screenplay).

## Pages

**Each PAGE heading is a page.** Scenet arranges the panels under it on that page, as
[`pages:`](../reference/language/page.md#page-and-pages) does in a YAML scene. The rows of a page
are called tiers. A script does not say how to arrange the panels, so Scenet uses a fixed rule, in
reading order:

| Panels | Tiers, top to bottom |
|---|---|
| 1 | 1 |
| 2 | 1, 1 |
| 3 | 1, 1, 1 |
| 4 | 2, 2 |
| 5 | 2, 1, 2 |
| 6 | 2, 2, 2 |
| 7 | 2, 3, 2 |
| 8 | 3, 2, 3 |
| 9 | 3, 3, 3 |
| more | rows of three, the extra panels in the earlier tiers: 10 is 3, 3, 2, 2 |

Up to nine panels, a page has at most three tiers, because Scenet chooses the size of the letters
for a page of three. With five panels, the odd one gets the middle tier to itself, where it stands
out best.

**To arrange them differently, use `@tiers:`.** Write it just after the PAGE heading, before the
first panel:

```{code-block} scenet-script
:caption: Part of a comic script

PAGE TWO
@tiers: 1 2

PANEL 1
...
```

On this page, the first panel has the top tier to itself, and the next two share the tier under it.
The numbers must add up to the number of panels on the page. If they do not, or if you write
`@tiers:` somewhere else, Scenet reports a `page-layout` error on that line.

For anything more precise, use `pages:` in a YAML scene. There you can make a panel twice as wide or
a tier taller, and use columns, insets, slanted borders, and panels that go past the edge of the
printed page. See [Compose a page](compose_a_page.md).

**A double-page spread is laid out as one page for now.** A spread is two pages that face each
other. You can write it as `PAGES TWO-THREE (double-page spread)`, `PAGE 2-3`, `PAGES 2 AND 3` or
`PLANCHES 2-3`. Scenet makes one page named `2-3`, as wide as the others, and gives a
`pages-as-one-page` note. A later version may lay it out as two pages side by side.

A spread is always two consecutive pages. `PAGE` always starts one page, so `PAGE 4-9` is a single
page named `4-9`, with the same note. If you mean six pages, write a heading for each. `PAGES 4-9`
starts no page and gets a `looks-like-heading` note, because a line such as `Pages 1-22` on a title
page only says how long the script is.

**The size of the pages is in the front matter, under `page:`**, with the margin, the gutters (the
spaces between panels) and the bleed. All pages share them. You cannot write `pages:` in a script,
because the PAGE headings already say what the pages are. Scenet reports an error if you do.

- **A panel on a page has the size of its place on that page**, and all the panels of a page have
  letters of the same size. `panel: {size: ...}` in the front matter is only for panels that are on
  no page.
- **Panels before the first PAGE heading are on no page.** Scenet compiles each one alone, as it
  does all the panels of a script with no PAGE headings.
- **The files of the pages are numbered from 1.** `scenet build story.script` writes the first page
  to `story.page-1.svg`, even if its heading is `PAGE SEVEN`. It also writes each panel to its own
  file.

## A manga, right to left

Write `direction: rtl` in the front matter to have the whole script read from the top right, like a
manga. This applies to the panels on each page and to the balloons in each panel. Nothing is
mirrored: a character at `right_third` still stands on the right.
[`direction`](../reference/language/direction.md#direction) explains what changes.

```{code-block} scenet-script
:caption: Part of a manga script

---
direction: rtl
page: {size: [1280, 1820], margin: 64, gutter: 24, tier_gutter: 36}
---

PAGE ONE (splash)
```

`(splash)` is a note for the artist, and not a number of panels. A manga script often starts the
panel numbers again on each page. The panels are then named by their page, `2-1` to `2-4`, and on
page two `@over: 1` means panel `2-1`.

`examples/gallery/64-a-manga-script.script` has two pages, the first in colour: [open it in the
playground](https://creatoan.github.io/scenet/playground/#example=a-manga-script).

## French scripts

You can write your script in French, with the words that French and Belgian comics use. They come
from the vocabulary of the [Cité internationale de la bande
dessinée](https://www.citebd.org/sites/default/files/2023-07/lexique_bd.pdf):

| French | Means |
|---|---|
| `PLANCHE 1 (six cases)` | A page, and how many panels it has: `cases` or `vignettes`, in digits or in words up to *vingt* |
| `CASE 2`, `VIGNETTE 2`, `Case 2 : La plage.` | A panel. A number must follow: `CASE` alone is an ordinary word, and so a cue |
| `RÉCITATIF :`, `CARTOUCHE :`, `NARRATIF :` | A caption, exactly like `CAPTION:`, with its kind in parentheses, or `/NAME` for speech |
| `ONOMATOPÉE : FLOP` | A sound effect, like `SFX:` |
| `LÉA : « Bonjour. »` | A cue and its dialogue. The space before the colon may be a no-break space. Scenet removes the guillemets |
| `(pensée)`, `(off)`, `(hors champ)` | The first is a thought balloon. The other two are speech from outside the panel |
| `(murmure)`, `(chuchoté)`; `(cri)`, `(crié)` | The first two are a whisper. The other two are a shout |
| `(à voix basse)` | Small letters, like `(small)` |

*Récitatif*, *cartouche* and *narratif* are three names for the same thing, the box of a caption
(Cité; Alloprof's "cartouche (ou récitatif)"; the BnF). To say what kind of caption it is, use the
parentheses, as in `CARTOUCHE (monologue)` for a character's thoughts.

For the way a character speaks, Scenet reads only words that a published source defines. The BnF's
sheet on balloons shows a dotted outline for a character who *murmure*, capitals and bold for one
who *crie*, and smaller letters for one who *parle bas*. Larousse gives *chuchoter* the meaning of
*murmurer*. Any other word, such as `(hurlé)`, is a note to the artist, as in English.

`examples/gallery/33-planche.script` is a page written in French: [open it in the
playground](https://creatoan.github.io/scenet/playground/#example=planche).

### Shots and angles in French

**You can write shots and angles in French**, but only after `@shot:` and `@angle:` in a comic
script. The YAML language stays in English. Capitals, accents, apostrophes and hyphens make no
difference, and you can use the usual abbreviations, such as `GP` or `P.A.`. Each French shot
corresponds to one of [Scenet's shots](../reference/shot_types.md):

| French | Abbreviation | Cuts | `shot` |
|---|---|---|---|
| plan d'ensemble | PE | the setting, figures small | `long_shot` |
| plan moyen | PM | head to foot | `full_shot` |
| plan américain | PA | mid-thigh | `cowboy_shot` |
| plan rapproché taille, plan mi-moyen | PRT, PMM | the waist | `medium_shot` |
| plan rapproché poitrine, plan rapproché | PRP, PR | the chest | `medium_close_up` |
| plan rapproché épaule, plan épaule | | the shoulders | `close_up` |
| gros plan | GP | the face | `big_close_up` |
| très gros plan | TGP | a detail | `extreme_close_up` |

In Scenet, *gros plan* is `big_close_up`, which shows the face, because the French sources cut above
the shoulders. The BnF's *Créer une BD* says so ("coupé souvent au-dessus des épaules… s'attache au
visage"). The sheet of the Lyon academy cuts at the neck. French Wikipedia has a separate *plan
rapproché épaule* between *plan rapproché* and *gros plan*. In Quebec, the OQLF defines *gros plan*
at the shoulders. To get that shot, write `plan rapproché épaule`.

*Plan général* and *plan italien* correspond to none of Scenet's shots, and `medium_full_shot` has
no French name, so we did not invent any. The angles are *plongée* (`high`), *contre-plongée*
(`low`) and *angle normal* (`eye_level`).

Two scripts in the gallery show every shot, from the farthest to the nearest.
`examples/gallery/65-french-shots-abbreviated.script` uses the abbreviations, from PE to TGP ([open
it in the
playground](https://creatoan.github.io/scenet/playground/#example=french-shots-abbreviated)).
`examples/gallery/66-french-shots-in-full.script` uses the full names ([open it in the
playground](https://creatoan.github.io/scenet/playground/#example=french-shots-in-full)). The
nearest shots have no text, because the head fills the panel and a balloon may never cover a face.

## Who a panel draws

The cast in the front matter is everybody who may appear in the scene. Each panel draws only some of
them:

- those who speak in it, and those a sound comes from, as in `SFX (THEO): FWOOMP`;
- those named in its own `@cast:` or `@staging:`. For somebody who is there but says nothing, write
  `@cast: {BOB: {}}`;
- those drawn in the panel that it is `@over:`.

Scenet never looks for names in the prose. If you write `Maya and Theo by the door.` and Theo says
nothing, he is not drawn. Add `@cast: {THEO: {}}` to draw him.

A panel that has only description, captions or sounds draws nobody. This suits a view of a street,
or a close view of a clock. Its setting and its text are drawn as usual.

A staging relation in the front matter applies only in the panels that draw everybody it names.

If the characters are figures in a picture of yours, each panel has the people that its picture
contains, whoever speaks.

## Off-panel speech

Sometimes a character speaks from outside the panel. Dark Horse writes `CHARACTER (OP):` for this,
Blambot writes `(OFF)`, and screenplays write `(O.S.)` or the older `(O.C.)`. All four mean the same
to Scenet: the speaker is not drawn, and the tail of the balloon ends at the frame, on the speaker's
side. See [off-panel speech](../reference/language/script.md#sayoff_panel).

`ALICE (OP)` leaves Alice out of **that panel** only. The staging relations that name her do not
apply there: `ALICE left_of BOB` is dropped, and a `dropped-relation` note says so. There is one
exception. `BOB looking_at ALICE` still applies, and Bob turns toward the side her voice comes from.

That side is the one where she normally stands. With `at: left_third`, it is the left. To choose
another, write it in the cue: `ALICE (OP, right)`. A speaker who is not in the cast at all, such as
`PHONE (OP)`, is heard from the side nearer the balloon.

Scenet reports `off-panel-speaker` if the panel's own `@cast:` draws her, or if she speaks both on
and off panel in it. If another panel is drawn `@over:` this one, Scenet looks at that panel's own
lines to decide whether she is there.

To leave out somebody who says nothing, write `@cast: {BOB: null}` in the panel. As in YAML, the
relations that name him are dropped too, each with a `dropped-relation` note. If he then speaks with
`(OP)`, the result is the same as with the cue alone.

## One panel over another

Panels that follow each other often have the same place, the same weather, and the same people in
the same positions. If you write all this again each time, you may make a mistake. With `@over:`,
you write only what changes from another panel, as with [`over:`](compile_a_sequence.md) in a YAML
scene:

```{code-block} scenet-script
:caption: Part of a comic script

PANEL 1
@shot: full_shot
@setting: {place: docks, weather: rain}

PANEL 2
@over: 1
@shot: close_up
```

Panel 2 has the same directives as panel 1, except for its shot. It does not take the dialogue: each
panel has only its own lines.

Scenet looks for the panel you name on the same page first. So on page two, `@over: 1` is panel
`2-1`. Then it looks for a panel with that full name, such as `1-3`. The panel can also come later
in the script. If it does not exist, or if the panels go round in a circle, or if a panel is over
itself, Scenet reports `composition` on the `@over:` line.

## Prose is never interpreted

If you write "Alice and Bob face each other on a rainy street corner", Scenet does not draw any
rain. It keeps the sentence for the people who read the script, and the sentence does not change the
picture.

To get rain, use a directive: `@setting: {weather: rain}`.

The prose does have one use. It becomes the panel's
[`description`](../reference/language/description.md#description), which a screen reader reads to
somebody who cannot see the panel. Scenet joins the lines into one paragraph, and removes Markdown's
marks around a word, as in `**Alice**` or `_up_`.

**Everything** in the prose is read aloud, including a note to the artist such as `NOTE: redraw the
rain.` If you want the reader to hear something else, write a directive. Scenet uses it in place of
the prose, exactly as you wrote it:

```{code-block} scenet-script
:caption: Part of a comic script

PANEL 1
@description: Alice waits on a corner in the rain.
NOTE: redraw the rain, heavier.
```

A panel drawn `@over:` another does not take its prose, because it is a different picture. Scenet
refuses a description in the front matter, since every panel would have the same one. If a line of
prose contains a character that an SVG file cannot contain, Scenet reports that line.

## Front matter

A script says what people say and how the camera looks at them. It does not say which drawn
character `ALICE` is, or where she stands. You write this in YAML at the top of the file, between
two `---` lines:

```{code-block} scenet-script
:caption: Part of examples/gallery/13-comic-script.script

---
panel:
  size: [900, 700]
cast:
  ALICE: {reference: alice, pose: pointing,     at: left_third}
  BOB:   {reference: bob,   pose: arms_crossed, at: right_third, facing: left}
staging:
  - ALICE left_of BOB
  - ALICE looking_at BOB
  - ALICE ground_shared_with BOB
---

PAGE ONE

PANEL 1
...
```

What you write in the front matter applies to every panel, like the [shared defaults of a
sequence](compile_a_sequence.md#shared-defaults). Scenet refuses two keys there. A `description`
says what one panel shows. A `script` is not needed, because the dialogue is in the script itself.

You can also write the [document's own keys](../reference/language/document.md) there: `scenet: 1`,
`$schema`, `meta`, and `kind: scene`, the only kind that a comic script can be.

`direction: rtl` there makes the whole script read from the top right, like a manga; see
[`direction`](../reference/language/direction.md#direction). It is for the whole script, so Scenet
refuses `@direction:` under a PANEL heading.

In the example, the ids of the characters are in capitals, like the cues. They do not have to be,
but the id and the cue must match.

## From Python

```python
from scenet import parse_script

panels = parse_script("""---
cast:
  ALICE: {reference: alice}
---

PANEL 1
@shot: close_up
A quiet room.

ALICE
Is anyone there?

PANEL 2
ALICE (whisper)
Anyone?
""")

# Panels are named by the number in their heading.
assert list(panels) == ["1", "2"]
assert panels["1"].camera.shot.value == "close_up"
assert panels["1"].script[0].text == "Is anyone there?"

# The prose line is interpreted nowhere: it is the panel's description, as written.
assert panels["2"].script[0].kind.value == "whisper"
```

The name of a panel is the number in its heading, so `PANEL 1` is `"1"`. The command line uses it in
the names of the files: `umbrella.script` gives `umbrella.1.svg` and `umbrella.2.svg`.

{func}`parse_script <scenet.frontends.script_front.parse_script>` reads the text of a script and
returns its panels, checked but not compiled. {func}`load_script
<scenet.frontends.script_front.load_script>` does the same from a file. To compile a script, give
its path to {func}`scenet.compile <scenet.pipeline.compile>`, which recognises the extension
`.script`.

## The front matter is not optional in practice

Every character who speaks must be in the cast, and the cast is in the front matter. If a cue names
somebody who is not there, Scenet stops with an error and does not draw an empty balloon:

```python
from scenet import ScriptSyntaxError, parse_script

try:
    parse_script("PANEL 1" + chr(10) + "ALICE" + chr(10) + "Hello.")
except ScriptSyntaxError as exc:
    assert "unknown actor" in str(exc)
    assert "ALICE" in str(exc)
```

This is the first error you are likely to see when you use a script that you already have. Add each
speaker to the cast.

## Both frontends produce the same IR

Whether you write a comic script or YAML, Scenet turns it into the same thing, a {class}`PanelIR
<scenet.ir.PanelIR>`, before it works out the layout. So the same panel gives the same picture in
both, and you can choose the one you prefer.

This also matters if you work on Scenet's code. The part that reads scripts, `script_front`,
calculates no positions, and the rest of the program does not know which syntax a document came
from. To add a third syntax, you write a parser and add one line to the table of extensions.
