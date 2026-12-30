"""Forward kinematics: skeleton plus pose, resolved into concrete geometry.

Everything downstream -- camera scaling, actor placement, balloon avoidance, tail
routing, rendering -- consumes the output of this module and nothing else from the
asset layer. That boundary is the whole point: swap the puppet for hand-drawn
artwork exposing the same anchors and hulls, and layout is unchanged.
"""

import math
from collections.abc import Callable, Container, Mapping
from dataclasses import dataclass, field

from scenet.assets.contract import (
    DEFAULT_POSE,
    BonePart,
    Feature,
    Landmark,
    Part,
    PuppetSpec,
    ShapePart,
)
from scenet.geom import BBox, Circle, Point, Vector
from scenet.safe_yaml import echo, echo_names


@dataclass(frozen=True, slots=True)
class ResolvedCapsule:
    """A limb segment: a thick line with rounded ends."""

    start: Point
    end: Point
    width: float


@dataclass(frozen=True, slots=True)
class ResolvedBlob:
    """A rounded mass -- head, hand, foot -- after posing.

    Attributes:
        centre: Where it sits, in panel coordinates.
        radius: Radius in panel units, already scaled by the camera.
    """

    centre: Point
    radius: float


@dataclass(frozen=True, slots=True)
class ResolvedShape:
    """A closed outline -- hair, an ear -- after posing, a curve already sampled into points.

    Attributes:
        points: Its corners in panel coordinates, the last joined to the first.
    """

    points: tuple[Point, ...]


#: One part of a posed figure.
ResolvedPart = ResolvedCapsule | ResolvedBlob | ResolvedShape


@dataclass(frozen=True, slots=True)
class ResolvedFeature:
    """One facial feature point after posing.

    Attributes:
        centre: Where it sits, in panel coordinates.
        size: Its extent in panel units, already scaled. What the number measures
            depends on the feature -- see
            :class:`FeatureSpec <scenet.assets.contract.FeatureSpec>`.
    """

    centre: Point
    size: float


