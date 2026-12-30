"""Panel Core into SVG.

Purely mechanical: every position here was decided by the solver. The emitter makes
no layout decisions, which is what keeps rendering swappable and golden tests
meaningful.

Numbers are formatted through one helper at fixed precision so that output is
byte-identical across platforms, whose float repr differs in the last digit.
"""

import base64
import hashlib
from collections.abc import Mapping, Sequence
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

from scenet.core import (
    CoreActor,
    CoreAtmosphere,
    CoreBalloon,
    CoreCaption,
    CoreImage,
    CoreLine,
    CoreMannequin,
    CoreMass,
    CoreRun,
    CoreSfx,
    FaceDisc,
    FaceMark,
    PanelCore,
    PartCapsule,
    PartDisc,
    PartPolygon,
    art_in_paint_order,
    paint_layers,
)
from scenet.emit import geometry
from scenet.emit.faces import Faces, PlacedRun, place_line, sfx_scale
from scenet.emit.geometry import (
    BALLOON_STROKE_WIDTH,
    CAPTION_STROKE_WIDTH,
    FIGURE_STROKE_WIDTH,
    FILL_BALLOON,
    FILL_FIGURE,
    FILL_PANEL,
    STROKE,
)
from scenet.emit.metadata import in_language
from scenet.errors import RenderError
from scenet.ir import BalloonKind, Face
from scenet.lettering import typeface_of
from scenet.safe_yaml import echo_quoted
from scenet.solve.text import FontMetrics

#: The namespace `xlink:href` is in. SVG 2 deprecates it for plain `href`, and every
#: renderer still reads it; Inkscape does not yet load a resource named by plain `href`
#: (inkscape/inbox#4411), and editing the output there is a likely next step.
XLINK = "http://www.w3.org/1999/xlink"


#: Decimal places for a glyph's scale. The scale is size/unitsPerEm, and a font's units are
#: a thousand or more to the em, so two places -- right for a coordinate -- wrote 0.035 as
#: 0.04 and drew every letter 14% larger than it was measured. Six keep the drawn size
#: within a millionth of an em of the measured one.
GLYPH_SCALE_PLACES = 6

#: How a run in another face than its line's is marked in live text. A `<tspan>` only
#: where the face changes, so a line without emphasis is exactly the `<text>` it was.
FACE_ATTRIBUTES: dict[Face, str] = {
    Face.REGULAR: ' font-style="normal"',
    Face.ITALIC: ' font-style="italic"',
    Face.BOLD_ITALIC: ' font-weight="bold" font-style="italic"',
}


def fmt(value: float, places: int = 2) -> str:
    """Format a number for SVG output.

    Trailing zeros are stripped so `100.00` prints as `100`, which keeps files small
    and diffs readable without making them any less exact.

    Two places is a hundredth of a panel unit, which is exact for a coordinate. It is
    not for a factor: a glyph's scale multiplies a thousand font units, so it takes
    `places=6`.
    """
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def _points(pairs: list[tuple[float, float]]) -> str:
    return " ".join(f"{fmt(x)},{fmt(y)}" for x, y in pairs)


