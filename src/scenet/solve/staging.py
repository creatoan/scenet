"""Horizontal placement, vertical grounding and draw order.

This is where Cassowary earns its place. The arithmetic is trivial -- centring a
figure on a third is one division -- but the *conflicts* are not. Two actors both
asked to stand centre must be pushed apart; a crowded panel must let figures bleed off
the edge rather than overlap. Expressed as priorities, that resolves itself. Written
by hand it becomes an ever-growing cascade of special cases.

Priorities used::

  required  actors never overlap, and keep their declared left-to-right order
  framing   each actor's face, as drawn, stays inside the panel
  strong    actors stay inside the panel
  weak      actors sit on their requested anchor

Bounds are deliberately *strong* rather than required. Letting a figure bleed past the
panel edge is ordinary comics practice, and far better than refusing to compile a
crowded panel. A face is held in above them: a close shot of a figure wider than the panel
lets its body, a pointing arm or a dog's tail run off an edge, never its head.
"""

import math
from dataclasses import dataclass, replace
from itertools import pairwise

from kiwisolver import Solver, UnsatisfiableConstraint, Variable, strength

from scenet.assets.contract import Landmark, PuppetLibrary, PuppetSpec
from scenet.assets.kinematics import ResolvedPuppet, Stature, resolve, stature
from scenet.errors import LayoutError
from scenet.geom import Point
from scenet.ir import AnchorX, Facing, PanelIR, Predicate, ShotType, Side
from scenet.solve.camera import (
    SHOT_TABLE,
    CameraSolution,
    Retreat,
    headroom_for,
    solve_camera,
)

# Where each anchor sits, as a fraction of panel width. The edge anchors are inset
# rather than flush so that "left_edge" still leaves a sliver of margin, which reads
# as deliberate composition rather than as an accident.
ANCHOR_FRACTIONS: dict[AnchorX, float] = {
    AnchorX.LEFT_EDGE: 0.12,
    AnchorX.LEFT_THIRD: 1.0 / 3.0,
    AnchorX.CENTRE: 0.5,
    AnchorX.RIGHT_THIRD: 2.0 / 3.0,
    AnchorX.RIGHT_EDGE: 0.88,
}

# Clear space between neighbouring actors, as a fraction of panel width.
MIN_GAP_FRACTION = 0.015

# When retreating the camera to fit the cast, aim slightly inside the usable width.
# Fitting exactly puts the outermost figures flush against both panel edges, which
# reads as cramped rather than composed -- and lands the bounds constraint precisely
# on a floating-point boundary, where it may or may not be satisfied.
FIT_SLACK = 0.96

# Decimal places a solved position is snapped to as it leaves the solver. kiwisolver
# keys its internal maps by object address, so one system solved twice can come back a
# few ulps apart -- 352.33318181818186, then 352.33318181818174 -- and a coordinate
# derived from it that sits on a rounding boundary then prints as 247.95 one time and
# 247.96 the next. A millionth of a unit is far above that noise and far below anything
# the output can show, so both answers snap to the same number.
SOLVED_PLACES = 6

# Above `strong`, so that a face stays inside the panel when the figure's bounds cannot: a
# dog's head is at one end of its body, and a person pointing at a close shot reaches far to
# one side, so centring the hull puts the head past the edge. Below `required`, which only
# non-overlap is. What is held is the face as drawn -- its disc cut to the silhouette's own
# left and right -- and nothing wider, so a hull that fits is placed exactly as before: the
# hold is implied by the bounds then (#651).
FRAMING = strength.create(10.0, 0.0, 0.0)


@dataclass(frozen=True, slots=True)
class Placement:
    """Where one actor's root joint ends up, and how it is drawn."""

    actor_id: str
    reference: str
    pose: str
    expression: str
    x: float
    y: float
    scale: float
    facing_right: bool
    depth: int
    #: How tall the figure is in its pose, measured once for the panel.
    stature: Stature

    @property
    def origin(self) -> Point:
        """Where this actor's root joint lands, as a point."""
        return Point(self.x, self.y)


