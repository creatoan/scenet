"""Placing everything in a panel that carries words: balloons, captions, and tails.

Placement is a scored search over candidate positions rather than a sweep of a cost
grid. Balloons belong in a small number of sensible places relative to their speaker
-- around the head, or tucked into a corner -- so generating those directly is both
cheaper than scanning cells and produces more natural results. This is the approach
used in the cartographic label-placement literature, which is the same problem.

The constraint that naive implementations miss is **reading order**. A box may never
sit above-and-left of the one before it in the script -- above-and-right, in a panel read
right to left -- because that makes the panel read in the wrong order. That is a
correctness bug in a comic, not a cosmetic one, so it is enforced as a hard filter rather
than scored.

**Read right to left, the lettering is the mirror image, and nothing else is**. Every
rule and tiebreak reading decides -- the order itself, which candidate is tried first, where
an unplaced box would rather start -- is mirrored, so a mirrored panel read right to left is
lettered as the mirror of the original. The scene is not mirrored: the figures, their gaze,
sound effects and every tail stay as staged.

Captions go through this machinery rather than a parallel one. The placement
principles the lettering references give for floating text -- keep off the important
figures, preserve the space of the art, keep the reading order flowing -- are the ones
already implemented here. What differs is where a caption *wants* to be: a balloon
mildly dislikes hugging the panel edge, and a caption is looking for exactly that.

So the two are placed in **one pass in script order**, sharing the list of boxes
already down. Placing every caption first would be simpler and wrong: a caption
written after the dialogue would then impose reading order on balloons that precede
it.
"""

import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import IntEnum
from itertools import pairwise, product

from shapely import area, get_coordinates, intersection
from shapely import box as rectangles
from shapely.geometry import LineString, Polygon, box
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from scenet.errors import BalloonPlacementError, SfxPlacementError
from scenet.geom import BBox, Circle, Point, segment_intersects_circle
from scenet.ir import (
    BalloonKind,
    CaptionEvent,
    CaptionKind,
    CaptionTone,
    Direction,
    Palette,
    PlacementZone,
    Plane,
    SayEvent,
    ScriptEvent,
    SfxEvent,
    Side,
    TimeOfDay,
    TypeSize,
)
from scenet.solve.backdrop import ATMOSPHERE, LADDER, ResolvedBackdrop, contrast_ratio
from scenet.solve.choice import QUANTUM, beaten, cheapest
from scenet.solve.page import type_height
from scenet.solve.sfx import PlacedEffect, place_effects
from scenet.solve.speakers import NOBODY, Bystanders, Speaker
from scenet.solve.text import (
    PADDING_FACTOR,
    FontMetrics,
    Shapes,
    Styled,
    TextBlock,
    Typeface,
    balloon_size,
    lettered,
)

# Candidate ring around the speaker's head.
RING_DIRECTIONS = 16
RING_RADII = (1.15, 1.5, 2.0)

# Cost weights. Tuned together; changing one in isolation will not do what you expect.
W_OCCLUSION = 1.0  # per unit of actor silhouette covered, normalised by balloon area
W_MOUTH_DISTANCE = 0.9  # keeps a balloon near whoever is speaking
W_PREFERRED_ZONE = 1.4  # honours an explicit `prefer:` hint
W_GAZE_BLOCKING = 0.7  # do not stand in front of what a character is looking at
W_EDGE = 0.25  # mild dislike of hugging the panel edge

# A backdrop mass is *not* an exclusion. Balloons sit over backgrounds routinely; that
# is what a background is for. So covering one is a soft cost, and a mild one -- an
# order of magnitude below covering a face, which is forbidden outright.
W_MASS_OCCLUSION = 0.5

# What covering a mass costs, by how near it is. Empty sky is nearly free; a foreground
# silhouette is the one thing in a backdrop a balloon should genuinely stay off, because
# it reads as an object in the room rather than as scenery.
PLANE_OCCLUSION_WEIGHT: dict[Plane, float] = {
    Plane.FOREGROUND: 1.0,
    Plane.NEAR: 0.55,
    Plane.MID: 0.3,
    Plane.FAR: 0.12,
}

# Emanata -- plewds, grawlixes and the rest -- are drawn outside the head, where balloons
# go. Covering one is a soft cost rather than an exclusion, so a crowded panel still
# compiles; but it is weighted above covering a body. A balloon over a shoulder hides a
# shoulder, while one over a plewd deletes what the panel was saying about the
# character. There is no forgiveness for the speaker either: a balloon resting on its
# own speaker's sweat hides the sweat just the same.
W_EMANATA_OCCLUSION = 1.5

# A shout's spikes past the panel's edge, over a face or over other lettering. Above every
# other cost together: a last resort, taken before giving the panel up.
W_CUT = 100.0

# What an author can do about a box with nowhere to go.
MAKE_ROOM = "use fewer words, a wider panel or a smaller `lettering.size`"

# What packing the lettering of a crowded panel weighs against everything a place costs: far
# more than all of it, so that what is still to be placed has the rest of the panel.
W_PACKED = 20.0

# A tail drawn through the words of another box, or a shout's spikes over it, in a crowded
# panel. Above packing, since words struck out are lost, and under `W_CUT`.
W_STRUCK = 50.0

# How many steps packed lettering is tried in across a panel, and down it.
SPREAD_STEPS = 10

#: The share of its own area a balloon may lay over somebody and still count as clear of them. A
#: silhouette is a convex hull, and takes in air the figure does not.
CLEAR_SHARE = 0.01

# How a better place is looked for when a balloon covers somebody: the steps taken across the
# panel and down it, and how many times the step is then halved round the best of them.
LOOK_STEPS = 16
LOOK_FINER = 4

# How many of the boxes read before it a balloon is tried against, the latest: the work a panel
# takes must not grow with the square of what it says.
LOOK_BESIDE = 6

# What such a place keeps clear between it and other lettering, as a fraction of the panel's
# smaller side: half of what a corner leaves to the edge, which is what a place set beside or
# under another box keeps.
LOOK_GAP = 0.01

#: The length a tail needs to be read as one, as a fraction of the type size, and what having
#: none of it costs such a place: every other cost would sooner have the balloon against the face.
TAIL_ROOM = 1.0
W_TAIL_ROOM = 1.0

#: The shortest tail that is still seen, as a fraction of the type size, and what having none of
#: that costs any balloon: more than any distance, or covering somebody, and less than words
#: struck out. A balloon whose tail is hidden is said by nobody.
TAIL_SEEN = 0.5
W_TAIL_HIDDEN = 30.0

#: What a tail across somebody else's face costs, when no bend round it stays in the panel: more
#: than covering a body, and less than a tail nobody sees.
W_TAIL_FACE = 10.0

# Two more things such a place is charged for, which the ring's own distances mostly see to:
# standing less than an em from another speaker's balloon, where the two read as one, and
# touching the frame, for each side touched.
W_APART = 0.25
W_TOUCH = 0.25

# What a panel is charged for each balloon left on somebody, beside what it covers of them, when
# one way of placing its lettering is weighed against another.
W_COVERING = 3.0

# How many other places a balloon that is moved is tried in, to see where they leave the ones
# read after it, and the most boxes a panel may have for that to be done: every one is placed
# again for each.
LOOK_OTHERS = 3
LOOK_AHEAD = 6

#: What the margins of a crowded panel's lettering may come down to, as fractions of the type
#: size: the space round the text of a box, and between a line and an outline drawn round an
#: ellipse.
TIGHT_PADDING_FACTOR = 0.33
TIGHT_CURVE_MARGIN = 0.1

#: The smallest type a crowded panel is set in, in panel units: 4.5 points in print. Lettering
#: that is smaller already, because its panel asked for it, stays as it is.
SMALLEST_TYPE = 15.75

# Tolerance when comparing balloon positions for reading order, in panel units.
READING_EPSILON = 2.0

# Balloon text size as a fraction of the height type is set against: see `type_height`.
FONT_SIZE_FRACTION = 0.035

# How far along a gaze direction the character is considered to be looking.
GAZE_REACH_FACTOR = 3.0

# Caption lettering runs slightly smaller than dialogue: a caption is the panel's own
# voice rather than someone speaking, and setting it at dialogue size makes it compete
# with the balloons instead of framing them.
CAPTION_FONT_SIZE_FRACTION = 0.030

# A caption box holds its text more tightly than a balloon does. A balloon's padding is
# generous because the outline is a curve pulling away from the text at the corners; a
# rectangle does not, so the same padding would look slack.
CAPTION_PADDING_FACTOR = 0.42

#: How far out, as a fraction of its box's half-width and half-height, the outline of each
#: kind that is drawn round an ellipse is sure to lie: a thought is the ellipse in its box,
#: and a shout's burst comes in to 0.94 of it between two spikes. The solver needs no more of
#: the shape than that, and `tests/test_balloon_margin.py` holds the drawn outlines to it.
ELLIPSE_REACH: dict[BalloonKind, float] = {
    BalloonKind.THOUGHT: 1.0,
    BalloonKind.SHOUT: 0.94,
}

#: The clear space between a line of lettering and an outline drawn round an ellipse, as a
#: fraction of the type size. A curve comes nearest the corners of the text, so a box sized by
#: padding alone put them on the line, or past it.
CURVE_MARGIN = 0.4

#: How far past its box a shout's spikes reach on each side: a fraction of the box's width and
#: height, and half the line they are drawn in, in panel units.
SPIKE_REACH = 0.11
SPIKE_LINE = 1.5

#: How wide a tail is where it leaves its balloon, as a fraction of the balloon's height, and
#: at the least, as one of the type size; and where along a thought's the three bubbles drawn in
#: its place are, with the radius of each as a fraction of the type size. As much of the drawing
#: as says which words a tail runs over; `tests/test_tails_over_words.py` holds the drawn tails
#: to it.
TAIL_BASE = 0.18
TAIL_BASE_LEAST = 0.35
TAIL_BUBBLES = ((0.35, 0.34), (0.62, 0.25), (0.85, 0.16))

#: How far past the frame a bent tail may be worked out to reach: rounding, and no more.
FRAME_SLACK = 1e-6

#: How many straight-sided pieces a bent tail is taken as, for the same purpose.
TAIL_PIECES = 8

#: Small lettering against the panel's dialogue size: a step down a letterer would make
#: by eye, as the caption size is one. The balloon keeps the padding the normal size
#: would have, which is what makes small type read as muttered rather than as a
#: smaller balloon.
SMALL_TYPE_FRACTION = 0.75

# How strongly a caption is drawn to the panel edge. The opposite sign to `W_EDGE`:
# tucking into a corner is where a caption belongs, not a compromise it settles for.
W_CAPTION_EDGE = 1.1

#: Where a box with no zone of its own would rather start: where reading starts. A locale
#: caption sits there by convention, and an off-panel voice with no side named is heard
#: from there. A zone the author writes is a place on the panel, and does not follow.
READING_STARTS: dict[Direction, PlacementZone] = {
    Direction.LTR: PlacementZone.TOP_LEFT,
    Direction.RTL: PlacementZone.TOP_RIGHT,
}

#: Each horizontal third of the panel and its mirror, for laying candidates out the other
#: way round.
_MIRRORED = {"left": "right", "center": "center", "right": "left"}

# -- caption tones ------------------------------------------------------------------
#
# What each tone fills its box with. Three of the four are rungs of the backdrop's own
# value ladder, taken by index rather than restated as literals: one hardcoded ladder
# feeds both palettes, which is what stops lettering and backdrop drifting apart as
# either is tuned. `day` is the row they come from because it is the ladder at its
# widest, so tones taken from it span the most ground.
#
# `paper` is not on the ladder and should not be: it is the paper the panel is printed
# on, the same white the panel ground and every balloon already use.
CAPTION_TONES: dict[CaptionTone, str] = {
    CaptionTone.PAPER: "#ffffff",
    CaptionTone.PALE: LADDER[TimeOfDay.DAY][3],
    CaptionTone.INK: LADDER[TimeOfDay.DAY][0],
    CaptionTone.WARM: LADDER[TimeOfDay.DAY][ATMOSPHERE],
}

#: What a tone is drawn in when the palette has colour: the twin of its grey, a
#: colour with the grey's OKLab lightness. Only `warm` has one -- the classic yellow
#: `locale` caption -- and `paper`, `pale` and `ink` stay neutral in every palette.
#: Generated by `scripts/make_palette.py` (OKLCh chroma 0.100, hue 100) and checked against
#: it by `tests/test_warm_caption.py`, with the lettering floor measured on the colour.
CAPTION_COLOURS: dict[CaptionTone, str] = {
    CaptionTone.WARM: "#fef0a1",
}

