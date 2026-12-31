# Limits (normative)

Every size, count and length in the language has an upper bound. Without one, a single line
could make the compiler work without end: rain over a panel a million units wide was a hundred
million streaks. The limits are generous for real comics -- nothing in the gallery comes within
half of one -- and a document past one is refused before anything is compiled, with the finding
[`limit`](../diagnostics.md#limit) at the value, which says the limit and the value past it.

A panel unit is a tenth of a millimetre printed, so a panel of 10 000 units is a metre wide.

| Limit | Value | What it bounds |
|---|---|---|
| `panel_side` | 10 000 | A panel's width or height, in panel units |
| `page_side` | 10 000 | A page's width or height, in panel units |
| `panels_per_page` | 200 | The panels one page lays out, insets included |
| `pages_per_document` | 1 000 | The pages one document lays out |
| `panels_per_document` | 10 000 | The panels one document holds |
| `actors_per_panel` | 50 | The cast members of one panel |
| `events_per_panel` | 100 | The lines, captions and sounds of one panel's script |
| `characters_per_text` | 2 000 | The characters of one line, caption, sound or description |
| `image_bytes` | 134 217 728 | The bytes of a supplied picture's file, 128 MiB |
| `image_pixels` | 200 000 000 | The pixels of a supplied picture, its width times its height |
| `font_bytes` | 67 108 864 | The bytes of a font file, 64 MiB |
| `document_bytes` | 8 388 608 | The bytes of a document in UTF-8, and of a puppet file or an artwork contract, 8 MiB |

An identifier, an actor id or a panel name, is at most 64 characters; see
[identifiers](identifiers.md). A [puppet file](puppet.md#parts) has at most 200 parts, a shape among
them at most 200 points, and all its shapes together at most 2 000: more is a finding of
`puppet-file`, and a host cannot change any of the three. The numbers and lists of
a puppet file have [their own limits](puppet.md#the-numbers), as do those of an
[artwork contract](../asset_contract.md#artwork-contracts). A document's
[`meta.creators`](document.md#metacreators) lists at most 100 creators, and its
[`language`](document.md#language) is at most 100 characters, each a `limit` finding past it.

A file is refused by its size before a byte of it is read: a picture, a font, a puppet file or an
artwork contract larger than its bound is a finding of the file's own rule (`image-file`,
`font-file`, `puppet-file`, `artwork-contract`), at the key that names it, and a document file
larger than `document_bytes` is not read at all. Those bounds are also
`scenet.limits.DOCUMENT_BYTES`, `IMAGE_BYTES` and `FONT_BYTES`, read at each read, so a host can
lower them before it compiles. A document given as text, not as a file, is a `limit` finding.

The JSON Schemas state the limits they can -- a panel's size, the length of a text, the size of a
cast, a script, the panels and the pages -- so an editor and a model see them too. The others, the
panels on a page and the files a document names, `scenet check` finds.

## What a font may expand to

A glyph can name other glyphs as its parts, and a CFF charstring can call subroutines, so a font
file of two kilobytes can name a million million parts. A kerning table reaches its parts by
offsets, and can name one of them thirty thousand times. A character map declares ranges of code
points, and twelve bytes declare all of Unicode. A table says how many items it lists, and
four bytes can say four thousand million; its names can all be the same bytes, and a web font's
tables can be packed a thousand times smaller than they are. A lettering face is held to more
bounds, and one past any of them is refused under `font-file` as too large to letter with, before
room is made for what it says it holds:

| Bound | Value | What it counts |
|---|---|---|
| A glyph | 16 384 | Its points and parts, or its charstring's numbers, operators and calls, however deep they sit |
| A glyph's nesting | 64 | The parts or subroutines one inside another |
| A contour | 3 000 | The points of one contour of a TrueType glyph: drawing it takes time that grows with their square |
| A face's letters | 8 000 000 | The points and parts of each distinct glyph, added up over the letters the face is read with, those one panel writes in it, or those print embeds from it; a contour counts its points squared over 256 more |
| A face's character maps | 500 000 | The code points each subtable of its `cmap`, and of a `DMAP` table, declares, used or not, a variation selector's ranges and mappings included; each subtable listed counts 256 more, and one more for each 16 of its bytes |
| A face's kerning | 2 000 000 | The lookups its `kern` feature lists, and in them the glyphs a coverage or class definition names, the pairs, the class cells and the sizes of a hinting device, or a legacy `kern` table's pairs; each lookup and subtable counts 256, and each time a table is named counts again. A legacy subtable counts one more for every 256 bytes of its table |
| A web font, unpacked | 67 108 864 | The bytes a `WOFF` or `WOFF2` unpacks to, its tables and its metadata together: as many as a font file may hold, so a host that lowers `FONT_BYTES` lowers both. The packed tables of a `WOFF` are no larger together than its file |
| The contours of a `WOFF2` | 700 000 | `WOFF2` only: the bytes that give each contour's points, one for a contour of up to 252 |
| The points of a `WOFF2` | 20 000 000 | `WOFF2` only: the points of all its glyphs |
| The composite parts of a `WOFF2` | 1 048 576 | `WOFF2` only: the bytes of the parts its composite glyphs are made of, at least six for each |
| The outlines of a `WOFF2` | 5 000 000 000 000 | `WOFF2` only: its glyphs, times the bytes copied to go through its packed outlines for each: its points, three times the moves between them, its boxes and its hints |
| A composite glyph | 344 064 | The bytes of one TrueType composite glyph: 16 384 parts at their longest, and their hints |
| A face's `CFF ` or `CFF2` table | 1 000 000 | Its glyphs, its subroutines, the bytes of its dictionaries, and what its variation store and its choice of dictionaries expand to, a part two dictionaries share counted for each; each font dictionary counts 256 more, and a private one's bytes count again for each region its variations may name |
| A `CFF ` face's repeated names | 100 000 000 | How many of its glyphs have a name another has already, times its glyphs: telling them apart goes through every name each time. Those names spell out 4 194 304 bytes at most |
| A face's names | 4 194 304 | The bytes the records of its `name` table spell out, those that name the same bytes counted each. The records times the bytes of the table are 4 294 967 296 at most |
| A variable face's places | 500 000 | The places along its axes that its named instances and its glyphs share, each axis counted |
| Places to spare | 1 024 | The places its `loca` table has past those its glyphs need |
| Glyphs | 200 000 | The glyphs an extended face says it has: a classic one has 65 535 at most |

The largest glyph of any face on a Mac counts 6 022 points and parts, the longest contour of any
TrueType face there has 1 439 points, and the 10 000 heaviest characters of the heaviest Chinese,
Japanese or Korean face add up to about 6 000 000. The heaviest kerning found on a Windows 11 PC
and in its programs is a Calibri Light's, at about 470 000; the heaviest face Windows itself comes
with, Gabriola, counts about 124 000. The widest character maps found on a Mac, a Hiragino Sans
CNS's, count about 176 000. One font a Mac comes with is past this bound and is refused:
LastResort, which maps every code point there is to a box that names its block. Of 1 293 faces on
that Mac, the fullest `CFF ` table, a Hiragino Sans GB's, counts 179 202, the longest names are
53 234 bytes, and no `loca` has a place to spare. The longest composite glyph is 588 bytes, and
the most places along its axes a face names are 1 772.

A `WOFF2` has bounds of its own because its outlines are packed apart and must be rebuilt, which
takes time that grows with the square of its contours, of its composite parts, and of its glyphs
and points together. The same face as a TTF or an OTF file has nothing to rebuild, and is read.
The most contours of any face on that Mac are STHeiti Light's, 350 670, which is also the most to
copy, at 3 600 000 000 000 bytes; the most points are Xingkai SC's, 15 389 899. The most composite
parts are DecoType Nastaleeq Urdu's, 6 792 552 bytes: it is past the bound, so as a `WOFF2`, which
took 97 seconds to open, it is refused. The next, Arial Unicode's, are 237 920. A `WOFF2` near one
of these bounds can still take a minute or two to open, once for each file. One is read only where
Brotli is installed beside Scenet.

A glyph at both of its bounds is drawn in up to about half a second on the computers it was
timed on.

Each letter a document writes in a font of its own is drawn as the document is compiled or
checked, so `scenet check` refuses what `scenet build` would, a letter the face cannot draw at
all included. The distinct letters each panel writes in one font file are counted against the
face's 8 000 000 before any of them is drawn. A panel near that bound, in a face made to reach
it, can take a minute or more, for each face and each panel, to check. A face made to reach the
bound of its kerning takes tens of seconds to read, once for each file.

Print counts what it embeds from a face over the whole document, so panels that each stay within
the bound can pass it together there: `--live-text` then says so, and a build without it letters
them in outlines.

These bounds are not in `Limits`, and a host cannot change them.

## Tighter limits

`scenet.limits.Limits` holds them, and `scenet.limits.LIMITS` is the language's. A host that
compiles documents it does not trust may hold them to less: a `Limits` with any value lowered, but
none raised, which `scenet.mcp.build_server(limits=...)` takes for every request.
