# Letter in your own font

Scenet writes the text of your comic in Comic Neue, a font that comes with it. To use another font,
put its files beside your document and name them under `lettering`.

## Keep the fonts beside the document

```text
comic/
├── chapter-one.scene.yaml
└── fonts/
    ├── Comic-Regular.ttf
    ├── Comic-Italic.ttf
    └── Comic-BoldItalic.ttf
```

Scenet reads the path from the folder the document is in, so it finds `fonts/Comic-Regular.ttf`
wherever you run `scenet` from. You can also move the whole folder. Scenet refuses an absolute path,
and a path with a backslash: write `/` between folders, on Windows too.

## Name the faces

A face is one style of a font, such as its regular or its italic. You can use one file for
everything:

```{code-block} yaml
:caption: Part of comic/chapter-one.scene.yaml

lettering: {font: fonts/Comic-Regular.ttf}
```

Or you can give a file for each face. Scenet uses `regular` for dialogue, `italic` for captions, and
`bold_italic` for [stressed words](../reference/language/script.md#saytext):

```{code-block} yaml
:caption: Part of comic/chapter-one.scene.yaml

lettering:
  font:
    regular: fonts/Comic-Regular.ttf
    italic: fonts/Comic-Italic.ttf
    bold_italic: fonts/Comic-BoldItalic.ttf
```

Put `lettering:` beside `panels:` and every panel uses it. In a comic script, put it in the front
matter, the settings at the top of the script. If you leave out a face, Scenet uses one of those you
named, and `scenet build` tells you:

```text
note (one): no italic face is named in lettering.font, so italic captions are set in Comic Regular; name one as `italic:`
```

## Build and check

You check and build the document as before:

<!--- skip: next -->

```bash
scenet check comic/chapter-one.scene.yaml
scenet build comic/chapter-one.scene.yaml -o out/
```

If a font file is missing, has an absolute path, or is not a TrueType or OpenType font, `scenet
check` reports `font-file` on the line that names it.

Whoever opens the SVG does not need the font. Scenet draws the letters as shapes in the file.

## From Python

Compile the document from its file. If you have only its text, also give the folder its fonts are
in, as `base`. The compile returns the fonts it read, in `resources`. Give them to `render`:

<!--- skip: next -->

```python
from pathlib import Path

import scenet
from scenet import render

book = scenet.compile(Path("comic/chapter-one.scene.yaml").read_text(), base=Path("comic"))
for name, result in book.panels.items():
    Path(f"{name}.svg").write_text(render(result.core, resources=book.resources))
```

The compiled panel, called the Panel Core, records each face by its family, its style and a digest
of the file, which is a short code calculated from its contents. It does not record where the file
was. If you do not give `render` the fonts, it raises an error. In another font, the text would no
longer fit the balloons that were measured for it.

## In the playground

**Font…**, above the editor, adds `.ttf` and `.otf` files to the document's `fonts/` folder. Name
them in the document as shown above. The playground keeps them only while the tab is open: they are
lost when you reload the page, and a share link does not contain them.

## Keep Source Sans Pro

Up to version 0.17, Scenet used Source Sans Pro by default. Scenet still includes it, so that a
Panel Core compiled with those versions is drawn in the font it names.

To go on using it, copy its folder out of the package. Run this in the folder your document is in:

<!--- skip: next -->

```bash
python -c "import pathlib, shutil, scenet; shutil.copytree(pathlib.Path(scenet.__file__).parent / 'fonts/source-sans-pro', 'fonts', dirs_exist_ok=True)"
```

You can also take [the three files from the
repository](https://github.com/creatoan/scenet/tree/main/src/scenet/fonts/source-sans-pro). Then
name them:

```{code-block} yaml
:caption: Part of comic/chapter-one.scene.yaml

lettering:
  font:
    regular: fonts/SourceSansPro-Regular.ttf
    italic: fonts/SourceSansPro-It.ttf
    bold_italic: fonts/SourceSansPro-BoldIt.ttf
```

## Which fonts

You can use any TrueType or OpenType font that you have a licence for. Most fonts made for comics
are sold, or are free only under their own conditions. That is why Scenet does not include them and
lets you name yours.

Check that your licence allows what you do with the pictures. Scenet draws the letters as outlines,
which most licences allow and some restrict.
