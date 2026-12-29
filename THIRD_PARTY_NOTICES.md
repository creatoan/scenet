# Third-Party Notices

Scenet is distributed under the [BSD Zero Clause License](LICENSE) (0BSD). It incorporates and depends on the
third-party components listed below. [Who owns what you build](docs/explanation/licensing.md) says
what that means for the pages you make, in plain words.

## Fonts

### Comic Neue, completed

Licensed under the [SIL Open Font License 1.1][ofl]. Made of four fonts under that licence:

- Comic Neue 2.003, copyright 2014 The Comic Neue Project Authors
  (<https://github.com/crozynski/comicneue>), designed by Craig Rozynski and Hrant Papazian;
- Playpen Sans 2.000, copyright 2023 The Playpen Sans Project Authors
  (<https://github.com/TypeTogether/Playpen-Sans>), by TypeTogether;
- Shantell Sans 1.011, copyright 2022 The Shantell Sans Project Authors
  (<https://github.com/arrowtype/shantell-sans>), by Arrow Type;
- Comic Relief 1.200, copyright 2013 The Comic Relief Project Authors
  (<https://github.com/loudifier/Comic-Relief>), by Jeff Davis.

The face balloons and captions are lettered in when a document names no font.
`src/scenet/fonts/comic-neue/` ships inside the `scenet` wheel: the regular, the italic and the bold
italic of Comic Neue, with the Latin, Greek and Cyrillic letters and the signs they lack added by
Scenet contributors. The characters they had are drawn as they were, but for three that the
published files show wrong: `ţ` in the regular, `ð` in the italic, and `¾` in the italic and the bold
italic; two of them are further apart where the accent of one lay on the other. The
modified fonts stay under the OFL. Every copyright line and the licence are beside them as
`OFL.txt`, what was changed is in `FONTLOG.txt`, and each font's own `name` table says that it is
extended, by whom and from what. None of the four declares a Reserved Font Name, so the result keeps
the name.

`scripts/build_lettering_face.py` makes them from the published files, which are committed: Comic
Neue's in `examples/gallery/fonts/`, the others in `scripts/lettering_sources/`, each with its
`OFL.txt` and none in the wheel. They are the files of
[google/fonts](https://github.com/google/fonts/tree/8b4437f3c0cb803ab2d1a36c7fcebadee3b1a5d4/ofl)
at commit `8b4437f`, and the script refuses any other. `tests/test_comic_neue_completed.py` builds the
faces again and compares every byte.

### Source Sans Pro

Licensed under the [SIL Open Font License 1.1][ofl]. Copyright 2010, 2012, 2014 Adobe Systems
Incorporated (<http://www.adobe.com/>), with Reserved Font Name 'Source'. Designed by Paul D. Hunt.

The text face balloons and captions were lettered in up to Scenet 0.17: the regular (version 2.020),
the italic and the bold italic (1.075). Nothing is compiled in it unless a document names it; it
ships because a Panel Core written then names it by digest, and is drawn in it. It is vendored: `src/scenet/fonts/source-sans-pro/` ships inside the
`scenet` wheel, with the licence beside the fonts as `OFL.txt`, as the OFL requires. The three
files are byte for byte those the `font-source-sans-pro` 0.0.1 package carried, which Scenet
depended on until #435; `tests/test_shipped_faces.py` pins each file's SHA-256 and checks the
licence, in each font's own `name` table and beside it.

No dependency supplies font bytes. A font package could publish other glyphs under the same
version range, and the compiler measures glyph advance widths to size speech balloons: Panel Core
names each face by the digest of its file, and a renderer refuses a face it does not hold. Looking
up a system font would make the result depend on whichever machine compiled it, which is
precisely what a reproducible compiler cannot allow.

### Bangers

Licensed under the [SIL Open Font License 1.1][ofl]. Copyright 2010 The Bangers Project Authors
(<https://github.com/googlefonts/bangers>). Drawn by Vernon Adams.

The display face sound effects are lettered in. It is vendored: `src/scenet/fonts/bangers/`
ships inside the `scenet` wheel, `Bangers-Regular.ttf` with the licence beside it as `OFL.txt`, as
the OFL requires. It is the file from
[google/fonts](https://github.com/google/fonts/tree/cf67eacb4b4c70430d1c02e55ba0d02232e85fa1/ofl/bangers)
at commit `cf67eac` (version 2.100); `tests/test_display_face.py` pins its SHA-256 and checks the
licence, in the font's own `name` table and beside it. The dependency licence gate checks installed
distributions and cannot see a file inside one, which is why the *Dependency licenses* job also
runs `scripts/vendored_fonts.py`: it lists every font the package ships, and fails on one without
its licence beside it.

### Comic Neue (gallery example only)

Licensed under the [SIL Open Font License 1.1][ofl]. Copyright 2014 The Comic Neue Project Authors
(<https://github.com/crozynski/comicneue>). Designed by Craig Rozynski and Hrant Papazian.

The published files the gallery's *Your own font* example letters in, to show `lettering.font`. They
are not part of the `scenet` wheel: they sit in `examples/gallery/fonts/` with the licence beside it as
`OFL.txt`, which the example names with the fonts, so the playground and the skill's copy of the
gallery carry it wherever they carry them. Regular, Italic, Bold Italic and Bold are the files
from [google/fonts](https://github.com/google/fonts/tree/3dd78844021e948ceb633d1dcee3f7885561b5d9/ofl/comicneue)
at commit `3dd7884`; `tests/test_gallery.py` pins each file's SHA-256 and checks the licence, in
each font's own `name` table and beside them.

[ofl]: https://openfontlicense.org/

## Unicode data

The table of the characters an identifier is made of (`src/scenet/identifier_tables.py`, written by
`scripts/build_identifier_tables.py` from Python's `unicodedata`, Unicode 16.0.0) is derived from
the Unicode Character Database, as are the same character classes written into the JSON Schemas
under `editor/schemas/`. The module is under 0BSD **and** the
[Unicode License v3](https://www.unicode.org/license.txt) (SPDX `Unicode-3.0`), which allows the
data to be used, copied, modified and sold without restriction provided its copyright and
permission notice appears with the copies or in the associated documentation. This is that
notice, reproduced from <https://www.unicode.org/license.txt>:

> UNICODE LICENSE V3
>
> COPYRIGHT AND PERMISSION NOTICE
>
> Copyright © 1991-2026 Unicode, Inc.
>
> NOTICE TO USER: Carefully read the following legal agreement. BY
> DOWNLOADING, INSTALLING, COPYING OR OTHERWISE USING DATA FILES, AND/OR
> SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND BY, ALL OF THE
> TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT
> DOWNLOAD, INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.
>
> Permission is hereby granted, free of charge, to any person obtaining a
> copy of data files and any associated documentation (the "Data Files") or
> software and any associated documentation (the "Software") to deal in the
> Data Files or Software without restriction, including without limitation
> the rights to use, copy, modify, merge, publish, distribute, and/or sell
> copies of the Data Files or Software, and to permit persons to whom the
> Data Files or Software are furnished to do so, provided that either (a)
> this copyright and permission notice appear with all copies of the Data
> Files or Software, or (b) this copyright and permission notice appear in
> associated Documentation.
>
> THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
> KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
> MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF
> THIRD PARTY RIGHTS.
>
> IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE
> BE LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES,
> OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS,
> WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
> ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA
> FILES OR SOFTWARE.
>
> Except as contained in this notice, the name of a copyright holder shall
> not be used in advertising or otherwise to promote the sale, use or other
> dealings in these Data Files or Software without prior written
> authorization of the copyright holder.

## ICC profiles

`scripts/make_palette.py` converts the tinted palette through two profiles to the CMYK table
print reads (#280). Each sits beside a README giving its source, licence and SHA-256, which
`tests/test_cmyk_twins.py` pins.

- **`sRGB2014.icc`**, copyright International Color Consortium, 2015, which "may be copied,
  distributed, embedded, made, used, and sold without restriction" if unaltered. It is part of
  the `scenet` package, in `scenet/profiles/`, since the print PDF tags RGB pictures with it and
  so embeds it (#283).
- **`GRACoL2013_CRPC6.icc`**, in `scripts/profiles/` and not part of the wheel or the source
  distribution, copyright X-Rite, Inc., made available by IDEAlliance with X-Rite's
  permission, and which "may be used, embedded, exchanged, included in commercial software and
  shared without restriction" if unaltered.

## Documentation inventories

`docs/_inventories/` holds five other projects' inventories, `objects.inv`, copied unchanged so
that building the documentation reaches no other site. Each is a list of names and the pages
that document them. None is part of the `scenet` package. The licence texts and copyright
notices are in [docs/_inventories/LICENSES.txt](docs/_inventories/LICENSES.txt).

| File | Project | Licence |
|---|---|---|
| `python.inv` | Python | PSF-2.0 |
| `pydantic.inv` | Pydantic | MIT |
| `shapely.inv` | Shapely | BSD-3-Clause |
| `numpy.inv` | NumPy | BSD-3-Clause |
| `mcp.inv` | MCP Python SDK | MIT |

## Runtime dependencies

All runtime dependencies are permissively licensed. CI enforces this on every build via
`pip-licenses` against an allowlist, so this table cannot silently drift.

| Package | Purpose | License |
|---|---|---|
| `pydantic` | Runtime validation of untrusted panel input | MIT |
| `pyyaml` | Parsing the surface syntax | MIT |
| `kiwisolver` | Cassowary constraint solver for actor placement | BSD |
| `shapely` | Occlusion polygons, free-space and intersection tests | BSD |
| `fonttools` | Glyph advance widths for balloon sizing; subsetting faces for live text in print | MIT |
| `numpy` | Numeric arrays in the geometry layer; the veil's noise in print | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| `typing-extensions` | Typing backports pulled in by pydantic | PSF-2.0 |
| `annotated-types`, `typing-inspection` | pydantic support packages | MIT |

License strings above are reproduced exactly as each package declares them in its metadata, which
is what the CI gate compares against.

### The optional `mcp` extra

`pip install 'scenet[mcp]'` adds the MCP server, and with it the official
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (`mcp`, `mcp-types`: MIT) and
the HTTP stack it brings: `starlette`, `uvicorn`, `sse-starlette`, `httpx2`, `httpcore2`
(BSD-3-Clause), `anyio`, `pyjwt`, `jsonschema` (MIT), `opentelemetry-api`, `python-multipart`
(Apache-2.0), `cryptography` (Apache-2.0 OR BSD-3-Clause) and `cffi` (MIT-0), among smaller
support packages. None of it is installed without the extra. The CI gate checks this tree too.

### The optional `watch` extra

`pip install 'scenet[watch]'` adds filesystem event monitoring via `watchfiles` (MIT License)
and what it brings in: `anyio` (MIT) and its support package `idna` (BSD-3-Clause). None of it is
installed without the extra. The CI gate checks this tree too.

## Prior art used as reference, not as code

### Comic Chat (Microsoft Research, 1996)

The algorithms for automatic character placement, camera zoom selection, balloon construction and
reading-order enforcement are informed by Kurlander, Skelly and Salesin, *Comic Chat*, SIGGRAPH '96.

**Nothing from that project is vendored here — neither code nor artwork.** The implementation is
written from the published paper. This is deliberate: although the
[source release](https://github.com/microsoft/comic-chat) is MIT-licensed, the bundled character
artwork is the work of an individual artist and was not confirmed to fall under the code license.
Scenet's skeletal-puppet approach requires none of it, so the cleanest position is to take the ideas
from the literature and write the code from scratch.

### Other influences

Design influences that contributed concepts but no code: Pixar's
[OpenUSD](https://openusd.org/) (composition arcs — references, variant sets, sparse overrides),
[Vega-Lite](https://vega.github.io/vega-lite/) (a high-level grammar compiling to a lower-level one),
the Visual Genome scene-graph vocabulary, and Kress & van Leeuwen's *Reading Images* (gaze vectors
as compositional structure). See [the prior art notes](docs/explanation/prior_art.md) for
the full assessment.
