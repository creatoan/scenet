"""Camera framing: shot type into scale and vertical placement.

The central rule, and the one most easily got wrong: **a shot type names where the
frame cuts the body**, not what fraction of the panel a figure fills. Encoding the
fraction instead bakes in one body and one pose, so a child and an adult would come
out the same height. See docs/reference/shot_types.md, which is normative.

The second rule: **one camera, one scale.** A camera has a single focal length, so
every actor at the same distance is scaled identically and a taller character is
taller in frame. Scaling each actor to fit its own crop would silently erase height
differences, which is precisely what a comic uses to characterise people.
"""

import math
from dataclasses import dataclass, replace
from enum import StrEnum

from scenet.assets.contract import Landmark
from scenet.assets.kinematics import Stature, crop_below
from scenet.ir import CameraAngle, ShotType


@dataclass(frozen=True, slots=True)
class ShotSpec:
    """A crop landmark, and the empty space left above the head and below the feet."""

    crop: Landmark
    headroom: float
    # Space left below the crop line, as a fraction of panel height. Zero for any shot
    # whose crop landmark sits at the edge of what is framed -- feet, chin -- where
    # there is nothing below it to leave room for.
    #
    # Non-zero in two different situations. For the two shots that show feet, it is
    # literally ground: compositionally, a figure standing on the exact bottom edge of
    # a panel reads as falling out of it rather than standing on anything, and
    # mechanically, the crop lands the FEET *landmark* on the frame edge but the
    # drawing continues past it -- the ankle joint sits exactly on that landmark and
    # the shin capsule has a round cap, so half its width -- 14 native units on the
    # shipped puppets -- is drawn below. Without footroom, a long shot clipped the feet
    # off, which is the one thing a long shot is defined by not doing.
    #
    # For `extreme_close_up`, whose crop landmark (`eyes`) sits *inside* the face
    # rather than at its edge, footroom is what pulls the eyes up off the bottom edge.
    # Headroom cannot do this: it shifts the head down and shrinks the figure by
    # exactly the same amount, so the crop line stays pinned to `panel_height * (1 -
    # footroom)` regardless of headroom. See docs/reference/shot_types.md.
    footroom: float = 0.0


SHOT_TABLE: dict[ShotType, ShotSpec] = {
    # long_shot and full_shot both crop at the feet, so headroom and footroom are the
    # only things that separate them -- and they once separated them the wrong way
    # round. A long shot puts the figure *small in its environment*, so it needs MORE air
    # around it, not less. At 0.05 against full_shot's 0.08 it drew the figure larger
    # than a full shot, inverting the ladder at its widest end with nothing to notice.
    #
    # The numbers were then modest because there was nothing to fill the air with: a
    # figure alone on white at 0.14 headroom read as a full shot with a wide margin
    # rather than as a long shot. With a `setting` behind it the air is the environment,
    # which is the whole content of the shot, so the gap is now a real rung -- a long
    # shot fills roughly two thirds of what a full shot does.
    ShotType.LONG_SHOT: ShotSpec(Landmark.FEET, 0.28, footroom=0.10),
    ShotType.FULL_SHOT: ShotSpec(Landmark.FEET, 0.05, footroom=0.04),
    # Medium full -- the "three-quarter shot" -- cuts at the KNEES. The cowboy or
    # American shot cuts at MID_THIGH, from 1930s Westerns framing to include the
    # holster. Both were MID_THIGH here, which made them the same shot and collapsed a
    # rung of the ladder with nothing to notice.
    ShotType.MEDIUM_FULL_SHOT: ShotSpec(Landmark.KNEES, 0.08),
    ShotType.COWBOY_SHOT: ShotSpec(Landmark.MID_THIGH, 0.08),
    ShotType.MEDIUM_SHOT: ShotSpec(Landmark.WAIST, 0.10),
    ShotType.MEDIUM_CLOSE_UP: ShotSpec(Landmark.CHEST, 0.10),
    ShotType.CLOSE_UP: ShotSpec(Landmark.SHOULDERS, 0.08),
    ShotType.BIG_CLOSE_UP: ShotSpec(Landmark.CHIN, 0.05),
    # Headroom is 0 because the crop landmark (eyes) is inside the face, not at its
    # edge -- headroom cannot pull it off the bottom edge (see the ShotSpec.footroom
    # docstring), so footroom does the work instead: 0.45 lifts the eyes to the
    # panel's midline rather than pinning them to the bottom corner.
    ShotType.EXTREME_CLOSE_UP: ShotSpec(Landmark.EYES, 0.00, footroom=0.45),
}

