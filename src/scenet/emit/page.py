"""Pages into SVG: every panel at its frame.

Mechanical, like every emitter: the frames were resolved into Page Core and each panel into
its own Panel Core, so this only places one inside the other. Each panel is placed exactly
as the strip places one (:func:`placed_panel <scenet.emit.strip.placed_panel>`): rendered on
its own, clipped to its frame, its ids prefixed by its position so they stay unique in the
page.

For a screen reader, a page is a named group and each panel in it one image, in reading
order; the page's own shapes -- its sheet, an inset's ring -- are hidden. The document's
language is on the root, and what its `meta` says of the work is in a `<metadata>`: neither
is accessible output, so both are there without it, and an overlay has neither.
"""

from collections.abc import Mapping
from xml.sax.saxutils import escape

from scenet.core import BookCore, PageCore, PanelCore
from scenet.emit.debug_svg import TRIM
from scenet.emit.metadata import Said, in_language, rdf, said_of
from scenet.emit.strip import (
    GROUP,
    HIDDEN,
    counted,
    placed_panel,
    reading_direction,
    scenets_own,
)
from scenet.emit.svg import fmt
from scenet.errors import RenderError
from scenet.ir import Direction
from scenet.safe_yaml import echo

__all__ = ["render_page", "render_pages"]

#: Space between pages laid side by side, as a fraction of the widest page.
PAGE_SPACING_FRACTION = 0.05

PAGE_FILL = "#ffffff"
PAGE_EDGE = "#c9c9c9"
BACKGROUND = "#eeeeee"


def render_page(
    book: BookCore,
    index: int,
    *,
    live_text: bool = False,
    debug: bool = False,
    resources: Mapping[str, bytes] | None = None,
    embed_images: bool = False,
    aria: bool = True,
    mono: bool = False,
) -> str:
    r"""Render one page as a standalone SVG document.

    Args:
        book: The document: its pages, and every panel a frame of them names, each compiled
            at that frame's size -- what :attr:`Book.core <scenet.pipeline.Book.core>` is,
            or a `.book.core.json` read back.
        index: Which page, counted from 0: `book.pages[index]`.
        live_text: Emit lettering as `<text>` rather than glyph outlines.
        debug: Place each panel's diagnostic overlay instead of the panel.
        resources: The files the Cores name, by digest -- what
            :attr:`Book.resources <scenet.pipeline.Book.resources>` holds: the fonts the
            panels were lettered in, and the pictures they are drawn over.
        embed_images: Write each supplied picture into the SVG, from its bytes in
            `resources`. Left out, each is linked by the path its document wrote.
        aria: Make the page a named group of panels a screen reader reads in order.
            `False` writes none of it. An overlay never has it.
        mono: Draw every value as its grey and ignore its colour, as for a black-and-white
            edition. Every decision was made on the grey, so this draws exactly what
            `palette: mono` would; see :meth:`PanelCore.as_mono <scenet.core.PanelCore.as_mono>`.

    Returns:
        The page, as SVG.

    Raises:
        RenderError: The book has no page `index`, the page places a panel the book does not
            hold, a Core names a font not in `resources`, or a picture is to be embedded and
            its bytes are not in `resources`, or are another file's.

    Note:
        A page is drawn at its own size, in page units; each panel at its frame. Nothing is
        laid out here: the frames are the Page Core's.

    Example:
        >>> import scenet
        >>> from scenet import render_page
        >>> book = scenet.compile(
        ...     "cast: {a: {reference: alice}}\n"
        ...     "pages: [{tiers: [{panels: [one]}]}]\npanels: {one: {}}"
        ... )
        >>> 'viewBox="0 0 2000 3000"' in render_page(book.core, 0)
        True

    See Also:
        :func:`render_pages <scenet.emit.page.render_pages>`, for every page side by side.
        :func:`render_pdf <scenet.emit.pdf.render_pdf>`, for print.
    """
    if not 0 <= index < len(book.pages):
        raise RenderError(
            f"this book has {counted(len(book.pages), 'page')}, numbered from 0, so there is "
            f"no page {index}"
        )
    page = book.pages[index]
    panels = _panels(book, mono=mono)
    access = aria and not debug
    said = Said() if debug else said_of(book)
    # A debug view of a page whose panels bleed shows the whole sheet, so what is cut shows.
    sheet = debug and any(frame.bleed for frame in page.frames)
    edge = page.bleed if sheet else 0.0
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(page.width + 2 * edge)}" '
        f'height="{fmt(page.height + 2 * edge)}" viewBox="{fmt(-edge)} {fmt(-edge)} '
        f'{fmt(page.width + 2 * edge)} {fmt(page.height + 2 * edge)}"'
        f"{in_language(said.language)}{GROUP if access else ''}>",
        *([_page_title(said, page, index + 1, len(book.pages))] if access else []),
        *_metadata(said),
        f'  <rect x="0" y="0" width="{fmt(page.width)}" height="{fmt(page.height)}" '
        f'fill="{PAGE_FILL}"{HIDDEN if access else ""}/>',
        *_frames(
            page,
            panels,
            1,
            live_text=live_text,
            debug=debug,
            resources=resources,
            embed_images=embed_images,
            aria=aria,
            language=said.language or None,
        ),
        *([_trim(page)] if sheet else []),
        "</svg>",
    ]
    return "\n".join(parts) + "\n"