#: What lettering is drawn in, and its opposite. `CAPTION_INK` is the emitter's stroke
#: colour, restated here because the choice between the two is made in the solver.
CAPTION_INK = "#111111"
CAPTION_PAPER = "#ffffff"

#: The floor a caption's own lettering must clear against its fill: WCAG AA for body
#: text. This is the contrast a reader actually gets, because the box is opaque and the
#: text sits on the fill whatever is behind it. `letter_tone` is what holds it, and
#: `tests/test_setting.py` is what proves every tone in the palette does.
LETTERING_FLOOR = 4.5

#: The floor at which a box separates from the plane behind it: WCAG AA for large text,
#: which is the right comparison for a filled rectangle rather than for type.
#:
#: **Not every tone clears this on every rung, and none is required to.** White on a
#: noon sky is 1.16:1, which is the whole reason `tone` exists. What the palette owes
#: the author is an escape from every background the compiler can produce -- at least
#: one tone above this floor for every rung of every row -- and that is what is tested.
SEPARATION_FLOOR = 3.0


@dataclass(frozen=True, slots=True)
class _Fit:
    """One way of setting all the lettering of a panel.

    Attributes:
        everywhere: Whether a box with none of the usual places free is looked a place for all
            over the panel.
        breaks: Whether a box with no room for its best shaped text may break it otherwise.
        packed: Whether each box goes as near as it can to where reading starts.
        tight: Whether the margins come down to their floor.
        scale: What the type is, against the size the panel gives it.
    """

    everywhere: bool = False
    breaks: bool = False
    packed: bool = False
    tight: bool = False
    scale: float = 1.0

    def type(self, size: float) -> float:
        """A type size as this sets it, never brought under `SMALLEST_TYPE`.

        Example:
            >>> from scenet.solve.balloons import _Fit
            >>> [_Fit(scale=0.7).type(size) for size in (30.0, 21.0, 12.0)]
            [21.0, 15.75, 12.0]
        """
        return size if self.scale == 1.0 else max(size * self.scale, min(size, SMALLEST_TYPE))


#: How a panel's lettering is set, and what is given up, in order, when it does not fit: the
#: first way with room for all of it, in which it all reads well, is taken. What a
#: reader would miss least goes first -- the best line breaks, the best places, the margins --
#: and the size of the type last.
_FITS = (
    _Fit(),
    _Fit(everywhere=True),
    _Fit(everywhere=True, breaks=True),
    _Fit(everywhere=True, breaks=True, packed=True),
    _Fit(everywhere=True, breaks=True, tight=True),
    _Fit(everywhere=True, breaks=True, packed=True, tight=True),
    *(
        _Fit(everywhere=True, breaks=True, packed=packed, tight=True, scale=scale)
        for scale in (0.9, 0.8, 0.7)
        for packed in (False, True)
    ),
)


class _Reads(IntEnum):
    """How well a box, or a whole panel's lettering, reads where it is: the more, the better."""

    STRUCK = 0
    """A tail or a shout's spikes are drawn over somebody's words."""

    UNPOINTED = 1
    """All the words can be read, and a tail is too short to be seen."""

    WELL = 2


@dataclass(frozen=True, slots=True)
class Crowding:
    """What a panel's lettering gave up to fit: only what was given up is set.

    Attributes:
        rebroken: Whether a line is broken otherwise than in its best shape.
        packed: Whether the boxes are packed towards where reading starts.
        tightened: Whether the margins are less than they normally are.
        type_size: The size the type is set at, and the size it would have been, in panel
            units, when it is set smaller: the dialogue's, or the captions' where there is no
            dialogue.
        struck: Whether a tail or a shout's spikes are drawn over other words even so.
    """

    rebroken: bool = False
    packed: bool = False
    tightened: bool = False
    type_size: tuple[float, float] | None = None
    struck: bool = False


@dataclass(frozen=True, slots=True)
class TailRoute:
    """The pointer from balloon to mouth.

    A straight tail is correct almost always. `control` is set only when the direct
    route was obstructed and the tail had to bend around something.
    """

    start: Point
    end: Point
    control: Point | None = None

    @property
    def is_curved(self) -> bool:
        """Whether this tail had to bend around a face.

        Reported in :attr:`CompileResult.notes <scenet.pipeline.CompileResult.notes>`, since
        a curved tail is a sign the panel is crowded enough to be worth a second look.
        """
        return self.control is not None


@dataclass(frozen=True, slots=True)
class PlacedBalloon:
    """One balloon after placement, before it is reduced to a Core document.

    Attributes:
        id: Stable identifier, `b0`, `b1`, ... in script order.
        speaker: Actor id of whoever is talking.
        order: Position in reading order, counting from zero.
        kind: Which sort of balloon to draw.
        box: Where it ended up.
        block: The text, already broken into lines and measured.
        tail: The route from balloon to mouth -- or, for a speaker off panel, to the
            frame on their side.
        off_panel: The side of the frame an off-panel speaker is on, as resolved, or
            `None` for one who is drawn.
    """

    id: str
    speaker: str
    order: int
    kind: BalloonKind
    box: BBox
    block: TextBlock
    tail: TailRoute
    off_panel: Side | None = None


@dataclass(frozen=True, slots=True)
class PlacedCaption:
    """One caption after placement, before it is reduced to a Core document.

    Attributes:
        id: Stable identifier, `c0`, `c1`, ... in the order the captions appear.
        order: Position in the panel's reading order, which captions share with
            balloons -- so a caption between two lines of dialogue takes the number
            between theirs.
        kind: What the box is doing, which decides how it is set.
        box: Where it ended up.
        block: The text, already quoted where the kind calls for it, broken into lines
            and measured against the face it will be drawn in.
        fill: The value the box is filled with, resolved from the declared tone.
        ink: The value its lettering is drawn in, chosen against `fill` so the text
            reads on the box it sits in.
        speaker: Who is talking, for a `spoken` caption. They are off panel, so this
            is not an actor id and resolves to nobody in the cast.
        colour: The fill's twin in the panel's palette, or `""` when there is none.

    There is no tail, which is the reason this is not a fifth `BalloonKind`.
    """

    id: str
    order: int
    kind: CaptionKind
    box: BBox
    block: TextBlock
    fill: str = CAPTION_TONES[CaptionTone.PAPER]
    ink: str = CAPTION_INK
    speaker: str | None = None
    colour: str = ""


@dataclass(frozen=True, slots=True)
class ScriptLayout:
    """Everything in a panel that carries words, placed.

    Separate tuples rather than one merged sequence: they reduce to different Core
    types, and the thing that orders them -- `order` -- is on each. `crowding` is what the
    lettering gave up to fit, or `None` when it is set as it normally is.
    """

    captions: tuple[PlacedCaption, ...] = ()
    balloons: tuple[PlacedBalloon, ...] = ()
    effects: tuple[PlacedEffect, ...] = ()
    crowding: Crowding | None = None


def _hull_polygon(actor: Speaker) -> Polygon:
    return Polygon([(point.x, point.y) for point in actor.body])


def _candidate_positions(
    speaker: Speaker,
    size: tuple[float, float],
    panel: BBox,
    direction: Direction = Direction.LTR,
) -> list[BBox]:
    """Positions worth evaluating for a balloon of this size.

    A ring around the speaker's head, plus the four panel corners. The corners matter
    because a crowded panel often has room nowhere else, and a corner balloon with a
    long tail is a perfectly ordinary comics solution.

    The first candidate wins a tie, so their order is a tiebreak, and read right to left
    it is mirrored: candidate *i* is the mirror of candidate *i* read left to right. Of
    two places mirrored about the speaker, the one on the side reading starts from comes
    first: the speaker's left read left to right, their right read right to left.
    """
    width, height = size
    head = speaker.face
    reach = head.r + math.hypot(width, height) / 2
    rtl = direction is Direction.RTL
    candidates: list[BBox] = []

    for step in range(RING_DIRECTIONS):
        # Start at straight up and go anticlockwise, toward where reading starts --
        # clockwise, read right to left. Balloons above the speaker are the commonest and
        # are tried first, so that ties resolve upward; and of two places mirrored about
        # the speaker, which tie in a symmetric picture, the one on the reading-start side
        # comes first, as the corners below and the caption zones do.
        angle = -math.pi / 2 + 2 * math.pi * step / RING_DIRECTIONS
        for factor in RING_RADII:
            distance = reach * factor
            across = math.cos(angle) * distance
            centre_x = head.cx + across if rtl else head.cx - across
            centre_y = head.cy + math.sin(angle) * distance
            candidates.append(BBox(centre_x - width / 2, centre_y - height / 2, width, height))

    inset = min(panel.width, panel.height) * 0.02
    near, far = panel.x + inset, panel.right - inset - width
    first, second = (far, near) if rtl else (near, far)
    for corner_x, corner_y in (
        (first, panel.y + inset),
        (second, panel.y + inset),
        (first, panel.bottom - inset - height),
        (second, panel.bottom - inset - height),
    ):
        candidates.append(BBox(corner_x, corner_y, width, height))

    return candidates


def _caption_positions(
    size: tuple[float, float], panel: BBox, direction: Direction = Direction.LTR
) -> list[BBox]:
    """Positions worth evaluating for a caption of this size.

    One per :class:`PlacementZone <scenet.ir.PlacementZone>`, with the outer zones
    snapped flat against the panel edge rather than floated at the zone's centre.
    Derived from the enum rather than hand-listed, so a zone that becomes expressible
    in the language is a zone a caption can actually reach. Read right to left, each
    zone's place is tried in its mirror's turn, as the balloons' candidates are.
    """
    width, height = size
    inset = min(panel.width, panel.height) * 0.02
    across = {
        "left": panel.x + inset,
        "center": panel.x + (panel.width - width) / 2,
        "right": panel.right - inset - width,
    }
    down = {
        "top": panel.y + inset,
        "middle": panel.y + (panel.height - height) / 2,
        "bottom": panel.bottom - inset - height,
    }
    candidates: list[BBox] = []
    for zone in PlacementZone:
        vertical, horizontal = zone.value.split("_")
        if direction is Direction.RTL:
            horizontal = _MIRRORED[horizontal]
        candidates.append(BBox(across[horizontal], down[vertical], width, height))
    return candidates


def _spread_positions(
    size: tuple[float, float], panel: BBox, direction: Direction = Direction.LTR
) -> list[BBox]:
    """Places for a box of this size all over a panel, edge to edge, in reading order.

    For lettering that is packed: a crowded panel's free place is seldom one of the few a
    balloon is normally put in.

    Example:
        >>> from scenet.geom import BBox
        >>> from scenet.solve.balloons import _spread_positions
        >>> places = _spread_positions((20.0, 10.0), BBox(0.0, 0.0, 100.0, 50.0))
        >>> [(place.x, place.y) for place in (places[0], places[1], places[-1])]
        [(0.0, 0.0), (8.0, 0.0), (80.0, 40.0)]
    """
    width, height = size
    across, down = panel.width - width, panel.height - height
    if across < 0 or down < 0:
        return []
    steps = [step / SPREAD_STEPS for step in range(SPREAD_STEPS + 1)]
    return [
        BBox(
            panel.x + across * (1.0 - along if direction is Direction.RTL else along),
            panel.y + down * below,
            width,
            height,
        )
        for below in steps
        for along in steps
    ]


def _look_positions(
    size: tuple[float, float],
    room: BBox,
    placed: Sequence[BBox],
    gaps: Sequence[float],
    direction: Direction = Direction.LTR,
) -> Iterator[BBox]:
    """Places for a box of this size all over a room, those set against other boxes included.

    An even grid from edge to edge, then, on its lines, the places against each of the last
    boxes placed: beside it, over it and under it. A free place little larger than the box falls
    between the steps of any grid, and is most often there. `gaps` are the distances those
    places are tried at.

    Example:
        >>> from scenet.geom import BBox
        >>> from scenet.solve.balloons import _look_positions
        >>> room, other = BBox(0.0, 0.0, 100.0, 50.0), BBox(0.0, 0.0, 41.0, 13.0)
        >>> places = list(_look_positions((20.0, 10.0), room, [other], [2.0]))
        >>> any((place.x, place.y) == (43.0, 15.0) for place in places)
        True
    """
    width, height = size
    across, down = room.width - width, room.height - height
    if across < 0 or down < 0:
        return
    steps = [step / LOOK_STEPS for step in range(LOOK_STEPS + 1)]
    rtl = direction is Direction.RTL
    lefts = [room.x + across * (1.0 - step if rtl else step) for step in steps]
    tops = [room.y + down * step for step in steps]
    yield from (BBox(x, y, width, height) for y in tops for x in lefts)
    for other, gap in product(placed[-LOOK_BESIDE:], gaps):
        beside = (other.x - gap - width, other.right + gap)
        yield from (
            BBox(x, y, width, height) for y in tops for x in (reversed(beside) if rtl else beside)
        )
        yield from (
            BBox(x, y, width, height)
            for y in (other.y - gap - height, other.bottom + gap)
            for x in lefts
        )


