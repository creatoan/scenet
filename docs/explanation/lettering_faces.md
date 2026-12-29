# Lettering faces, side by side

Scenet lettered in Source Sans Pro up to 0.17, a mixed-case humanist sans, and a design review called
the result "a diagram, not a comic". This page sets the same page in three open-licence faces, two of
them weights of one family, so that the default could be chosen by looking, not by argument.

**Comic Neue Regular was chosen**, with its own italic for captions and its bold italic for
emphasis, and it is the default since. [Design decisions](design_decisions.md) says why, and what
was left out of the choice: capitals, and the "I" with a crossbar. To letter in Source Sans Pro
again, [name its files](../howto/letter_in_your_own_font.md#keep-source-sans-pro).

The page is [the tour](../gallery/tour.md), as `scenet build` draws it, three times over:

- **Source Sans Pro**, the default up to 0.17: regular for speech, italic for captions, bold italic for
  emphasis.
- **Comic Neue Regular**, named as the one file that letters every face (`lettering: {font: fonts/ComicNeue-Regular.ttf}`).
- **Comic Neue Bold**, named the same way (`lettering: {font: fonts/ComicNeue-Bold.ttf}`).

So the question the pictures put was the design, and then the weight. The default sets captions and
stressed words in Comic Neue's italic and bold italic, which one file for every face does not.
Bangers, which Scenet ships as the display face for sound effects, stays that and is out of scope
here: it is drawn in capitals only and has no italic, so it is not a candidate for body
lettering.

Each is set in mixed case, as the tour is written, and in capitals, which is the tour's text
uppercased by the script that makes these pictures: Scenet applies no case change. Click any
picture to open it at its full size, 1500 × 2250.

## At page size

Mixed case on the left, capitals on the right.

### Source Sans Pro (the default up to 0.17)

::::{grid} 2
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/source-sans-mixed.svg
:alt: The tour page lettered in Source Sans Pro, mixed case.
:width: 100%
:target: ../images/lettering/source-sans-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/source-sans-caps.svg
:alt: The tour page lettered in Source Sans Pro, capitals.
:width: 100%
:target: ../images/lettering/source-sans-caps.svg
```
:::

::::

### Comic Neue Regular

::::{grid} 2
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/comic-neue-regular-mixed.svg
:alt: The tour page lettered in Comic Neue Regular, mixed case.
:width: 100%
:target: ../images/lettering/comic-neue-regular-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/comic-neue-regular-caps.svg
:alt: The tour page lettered in Comic Neue Regular, capitals.
:width: 100%
:target: ../images/lettering/comic-neue-regular-caps.svg
```
:::

::::

### Comic Neue Bold

::::{grid} 2
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/comic-neue-bold-mixed.svg
:alt: The tour page lettered in Comic Neue Bold, mixed case.
:width: 100%
:target: ../images/lettering/comic-neue-bold-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/comic-neue-bold-caps.svg
:alt: The tour page lettered in Comic Neue Bold, capitals.
:width: 100%
:target: ../images/lettering/comic-neue-bold-caps.svg
```
:::

::::

## At thumbnail size

The same six pictures at 160 pixels wide, which is what a page looks like in a contents list, a
store listing or a phone's first screen. Rows are faces; the left column is mixed case, the right
column capitals.

**Source Sans Pro (the default up to 0.17)**

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/source-sans-mixed.svg
:alt: The tour page lettered in Source Sans Pro, mixed case.
:width: 160px
:target: ../images/lettering/source-sans-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/source-sans-caps.svg
:alt: The tour page lettered in Source Sans Pro, capitals.
:width: 160px
:target: ../images/lettering/source-sans-caps.svg
```
:::

::::

**Comic Neue Regular**

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/comic-neue-regular-mixed.svg
:alt: The tour page lettered in Comic Neue Regular, mixed case.
:width: 160px
:target: ../images/lettering/comic-neue-regular-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/comic-neue-regular-caps.svg
:alt: The tour page lettered in Comic Neue Regular, capitals.
:width: 160px
:target: ../images/lettering/comic-neue-regular-caps.svg
```
:::

::::

**Comic Neue Bold**

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/comic-neue-bold-mixed.svg
:alt: The tour page lettered in Comic Neue Bold, mixed case.
:width: 160px
:target: ../images/lettering/comic-neue-bold-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/comic-neue-bold-caps.svg
:alt: The tour page lettered in Comic Neue Bold, capitals.
:width: 160px
:target: ../images/lettering/comic-neue-bold-caps.svg
```
:::

::::

## Licence and Latin coverage

Read on 2026-12-19 with `fontTools` from the font files in the repository and the `OFL.txt` beside
each, not from memory. The filter is the one the roadmap set: an open licence, static TrueType
files with a regular, an italic and a bold italic, Latin coverage for what the gallery needs, and
the x-height the face gives at print size.

| | Source Sans Pro (Regular) | Comic Neue Regular | Comic Neue Bold |
|---|---|---|---|
| Licence | SIL Open Font License 1.1 | SIL Open Font License 1.1 | SIL Open Font License 1.1 |
| Copyright line | 2010, 2012, 2014 Adobe Systems Incorporated, Reserved Font Name "Source" | 2014 The Comic Neue Project Authors | 2014 The Comic Neue Project Authors |
| Version | 2.020 | 2.003 | 2.003 |
| Static TrueType (`glyf`, no variation tables) | yes | yes | yes |
| The faces Scenet names: regular, italic, bold italic | all three vendored in the wheel (`scenet/fonts/`) | all three vendored in the wheel (`scenet/fonts/`) | same family |
| Embedding flag (`OS/2` `fsType`) | 0, installable: no restriction | 0, installable: no restriction | 0, installable: no restriction |
| Where it is today | vendored in the wheel | vendored in the wheel | gallery examples only |
| Accents (é è ê ë à â ç î ï ô ù û ü ÿ, É È Ê À Ç, ñ) | all present | all present | all present |
| œ Œ æ Æ ß | all present | all present | all present |
| Ellipsis … | present | present | present |
| En and em dash – — | present | present | present |
| Curly quotes ‘ ’ “ ” and « » | present | present | present |
| ¿ ¡ € | present | present | present |
| Glyphs in the file | 1942 | 328 | 328 |
| x-height (`OS/2` `sxHeight`, units per em 1000) | 486 | 487 | 487 |
| x-height at 8 pt (print) | 3.89 pt, 1.37 mm | 3.90 pt, 1.37 mm | 3.90 pt, 1.37 mm |
| Cap height | 660 | 670 | 670 |
| Alternate "I" and contextual substitution | an alternate `I.a` (serifed) behind `ss04` and `salt`, chosen by hand, not by context; no `calt` | no alternate `I`, no `calt` | no alternate `I`, no `calt` |

The x-heights are the same to a thousandth of an em, so at one type size the faces' small letters
are equally tall; what differs is the design and the weight, which the pictures show. All three
licences allow bundling and embedding in a PDF, and the Reserved Font Name clause only matters if
a font is modified and renamed. Whether a face is *legible* is for the pictures above, not for this
table. The wheel carries Comic Neue, Bangers and Source Sans Pro, each with its `OFL.txt` beside it
([the sources](https://github.com/creatoan/scenet/tree/main/src/scenet/fonts)).

The number of glyphs is where they part. Both Comic Neue weights lack Greek, Cyrillic, Vietnamese,
and some letters of Turkish, Romanian, Latvian, Lithuanian, Welsh, Maltese and romanised Japanese,
all of which Source Sans Pro draws.

## What to look at

- **Do the captions read at page size?** Source Sans Pro sets them in small italic here; with one
  Comic Neue file they are upright, because a single file letters every face
  ([Letter in your own font](../howto/letter_in_your_own_font.md)), which also means emphasis is
  set in the same face and shows only as the note says.
- **Does the page still look like a page at thumbnail size,** or does the lettering turn to grey?
- **Regular or bold?** The same design at two weights: how much does the heavier one cost in
  balloon size, and does the lighter one hold up at thumbnail size?
- **Capitals.** Scenet does not uppercase text, and applies no glyph substitution, so the pronoun "I"
  has no crossbar in any of the capitals pictures
  ([Capitals are yours to set](../reference/language/lettering.md#capitals-are-yours-to-set)).
  What to do about that is a separate decision.

Regenerate the pictures with `uv run python scripts/build_font_comparison.py`; they are
byte-for-byte the same on every run.
