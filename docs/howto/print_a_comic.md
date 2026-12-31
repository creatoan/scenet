# Print a comic

A web page shows the SVG. A printer needs a PDF, with the exact size of the page and a little extra
picture around it that will be cut off. `scenet build --pdf` writes one beside the SVGs, from the
same drawing.

## Give the page its printed size

You need two sizes. The trim is the size of the page after it is cut. The bleed is a strip around it
that is printed and then cut off, so that no white line shows if the cut is slightly out of place.
Write the trim as `page.size` and the bleed as `page.bleed`. Both are in units of a tenth of a
millimetre:

```{code-block} yaml
:caption: Part of a scene document

# A US comic: 6.625 x 10.25 in, with the 0.125 in bleed US printers ask for.
page: {size: [1682.75, 2603.5], bleed: 31.75, margin: 90, gutter: 30, tier_gutter: 45}
```

| Format | `size` | `bleed` |
|---|---|---|
| US comic, 6.625 × 10.25 in | `[1682.75, 2603.5]` | `31.75` (0.125 in) |
| Tankōbon, B6, 128 × 182 mm | `[1280, 1820]` | ask the printer; `30` is 3 mm |
| The default page, 200 × 300 mm | `[2000, 3000]` | `0` |

Ask your printer for both numbers. They are not the same everywhere: for a Franco-Belgian album, for
example, each publisher has its own.

The bleed goes around the page, so nothing on the page moves. A page with no bleed is printed at its
trim size. If your document has no pages, each panel is printed at its own size, at the same scale.