def _blocks_gaze(candidate: BBox, actor: Speaker, reach: float) -> bool:
    """Whether a balloon stands in the line of sight.

    Kress and van Leeuwen's "vectors": a character's gaze is a real compositional line
    that carries the reader's eye. Covering it reads as an obstruction. A figure a
    picture draws declares no gaze, so it has none to block.
    """
    if actor.gaze.length == 0:
        return False
    origin = actor.eyes
    if origin is None:
        return False
    end = origin.translated(actor.gaze.dx * reach, actor.gaze.dy * reach)
    return _segment_hits_box(origin, end, candidate)


def _segment_hits_box(start: Point, end: Point, target: BBox) -> bool:
    """Sampled segment-box test.

    Sampling rather than exact clipping: this feeds a soft cost term, the segment is
    short, and an exact Liang-Barsky implementation would be more code than the
    approximation is worth.
    """
    if (
        max(start.x, end.x) < target.x
        or min(start.x, end.x) > target.right
        or max(start.y, end.y) < target.y
        or min(start.y, end.y) > target.bottom
    ):
        return False
    samples = 12
    for step in range(samples + 1):
        t = step / samples
        x = start.x + (end.x - start.x) * t
        y = start.y + (end.y - start.y) * t
        if target.x <= x <= target.right and target.y <= y <= target.bottom:
            return True
    return False


type _Shape = tuple[Point, ...]
"""The corners of a convex shape, in order."""


def _hits_box(shape: _Shape, target: BBox) -> bool:
    """Whether a convex shape and a box overlap, a touch not counting.

    Exact: two convex shapes are apart when some side of one of them has them on either side.

    Example:
        >>> from scenet.geom import BBox, Point
        >>> from scenet.solve.balloons import _hits_box
        >>> tail = (Point(1200, 40), Point(0, 50), Point(1200, 60))
        >>> _hits_box(tail, BBox(20, 30, 50, 40)), _hits_box(tail, BBox(20, 60, 50, 40))
        (True, False)
    """
    if (
        max(point.x for point in shape) <= target.x
        or min(point.x for point in shape) >= target.right
        or max(point.y for point in shape) <= target.y
        or min(point.y for point in shape) >= target.bottom
    ):
        return False
    corners = (
        (target.x, target.y),
        (target.right, target.y),
        (target.x, target.bottom),
        (target.right, target.bottom),
    )
    for one, other in pairwise((*shape, shape[0])):
        along, down = other.x - one.x, other.y - one.y
        if along == down == 0:
            continue  # Two corners in one, as at a tail's tip: no side to be apart by.
        sides = [along * (y - one.y) - down * (x - one.x) for x, y in corners]
        own = [along * (point.y - one.y) - down * (point.x - one.x) for point in shape]
        if max(sides) <= min(own) or min(sides) >= max(own):
            return False
    return True


def _tail_shapes(
    balloon: BBox, route: "TailRoute", *, kind: BalloonKind, em: float
) -> list[_Shape]:
    """What a balloon's tail is drawn over, as convex shapes.

    A straight tail is the triangle it is drawn as, a bent one a few straight pieces round it, and
    a thought's a square round each of its bubbles.
    """
    start, end = route.start, route.end
    if kind is BalloonKind.THOUGHT:
        centres = [
            (start.x + (end.x - start.x) * t, start.y + (end.y - start.y) * t, radius * em)
            for t, radius in TAIL_BUBBLES
        ]
        return [
            (Point(x - r, y - r), Point(x + r, y - r), Point(x + r, y + r), Point(x - r, y + r))
            for x, y, r in centres
        ]
    length = start.distance_to(end) or 1.0
    half = _half_base(balloon, em)
    across, down = -(end.y - start.y) / length * half, (end.x - start.x) / length * half
    left, right = start.translated(across, down), start.translated(-across, -down)
    if route.control is None:
        return [(left, end, right)]
    # Each piece goes round the curve: by the tangents on the side it bulges to, by the chord on
    # the other. Chords on both would cut the corner by a unit or two on a long tail.
    control = route.control
    bulges_left = (control.x - start.x) * across + (control.y - start.y) * down > 0
    outer, inner = (left, right) if bulges_left else (right, left)
    steps = [step / TAIL_PIECES for step in range(TAIL_PIECES + 1)]
    return [
        (
            _on_curve(outer, control, end, t, t),
            _on_curve(outer, control, end, t, u),
            _on_curve(outer, control, end, u, u),
            _on_curve(inner, control, end, u, u),
            _on_curve(inner, control, end, t, t),
        )
        for t, u in pairwise(steps)
    ]


def _half_base(balloon: BBox, em: float) -> float:
    """Half of how wide a balloon's tail is drawn where it leaves it."""
    return max(balloon.height * TAIL_BASE, em * TAIL_BASE_LEAST) / 2


def _on_curve(start: Point, control: Point, end: Point, t: float, u: float) -> Point:
    """Where the tangents of a quadratic curve at `t` and at `u` meet: its point there, for one."""
    first, last = (1 - t) * (1 - u), t * u
    between = 1 - first - last
    return Point(
        first * start.x + between * control.x + last * end.x,
        first * start.y + between * control.y + last * end.y,
    )


def _shows(route: "TailRoute", em: float) -> bool:
    """Whether a tail is long enough to be seen."""
    return route.start.distance_to(route.end) >= TAIL_SEEN * em


def _tail_cost(route: "TailRoute", em: float) -> float:
    """What a tail too short to be seen costs its balloon, the more the less there is of it."""
    length = route.start.distance_to(route.end) / em
    return W_TAIL_HIDDEN * max(0.0, 1.0 - length / TAIL_SEEN)


def _reading_order_allows(
    placed: Sequence[BBox], candidate: BBox, direction: Direction = Direction.LTR
) -> bool:
    """Whether `candidate` may be read after everything in `placed`.

    Read left to right, top to bottom, a balloon may sit below an earlier one, or to its
    right, but never both above *and* left of it. Read right to left, as manga are, it is
    the mirror: below, or to its left, but never above and right.

    Checked against **every** predecessor rather than only the immediately preceding
    balloon. The relation is not transitive: with balloons 0, 1, 2, it is entirely
    possible for 2 to be legal after 1 while sitting above and left of 0, and a reader
    following the page would then take them in the wrong order.
    """
    if direction is Direction.RTL:
        return all(
            candidate.y >= previous.y - READING_EPSILON
            or candidate.right <= previous.x + READING_EPSILON
            for previous in placed
        )
    return all(
        candidate.y >= previous.y - READING_EPSILON
        or candidate.x >= previous.right - READING_EPSILON
        for previous in placed
    )


@dataclass(frozen=True, slots=True)
class _Limits:
    """Where lettering may not go, beyond the panel's margined rectangle.

    Attributes:
        blocked: Areas drawn over the panel, such as insets.
        inside: The shape a box must lie within, for a panel that is not a rectangle.
        direction: Which way the panel is read, which every box is placed in order for.
        overhang: How far past the box, across and down, what is drawn of it reaches on each
            side: a shout's spikes, which the panel's edge may no more cut than its words.
    """

    blocked: tuple[BBox, ...] = ()
    inside: Polygon | None = None
    direction: Direction = Direction.LTR
    overhang: tuple[float, float] = (0.0, 0.0)

    def room(self, panel: BBox) -> BBox:
        """Where in a panel a box may be, for what is drawn of it to stay inside."""
        across, down = self.overhang
        return BBox(
            panel.x + across, panel.y + down, panel.width - 2 * across, panel.height - 2 * down
        )

    def drawn(self, candidate: BBox) -> BBox:
        """What the drawing of a box covers: the box and its overhang."""
        across, down = self.overhang
        return BBox(
            candidate.x - across,
            candidate.y - down,
            candidate.width + 2 * across,
            candidate.height + 2 * down,
        )

    def allow(self, candidate: BBox) -> bool:
        """Whether a box clears every blocked area and lies inside the shape."""
        if any(candidate.overlap_area(area) > 0 for area in self.blocked):
            return False
        return self.inside is None or self.inside.contains(
            box(candidate.x, candidate.y, candidate.right, candidate.bottom)
        )


_NO_LIMITS = _Limits()


def _is_legal(
    candidate: BBox,
    actors: Mapping[str, Speaker],
    panel: BBox,
    placed: list[BBox],
    limits: _Limits = _NO_LIMITS,
    *,
    bystanders: Bystanders = NOBODY,
) -> bool:
    """The hard rules, which apply to anything carrying words.

    A box over a face is never acceptable whatever else it has going for it -- a cast
    member's or a bystander's -- a box outside the panel is not a box, two overlapping
    boxes make both unreadable, and a box under something drawn over the panel -- an
    inset -- cannot be read at all, and nor can one cut off by a slanted edge.
    """
    if not panel.contains(candidate):
        return False
    if any(candidate.intersects_circle(actor.face) for actor in actors.values()):
        return False
    if any(candidate.intersects_circle(face) for face in bystanders.faces):
        return False
    if any(candidate.overlap_area(existing) > 0 for existing in placed):
        return False
    # Last, for what it takes: the panel's own shape is asked.
    return limits.allow(candidate)


def _overhang_cost(
    candidate: BBox,
    actors: Mapping[str, Speaker],
    panel: BBox,
    placed: list[BBox],
    limits: _Limits,
    *,
    bystanders: Bystanders,
) -> float:
    """What it costs to put a shout where its spikes, and not its box, break a hard rule.

    More than everything else together, so it happens only where no place is free of it: a
    spike cut by the panel's edge is a blemish, and refusing the panel over one is worse.
    """
    if limits.overhang == (0.0, 0.0):
        return 0.0
    drawn = limits.drawn(candidate)
    return 0.0 if _is_legal(drawn, actors, panel, placed, limits, bystanders=bystanders) else W_CUT


def _occlusion_cost(
    candidate: BBox,
    hulls: Mapping[str, Polygon],
    forgive: str | None,
    bystanders: Sequence[Polygon] = (),
) -> float:
    """How much silhouette this box covers, normalised by its own area.

    `forgive` names an actor whose silhouette is half-weighted -- a balloon resting on
    its own speaker's shoulder reads naturally in a way that covering a bystander does
    not. A caption has no speaker, so it forgives nobody. `bystanders` are the bodies of
    figures a picture draws and nobody cast: nobody speaks from them, so covering them is
    never forgiven.
    """
    area = max(candidate.area, 1.0)
    shape = box(candidate.x, candidate.y, candidate.right, candidate.bottom)
    cost = 0.0
    for actor_id, hull in hulls.items():
        overlap = shape.intersection(hull).area
        if overlap:
            weight = 0.5 if actor_id == forgive else 1.0
            cost += W_OCCLUSION * weight * overlap / area
    for body in bystanders:
        overlap = shape.intersection(body).area
        if overlap:
            cost += W_OCCLUSION * overlap / area
    return cost


def _shares_over(candidates: Sequence[BBox], bodies: Sequence[Polygon]) -> list[float]:
    """The share of each box's own area that lies over these bodies, each counted whole.

    Every box against one body at a time, in one call: hundreds of places are asked about.

    Example:
        >>> from shapely.geometry import box
        >>> from scenet.geom import BBox
        >>> from scenet.solve.balloons import _shares_over
        >>> _shares_over([BBox(0, 0, 10, 10), BBox(5, 0, 10, 10)], [box(0, 0, 10, 20)])
        [1.0, 0.5]
    """
    boxes = rectangles(
        [candidate.x for candidate in candidates],
        [candidate.y for candidate in candidates],
        [candidate.right for candidate in candidates],
        [candidate.bottom for candidate in candidates],
    )
    shares = [0.0] * len(candidates)
    for body in bodies:
        for index, overlap in enumerate(area(intersection(boxes, body)).tolist()):
            shares[index] += overlap / max(candidates[index].area, 1.0)
    return shares


def _mass_polygons(backdrop: ResolvedBackdrop | None) -> list[tuple[Polygon, float]]:
    """The backdrop as weighted shapes, built once per panel rather than per candidate.

    Returns:
        Each mass as a `shapely` polygon paired with what covering it costs.
    """
    if backdrop is None:
        return []
    return [
        (Polygon([(point.x, point.y) for point in polygon]), PLANE_OCCLUSION_WEIGHT[plane])
        for polygon, plane in backdrop.occluders()
    ]


