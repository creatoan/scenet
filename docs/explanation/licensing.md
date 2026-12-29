# Who owns what you build

The short answer: **what you build with Scenet is yours.** Sell it, print it, change it, put it
on a shelf. Nothing has to be credited to Scenet, and no fee or permission is owed.

This page says that in full, and lists every licence that travels with the package, so you
need not read the licence texts to know where you stand.

```{note}
The statement about output below is the project's stated intent. It is not legal advice, and
the licence texts it summarises are what bind.
```

## The pages you build

The SVG, PDF and other files `scenet build` writes from your documents are yours. That holds
for every output the compiler makes, whatever it is used for, including a comic you sell.
Scenet asks for no attribution, and adds no notice you must keep.

What you wrote is yours to begin with: your YAML, your script, your dialogue, your story. The
compiler does not claim anything in them.

## The characters and backdrops

The bundled puppets (Alice and Bob) and every backdrop, place, mark and balloon the compiler
draws are part of Scenet, which is [0BSD](https://github.com/creatoan/scenet/blob/main/LICENSE):
use it for anything, with no notice to keep. As drawn in your pages they carry no restriction,
and no image model has been used anywhere in making them.

## The fonts

Three families ship inside the package, all under the
[SIL Open Font License 1.1](https://openfontlicense.org/) (OFL):

- **Comic Neue** letters balloons and captions. It is completed with letters of Playpen Sans,
  Shantell Sans and Comic Relief so that it writes the Latin alphabets of Europe, Vietnamese,
  romanised Japanese, Greek, and the Cyrillic of the Slavic languages.
- **Bangers** letters sound effects.
- **Source Sans Pro** lettered balloons and captions up to Scenet 0.17. It ships so that a Panel Core
  compiled then is still drawn in the face it was measured in.

Your comic may use them freely, and **embedding them in a comic you sell is allowed**: the OFL
lets a document carry a font, whole or as a subset, in print or on screen. Lettering is also
emitted as glyph outlines by default, so a page often carries no font file at all.

What the OFL asks is about the *font files themselves*. If you pass those files on, as their own
download or inside a product that is a font, the licence text travels with them, you do not sell
them on their own, and a modified font does not use a Reserved Font Name. The files sit in the
package with their `OFL.txt` beside them for that reason. A comic is not a font, so none of this
touches the pages you build.

The gallery's *Your own font* example names the published files of Comic Neue, also OFL. They are not
part of the package.

## The colour profile

The print PDF tags RGB pictures with the International Color Consortium's sRGB profile
(`sRGB2014.icc`), which the ICC allows to be "copied, distributed, embedded, made, used, and
sold without restriction" if unaltered. The terms are in `scenet/profiles/README.md`, inside
the package.

## What the package ships

| What | Where in the wheel | Licence | Licence text |
|---|---|---|---|
| Scenet itself | `scenet/` | 0BSD | `LICENSE` |
| Source Sans Pro (3 files) | `scenet/fonts/source-sans-pro/` | OFL-1.1 | `OFL.txt` beside the fonts |
| Comic Neue, completed (3 files) | `scenet/fonts/comic-neue/` | OFL-1.1 | `OFL.txt` beside the fonts |
| Bangers | `scenet/fonts/bangers/` | OFL-1.1 | `OFL.txt` beside the font |
| sRGB2014 ICC profile | `scenet/profiles/` | ICC terms (free to use, embed and sell, unaltered) | `README.md` beside it |
| Identifier character table (`identifier_tables.py`) | `scenet/` | 0BSD AND Unicode-3.0 | the notice in the third-party notices |
| Runtime dependencies | installed separately | permissive; CI checks each | [third-party notices](https://github.com/creatoan/scenet/blob/main/THIRD_PARTY_NOTICES.md) |

The wheel's metadata (PEP 639) names every one of those licence files, and a test builds the
wheel and checks that each font and profile inside it has its licence inside too
(`tests/test_wheel_contents.py`).

The [third-party notices](https://github.com/creatoan/scenet/blob/main/THIRD_PARTY_NOTICES.md)
give each component's copyright line and where it came from.