def render(
    core: PanelCore,
    *,
    resources: Mapping[str, bytes] | None = None,
    embed_images: bool = False,
    live_text: bool = False,
    id_prefix: str = "",
    aria: bool = True,
    mono: bool = False,
) -> str:
    r"""Render a compiled panel as a standalone SVG document.

    Args:
        core: The compiled panel.
        resources: The files the Core names by digest, each file's bytes -- what
            :attr:`CompileResult.resources <scenet.pipeline.CompileResult.resources>` holds.
            Each face :attr:`PanelCore.fonts <scenet.core.PanelCore.fonts>` names must be
            here, or be one this Scenet ships; so must a supplied picture, to embed it. The
            order of the mapping changes nothing.
        embed_images: Write each supplied picture into the SVG as a `data:` URI, from its
            bytes in `resources`. Left out, it is linked by the path the document wrote,
            which a viewer reads from beside the SVG.
        live_text: Emit lettering as `<text>` rather than glyph outlines.
        id_prefix: Put in front of every `id` the panel writes, and every reference to
            one. Nothing a single panel needs; it is what lets a strip hold several
            panels in one document, where ids must be unique. Empty by default, so a
            panel on its own is byte-identical to what it always was.
        aria: Make the panel one image a screen reader can read, named with what it shows
            and then everything said in it, in reading order -- see
            :func:`accessible_name`. `False` writes none of it, for anyone who
            post-processes the SVG: exactly what was written before it existed.
        mono: Draw every value as its grey and ignore its colour, as for a black-and-white
            edition. Every decision was made on the grey, so this draws exactly what
            `palette: mono` would; see :meth:`PanelCore.as_mono <scenet.core.PanelCore.as_mono>`.

    Returns:
        One SVG document, as text. The same Core and arguments give the same text.

    Raises:
        RenderError: The Core was lettered in a font not handed back in `resources`, the
            bytes under a face's digest are another file, or a supplied picture is to be
            embedded and its bytes are not in `resources`, or are another file's.

    Note:
        The renderer makes no layout decision: everything it draws is in the Core. Glyph
        outlines need no font where the SVG is shown; `live_text` letters in `<text>`, which
        is smaller and selectable, and is only right where the font is installed.

    Example:
        >>> import scenet
        >>> from scenet import render
        >>> result = scenet.compile_panel(
        ...     "cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: Hello.}}]"
        ... )
        >>> svg = render(result.core, resources=result.resources)
        >>> svg.splitlines()[0]
        '<?xml version="1.0" encoding="UTF-8"?>'
        >>> svg == render(result.core, resources=result.resources)
        True

    See Also:
        :func:`render_debug <scenet.emit.debug_svg.render_debug>`, for why it looks like that.
        :func:`render_strip <scenet.emit.strip.render_strip>`, for several panels in one SVG.
        :func:`render_pdf <scenet.emit.pdf.render_pdf>`, for print.
    """
    if mono:
        core = core.as_mono()
    family = typeface_of(core, resources)
    named, names = accessible_name(core) if aria else ("", [])
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(core.width)}" '
        f'height="{fmt(core.height)}" viewBox="0 0 {fmt(core.width)} {fmt(core.height)}"'
        f"{in_language(core.language)}{named}>",
        *names,
        *panel_body(
            core,
            family,
            live_text=live_text,
            id_prefix=id_prefix,
            embed=(resources or {}) if embed_images else None,
        ),
        "</svg>",
    ]
    return "\n".join(lines) + "\n"


def accessible_name(core: PanelCore) -> tuple[str, list[str]]:
    """What makes a panel one image a screen reader can read: its attributes and children.

    The panel is `role="img"`, named by one `<title>`, its first child: the description,
    then every balloon, caption and sound effect's label, in `order`. The words go in the
    *name*, which is announced, rather than a description, which often is not (NVDA,
    JAWS) -- and in nothing else. Named through `aria-labelledby` by a `<title>` and a
    `<desc>`, the panel was read by NVDA 2026.2 with Edge 155 a second time, the `<desc>` as
    its description, whenever a reader moved to it by graphic. One title is read once.

    It needs no id either, so a page holding several inlined SVGs -- the VS Code preview, a
    web comic -- where `getElementById` finds the first match, cannot name one panel with
    another's words. An image's children are presentational, so nothing inside it is
    named, and the order is this one sequence whatever order things are painted in. With
    no words at all, nothing is written: an image with no name is worse than none. Every
    word was resolved in the pipeline; this only copies.

    Args:
        core: The compiled panel.

    Returns:
        The attributes for the panel's root or group, with a leading space, and the lines
        to write as its first children.
    """
    lettered = sorted([*core.balloons, *core.captions, *core.sfx], key=lambda item: item.order)
    said = [core.description] if core.description is not None else []
    said += [item.label for item in lettered if item.label]
    if not said:
        return "", []
    return ' role="img"', [f"  <title>{escape(' '.join(said))}</title>"]