def _mass_cost(candidate: BBox, masses: Sequence[tuple[Polygon, float]]) -> float:
    """How much backdrop this box covers, weighted by how near that backdrop is.

    The counterpart of `_occlusion_cost` for scenery. It never makes a position
    illegal -- a balloon over a sky is not a fault, it is the ordinary case -- so this
    only ever nudges a choice between candidates that are all legal.
    """
    if not masses:
        return 0.0
    area = max(candidate.area, 1.0)
    shape = box(candidate.x, candidate.y, candidate.right, candidate.bottom)
    cost = 0.0
    for polygon, weight in masses:
        overlap = shape.intersection(polygon).area
        if overlap:
            cost += W_MASS_OCCLUSION * weight * overlap / area
    return cost


def _emanata_shapes(zones: Mapping[str, Sequence[Sequence[Point]]]) -> list[BaseGeometry]:
    """Each actor's emanata as one shape, built once per panel rather than per candidate.

    The zones of one actor are merged first, so a box over the place where an actor's
    plewds and squeans overlap pays for that ground once rather than twice. Sorted by
    actor id, because summing in a different order can change the last bit of a float.
    """
    shapes: list[BaseGeometry] = []
    for actor_id in sorted(zones):
        polygons = [Polygon([(point.x, point.y) for point in zone]) for zone in zones[actor_id]]
        if polygons:
            shapes.append(unary_union(polygons))
    return shapes


def _keep_out_shape(regions: Sequence[Sequence[Point]]) -> BaseGeometry:
    """A picture's keep-out regions as one shape, so ground two of them share is paid once.

    Built once per panel. Each region is a simple polygon -- the artwork contract refuses
    any other -- in panel units.
    """
    return unary_union([Polygon([(point.x, point.y) for point in region]) for region in regions])


def _emanata_cost(candidate: BBox, shapes: Sequence[BaseGeometry]) -> float:
    """How much of anyone's emanata this box covers, normalised by its own area.

    Normalised exactly as `_occlusion_cost` is, so the two weights mean the same kind
    of thing. With no marks in the panel there are no shapes and the cost is exactly
    zero, which is what keeps every panel without marks laid out as it was before they
    existed.
    """
    if not shapes:
        return 0.0
    area = max(candidate.area, 1.0)
    shape = box(candidate.x, candidate.y, candidate.right, candidate.bottom)
    cost = 0.0
    for zone in shapes:
        overlap = shape.intersection(zone).area
        if overlap:
            cost += W_EMANATA_OCCLUSION * overlap / area
    return cost


def _edge_slack(candidate: BBox, panel: BBox) -> float:
    """Distance from the box to the nearest panel edge."""
    return min(
        candidate.x - panel.x,
        candidate.y - panel.y,
        panel.right - candidate.right,
        panel.bottom - candidate.bottom,
    )


def _score(
    candidate: BBox,
    *,
    speaker: Speaker,
    speaker_id: str,
    actors: Mapping[str, Speaker],
    hulls: Mapping[str, Polygon],
    panel: BBox,
    prefer: PlacementZone | None,
    placed: list[BBox],
    masses: Sequence[tuple[Polygon, float]],
    emanata: Sequence[BaseGeometry] = (),
    limits: _Limits = _NO_LIMITS,
    bystanders: Bystanders = NOBODY,
) -> float:
    """Cost of putting a balloon here. Lower is better; infinity means illegal.

    `speaker_id` is the actor id the cast and `hulls` are keyed by -- never the puppet's
    name, which is another namespace: `ALICE: {reference: alice}` is spoken by `ALICE`.
    """
    if not _is_legal(candidate, actors, panel, placed, limits, bystanders=bystanders):
        return math.inf

    cost = _occlusion_cost(candidate, hulls, speaker_id, bystanders.bodies) + _mass_cost(
        candidate, masses
    )
    cost += _emanata_cost(candidate, emanata)
    cost += _overhang_cost(candidate, actors, panel, placed, limits, bystanders=bystanders)

    diagonal = math.hypot(panel.width, panel.height)
    cost += W_MOUTH_DISTANCE * (candidate.centre.distance_to(speaker.mouth) / diagonal)

    if prefer is not None:
        across, down = prefer.fractions
        target = Point(panel.x + panel.width * across, panel.y + panel.height * down)
        cost += W_PREFERRED_ZONE * (candidate.centre.distance_to(target) / diagonal)

    reach = speaker.face.r * GAZE_REACH_FACTOR
    for actor in actors.values():
        if _blocks_gaze(candidate, actor, reach):
            cost += W_GAZE_BLOCKING

    cost += W_EDGE * max(0.0, 1.0 - _edge_slack(candidate, panel) / (diagonal * 0.05))

    return cost


def _score_caption(
    candidate: BBox,
    *,
    actors: Mapping[str, Speaker],
    hulls: Mapping[str, Polygon],
    panel: BBox,
    prefer: PlacementZone,
    placed: list[BBox],
    masses: Sequence[tuple[Polygon, float]],
    emanata: Sequence[BaseGeometry] = (),
    limits: _Limits = _NO_LIMITS,
    bystanders: Bystanders = NOBODY,
) -> float:
    """Cost of putting a caption here. Lower is better; infinity means illegal.

    The same hard rules as a balloon, and two differences in the soft ones. There is
    no mouth to stay near, because a caption has no speaker in the panel. And the edge
    term is reversed: a balloon floating against the frame looks stranded, while a
    caption tucked into the corner is doing what a caption is for.
    """
    if not _is_legal(candidate, actors, panel, placed, limits, bystanders=bystanders):
        return math.inf

    cost = _occlusion_cost(candidate, hulls, None, bystanders.bodies) + _mass_cost(
        candidate, masses
    )
    cost += _emanata_cost(candidate, emanata)
    cost += _overhang_cost(candidate, actors, panel, placed, limits, bystanders=bystanders)

    diagonal = math.hypot(panel.width, panel.height)
    across, down = prefer.fractions
    target = Point(panel.x + panel.width * across, panel.y + panel.height * down)
    cost += W_PREFERRED_ZONE * (candidate.centre.distance_to(target) / diagonal)

    # Reach is taken from the largest face in the panel rather than a speaker's, since
    # a caption has none. It is the conservative choice: the longest sight line any
    # character in this panel has.
    reach = max((actor.face.r for actor in actors.values()), default=0.0) * GAZE_REACH_FACTOR
    for actor in actors.values():
        if _blocks_gaze(candidate, actor, reach):
            cost += W_GAZE_BLOCKING

    cost += W_CAPTION_EDGE * min(1.0, _edge_slack(candidate, panel) / (diagonal * 0.05))

    return cost


def _stop_at_face(start: Point, mouth: Point, face: Circle | None) -> Point:
    """Trim a tail so it stops on the face outline instead of inside the head.

    The mouth anchor sits well within the face circle, so a tail drawn all the way to
    it stabs through the middle of the head -- correct by the numbers and obviously
    wrong on the page. Letterers stop the tip at the outline, aimed at the mouth. This
    finds where the tail crosses that outline and ends there.
    """
    if face is None or not face.contains_point(mouth):
        return mouth

    dx, dy = mouth.x - start.x, mouth.y - start.y
    a = dx * dx + dy * dy
    if a == 0:
        return mouth
    fx, fy = start.x - face.cx, start.y - face.cy
    b = 2 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - face.r * face.r
    discriminant = b * b - 4 * a * c
    if discriminant < 0:
        return mouth

    root = math.sqrt(discriminant)
    # The first crossing along the segment is where the tail meets the outline.
    for t in sorted(((-b - root) / (2 * a), (-b + root) / (2 * a))):
        if 0.0 <= t <= 1.0:
            return Point(start.x + dx * t, start.y + dy * t)
    return mouth


def route_tail(
    balloon: BBox,
    mouth: Point,
    obstacles: list[Circle],
    speaker_face: Circle | None = None,
    *,
    frame: "_Frame | None" = None,
    em: float = 0.0,
) -> TailRoute:
    """Route a tail from the balloon toward the speaker's mouth.

    Straight is right almost always, so it is tried first. Only when the direct line
    crosses another character's face does the tail bend, and then via a single control
    point chosen from a handful of lateral offsets: the first that clears the faces and
    stays in `frame`, since a tail that loops out of the panel is drawn as two ends.
    `em` is the type size, which a small balloon's tail takes its width from.

    Grid pathfinding is deliberately not used here. A tail is a short tapered stroke,
    and A-star produces a jointed path that looks nothing like one drawn by hand.
    """
    start = _rim_point(balloon, mouth)
    tip = _stop_at_face(start, mouth, speaker_face)
    if not any(segment_intersects_circle(start, tip, circle) for circle in obstacles):
        return TailRoute(start=start, end=tip)
    mouth = tip

    midpoint = Point((start.x + mouth.x) / 2, (start.y + mouth.y) / 2)
    dx, dy = mouth.x - start.x, mouth.y - start.y
    length = math.hypot(dx, dy) or 1.0
    normal_x, normal_y = -dy / length, dx / length
    half = _half_base(balloon, em)

    for magnitude in (0.35, 0.7, 1.1, 1.6):
        for sign in (1.0, -1.0):
            offset = length * magnitude * sign
            control = midpoint.translated(normal_x * offset, normal_y * offset)
            if frame is not None and not frame.holds(start, control, mouth, half):
                continue
            if not _curve_hits(start, control, mouth, obstacles):
                return TailRoute(start=start, end=mouth, control=control)

    # Nothing clears the obstacle. A straight tail that clips a face is still better
    # than no tail at all, since a balloon with no pointer has no attributed speaker.
    return TailRoute(start=start, end=mouth)


def _curve_hits(start: Point, control: Point, end: Point, obstacles: list[Circle]) -> bool:
    samples = 16
    previous = start
    for step in range(1, samples + 1):
        t = step / samples
        inverse = 1 - t
        x = inverse * inverse * start.x + 2 * inverse * t * control.x + t * t * end.x
        y = inverse * inverse * start.y + 2 * inverse * t * control.y + t * t * end.y
        current = Point(x, y)
        if any(segment_intersects_circle(previous, current, circle) for circle in obstacles):
            return True
        previous = current
    return False


def _rim_point(balloon: BBox, toward: Point) -> Point:
    """Where a tail leaves the balloon outline, heading toward a point."""
    centre = balloon.centre
    dx, dy = toward.x - centre.x, toward.y - centre.y
    if dx == 0 and dy == 0:
        return centre
    # Scale the direction until it meets the box edge.
    scale_x = (balloon.width / 2) / abs(dx) if dx else math.inf
    scale_y = (balloon.height / 2) / abs(dy) if dy else math.inf
    scale = min(scale_x, scale_y)
    return centre.translated(dx * scale, dy * scale)


def letter_tone(fill: str) -> str:
    """What a caption filled with this value is lettered in.

    Ink over a pale box, paper over a dark one, chosen by contrast rather than by a
    threshold on the tone -- the same rule and the same reason as falling rain in
    `solve/backdrop.py`, where a white streak is invisible against noon and a black one
    against midnight. Inkers flip the same way.

    Resolved here rather than in the emitter because which mark reads is a fact about
    the panel, not a rendering preference: the emitter must not be able to draw a box in
    a value the solver did not choose.

    Args:
        fill: The `#rrggbb` the box is filled with.

    Returns:
        The value the lettering is drawn in.

    Example:
        >>> from scenet.solve.balloons import letter_tone
        >>> letter_tone("#ffffff"), letter_tone("#090909")
        ('#111111', '#ffffff')
    """
    if contrast_ratio(CAPTION_INK, fill) >= contrast_ratio(CAPTION_PAPER, fill):
        return CAPTION_INK
    return CAPTION_PAPER


def caption_colour(tone: CaptionTone, palette: Palette) -> str:
    """What a caption's box is drawn in, in a palette, beside the value it is filled with.

    The value and the lettering are decided on the grey, whatever the palette; this
    only says what that grey looks like when the palette has colour.

    Args:
        tone: The tone the caption declares.
        palette: What the panel is drawn in.

    Returns:
        The tone's `#rrggbb` twin, or `""` when there is none: in `mono`, and for every tone
        but `warm`.

    Example:
        >>> from scenet import CaptionTone, Palette
        >>> from scenet.solve.balloons import caption_colour
        >>> caption_colour(CaptionTone.WARM, Palette.TINTED)
        '#fef0a1'
        >>> caption_colour(CaptionTone.WARM, Palette.MONO)
        ''
    """
    if palette is Palette.MONO:
        return ""
    return CAPTION_COLOURS.get(tone, "")