@dataclass(frozen=True, slots=True)
class _Extent:
    """How far an actor's silhouette, and its face as drawn, are from its root joint.

    The face as drawn is its disc cut to the silhouette's own left and right: a disc that
    reaches past the outline is not drawn there, and holding that part in the panel would
    move a figure whose drawing already fits.
    """

    left: float
    right: float
    face_left: float
    face_right: float

    @property
    def centre_offset(self) -> float:
        return (self.left + self.right) / 2

    @property
    def face_centre(self) -> float:
        return (self.face_left + self.face_right) / 2

    def face_half_width(self, usable: float) -> float:
        """Half the face's drawn width, but never more than half the usable width.

        A face drawn wider than the panel cannot be held inside it; capping the half width
        at half the room turns the two framing bounds into one point, the middle of the
        panel, so that face is centred rather than pushed to whichever edge wins.
        """
        return min((self.face_right - self.face_left) / 2, usable / 2)


def _extent_of(posed: ResolvedPuppet, origin: Point) -> _Extent:
    bounds = posed.bounds
    face = posed.face
    return _Extent(
        left=bounds.x - origin.x,
        right=bounds.right - origin.x,
        face_left=max(face.cx - face.r, bounds.x) - origin.x,
        face_right=min(face.cx + face.r, bounds.right) - origin.x,
    )


def horizontal_order(panel: PanelIR) -> tuple[str, ...]:
    """A total left-to-right order over the cast.

    Declared `left_of` relations are honoured; everything else is broken by anchor
    position and then by actor id. The tiebreak matters more than it looks: the solver
    needs a *total* order to write non-overlap constraints against, and it must be the
    same total order on every run or the output stops being deterministic.
    """
    actors = set(panel.cast)
    successors: dict[str, set[str]] = {actor: set() for actor in actors}
    in_degree: dict[str, int] = dict.fromkeys(actors, 0)

    for left, right in panel.ordering_constraints():
        if right not in successors[left]:
            successors[left].add(right)
            in_degree[right] += 1

    def sort_key(actor: str) -> tuple[float, str]:
        return (ANCHOR_FRACTIONS[panel.cast[actor].at], actor)

    ready = sorted((actor for actor in actors if in_degree[actor] == 0), key=sort_key)
    order: list[str] = []
    while ready:
        actor = ready.pop(0)
        order.append(actor)
        for successor in sorted(successors[actor]):
            in_degree[successor] -= 1
            if in_degree[successor] == 0:
                ready.append(successor)
        ready.sort(key=sort_key)

    if len(order) != len(actors):
        # The IR validator rejects cycles, so reaching here means a new relation type
        # started contributing edges without updating that check.
        raise LayoutError("horizontal ordering is cyclic; this should have failed validation")
    return tuple(order)


def depth_order(panel: PanelIR) -> dict[str, int]:
    """Painter's order from `in_front_of` / `behind` relations.

    Depth is the longest chain of actors behind a given one, so anything not mentioned
    stays at zero and the common case adds no noise to the output.
    """
    behind: dict[str, set[str]] = {actor: set() for actor in panel.cast}
    for relation in panel.staging:
        if relation.predicate is Predicate.IN_FRONT_OF:
            behind[relation.subject].add(relation.object)
        elif relation.predicate is Predicate.BEHIND:
            behind[relation.object].add(relation.subject)

    depths: dict[str, int] = {}

    def depth_of(actor: str, seen: frozenset[str]) -> int:
        if actor in depths:
            return depths[actor]
        if actor in seen:
            raise LayoutError(f"depth ordering is cyclic around '{actor}'")
        value = 0
        for other in sorted(behind[actor]):
            value = max(value, depth_of(other, seen | {actor}) + 1)
        depths[actor] = value
        return value

    for actor in sorted(panel.cast):
        depth_of(actor, frozenset())
    return depths


def _shown_down_to(puppet: Stature, shot: ShotType) -> float:
    """How far above a shared floor the line is that a figure is shown at least down to.

    The line of the next closer shot, or the nearest the puppet declares above it, and never
    above the chin. In a pose that leaves the line out it is the next below, and the floor for
    somebody whose body goes up from their head.
    """
    lines = list(Landmark)
    closer = lines[max(lines.index(SHOT_TABLE[shot].crop) - 1, lines.index(Landmark.CHIN))]
    declared = [line for line in lines[: lines.index(closer) + 1] if line in puppet.declared]
    line = puppet.landmarks[puppet.crop_landmark(declared[-1])]
    return max(0.0, puppet.landmarks[Landmark.FEET] - line)