def panel_body(
    core: PanelCore,
    family: Faces,
    *,
    live_text: bool = False,
    id_prefix: str = "",
    embed: Mapping[str, bytes] | None = None,
) -> list[str]:
    """A panel's contents, without the document around them: what a strip or page places.

    Args:
        core: The compiled panel.
        family: The faces its lettering was measured in, from `typeface_of`.
        live_text: Emit lettering as `<text>` rather than glyph outlines.
        id_prefix: Put in front of every `id` the panel writes, and every reference to one.
        embed: The files the Core names, by digest, to write each supplied picture into
            the SVG from as a `data:` URI, where it must be; `None`, to link each by the path
            the document wrote, which a viewer reads from beside the SVG.

    Returns:
        The lines between the root's opening tag and its closing one, none of them empty.
    """
    backdrop = core.backdrop
    air = backdrop.atmosphere if backdrop is not None else None

    parts: list[str] = []
    if air is not None:
        parts.append(_atmosphere_filter(air, id_prefix))
    # A panel that is not a rectangle -- one in a slanted tier -- is drawn whole and
    # cropped to its outline, the way the margin crops a rectangle. A rectangle gets no
    # wrapper at all, so it stays byte-identical to what it always was.
    outline = _points(list(core.outline)) if core.outline is not None else None
    if outline is not None:
        parts.append(
            f'  <clipPath id="{id_prefix}outline"><polygon points="{outline}"/></clipPath>'
        )
        parts.append(f'  <g clip-path="url(#{id_prefix}outline)">')
    parts.append(
        f'  <rect x="0" y="0" width="{fmt(core.width)}" height="{fmt(core.height)}" '
        f'fill="{FILL_PANEL}"/>'
    )
    # A supplied picture is the farthest thing there is: on the paper, under every mass,
    # figure and veil.
    if backdrop is not None and backdrop.image is not None:
        parts.append(_render_image(backdrop.image, id_prefix, embed))

    behind_veil, foreground = paint_layers(core)
    parts.extend(
        _render_mass(item, id_prefix)
        if isinstance(item, CoreMass)
        else _render_actor(item, id_prefix)
        for item in behind_veil
    )
    if air is not None:
        parts.append(_render_veil(core, air, id_prefix))

    parts.append(f'  <g stroke="{STROKE}" stroke-linecap="round" stroke-linejoin="round">')
    for item in foreground:
        if isinstance(item, CoreMass):
            parts.append(_render_mass(item, id_prefix))
        elif isinstance(item, CoreActor):
            parts.append(_render_actor(item, id_prefix))
        elif isinstance(item, CoreAtmosphere):
            parts.append(_render_falling(item, id_prefix))
        elif isinstance(item, CoreSfx):
            parts.append(_render_sfx(item, family.face(Face.DISPLAY), id_prefix))
        elif isinstance(item, CoreCaption):
            parts.append(_render_caption(item, family, live_text=live_text, id_prefix=id_prefix))
        else:
            parts.append(_render_balloon(item, family, live_text=live_text, id_prefix=id_prefix))
    parts.append("  </g>")

    if outline is not None:
        parts.append("  </g>")
    parts.extend(_border(core, outline))
    return [part for part in parts if part]


def _border(core: PanelCore, outline: str | None) -> list[str]:
    """A panel's border: its frame, or the sides that keep one when it bleeds."""
    runs = geometry.border(core)
    if runs is not None:
        return [
            f'  <polyline points="{_points(list(run))}" fill="none" stroke="{STROKE}" '
            'stroke-width="6"/>'
            for run in runs
        ]
    if outline is not None:
        return [f'  <polygon points="{outline}" fill="none" stroke="{STROKE}" stroke-width="6"/>']
    return [
        f'  <rect x="0" y="0" width="{fmt(core.width)}" height="{fmt(core.height)}" '
        f'fill="none" stroke="{STROKE}" stroke-width="6"/>'
    ]


def in_painters_order(core: PanelCore) -> list[CoreActor | CoreMass]:
    """The actors and masses of a panel from far to near, in Core's paint order.

    The rule, and why masses keep their list order, is
    `scenet.core.art_in_paint_order`'s.
    """
    return art_in_paint_order(core)


def _render_image(image: CoreImage, id_prefix: str, embed: Mapping[str, bytes] | None) -> str:
    """A supplied picture, drawn in the box Panel Core placed it in.

    The box already has the picture's proportions, so `preserveAspectRatio` changes
    nothing for a renderer that reads them as the compiler did; it is there for one that
    does not, which then still covers or contains rather than stretching. Clipping is the
    panel's: the root viewport crops a picture that overhangs a lone panel, and the frame's
    clip one placed in a strip or a page.

    The XLink namespace is declared on the element, so a panel's body carries it into
    whatever document places it.
    """
    box = image.box
    return (
        f'  <image id={attr(id_prefix + "image")} xmlns:xlink="{XLINK}" '
        f'x="{fmt(box.x)}" y="{fmt(box.y)}" width="{fmt(box.width)}" height="{fmt(box.height)}" '
        f'preserveAspectRatio="{image.preserve_aspect_ratio}" '
        f"xlink:href={attr(image_href(image, embed))}/>"
    )


