# Use the playground

The [playground](https://creatoan.github.io/scenet/playground/) lets you use Scenet in your browser.
You write the document on the left, and the picture on the right changes as you type. You do not
install anything, and nothing you type leaves the page.

## Open an example

The playground opens on a page of four panels, [An umbrella for two](../gallery.md#an-umbrella-for-two),
which Scenet draws without any picture file. The **Example** menu has every example of the
[gallery](../gallery.md), in the same groups as the [author's tour](../tutorial/index.md). Use the
arrows **Previous example** and **Next example** to go through them in order. Under the editor, a
sentence says what the example shows and links to the page that explains it.

You can link to an example. Add `#example=` and the example's id to the address:
[`#example=two-characters`](https://creatoan.github.io/scenet/playground/#example=two-characters)
opens the panel with the umbrella. When you choose an example, its link appears in the address bar,
until you change something. The id of an example never changes, so your link keeps working. Older
links, which use the name of the file, work too.

Your browser keeps your changes when you reload the page. **Reset to example** deletes them and
brings the example back.

## Write, and read what the compiler says

As you type, the editor suggests keys and values. Point at a key to read what it means. The editor
uses the same schema, a description of the language, as the VS Code extension.

If your document starts with a [`$schema` line](editor_support.md) that names another schema, such
as a release's `/vX.Y/` one, remove that line. The editor loads no other schema, and would report
that it cannot load this one.

When there is a mistake, the editor underlines the line and lists the finding under the picture.
Click it to go to the line. **Notes** are listed over the picture: first those of `scenet check`,
then what Scenet did that you did not ask for. Each has a name, under which [the diagnostics
reference](../reference/diagnostics.md) explains it.

The examples of *What Scenet tells you* end with a line that is commented out, and that would cause
an error. **Try it** puts the line back. Ctrl+Z undoes this.

## Look at the output

The tabs over the output show the same document in several ways:

- **Panel**: the picture, as `scenet build` writes it.
- **Overlay**: the shapes Scenet used to work out the layout, as [`--debug`](debug_a_layout.md)
  draws them. It works for one panel and for a whole scene.
- **Panel Core**: every position and size that Scenet decided, as text. You can fold it but not
  change it.
- **Depth**, **Mask**, **Pose**, **Boxes** and **Semantics**: the [files for image
  models](export_for_image_models.md), with all the panels side by side, each under its name. The
  pose and the boxes are JSON files, and the tab draws a picture of them. The playground makes these
  files only while one of these tabs is open, so that typing stays fast.
- **Screen reader**: what a screen reader receives, which is every image and group with a name in
  the SVG, and its words. See [Make a panel a screen reader can read](make_accessible_output.md).
- **Print**: the PDF that `scenet build --pdf` writes, with a list above it of what the PDF leaves
  out. Some browsers, for example on a phone, cannot show a PDF inside a page. There, use the link
  to open the file. See [Print a comic](print_a_comic.md).
- **Files**: the files beside the document. They are the gallery's pictures, artwork contracts and
  puppets, and those you added with **Font…**, **Image…** and **Puppet…**.

To change the size of the picture, use **Zoom in**, **Zoom out**, **Fit** and **100%**, or scroll or
pinch over it. Drag the picture to move it. Double-click to switch between Fit and 100%. When the
picture has the focus, the keys `+`, `-`, `0`, `1` and the arrows do the same. The zoom stays as it
is while you edit, and goes back to Fit when you open another document.

**Full screen** gives the output the whole screen. To make the editor or the output wider, drag the
divider between them, or move it with the arrow keys.

The **Output** menu has some of the choices you have with `scenet build` on the command line. You
can have the letters as live text (`--live-text`). For a document of several panels, you can show
its pages, a strip (`--strip`), or each panel on its own. Your browser remembers the choice, but a
share link does not contain it.

## Bring your own files

Three buttons add a file to the document's folder. The playground keeps the file only while the tab
is open: it is lost when you reload the page, and a share link does not contain it.

- **Font…** adds a `.ttf` or `.otf` file to `fonts/`. Use it with `lettering: {font:
  fonts/Name.ttf}`. See [Letter in your own font](letter_in_your_own_font.md).
- **Image…** adds a `.png` or `.jpg` file to `art/`. Use it with `setting: {image: art/Name.png}`.
  If the picture has people in it, also add its `art/Name.art.yaml`, to put balloons around them.
  See [Letter over your own art](letter_over_your_own_art.md).
- **Puppet…** adds a character, a `.puppet.yaml` file, to `puppets/`. Use it with `reference:
  puppets/Name.puppet.yaml`. The status line shows you what to write. See [Add your own
  character](add_your_own_character.md).

## Keep and share

**Download** saves what you see: the panel as an SVG, or as a PNG at twice its size; the overlay;
the Panel Core; each file for image models; the PDF for print; or the document itself. The files
have the names `scenet build` gives them. If the document has several panels, their files for image
models come in one ZIP. Ctrl+S saves the document.

**Share** copies a link that contains your whole document, compressed, after the `#`. Browsers do
not send that part of an address to a server, so nobody else stores your document. It exists only in
the link.

## Which version it runs

Every version of Scenet has its own playground. The one at the main address runs the latest release,
`/dev/` runs the `main` branch, and `/vX.Y/` runs that version. Use the switcher beside the title to
go from one to another. Your document goes with you. The playground tells you when it runs `main` or
an old release. A link from this documentation opens the playground of the version you are reading
about.

## The compiler it runs

The playground runs the same Scenet as the command line, unmodified. It is a Python program, and
[Pyodide](https://pyodide.org/) lets it run inside the browser: the page installs the exact wheel
`uv build` produces, which is Scenet's installation package. So the pictures are the ones the
command line would make. Every example it offers is a file of the gallery, and Scenet's tests
compile them all.

The page loads everything from its own site. It uses no outside server and does not track you.

[The playground's README](https://github.com/creatoan/scenet/blob/main/playground/README.md)
explains how the page is built.