# Camera angle adjusts headroom rather than displacing the figure, so it composes
# with the crop maths instead of fighting it. A high angle looks down on a subject and
# leaves more air above, diminishing them; a low angle crowds the top of the frame and
# makes them loom. This is a compositional approximation, not true perspective --
# there is no foreshortening yet, and the spec says so.
ANGLE_HEADROOM_FACTOR: dict[CameraAngle, float] = {
    CameraAngle.LOW: 0.5,
    CameraAngle.EYE_LEVEL: 1.0,
    CameraAngle.HIGH: 1.6,
}

# A minimum, so that `extreme_close_up` (headroom 0.0) still shifts under a high angle
# rather than being stuck flush against the top edge.
MINIMUM_ANGLE_HEADROOM = 0.02

# What is left between a figure's drawing and the edge it is kept in by, as a fraction of panel
# height: enough that the line it is drawn with does not touch the frame.
CLEAR = 0.01

# What two ways of computing one height may differ by, as a fraction of panel height.
ROUNDING = 1e-9


class Retreat(StrEnum):
    """What made the camera step back from the framing asked for: the tightest limit."""

    #: The cast would not fit side by side across the panel.
    WIDTH = "width"
    #: A shorter figure on a shared ground line would have been cut above the next closer line.
    SHORTER = "shorter"
    #: At a shot cropped at the feet, the ground line would have been lower than the footroom.
    FEET = "feet"


@dataclass(frozen=True, slots=True)
class CameraSolution:
    """The camera's verdict for a panel: one scale, shared by every actor."""

    scale: float
    headroom: float
    footroom: float
    panel_height: float
    # The shot that was asked for. Kept so a diagnostic can name it: a note saying the
    # camera retreated is only useful if it says retreated *from what*.
    shot: ShotType
    # The puppet the shot was composed on, not the shot itself, as the cast's `reference`
    # names it: a shipped puppet's name, or a puppet file's path (#242).
    reference: str
    # Whether the shot shows figures whole, down to the floor: a long or full shot, any shot of a
    # puppet that declares no line it could crop at above its feet, or one that became a full shot
    # for a shared ground line.
    whole: bool
    # How far the camera had to retreat to fit the whole cast in the frame.
    # 1.0 means the requested shot was used as-is; smaller means it was loosened.
    pullback: float = 1.0
    # Why it retreated, which the note says. Read only when it did.
    retreated_for: Retreat = Retreat.WIDTH

    @property
    def was_pulled_back(self) -> bool:
        """Whether the camera had to retreat from the requested framing.

        Any retreat counts, however small.
        :attr:`CompileResult.notes <scenet.pipeline.CompileResult.notes>` tells the author of one
        that shows, which is one that does not round to 100% of the framing.
        """
        return self.pullback < 1.0

    def pulled_back_to(
        self, scale: float, retreated_for: Retreat = Retreat.WIDTH
    ) -> "CameraSolution":
        """Retreat the camera until the cast fits in the frame.

        A shot type is a statement about *vertical* framing -- where the frame cuts
        the body. When several actors cannot fit side by side at that scale, or one of
        them would fall below the frame, a real camera moves back: everyone gets
        smaller and more of the body comes into view. So the requested shot behaves as
        an upper bound on tightness rather than an exact contract, and the amount of
        retreat is recorded here so the result stays inspectable rather than
        mysterious.
        """
        if scale >= self.scale:
            return self
        return replace(self, scale=scale, pullback=scale / self.scale, retreated_for=retreated_for)

    @property
    def head_top_y(self) -> float:
        """Where the reference actor's head-top lands."""
        return self.panel_height * self.headroom

    def root_y_hung(self, puppet: Stature, above: float) -> float:
        """Place this puppet with a point `above` its floor, in its own units, at the headroom."""
        higher = above - puppet.above_floor(whole=False)
        head_to_root = puppet.root - puppet.landmarks[Landmark.HEAD_TOP]
        return self.head_top_y + (head_to_root + higher) * self.scale

    def drop_to_rest(self, floor: float, overhang: float, *, lowest: float = math.inf) -> float:
        """How much lower a floor must be for the figures on it not to float.

        A floor rests at the footroom of the shot, or of a full shot where the shot has none for
        a floor, and as much higher as `overhang`, what is drawn below it, needs to be clear of
        the bottom edge.

        Args:
            floor: Where the headroom puts it.
            overhang: How far below the floor the drawing goes, in the puppet's own units.
            lowest: As far down as the floor may be brought.

        Returns:
            Distance in panel units, exactly zero for a floor that is there or lower already.
        """
        footroom = self.footroom if self.whole else SHOT_TABLE[ShotType.FULL_SHOT].footroom
        below = max(self.panel_height * footroom, overhang * self.scale + CLEAR * self.panel_height)
        resting = self.panel_height - below
        drop = min(lowest, resting) - floor
        # A figure standing at a full shot is there to within a rounding error, and is not moved.
        return drop if drop > ROUNDING * self.panel_height else 0.0

    def root_y_framed(self, puppet: Stature, *, lowest: float = math.inf) -> float:
        """Place this puppet under the headroom, or on its own floor if that is lower.

        Used for actors that share no ground line with anyone: each is composed
        independently within the frame.

        Args:
            puppet: The character being placed.
            lowest: As far down as its floor may be brought for it not to float.
        """
        whole = self.whole or puppet.crop_landmark(SHOT_TABLE[self.shot].crop) is Landmark.FEET
        root = self.root_y_hung(puppet, puppet.above_floor(whole=whole))
        floor = self.ground_y_of(puppet, root)
        return root + self.drop_to_rest(floor, puppet.overhang, lowest=lowest)

    def root_y_on_ground(self, puppet: Stature, ground_y: float) -> float:
        """Place this puppet so its feet meet a given ground line.

        This is what makes two characters of different heights stand together
        convincingly: feet align, heads do not.
        """
        return ground_y - self.feet_below_root(puppet)

    def feet_below_root(self, puppet: Stature) -> float:
        """How far below the root joint this puppet's feet sit, at this camera scale.

        Args:
            puppet: The character being placed.

        Returns:
            Distance in panel units.
        """
        return (puppet.landmarks[Landmark.FEET] - puppet.root) * self.scale

    def ground_y_of(self, puppet: Stature, root_y: float) -> float:
        """The ground line a puppet stands on, given where its root joint is.

        The inverse of
        :meth:`root_y_on_ground <scenet.solve.camera.CameraSolution.root_y_on_ground>`, and
        how `ground_shared_with` gets its target: take one actor's ground line, then
        place the other so their feet meet it.

        Args:
            puppet: The character.
            root_y: Where its root joint sits vertically.

        Returns:
            The y coordinate of its feet.
        """
        return root_y + self.feet_below_root(puppet)