def place_script(
    events: Sequence[ScriptEvent],
    speakers: Mapping[str, Speaker],
    panel: BBox,
    *,
    bystanders: Sequence[Speaker] = (),
    keep_out: Sequence[Sequence[Point]] = (),
    metrics: FontMetrics | None = None,
    italic_metrics: FontMetrics | None = None,
    typeface: Typeface | None = None,
    font_size: float | None = None,
    type_size: float | None = None,
    lettering_height: float | None = None,
    backdrop: ResolvedBackdrop | None = None,
    emanata: Mapping[str, Sequence[Sequence[Point]]] | None = None,
    exclusions: Sequence[BBox] = (),
    inside: Sequence[tuple[float, float]] | None = None,
    bounds: BBox | None = None,
    outline: Sequence[tuple[float, float]] | None = None,
    direction: Direction = Direction.LTR,
    palette: Palette = Palette.MONO,
) -> ScriptLayout:
    """Place every sound effect, then every balloon and caption in script order.

    Greedy rather than jointly optimised: each box is placed against those already
    down, which is exactly how reading order works -- a box constrains its successor,
    never its predecessor. That makes the greedy pass the natural formulation rather
    than a compromise.

    One pass over the whole script, not captions and then balloons. The two share the
    list of boxes already placed, so a caption written between two lines of dialogue
    is read between them.

    Args:
        events: The panel's script, in reading order.
        speakers: Everybody in the cast who is drawn, keyed by actor id, as lettering
            sees them: posed puppets, or figures a picture draws.
        panel: The rectangle to compose within, margins already applied.
        bystanders: Figures a picture draws that nobody cast. Their faces are as
            forbidden as a speaker's, and their bodies cost as much, never forgiven.
        keep_out: Regions of a picture lettering should stay off. A soft cost, at the
            weight of emanata, and never an exclusion.
        metrics: Font to measure roman lettering against, in place of the family's.
        italic_metrics: Font to measure italic captions against, in place of the
            family's.
        typeface: The lettering family, emphasis face included. Defaults to the shipped
            one; `metrics` and `italic_metrics` replace single faces of it.
        font_size: Override for every type size, dialogue and captions alike, in panel
            units. For tests that want one size throughout.
        type_size: The dialogue size the author set with `lettering.size`, in panel
            units. Captions keep their proportion to it. Takes the place of
            `lettering_height`, which only matters when no size was set.
        lettering_height: The height type sizes are a fraction of, in place of the
            frame's own, taken as it is. A page passes one value to every panel on it, so a
            short panel and a tall one letter alike. Left out, the frame's own height
            within the limits of `type_height`, so the default is always a printable size.
        backdrop: The resolved setting, if the panel has one. Its masses are a soft
            cost, never an exclusion: a balloon over a sky is the ordinary case.
        emanata: Actor id to the zones of the marks drawn around them. Also a soft
            cost, and a heavier one than a body, but never an exclusion.
        exclusions: Areas that are drawn over, such as an inset: as hard as a face, since
            words under them could not be read. They take no part in reading order.
        inside: The shape every box must lie within, when the panel is not a rectangle,
            margins already applied -- as `panel` has them. A box must also lie within
            `panel`; candidates are still generated in it.
        bounds: The panel's own rectangle, margins not applied: the frame an off-panel
            speaker's tail ends on. Defaults to `panel`.
        outline: The panel's own outline when it is not a rectangle, margins not
            applied, which that tail ends on instead.
        direction: Which way the panel is read. It decides the reading order and every
            tiebreak reading decides, and nothing about the picture.
        palette: What the panel is drawn in. It decides no position and no lettering, only
            the colour a caption's box has beside its value; see `caption_colour`.

    Returns:
        Everything that carries words, placed.

    Raises:
        BalloonPlacementError: Some box had no legal position anywhere in the panel.
        SfxPlacementError: Some sound effect had no legal position anywhere in the panel.
    """
    if not events:
        return ScriptLayout()

    reference = lettering_height if lettering_height is not None else type_height(panel.height)
    if font_size is not None:
        size = caption_size = font_size
    elif type_size is not None:
        size = type_size
        caption_size = type_size * CAPTION_FONT_SIZE_FRACTION / FONT_SIZE_FRACTION
    else:
        size = reference * FONT_SIZE_FRACTION
        caption_size = reference * CAPTION_FONT_SIZE_FRACTION
    family = typeface or Typeface()
    if metrics is not None:
        family = replace(family, regular=metrics)
    if italic_metrics is not None:
        family = replace(family, italic=italic_metrics)
    hulls = {
        actor_id: _hull_polygon(speaker) for actor_id, speaker in speakers.items() if speaker.body
    }
    others = Bystanders.of(bystanders)
    masses = _mass_polygons(backdrop)
    marks = _emanata_shapes(emanata or {})
    # A keep-out is ground as emanata are, and paid for at their weight: a picture's
    # region a balloon may still cover when nothing else is free.
    if keep_out:
        marks.append(_keep_out_shape(keep_out))

    scene = _Scene(
        events=events,
        speakers=speakers,
        bystanders=others,
        hulls=hulls,
        panel=panel,
        frame=_Frame(bounds or panel, outline),
        typeface=family,
        shapes=Shapes(family),
        masses=masses,
        marks=marks,
        limits=_Limits(
            blocked=tuple(exclusions),
            inside=Polygon(inside) if inside is not None else None,
            direction=direction,
        ),
        palette=palette,
    )
    # A size somebody asked for is what they get, so only a size that follows the panel gives
    # way to it.
    asked = font_size is not None or type_size is not None
    return _fit_in(scene, size=size, caption_size=caption_size, may_shrink=not asked)


def _fit_in(scene: "_Scene", *, size: float, caption_size: float, may_shrink: bool) -> ScriptLayout:
    """Set a panel's lettering as it normally is, or, when it does not fit, giving up least.

    Args:
        scene: What there is to place, and where.
        size: The dialogue type size.
        caption_size: The captions'.
        may_shrink: Whether the type may be set smaller than that.

    Returns:
        The lettering set in the first of `_FITS` in which all of it fits and reads well; or
        else in the first in which no words are struck out; or else in the first in which it
        fits, which then says that some are.

    Raises:
        BalloonPlacementError: It fits in none of them, for want of room for a box.
        SfxPlacementError: The same, for a sound effect.
    """
    refused: list[BalloonPlacementError | SfxPlacementError] = []
    fitted: ScriptLayout | None = None
    reads: _Reads | None = None
    for fit in _FITS:
        if fit.scale != 1.0 and not may_shrink:
            break
        try:
            laid_out = _lay_out(scene, fit, size=size, caption_size=caption_size, better_than=reads)
        except (BalloonPlacementError, SfxPlacementError) as error:
            refused.append(error)
            continue
        if laid_out is None:
            continue
        fitted, reads = laid_out
        if reads is _Reads.WELL:
            return fitted
        # Smaller type is for lettering with no room, or with words drawn over: small words can
        # be read, and struck out words cannot. A panel that fits at its own size with only a
        # tail too short to see keeps that size.
        if fit.scale == 1.0 and reads is not _Reads.STRUCK:
            may_shrink = False
    if fitted is None:
        raise refused[0]
    return fitted


@dataclass(frozen=True, slots=True)
class _Scene:
    """What lettering is placed in and what is to be placed: the same however it is set."""

    events: Sequence[ScriptEvent]
    speakers: Mapping[str, Speaker]
    bystanders: Bystanders
    hulls: Mapping[str, Polygon]
    panel: BBox
    frame: "_Frame"
    typeface: Typeface
    shapes: Shapes
    masses: Sequence[tuple[Polygon, float]]
    marks: Sequence[BaseGeometry]
    limits: _Limits
    palette: Palette


@dataclass(slots=True)
class _Down:
    """The lettering already placed, in reading order.

    Attributes:
        boxes: Each balloon's and caption's box.
        drawn: What is drawn of each, a shout's spikes included.
        tails: What each balloon's tail is drawn over.
        voices: Who speaks each, `None` for a caption.
    """

    boxes: list[BBox] = field(default_factory=list)
    drawn: list[BBox] = field(default_factory=list)
    voices: list[str | None] = field(default_factory=list)
    tails: list[_Shape] = field(default_factory=list)

    def add(
        self,
        placed: BBox,
        drawn: BBox,
        tail: Sequence[_Shape] = (),
        voice: str | None = None,
    ) -> None:
        """Put a box down."""
        self.boxes.append(placed)
        self.drawn.append(drawn)
        self.voices.append(voice)
        self.tails.extend(tail)

    def meets(self, drawn: BBox) -> bool:
        """Whether the spikes of a shout drawn here would lie over another's."""
        return any(drawn.overlap_area(other) > 0 for other in self.drawn)

    def struck_by(self, placed: BBox, drawn: BBox, tail: Sequence[_Shape] = ()) -> bool:
        """Whether a box put here is drawn over the words of any of it, or it over the box's.

        Two shouts whose spikes meet strike out no word: `meets` says so.
        """
        return (
            any(drawn.overlap_area(other) > 0 for other in self.boxes)
            or any(placed.overlap_area(other) > 0 for other in self.drawn)
            or any(_hits_box(shape, placed) for shape in self.tails)
            or any(_hits_box(shape, other) for shape in tail for other in self.boxes)
        )


def _lay_out(
    scene: _Scene,
    fit: _Fit,
    *,
    size: float,
    caption_size: float,
    better_than: _Reads | None = None,
) -> tuple[ScriptLayout, _Reads] | None:
    """Place a whole panel's lettering, set one way.

    Args:
        scene: What there is to place, and where.
        fit: How it is set.
        size: The dialogue type size the panel gives, which `fit` may set smaller.
        caption_size: The captions'.
        better_than: How well it reads set another way, when it could be.

    Returns:
        Everything that carries words, placed, and how well it reads; or `None` as soon as
        that is no better than `better_than`.

    Raises:
        BalloonPlacementError: Some box had no legal position, set this way.
        SfxPlacementError: Some sound effect had no legal position.
    """
    events = scene.events
    # Sound effects first: they are part of the picture, which lettering is placed over.
    # They are exempt from the geometric reading-order rule -- a sound sits where the
    # sound is -- but keep their number in the one sequence. Once down, each one's
    # footprint is ground a balloon or caption pays to cover, as it pays for emanata, and
    # is never forbidden to; with no effects the list is exactly the emanata it was.
    effects = place_effects(
        [(order, event) for order, event in enumerate(events) if isinstance(event, SfxEvent)],
        actors=scene.speakers,
        hulls=scene.hulls,
        panel=scene.panel,
        dialogue_size=fit.type(size),
        typeface=scene.typeface,
        marks=scene.marks,
        blocked=scene.limits.blocked,
        inside=scene.limits.inside,
        bystanders=scene.bystanders,
    )
    scene = replace(scene, marks=[*scene.marks, *(effect.zone for effect in effects)])

    lettered_events = [
        (order, event) for order, event in enumerate(events) if not isinstance(event, SfxEvent)
    ]
    ahead = 1 < len(lettered_events) <= LOOK_AHEAD and not fit.packed
    laid = _Laid()
    for index, (order, event) in enumerate(lettered_events):
        last = index == len(lettered_events) - 1
        put = _put(
            scene,
            fit,
            event,
            order,
            laid,
            size=size,
            caption_size=caption_size,
            options=LOOK_OTHERS if ahead and not last else 0,
        )
        if ahead and put.found[-1].place.others:
            put = _with_the_rest(
                scene,
                fit,
                (put, laid),
                lettered_events[index:],
                size=size,
                caption_size=caption_size,
            )
        laid = put
        if better_than is not None and laid.found[-1].reads <= better_than:
            return None
    captions, balloons, found = laid.captions, laid.balloons, laid.found

    reads = min((how.reads for how in found), default=_Reads.WELL)
    normal = size if balloons or not captions else caption_size
    crowding = Crowding(
        rebroken=any(how.rebroken for how in found),
        # A panel of sound effects alone has no box to pack and no margin to lessen.
        packed=fit.packed and bool(found),
        tightened=fit.tight and bool(found),
        type_size=(fit.type(normal), normal) if fit.type(normal) < normal else None,
        struck=reads is _Reads.STRUCK,
    )
    given_up = crowding if crowding != Crowding() else None
    return ScriptLayout(tuple(captions), tuple(balloons), effects, given_up), reads


