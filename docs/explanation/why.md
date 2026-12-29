# Why Scenet

Describe what is in a comic panel, not where things go: who is there, how the camera frames them,
where they stand and what they say. Scenet takes that description and works out the rest. This
page says why that is worth doing, and who draws the result. For what Scenet does today, see
[What Scenet does today](status.md).

## The document says what is in the panel

A drawing format says *how to draw*: SVG holds paths and coordinates, and nothing in it says that
these shapes are two people, or which of them speaks first. A Scenet document says that half. It
names who is in the panel, how the camera frames them, how they stand to each other and what
they say, in the order it is read; a sequence, a page or a comic script says the same of many
panels. Nobody writes a coordinate. The document is the source: kept in version control,
reviewed, diffed, compiled again.

## Scenet decides where, and draws it

The compiler resolves the document into [Panel Core](../reference/panel_core.md), every position
and size decided, and draws that in one plain house style: as the SVG it writes for the screen,
and as the [PDF for print](../howto/print_a_comic.md), with its trim, its bleed and its lettering
on the black plate. Both draw Panel Core and decide nothing.

## The style can be someone else's

Line, hatching, colour beyond the {term}`value ladder`, how a face is drawn: Scenet's renderers
draw these one plain way, and the compiler is not meant to grow a style of its own. To have them
otherwise, give the drawing to someone else:

- **An artist's art.** Scenet [letters over a picture](../howto/letter_over_your_own_art.md)
  someone painted, [around the people it draws](../howto/letter_the_figures_in_your_art.md), or
  poses [characters of their own](../howto/add_your_own_character.md).
- **An image model**, fed by [the exports](../howto/export_for_image_models.md): each panel's
  pose, boxes, depth, mask and semantics. Scenet never runs a model; what is done with the exports
  is outside it, as a tracing over the SVG would be.

The solver never sees artwork, only a geometric contract, so each of these can draw the same
layout.

## What this buys

- **The same document gives the same picture**, byte for byte, on every machine with the same
  release of Scenet and dependency versions inside the ranges it declares: see
  [Determinism](../reference/api/guarantees.md#determinism). From 1.0 on, a later release still
  accepts the document, and may draw it slightly better. That is what makes a panel a durable
  file rather than a prompt, and golden tests meaningful.
- **Every decision can be explained.** The compiler says what it decided that was not asked for,
  as [notes](../reference/diagnostics.md); the [debug overlay](../howto/debug_a_layout.md) shows
  the geometry it worked against; and Panel Core can be read, edited and drawn again.
- **Mistakes can be checked by a machine**, and fixed by whoever made them: a person in an
  editor, or [a model](../howto/drive_from_a_model.md) reading its own errors.
- **Nothing is generated.** No image model is involved anywhere, and no prose is interpreted: a
  comic script's descriptions are kept, never parsed.

## Free to implement

Scenet is [0BSD](https://github.com/creatoan/scenet/blob/main/LICENSE), which imposes no
conditions at all. To be explicit about the language too: anyone may build their own compiler,
editor, renderer or tool for it, in any project, commercial or otherwise, without permission or
attribution. A notation is only worth having if it is not owned.

The choices behind all this are argued in [Design decisions](design_decisions.md), and what each
was taken from, or deliberately not, in [Prior art](prior_art.md).