def headroom_for(shot: ShotType, angle: CameraAngle) -> float:
    """Empty space to leave above the head, as a fraction of panel height.

    A shot type has two halves and they use different units. The **crop landmark** is
    anatomical -- the waist, the chest, the shoulders -- which is what stops a shot type
    baking in one body and one pose. The **headroom** is a plain fraction of panel
    height, because it is about composition within the frame rather than about anatomy.
    See `docs/reference/shot_types.md`, which is normative.

    Angle changes headroom rather than perspective. This compiler is orthographic, so a
    tilted camera cannot foreshorten anything -- but the amount of air above the head is
    the compositional cue readers actually take from an angle, and it is one that
    survives being drawn flat.

    A **low** camera looks up and the subject looms, so headroom tightens; a **high**
    camera looks down and it opens out.

    Args:
        shot: The requested framing.
        angle: The camera height.

    Returns:
        Headroom as a fraction of panel height, never below `MINIMUM_ANGLE_HEADROOM`
        for a tilted
        camera -- so that `extreme_close_up`, whose base headroom is zero, still shifts
        under an angle instead of staying flush against the top edge.

    Example:
        >>> from scenet import CameraAngle, ShotType
        >>> from scenet.solve.camera import headroom_for
        >>> [
        ...     headroom_for(ShotType.MEDIUM_SHOT, angle)
        ...     for angle in (CameraAngle.LOW, CameraAngle.EYE_LEVEL, CameraAngle.HIGH)
        ... ]
        [0.05, 0.1, 0.16000000000000003]
    """
    base = SHOT_TABLE[shot].headroom
    scaled = base * ANGLE_HEADROOM_FACTOR[angle]
    if angle is CameraAngle.EYE_LEVEL:
        return scaled
    return max(scaled, MINIMUM_ANGLE_HEADROOM)