@dataclass(slots=True)
class _Laid:
    """The captions and balloons of a panel placed so far.

    Attributes:
        captions: The captions.
        balloons: The balloons.
        found: How each of them was set, in reading order.
        down: What they take up.
    """

    captions: list[PlacedCaption] = field(default_factory=list)
    balloons: list[PlacedBalloon] = field(default_factory=list)
    found: list["_Set"] = field(default_factory=list)
    down: _Down = field(default_factory=_Down)

    def copy(self) -> "_Laid":
        """The same, to add to without changing this one."""
        down = self.down
        return _Laid(
            [*self.captions],
            [*self.balloons],
            [*self.found],
            _Down([*down.boxes], [*down.drawn], [*down.voices], [*down.tails]),
        )

    @property
    def cost(self) -> float:
        """What all of it costs where it is."""
        return sum(how.place.cost for how in self.found)


def _put(
    scene: _Scene,
    fit: _Fit,
    event: CaptionEvent | SayEvent,
    order: int,
    laid: _Laid,
    *,
    size: float,
    caption_size: float,
    at: "_Set | None" = None,
    options: int = 0,
) -> _Laid:
    """The lettering placed so far and one box more: at its best place, or as it is told.

    `options` is how many other places to look for, for a balloon that is moved off somebody.

    Raises:
        BalloonPlacementError: It had no legal position.
    """
    laid = laid.copy()
    if isinstance(event, CaptionEvent):
        caption, how = _place_caption(
            scene,
            fit,
            event,
            identifier=f"c{len(laid.captions)}",
            order=order,
            down=laid.down,
            font_size=fit.type(caption_size),
        )
        laid.captions.append(caption)
        laid.down.add(caption.box, caption.box)
    else:
        lettering = _Lettering.of(event, size, fit)
        identifier = f"b{len(laid.balloons)}"
        if event.off_panel is False:
            balloon, how = _place_balloon(
                scene,
                fit,
                event,
                identifier=identifier,
                order=order,
                down=laid.down,
                lettering=lettering,
                at=at,
                options=options,
            )
        else:
            balloon, how = _place_off_panel(
                scene,
                fit,
                event,
                identifier=identifier,
                order=order,
                down=laid.down,
                lettering=lettering,
            )
        laid.balloons.append(balloon)
        overhang = lettering.overhang((balloon.box.width, balloon.box.height))
        drawn = _Limits(overhang=overhang).drawn(balloon.box)
        tail = _tail_shapes(balloon.box, balloon.tail, kind=event.kind, em=lettering.font_size)
        laid.down.add(balloon.box, drawn, tail, event.by)
    laid.found.append(how)
    return laid


def _with_the_rest(
    scene: _Scene,
    fit: _Fit,
    placed: tuple[_Laid, _Laid],
    events: Sequence[tuple[int, CaptionEvent | SayEvent]],
    *,
    size: float,
    caption_size: float,
) -> _Laid:
    """A balloon moved off somebody, put where the panel as a whole is the better for it.

    The best place for it may be the one the next line needed. So the rest of the script is
    placed after each of the places it could go, the usual one it was moved from included, and
    the cheapest panel says which.

    Args:
        scene: What there is to place, and where.
        fit: How it is set.
        placed: The lettering with the balloon at its best place, and without it.
        events: The balloon's line and those after it, with their places in the script.
        size: The dialogue type size.
        caption_size: The captions'.

    Returns:
        The lettering with the balloon placed, and nothing after it.
    """
    best, before = placed
    (order, event), *rest = events
    if not rest:
        return best

    how = best.found[-1]
    tried = [best]
    for other in how.place.others:
        at = replace(how, place=other)
        tried.append(
            _put(scene, fit, event, order, before, size=size, caption_size=caption_size, at=at)
        )

    def whole_cost(laid: _Laid, least: float) -> float:
        """What the panel costs with the rest placed after this, infinite when it cannot be."""
        try:
            for later, line in rest:
                # No cost is less than nothing, so what is dearer by now stays dearer.
                if beaten(laid.cost, least):
                    return math.inf
                laid = _put(scene, fit, line, later, laid, size=size, caption_size=caption_size)
        except BalloonPlacementError:
            return math.inf
        return laid.cost

    def with_their_costs() -> Iterator[tuple[_Laid, float]]:
        least = math.inf
        for start in tried:
            total = whole_cost(start, least)
            least = min(least, total)
            yield start, total

    return cheapest(with_their_costs()) or best


@dataclass(frozen=True, slots=True)
class _Place:
    """Where a box may go.

    Attributes:
        box: The box, there.
        clear: Whether it strikes out no words already placed, and nothing strikes out its.
        cost: What it costs there.
        others: Other places worth trying, for a balloon that was moved off somebody.
    """

    box: BBox
    clear: bool
    cost: float
    others: tuple["_Place", ...] = ()


@dataclass(frozen=True, slots=True)
class _Set:
    """A text set in a place that is free.

    Attributes:
        block: The text, broken into lines.
        place: Where its box goes.
        rebroken: Whether it is broken otherwise than in its best shape.
        reads: How well it can be read there.
    """

    block: TextBlock
    place: _Place
    rebroken: bool
    reads: _Reads


def _unstruck(place: _Place) -> _Reads:
    """How well a box with no tail to see reads in a place."""
    return _Reads.WELL if place.clear else _Reads.STRUCK


def _set_where_it_fits(
    text: Styled,
    font_size: float,
    shapes: Shapes,
    fit: _Fit,
    find: Callable[[TextBlock], _Place | None],
    *,
    judge: Callable[[_Place], _Reads],
) -> _Set | None:
    """The best shaped setting of a text that has somewhere to go, and where.

    Args:
        text: The words.
        font_size: Their type size.
        shapes: What the panel's texts can be broken into.
        fit: Whether any but the best shape may be tried.
        find: The best place for a block, or `None` when it has none.
        judge: How well it reads in a place.

    Returns:
        Of the shapes that have a place, the best of those that read best there; `None` when
        none has one.
    """
    fitted: _Set | None = None
    for index, block in enumerate(shapes.of(text, font_size)):
        place = find(block)
        if place is not None:
            reads = judge(place)
            if fitted is None or reads > fitted.reads:
                fitted = _Set(block, place, rebroken=index > 0, reads=reads)
            if reads is _Reads.WELL:
                break
        if not fit.breaks:
            break
    return fitted


def _packing_cost(candidate: BBox, scene: _Scene, fit: _Fit) -> float:
    """How far a box is from where reading starts, for lettering that is packed there.

    Down the panel first, as lettering is read, and across it from the side reading starts.
    """
    if not fit.packed:
        return 0.0
    panel = scene.panel
    rtl = scene.limits.direction is Direction.RTL
    across = panel.right - candidate.right if rtl else candidate.x - panel.x
    return W_PACKED * ((candidate.y - panel.y) / panel.height + 0.3 * across / panel.width)


def _place_balloon(
    scene: _Scene,
    fit: _Fit,
    event: SayEvent,
    *,
    identifier: str,
    order: int,
    down: _Down,
    lettering: "_Lettering",
    at: _Set | None = None,
    options: int = 0,
) -> tuple[PlacedBalloon, _Set]:
    """Choose a position for one balloon, unless it is told where to go, and route its tail.

    Returns:
        The balloon, and how its text was set.
    """
    actors, bystanders = scene.speakers, scene.bystanders
    speaker = actors[event.by]
    # A tail to a mouth inside the frame ends there wherever the balloon is, so the frame is
    # asked once and not for every place.
    mouth_inside = scene.frame.shape.contains(ShapelyPoint(speaker.mouth.x, speaker.mouth.y))
    # A speaker's own face does not obstruct their own tail -- the tail is
    # supposed to arrive there.
    obstacles = [
        *(other.face for actor_id, other in actors.items() if actor_id != event.by),
        *bystanders.faces,
    ]

    routes: dict[BBox, TailRoute] = {}

    def tail_from(place: BBox) -> TailRoute:
        """Where the tail would run from a place, worked out once: it is asked several times."""
        route = routes.get(place)
        if route is None:
            aim = speaker.mouth
            if not mouth_inside:
                aim = _within_frame(place.centre, aim, scene.frame)
            route = routes[place] = route_tail(
                place,
                aim,
                obstacles,
                speaker_face=speaker.face,
                frame=scene.frame,
                em=lettering.font_size,
            )
        return route

    def find(block: TextBlock) -> _Place | None:
        balloon_box = lettering.box_around(block)
        limits = replace(scene.limits, overhang=lettering.overhang(balloon_box))

        def score(candidate: BBox) -> float:
            cost = _score(
                candidate,
                speaker=speaker,
                speaker_id=event.by,
                actors=actors,
                hulls=scene.hulls,
                panel=scene.panel,
                prefer=event.prefer,
                placed=down.boxes,
                masses=scene.masses,
                emanata=scene.marks,
                limits=limits,
                bystanders=bystanders,
            )
            if not math.isfinite(cost):
                return cost
            route = tail_from(candidate)
            cost += _tail_cost(route, lettering.font_size)
            # A bend was only taken because it clears them.
            if not route.is_curved and any(
                segment_intersects_circle(route.start, route.end, face) for face in obstacles
            ):
                cost += W_TAIL_FACE
            return cost + (W_CUT if down.meets(limits.drawn(candidate)) else 0.0)

        usual = _candidate_positions(
            speaker, balloon_box, limits.room(scene.panel), limits.direction
        )

        def tail(candidate: BBox) -> list[_Shape]:
            route = tail_from(candidate)
            return _tail_shapes(candidate, route, kind=event.kind, em=lettering.font_size)

        found = _best_place(scene, fit, usual, score, down=down, limits=limits, tail=tail)
        if found is None or fit.packed:
            return found
        return _better_place(
            scene,
            event.by,
            found,
            score,
            down=down,
            limits=limits,
            tail=tail,
            tail_from=tail_from,
            em=lettering.font_size,
            options=options,
        )

    def judge(place: _Place) -> _Reads:
        reads = _unstruck(place)
        if reads is _Reads.WELL and not _shows(tail_from(place.box), lettering.font_size):
            return _Reads.UNPOINTED
        return reads

    if at is not None:
        found = replace(at, reads=judge(at.place))
    else:
        found = _set_where_it_fits(
            lettered((event,), 0), lettering.font_size, scene.shapes, fit, find, judge=judge
        )
    if found is None:
        raise BalloonPlacementError(
            f"no legal position for balloon {order} spoken by '{event.by}': every "
            "candidate either covered a face, left the panel, overlapped another "
            f"balloon, lay under an inset, or broke reading order; {MAKE_ROOM}",
            loc=("script", order),
        )
    block, best = found.block, found.place.box

    balloon = PlacedBalloon(
        id=identifier,
        speaker=event.by,
        order=order,
        kind=event.kind,
        box=best,
        block=block,
        tail=tail_from(best),
    )
    return balloon, found


