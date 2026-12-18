# Lettering faces, side by side

Scenet letters in Source Sans Pro, a mixed-case humanist sans, and a design review called the
result "a diagram, not a comic". This page sets the same page in three open-licence faces so the
default can be chosen by looking, not by argument. It is the comparison
[Design decisions](design_decisions.md) promised before any change of the default; it changes
nothing itself. The default is still Source Sans Pro, and the choice is the project owner's.

The page is [the tour](../gallery/tour.md), exactly as `scenet build` draws it, three times over:

- **Source Sans Pro**, the default: regular for speech, italic for captions, bold italic for emphasis.
- **Comic Neue Bold**, named as the one file that letters every face (`lettering: {font: fonts/ComicNeue-Bold.ttf}`).
- **Bangers**, the face Scenet already ships for sound effects, named the same way as a single file. It is a display face drawn in capitals, so it is here as the loud end of the range, not as a likely body face.

Each is set in mixed case, as the tour is written, and in capitals, which is the tour's text
uppercased by the script that makes these pictures: Scenet applies no case change. Click any
picture to open it at its full size, 1500 × 2250.

## At page size

Mixed case on the left, capitals on the right.

### Source Sans Pro (the default)

::::{grid} 2
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/source-sans-mixed.svg
:alt: The tour page lettered in Source Sans Pro (the default), mixed case.
:width: 100%
:target: ../images/lettering/source-sans-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/source-sans-caps.svg
:alt: The tour page lettered in Source Sans Pro (the default), capitals.
:width: 100%
:target: ../images/lettering/source-sans-caps.svg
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

### Bangers

::::{grid} 2
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/bangers-mixed.svg
:alt: The tour page lettered in Bangers, mixed case.
:width: 100%
:target: ../images/lettering/bangers-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/bangers-caps.svg
:alt: The tour page lettered in Bangers, capitals.
:width: 100%
:target: ../images/lettering/bangers-caps.svg
```
:::

::::

## At thumbnail size

The same six pictures at 160 pixels wide, which is what a page looks like in a contents list, a
store listing or a phone's first screen. Rows are faces; the left column is mixed case, the right
column capitals.

**Source Sans Pro (the default)**

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/source-sans-mixed.svg
:alt: The tour page lettered in Source Sans Pro (the default), mixed case.
:width: 160px
:target: ../images/lettering/source-sans-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/source-sans-caps.svg
:alt: The tour page lettered in Source Sans Pro (the default), capitals.
:width: 160px
:target: ../images/lettering/source-sans-caps.svg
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

**Bangers**

::::{grid} 2 2 4 4
:gutter: 2

:::{grid-item}
```{image} ../images/lettering/bangers-mixed.svg
:alt: The tour page lettered in Bangers, mixed case.
:width: 160px
:target: ../images/lettering/bangers-mixed.svg
```
:::

:::{grid-item}
```{image} ../images/lettering/bangers-caps.svg
:alt: The tour page lettered in Bangers, capitals.
:width: 160px
:target: ../images/lettering/bangers-caps.svg
```
:::

::::

## Licence and Latin coverage

Read on 2026-12-19 with `fontTools` from the font files in the repository and the `OFL.txt` beside
each, not from memory. The
checks are of the **regular** file for Source Sans Pro and Bangers and of the **Bold** file for
Comic Neue; Source Sans Pro's italic file passes every one as well.

| | Source Sans Pro | Comic Neue Bold | Bangers |
|---|---|---|---|
| Licence | SIL Open Font License 1.1 | SIL Open Font License 1.1 | SIL Open Font License 1.1 |
| Copyright line | 2010, 2012, 2014 Adobe Systems Incorporated, Reserved Font Name "Source" | 2014 The Comic Neue Project Authors | 2010 The Bangers Project Authors |
| Version | 2.020 (regular) | 2.003 | 2.100 |
| Embedding flag (`OS/2` `fsType`) | 0, installable: no restriction | 0, installable: no restriction | 0, installable: no restriction |
| Where it is today | vendored in the wheel, `scenet/fonts/` | gallery examples only, `examples/gallery/fonts/` | vendored in the wheel, `scenet/fonts/` |
| Accents (é è ê ë à â ç î ï ô ù û ü ÿ, É È Ê À Ç, ñ) | all present | all present | all present |
| œ Œ æ Æ ß | all present | all present | all present |
| Ellipsis … | present | present | present |
| En and em dash – — | present | present | present |
| Curly quotes ‘ ’ “ ” and « » | present | present | present |
| ¿ ¡ € | present | present | present |
| Glyphs in the file | 1942 | 328 | 597 |
| Lower case | its own letters | its own letters | 20 of 26 lowercase letters have outlines identical to their capitals: it is a capitals face |
| Alternate "I" and contextual substitution | an alternate `I.a` (serifed) behind `ss04` and `salt`, which are chosen by hand, not by context; no `calt` | no alternate `I`, no `calt` | no alternate `I`, no `calt` |

What the table does not say. All three licences allow bundling and embedding in a PDF, and the
Reserved Font Name clause only matters if a font is modified and renamed. Whether a face is
*legible* is for the pictures above, not for this table. The wheel today carries Source Sans
Pro and Bangers; choosing Comic Neue as the default would mean vendoring its Bold file (and
whichever other faces `lettering.font` needs) with its `OFL.txt`, as
[the sources](https://github.com/creatoan/scenet/tree/main/src/scenet/fonts) already do for the
other two.

## What to look at

- **Do the captions read at page size?** The default sets them in small italic; with one
  Comic Neue or Bangers file they are upright, because a single file letters every face
  ([Letter in your own font](../howto/letter_in_your_own_font.md)), which also means emphasis is
  set in the same face and shows only as the note says.
- **Does the page still look like a page at thumbnail size,** or does the lettering turn to grey?
- **Capitals.** Scenet does not uppercase text, and applies no glyph substitution, so the pronoun "I"
  has no crossbar in any of the capitals pictures
  ([Capitals are yours to set](../reference/language/lettering.md#capitals-are-yours-to-set)).
  What to do about that is a separate decision.
- **Bangers' mixed case and capitals** look nearly the same, by design.

Regenerate the pictures with `uv run python scripts/build_font_comparison.py`; they are
byte-for-byte the same on every run.