def framed_as(puppet: Stature, shot: ShotType) -> ShotType:
    """The shot whose headroom and footroom frame this puppet at `shot`.

    `shot` itself when the figure has its crop landmark, which a person standing always does.
    Otherwise the shot crops at the next landmark it has below, and takes the
    air of the tightest shot in the table that crops there: a quadruped with no shoulders
    at `close_up` is cropped at its feet and framed as at `full_shot`, whose footroom keeps
    its paws in the panel. The camera angle scales the borrowed headroom as it would the
    shot's own.

    Args:
        puppet: The figure the shot is composed on, in its pose.
        shot: The shot the panel asks for.

    Returns:
        The shot to take headroom and footroom from.

    Example:
        >>> from scenet import ShotType, default_library
        >>> from scenet.assets.kinematics import stature
        >>> from scenet.solve.camera import framed_as
        >>> alice = stature(default_library().get("alice"), "standing_neutral")
        >>> framed_as(alice, ShotType.CLOSE_UP).value
        'close_up'
    """
    crop = SHOT_TABLE[shot].crop
    if crop in puppet.landmarks:
        return shot
    fallback = puppet.crop_landmark(crop)
    # The table runs from the widest shot to the tightest, so the last that crops there.
    return [each for each, spec in SHOT_TABLE.items() if spec.crop is fallback][-1]


def visible_height(puppet: Stature, shot: ShotType) -> float:
    """Native height of the portion of the body the frame will show.

    Down to the shot's crop landmark, or to the next one below it that the puppet declares:
    a quadruped has no waist, and a medium shot of one shows more of it, never less.
    """
    crop = puppet.crop_landmark(SHOT_TABLE[shot].crop)
    if crop is Landmark.FEET:
        return puppet.length
    return puppet.landmarks[crop] - puppet.landmarks[Landmark.HEAD_TOP]


def _whole_limit(
    reference: Stature,
    shot: ShotType,
    angle: CameraAngle,
    panel_height: float,
    footroom: float,
) -> float:
    """The largest scale at which a shot that shows a whole figure shows all of its drawing.

    The figure is framed by its body, and more of it is drawn: raised arms above, and the round
    caps of its legs below the floor. The arms go into the headroom, clear of the top edge, and the
    caps into the footroom of a full shot, clear of the bottom edge, at a long shot too, or a long
    shot could draw the figure larger than a full one. So the caps never hold the floor up, which
    would take from the room above. It never makes a figure smaller than it is standing at a full
    shot, so it limits nobody who stands.

    Returns:
        The scale, infinite at a shot that crops the figure higher, or with nothing below.
    """
    if reference.crop_landmark(SHOT_TABLE[shot].crop) is not Landmark.FEET:
        return math.inf
    above = reference.landmarks[Landmark.FEET] + reference.reach
    limit = panel_height * (1.0 - footroom - CLEAR) / above
    below = SHOT_TABLE[ShotType.FULL_SHOT].footroom
    if reference.overhang > 0:
        limit = min(limit, panel_height * (below - CLEAR) / reference.overhang)
    # Computed as `solve_camera` computes a scale, so that one who stands is exactly at it.
    available = panel_height * (1.0 - headroom_for(ShotType.FULL_SHOT, angle) - below)
    return max(available / reference.standing, limit)


def solve_camera(
    reference: Stature,
    *,
    shot: ShotType,
    angle: CameraAngle,
    panel_height: float,
    footroom: float | None = None,
    named: str | None = None,
) -> CameraSolution:
    """Resolve the camera against a reference actor.

    Everything else in the panel inherits this scale. The reference is the actor the
    shot is composed on -- by convention the first in the cast, which is the one the
    author wrote first and therefore the one the panel is about. `named` is how the cast
    names its puppet, which the solution records; left out, the puppet's own name.
    """
    # A shot cropping at a landmark the reference leaves out frames it as the shot that
    # crops where it is cropped instead. `shot` stays the one asked for, which notes name.
    framed = framed_as(reference, shot)
    headroom = headroom_for(framed, angle)
    # The shot decides its own footroom unless a caller overrides it.
    footroom = SHOT_TABLE[framed].footroom if footroom is None else footroom
    if headroom + footroom >= 1.0:
        raise ValueError(
            f"headroom {headroom:.2f} plus footroom {footroom:.2f} leaves no room for the figure"
        )

    available = panel_height * (1.0 - headroom - footroom)
    native = visible_height(reference, shot)
    if native <= 0:
        raise ValueError(
            f"puppet '{reference.name}' has no visible height for shot '{shot}'; "
            "its landmarks may be misordered"
        )
    return CameraSolution(
        scale=min(available / native, _whole_limit(reference, shot, angle, panel_height, footroom)),
        headroom=headroom,
        footroom=footroom,
        panel_height=panel_height,
        shot=shot,
        reference=reference.name if named is None else named,
        whole=crop_below(reference.declared, SHOT_TABLE[shot].crop) is Landmark.FEET,
    )