@dataclass(frozen=True, slots=True)
class _Look:
    """What a place for one balloon is judged by, when a better one than the usual is looked for.

    Attributes:
        scene: What it is placed in.
        own: The speaker's body, when it is drawn.
        others: Everybody else's.
        speaker: Who speaks.
        foreign: The balloons of other speakers, as drawn.
        score: What a place costs, infinite where the balloon may not go.
        down: The boxes read before it.
        limits: Where it may go, what is drawn past it included.
        tail: What its tail would be drawn over from a place.
        tail_from: Where that tail would run.
        em: The type size.
        gap: What it keeps clear between it and other lettering.
        usual: The best of the usual places.
        covers: The shares of that place over the speaker and over others.
        room: Where a box may be, for what is drawn of it to stay inside the panel.
        reach: How far from the speaker's head a place may be: as far as the ring goes, or as
            the usual place is.
        known: What each place looked at costs, worked out once.
    """

    scene: _Scene
    own: Sequence[Polygon]
    others: Sequence[Polygon]
    speaker: Speaker
    foreign: Sequence[BBox]
    score: Callable[[BBox], float]
    down: _Down
    limits: _Limits
    tail: Callable[[BBox], Sequence[_Shape]]
    tail_from: Callable[[BBox], TailRoute]
    em: float
    gap: float
    usual: _Place
    covers: tuple[float, float]
    room: BBox
    reach: float
    known: dict[BBox, float] = field(default_factory=dict)

    def cost(self, candidate: BBox) -> float:
        """What a place costs, and what the ring sees to by itself."""
        known = self.known.get(candidate)
        if known is None:
            known = self.known[candidate] = self._cost(candidate)
        return known

    def _cost(self, candidate: BBox) -> float:
        route = self.tail_from(candidate)
        tail = route.start.distance_to(route.end)
        drawn = self.limits.drawn(candidate)
        apart = min((_gap_between(drawn, other) for other in self.foreign), default=self.em)
        return (
            self.score(candidate)
            + W_TAIL_ROOM * max(0.0, 1.0 - tail / (TAIL_ROOM * self.em))
            + W_APART * max(0.0, 1.0 - apart / self.em)
            + W_TOUCH * self.scene.frame.sides_touched(candidate, 2 * self.gap)
        )

    def at_cost(self, candidate: BBox, *, more: float, clear: bool = True) -> tuple[_Place, float]:
        """A place, and what it costs: `more` is for what is wrong with it."""
        whole = self.cost(candidate) + more
        return _Place(candidate, clear, whole), whole

    def is_free(self, candidate: BBox) -> bool:
        """Whether the balloon may go there, near enough, and strike out no words."""
        return self._is_near(candidate) and self._is_clear(candidate)

    def _is_near(self, candidate: BBox) -> bool:
        """The cheap half: inside the panel, in reach of the speaker, and read in order.

        Hundreds of places are looked at for a balloon and most are turned down, half of them
        here; so what no place changes is worked out once.
        """
        return (
            self.room.contains(candidate)
            and candidate.centre.distance_to(self.speaker.face.centre) <= self.reach
            and _reading_order_allows(self.down.boxes, candidate, self.limits.direction)
        )

    def _is_clear(self, candidate: BBox) -> bool:
        """The dear half: off every box, face and inset, with no words struck out."""
        gap, down, limits = self.gap, self.down, self.limits
        clearance = BBox(
            candidate.x - gap,
            candidate.y - gap,
            candidate.width + 2 * gap,
            candidate.height + 2 * gap,
        )
        return (
            not any(clearance.overlap_area(other) > 0 for other in down.boxes)
            and _is_legal(
                candidate,
                self.scene.speakers,
                self.scene.panel,
                down.boxes,
                limits,
                bystanders=self.scene.bystanders,
            )
            and not down.struck_by(candidate, limits.drawn(candidate), self.tail(candidate))
        )

    def sorted_out(self, candidates: Iterable[BBox]) -> tuple[list[BBox], list[BBox]]:
        """The free ones that are off everybody, and the free ones that are no worse."""
        free = [candidate for candidate in candidates if self.is_free(candidate)]
        shares = zip(
            free, _shares_over(free, self.own), _shares_over(free, self.others), strict=True
        )
        of_speaker, of_others = self.covers
        off: list[BBox] = []
        no_worse: list[BBox] = []
        for candidate, same, more in shares:
            if same + more < CLEAR_SHARE:
                off.append(candidate)
            elif not self.usual.clear or (
                same <= of_speaker + QUANTUM and more <= of_others + QUANTUM
            ):
                no_worse.append(candidate)
        return off, no_worse

    def nearby(self, best: _Place, *, more: float, off_everybody: bool) -> _Place:
        """The best place round one of the grid's, which is a step away from the best there is."""
        room = self.room
        sides = (1, 0, -1) if self.limits.direction is Direction.RTL else (-1, 0, 1)
        for halving in range(1, LOOK_FINER + 1):
            step = 1.0 / (LOOK_STEPS * 2**halving)
            box = best.box
            across, along = (room.width - box.width) * step, (room.height - box.height) * step
            off, no_worse = self.sorted_out(
                BBox(box.x + side * across, box.y + rise * along, box.width, box.height)
                for rise in (-1, 0, 1)
                for side in sides
                if side or rise
            )
            nearer = off if off_everybody else [*off, *no_worse]
            best = cheapest(self.at_cost(near, more=more) for near in (box, *nearer)) or best
        return best


def _better_place(
    scene: _Scene,
    speaker_id: str,
    usual: _Place,
    score: Callable[[BBox], float],
    *,
    down: _Down,
    limits: _Limits,
    tail: Callable[[BBox], Sequence[_Shape]],
    tail_from: Callable[[BBox], TailRoute],
    em: float,
    options: int,
) -> _Place:
    """A better place for a balloon that covers somebody or strikes out words, if there is one.

    The ring and the corners are a sample, and a balloon a little wider can miss a gap that is
    there. So the places between them are looked at, no farther from the speaker than the ring
    goes or this place is, for the cheapest that is clear of everybody; and with none, for the
    cheapest that covers no more of the speaker, nor of anybody else -- or, for a balloon that
    strikes out words, the cheapest that does not. What a place costs is what it always costs,
    and what the ring sees to by itself: the room it leaves the tail, the frame, and another
    speaker's balloon.

    Args:
        scene: What it is placed in.
        speaker_id: Who speaks: covering somebody else instead is not better.
        usual: The best of the usual places.
        score: What a place costs, infinite where the balloon may not go.
        down: The boxes read before it.
        limits: Where it may go, what is drawn past it included.
        tail: What its tail would be drawn over from a place.
        tail_from: Where that tail would run.
        em: The type size.
        options: How many other places to look for beside the best.

    Returns:
        A place that strikes out no words, with, when others are asked for, the next best ones
        that are apart from it and the usual one; or the usual one, when nothing is wrong with
        it or no other is better.
    """
    own = [hull for actor, hull in scene.hulls.items() if actor == speaker_id]
    others = [hull for actor, hull in scene.hulls.items() if actor != speaker_id]
    others += scene.bystanders.bodies
    voices = zip(down.drawn, down.voices, strict=True)
    place = usual.box
    head = scene.speakers[speaker_id].face
    ring = RING_RADII[-1] * (head.r + math.hypot(place.width, place.height) / 2)
    look = _Look(
        scene=scene,
        own=own,
        others=others,
        speaker=scene.speakers[speaker_id],
        foreign=[box for box, voice in voices if voice not in (None, speaker_id)],
        score=score,
        down=down,
        limits=limits,
        tail=tail,
        tail_from=tail_from,
        em=em,
        gap=LOOK_GAP * min(scene.panel.width, scene.panel.height),
        usual=usual,
        covers=(_shares_over([place], own)[0], _shares_over([place], others)[0]),
        room=limits.room(scene.panel),
        reach=max(ring, place.centre.distance_to(head.centre)),
    )
    covers = sum(look.covers) >= CLEAR_SHARE
    struck = 0.0 if usual.clear else W_STRUCK
    wrong = (W_COVERING if covers else 0.0) + struck
    usual = cheapest([look.at_cost(place, more=wrong, clear=usual.clear)]) or usual
    # The usual places have their own distance from the face and from one another, but a corner
    # may leave a tail nothing, and two bursts may meet.
    pointed = _shows(tail_from(place), em) and not down.meets(limits.drawn(place))
    if usual.clear and pointed and not covers:
        return usual

    size = (place.width, place.height)
    beside = 2 * look.gap
    gaps = (em, beside) if look.foreign else (beside,)
    off, no_worse = look.sorted_out(
        _look_positions(size, look.room, down.boxes, gaps, limits.direction)
    )
    # With nowhere clear of everybody, the usual place may still be the best there is.
    candidates = off or ([place, *no_worse] if usual.clear else no_worse)
    more = 0.0 if off else W_COVERING
    found: list[_Place] = []
    while len(found) <= options:
        best = cheapest(look.at_cost(candidate, more=more) for candidate in candidates)
        if best is None:
            break
        best = look.nearby(best, more=more, off_everybody=bool(off))
        if best.box is place:
            break
        found.append(best)
        candidates = [other for other in candidates if not other.overlap_area(best.box)]
    if cheapest((each, each.cost) for each in (usual, *found[:1])) is usual:
        return usual
    return replace(found[0], others=(*found[1:], usual)) if options else found[0]


def _gap_between(one: BBox, other: BBox) -> float:
    """How far apart two boxes are, 0 when they touch.

    Example:
        >>> from scenet.geom import BBox
        >>> from scenet.solve.balloons import _gap_between
        >>> _gap_between(BBox(0, 0, 10, 10), BBox(13, 14, 5, 5))
        5.0
    """
    across = max(other.x - one.right, one.x - other.right, 0.0)
    down = max(other.y - one.bottom, one.y - other.bottom, 0.0)
    return math.hypot(across, down)


def _within_frame(origin: Point, target: Point, frame: "_Frame") -> Point:
    """Where a tail aimed from `origin` at `target` ends: there, or on the frame first.

    A figure a picture draws can have its mouth cropped out of the panel -- a `cover` fit
    overhangs -- and a tail drawn to it would leave the panel. It ends where it crosses the
    frame instead, as a tail to somebody off panel does, aimed the same way. Every other
    tail reaches its mouth, which lies inside.

    Example:
        >>> from scenet.geom import BBox, Point
        >>> from scenet.solve.balloons import _Frame, _within_frame
        >>> _within_frame(Point(50, 50), Point(150, 50), _Frame(BBox(0, 0, 100, 100)))
        Point(x=100.0, y=50.0)
    """
    shape = frame.shape
    # The balloon is inside the frame, and a frame is convex: the line to a mouth inside it
    # crosses nothing, and to one beyond it crosses the frame exactly once.
    crossing = LineString([(origin.x, origin.y), (target.x, target.y)]).intersection(shape.exterior)
    points = [Point(float(x), float(y)) for x, y in get_coordinates(crossing)]
    return min(points, key=origin.distance_to) if points else target


@dataclass(frozen=True, slots=True)
class _Lettering:
    """How one balloon is lettered: its type size, and the room that goes around it."""

    font_size: float
    padding_factor: float = PADDING_FACTOR
    kind: BalloonKind = BalloonKind.SPEECH
    curve_margin: float = CURVE_MARGIN

    @classmethod
    def of(cls, event: SayEvent, size: float, fit: _Fit = _FITS[0]) -> "_Lettering":
        """A line's lettering, against the panel's dialogue size.

        Small type keeps the padding normal type would have -- the balloon keeps its
        room -- so its factor grows as its size shrinks.
        """
        padding = TIGHT_PADDING_FACTOR if fit.tight else PADDING_FACTOR
        margin = TIGHT_CURVE_MARGIN if fit.tight else CURVE_MARGIN
        if event.size is TypeSize.SMALL:
            size *= SMALL_TYPE_FRACTION
            padding /= SMALL_TYPE_FRACTION
        return cls(fit.type(size), padding, event.kind, margin)

    def box_around(self, block: TextBlock) -> tuple[float, float]:
        """The width and height of this balloon around its text.

        The text and its padding, which a rounded box holds. An outline drawn round an ellipse
        cuts the corners of that box, so it is enlarged, in proportion, until every line and
        the margin around it are inside the ellipse: a line at the middle of the balloon may
        be longer than the first or the last, as a letterer sets them.

        Example:
            >>> from scenet import BalloonKind
            >>> from scenet.solve.balloons import _Lettering
            >>> from scenet.solve.text import layout_text
            >>> block = layout_text("She is going to notice.", font_size=30)
            >>> speech = _Lettering(30).box_around(block)
            >>> thought = _Lettering(30, kind=BalloonKind.THOUGHT).box_around(block)
            >>> [round(b / a, 2) for a, b in zip(speech, thought)]
            [1.32, 1.32]
        """
        width, height = balloon_size(block, self.padding_factor)
        reach = ELLIPSE_REACH.get(self.kind)
        if reach is None:
            return width, height
        margin = block.font_size * self.curve_margin
        needed = 1.0
        for index, line in enumerate(block.line_widths):
            top = index * block.line_height - block.height / 2
            across = (line / 2 + margin) / (width / 2)
            down = (max(-top, top + block.line_height) + margin) / (height / 2)
            needed = max(needed, math.sqrt(across * across + down * down) / reach)
        return width * needed, height * needed

    def overhang(self, size: tuple[float, float]) -> tuple[float, float]:
        """How far past a box of this size its drawing reaches on each side, across and down."""
        if self.kind is not BalloonKind.SHOUT:
            return 0.0, 0.0
        width, height = size
        return width * SPIKE_REACH + SPIKE_LINE, height * SPIKE_REACH + SPIKE_LINE