def render_pages(
    book: BookCore,
    *,
    live_text: bool = False,
    debug: bool = False,
    resources: Mapping[str, bytes] | None = None,
    embed_images: bool = False,
    aria: bool = True,
    mono: bool = False,
) -> str:
    r"""Render every page side by side, as one SVG document.

    What a single view shows -- the playground's, for one. Each page sits in a group
    `page-<n>`, and panel positions count on across pages, so every id in the document
    stays unique.

    Args:
        book: The document: its pages, in order, and every panel a frame of them names --
            what :attr:`Book.core <scenet.pipeline.Book.core>` is, or a `.book.core.json`
            read back.
        live_text: Emit lettering as `<text>` rather than glyph outlines.
        debug: Place each panel's diagnostic overlay instead of the panel.
        resources: The files the Cores name, by digest -- what
            :attr:`Book.resources <scenet.pipeline.Book.resources>` holds: the fonts the
            panels were lettered in, and the pictures they are drawn over.
        embed_images: Write each supplied picture into the SVG, from its bytes in
            `resources`. Left out, each is linked by the path its document wrote.
        aria: Make the document a named group of pages, each a named group of panels a
            screen reader reads in order. `False` writes none of it.
        mono: Draw every value as its grey and ignore its colour, as for a black-and-white
            edition. Every decision was made on the grey, so this draws exactly what
            `palette: mono` would; see :meth:`PanelCore.as_mono <scenet.core.PanelCore.as_mono>`.

    Returns:
        Every page, side by side, as SVG -- left to right, or for pages read right to left,
        from the right, as a manga's spread opens. They are written in reading order.

    Raises:
        RenderError: There are no pages, a page places a panel the book does not hold, a
            Core names a font not in `resources`, a picture is to be embedded and its bytes
            are not in `resources` or are another file's, or the pages are not all read the
            same way.

    Note:
        The spread opens as the pages are read: from the right for pages read right to left.

    Example:
        >>> import scenet
        >>> from scenet import render_pages
        >>> book = scenet.compile(
        ...     "cast: {a: {reference: alice}}\n"
        ...     "panels: {one: {}, two: {}}\n"
        ...     "pages: [{tiers: [{panels: [one]}]}, {tiers: [{panels: [two]}]}]"
        ... )
        >>> render_pages(book.core, resources=book.resources).splitlines()[0]
        '<?xml version="1.0" encoding="UTF-8"?>'

    See Also:
        :func:`render_page <scenet.emit.page.render_page>`, for one page.
    """
    pages = book.pages
    if not pages:
        raise RenderError("there are no pages to render")
    panels = _panels(book, mono=mono)
    rtl = reading_direction([page.direction for page in pages], "pages") is Direction.RTL
    spacing = max(page.width for page in pages) * PAGE_SPACING_FRACTION
    width = sum(page.width for page in pages) + spacing * (len(pages) - 1)
    height = max(page.height for page in pages)
    access = aria and not debug
    said = Said() if debug else said_of(book)
    own = scenets_own(said.language)
    hidden = HIDDEN if access else ""

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(width)}" height="{fmt(height)}" '
        f'viewBox="0 0 {fmt(width)} {fmt(height)}"{in_language(said.language)}'
        f"{GROUP if access else ''}>",
        *([_pages_title(said, len(pages))] if access else []),
        *_metadata(said),
        f'  <rect x="0" y="0" width="{fmt(width)}" height="{fmt(height)}" '
        f'fill="{BACKGROUND}"{hidden}/>',
    ]
    cursor = width - pages[0].width if rtl else 0.0
    position = 1
    for number, page in enumerate(pages, start=1):
        parts.append(
            f'  <g id="page-{number}" transform="translate({fmt(cursor)} 0)"'
            f"{GROUP if access else ''}>"
        )
        if access:
            parts.append(
                f"  <title{own}>Page {number} of {len(pages)}, "
                f"{counted(len(page.frames), 'panel')}.</title>"
            )
        parts.append(
            f'  <rect x="0" y="0" width="{fmt(page.width)}" height="{fmt(page.height)}" '
            f'fill="{PAGE_FILL}" stroke="{PAGE_EDGE}" stroke-width="2"{hidden}/>'
        )
        # A frame that bleeds runs past the sheet: each page is cut at its trim, as print
        # cuts it, rather than spilling onto the next (#281).
        clipped = any(frame.bleed for frame in page.frames)
        if clipped:
            parts.append(
                f'  <clipPath id="page-{number}-sheet"><rect x="0" y="0" '
                f'width="{fmt(page.width)}" height="{fmt(page.height)}"/></clipPath>'
            )
            parts.append(f'  <g clip-path="url(#page-{number}-sheet)">')
        parts.extend(
            _frames(
                page,
                panels,
                position,
                live_text=live_text,
                debug=debug,
                resources=resources,
                embed_images=embed_images,
                aria=aria,
                language=said.language or None,
            )
        )
        if clipped:
            parts.append("  </g>")
        parts.append("  </g>")
        position += len(page.frames)
        if rtl and number < len(pages):
            cursor -= spacing + pages[number].width
        else:
            cursor += page.width + spacing
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _page_title(said: Said, page: PageCore, number: int, count: int) -> str:
    """What names a page: the work's title and which page of it, or what the page holds."""
    if said.title:
        where = f", {number}/{count}" if count > 1 else ""
        return f"  <title>{escape(said.title)}{where}</title>"
    own = scenets_own(said.language)
    return f"  <title{own}>A page of {counted(len(page.frames), 'panel')}.</title>"