def _tops(members: list[Stature], *, whole: bool) -> tuple[float, float]:
    """How far above a shared floor the first member's top counts as being, and the tallest's.

    A first member who is seated counts as tall as beside each of the others when both stand, up
    to their own standing height, so that who is written first changes little.
    """
    first = members[0]
    beside = max(
        each.above_floor(whole=whole) - max(0.0, each.standing - first.standing) for each in members
    )
    counts = max(first.above_floor(whole=whole), min(first.standing, beside))
    return counts, max(each.above_floor(whole=whole) for each in members)


def _ground_line_limit(
    panel: PanelIR, puppets: dict[str, Stature], camera: CameraSolution
) -> tuple[float, Retreat]:
    """The largest scale at which every shared ground line keeps its figures in the frame.

    A line is where :func:`_vertical_placement` puts it: under the first member's head, or as
    low as the tallest head needs, whichever is lower. Each limit holds for both, so each is
    a bound on the one scale, and nothing is searched.

    - At a shot cropped at the feet, the line stays within the footroom, so everyone's feet
      are in.
    - At a tighter shot, every member shorter than the tallest is shown at least down to the
      line of the next closer shot. A shot of the feet shows more already. The limit takes one
      headroom at every such shot, the largest of theirs at this angle: with each shot's own,
      the limit would tighten from a rung to a closer one, and the closer shot would draw the
      cast smaller.

    Returns:
        The scale, infinite where no ground line limits it, and what it keeps in the frame.
    """
    height = camera.panel_height
    roomiest = max(
        camera.headroom,
        *(
            headroom_for(shot, panel.camera.angle)
            for shot, spec in SHOT_TABLE.items()
            if spec.crop is not Landmark.FEET
        ),
    )
    limit = math.inf
    for group in panel.ground_groups():
        members = [puppets[actor] for actor in panel.cast if actor in group]
        first, tallest = _tops(members, whole=camera.whole)
        if camera.whole:
            limit = min(
                limit,
                # As `solve_camera` computes the scale, so that the first member, when it
                # is the one the shot is composed on, is exactly at its limit.
                height * (1.0 - camera.headroom - camera.footroom) / first,
                height * (1.0 - camera.footroom) / tallest,
            )
            continue
        for puppet in members:
            if puppet.above_floor(whole=False) >= tallest:
                continue
            line = _shown_down_to(puppet, camera.shot)
            limit = min(limit, height / (tallest - line))
            # A head no higher than the line cannot hang that line below the panel.
            if first > line:
                limit = min(limit, height * (1.0 - roomiest) / (first - line))
    return limit, Retreat.FEET if camera.whole else Retreat.SHORTER


def _vertical_placement(
    panel: PanelIR, puppets: dict[str, Stature], camera: CameraSolution
) -> dict[str, float]:
    """Root-joint y for every actor.

    Actors sharing a ground line get their *feet* aligned, not their heads -- which is
    what lets two characters of different heights stand together convincingly. Each
    group's line hangs from the head of its first member in cast order, and is lowered
    where that would put the tallest member's head above the panel, or leave everyone in the
    air; actors in no group are framed alone.
    """
    ys: dict[str, float] = {}
    grouped: set[str] = set()

    for group in panel.ground_groups():
        # In the order the cast is written, which is part of the language.
        members = [actor for actor in panel.cast if actor in group]
        figures = [puppets[member] for member in members]
        first, tallest = _tops(figures, whole=camera.whole)
        hung = camera.ground_y_of(figures[0], camera.root_y_hung(figures[0], first))
        ground = max(hung, tallest * camera.scale)
        ground += camera.drop_to_rest(ground, max(puppet.overhang for puppet in figures))
        for member in members:
            ys[member] = camera.root_y_on_ground(puppets[member], ground)
            grouped.add(member)

    for actor in panel.cast:
        if actor not in grouped:
            # Beside others, no lower than its feet would be standing.
            feet = camera.head_top_y + puppets[actor].standing * camera.scale
            alone = len(panel.cast) == 1
            ys[actor] = camera.root_y_framed(puppets[actor], lowest=math.inf if alone else feet)
    return ys