def image_href(image: CoreImage, embed: Mapping[str, bytes] | None = None) -> str:
    """Where an `<image>` finds its picture: the path as written, or the bytes themselves.

    A path is percent-encoded and nothing more, `/` kept: a name with a space, `#` or `:`
    in it then stays a path rather than becoming a fragment, a query or a scheme. Format
    conversion, not a decision -- which file it names was the document's.

    Args:
        image: The picture, as Panel Core records it.
        embed: The files the Core names, by digest, to write the picture as a `data:` URI
            from; or None, to link.

    Returns:
        The value of `xlink:href`.

    Raises:
        RenderError: There is something to embed from, and not these bytes: none under the
            picture's digest, or another file's.

    Example:
        >>> from hashlib import sha256
        >>> from scenet.core import Box, CoreImage
        >>> from scenet.emit.svg import image_href
        >>> image = CoreImage(
        ...     href="art/p 1.png",
        ...     media_type="image/png",
        ...     sha256=sha256(b"PNG").hexdigest(),
        ...     pixels=(1, 1),
        ...     fit="cover",
        ...     preserve_aspect_ratio="xMidYMid slice",
        ...     box=Box(x=0, y=0, width=1, height=1),
        ... )
        >>> image_href(image)
        'art/p%201.png'
        >>> image_href(image, {image.sha256: b"PNG"})
        'data:image/png;base64,UE5H'
    """
    if embed is None:
        return quote(image.href, safe="/")
    data = embed.get(image.sha256)
    if data is None:
        raise RenderError(
            f"the panel is drawn over {echo_quoted(image.href)} (sha256 {image.sha256[:12]}...), "
            "and those bytes are not in `resources=` to embed; pass the "
            "resources its compile returned"
        )
    check_picture(image, data)
    return f"data:{image.media_type};base64,{base64.b64encode(data).decode('ascii')}"


def check_picture(image: CoreImage, data: bytes) -> None:
    """Refuse bytes that are not the picture the Core names, as a face's are.

    Asked on every call, of whatever was handed over: a picture is known by its digest, and
    drawing other bytes under it would letter a picture the panel was not compiled for.

    Args:
        image: The picture, as Panel Core records it.
        data: The bytes given under its digest.

    Raises:
        RenderError: Their digest is another.
    """
    if hashlib.sha256(data).hexdigest() != image.sha256:
        raise RenderError(
            f"the panel is drawn over {echo_quoted(image.href)} (sha256 {image.sha256[:12]}...), "
            "and the bytes given under that digest in `resources=` are another file; pass the "
            "resources its compile returned"
        )


def _render_mass(mass: CoreMass, id_prefix: str) -> str:
    """One tonal mass: a flat fill, and nothing else.

    No outline, deliberately. A stroked mass reads as a drawn object, and the argument
    for masses in the first place is that a backdrop is read from the arrangement of
    values rather than from drawn detail.

    Filled with its colour when the palette gave it one, and with its tone otherwise.
    Nothing is chosen here: both were resolved, and the colour is the tone's twin.
    """
    return (
        f"    <polygon id={attr(id_prefix + 'mass-' + mass.id)} "
        f'points="{_points(list(mass.polygon))}" fill={attr(mass.colour or mass.tone)} '
        'stroke="none"/>'
    )


def _filter_id(atmosphere: CoreAtmosphere, id_prefix: str) -> str:
    """An id for the turbulence filter.

    The seed alone does not make it unique in a strip: two panels with the same setting
    share a seed, and so used to define one filter twice. The prefix does.
    """
    veil = atmosphere.veil
    return f"{id_prefix}scenet-veil-{0 if veil is None else veil.seed}"


def _atmosphere_filter(atmosphere: CoreAtmosphere, id_prefix: str) -> str:
    """The `feTurbulence` filter, written out from parameters the solver resolved.

    Perlin noise is built into SVG and the specification includes reference code, so a
    fixed seed is reproducible **by definition**: the emitted text is byte-identical.
    Browsers agree only approximately on what to paint from it, and that is fine -- the
    determinism contract is on the SVG text and has never been on pixels. See
    `docs/reference/language/index.md`.

    The colour matrix flattens the noise to one tone and takes the alpha from it, so the
    veil is a cloud of the atmosphere colour rather than coloured static.
    """
    veil = atmosphere.veil
    if veil is None:
        return ""
    red, green, blue = _channels(veil.colour or veil.tone)
    matrix = (
        f"0 0 0 0 {fmt(red)} 0 0 0 0 {fmt(green)} 0 0 0 0 {fmt(blue)} "
        f"{fmt(veil.opacity)} {fmt(veil.opacity / 2)} 0 0 0"
    )
    return (
        f"  <filter id={attr(_filter_id(atmosphere, id_prefix))} "
        'x="0%" y="0%" width="100%" height="100%" color-interpolation-filters="sRGB">\n'
        f'    <feTurbulence type="fractalNoise" baseFrequency="{veil.frequency}" '
        f'numOctaves="{veil.octaves}" seed="{veil.seed}" result="noise"/>\n'
        f'    <feColorMatrix in="noise" type="matrix" values="{matrix}"/>\n'
        "  </filter>"
    )