def _pages_title(said: Said, count: int) -> str:
    """What names every page side by side: the work's title, or how many there are."""
    if said.title:
        return f"  <title>{escape(said.title)}</title>"
    return f"  <title{scenets_own(said.language)}>{counted(count, 'page')}.</title>"


def _metadata(said: Said) -> list[str]:
    """What the document says of the work, as `<metadata>`, or nothing when it says nothing."""
    if not said.of_the_work:
        return []
    return ["  <metadata>", *(f"  {line}" for line in rdf(said)), "  </metadata>"]


def _panels(book: BookCore, *, mono: bool) -> dict[str, PanelCore]:
    """Each panel of a book by its id, drawn as its grey when `mono` asks for it."""
    cores = book.cores()
    return {name: core.as_mono() for name, core in cores.items()} if mono else cores


def _trim(page: PageCore) -> str:
    """Over a debug page that bleeds, the trim; each panel's overlay draws its lettering box."""
    return (
        f'  <rect id="trim" x="0" y="0" width="{fmt(page.width)}" height="{fmt(page.height)}" '
        f'fill="none" stroke="{TRIM}" stroke-width="3" stroke-dasharray="18 9"/>'
    )


def _frames(
    page: PageCore,
    panels: Mapping[str, PanelCore],
    first_position: int,
    *,
    live_text: bool,
    debug: bool,
    resources: Mapping[str, bytes] | None,
    embed_images: bool,
    aria: bool,
    language: str | None,
) -> list[str]:
    """Every panel of one page, at its frame, in reading order from `first_position`.

    Document order is reading order -- it is the order a screen reader follows -- so an
    inset read before its parent is written before it. It stays on top all the same: its
    parent is cut around the inset's clearance, which is in the parent's own units as its
    `exclusions`, so the parent's art stops a gutter short of the inset all round whatever
    is painted first. The clearance is still painted white, just before its inset.
    """
    hidden = HIDDEN if aria and not debug else ""
    lines: list[str] = []
    for position, frame in enumerate(page.frames, start=first_position):
        core = panels.get(frame.panel)
        if core is None:
            raise RenderError(
                f"the page places panel '{echo(frame.panel)}', which this book does not hold"
            )
        if frame.clearance is not None:
            ring = frame.clearance
            lines.append(
                f'  <rect x="{fmt(ring.x)}" y="{fmt(ring.y)}" width="{fmt(ring.width)}" '
                f'height="{fmt(ring.height)}" fill="{PAGE_FILL}"{hidden}/>'
            )
        lines.extend(
            placed_panel(
                frame.panel,
                core,
                position,
                frame.x,
                frame.y,
                live_text=live_text,
                debug=debug,
                resources=resources,
                embed_images=embed_images,
                holes=core.exclusions,
                aria=aria,
                language=language,
            )
        )
    return lines