def _width_limit(
    panel: PanelIR,
    puppets: dict[str, PuppetSpec],
    statures: dict[str, Stature],
    camera: CameraSolution,
) -> float:
    """The largest scale at which the whole cast fits across the frame.

    Without this, asking for a medium shot of two people produces two figures each
    wider than half the panel; non-overlap then shoves one of them off the edge. A
    real camera would move back instead, so that is what happens here -- see
    `CameraSolution.pulled_back_to` for why loosening the shot is the correct
    reading rather than a violation of it.

    **A lone figure is fitted only when the shot frames all of it.** The problem this
    solves for a cast is a non-overlap problem, and one actor cannot overlap anybody. A
    lone figure that is wider than the panel is simply framed tightly, which is what a
    close-up *is*: the head fills the frame and the shoulders run off both edges.
    Retreating there would make `close_up`, `big_close_up` and `extreme_close_up` all
    come out at roughly the same apparent size, which is the opposite of what the shot
    ladder means -- and it would contradict the rule that panel bounds are strong rather
    than required precisely so that figures may bleed off the edge. A shot that crops it
    at its feet, though, is one that shows the whole figure, and a quadruped wider than a
    narrow panel would otherwise lose its head and tail to a full shot.

    Silhouette widths scale linearly, so they are measured once at unit scale and the
    fitting scale follows directly. No search required.

    Returns:
        The scale, infinite where the width limits nothing.
    """
    if len(panel.cast) < 2:
        (actor,) = panel.cast
        if statures[actor].crop_landmark(SHOT_TABLE[camera.shot].crop) is not Landmark.FEET:
            return math.inf

    native_total = 0.0
    for actor, member in panel.cast.items():
        posed = resolve(
            puppets[actor],
            pose=member.pose,
            facing_right=True,
            scale=1.0,
            origin=Point(0.0, 0.0),
            measured=statures[actor],
        )
        native_total += posed.bounds.width

    usable = panel.panel.width - 2 * panel.panel.margin
    gaps = panel.panel.width * MIN_GAP_FRACTION * (len(panel.cast) - 1)
    room_for_figures = usable - gaps
    if room_for_figures <= 0 or native_total <= 0:
        # Gaps alone exceed the panel: nothing sensible to fit to, so leave the
        # requested framing alone and let the solver push figures off the edge.
        return math.inf
    return room_for_figures * FIT_SLACK / native_total


def _fit_cast_across_frame(
    panel: PanelIR,
    puppets: dict[str, PuppetSpec],
    statures: dict[str, Stature],
    camera: CameraSolution,
) -> CameraSolution:
    """Retreat the camera until the cast fits the frame, across it and on its ground lines.

    The tighter of the two limits is taken, in one retreat from the shot as asked, so that
    the share the note gives is of that shot. The width wins a tie. A shared ground that needs
    the camera further back than a full shot of the same cast has the full shot.
    """
    across = _width_limit(panel, puppets, statures, camera)
    on_the_ground, kept = _ground_line_limit(panel, statures, camera)
    if on_the_ground < camera.scale and not camera.whole:
        full = solve_camera(
            statures[next(iter(panel.cast))],
            shot=ShotType.FULL_SHOT,
            angle=panel.camera.angle,
            panel_height=camera.panel_height,
        )
        full = full.pulled_back_to(_ground_line_limit(panel, statures, full)[0])
        if on_the_ground < full.scale:
            on_the_ground = full.scale
            camera = replace(camera, headroom=full.headroom, footroom=full.footroom, whole=True)
    if on_the_ground < across:
        return camera.pulled_back_to(on_the_ground, kept)
    return camera.pulled_back_to(across)


def _facing_for(panel: PanelIR, actor: str, order: tuple[str, ...]) -> bool:
    """Resolve which way an actor turns.

    An explicit `facing` always wins. Otherwise `looking_at` turns the actor toward
    its target, using the declared left-to-right order rather than solved coordinates
    -- because facing has to be known *before* solving, since it changes the
    silhouette's width and therefore the constraints themselves. A target heard from off
    panel, on the left or the right, turns the actor to that side of the frame.
    """
    member = panel.cast[actor]
    targets = panel.gaze_targets()
    if actor in targets:
        target = targets[actor]
        if target in order and actor in order:
            return order.index(target) > order.index(actor)
        # Somebody heard from off panel, on a side the script named: turn that way. Above
        # or below the frame, or a side not yet decided, leaves the facing as it was.
        side = panel.off_panel_speakers().get(target)
        if side in (Side.LEFT, Side.RIGHT):
            return side is Side.RIGHT
    return member.facing is Facing.RIGHT