def _channels(tone: str) -> tuple[float, float, float]:
    """A `#rrggbb` tone as the three `0 .. 1` values a colour matrix wants.

    Format conversion rather than a decision: the tone itself was chosen by the solver.
    """
    red, green, blue = (int(tone[index : index + 2], 16) / 255.0 for index in (1, 3, 5))
    return red, green, blue


def _render_veil(core: PanelCore, atmosphere: CoreAtmosphere, id_prefix: str) -> str:
    """The rectangle the turbulence filter is painted through."""
    veil = atmosphere.veil
    if veil is None:
        return ""
    return (
        f'  <rect x="0" y="0" width="{fmt(core.width)}" height="{fmt(core.height)}" '
        f"fill={attr(veil.colour or veil.tone)} "
        f'filter="url(#{_filter_id(atmosphere, id_prefix)})"/>'
    )


def _render_falling(atmosphere: CoreAtmosphere, id_prefix: str) -> str:
    """Rain or snow, every mark of which was resolved during compilation."""
    if not atmosphere.streaks and not atmosphere.flecks:
        return ""
    fall = atmosphere.fall_colour or atmosphere.fall_tone
    opacity = fmt(atmosphere.fall_opacity)
    marks = [
        f"  <g id={attr(id_prefix + 'weather')} "
        f"fill={attr(fall)} stroke={attr(fall)} "
        f"fill-opacity={attr(opacity)} stroke-opacity={attr(opacity)}>"
    ]
    for streak in atmosphere.streaks:
        (x1, y1), (x2, y2) = streak.start, streak.end
        marks.append(
            f'    <line x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" '
            f'stroke-width="{fmt(atmosphere.streak_width)}" stroke-linecap="round"/>'
        )
    for fleck in atmosphere.flecks:
        marks.append(
            f'    <circle cx="{fmt(fleck.cx)}" cy="{fmt(fleck.cy)}" r="{fmt(fleck.r)}" '
            'stroke="none"/>'
        )
    marks.append("  </g>")
    return "\n".join(marks)


def attr(value: str) -> str:
    r"""Quote a string for use as an XML attribute value, delimiters included.

    Returns the value *with* its surrounding quotes, because choosing the quote
    character is part of escaping correctly -- `quoteattr` picks whichever one avoids
    the most escaping.

    This exists because `xml.sax.saxutils.escape` does **not** escape quotation marks.
    That is fine for element content and wrong for an attribute: identifiers here come
    from user documents -- a cast key, a panel name -- and one containing a double quote
    would close the attribute early and let the rest of it be read as markup. The output
    is injected with `innerHTML` by the browser playground, so that is a scripting
    vector, not merely malformed XML.

    Args:
        value: Any string, trusted or not.

    Returns:
        The value, escaped and wrapped in quotes.

    Example:
        >>> from scenet.emit.svg import attr
        >>> attr("alice")
        '"alice"'
        >>> attr('a" onload=x')
        '\'a" onload=x\''
    """
    return quoteattr(value)


def _render_actor(actor: CoreActor, id_prefix: str) -> str:
    """The figure an actor's drawing says, or nothing for an actor that has none.

    An actor with no drawing has a contract -- where it is, its face, its hull -- and
    lettering was placed around it, but this emitter has nothing to draw for it.
    """
    drawing = actor.drawing
    if drawing is None:
        return ""
    lines = [
        f'    <g id={attr(id_prefix + "actor-" + actor.id)} fill="{FILL_FIGURE}" '
        f'stroke-width="{fmt(FIGURE_STROKE_WIDTH)}">'
    ]

    # A mannequin is its limbs, then its masses, in one grey and one line. Parts are drawn in
    # the order they are listed, each in its own.
    if isinstance(drawing, CoreMannequin):
        for capsule in drawing.capsules:
            lines.extend(
                _limb(capsule.start, capsule.end, capsule.width, FILL_FIGURE, FIGURE_STROKE_WIDTH)
            )
        lines.extend(
            _round(blob.centre, blob.radius, FILL_FIGURE, FIGURE_STROKE_WIDTH)
            for blob in drawing.blobs
        )
    else:
        for part in drawing.items:
            lines.extend(_render_part(part))

    # The face goes on last, over the head it sits inside. Every coordinate here
    # was decided during compilation, curves included -- there is nothing to draw but
    # the polylines and discs as given.
    lines.extend(_render_mark(f"{id_prefix}face-{actor.id}", mark) for mark in drawing.face_marks)

    # Emanata last of all, inside the actor's group so that whoever stands in front of
    # this character stands in front of their sweat too.
    lines.extend(_render_mark(f"{id_prefix}emanata-{actor.id}", mark) for mark in drawing.emanata)

    lines.append("    </g>")
    return "\n".join(lines)