@dataclass(frozen=True, slots=True)
class ResolvedPuppet:
    """A posed figure in panel coordinates.

    Produced once per actor per compile, then treated as read-only by every consumer. `parts`
    has one entry for each of the puppet's own, in its order, which is the order they are
    drawn in.
    """

    name: str
    pose: str
    facing_right: bool
    scale: float
    joints: dict[str, Point]
    anchors: dict[str, Point]
    landmarks: dict[Landmark, float]
    parts: tuple[ResolvedPart, ...]
    face: Circle
    gaze: Vector
    hull: tuple[Point, ...]
    expression: str = "neutral"
    # Feature points do not contribute to the hull. They sit inside the head, whose
    # blob is already in it, so adding them would change nothing except the running
    # time -- and a face that pushed balloons further away would be a bug.
    features: dict[Feature, ResolvedFeature] = field(default_factory=dict)

    @property
    def capsules(self) -> tuple[ResolvedCapsule, ...]:
        """The limbs among its parts, in order."""
        return tuple(part for part in self.parts if isinstance(part, ResolvedCapsule))

    @property
    def blobs(self) -> tuple[ResolvedBlob, ...]:
        """The rounded masses among its parts, in order."""
        return tuple(part for part in self.parts if isinstance(part, ResolvedBlob))

    @property
    def shapes(self) -> tuple[ResolvedShape, ...]:
        """The outlines among its parts, in order."""
        return tuple(part for part in self.parts if isinstance(part, ResolvedShape))

    @property
    def bounds(self) -> BBox:
        """Axis-aligned bounds of the posed silhouette."""
        xs = [point.x for point in self.hull]
        ys = [point.y for point in self.hull]
        return BBox(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def anchor(self, name: str) -> Point:
        """Look up one named attachment point in panel coordinates.

        Args:
            name: An anchor the puppet declared -- `mouth` and `eyes` are the ones the
                compiler itself relies on.

        Returns:
            Where that anchor ended up after posing, scaling and mirroring.

        Raises:
            KeyError: This puppet declares no anchor by that name.
        """
        if name not in self.anchors:
            raise KeyError(
                f"puppet '{echo(self.name)}' has no anchor '{echo(name)}'; has "
                f"{echo_names(self.anchors)}"
            )
        return self.anchors[name]


#: The crop lines from the top of the head down.
_DOWN = tuple(Landmark)


def crop_below(lines: Container[Landmark], landmark: Landmark) -> Landmark:
    """`landmark` if it is one of `lines`, or else the next of them below it, or `feet`."""
    below = _DOWN[_DOWN.index(landmark) :]
    return next((each for each in below if each in lines), Landmark.FEET)


@dataclass(frozen=True, slots=True)
class Stature:
    """How tall a puppet is in one pose: all a camera or a ground line knows of the figure.

    All its lengths are in the puppet's own units. Normative: `docs/reference/shot_types.md`,
    "A figure in a pose".

    Attributes:
        name: The puppet's name.
        landmarks: The crop lines, down from the top of the head as posed. `feet` is the floor
            the pose rests on, and a line that would leave out next to nothing is not there.
        declared: The crop lines of the puppet standing, as its file declares them.
        root: How far below the top of the head as posed the root joint is.
        overhang: How far below the floor the drawing goes: the round caps of its legs.
        rise: How far above the top of the head the body goes: a back, hips or legs.
        reach: How far above the top of the head the drawing goes, raised arms and all.
        length: What a shot of the whole figure measures: its height from the floor, or its
            length where it is longer than high, up to its height standing.

    Example:
        >>> from scenet import Landmark, default_library
        >>> from scenet.assets.kinematics import stature
        >>> alice = stature(default_library().get("alice"), "arms_crossed")
        >>> alice.landmarks[Landmark.FEET], round(alice.overhang, 2)
        (750.0, 14.0)
    """

    name: str
    landmarks: dict[Landmark, float]
    declared: Mapping[Landmark, float]
    root: float
    overhang: float
    rise: float
    reach: float
    length: float

    @property
    def standing(self) -> float:
        """How far below the top of the head the feet are when the puppet stands."""
        return self.declared[Landmark.FEET] - self.declared[Landmark.HEAD_TOP]

    def above_floor(self, *, whole: bool) -> float:
        """How far above the floor the top a shot leaves its headroom over is.

        That of the body in a shot of the whole figure, and of the head in a closer one.
        """
        head = self.landmarks[Landmark.FEET] - self.landmarks[Landmark.HEAD_TOP]
        return head + self.rise if whole else head

    def crop_landmark(self, landmark: Landmark) -> Landmark:
        """The landmark a shot that crops at `landmark` crops this figure at.

        The landmark itself if the figure has it, or else the next one it has below: the shot
        shows more of the body, never less. A person standing has every one, so a shot crops
        them where it says. `feet` is the lowest, which every figure has.
        """
        return crop_below(self.landmarks, landmark)


def _rotate(dx: float, dy: float, degrees: float) -> tuple[float, float]:
    rad = math.radians(degrees)
    cos, sin = math.cos(rad), math.sin(rad)
    return dx * cos - dy * sin, dx * sin + dy * cos


#: How many points of a smooth outline are drawn for each of its corners.
SAMPLES_PER_CORNER = 8


def _smoothed(corners: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...]:
    """A closed curve through the middle of each side, sampled: one parabola to a corner.

    The parabola at a corner starts at the middle of the side before it and ends at the middle
    of the side after, heading along each, so one runs into the next with no kink. It never
    leaves the triangle those three points make, so neither does the curve leave the corners'
    own hull. Additions and multiplications only, a fixed number of points to a corner: the
    same digits on every platform.
    """
    points: list[tuple[float, float]] = []
    for index, (x, y) in enumerate(corners):
        before, after = corners[index - 1], corners[(index + 1) % len(corners)]
        start = ((before[0] + x) * 0.5, (before[1] + y) * 0.5)
        end = ((x + after[0]) * 0.5, (y + after[1]) * 0.5)
        for step in range(SAMPLES_PER_CORNER):
            t = step / SAMPLES_PER_CORNER
            rest = 1.0 - t
            first, middle, last = rest * rest, 2.0 * rest * t, t * t
            points.append(
                (
                    first * start[0] + middle * x + last * end[0],
                    first * start[1] + middle * y + last * end[1],
                )
            )
    return tuple(points)


def _topological_order(spec: PuppetSpec) -> list[str]:
    """Joints ordered parents-first, sorted at each level.

    Sorted rather than insertion-ordered so that the traversal -- and therefore any
    floating-point accumulation -- is identical on every run, which determinism
    requires.
    """
    children: dict[str | None, list[str]] = {}
    for name, joint in spec.joints.items():
        children.setdefault(joint.parent, []).append(name)
    for siblings in children.values():
        siblings.sort()

    order: list[str] = []
    stack = [spec.root]
    while stack:
        node = stack.pop()
        order.append(node)
        stack.extend(reversed(children.get(node, [])))
    return order


def solve_pose(spec: PuppetSpec, pose: str) -> tuple[dict[str, Point], dict[str, float]]:
    """Resolve joint positions in the puppet's own units, root at the origin.

    Returns the joint positions and the accumulated world angle at each joint, the
    latter being what anchors and gaze need in order to ride along with rotation.
    """
    angles = spec.pose_angles(pose)
    positions: dict[str, Point] = {}
    accumulated: dict[str, float] = {}

    for name in _topological_order(spec):
        joint = spec.joints[name]
        local_angle = angles.get(name, 0.0)
        if joint.parent is None:
            accumulated[name] = local_angle
            positions[name] = Point(0.0, 0.0)
            continue
        accumulated[name] = accumulated[joint.parent] + local_angle
        dx, dy = _rotate(joint.offset[0], joint.offset[1], accumulated[name])
        positions[name] = positions[joint.parent].translated(dx, dy)

    return positions, accumulated


#: Decimal places, in head heights, a length taken from a pose is rounded to. Far above what a
#: sum of sines and cosines differs by from one platform to another, and far below a pixel.
_POSED_PLACES = 9

#: How much of the body, in head heights, a crop line leaves out of the shot, or half of what it
#: does when the puppet stands if that is less. With less to leave out, the shot is the full shot,
#: and the line is not there. A pose that moves nothing keeps them all.
_LEFT_OUT = 0.5

#: The crop lines on the head itself, which no pose brings down to the floor.
_ON_THE_HEAD = frozenset({Landmark.HEAD_TOP, Landmark.EYES, Landmark.CHIN})


def _drawn(
    spec: PuppetSpec,
    joints: dict[str, Point],
    offset_from: Callable[[str, tuple[float, float]], Point],
    scale: float,
) -> list[ResolvedPart]:
    """Every part of a puppet where a pose puts it, in the frame `joints` are in."""
    parts: list[ResolvedPart] = []
    for part in spec.parts:
        if isinstance(part, BonePart):
            parts.append(
                ResolvedCapsule(
                    start=joints[part.from_joint],
                    end=joints[part.to_joint],
                    width=part.width * scale,
                )
            )
        elif isinstance(part, ShapePart):
            across, down = part.offset
            corners = _smoothed(part.points) if part.smooth else part.points
            parts.append(
                ResolvedShape(
                    tuple(offset_from(part.at, (x + across, y + down)) for x, y in corners)
                )
            )
        else:
            parts.append(
                ResolvedBlob(centre=offset_from(part.at, part.offset), radius=part.radius * scale)
            )
    return parts


def _lowest(part: ResolvedPart) -> float:
    """How far down a part's ink goes: to the bottom of its round ends, where it has them."""
    if isinstance(part, ResolvedCapsule):
        return max(part.start.y, part.end.y) + part.width / 2
    if isinstance(part, ResolvedBlob):
        return part.centre.y + part.radius
    return max(point.y for point in part.points)


def _in_own_units(spec: PuppetSpec, pose: str) -> tuple[list[ResolvedPart], float]:
    """The puppet's parts in a pose, its root at the origin, and how far down its face is."""
    joints, accumulated = solve_pose(spec, pose)

    def offset_from(joint: str, offset: tuple[float, float]) -> Point:
        dx, dy = _rotate(offset[0], offset[1], accumulated[joint])
        return joints[joint].translated(dx, dy)

    return _drawn(spec, joints, offset_from, 1.0), offset_from(spec.face.joint, spec.face.offset).y


def _head_and_body(spec: PuppetSpec, legs: list[Part]) -> tuple[set[str], set[str]]:
    """The joints of the head, which turn with the face, and those of the body.

    The body is every joint from the root to the face, and from the root to a part of `legs`,
    those that reach the `feet` line. What is in neither set is an arm, a tail, or a thing held.
    """

    def up_from(joint: str | None) -> list[str]:
        chain: list[str] = []
        while joint is not None:
            chain.append(joint)
            joint = spec.joints[joint].parent
        return chain

    head = {joint for joint in spec.joints if spec.face.joint in up_from(joint)}
    ends = [spec.face.joint, *(joint for part in legs for joint in _joints_of(part))]
    return head, {joint for end in ends for joint in up_from(end)} - head


def _joints_of(part: Part) -> tuple[str, ...]:
    """The joints a part is drawn on: both ends of a bone, or the one a shape turns with."""
    return (part.from_joint, part.to_joint) if isinstance(part, BonePart) else (part.at,)


def stature(spec: PuppetSpec, pose: str) -> Stature:
    """Measure how tall a puppet is in a pose.

    The head moves by as much as the centre of the face does from `standing_neutral`. The floor
    is where the lowest part rests. A part that reaches the `feet` line when the puppet stands
    keeps the overhang it has there, so a sole is on the floor and its round cap below it, as
    when standing; any other part, a knee or a hand, rests on the line. The floor is found as a
    difference for each part, so one the pose does not move gives exactly nothing. A puppet not
    drawn down to its feet, a bust, has no part to say where the floor is and keeps its line.

    What goes above the head is measured part by part too, less what it does standing, so that
    ears or a crest above the `head_top` line count for nothing.

    Args:
        spec: The puppet.
        pose: One of its poses.

    Returns:
        Its lengths in that pose, those it declares where the pose moves neither head nor feet.

    Raises:
        UnknownPoseError: This puppet has no pose by that name.

    Example:
        >>> from scenet import Landmark, default_library
        >>> from scenet.assets.kinematics import stature
        >>> alice = default_library().get("alice")
        >>> stature(alice, "pointing").landmarks == alice.landmarks
        True
    """
    standing, standing_face = _in_own_units(spec, DEFAULT_POSE)
    # Most figures stand, and are not posed twice for it.
    posed, face = (standing, standing_face) if pose == DEFAULT_POSE else _in_own_units(spec, pose)
    head = spec.units_per_head

    def rounded(length: float) -> float:
        return round(length / head, _POSED_PLACES) * head

    top, feet = spec.landmarks[Landmark.HEAD_TOP], spec.landmarks[Landmark.FEET]
    root = spec.landmarks[spec.root_landmark]
    line = feet - root
    dropped = face - standing_face
    drop = rounded(dropped)

    # How far each part is above where it would be standing on the floor. The least is how far
    # the floor comes up to meet the figure, or goes down, for a part below the line.
    lifts: list[float] = []
    legs: list[Part] = []
    for part, before, after in zip(
        spec.parts, map(_lowest, standing), map(_lowest, posed), strict=True
    ):
        on_the_line = rounded(before - line) >= 0
        if on_the_line:
            legs.append(part)
        lifts.append((before if on_the_line else line) - after)
    lifted = min(lifts) if legs else 0.0
    lift = rounded(lifted)

    chin = spec.landmarks[Landmark.CHIN]
    floor = max(feet - drop - lift, chin)

    # The outline, not the ink, since the outline is what must be in the panel.
    on_the_head, on_the_body = _head_and_body(spec, legs)
    crown = top - root
    rise = reach = 0.0
    across: list[float] = []
    outline = -math.inf
    for part, before, after in zip(spec.parts, standing, posed, strict=True):
        was, now = _outline_points([before], []), _outline_points([after], [])
        joints = set(_joints_of(part))
        outline = max(outline, *(point.y for point in now))
        above = crown + dropped - min(point.y for point in now)
        above -= max(0.0, crown - min(point.y for point in was))
        if joints <= on_the_body:
            rise = max(rise, above)
        if not joints <= on_the_head:
            reach = max(reach, above)
        if joints <= on_the_body | on_the_head:
            across += [point.x for point in now]
    rise = rounded(rise) if legs else 0.0
    length = floor + rise
    if legs:
        length = max(length, min(rounded(max(across) - min(across)), feet - top))

    landmarks = {
        landmark: down
        for landmark, down in spec.landmarks.items()
        if landmark in _ON_THE_HEAD or length - down >= min(_LEFT_OUT * head, (feet - down) / 2)
    }
    landmarks[Landmark.FEET] = floor
    # Below the floor before that was rounded, so that the same overhang is the same number.
    overhang = outline - max(line - lifted, chin - root + dropped) if posed else 0.0
    return Stature(
        name=spec.name,
        landmarks=landmarks,
        declared=spec.landmarks,
        root=root - drop,
        overhang=rounded(overhang),
        rise=rise,
        reach=rounded(reach),
        length=length,
    )


def resolve(
    spec: PuppetSpec,
    *,
    pose: str,
    facing_right: bool,
    scale: float,
    origin: Point,
    expression: str = "neutral",
    measured: Stature | None = None,
) -> ResolvedPuppet:
    """Pose, mirror, scale and place a puppet.

    `origin` is where the puppet's root joint lands in panel coordinates. Mirroring
    happens in the puppet's own frame before scaling, so a mirrored figure is the
    exact reflection of the original rather than being offset by rounding.

    `expression` selects which face is drawn. It is validated and carried here, but
    the states it names are not applied until the marks are built -- feature *points*
    are where the anatomy is, and are the same whatever the face is doing.

    `measured` is the puppet's :func:`stature` in this pose, from a caller that has it: to
    measure it poses the puppet twice more, so a panel measures each figure once.
    """
    if spec.expressions:
        spec.expression_states(expression)
    local, accumulated = solve_pose(spec, pose)
    mirror = 1.0 if facing_right else -1.0

    def to_panel(point: Point) -> Point:
        return Point(origin.x + mirror * point.x * scale, origin.y + point.y * scale)

    def offset_from(joint: str, offset: tuple[float, float]) -> Point:
        dx, dy = _rotate(offset[0], offset[1], accumulated[joint])
        return to_panel(local[joint].translated(dx, dy))

    joints = {name: to_panel(point) for name, point in local.items()}
    anchors = {
        name: offset_from(anchor.joint, anchor.offset) for name, anchor in spec.anchors.items()
    }

    parts = _drawn(spec, joints, offset_from, scale)

    face_centre = offset_from(spec.face.joint, spec.face.offset)
    face = Circle(face_centre.x, face_centre.y, spec.face.radius * scale)
    features = {
        feature: ResolvedFeature(
            centre=offset_from(feature_spec.joint, feature_spec.offset),
            size=feature_spec.size * scale,
        )
        for feature, feature_spec in spec.face.features.items()
    }

    gaze_origin = anchors[spec.gaze.origin]
    forward_dx, forward_dy = _rotate(1.0, 0.0, accumulated[spec.face.joint])
    gaze = Vector(mirror * forward_dx, forward_dy).normalised()

    return ResolvedPuppet(
        name=spec.name,
        pose=pose,
        facing_right=facing_right,
        scale=scale,
        joints=joints,
        anchors=anchors,
        landmarks=_landmarks_in_panel(measured or stature(spec, pose), origin.y, scale),
        parts=tuple(parts),
        face=face,
        gaze=gaze if gaze.length else Vector(mirror, 0.0),
        hull=convex_hull(_outline_points(parts, [gaze_origin])),
        expression=expression,
        features=features,
    )


def _landmarks_in_panel(posed: Stature, origin_y: float, scale: float) -> dict[Landmark, float]:
    """Landmark heights as absolute panel y coordinates.

    Landmarks are measured downward from the top of the head, while the skeleton is
    built outward from the root joint. `Stature.root` says where those two frames
    meet in this pose, and this converts between them.
    """
    return {
        landmark: origin_y + (value - posed.root) * scale
        for landmark, value in posed.landmarks.items()
    }


def _outline_points(parts: list[ResolvedPart], extra: list[Point]) -> list[Point]:
    """Sample points covering the drawn silhouette.

    A shape gives every point it is drawn through. Capsule ends are expanded to their four
    corners plus the rounded cap extremes, so the hull encloses the stroke rather than only
    its centreline -- otherwise balloons would be allowed to overlap limbs by half a stroke
    width.
    """
    points: list[Point] = list(extra)
    for shape in parts:
        if isinstance(shape, ResolvedShape):
            points.extend(shape.points)
    for capsule in parts:
        if not isinstance(capsule, ResolvedCapsule):
            continue
        dx = capsule.end.x - capsule.start.x
        dy = capsule.end.y - capsule.start.y
        length = math.hypot(dx, dy)
        half = capsule.width / 2
        if length == 0:
            points.extend(
                [
                    capsule.start.translated(half, half),
                    capsule.start.translated(-half, half),
                    capsule.start.translated(half, -half),
                    capsule.start.translated(-half, -half),
                ]
            )
            continue
        # Unit normal, and the unit direction used to extend past the rounded caps.
        nx, ny = -dy / length * half, dx / length * half
        ex, ey = dx / length * half, dy / length * half
        for end, sign in ((capsule.start, -1.0), (capsule.end, 1.0)):
            base = end.translated(sign * ex, sign * ey)
            points.append(base.translated(nx, ny))
            points.append(base.translated(-nx, -ny))
    for blob in parts:
        if not isinstance(blob, ResolvedBlob):
            continue
        r = blob.radius
        points.extend(
            [
                blob.centre.translated(r, 0),
                blob.centre.translated(-r, 0),
                blob.centre.translated(0, r),
                blob.centre.translated(0, -r),
                blob.centre.translated(r * 0.7071, r * 0.7071),
                blob.centre.translated(-r * 0.7071, r * 0.7071),
                blob.centre.translated(r * 0.7071, -r * 0.7071),
                blob.centre.translated(-r * 0.7071, -r * 0.7071),
            ]
        )
    return points


def convex_hull(points: list[Point]) -> tuple[Point, ...]:
    """Andrew's monotone chain, returning hull vertices counter-clockwise.

    Implemented here rather than delegated to shapely because it runs on a handful of
    points per actor and the result must be bit-for-bit reproducible; shapely is
    reserved for the genuinely hard polygon work in balloon placement.
    """
    unique = sorted({(point.x, point.y) for point in points})
    if len(unique) <= 2:
        return tuple(Point(x, y) for x, y in unique)

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for point in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)

    upper: list[tuple[float, float]] = []
    for point in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)

    return tuple(Point(x, y) for x, y in lower[:-1] + upper[:-1])