@dataclass(frozen=True, slots=True)
class _Frame:
    """The edge an off-panel speaker's tail ends on: the panel's rectangle, or its outline."""

    bounds: BBox
    outline: Sequence[tuple[float, float]] | None = None

    @property
    def shape(self) -> Polygon:
        """What the frame goes round."""
        bounds = self.bounds
        if self.outline is not None:
            return Polygon(self.outline)
        return box(bounds.x, bounds.y, bounds.right, bounds.bottom)

    def holds(self, start: Point, control: Point, end: Point, half: float) -> bool:
        """Whether a bent tail stays inside, its ends being inside already.

        Exact: a frame is convex, so a tail is inside when it is on the inner side of each
        edge, and how far a quadratic curve is from a line is a quadratic of its own. `half`
        is what the tail is wide on either side where it starts, tapering to its end.

        Example:
            >>> from scenet.geom import BBox, Point
            >>> from scenet.solve.balloons import _Frame
            >>> frame = _Frame(BBox(0, 0, 100, 100))
            >>> [frame.holds(Point(10, 50), Point(50, y), Point(90, 50), 5.0) for y in (-40, -60)]
            [True, False]
        """
        shape = self.shape
        within = shape.centroid
        corners = [Point(float(x), float(y)) for x, y in get_coordinates(shape.exterior)]
        for one, other in pairwise(corners):
            length = one.distance_to(other)
            if not length:
                continue
            across, down = -(other.y - one.y) / length, (other.x - one.x) / length
            if (within.x - one.x) * across + (within.y - one.y) * down < 0:
                across, down = -across, -down
            first, bend, last = (
                (point.x - one.x) * across + (point.y - one.y) * down
                for point in (start, control, end)
            )
            # A tail may start on the frame, where the balloon it leaves hides its corners.
            first = max(first - half, 0.0)
            turn = first - 2 * bend + last
            if bend < 0 and turn > 0 and first - (first - bend) ** 2 / turn < -FRAME_SLACK:
                return False
        return True

    def sides_touched(self, box: BBox, room: float) -> float:
        """How many sides of the frame a box is against, one nearer than `room` counting in part.

        Example:
            >>> from scenet.geom import BBox
            >>> from scenet.solve.balloons import _Frame
            >>> frame = _Frame(BBox(0, 0, 100, 100))
            >>> [frame.sides_touched(BBox(x, 0, 20, 20), 10.0) for x in (0, 5, 40)]
            [2.0, 1.5, 1.0]
        """
        frame = self.bounds
        slacks = (
            box.x - frame.x,
            box.y - frame.y,
            frame.right - box.right,
            frame.bottom - box.bottom,
        )
        return sum(1.0 - min(1.0, max(0.0, slack) / room) for slack in slacks)


#: Where an off-panel balloon would rather sit, by the side its speaker is on: near that
#: side, high, since a balloon reads before the picture it is over.
_SIDE_ZONES = {
    Side.LEFT: PlacementZone.TOP_LEFT,
    Side.RIGHT: PlacementZone.TOP_RIGHT,
    Side.TOP: PlacementZone.TOP_CENTRE,
    Side.BOTTOM: PlacementZone.BOTTOM_CENTRE,
}


def _place_off_panel(
    scene: _Scene,
    fit: _Fit,
    event: SayEvent,
    *,
    identifier: str,
    order: int,
    down: _Down,
    lettering: "_Lettering",
) -> tuple[PlacedBalloon, _Set]:
    """Choose a position for a balloon whose speaker is not drawn, and route its tail.

    There is no mouth to stay near, so it is placed as a caption is -- the same zones, the
    same hard rules, reading order included -- drawn toward the side named, if one is, and
    otherwise toward where reading starts. With none named, the side is the nearer of left
    and right to where it went: a balloon sits high, so "nearest edge" would aim most tails
    at the top border, which reads as a speaker above. Its tail then ends on the frame on
    that side -- Blambot: "the tail of the balloon generally butts against the panel
    border".

    Returns:
        The balloon, and how its text was set.
    """
    panel = scene.panel
    named = event.off_panel if isinstance(event.off_panel, Side) else None
    start = READING_STARTS[scene.limits.direction]
    prefer = event.prefer or (_SIDE_ZONES[named] if named is not None else start)
    faces = [*(speaker.face for speaker in scene.speakers.values()), *scene.bystanders.faces]

    def side_of(place: BBox) -> Side:
        return named or _nearer_side(place, panel, scene.limits.direction)

    def tail_from(place: BBox) -> TailRoute:
        edge = _edge_point(place, side_of(place), scene.frame)
        return route_tail(place, edge, faces, frame=scene.frame, em=lettering.font_size)

    def find(block: TextBlock) -> _Place | None:
        balloon_box = lettering.box_around(block)
        limits = replace(scene.limits, overhang=lettering.overhang(balloon_box))

        def tail(candidate: BBox) -> list[_Shape]:
            route = tail_from(candidate)
            return _tail_shapes(candidate, route, kind=event.kind, em=lettering.font_size)

        return _caption_place(
            scene, fit, balloon_box, prefer=prefer, down=down, limits=limits, tail=tail
        )

    found = _set_where_it_fits(
        lettered((event,), 0), lettering.font_size, scene.shapes, fit, find, judge=_unstruck
    )
    if found is None:
        raise BalloonPlacementError(
            f"no legal position for balloon {order} spoken from off panel by '{event.by}': "
            "every candidate either covered a face, left the panel, overlapped another "
            f"balloon, lay under an inset, or broke reading order; {MAKE_ROOM}",
            loc=("script", order),
        )
    block, best = found.block, found.place.box

    balloon = PlacedBalloon(
        id=identifier,
        speaker=event.by,
        order=order,
        kind=event.kind,
        box=best,
        block=block,
        tail=tail_from(best),
        off_panel=side_of(best),
    )
    return balloon, found


def _caption_place(
    scene: _Scene,
    fit: _Fit,
    size: tuple[float, float],
    *,
    prefer: PlacementZone,
    down: _Down,
    limits: _Limits,
    tail: Callable[[BBox], Sequence[_Shape]] | None,
) -> _Place | None:
    """The best place for a box with nobody in the panel to stay near, if it has one."""

    def score(candidate: BBox) -> float:
        met = W_CUT if down.meets(limits.drawn(candidate)) else 0.0
        return met + _score_caption(
            candidate,
            actors=scene.speakers,
            hulls=scene.hulls,
            panel=scene.panel,
            prefer=prefer,
            placed=down.boxes,
            masses=scene.masses,
            emanata=scene.marks,
            limits=limits,
            bystanders=scene.bystanders,
        )

    usual = _caption_positions(size, limits.room(scene.panel), limits.direction)
    return _best_place(scene, fit, usual, score, down=down, limits=limits, tail=tail)


def _best_place(
    scene: _Scene,
    fit: _Fit,
    usual: Sequence[BBox],
    score: Callable[[BBox], float],
    *,
    down: _Down,
    limits: _Limits,
    tail: Callable[[BBox], Sequence[_Shape]] | None,
) -> _Place | None:
    """The cheapest place for a box that is read in order, or `None` when it has none.

    Args:
        scene: What it is placed in.
        fit: How the panel's lettering is set.
        usual: The places a box of its sort is normally put in, all of its size.
        score: What a place costs, infinite where the box may not go.
        down: The boxes read before it.
        limits: Where it may go, what is drawn past it included.
        tail: What its tail would be drawn over from a place, for a box that has one.

    Returns:
        One of the usual places, or, where `fit` looks everywhere, one anywhere in the panel
        when none of them is free and clear, and straight away when the lettering is packed;
        with whether it is clear: strikes out no words, and is struck by nothing.
    """

    def struck(candidate: BBox) -> bool:
        over = () if tail is None else tail(candidate)
        return down.struck_by(candidate, limits.drawn(candidate), over)

    def at_cost(candidate: BBox) -> tuple[tuple[BBox, float], float]:
        """A place and its own cost, and what it is chosen by."""
        own = score(candidate)
        whole = own
        if fit.everywhere and whole < math.inf and struck(candidate):
            whole += W_STRUCK
        return (candidate, own), whole + _packing_cost(candidate, scene, fit)

    def best(candidates: Iterable[BBox]) -> tuple[BBox, float] | None:
        return cheapest(
            at_cost(candidate)
            for candidate in candidates
            if _reading_order_allows(down.boxes, candidate, limits.direction)
        )

    found = None if fit.packed else best(usual)
    if found is not None and not struck(found[0]):
        return _Place(found[0], True, found[1])
    if fit.everywhere:
        size = (usual[0].width, usual[0].height)
        room = limits.room(scene.panel)
        found = best((*usual, *_spread_positions(size, room, limits.direction)))
    if found is None:
        return None
    place, own = found
    clear = not struck(place)
    return _Place(place, clear, own + (0.0 if clear else W_STRUCK))


def _nearer_side(balloon: BBox, panel: BBox, direction: Direction = Direction.LTR) -> Side:
    """The nearer of the panel's left and right to a balloon's centre.

    On a tie, the side reading starts from: left, or right for a panel read right to left.

    Example:
        >>> from scenet import Direction
        >>> from scenet.geom import BBox
        >>> from scenet.solve.balloons import _nearer_side
        >>> _nearer_side(BBox(100, 50, 40, 20), BBox(0, 0, 300, 200))
        <Side.LEFT: 'left'>
        >>> _nearer_side(BBox(130, 50, 40, 20), BBox(0, 0, 300, 200), Direction.RTL)
        <Side.RIGHT: 'right'>
    """
    middle = panel.x + panel.width / 2
    if direction is Direction.RTL:
        return Side.RIGHT if balloon.centre.x >= middle else Side.LEFT
    return Side.LEFT if balloon.centre.x <= middle else Side.RIGHT


def _edge_point(balloon: BBox, side: Side, frame: _Frame) -> Point:
    """Where an off-panel tail meets the frame: straight out from the balloon to that side.

    On a slanted panel the side is the outline's, so the point is where a line straight
    out from the balloon's centre crosses it.

    Example:
        >>> from scenet import Side
        >>> from scenet.geom import BBox
        >>> from scenet.solve.balloons import _edge_point, _Frame
        >>> _edge_point(BBox(100, 50, 40, 20), Side.LEFT, _Frame(BBox(0, 0, 300, 200)))
        Point(x=0, y=60.0)
    """
    centre = balloon.centre
    bounds = frame.bounds
    target = {
        Side.LEFT: Point(bounds.x, centre.y),
        Side.RIGHT: Point(bounds.right, centre.y),
        Side.TOP: Point(centre.x, bounds.y),
        Side.BOTTOM: Point(centre.x, bounds.bottom),
    }[side]
    if frame.outline is None:
        return target
    # Past the rectangle, so the line is sure to reach a slanted edge however it leans.
    beyond = Point(
        centre.x + 2 * (target.x - centre.x) or centre.x,
        centre.y + 2 * (target.y - centre.y) or centre.y,
    )
    crossing = LineString([(centre.x, centre.y), (beyond.x, beyond.y)]).intersection(
        Polygon(frame.outline).exterior
    )
    points = [
        Point(float(x), float(y))
        for geometry in getattr(crossing, "geoms", [crossing])
        for x, y in getattr(geometry, "coords", [])
    ]
    if not points:  # pragma: no cover -- the line runs from inside to beyond the frame
        return target
    return min(points, key=centre.distance_to)


def _place_caption(
    scene: _Scene,
    fit: _Fit,
    event: CaptionEvent,
    *,
    identifier: str,
    order: int,
    down: _Down,
    font_size: float,
) -> tuple[PlacedCaption, _Set]:
    """Choose a position for one caption.

    The face it is measured against is the face it will be drawn in, which is the
    whole reason the italic kinds use a real italic file rather than a skew. The values
    are resolved on the same principle: the emitter is handed a fill and an ink, never
    a tone to interpret.

    Returns:
        The caption, and how its text was set.
    """
    padding = TIGHT_PADDING_FACTOR if fit.tight else CAPTION_PADDING_FACTOR
    # Unwritten, where a locale caption conventionally sits: where reading starts.
    prefer = event.prefer or READING_STARTS[scene.limits.direction]

    def find(block: TextBlock) -> _Place | None:
        return _caption_place(
            scene,
            fit,
            balloon_size(block, padding),
            prefer=prefer,
            down=down,
            limits=scene.limits,
            tail=None,
        )

    found = _set_where_it_fits(
        lettered(scene.events, order), font_size, scene.shapes, fit, find, judge=_unstruck
    )
    if found is None:
        raise BalloonPlacementError(
            f"no legal position for caption {order}: every candidate either covered a "
            "face, left the panel, overlapped another box, lay under an inset, or broke "
            f"reading order; {MAKE_ROOM}",
            loc=("script", order),
        )
    block, best = found.block, found.place.box

    fill = CAPTION_TONES[event.tone]
    caption = PlacedCaption(
        id=identifier,
        order=order,
        kind=event.kind,
        box=best,
        block=block,
        fill=fill,
        ink=letter_tone(fill),
        speaker=event.by,
        colour=caption_colour(event.tone, scene.palette),
    )
    return caption, found