def _limb(
    start: tuple[float, float], end: tuple[float, float], width: float, fill: str, line: float
) -> list[str]:
    """A limb: its ink stroke, then its fill's inside it, or its fill's alone with no line.

    Thick round-capped strokes rather than an outlined capsule: one path element each instead
    of a constructed outline, and the joins between segments merge cleanly.
    """
    (x1, y1), (x2, y2) = start, end
    path = f'      <path d="M{fmt(x1)} {fmt(y1)} L{fmt(x2)} {fmt(y2)}" fill="none" '
    if not line:
        return [f'{path}stroke={attr(fill)} stroke-width="{fmt(width)}"/>']
    return [
        f'{path}stroke="{STROKE}" stroke-width="{fmt(width)}"/>',
        f'{path}stroke={attr(fill)} stroke-width="{fmt(geometry.inner_width(width, line))}"/>',
    ]


def _edge(line: float) -> str:
    """The attributes of a filled shape's outline: ink of this width, or none at all."""
    return f'stroke="{STROKE}" stroke-width="{fmt(line)}"' if line else 'stroke="none"'


def _round(centre: tuple[float, float], radius: float, fill: str, line: float) -> str:
    """A rounded mass: a filled circle, outlined."""
    cx, cy = centre
    return (
        f'      <circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(radius)}" '
        f"fill={attr(fill)} {_edge(line)}/>"
    )


def _render_part(part: PartCapsule | PartDisc | PartPolygon) -> list[str]:
    """One part of a figure, in its colour when the palette gave it one, else in its fill."""
    fill = part.colour or part.fill
    if isinstance(part, PartCapsule):
        return _limb(part.start, part.end, part.width, fill, part.line)
    if isinstance(part, PartDisc):
        return [_round(part.centre, part.radius, fill, part.line)]
    return [
        f'      <polygon points="{_points(list(part.points))}" '
        f"fill={attr(fill)} {_edge(part.line)}/>"
    ]


def _render_mark(prefix: str, mark: FaceMark) -> str:
    """One mark of a drawn face, or of the emanata around it.

    Ids carry the actor, because two characters in one panel have the same features
    and duplicate ids in one SVG document are malformed. They carry what the mark
    belongs to as well, so a face's marks and its emanata can never collide either.
    """
    element_id = f"{prefix}-{mark.id}"
    if isinstance(mark, FaceDisc):
        cx, cy = mark.centre
        fill = STROKE if mark.filled else FILL_BALLOON
        stroke = "none" if mark.filled else STROKE
        return (
            f'      <circle id={attr(element_id)} cx="{fmt(cx)}" cy="{fmt(cy)}" '
            f'r="{fmt(mark.radius)}" fill={attr(fill)} stroke={attr(stroke)} '
            f'stroke-width="{fmt(mark.width)}"/>'
        )
    element = "polygon" if mark.closed else "polyline"
    return (
        f"      <{element} id={attr(element_id)} "
        f'points="{_points(list(mark.points))}" fill="none" stroke="{STROKE}" '
        f'stroke-width="{fmt(mark.width)}"/>'
    )


def _render_sfx(effect: CoreSfx, metrics: FontMetrics, id_prefix: str) -> str:
    """A sound effect: each letter's outline, where the solver put it and turned it.

    One path per letter, its outline stroked behind its fill with `paint-order`, so a
    solid effect is ink with a paper halo and a hollow one is the outline alone. The
    stroke is in the glyph's own font units, since the path is scaled down to the type
    size. Nothing is decided here: the origin, the angle and both colours are the Core's.
    """
    scale = sfx_scale(effect, metrics)
    stroke = fmt(effect.stroke_width / scale)
    outlines: dict[str, str] = {}
    lines = [f"    <g id={attr(id_prefix + 'sfx-' + effect.id)}>"]
    for glyph in effect.glyphs:
        if glyph.char not in outlines:
            outlines[glyph.char] = metrics.outline(glyph.char)
        path = outlines[glyph.char]
        if not path:
            continue
        x, y = glyph.origin
        turn = f" rotate({fmt(glyph.angle)})" if glyph.angle else ""
        lines.append(
            f'      <path d="{path}" fill={attr(effect.fill)} stroke={attr(effect.stroke)} '
            f'stroke-width="{stroke}" stroke-linejoin="round" paint-order="stroke" '
            f'transform="translate({fmt(x)} {fmt(y)}){turn} '
            f'scale({fmt(scale, GLYPH_SCALE_PLACES)} {fmt(-scale, GLYPH_SCALE_PLACES)})"/>'
        )
    lines.append("    </g>")
    return "\n".join(lines)


