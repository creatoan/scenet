"""What every compiled panel must satisfy, whatever the input.

A solver has an enormous space of outputs and no obvious "correct" coordinate to assert
against, so what can be checked is that certain things are *never* true. These are those
things, in one place: the hand-written panels in `test_pipeline.py` and the generated
ones in `properties/` call the same functions, so the two can never disagree about what
a correct panel is.

Each check raises `AssertionError` naming the box at fault.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple, override
from xml.etree import ElementTree

import shapely
import yaml
from fontTools.pens.basePen import BasePen
from fontTools.svgLib.path import parse_path
from shapely.geometry import MultiPoint, Polygon
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import box as rectangle
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from scenet.core import CoreBalloon, CoreCaption, CoreFrame, CoreRun, PageCore, PanelCore
from scenet.core_geometry import bbox_of, circle_of
from scenet.emit import geometry
from scenet.emit.faces import place_line
from scenet.geom import BBox
from scenet.ir import BalloonKind, Direction, Face, Fit, Side
from scenet.lettering import typeface_of
from scenet.solve.balloons import READING_EPSILON
from scenet.solve.text import SHIPPED_FACES, FontMetrics, load_metrics

__all__ = [
    "FIGURES",
    "FIGURE_SHARE",
    "TIP_REACH",
    "TOLERANCE",
    "Held",
    "assert_drawn_shapes_are_clear",
    "assert_effects_are_placed",
    "assert_faces_are_framed",
    "assert_frames_are_placed",
    "assert_lettering_is_painted_last",
    "assert_lettering_is_placed",
    "assert_letters_are_inside",
    "assert_no_balloon_covers_a_figure_needlessly",
    "assert_nothing_leaves_the_panel",
    "assert_svg_is_sound",
    "assert_tails_cross_no_balloon",
    "assert_tails_cross_no_caption_or_sound",
    "assert_tails_reach_the_mouth",
    "held",
    "lettered_boxes",
    "letters_of",
]

#: How far a Core box may stray past a limit. Core coordinates are rounded to two places
#: and the solver checks the unrounded ones, so a box exactly on the margin can land a
#: hundredth either side of it.
TOLERANCE = 0.02

#: The tail of a balloon must end this close to its speaker's face, as a multiple of the
#: face's radius. A tail that stops short gives the line no voice.
TAIL_REACH = 1.35

#: A tail's tip must be this close to its speaker's mouth, as a multiple of the face's
#: radius, unless the tail ends on the frame. A tip stops on the outline of the face, aimed
#: at a mouth inside it: the gallery's farthest is 1.37 radii, a tip on the far side of the
#: head would be near 2.
TIP_REACH = 1.5

#: A balloon covering less of itself with a figure than this is no fault.
FIGURE_SHARE = 0.01

#: How far a share of a balloon, in percent, may be from the one held for it: the held one
#: is written to one place.
_SHARE_SLACK = 0.1


#: The one rule held by degree rather than as an expected failure.
FIGURES = "no balloon covers a figure needlessly"


class Held(NamedTuple):
    """The lines of `invariants_known.yaml` about one set of panels.

    Attributes:
        cases: The lines as written.
        broken: For each rule but `FIGURES`, the panels that break it, each with why.
        shares: For `FIGURES`, what each panel's balloons cover today, in percent.
    """

    cases: list[dict[str, Any]]
    broken: dict[str, dict[str, str]]
    shares: dict[str, dict[str, float]]


def held(kind: str) -> Held:
    """What breaks a rule of the page today among the panels of `kind`.

    `kind` is the key a line names its panel by: `picture` for the gallery, `sample` for
    the generated panels.
    """
    path = Path(__file__).with_name("invariants_known.yaml")
    cases = [case for case in yaml.safe_load(path.read_text(encoding="utf-8")) if kind in case]
    broken: dict[str, dict[str, str]] = {}
    shares: dict[str, dict[str, float]] = {}
    for case in cases:
        if case["rule"] == FIGURES:
            shares.setdefault(case[kind], {})[case["balloon"]] = case["share"]
        else:
            reason = f"{case.get('grade', 'broken today')}, {case['issue']}"
            broken.setdefault(case["rule"], {})[case[kind]] = reason
    return Held(cases, broken, shares)


def lettered_boxes(core: PanelCore) -> list[tuple[str, int, BBox]]:
    """Every balloon and caption as `(id, reading order, box)`, in reading order."""
    boxes = [(balloon.id, balloon.order, bbox_of(balloon.box)) for balloon in core.balloons]
    boxes += [(caption.id, caption.order, bbox_of(caption.box)) for caption in core.captions]
    return sorted(boxes, key=lambda entry: entry[1])


def _inside(outer: BBox, inner: BBox) -> bool:
    return (
        inner.x >= outer.x - TOLERANCE
        and inner.y >= outer.y - TOLERANCE
        and inner.right <= outer.right + TOLERANCE
        and inner.bottom <= outer.bottom + TOLERANCE
    )


def _overlap(first: BBox, second: BBox) -> float:
    """Shared area beyond rounding: two boxes that merely touch share none."""
    return first.expanded(-TOLERANCE).overlap_area(second.expanded(-TOLERANCE))


def _seen(core: PanelCore, bleed: float) -> BBox:
    """What the reader sees of a panel: all of it, or, where it bleeds, out to the trim."""
    cut = {side: bleed if side in core.open else 0.0 for side in Side}
    return BBox(
        cut[Side.LEFT],
        cut[Side.TOP],
        core.width - cut[Side.LEFT] - cut[Side.RIGHT],
        core.height - cut[Side.TOP] - cut[Side.BOTTOM],
    )


def assert_faces_are_framed(core: PanelCore, *, margin: float = 0.0, bleed: float = 0.0) -> None:
    """No face is framed off its panel: `docs/reference/shot_types.md`, at every shot.

    - The centre of every face is in the panel -- for a panel that bleeds, in what the
      reader sees of it, since its cast is "staged and its camera framed in **the frame out
      to the trim**, and the trim never cuts a shot" (`language/page.md`).
    - The face of every actor *as drawn*, "its disc cut to the silhouette's own left and
      right extent", "is held inside the panel's usable width, inside its margin".

    The exceptions, each by the name the reference gives it:

    - **A face wider than the usable width**: "it cannot stay in: it is centred, its middle
      on the middle of the panel, and runs off both edges by the same amount".
    - **A `cover` crop** of a supplied picture (`setting.fit`): "A `cover` crop can push a
      figure's face or mouth out of the panel". The artist framed a picture's figures, not
      the camera, so no more than their centre is asked of them, and not under `cover`.

    What is not checked, because the reference does not promise it: a face's top and bottom
    (`extreme_close_up` "crops through the face deliberately"), and the outline of a slanted
    panel, which is staged "in its bounding box" and may cut a face (`slant-cuts-face`, a
    note). The reference also lets non-overlap push a face out ("below only non-overlap");
    nothing exempts it here, so a golden that needs it must be named.

    Args:
        core: The compiled panel.
        margin: The panel's margin, as authored.
        bleed: How far past the trim its page runs, for a panel with `open` sides.
    """
    seen = _seen(core, bleed)
    image = core.backdrop.image if core.backdrop is not None else None
    cropped = image is not None and image.fit is Fit.COVER
    faces = [(actor.id, actor.face_exclusion) for actor in core.actors]
    if not cropped:
        faces += [(figure.figure, figure.face_exclusion) for figure in core.figures]
    for name, face in faces:
        assert seen.x - TOLERANCE <= face.cx <= seen.right + TOLERANCE, (
            f"{name}'s face centre {face.cx} is off the side of {seen}"
        )
        assert seen.y - TOLERANCE <= face.cy <= seen.bottom + TOLERANCE, (
            f"{name}'s face centre {face.cy} is above or below {seen}"
        )

    left, right = seen.x + margin, seen.right - margin
    for actor in core.actors:
        face, silhouette = actor.face_exclusion, actor.bounds
        start = max(face.cx - face.r, silhouette.x)
        end = min(face.cx + face.r, silhouette.right)
        if end - start <= right - left + TOLERANCE:
            assert min(start - left, right - end) >= -TOLERANCE, (
                f"{actor.id}'s face is drawn from {start:.2f} to {end:.2f}, "
                f"outside {left:.2f} to {right:.2f}"
            )
        else:
            off = (start + end) / 2 - (left + right) / 2
            assert abs(off) <= TOLERANCE, (
                f"{actor.id}'s face, {end - start:.2f} wide, is not centred: {off:.2f} off"
            )


def assert_lettering_is_placed(core: PanelCore, *, margin: float = 0.0) -> None:
    """Every balloon and caption is where the language promises it will be.

    - inside the panel's margin, which `PanelCore` does not record, so it is passed in
      from the authored document -- or, for a panel that bleeds past the trim, inside the
      lettering box it records (#281);
    - over no face, and under no exclusion such as an inset's clearance;
    - overlapping no other balloon or caption;
    - in reading order against **every** box read before it, not only the previous one --
      never above and left of it, or above and right for a panel read right to left;
    - and, for a balloon, with a tail that starts on it and ends at its speaker.

    Args:
        core: The compiled panel.
        margin: The panel's margin, as authored.
    """
    inner = (
        bbox_of(core.lettering)
        if core.lettering is not None
        else BBox(margin, margin, core.width - 2 * margin, core.height - 2 * margin)
    )
    faces = [circle_of(face) for face in core.face_exclusions()]
    exclusions = [bbox_of(box) for box in core.exclusions]
    boxes = lettered_boxes(core)

    for identifier, _, box in boxes:
        assert _inside(inner, box), f"{identifier} leaves the margin: {box} not in {inner}"
        for face in faces:
            shrunk = box.expanded(-TOLERANCE)
            assert not shrunk.intersects_circle(face), f"{identifier} covers a face"
        for exclusion in exclusions:
            assert _overlap(box, exclusion) == 0, f"{identifier} is under an exclusion"

    rtl = core.direction is Direction.RTL
    for index, (identifier, _, box) in enumerate(boxes):
        for earlier_id, _, earlier in boxes[:index]:
            assert _overlap(box, earlier) == 0, f"{identifier} overlaps {earlier_id}"
            below = box.y >= earlier.y - READING_EPSILON - TOLERANCE
            # Further along the line: to its right, or to its left read right to left.
            along = (
                box.right <= earlier.x + READING_EPSILON + TOLERANCE
                if rtl
                else box.x >= earlier.right - READING_EPSILON - TOLERANCE
            )
            assert below or along, f"{identifier} reads before {earlier_id}"

    for balloon in core.balloons:
        start = balloon.tail.start
        around = bbox_of(balloon.box).expanded(1.5)
        assert around.x <= start[0] <= around.right, f"tail of {balloon.id} starts off it"
        assert around.y <= start[1] <= around.bottom, f"tail of {balloon.id} starts off it"
        end = balloon.tail.end
        if balloon.off_panel is not None:
            # Nobody drawn to point at: the tail ends on the frame, on the speaker's side.
            assert _on_the_frame(core, end), f"tail of {balloon.id} stops short of the frame"
            continue
        disc, mouth = core.speaker(balloon.speaker)
        face = circle_of(disc)
        distance = math.hypot(end[0] - face.cx, end[1] - face.cy)
        # At the face, or at a mouth declared off it -- a figure's may be anywhere the sound
        # comes from -- or on the frame, for a mouth a picture's fit cropped away.
        at_mouth = math.hypot(end[0] - mouth[0], end[1] - mouth[1]) <= TOLERANCE
        reaches = distance <= face.r * TAIL_REACH or at_mouth or _on_the_frame(core, end)
        assert reaches, f"tail of {balloon.id} misses its speaker"


def assert_words_are_carried(core: PanelCore, *, description: str | None = None) -> None:
    """The panel carries the words it is read in, and each item its own.

    - a description, which is the author's when one was written;
    - a label on every balloon, caption and sound effect, holding what it letters --
      a spoken caption's quotation marks aside, since they are lettering, not speech;
    - and every label is a sentence, so two in a row are heard as two.
    """
    assert core.description, "a compiled panel has a description"
    if description is not None:
        assert core.description == " ".join(description.split())
    items = [*core.balloons, *core.captions]
    for item in items:
        assert item.label, f"{item.id} has no label"
        lettered = " ".join(item.lines).strip("“”")
        assert lettered.rstrip(".") in item.label, f"{item.id}: {item.label!r} lacks {lettered!r}"
    for effect in core.sfx:
        assert effect.label, f"{effect.id} has no label"
        assert effect.text in effect.label
    for item in (*items, *core.sfx):
        assert item.label is not None
        closed = item.label.rstrip("\"'”\u2019»)]")
        assert closed[-1:] in tuple(".!?…—\u2013-"), item.label


def _on_the_frame(core: PanelCore, point: tuple[float, float]) -> bool:
    """Whether a point lies on the panel's edge: its outline when it has one, else its
    rectangle."""
    corners = core.outline or (
        (0.0, 0.0),
        (core.width, 0.0),
        (core.width, core.height),
        (0.0, core.height),
    )
    return Polygon(corners).exterior.distance(ShapelyPoint(point)) <= TOLERANCE


def assert_effects_are_placed(core: PanelCore, *, margin: float = 0.0) -> None:
    """Every sound effect is where the language promises it will be.

    - inside the panel's margin -- its lettering box, when it bleeds (#281) -- and inside
      its outline when it has one;
    - over no face, and under no exclusion such as an inset;
    - overlapping no other sound effect;
    - and with one letter for every character of its text, once runs of spaces are one.

    Args:
        core: The compiled panel.
        margin: The panel's margin, as authored.
    """
    if core.lettering is not None:
        box = core.lettering
        inner = rectangle(box.x, box.y, box.right, box.bottom).buffer(TOLERANCE)
    else:
        inner = rectangle(margin, margin, core.width - margin, core.height - margin).buffer(
            TOLERANCE
        )
    outline = Polygon(core.outline).buffer(TOLERANCE) if core.outline is not None else None
    zones = [(effect.id, Polygon(effect.zone)) for effect in core.sfx]
    for effect, (identifier, zone) in zip(core.sfx, zones, strict=True):
        assert inner.contains(zone), f"{identifier} leaves the margin"
        assert outline is None or outline.contains(zone), f"{identifier} leaves the outline"
        for face in core.face_exclusions():
            reach = zone.distance(ShapelyPoint(face.cx, face.cy))
            assert reach >= face.r - TOLERANCE, f"{identifier} covers a face"
        for area in core.exclusions:
            covered = zone.intersection(rectangle(area.x, area.y, area.right, area.bottom)).area
            assert covered <= TOLERANCE, f"{identifier} is under an exclusion"
        assert "".join(glyph.char for glyph in effect.glyphs) == " ".join(effect.text.split())
    for index, (identifier, zone) in enumerate(zones):
        for other_id, other in zones[:index]:
            shared = zone.intersection(other).area
            assert shared <= TOLERANCE * 100, f"{identifier} overlaps {other_id} by {shared}"


# `url(#id)` in a style or presentation attribute; `href="#id"` on a <use> is read as an
# attribute.
_URL_REFERENCE = re.compile(r"url\(#([^)]+)\)")
# A glyph outline: flipped by `scale(s -s)`, which is how glyphs are told apart from any
# other transformed path.
_GLYPH_SCALE = re.compile(r"scale\(([0-9.]+) -([0-9.]+)\)")
_NON_FINITE = re.compile(r"\b(nan|inf|infinity)\b", re.IGNORECASE)


@cache
def _units_per_em() -> frozenset[float]:
    return frozenset(load_metrics(str(path)).units_per_em for path in SHIPPED_FACES.values())


def _ids(root: ElementTree.Element) -> list[str]:
    return [element.attrib["id"] for element in root.iter() if "id" in element.attrib]


def assert_weather_is_under_lettering(svg: str) -> int:
    """Falling weather passes over artwork and underneath the entire lettering layer.

    A page or a strip prefixes every id with its panel's (`p1-weather`, `p1-actor-…`), so
    each weather group is checked against the figures and lettering that share its prefix:
    the panel it falls in, and no other.

    Returns:
        How many weather groups were checked, so that a caller who expects some can say so.
    """
    identifiers = [node.get("id", "") for node in ElementTree.fromstring(svg).iter()]
    checked = 0
    for position, name in enumerate(identifiers):
        if name != "weather" and not name.endswith("-weather"):
            continue
        prefix = name.removesuffix("weather")
        checked += 1
        assert all(
            index < position
            for index, other in enumerate(identifiers)
            if other.startswith(f"{prefix}actor-")
        ), f"falling weather ({name}) is behind a figure"
        assert all(
            position < index
            for index, other in enumerate(identifiers)
            if other.startswith((f"{prefix}sfx-", f"{prefix}balloon-", f"{prefix}caption-"))
        ), f"falling weather ({name}) is above lettering"
    return checked


def assert_svg_is_sound(
    svg: str, *, size: tuple[float, float] | None = None, font_sizes: Iterable[float] = ()
) -> None:
    """An emitted SVG parses, holds together and draws what was measured.

    - it parses as XML;
    - every `id` is unique, and every `url(#…)`, `href="#…"` and `aria-labelledby` names
      one of them -- read from attributes, so words in a `<desc>` cannot pass for one;
    - no number in it is `nan` or `inf`;
    - the root `viewBox` is the panel's size;
    - and every glyph is drawn at exactly the scale it was measured at, `font_size /
      unitsPerEm`, so lettering is the size its box was made for.

    Args:
        svg: The document.
        size: `(width, height)` the `viewBox` must match, or `None` for a document --
            a strip, several pages -- whose size is the sum of its parts.
        font_sizes: The type sizes the panel's balloons and captions were measured at.
            Every glyph's scale must come from one of them.
    """
    root = ElementTree.fromstring(svg)

    ids = _ids(root)
    repeated = [name for name, count in Counter(ids).items() if count > 1]
    assert not repeated, f"ids are repeated: {repeated}"
    defined = set(ids)
    # Attributes only, here and below: the words of live text, a title and a desc are
    # free to say "inf", or "url(#x)", or "scale(2 -2)".
    for element in root.iter():
        for attribute, value in element.attrib.items():
            named = _URL_REFERENCE.findall(value)
            if attribute.endswith("href") and value.startswith("#"):
                named.append(value[1:])
            for name in named:
                assert name in defined, f"#{name} is referenced but never defined"
        for name in element.get("aria-labelledby", "").split():
            assert name in defined, f"aria-labelledby names #{name}, which is never defined"

    for element in root.iter():
        for name, value in element.attrib.items():
            # A link is not a number, and base64 can spell `inf` as readily as anything.
            if name.endswith("href"):
                continue
            assert not _NON_FINITE.search(value), f"{name}={value!r} is not finite"

    if size is not None:
        view_box = [float(part) for part in root.attrib["viewBox"].split()]
        expected = [round(value, 2) for value in size]
        assert view_box[2:] == expected, f"viewBox {view_box} is not {size}"

    scales = {round(font_size / units, 6) for font_size in font_sizes for units in _units_per_em()}
    transforms = " ".join(element.get("transform", "") for element in root.iter())
    for first, second in _GLYPH_SCALE.findall(transforms):
        assert first == second, f"a glyph is scaled unevenly: {first} by {second}"
        assert any(abs(float(first) - scale) <= 1e-6 for scale in scales), (
            f"a glyph is drawn at scale {first}, but lettering was measured at {sorted(scales)}"
        )


_SVG = "{http://www.w3.org/2000/svg}"


def accessible_name(element: ElementTree.Element, root: ElementTree.Element | None = None) -> str:
    """The name accname 1.2 gives an SVG element, as far as Scenet's output needs it.

    `aria-labelledby` first (step 2B): the text of each element it names, in its order,
    joined by spaces -- looked up in `root`, the whole document, when given. Otherwise the
    element's own `<title>` child, as SVG-AAM names an SVG element.
    """
    document = root if root is not None else element
    named = element.get("aria-labelledby", "").split()
    if named:
        found = {e.get("id"): e for e in document.iter() if e.get("id") is not None}
        return " ".join("".join(found[name].itertext()) for name in named)
    title = element.find(f"{_SVG}title")
    return "".join(title.itertext()) if title is not None else ""


def without_access(svg: str) -> str:
    """An SVG with everything accessible output adds taken out again, as text.

    `role`, `aria-labelledby` and `aria-hidden` attributes, and each `<title>` and `<desc>`
    line. What is left must be exactly what `aria=False` writes.
    """
    svg = re.sub(r' role="[^"]*"| aria-labelledby="[^"]*"| aria-hidden="true"', "", svg)
    return re.sub(r"\n *<(title|desc)\b[^>]*>[^<]*</\1>", "", svg)


def assert_accessible(svg: str, core: PanelCore) -> None:
    """A panel is one image, named with what it shows and then its words, in reading order.

    - the root is `role="img"`, named by its one `<title>`, its first child;
    - the name is the description, then every balloon, caption and sound effect's label in
      `order` -- sound effects too, though they are painted under every balloon;
    - and nothing gives it a description to be read as well: no `<desc>`, no
      `aria-labelledby` or `aria-describedby`, which NVDA read a second time.
    """
    root = ElementTree.fromstring(svg)
    assert root.get("role") == "img", "a panel is an image"
    items = sorted([*core.balloons, *core.captions, *core.sfx], key=lambda item: item.order)
    words = [item.label for item in items if item.label]
    expected = " ".join([*([core.description] if core.description else []), *words])
    assert expected, "a panel with no words has nothing to be named by"
    assert next(iter(root)).tag == f"{_SVG}title"
    assert accessible_name(root) == expected
    assert root.find(f".//{_SVG}desc") is None
    for attribute in ("aria-labelledby", "aria-describedby"):
        assert root.get(attribute) is None, attribute


def _shape(frame: CoreFrame) -> Polygon:
    """A frame's drawn shape: its outline in a slanted tier, its rectangle otherwise."""
    if frame.outline is not None:
        return Polygon(frame.outline)
    return rectangle(frame.x, frame.y, frame.x + frame.width, frame.y + frame.height)


def assert_frames_are_placed(page: PageCore, *, margin: float) -> None:
    """Every frame on a page is inside its margins and clear of every other frame.

    A frame that bleeds runs out to the bleed line on its bleeding sides instead (#281). The
    one exception is an inset, which lies wholly inside the panel it is set into.
    Frames are compared as the shapes they are drawn as, so the neighbours in a slanted
    tier, whose bounding boxes overlap, are held to their shared cut.

    Args:
        page: The compiled page.
        margin: The page's margin, as authored.
    """
    shapes = {frame.panel: _shape(frame) for frame in page.frames}
    parents = {frame.panel: frame.inset_of for frame in page.frames}
    for frame in page.frames:
        reach = dict.fromkeys(frame.bleed, -page.bleed)
        inner = rectangle(
            reach.get(Side.LEFT, margin),
            reach.get(Side.TOP, margin),
            page.width - reach.get(Side.RIGHT, margin),
            page.height - reach.get(Side.BOTTOM, margin),
        ).buffer(TOLERANCE)
        assert inner.contains(shapes[frame.panel]), f"frame {frame.panel} leaves the page margins"
    for name, shape in shapes.items():
        parent = parents[name]
        if parent is not None:
            assert shapes[parent].buffer(TOLERANCE).contains(shape), f"inset {name} leaves {parent}"
    names = list(shapes)
    for index, first in enumerate(names):
        for second in names[index + 1 :]:
            if first in (parents[second],) or second in (parents[first],):
                continue
            shared = shapes[first].intersection(shapes[second]).area
            assert shared <= TOLERANCE, f"frames {first} and {second} overlap by {shared}"


def drawn_outline(balloon: CoreBalloon) -> Polygon:
    """A balloon's outline as it is drawn: the burst, the ellipse or the rounded box.

    The numbers are the emitters' own (`scenet.emit.geometry`), curves sampled finely
    enough that the sample is within a tenth of a unit of the curve.
    """
    box = balloon.box
    if balloon.kind is BalloonKind.SHOUT:
        return Polygon(geometry.burst(box))
    if balloon.kind is BalloonKind.THOUGHT:
        cx, cy, rx, ry = geometry.ellipse(box)
        turns = [2 * math.pi * step / 256 for step in range(256)]
        return Polygon([(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in turns])
    radius = min(geometry.corner_radius(balloon), box.width / 2, box.height / 2)
    core = rectangle(box.x + radius, box.y + radius, box.right - radius, box.bottom - radius)
    return core.buffer(radius, quad_segs=64)


def _curve(
    start: tuple[float, float], control: tuple[float, float], end: tuple[float, float]
) -> list[tuple[float, float]]:
    """A quadratic Bezier, sampled."""
    points: list[tuple[float, float]] = []
    for step in range(25):
        t, u = step / 24, 1 - step / 24
        points.append(
            (
                u * u * start[0] + 2 * u * t * control[0] + t * t * end[0],
                u * u * start[1] + 2 * u * t * control[1] + t * t * end[1],
            )
        )
    return points


def drawn_tail(balloon: CoreBalloon) -> BaseGeometry:
    """A balloon's tail as it is drawn: a tapered triangle, bent or straight, or a
    thought's bubbles."""
    if balloon.kind is BalloonKind.THOUGHT:
        return unary_union(
            [ShapelyPoint(x, y).buffer(r) for x, y, r in geometry.thought_bubbles(balloon)]
        )
    shape = geometry.pointer(balloon)
    if shape.control is None:
        return Polygon([shape.left, shape.tip, shape.right])
    outline = _curve(shape.left, shape.control, shape.tip)
    outline += _curve(shape.tip, shape.control, shape.right)
    # The two sides of a sharply bent tail can cross, which `buffer(0)` makes a shape of.
    return Polygon(outline).buffer(0)


class _Flatten(BasePen):
    """The points of a glyph outline, curves sampled."""

    def __init__(self) -> None:
        super().__init__(None)
        self.points: list[tuple[float, float]] = []

    @override
    def _moveTo(self, pt: tuple[float, float]) -> None:
        self.points.append(pt)

    @override
    def _lineTo(self, pt: tuple[float, float]) -> None:
        self.points.append(pt)

    @override
    def _curveToOne(
        self,
        pt1: tuple[float, float],
        pt2: tuple[float, float],
        pt3: tuple[float, float],
    ) -> None:
        start = self._getCurrentPoint()
        assert start is not None
        for step in range(1, 9):
            t, u = step / 8, 1 - step / 8
            weights = (u**3, 3 * u * u * t, 3 * u * t * t, t**3)
            ends = (start, pt1, pt2, pt3)
            self.points.append(
                (
                    sum(w * p[0] for w, p in zip(weights, ends, strict=True)),
                    sum(w * p[1] for w, p in zip(weights, ends, strict=True)),
                )
            )


@cache
def _ink(path: str) -> tuple[tuple[float, float], ...]:
    """The points of a glyph outline, in font units, y up."""
    pen = _Flatten()
    parse_path(path, pen)
    return tuple(pen.points)


def letters_of(
    item: CoreBalloon | CoreCaption, faces: Mapping[Face, FontMetrics]
) -> Iterator[tuple[str, list[tuple[float, float]]]]:
    """Every inked letter of a balloon or caption, with its outline where it is drawn."""
    base = Face.ITALIC if isinstance(item, CoreCaption) and item.italic else Face.REGULAR
    family = _Family(faces)
    for index, line in enumerate(item.setting):
        runs = item.runs[index] if item.runs else (CoreRun(text=item.lines[index], face=base),)
        for placed in place_line(line, runs, item.font_size, family):
            for character, x in zip(placed.run.text, placed.origins, strict=True):
                path = placed.metrics.outline(character)
                if path:
                    yield (
                        character,
                        [
                            (x + px * placed.scale, line.origin[1] - py * placed.scale)
                            for px, py in _ink(path)
                        ],
                    )


class _Family:
    """What `place_line` asks of a typeface: the metrics of one face."""

    def __init__(self, faces: Mapping[Face, FontMetrics]) -> None:
        self._faces = faces

    def face(self, face: Face) -> FontMetrics:
        return self._faces[face]


def assert_letters_are_inside(
    core: PanelCore, resources: Mapping[str, bytes] | None = None
) -> None:
    """Every letter is on the paper of its own balloon or caption, outline excluded.

    The paper is the drawn outline less half the stroke it is drawn with: a letter that
    reaches the outline is under it, or past it, and reads as broken. The letters are
    measured from their own glyph outlines, where Panel Core sets them, not from their
    boxes, which stick out of a rounded corner where no ink does. #387 will widen the
    margin; this is the floor under it.

    Args:
        core: The compiled panel.
        resources: The fonts its compile handed back, by digest; the shipped faces need
            none.
    """
    if not (core.balloons or core.captions):
        return
    faces = typeface_of(core, resources)
    family = {face: faces.face(face) for face in core.fonts}
    items: list[tuple[CoreBalloon | CoreCaption, str, BaseGeometry]] = []
    for balloon in core.balloons:
        paper = drawn_outline(balloon).buffer(-geometry.BALLOON_STROKE_WIDTH / 2)
        items.append((balloon, "balloon", paper))
    for caption in core.captions:
        box = caption.box
        inset = geometry.CAPTION_STROKE_WIDTH / 2
        paper = rectangle(box.x + inset, box.y + inset, box.right - inset, box.bottom - inset)
        items.append((caption, "caption", paper))
    for item, kind, paper in items:
        inside = paper.buffer(TOLERANCE)
        shapely.prepare(inside)
        worst: tuple[float, str] | None = None
        for character, points in letters_of(item, family):
            xs, ys = zip(*points, strict=True)
            outside = ~shapely.intersects_xy(inside, xs, ys)
            for x, y, out in zip(xs, ys, outside, strict=True):
                if out:
                    far = (paper.boundary.distance(ShapelyPoint(x, y)), character)
                    worst = far if worst is None else max(worst, far)
        assert worst is None, (
            f"{item.id}: {worst[1]!r} is {worst[0]:.2f} outside its {kind}'s paper"
        )


def clear_paper(core: PanelCore, balloon: CoreBalloon) -> float:
    """The least paper between a letter's ink and the inside of the line, in ems."""
    paper = drawn_outline(balloon).buffer(-geometry.BALLOON_STROKE_WIDTH / 2)
    family = typeface_of(core, None)
    ink = [
        point
        for _, points in letters_of(balloon, {face: family.face(face) for face in core.fonts})
        for point in points
    ]
    return float(shapely.distance(paper.boundary, shapely.points(ink)).min()) / balloon.font_size


def _lettering(core: PanelCore) -> list[tuple[str, BaseGeometry]]:
    """Every balloon's outline and caption's box, as drawn."""
    shapes: list[tuple[str, BaseGeometry]] = [
        (balloon.id, drawn_outline(balloon)) for balloon in core.balloons
    ]
    for caption in core.captions:
        box = caption.box
        shapes.append((caption.id, rectangle(box.x, box.y, box.right, box.bottom)))
    return shapes


def _crossed(tail: BaseGeometry, shape: BaseGeometry) -> float:
    """How much of a shape a tail covers, past a touch."""
    covered = tail.intersection(shape.buffer(-TOLERANCE)).area
    return covered if covered > TOLERANCE else 0.0


def assert_tails_cross_no_balloon(core: PanelCore) -> None:
    """No balloon's tail is drawn across another balloon (#387)."""
    crossings = [
        f"tail of {balloon.id} crosses {other.id} ({covered:.0f} square units)"
        for balloon in core.balloons
        for other in core.balloons
        if other.id != balloon.id
        and (covered := _crossed(drawn_tail(balloon), drawn_outline(other)))
    ]
    assert not crossings, "; ".join(crossings)


def assert_tails_cross_no_caption_or_sound(core: PanelCore) -> None:
    """No balloon's tail is drawn across a caption or a sound effect (#387, #390)."""
    others = [(identifier, shape) for identifier, shape in _lettering(core) if identifier[0] == "c"]
    others += [(effect.id, Polygon(effect.zone)) for effect in core.sfx]
    crossings = [
        f"tail of {balloon.id} crosses {identifier} ({covered:.0f} square units)"
        for balloon in core.balloons
        for identifier, shape in others
        if (covered := _crossed(drawn_tail(balloon), shape))
    ]
    assert not crossings, "; ".join(crossings)


def assert_drawn_shapes_are_clear(core: PanelCore) -> None:
    """Balloons as drawn cover no face, and no other balloon or caption.

    `assert_lettering_is_placed` holds the boxes to this; a shout's burst is drawn well past
    its box.
    """
    faces = [
        ShapelyPoint(face.cx, face.cy).buffer(face.r, quad_segs=64)
        for face in core.face_exclusions()
    ]
    shapes = _lettering(core)
    for index, (identifier, shape) in enumerate(shapes):
        if identifier[0] == "b":
            for face in faces:
                covered = _crossed(face, shape)
                assert not covered, (
                    f"{identifier} is drawn over a face ({covered:.0f} square units)"
                )
        for other, earlier in shapes[:index]:
            covered = _crossed(shape, earlier)
            assert not covered, f"{identifier} is drawn over {other} ({covered:.0f} square units)"


def assert_tails_reach_the_mouth(core: PanelCore) -> None:
    """A tail to somebody in the panel ends within `TIP_REACH` face radii of their mouth.

    Except on the frame, where a mouth that a picture's `cover` crop cut off leaves it.
    """
    for balloon in core.balloons:
        if balloon.off_panel is not None:
            continue
        face, mouth = core.speaker(balloon.speaker)
        end = balloon.tail.end
        away = math.dist(end, mouth)
        assert away <= face.r * TIP_REACH or _on_the_frame(core, end), (
            f"tail of {balloon.id} ends {away:.1f} from the mouth, {away / face.r:.2f} face radii"
        )


def assert_nothing_leaves_the_panel(core: PanelCore, *, bleed: float = 0.0) -> None:
    """Every balloon, tail, caption and sound effect is drawn wholly inside the panel.

    Inside what the reader sees: the outline of a slanted panel, or for a panel that bleeds
    the frame out to the trim. Ink past it is cut off. Faces are held by
    `assert_faces_are_framed`; a figure may run off the panel, as comics let it.

    Args:
        core: The compiled panel.
        bleed: How far past the trim its page runs, for a panel with `open` sides.
    """
    seen = _seen(core, bleed)
    inside: BaseGeometry = rectangle(seen.x, seen.y, seen.right, seen.bottom)
    if core.outline is not None:
        inside = inside.intersection(Polygon(core.outline))
    inside = inside.buffer(TOLERANCE)
    drawn: list[tuple[str, BaseGeometry]] = list(_lettering(core))
    drawn += [(f"tail of {balloon.id}", drawn_tail(balloon)) for balloon in core.balloons]
    drawn += [(effect.id, Polygon(effect.zone)) for effect in core.sfx]
    for name, shape in drawn:
        out = shape.difference(inside).area
        assert out <= TOLERANCE, f"{name} leaves the panel ({out:.0f} square units of it)"


def _swept(points: Sequence[tuple[float, float]], width: float, height: float) -> BaseGeometry:
    """Every top left corner at which a box of this size touches a convex shape.

    The Minkowski sum of the shape with the box turned about, which is the convex hull of
    each corner of one taken from each point of the other.
    """
    corners = ((0.0, 0.0), (width, 0.0), (0.0, height), (width, height))
    return MultiPoint([(x - dx, y - dy) for x, y in points for dx, dy in corners]).convex_hull


def _corners(box: BBox) -> list[tuple[float, float]]:
    return [(box.x, box.y), (box.right, box.y), (box.right, box.bottom), (box.x, box.bottom)]


#: Far past any panel: the reach of the half-planes the reading order rules out.
_FAR = 1e6


def _room_for(core: PanelCore, balloon: CoreBalloon, margin: float) -> BaseGeometry:
    """Where this balloon's box could have been put instead, as top left corners.

    Every place that keeps every hard rule and covers no figure: inside the margin (the
    lettering box of a bleeding panel, and the outline of a slanted one), off every face,
    exclusion and sound effect, clear of every other balloon and caption, and in reading
    order against each of them. Nothing else is asked of it: not that a tail would fit.
    """
    width, height = balloon.box.width, balloon.box.height
    inner = (
        bbox_of(core.lettering)
        if core.lettering is not None
        else BBox(margin, margin, core.width - 2 * margin, core.height - 2 * margin)
    )
    if inner.width < width or inner.height < height:
        return Polygon()
    room: BaseGeometry = rectangle(inner.x, inner.y, inner.right - width, inner.bottom - height)
    if core.outline is not None:
        for dx, dy in ((0.0, 0.0), (width, 0.0), (0.0, height), (width, height)):
            room = room.intersection(Polygon([(x - dx, y - dy) for x, y in core.outline]))

    ruled_out: list[BaseGeometry] = [
        _swept(hull, width, height)
        for hull in [actor.hull for actor in core.actors]
        + [figure.body for figure in core.figures if figure.body]
    ]
    for face in core.face_exclusions():
        # A polygon round the disc, not inside it, so no corner of it is let through.
        reach = face.r / math.cos(math.pi / 16)
        turns = [2 * math.pi * step / 16 for step in range(16)]
        disc = [(face.cx + reach * math.cos(a), face.cy + reach * math.sin(a)) for a in turns]
        ruled_out.append(_swept(disc, width, height))
    ruled_out += [_swept(_corners(bbox_of(box)), width, height) for box in core.exclusions]
    ruled_out += [_swept(effect.zone, width, height) for effect in core.sfx]

    rtl = core.direction is Direction.RTL
    for other in (*core.balloons, *core.captions):
        if other.id == balloon.id:
            continue
        box = bbox_of(other.box)
        ruled_out.append(_swept(_corners(box), width, height))
        # Above an earlier one, a box must be further along the line; a later one that is
        # above it must be further along from it.
        if other.order < balloon.order:
            edge = box.x + READING_EPSILON - width if rtl else box.right - READING_EPSILON
            low, high = (edge, _FAR) if rtl else (-_FAR, edge)
            ruled_out.append(rectangle(low, -_FAR, high, box.y - READING_EPSILON))
        else:
            edge = box.right - READING_EPSILON if rtl else box.x + READING_EPSILON - width
            low, high = (-_FAR, edge) if rtl else (edge, _FAR)
            ruled_out.append(rectangle(low, box.y + READING_EPSILON, high, _FAR))
    return room.difference(unary_union(ruled_out))


def assert_no_balloon_covers_a_figure_needlessly(
    core: PanelCore, *, margin: float = 0.0, held: Mapping[str, float] | None = None
) -> None:
    """No balloon covers a figure by 1 % of itself or more when a place its size is free (#387).

    A figure is its silhouette: an actor's hull, or the body a picture's contract declares.
    A balloon that covers one is excused only when nowhere in the panel could hold it
    without covering a figure or breaking a rule that lettering may not break. Less than
    `FIGURE_SHARE` of the balloon's box is a sliver, not a fault: a hull is convex, and
    takes in air a figure does not.

    Args:
        core: The compiled panel.
        margin: The panel's margin, as authored.
        held: For a picture known to break the rule, the share each balloon covers today,
            in percent. It may cover that much and no more; and a balloon that covers less
            fails too, so that what is held stays what is so.
    """
    held = held or {}
    figures = [Polygon(actor.hull) for actor in core.actors]
    figures += [Polygon(figure.body) for figure in core.figures if figure.body]
    found: dict[str, float] = {}
    faults: list[str] = []
    for balloon in core.balloons:
        box = balloon.box
        shape = rectangle(box.x, box.y, box.right, box.bottom).buffer(-TOLERANCE)
        share = sum(shape.intersection(figure).area for figure in figures) / shape.area
        if share < FIGURE_SHARE:
            continue
        room = _room_for(core, balloon, margin)
        if room.area <= 1.0:
            continue
        found[balloon.id] = 100 * share
        if found[balloon.id] > held.get(balloon.id, 0.0) + _SHARE_SLACK:
            spot = room.representative_point()
            faults.append(
                f"{balloon.id} covers {found[balloon.id]:.1f}% of itself with a figure, "
                f"although there is room for it, at ({spot.x:.0f}, {spot.y:.0f})"
            )
    faults += [
        f"{identifier} covers {found.get(identifier, 0.0):.1f}% of itself with a figure, less "
        f"than the {share}% held: update tests/invariants_known.yaml"
        for identifier, share in held.items()
        if found.get(identifier, 0.0) < share - _SHARE_SLACK
    ]
    assert not faults, "; ".join(faults)


_PAINTS = frozenset(
    f"{{http://www.w3.org/2000/svg}}{name}"
    for name in ("rect", "path", "circle", "ellipse", "polygon", "polyline", "line", "image", "use")
)
_LETTERING_ID = re.compile(r"(?:.*-)?(?:sfx|balloon|caption)-")


def assert_lettering_is_painted_last(svg: str) -> None:
    """Once the first letter is painted, nothing but lettering and the border is (#390).

    Lettering is the groups of balloons, captions and sound effects; the border is the
    frame's `fill="none"` line. Within a lettering group, and between them, the order is
    Panel Core's, which the other invariants hold.
    """
    lettering_seen = False
    stack = [ElementTree.fromstring(svg)]
    while stack:
        element = stack.pop()
        if _LETTERING_ID.match(element.get("id", "")):
            lettering_seen = True
            continue
        if element.tag.endswith(("}defs", "}clipPath", "}filter")):
            continue
        if lettering_seen and element.tag in _PAINTS:
            assert element.get("fill") == "none", (
                f"<{element.tag.split('}')[1]}> is painted over lettering"
            )
        stack.extend(reversed(element))
