# How-to guides

Each guide explains how to do one job. If you have never used Scenet, start with
[the tutorial](../tutorial/index).

The Python and command-line examples on these pages are run by Scenet's own tests, so they work as
shown. The examples of GitHub workflows are not run.

## Writing

- **[Compile a sequence of panels](compile_a_sequence.md)** — write several panels in one file, and
  say in each only what changed since the one before.
- **[Compose a page](compose_a_page.md)** — arrange panels in rows and columns, put a small panel
  inside a larger one, or slant the borders.
- **[Write a panel as a comic script](write_a_comic_script.md)** — use the format comic writers
  already use, in English or in French.

## Art and characters

- **[Add your own character](add_your_own_character.md)** — describe a character in a file: its
  skeleton, its body, its face, its poses and its expressions.
- **[Letter over your own art](letter_over_your_own_art.md)** — put your own picture behind Scenet's
  characters.
- **[Letter the people in your own art](letter_the_figures_in_your_art.md)** — add balloons for the
  people already drawn in a picture, by telling Scenet where their faces and mouths are.
- **[Letter in your own font](letter_in_your_own_font.md)** — use a font file of yours for the
  text.

## Output

- **[Print a comic](print_a_comic.md)** — make a PDF for a printer, with the right page size and the extra
  border that gets cut off, and know what to tell the printer.
- **[Make a panel a screen reader can read](make_accessible_output.md)** — give each panel a
  description, so that people who cannot see it can follow the comic.
- **[Export a panel's staging for image models](export_for_image_models.md)** — save the poses,
  positions and depth of a panel in files that image models read.

## Tooling

- **[Install Scenet](install.md)** — install it with pip, uv or pipx, and add its optional parts.
- **[Use the playground](use_the_playground.md)** — use Scenet in your browser, with nothing to
  install.
- **[Get completion and validation in your editor](editor_support.md)** — have VS Code or another
  editor suggest what to write and underline mistakes.
- **[Work out why a panel looks wrong](debug_a_layout.md)** — find out why Scenet put something
  where it did.
- **[Build and check a comic in CI](build_in_ci.md)** — have GitHub check your files and build the
  pictures each time you change them.

## Integration

- **[Use Scenet as a library](use_as_a_library.md)** — build pictures from a Python program of your
  own.
- **[Drive Scenet from a model](drive_from_a_model.md)** — have a chat model or an AI agent write the
  panels.

```{toctree}
:hidden:
:caption: Writing

compile_a_sequence
compose_a_page
write_a_comic_script
```

```{toctree}
:hidden:
:caption: Art and characters

add_your_own_character
letter_over_your_own_art
letter_the_figures_in_your_art
letter_in_your_own_font
```

```{toctree}
:hidden:
:caption: Output

print_a_comic
make_accessible_output
export_for_image_models
```

```{toctree}
:hidden:
:caption: Tooling

install
use_the_playground
editor_support
debug_a_layout
build_in_ci
```

```{toctree}
:hidden:
:caption: Integration

use_as_a_library
drive_from_a_model
```