def _runs_of(
    lines: tuple[str, ...], runs: tuple[tuple[CoreRun, ...], ...], index: int, base: Face
) -> tuple[CoreRun, ...]:
    """One line's runs: as recorded when it has emphasis, the whole line in `base` if not."""
    return runs[index] if runs else (CoreRun(text=lines[index], face=base),)


def _render_balloon(balloon: CoreBalloon, family: Faces, *, live_text: bool, id_prefix: str) -> str:
    lines = [f"    <g id={attr(id_prefix + 'balloon-' + balloon.id)}>"]

    lines.append(_tail_shape(balloon))
    lines.append(_balloon_outline(balloon))

    for index, line in enumerate(balloon.setting):
        runs = _runs_of(balloon.lines, balloon.runs, index, Face.REGULAR)
        baseline = line.origin[1]
        lines.append(
            _live_text(runs, line, balloon.font_size, family, base=Face.REGULAR)
            if live_text
            else _outlined_text(place_line(line, runs, balloon.font_size, family), baseline)
        )

    lines.append("    </g>")
    return "\n".join(lines)


def _render_caption(caption: CoreCaption, family: Faces, *, live_text: bool, id_prefix: str) -> str:
    """A caption box: a plain rectangle with its text set flush left.

    Square corners, because a caption is a box and not a balloon -- rounding it would
    read as a speech balloon that had lost its tail.

    Left alignment is a **convention**, not a rule the way reading order is. Multiple
    lettering references describe it as the norm while calling it a house preference,
    so it is implemented as the default and recorded as a choice. It is also the one
    place captions deliberately differ from balloons, which centre their text.
    """
    box = caption.box
    lines = [f"    <g id={attr(id_prefix + 'caption-' + caption.id)}>"]
    lines.append(
        f'      <rect x="{fmt(box.x)}" y="{fmt(box.y)}" width="{fmt(box.width)}" '
        f'height="{fmt(box.height)}" fill={attr(caption.colour or caption.fill)} stroke="{STROKE}" '
        f'stroke-width="{fmt(CAPTION_STROKE_WIDTH)}"/>'
    )

    base = Face.ITALIC if caption.italic else Face.REGULAR
    for index, line in enumerate(caption.setting):
        runs = _runs_of(caption.lines, caption.runs, index, base)
        baseline = line.origin[1]
        lines.append(
            _live_text(runs, line, caption.font_size, family, base=base, ink=caption.ink)
            if live_text
            else _outlined_text(
                place_line(line, runs, caption.font_size, family), baseline, ink=caption.ink
            )
        )

    lines.append("    </g>")
    return "\n".join(lines)


def _balloon_outline(balloon: CoreBalloon) -> str:
    box = balloon.box
    dash = ' stroke-dasharray="12 9"' if balloon.kind is BalloonKind.WHISPER else ""

    if balloon.kind is BalloonKind.SHOUT:
        return (
            f'      <polygon points="{_points(geometry.burst(box))}" fill="{FILL_BALLOON}" '
            f'stroke="{STROKE}" stroke-width="{fmt(BALLOON_STROKE_WIDTH)}"/>'
        )
    if balloon.kind is BalloonKind.THOUGHT:
        cx, cy, rx, ry = geometry.ellipse(box)
        return (
            f'      <ellipse cx="{fmt(cx)}" '
            f'cy="{fmt(cy)}" rx="{fmt(rx)}" '
            f'ry="{fmt(ry)}" fill="{FILL_BALLOON}" stroke="{STROKE}" '
            f'stroke-width="{fmt(BALLOON_STROKE_WIDTH)}"/>'
        )

    radius = geometry.corner_radius(balloon)
    return (
        f'      <rect x="{fmt(box.x)}" y="{fmt(box.y)}" width="{fmt(box.width)}" '
        f'height="{fmt(box.height)}" rx="{fmt(radius)}" ry="{fmt(radius)}" '
        f'fill="{FILL_BALLOON}" stroke="{STROKE}" '
        f'stroke-width="{fmt(BALLOON_STROKE_WIDTH)}"{dash}/>'
    )