def solve_staging(
    panel: PanelIR, library: PuppetLibrary, camera: CameraSolution | None = None
) -> tuple[tuple[Placement, ...], CameraSolution]:
    """Resolve every actor's position, scale, facing and draw order."""
    if not panel.cast:
        raise LayoutError("panel has no cast; there is nothing to place")

    references = panel.puppets()
    puppets = {actor: library.get(references[actor]) for actor in panel.cast}
    # How tall each is in its pose: what the camera and the ground lines read of a figure.
    statures = {actor: stature(puppets[actor], panel.cast[actor].pose) for actor in panel.cast}

    if camera is None:
        # The reference is the first actor the author wrote, which is the one the
        # panel is about.
        first = next(iter(panel.cast))
        camera = solve_camera(
            statures[first],
            shot=panel.camera.shot,
            angle=panel.camera.angle,
            panel_height=panel.panel.height,
            named=references[first],
        )

    order = horizontal_order(panel)
    depths = depth_order(panel)
    camera = _fit_cast_across_frame(panel, puppets, statures, camera)
    ys = _vertical_placement(panel, statures, camera)
    facings = {actor: _facing_for(panel, actor, order) for actor in panel.cast}

    # Silhouette extents must be measured with the final facing and scale already
    # applied, because mirroring an asymmetric pose changes how far it reaches.
    extents: dict[str, _Extent] = {}
    for actor in panel.cast:
        origin = Point(0.0, ys[actor])
        posed = resolve(
            puppets[actor],
            pose=panel.cast[actor].pose,
            expression=panel.cast[actor].expression,
            facing_right=facings[actor],
            scale=camera.scale,
            origin=origin,
            measured=statures[actor],
        )
        extents[actor] = _extent_of(posed, origin)

    width = panel.panel.width
    margin = panel.panel.margin
    gap = width * MIN_GAP_FRACTION

    solver = Solver()
    variables = {actor: Variable(f"x_{actor}") for actor in panel.cast}

    for actor, variable in variables.items():
        extent = extents[actor]
        solver.addConstraint((variable + extent.left >= margin) | strength.strong)
        solver.addConstraint((variable + extent.right <= width - margin) | strength.strong)

        half = extent.face_half_width(width - 2 * margin)
        solver.addConstraint((variable + extent.face_centre - half >= margin) | FRAMING)
        solver.addConstraint((variable + extent.face_centre + half <= width - margin) | FRAMING)

        target = width * ANCHOR_FRACTIONS[panel.cast[actor].at]
        solver.addConstraint((variable + extent.centre_offset == target) | strength.weak)

    for left, right in pairwise(order):
        solver.addConstraint(
            (variables[left] + extents[left].right + gap <= variables[right] + extents[right].left)
            | strength.required
        )

    try:
        solver.updateVariables()
    except UnsatisfiableConstraint as exc:  # pragma: no cover -- only required
        # constraints can be unsatisfiable, and the only required ones are
        # non-overlap over an acyclic order, which is always solvable on an
        # unbounded line. Kept so a future required constraint fails legibly.
        raise LayoutError(
            "could not place the cast: the required non-overlap constraints conflict"
        ) from exc

    placements = tuple(
        Placement(
            actor_id=actor,
            reference=references[actor],
            pose=panel.cast[actor].pose,
            expression=panel.cast[actor].expression,
            x=round(variables[actor].value(), SOLVED_PLACES),
            y=ys[actor],
            scale=camera.scale,
            facing_right=facings[actor],
            depth=depths[actor],
            stature=statures[actor],
        )
        # Emitted in draw order, then by the left-to-right order, so the output
        # sequence is itself deterministic and reads naturally in a diff.
        for actor in sorted(panel.cast, key=lambda a: (depths[a], order.index(a)))
    )
    return placements, camera