If the picture of a panel should reach the edge of the cut page, write `bleed: true` where you place
that panel. To choose the sides, write for example `bleed: [top, left]`. The picture then goes out
to the end of the bleed, with no border on those sides. Scenet places the characters inside the trim
and the text inside the page's margin, so the printer cuts off only picture. The page needs a
`bleed` too. Without one, the panel stops at the trim, and Scenet tells you in a note. See [the
language reference](../reference/language/page.md#page-and-pages).

## Build it

```bash
scenet build examples/gallery/70-a-page-for-print.scene.yaml --pdf -o out/
```

This writes `out/70-a-page-for-print.pdf` beside the SVGs. The PDF has one page for each page of the
document. A panel that is on no page is not printed. If the document has no pages, the PDF has one
page for each panel.

`-o` gives the name of the SVG, so Scenet refuses a name ending in `.pdf` there. In the
[playground](https://creatoan.github.io/scenet/playground/), the Print tab shows the same PDF, and
Download saves it.

From Python, `render_pdf` returns the contents of the PDF:

```python
import scenet
from scenet import render_pdf

book = scenet.compile("""
cast: {a: {reference: alice}}
page: {size: [1682.75, 2603.5], bleed: 31.75}
pages: [{tiers: [{panels: [one]}]}]
panels: {one: {script: [{say: {by: a, text: "Off to the printer."}}]}}
""")
pdf = render_pdf(book.core, resources=book.resources)
assert pdf.startswith(b"%PDF-1.6")
```

## What it prints in which ink

This section is for you if your printer asks questions about the file, or if you prepare files for
print. A press prints with four inks: cyan, magenta, yellow and black, together called CMYK, where K
is black. Each ink has its own printing plate. Scenet chooses the inks for each thing in the
picture:

- **Text, balloon borders and all lines are 100% black, printed over what is under them** (they
  overprint). If the plates are slightly out of line, the text stays sharp and has no white edge.
- **White areas leave the paper empty** (they knock out): balloons, the background of the panel, and
  white letters on a dark caption.
- **Greys are printed with black ink only.** Scenet chooses the percentage that gives the same
  lightness on paper, using the profile described below. A grey that is darker than black ink alone
  can print becomes 100% black.
- **The dark foreground of a night scene uses two inks**, C40 K100, for a deep and even black. This
  is within the ink limit of any printer. Small text stays 100% K.
- **A tinted palette is printed in colour.** Each of its colours has a fixed equivalent in CMYK,
  described below. With `--mono`, Scenet prints the greys that match the colours instead, as it
  draws them in the SVG.
- **Your own pictures are put in the file with their pixels unchanged.** An RGB picture stays RGB.
  Scenet marks it with the ICC's sRGB profile, so that the printer's software converts the colours
  that a browser shows. A grey picture is printed with black ink only, and a CMYK JPEG as it is.
  JPEGs and most PNGs go in as the file's own data. Scenet does not keep a colour profile that is in
  the picture (`gAMA`, `iCCP` or `sRGB` in a PNG, or the profile of a JPEG), and reads the picture
  as sRGB.
- **Transparent things are mixed in CMYK**, on every page. These are the rain, at 85%, and the fog.
  Each page says so, so that the printer's software does not turn a grey into four inks.

**The colours are made for one way of printing**, called CGATS21-2-CRPC6 (GRACoL 2013,
coated #1 sheetfed). A tinted palette has twenty colours for the backdrop, one for the fog, one for
the rain, and the `warm` caption. We converted each from sRGB to CMYK through the profile of that
way of printing, with the program littleCMS. We used relative colorimetric conversion with black
point compensation, as page-layout programs do. Text and lines stay 100% black over them.

Before you print many copies, know that:

- **We never checked the colours on paper**, only against the profile and on screen. The same is
  true of the greys. Ask for a proof, a test print, first.
- **This way of printing is a US one.** A European printer, who uses FOGRA39 or FOGRA51, converts
  the file for their press, as they do with other files. This is normal.
- **The darkest colour uses 310% ink** (the foreground at night, C85 M73 Y55 K97). This is under
  GRACoL's limit, but above the 300% that some comic printers ask for.
- **Transparent things look slightly different from the SVG**, because a press mixes inks and a
  screen mixes RGB light.

**Fog and clouds look the same in print as in the SVG.** The SVG draws them with a filter,
`feTurbulence`, that PDF does not have. For print, Scenet calculates the same pattern, with the
formula of SVG 1.1 and the same seed and frequencies, and puts it in the PDF as a transparent layer.
The layer is in the same place as in the SVG: in front of the backdrop behind the characters, and
behind the backdrop in front of them. It makes what is under it paler, not darker. The pattern has
one point every two page units, or 127 dpi. We compared this with a pattern twice as fine, and the
print is the same. A panel with fog makes the file a few hundred kilobytes larger.

`scenet build` tells you in its notes when the print differs from the SVG or may disappoint you:

- **A colour that is not in the palette** is printed in grey. This happens only if you edited a
  Panel Core by hand.
- **A picture has less than 300 dpi** at its size on the page. It will look soft in print.
- **A font may not be embedded**, with `--live-text`. Its text is then printed as outlines.

## Lettering as text

Normally the letters in the PDF are shapes. With `--live-text`, they are real text, as in the SVG,
so a reader can select, search and copy the words:

```sh
scenet build comic.scene.yaml --pdf --live-text
```

The letters look the same and stay in the same places, in the same 100% black. The PDF contains each
font, reduced to the characters it uses. Sound effects stay shapes, because they are drawn like
pictures.

A font can go in the PDF only if its licence allows it. Scenet reads this in the font file itself
(`fsType`, in its `OS/2` table):

- If the font is marked as installable, for print and preview, or editable, it goes in. If it may
  not be reduced, it goes in whole.
- If its licence is restricted, or allows only its bitmaps, its text stays as shapes, and a note
  names the font.
- The same happens with a CFF2 font, which a PDF 1.6 file cannot contain.

The fonts that come with Scenet are Comic Neue, Bangers and Source Sans Pro. Their licence, the SIL
Open Font License, lets you put them in a document, whole or reduced. What you build belongs to you,
and you may sell a comic that contains these fonts. See [Who owns what you
build](../explanation/licensing.md).

A PDF made in the playground may differ by a few bytes from one made on the command line, because
the playground has its own build of fontTools, the library that reduces the fonts. The letters and
their places are the same.

## What it does not do

**Scenet does not claim that the file is PDF/X**, the standard that some printers ask for. No free
tool can check PDF/X-4, so we have not checked it, and the file does not say that it conforms.

- What the file has: PDF 1.6, a TrimBox and a BleedBox, CMYK drawings, every font embedded, RGB
  pictures marked as sRGB, every page mixed in CMYK, `/Trapped /False`, and an output intent that
  names GRACoL 2013, `CGATS21-2-CRPC6`, without its profile.
- What PDF/X-4 also needs: dates, XMP metadata with `GTS_PDFXVersion`, and the profile inside the
  file.

If your printer asks for PDF/X-4, convert the file with Acrobat Pro's Preflight ("Convert to
PDF/X-4"), callas pdfToolbox or Enfocus PitStop. Choose GRACoL 2013 as the output condition. The
report of that tool tells you whether the result conforms. PDF/X-1a is harder to reach, because it
allows neither the transparent rain, at 85%, nor RGB pictures. We follow this work in [PDF/X
conformance and paper proofing](https://github.com/creatoan/scenet/issues/414).

**It adds no crop marks**, the small lines that show where to cut. The file gives the size of the
cut page in its TrimBox and BleedBox, and the printer's software adds the marks.

**The text has no structure for screen readers.** With `--live-text`, you can select and search the
words, but the file is not PDF/UA. Without it, the letters are shapes, as in the SVG, so there is no
font in the file and none can be missing.

## Check the plates

You can see what each ink will print. Ghostscript separates the PDF as a press does, with
overprinting, and writes one TIFF image for each ink:

```sh
gs -dSAFER -dBATCH -dNOPAUSE -sDEVICE=tiffsep -sCompression=none -r254 \
   -sOutputFile=plates/page.tif out/70-a-page-for-print.pdf
```

At 254 dpi, one page unit is one pixel. `page(Black).tif` has the text, all the lines and the deep
black of the night. In `page(Cyan).tif`, there is no hole where the text goes over the picture,
because the text is printed over it.

`qpdf --check` checks the structure of the file. Our CI runs both programs on every change
(`tests/test_print_separations.py`), and keeps the images as an artifact.