def _tail_shape(balloon: CoreBalloon) -> str:
    """The pointer from balloon to mouth: a tapered triangle, or a thought's bubbles."""
    if balloon.kind is BalloonKind.THOUGHT:
        return "\n".join(
            f'      <circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(radius)}" '
            f'fill="{FILL_BALLOON}" stroke="{STROKE}" '
            f'stroke-width="{fmt(BALLOON_STROKE_WIDTH)}"/>'
            for x, y, radius in geometry.thought_bubbles(balloon)
        )

    shape = geometry.pointer(balloon)
    (lx, ly), (ex, ey), (rx, ry) = shape.left, shape.tip, shape.right
    if shape.control is not None:
        cx, cy = shape.control
        path = (
            f"M{fmt(lx)} {fmt(ly)} "
            f"Q{fmt(cx)} {fmt(cy)} {fmt(ex)} {fmt(ey)} "
            f"Q{fmt(cx)} {fmt(cy)} {fmt(rx)} {fmt(ry)} Z"
        )
    else:
        path = f"M{fmt(lx)} {fmt(ly)} L{fmt(ex)} {fmt(ey)} L{fmt(rx)} {fmt(ry)} Z"
    return (
        f'      <path d="{path}" fill="{FILL_BALLOON}" stroke="{STROKE}" '
        f'stroke-width="{fmt(BALLOON_STROKE_WIDTH)}"/>'
    )


def _outlined_text(placed: Sequence[PlacedRun], baseline: float, *, ink: str = STROKE) -> str:
    """One line of lettering as glyph outlines, each run drawn from its own face.

    Glyph coordinates are y-up in font units, so each is scaled by size/unitsPerEm and
    flipped. The result depends on no font being installed anywhere. Where each letter goes
    is Panel Core's; this looks its outline up and puts it there.

    `ink` defaults to the stroke colour, which is what every balloon uses. A caption
    passes the value its tone resolved to, so a dark box gets reversed type -- and the
    choice was still the solver's, not this function's.
    """
    glyphs: list[str] = []
    for run in placed:
        scale = run.scale
        for character, origin in zip(run.letters, run.origins, strict=True):
            path = run.metrics.outline(character)
            if path:
                glyphs.append(
                    f'      <path d="{path}" fill={attr(ink)} stroke="none" '
                    f'transform="translate({fmt(origin)} {fmt(baseline)}) '
                    f"scale({fmt(scale, GLYPH_SCALE_PLACES)} "
                    f'{fmt(-scale, GLYPH_SCALE_PLACES)})"/>'
                )
    return "\n".join(glyphs)


def _live_text(
    runs: Sequence[CoreRun],
    line: CoreLine,
    font_size: float,
    family: Faces,
    *,
    base: Face,
    ink: str = STROKE,
) -> str:
    """One line of lettering as a real `<text>` element.

    Selectable and editable, at the cost of depending on the reader having a
    metrically compatible font. Offered as an option, never the default. A run in
    another face than the line's -- emphasis -- is a `<tspan>` saying which.

    Every character is placed where Panel Core says, by an `x` for each one on the
    `<text>`, which its `<tspan>`s inherit in order: a viewer draws each glyph from the font
    it has, and moves none of them by that font's advances or kerning.

    The family named is the one measured, from the font's own `name` table: the shipped
    Comic Neue, or the author's. Quoted as any attribute is, since a font is as
    untrusted as the document that named it.
    """
    style = ' font-style="italic"' if base is Face.ITALIC else ""
    named = family.face(base).family
    content = "".join(
        escape(run.text)
        if run.face is base
        else f"<tspan{_run_attributes(run.face, named, family)}>{escape(run.text)}</tspan>"
        for run in runs
    )
    x, baseline = line.origin
    xs = " ".join(fmt(x + offset) for offsets in line.offsets for offset in offsets)
    return (
        f'      <text x="{xs}" y="{fmt(baseline)}" font-size="{fmt(font_size)}" '
        f"font-family={attr(named + ', sans-serif')}{style} fill={attr(ink)} "
        f'stroke="none">{content}</text>'
    )


def _run_attributes(face: Face, named: str, family: Faces) -> str:
    """What a `<tspan>` says about its face: style and weight, and a family when it differs."""
    attributes = FACE_ATTRIBUTES[face]
    own = family.face(face).family
    if own != named:
        attributes += f" font-family={attr(own + ', sans-serif')}"
    return attributes
