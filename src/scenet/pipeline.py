"""The compiler: source through IR to Panel Core.

Each stage is separable and independently testable, which is the point of having
tiers at all. The frontend never computes a coordinate, the solver never touches
artwork, and the emitter never makes a layout decision.
"""

import os
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from functools import partial
from os import PathLike
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError
from shapely.geometry import Point, Polygon

from scenet.assets.artwork import LoadedContract, load_contract, pictureless, undrawn
from scenet.assets.contract import (
    DEFAULT_POSE,
    BlobPart,
    BonePart,
    Fill,
    Landmark,
    LineWeight,
    PuppetLibrary,
    PuppetSpec,
    default_library,
    library_for,
)
from scenet.assets.emanata import SINGULAR, build_emanata
from scenet.assets.face import ResolvedDisc, ResolvedStroke, build_face
from scenet.assets.kinematics import (
    ResolvedBlob,
    ResolvedCapsule,
    ResolvedPart,
    ResolvedPuppet,
    resolve,
)
from scenet.assets.paint import GREYS, LINES, twin
from scenet.core import (
    Blob,
    BookCore,
    BookPanel,
    Capsule,
    CoreActor,
    CoreAtmosphere,
    CoreBackdrop,
    CoreBalloon,
    CoreCamera,
    CoreCaption,
    CoreFigure,
    CoreFont,
    CoreFrame,
    CoreGlyph,
    CoreImage,
    CoreMannequin,
    CoreMass,
    CoreParts,
    CoreRun,
    CoreSfx,
    CoreStreak,
    CoreVeil,
    Disc,
    FaceDisc,
    FaceMark,
    FaceStroke,
    PageCore,
    PanelCore,
    PartCapsule,
    PartDisc,
    PartPolygon,
    Tail,
    Transform,
    lettered_faces,
    point_pair,
    round_pairs,
    vector_pair,
)
from scenet.core_geometry import bbox_of, box_of, circle_of, disc_of
from scenet.errors import (
    PanelSyntaxError,
    RuleViolationError,
    ScenetError,
    SourceError,
    UnknownExpressionError,
    UnknownPoseError,
    UnknownPuppetError,
    compiling,
)
from scenet.findings import Diagnostic
from scenet.frontends.positions import DOCUMENT_START
from scenet.frontends.registry import Frontend, extensions, frontend_for, frontend_named
from scenet.geom import BBox, Vector, rounded
from scenet.geom import Point as GeomPoint
from scenet.images import SuppliedImage, load_image
from scenet.ir import (
    DocumentIR,
    Face,
    Fit,
    Mark,
    Palette,
    PanelIR,
    PanelSpec,
    SayEvent,
    SettingSpec,
    ShotType,
    Side,
)
from scenet.lettering import (
    MISSING_GLYPH_RULE,
    Font,
    Lettering,
    draw_lettering,
    measured,
    missing_glyphs,
    typeface_for,
)
from scenet.limits import LIMIT_RULE, Limits, exceeded
from scenet.paths import (
    Folder,
    read_document,
    reading_within,
    record_dependency,
    track_dependencies,
)
from scenet.places import place_of
from scenet.safe_yaml import echo, echo_few, echo_quoted
from scenet.solve.backdrop import ResolvedBackdrop, solve_backdrop
from scenet.solve.balloons import Crowding, place_script
from scenet.solve.camera import CameraSolution, Retreat
from scenet.solve.describe import describe, labels
from scenet.solve.figures import PlacedPicture, place_figures
from scenet.solve.lines import set_lines
from scenet.solve.page import Frame, lettering_height, resolve_frames
from scenet.solve.sfx import PlacedEffect
from scenet.solve.speakers import speaker_of
from scenet.solve.staging import Placement, solve_staging
from scenet.solve.text import SHIPPED_FACES, FontMetrics, TextBlock, Typeface

#: What each kind of compile note is called: a stable name, as a check's rule has one, by
#: which a gallery entry's `notes:` declares it while the sentence stays free to be
#: reworded. One name per kind of decision; `scenet.diagnostics.COMPILE_NOTES` explains each,
#: and the diagnostics reference gives each an entry.
CompileNoteRule = Literal[
    "camera-retreated",
    "curved-tail",
    "cropped-mouth",
    "cropped-marks",
    "cropped-feet",
    "inset-covers-face",
    "slant-cuts-face",
    "crowded-lettering",
    "italic-stand-in",
    "bold-italic-stand-in",
]

#: How a `camera-retreated` note ends, by what the camera stepped back for.
_RETREATED_SO: dict[Retreat, str] = {
    Retreat.WIDTH: "so the cast would fit across the panel",
    Retreat.SHORTER: (
        "so that every shorter figure on the shared ground line would be shown at least down to "
        "the line of the next closer shot"
    ),
    Retreat.FEET: (
        "so that everyone on the shared ground line would have their feet clear of the bottom edge"
    ),
}


def _compile_note(
    rule: CompileNoteRule, message: str, path: tuple[str | int, ...] = ()
) -> Diagnostic:
    """A note on something the compiler decided, at a path within its panel.

    `CompileResult.notes` says in which panel. Two notes of one rule in a panel need two
    paths, or their fingerprints are one.
    """
    return Diagnostic(rule=rule, message=message, path=path)


@dataclass(frozen=True, slots=True, kw_only=True)
class Trace:
    """What the solver worked out on the way to a panel's Core, kept for inspection.

    Unstable: what it holds, and the types of what it holds, are internal and outside
    semantic versioning, and any release may change them. Read the Core for what is promised.

    Attributes:
        camera: The framing the camera chose, or None for a panel whose cast a supplied
            picture draws: the artist framed it, and the camera does not run.
        placements: Where the solver stood each actor, before posing, in cast order.
        posed: Each actor's puppet, posed, scaled and placed, by actor id.
        cut_at_the_feet: The actors a long or full shot cuts at the feet, in cast order.
    """

    camera: CameraSolution | None
    placements: tuple[Placement, ...]
    posed: dict[str, ResolvedPuppet]
    cut_at_the_feet: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class CompileResult:
    r"""The compiled panel, with the intermediate results kept for inspection.

    Diagnostics -- notably whether the camera had to retreat to fit the cast -- are
    part of the result rather than log output, so tooling can surface them.

    Example:
        >>> from scenet import CompileResult, compile_panel, render
        >>> result = compile_panel(
        ...     "cast: {a: {reference: alice}}\nscript: [{say: {by: a, text: Hi.}}]"
        ... )
        >>> isinstance(result, CompileResult), result.notes
        (True, ())
        >>> svg = render(result.core, resources=result.resources)

    See Also:
        :class:`PanelCore <scenet.core.PanelCore>`, what `core` holds.
        :class:`Diagnostic <scenet.diagnostics.Diagnostic>`, what each of `notes` is.
    """

    #: The panel, resolved: the Panel Core every renderer draws.
    core: PanelCore
    #: What the solver worked out on the way: the camera, where each actor stood, each
    #: puppet posed. Unstable: internal, outside semantic versioning, as
    #: :class:`Trace <scenet.pipeline.Trace>` says.
    trace: Trace
    #: Every file the Core names by digest, each file's bytes: the fonts the lettering was
    #: measured in other than the faces Scenet ships -- a document's own, and the one given
    #: as `font=` -- and the supplied picture it was drawn over. Hand them to the renderer;
    #: it finds the shipped faces itself.
    resources: Mapping[str, bytes] = field(default_factory=dict)
    #: Faces the document named no file for, and what was used instead -- reported in
    #: `notes` only when something was actually set in one.
    _lettering_notes: tuple[Diagnostic, ...] = ()
    #: The path to the panel in its document, which every path of `notes` starts with. Not
    #: compared: where a panel was written is not what it compiled to.
    _path: tuple[str | int, ...] = field(default=(), compare=False)
    #: The document's file, for every one of `notes`; `None` for a text with no path. Not
    #: compared, as `_path` is not.
    _source: Path | None = field(default=None, compare=False)

    @property
    def notes(self) -> tuple[Diagnostic, ...]:
        """What the compiler decided in this panel that its source did not literally ask for.

        Returns:
            Zero or more findings of level `note`: a camera that retreated to fit the cast,
            a balloon tail that had to bend around a face, a mark drawn partly outside the
            panel. Each has a `rule`, one of `camera-retreated`, `curved-tail`,
            `cropped-mouth`, `cropped-marks`, `cropped-feet`, `inset-covers-face`,
            `slant-cuts-face`, `italic-stand-in` and `bold-italic-stand-in`, each explained
            in the diagnostics reference, and a `message`, the sentence that says so. Match
            on the rule, which stays when the sentence is reworded, and keep a case for one
            you do not know: a later release may add a name.

            Each says which panel it is about, as an error in that panel does: `panel` is
            its name and `path` starts with `("panels", name)`, or `None` and nothing for a
            document of one panel written alone. The path goes on to what the note is about:
            `("script", 0)` for the tail or the mouth of a balloon, `("cast", who)` for a
            face, `("cast", who, "marks", mark)` for a mark, by its name, and
            `("setting", "image", figure)` for the face of a figure nobody cast. A note
            about the whole panel ends at the panel. `source` is the document's file, or
            `None` for a text compiled with no `path=`. A decision is about the drawn panel
            and not about a place in the text, so `region` is `None`.

        These are returned rather than logged so that tooling can put them in front of
        the person who wrote the panel. A camera that silently retreats leaves you with
        a panel that is quietly not the shot you asked for, which you would eventually
        notice and have no way to explain.

        Example:
            >>> import scenet
            >>> crowded = scenet.compile_panel(
            ...     "{panel: {size: [600.0, 400.0]}, camera: {shot: close_up},"
            ...     " cast: {a: {reference: alice}, b: {reference: bob}},"
            ...     " staging: [a left_of b]}"
            ... )
            >>> [(note.rule, note.level) for note in crowded.notes]
            [('camera-retreated', 'note')]
        """
        notes: list[Diagnostic] = []
        camera = self.trace.camera
        if camera is not None and camera.was_pulled_back:
            notes.append(
                _compile_note(
                    rule="camera-retreated",
                    message=f"camera retreated to {camera.pullback:.0%} of the requested "
                    f"'{camera.shot.value}' framing {_RETREATED_SO[camera.retreated_for]}",
                )
            )
        if camera is not None and self.trace.cut_at_the_feet:
            notes.append(_cut_at_the_feet_note(camera, self.trace))
        for balloon in self.core.balloons:
            if balloon.tail.is_curved:
                notes.append(
                    _compile_note(
                        rule="curved-tail",
                        message=f"balloon {balloon.id} needed a curved tail to clear a face",
                        path=("script", balloon.order),
                    )
                )
        notes.extend(_cropped_mouths(self.core))
        # The camera frames by body landmarks and makes no room for emanata, which is
        # what keeps them from ever moving anybody. The cost is that a tight shot can
        # crop them, so say so: a mark that silently vanished is the same complaint as
        # a camera that silently retreated.
        for actor in self.core.actors:
            for named in actor.marks:
                mark = Mark(named)
                if _cropped(self.core, actor, mark):
                    notes.append(
                        _compile_note(
                            rule="cropped-marks",
                            message=f"{actor.id}'s {mark.value} run off the panel at this framing; "
                            "the camera makes no room for marks, so a looser shot shows more",
                            # By name: the marks were sorted when they were read, so a
                            # number would be another mark's in the document.
                            path=("cast", actor.id, "marks", mark.value),
                        )
                    )
        # An inset is drawn over the art, which does not move for it, so it can cover a
        # face as easily as a sky. The lettering keeps clear; the face cannot.
        for who, disc, path in _named_faces(self.core):
            face = circle_of(disc)
            if any(bbox_of(area).intersects_circle(face) for area in self.core.exclusions):
                notes.append(
                    _compile_note(
                        rule="inset-covers-face",
                        message=f"an inset covers {who}'s face; it is drawn over the art, "
                        "which does not move for it, so put the inset in another corner or "
                        "reframe the panel",
                        path=path,
                    )
                )
        # A slanted edge crops the art like a margin, and the camera does not know it is
        # there. Say so when it runs through a face.
        if self.core.outline is not None:
            edge = Polygon(self.core.outline)
            for who, face, path in _named_faces(self.core):
                if not edge.contains(Point(face.cx, face.cy).buffer(face.r)):
                    notes.append(
                        _compile_note(
                            rule="slant-cuts-face",
                            message=f"the slanted edge of this panel cuts across {who}'s face; "
                            "lean the tier less, or frame the shot so the face is clear of it",
                            path=path,
                        )
                    )
        notes.extend(self._lettering_notes)
        return tuple(
            # The panel is read from the path: `panel=None` asks for it to be read again.
            replace(note, panel=None, path=self._path + note.path, source=self._source)
            for note in notes
        )


def _cropped_mouths(core: PanelCore) -> list[Diagnostic]:
    """A note for each balloon whose speaker's mouth a picture's fit cropped out of the panel.

    A `cover` fit overhangs, and can crop a figure's mouth away. The tail then stops on the
    frame, aimed at it: correct, and worth knowing about.
    """
    notes: list[Diagnostic] = []
    mouths = {figure.actor: figure.mouth for figure in core.figures if figure.actor}
    for balloon in core.balloons:
        mouth = mouths.get(balloon.speaker)
        if mouth is not None and not (0 <= mouth[0] <= core.width and 0 <= mouth[1] <= core.height):
            notes.append(
                _compile_note(
                    rule="cropped-mouth",
                    message=f"{balloon.speaker}'s mouth is outside the panel, cropped by the "
                    f"picture's fit, so balloon {balloon.id}'s tail stops on the frame; "
                    "`fit: contain` shows the whole picture",
                    path=("script", balloon.order),
                )
            )
    return notes


def _cut_at_the_feet_note(camera: CameraSolution, trace: Trace) -> Diagnostic:
    """The one note that names every figure a long or full shot cuts at the feet."""
    first = echo(trace.placements[0].actor_id)
    names = ", ".join(echo_few(trace.cut_at_the_feet))
    return _compile_note(
        rule="cropped-feet",
        message=f"the feet of {names} are below the frame: the {camera.shot.value} is composed "
        f"on {first}, and a taller figure that shares no ground with {first} runs off the "
        "bottom; stand them on one ground with `ground_shared_with` under `staging:`, or ask "
        "for a tighter shot",
    )


#: How far past a line a solved position may be and still be on it: positions are snapped to a
#: millionth, and this is far above that and far below a pixel.
_SNAPPED = 1e-4

#: The shots that are asked for in order to show the whole body.
_SHOW_THE_FEET = frozenset({ShotType.LONG_SHOT, ShotType.FULL_SHOT})


def _below_the_frame(
    camera: CameraSolution,
    placements: Sequence[Placement],
    posed: dict[str, ResolvedPuppet],
    library: PuppetLibrary,
    top: float,
) -> tuple[str, ...]:
    """The actors a long or full shot cuts at the feet, in cast order.

    Args:
        camera: The framing, whose `shot` is the one asked for.
        placements: Where each actor stands, in cast order.
        posed: Each actor's puppet, posed and placed.
        library: Where each actor's puppet is found.
        top: Where the frame the reader sees begins: below 0 only in a bled panel.
    """
    if camera.shot not in _SHOW_THE_FEET:
        return ()
    bottom = top + camera.panel_height + _SNAPPED
    return tuple(
        placement.actor_id
        for placement in placements
        if posed[placement.actor_id].landmarks[Landmark.FEET] > bottom
        # A pose can fold the legs up into the frame, leaving nothing of them to cut.
        and posed[placement.actor_id].bounds.bottom > bottom
        and _drawn_with_feet(library.get(placement.reference))
    )


def _drawn_with_feet(puppet: PuppetSpec) -> bool:
    """Whether the puppet, standing, is drawn down to its feet line: a bust is not."""
    standing = resolve(
        puppet, pose=DEFAULT_POSE, facing_right=True, scale=1.0, origin=GeomPoint(0.0, 0.0)
    )
    return standing.bounds.bottom >= standing.landmarks[Landmark.FEET] - _SNAPPED


def _named_faces(core: PanelCore) -> list[tuple[str, Disc, tuple[str, ...]]]:
    """Every face in a panel, with whose it is and the path to them within the panel.

    Actors by id, figures by part or name. A figure nobody cast is in the picture alone.
    """
    return [
        *((actor.id, actor.face_exclusion, ("cast", actor.id)) for actor in core.actors),
        *(
            (figure.actor, figure.face_exclusion, ("cast", figure.actor))
            if figure.actor
            else (figure.figure, figure.face_exclusion, ("setting", "image", figure.figure))
            for figure in core.figures
        ),
    ]


def _cropped(core: PanelCore, actor: CoreActor, mark: Mark) -> bool:
    """Whether any part of one of an actor's marks is drawn outside the panel."""
    prefix = f"{SINGULAR[mark]}_"
    drawing = actor.drawing
    for drawn in drawing.emanata if drawing is not None else ():
        if not drawn.id.startswith(prefix):
            continue
        if isinstance(drawn, FaceDisc):
            (cx, cy), r = drawn.centre, drawn.radius
            extent = [(cx - r, cy - r), (cx + r, cy + r)]
        else:
            extent = list(drawn.points)
        if any(not (0 <= x <= core.width and 0 <= y <= core.height) for x, y in extent):
            return True
    return False


#: Which way to look for a voice from each side of the frame.
_TOWARDS = {
    Side.LEFT: Vector(-1.0, 0.0),
    Side.RIGHT: Vector(1.0, 0.0),
    Side.TOP: Vector(0.0, -1.0),
    Side.BOTTOM: Vector(0.0, 1.0),
}


def _sides_looked_to(panel: PanelIR, placements: Sequence[Placement]) -> dict[str, Side]:
    """The side of the frame each off-panel speaker somebody looks at is heard from.

    The side the script names, or else the one the first figure looking at them faces --
    so a voice with no side named comes from where the figure answering it looks, rather
    than from wherever its balloon happens to go.
    """
    heard = panel.off_panel_speakers()
    facing = {placement.actor_id: placement.facing_right for placement in placements}
    sides: dict[str, Side] = {}
    for actor, target in panel.gaze_targets().items():
        if target in heard and target not in sides:
            named = heard[target]
            sides[target] = named or (Side.RIGHT if facing[actor] else Side.LEFT)
    return sides


def _gaze_aims(
    panel: PanelIR,
    posed: dict[str, ResolvedPuppet],
    origins: dict[str, str],
    heard: Mapping[str, Side] | None = None,
) -> dict[str, Vector]:
    """Unit vectors from each looking character's eyes to what they are looking at.

    `looking_at` has always turned a figure toward its target and made the space in
    front of them expensive for a balloon. What it never did was show up on the face,
    because the only gaze vector available was the head's forward direction -- which,
    with no pose rotating the head, is the facing direction and nothing more. This is
    the real thing, and it is what the pupils follow.

    Args:
        panel: The validated panel, for its `looking_at` relations.
        posed: Every actor, already placed. Both ends of a gaze must be resolved
            before the vector between them exists, which is why this runs here.
        origins: Actor id to the anchor its puppet declares as the gaze origin.
        heard: Off-panel speaker to the side of the frame they are heard from. Looking
            at one is looking straight out of the frame on that side.

    Returns:
        Actor id to unit aim vector, for looking actors only.
    """
    aims: dict[str, Vector] = {}
    for actor, target in panel.gaze_targets().items():
        if target not in posed:
            side = (heard or {}).get(target)
            if side is not None:
                aims[actor] = _TOWARDS[side]
            continue
        looker, looked_at = posed[actor], posed[target]
        eyes = looker.anchors.get(origins[actor], looker.face.centre)
        towards = looked_at.face.centre
        aim = Vector(towards.x - eyes.x, towards.y - eyes.y)
        if aim.length:
            aims[actor] = aim.normalised()
    return aims


def _core_mark(mark: ResolvedStroke | ResolvedDisc) -> FaceMark:
    """Reduce one resolved mark, of a face or of its emanata, to its Core twin."""
    if isinstance(mark, ResolvedDisc):
        return FaceDisc(
            id=mark.id,
            centre=point_pair(mark.centre),
            radius=rounded(mark.radius),
            filled=mark.filled,
            width=rounded(mark.width),
        )
    return FaceStroke(
        id=mark.id,
        points=round_pairs(mark.points),
        width=rounded(mark.width),
        closed=mark.closed,
    )


def _core_drawing(
    spec: PuppetSpec,
    posed: ResolvedPuppet,
    face: Sequence[ResolvedStroke | ResolvedDisc],
    emanata: Sequence[ResolvedStroke | ResolvedDisc],
    palette: Palette,
) -> CoreMannequin | CoreParts:
    """How a figure is drawn: a mannequin when one can say it, else the parts it is made of.

    A mannequin is what a reader of format 2.0 draws, so a puppet that asks for nothing more
    stays one, and what it compiles to does not move.
    """
    face_marks = tuple(_core_mark(mark) for mark in face)
    marks = tuple(_core_mark(mark) for mark in emanata)
    if _is_a_mannequin(spec):
        return CoreMannequin(
            capsules=tuple(
                Capsule(
                    start=point_pair(capsule.start),
                    end=point_pair(capsule.end),
                    width=rounded(capsule.width),
                )
                for capsule in posed.capsules
            ),
            blobs=tuple(
                Blob(centre=point_pair(blob.centre), radius=rounded(blob.radius))
                for blob in posed.blobs
            ),
            face_marks=face_marks,
            emanata=marks,
        )
    return CoreParts(
        kind="parts",
        items=tuple(
            _core_part(
                drawn,
                fill=GREYS[part.fill],
                colour=twin(part.fill, part.hue) if palette is Palette.TINTED else "",
                line=LINES[part.line],
            )
            for part, drawn in zip(spec.parts, posed.parts, strict=True)
        ),
        face_marks=face_marks,
        emanata=marks,
    )


def _is_a_mannequin(spec: PuppetSpec) -> bool:
    """Whether a puppet is limbs, then masses, each filled and outlined as a mannequin's are.

    A hue rules it out in a mono panel too, so a panel drawn in grey is the same drawing as a
    tinted one with its colours taken out.
    """
    kinds = [type(part) for part in spec.parts]
    limbs = kinds.count(BonePart)
    return kinds == [BonePart] * limbs + [BlobPart] * (len(kinds) - limbs) and all(
        part.fill is Fill.FIGURE and part.hue is None and part.line is LineWeight.REGULAR
        for part in spec.parts
    )


def _core_part(
    drawn: ResolvedPart, *, fill: str, colour: str, line: float
) -> PartCapsule | PartDisc | PartPolygon:
    """Reduce one posed part to its Core twin, with what it is filled and outlined with."""
    if isinstance(drawn, ResolvedCapsule):
        return PartCapsule(
            shape="capsule",
            start=point_pair(drawn.start),
            end=point_pair(drawn.end),
            width=rounded(drawn.width),
            fill=fill,
            colour=colour,
            line=line,
        )
    if isinstance(drawn, ResolvedBlob):
        return PartDisc(
            shape="disc",
            centre=point_pair(drawn.centre),
            radius=rounded(drawn.radius),
            fill=fill,
            colour=colour,
            line=line,
        )
    return PartPolygon(
        shape="polygon", points=round_pairs(drawn.points), fill=fill, colour=colour, line=line
    )


def _core_sfx(effect: PlacedEffect) -> CoreSfx:
    """Reduce one placed sound effect to its Core twin, rounding as every tier boundary does."""
    zone = effect.zone.exterior.coords[:-1]
    return CoreSfx(
        id=effect.id,
        order=effect.order,
        text=effect.text,
        source=effect.source,
        font_size=rounded(effect.font_size),
        glyphs=tuple(
            CoreGlyph(
                char=glyph.character, origin=point_pair(glyph.origin), angle=rounded(glyph.angle)
            )
            for glyph in effect.glyphs
        ),
        zone=tuple((rounded(x), rounded(y)) for x, y in zone),
        fill=effect.fill,
        stroke=effect.stroke,
        stroke_width=rounded(effect.stroke_width),
        hollow=effect.hollow,
    )


def _lettered_in(lettering: Lettering, font: Font | None) -> Typeface:
    """The family a panel is lettered in: its own, with the font given as `font=` regular."""
    family = lettering.typeface
    return family if font is None else replace(family, regular=measured(font))


def _every_letter_drawn(
    panel: PanelIR,
    family: Typeface,
    error: type[PanelSyntaxError] = PanelSyntaxError,
    *,
    font: Font | None = None,
) -> None:
    """Refuse a text with a letter its face cannot draw, before anything is solved.

    Raises:
        PanelSyntaxError: Rule `missing-glyph`, at the first text with a character its face
            has no glyph for, a :exc:`ScriptSyntaxError <scenet.errors.ScriptSyntaxError>`
            for a comic script; or rule `font-file`, at the key of a face whose letter is
            past a bound or cannot be read.
        MalformedAssetError: Rule `font-file`, for such a letter of `font=`.
    """
    found = missing_glyphs(panel.script, family)
    if found:
        path, message = found[0]
        raise error(message, rule=MISSING_GLYPH_RULE, loc=path)
    draw_lettering(panel.script, family, panel.lettering.font, given=font is not None)


def _core_runs(block: TextBlock, base: Face) -> tuple[tuple[CoreRun, ...], ...]:
    """A block's runs as Panel Core records them: only when some line leaves its face.

    A balloon or caption with no emphasis records none, so its Core is byte-identical to
    what it was before emphasis existed, and the emitter draws each line whole.
    """
    if all(face is base for line in block.runs for _, face in line):
        return ()
    return tuple(tuple(CoreRun(text=text, face=face) for text, face in line) for line in block.runs)


def _declared_faces(family: Typeface) -> dict[Face, FontMetrics]:
    """The faces of a family that are not the shipped ones: what a renderer must be handed."""
    declared: dict[Face, FontMetrics] = {}
    for face in Face:
        chosen = getattr(family, face.value)
        if chosen is not None and chosen.path != SHIPPED_FACES[face]:
            declared[face] = chosen
    return declared


def _crowded_note(crowding: Crowding | None) -> tuple[Diagnostic, ...]:
    """Say what lettering that did not fit as it is normally set gave up to fit."""
    if crowding is None:
        return ()
    given_up: list[str] = []
    if crowding.rebroken:
        given_up.append("other line breaks")
    if crowding.packed:
        given_up.append("its boxes packed together")
    if crowding.tightened:
        given_up.append("less margin")
    if crowding.type_size is not None:
        size, normal = crowding.type_size
        given_up.append(f"type of {size:g} units instead of {normal:g}")
    if crowding.struck:
        given_up.append("words drawn over by a tail or a burst")
    if len(given_up) > 1:
        given_up[-2:] = [f"{given_up[-2]} and {given_up[-1]}"]
    return (
        _compile_note(
            rule="crowded-lettering",
            message="the lettering did not fit as it is normally set, so it is set with "
            f"{', '.join(given_up)}; use fewer words or a wider panel",
        ),
    )


def _stand_in_notes(
    core: PanelCore, lettering: Lettering, family: Typeface
) -> tuple[Diagnostic, ...]:
    """Say so when lettering was set in a face standing in for one the document did not name."""
    notes: list[Diagnostic] = []
    if lettering.stands_in(Face.ITALIC) and any(caption.italic for caption in core.captions):
        regular = family.face(Face.REGULAR)
        notes.append(
            _compile_note(
                rule="italic-stand-in",
                message="no italic face is named in lettering.font, so italic captions are set in "
                f"{echo(regular.family)} {echo(regular.style)}; name one as `italic:`",
            )
        )
    stressed = any(
        run.face is Face.BOLD_ITALIC
        for item in (*core.balloons, *core.captions)
        for line in item.runs
        for run in line
    )
    if lettering.stands_in(Face.BOLD_ITALIC) and stressed:
        used = family.face(Face.BOLD_ITALIC)
        notes.append(
            _compile_note(
                rule="bold-italic-stand-in",
                message="no bold italic face is named in lettering.font, so emphasis is set in "
                f"{echo(used.family)} {echo(used.style)}; name one as `bold_italic:`",
            )
        )
    return tuple(notes)


def _folder(source: Path | None, base: Folder | None) -> Folder | None:
    """The folder files a document names are read from: given, or the document's own."""
    if base is not None:
        return base
    return source.parent if source is not None else None


#: A fit, as SVG's `preserveAspectRatio` says it.
PRESERVE_ASPECT_RATIO: dict[Fit, Literal["xMidYMid slice", "xMidYMid meet"]] = {
    Fit.COVER: "xMidYMid slice",
    Fit.CONTAIN: "xMidYMid meet",
}


def _core_backdrop(
    backdrop: ResolvedBackdrop | None,
    image: SuppliedImage | None,
    setting: SettingSpec,
    keep_out: Sequence[Sequence[GeomPoint]] = (),
) -> CoreBackdrop | None:
    """Reduce a resolved backdrop to its serialisable Core twin.

    Rounding happens here, as it does for every other tier boundary, so that a Core
    document is byte-identical across platforms whose float formatting differs in the
    last digit. The picture's facts -- its path, type and digest -- join the rectangle
    the solver placed it in here, since the solver was told nothing but its size. The
    place and the hour are the setting's, except over a picture, which holds its own.
    """
    if backdrop is None:
        return None

    air = backdrop.atmosphere
    placed = backdrop.image
    return CoreBackdrop(
        horizon=None if backdrop.horizon is None else rounded(backdrop.horizon),
        image=None
        if placed is None or image is None
        else CoreImage(
            href=image.href,
            media_type=image.media_type,
            sha256=image.sha256,
            pixels=placed.pixels,
            fit=placed.fit,
            preserve_aspect_ratio=PRESERVE_ASPECT_RATIO[placed.fit],
            box=box_of(placed.box),
            keep_out=tuple(round_pairs(tuple(region)) for region in keep_out),
        ),
        seed=backdrop.seed,
        place=None if image is not None else place_of(setting.masses),
        time=None if image is not None else setting.time,
        masses=tuple(
            CoreMass(
                id=mass.id,
                kind=mass.kind,
                plane=mass.plane,
                depth=mass.depth,
                tone=mass.tone,
                polygon=round_pairs(mass.polygon),
                colour=mass.colour,
            )
            for mass in backdrop.masses
        ),
        atmosphere=None
        if air is None
        else CoreAtmosphere(
            time=air.time,
            weather=air.weather,
            tone=air.tone,
            veil=None
            if air.veil is None
            else CoreVeil(
                tone=air.veil.tone,
                opacity=air.veil.opacity,
                frequency=air.veil.frequency,
                octaves=air.veil.octaves,
                seed=air.veil.seed,
                colour=air.veil.colour,
            ),
            streaks=tuple(
                CoreStreak(start=point_pair(start), end=point_pair(end))
                for start, end in air.streaks
            ),
            flecks=tuple(disc_of(fleck) for fleck in air.flecks),
            streak_width=rounded(air.streak_width),
            fall_tone=air.fall_tone,
            colour=air.colour,
            fall_colour=air.fall_colour,
        ),
    )


def compile_ir(
    panel: PanelIR,
    *,
    library: PuppetLibrary | None = None,
    font: Font | None = None,
    base: Folder | None = None,
    root: Path | None = None,
) -> CompileResult:
    """Compile validated IR into Panel Core.

    Args:
        panel: The validated panel.
        library: Characters to draw from. Defaults to the two shipped puppets.
        font: A font to letter in, in place of the regular face the panel declares or the
            shipped one. Its bytes come back in `resources`.
        base: The folder the panel's document is in, which the font files and the
            picture it declares are read from -- or those files themselves, by the
            path it writes. Without one, a panel that names a file is refused.
        root: The folder every file the panel names must be inside. Defaults to the root
            of the compile it is part of; alone, to `base`.

    Returns:
        The compiled panel, with the files its Core names in `resources`.

    Raises:
        PanelSyntaxError: Rule `font-file`, for a declared font that cannot be read,
            `image-file`, for a picture, `artwork-contract`, for the contract beside a
            picture whose figures the panel casts, `unknown-figure`, for a figure the
            picture does not draw, `puppet-file`, for a puppet file a cast member
            names, or `missing-glyph`, for a letter the face cannot draw.
        UnknownPuppetError: A cast member's `reference` is no puppet the library holds.
        UnknownPoseError: A cast member's `pose` is none its puppet declares.
        UnknownExpressionError: A cast member's `expression` is none its puppet declares.
        BalloonPlacementError: A balloon or a caption has no legal place in the panel.
        SfxPlacementError: A sound effect has no legal place in the panel.
        LayoutError: The staging cannot be satisfied: a depth order that is a cycle.
        MalformedAssetError: Rule `font-file`: `font` was built field by field, not read
            with :meth:`Font.from_bytes <scenet.lettering.Font.from_bytes>`, or a letter of
            it is past a bound or cannot be read.

    Note:
        The IR is taken as validated: build it with the frontends, or with the models'
        own constructors, which validate as pydantic does.

        Deterministic: the same text, puppets and fonts give the same Core, byte for byte. A
        compile reads no file but those the document names, and those only from `base` or the
        folder of `source`; text with neither can name none. It is safe to call from several
        threads; see the Guarantees page for the caches they share.

    Example:
        >>> from scenet import CastMember, PanelIR, SayEvent, compile_ir
        >>> panel = PanelIR(
        ...     cast={"a": CastMember(reference="alice")},
        ...     script=(SayEvent(by="a", text="Built in Python."),),
        ... )
        >>> compile_ir(panel).core.balloons[0].lines
        ('Built in', 'Python.')

    See Also:
        :class:`PanelIR <scenet.ir.PanelIR>`, the scene graph it compiles.
        :func:`parse_panel <scenet.frontends.yaml_front.parse_panel>`, to make one from text.
    """
    with reading_within(root=root, base=base, source=None):
        return _compile_ir(panel, library=library, font=font, base=base)


def _cast_resolves(panel: PanelIR, library: PuppetLibrary) -> None:
    """Look every member's puppet, pose and expression up, before anything is solved.

    The solver looks each up where it needs it, deep in staging and posing, and knows no
    more of the document there than the name it was handed. Looked up first, a name the
    library or the puppet does not have is refused at the key that wrote it, as `scenet
    check` points at it.

    Raises:
        UnknownPuppetError: A member's `reference` is no puppet the library holds.
        UnknownPoseError: A member's `pose` is none its puppet declares.
        UnknownExpressionError: A member's `expression` is none its puppet declares.
    """
    for actor, reference in panel.puppets().items():
        member = panel.cast[actor]
        try:
            spec = library.get(reference)
        except UnknownPuppetError as exc:
            raise UnknownPuppetError(exc.detail, loc=("cast", actor, "reference")) from exc
        try:
            spec.pose_angles(member.pose)
        except UnknownPoseError as exc:
            raise UnknownPoseError(exc.detail, loc=("cast", actor, "pose")) from exc
        # Guarded as `resolve` guards it: a puppet that declares no expressions was never
        # asked to have `neutral`, which is what `CastMember.expression` defaults to.
        if not spec.expressions:
            continue
        try:
            spec.expression_states(member.expression)
        except UnknownExpressionError as exc:
            raise UnknownExpressionError(exc.detail, loc=("cast", actor, "expression")) from exc


def _compile_ir(
    panel: PanelIR,
    *,
    library: PuppetLibrary | None = None,
    font: Font | None = None,
    base: Folder | None = None,
    lettering_height: float | None = None,
    exclusions: Sequence[BBox] = (),
    outline: Sequence[tuple[float, float]] | None = None,
    staged_in: BBox | None = None,
    lettering_box: BBox | None = None,
    open_sides: tuple[Side, ...] = (),
) -> CompileResult:
    """The body of :func:`compile_ir`, inside its root, with what laying out a page passes in.

    A single panel leaves out every argument after `base`.

    Args:
        panel: The validated panel.
        library: Characters to draw from. Defaults to the two shipped puppets.
        font: A font to letter in, in place of the regular face.
        base: The folder the files the panel names are read from, or those files.
        lettering_height: The height type sizes are a fraction of, instead of the panel's
            own. A page passes the same value to every panel on it; a panel compiled on
            its own leaves it out. A panel that sets `lettering.size` letters at that size
            instead, and this is not consulted.
        exclusions: Areas no balloon or caption may touch, in panel units, because
            something is drawn over them -- on a page, the insets set into this panel.
            Nothing else moves for them: the art under an inset is drawn as usual.
        outline: The panel's border when it is not a rectangle -- on a page, a panel in a
            slanted tier -- in panel units. The panel is staged and framed in its bounding
            box as usual, and cropped to this; lettering stays inside it, a margin in.
        staged_in: For a panel that bleeds past the trim, the part of it the reader
            sees, in panel units: its cast is staged and framed there, as in a panel that
            size, so the trim never cuts a shot. Its art covers the whole panel.
        lettering_box: For a panel that bleeds, the box its lettering keeps inside, a
            margin in, in panel units: its frame as it was before bleeding.
        open_sides: For a panel that bleeds, the sides with no border.

    Returns:
        The compiled panel, as :func:`compile_ir` returns it.
    """
    # Read first: a font that cannot be read is the author's to fix, and is better said
    # before the solver spends anything on a panel it could not letter.
    lettering = typeface_for(panel.lettering, base)
    image = (
        load_image(panel.setting.image, base, loc=("setting", "image"))
        if panel.setting.image is not None
        else None
    )
    contract = _contract_for(panel, image, base)
    # A member whose `reference` names a file is drawn by it, filed under that reference,
    # so staging and posing look every member up by its reference as they always have.
    library = library_for(panel.puppets(), base, library or default_library())
    _cast_resolves(panel, library)
    family = _lettered_in(lettering, font)
    _every_letter_drawn(panel, family, font=font)
    # A cast the picture draws was framed and staged by the artist: the camera and staging
    # do not run, and nobody is posed.
    camera: CameraSolution | None
    if panel.drawn_by_its_picture or not panel.cast:
        # Nobody to frame: a cast the picture draws, or none at all -- an establishing
        # shot, an insert. The setting is drawn whole, whatever the shot.
        placements, camera = (), None
    elif staged_in is not None:
        # Staged and framed in what the reader sees, then moved into the bled frame.
        seen = PanelSpec(size=(staged_in.width, staged_in.height), margin=panel.panel.margin)
        placements, camera = solve_staging(panel.model_copy(update={"panel": seen}), library)
        placements = tuple(
            replace(placement, x=placement.x + staged_in.x, y=placement.y + staged_in.y)
            for placement in placements
        )
    else:
        placements, camera = solve_staging(panel, library)

    posed = {
        placement.actor_id: resolve(
            library.get(placement.reference),
            pose=placement.pose,
            expression=placement.expression,
            facing_right=placement.facing_right,
            scale=placement.scale,
            origin=placement.origin,
            measured=placement.stature,
        )
        for placement in placements
    }
    # Aiming has to happen here rather than in `resolve`, because where a character is
    # looking is a fact about two actors and is not known until both are placed. It is
    # still nothing to do with the solver: no constraint reads it, and it changes no
    # position -- it only turns the pupils.
    specs = {placement.actor_id: library.get(placement.reference) for placement in placements}
    heard = _sides_looked_to(panel, placements)
    aims = _gaze_aims(
        panel, posed, {actor: spec.gaze.origin for actor, spec in specs.items()}, heard
    )
    faces = {
        actor: build_face(
            posed[actor],
            spec.expression_states(posed[actor].expression),
            aims.get(actor),
            view=spec.face.view,
        )
        if spec.expressions
        else ()
        for actor, spec in specs.items()
    }
    # Emanata are drawn outside the head, so unlike the face they matter to placement:
    # each one's zone is a soft cost for every balloon and caption. They are still
    # resolved here, after staging, and never reach the hull -- marks move nobody.
    emanata = {actor: build_emanata(posed[actor], panel.cast[actor].marks) for actor in posed}

    # The backdrop is resolved against the whole panel, not the margined frame: artwork
    # bleeds to the edge and only lettering is kept inside a margin. It runs after
    # staging, which is what knows how deep the cast goes, and before placement, which
    # reads the masses as a soft cost.
    backdrop = solve_backdrop(
        panel.setting,
        BBox(0.0, 0.0, panel.panel.width, panel.panel.height),
        frontmost_actor=max((placement.depth for placement in placements), default=0),
        pixels=None if image is None else (image.width, image.height),
        palette=panel.palette,
    )

    picture = (
        place_figures(contract.contract, backdrop.image)
        if contract is not None and backdrop is not None and backdrop.image is not None
        else PlacedPicture()
    )
    playing = {figure: actor for actor, figure in panel.figures().items()}
    speakers = {actor: speaker_of(puppet) for actor, puppet in posed.items()}
    speakers.update(
        (playing[figure.name], figure.speaker)
        for figure in picture.figures
        if figure.name in playing
    )

    live = lettering_box or BBox(0.0, 0.0, panel.panel.width, panel.panel.height)
    frame = BBox(
        live.x + panel.panel.margin,
        live.y + panel.panel.margin,
        live.width - 2 * panel.panel.margin,
        live.height - 2 * panel.panel.margin,
    )
    # A line from off panel with no side named is heard from where whoever answers it
    # looks; with nobody looking, the solver takes the side nearer its balloon.
    script = tuple(
        event.model_copy(update={"off_panel": heard[event.by]})
        if isinstance(event, SayEvent) and event.off_panel is True and event.by in heard
        else event
        for event in panel.script
    )
    layout = place_script(
        script,
        speakers,
        frame,
        bystanders=[figure.speaker for figure in picture.figures if figure.name not in playing],
        keep_out=picture.keep_out,
        typeface=family,
        type_size=panel.lettering.size,
        lettering_height=lettering_height,
        backdrop=backdrop,
        emanata={actor: drawn.zones for actor, drawn in emanata.items() if drawn.zones},
        exclusions=exclusions,
        inside=_margined(outline, panel.panel.margin) if outline is not None else None,
        # The frame itself, which an off-panel speaker's tail ends on: lettering keeps
        # inside the margin, a pointer to somebody outside the panel does not.
        bounds=BBox(0.0, 0.0, panel.panel.width, panel.panel.height),
        outline=outline,
        direction=panel.direction,
        palette=panel.palette,
    )

    declared = _declared_faces(family)
    # The words it is read in, built here so the emitter copies them. Where a figure is
    # comes from its face, rounded as Panel Core records it; each label is indexed by
    # `order`, which is the script index, sound effects included.
    width = rounded(panel.panel.width)
    where = {
        placement.actor_id: rounded(posed[placement.actor_id].face.cx) for placement in placements
    }
    where.update(
        (playing[figure.name], rounded(figure.face.cx))
        for figure in picture.figures
        if figure.name in playing
    )
    said = labels(script, drawn=where)
    looked_at = panel.gaze_targets()
    balloons = tuple(
        CoreBalloon(
            id=balloon.id,
            speaker=balloon.speaker,
            order=balloon.order,
            kind=balloon.kind,
            box=box_of(balloon.box),
            lines=balloon.block.lines,
            font_size=rounded(balloon.block.font_size),
            line_height=rounded(balloon.block.line_height),
            setting=set_lines(
                box_of(balloon.box),
                balloon.block.lines,
                _core_runs(balloon.block, Face.REGULAR),
                font_size=rounded(balloon.block.font_size),
                line_height=rounded(balloon.block.line_height),
                base=Face.REGULAR,
                centred=True,
                family=family,
            ),
            tail=Tail(
                start=point_pair(balloon.tail.start),
                end=point_pair(balloon.tail.end),
                control=(point_pair(balloon.tail.control) if balloon.tail.control else None),
            ),
            runs=_core_runs(balloon.block, Face.REGULAR),
            off_panel=balloon.off_panel,
            label=said[balloon.order],
        )
        for balloon in layout.balloons
    )
    captions = tuple(
        CoreCaption(
            id=caption.id,
            order=caption.order,
            kind=caption.kind,
            box=box_of(caption.box),
            lines=caption.block.lines,
            font_size=rounded(caption.block.font_size),
            line_height=rounded(caption.block.line_height),
            italic=caption.kind.is_italic,
            setting=set_lines(
                box_of(caption.box),
                caption.block.lines,
                _core_runs(caption.block, Face.ITALIC if caption.kind.is_italic else Face.REGULAR),
                font_size=rounded(caption.block.font_size),
                line_height=rounded(caption.block.line_height),
                base=Face.ITALIC if caption.kind.is_italic else Face.REGULAR,
                centred=False,
                family=family,
            ),
            fill=caption.fill,
            ink=caption.ink,
            speaker=caption.speaker,
            colour=caption.colour,
            runs=_core_runs(caption.block, Face.ITALIC if caption.kind.is_italic else Face.REGULAR),
            label=said[caption.order],
        )
        for caption in layout.captions
    )
    sfx = tuple(
        _core_sfx(effect).model_copy(update={"label": said[effect.order]})
        for effect in layout.effects
    )
    core = PanelCore(
        width=width,
        height=rounded(panel.panel.height),
        actors=tuple(
            CoreActor(
                id=placement.actor_id,
                reference=placement.reference,
                pose=placement.pose,
                expression=placement.expression,
                transform=Transform(
                    x=rounded(placement.x),
                    y=rounded(placement.y),
                    scale=rounded(placement.scale),
                    mirrored=not placement.facing_right,
                ),
                anchors={
                    name: point_pair(point)
                    for name, point in sorted(posed[placement.actor_id].anchors.items())
                },
                face_exclusion=disc_of(posed[placement.actor_id].face),
                gaze=vector_pair(posed[placement.actor_id].gaze),
                gaze_aim=(
                    vector_pair(aims[placement.actor_id]) if placement.actor_id in aims else None
                ),
                marks=panel.cast[placement.actor_id].marks,
                emanata_zones=tuple(
                    round_pairs(zone) for zone in emanata[placement.actor_id].zones
                ),
                hull=round_pairs(posed[placement.actor_id].hull),
                drawing=_core_drawing(
                    specs[placement.actor_id],
                    posed[placement.actor_id],
                    faces[placement.actor_id],
                    emanata[placement.actor_id].marks,
                    panel.palette,
                ),
                depth=placement.depth,
                joints={
                    name: point_pair(point)
                    for name, point in sorted(posed[placement.actor_id].joints.items())
                },
                features={
                    feature.value: point_pair(resolved.centre)
                    for feature, resolved in sorted(posed[placement.actor_id].features.items())
                },
                looking_at=looked_at.get(placement.actor_id),
                body_plan=specs[placement.actor_id].body_plan.value,
            )
            for placement in placements
        ),
        balloons=balloons,
        captions=captions,
        backdrop=_core_backdrop(backdrop, image, panel.setting, picture.keep_out),
        figures=tuple(
            CoreFigure(
                figure=figure.name,
                actor=playing.get(figure.name),
                face_exclusion=disc_of(figure.face),
                mouth=point_pair(figure.mouth) if figure.mouth is not None else None,
                body=round_pairs(figure.body),
            )
            for figure in picture.figures
        ),
        exclusions=tuple(box_of(area) for area in exclusions),
        outline=tuple(outline) if outline is not None else None,
        sfx=sfx,
        fonts={
            face: CoreFont(family=font.family, style=font.style, sha256=font.sha256)
            for face in lettered_faces(balloons, captions, sfx)
            for font in (family.face(face),)
        },
        description=describe(panel, where, width),
        direction=panel.direction,
        palette=panel.palette,
        open=open_sides,
        lettering=box_of(frame) if lettering_box is not None else None,
        camera=None
        if camera is None
        else CoreCamera(
            shot=camera.shot,
            angle=panel.camera.angle,
            reference=camera.reference,
            scale=rounded(camera.scale),
            headroom=rounded(camera.headroom),
            footroom=rounded(camera.footroom),
            pullback=rounded(camera.pullback),
        ),
    )
    return CompileResult(
        core=core,
        trace=Trace(
            camera=camera,
            placements=placements,
            posed=posed,
            cut_at_the_feet=()
            if camera is None
            else _below_the_frame(
                camera, placements, posed, library, staged_in.y if staged_in is not None else 0.0
            ),
        ),
        resources={
            **{font.sha256: font.data for face, font in declared.items() if face in core.fonts},
            **({image.sha256: image.data} if image is not None else {}),
        },
        _lettering_notes=(
            *_crowded_note(layout.crowding),
            *_stand_in_notes(core, lettering, family),
        ),
    )


def _contract_for(
    panel: PanelIR, image: SuppliedImage | None, base: Folder | None
) -> LoadedContract | None:
    """The artwork contract of the picture a cast of figures is drawn by, held to the cast.

    Read only when the cast names a figure, so a file beside a picture changes nothing
    on its own. Faults are raised exactly as `scenet check` reports them.

    Raises:
        PanelSyntaxError: Rule `unknown-figure`, for figures with no picture or a line
            spoken by one the picture does not draw; `artwork-contract`, for a contract
            that cannot be read.
    """
    if not panel.figures():
        return None
    if image is None:
        raise pictureless(panel)
    loaded = load_contract(image, base, loc=("setting", "image"))
    faults = undrawn(panel, loaded.contract, image.href)
    if faults:
        raise faults[0]
    return loaded


@dataclass(frozen=True, slots=True, kw_only=True)
class Book:
    r"""A scene compiled: every panel, and the pages they are laid out on.

    Attributes:
        panels: Panel name to compiled panel, in reading order. A panel on a page was
            compiled at its frame's size and the page's type size; one on no page, as it
            would have been alone.
        pages: One Page Core per page, in order. Empty for a scene with no `pages:`.
        notes: What reading the document noticed that is worth saying but is no fault --
            in a comic script, a cue with nothing said under it, or a page whose stated
            count its panels do not match. Each is a finding of level `note`: its rule, its
            message, which names its line, and its place. A panel's own notes, on what the
            compiler decided, are on its `CompileResult`.
        meta: What the document's `meta:` says of it, each value as text; empty when it says
            nothing.
        language: The language the document's words are written in, a BCP 47 tag, or `None`
            when it does not say.

    Example:
        >>> import scenet
        >>> from scenet import Book
        >>> book = scenet.compile(
        ...     "cast: {a: {reference: alice}}\n"
        ...     "panels: {one: {}, two: {}}\n"
        ...     "pages: [{tiers: [{panels: [one, two]}]}]"
        ... )
        >>> isinstance(book, Book), list(book.panels), len(book.pages)
        (True, ['one', 'two'], 1)

    See Also:
        :func:`compile <scenet.pipeline.compile>`, which returns one.
        :func:`render_pages <scenet.emit.page.render_pages>`, to draw its pages.
    """

    panels: Mapping[str, CompileResult]
    pages: tuple[PageCore, ...]
    notes: tuple[Diagnostic, ...] = ()
    meta: Mapping[str, Any] = field(default_factory=dict[str, Any])
    language: str | None = None

    @property
    def core(self) -> BookCore:
        """The whole document as one Core document: every panel under its name, and the pages.

        Built from :attr:`panels` and :attr:`pages` each time it is asked for, so it is
        always what they are: each panel's entry is its own Core, and each page is its Page
        Core.
        """
        return BookCore(
            panels=tuple(
                BookPanel(id=name, core=result.core) for name, result in self.panels.items()
            ),
            pages=self.pages,
            meta=dict(self.meta),
            language=self.language,
        )

    @property
    def resources(self) -> Mapping[str, bytes]:
        """Every file any panel names by digest, once: what to hand every renderer.

        The fonts the panels were lettered in, other than those Scenet ships, and the
        pictures they were drawn over, as :attr:`CompileResult.resources
        <scenet.pipeline.CompileResult.resources>` holds them, in the panels' order.
        """
        return {
            digest: data
            for result in self.panels.values()
            for digest, data in result.resources.items()
        }


def compile(  # noqa: A001 -- `scenet.compile`, read qualified, as `re.compile` is
    source: str | PathLike[str],
    /,
    *,
    syntax: str | None = None,
    path: str | PathLike[str] | None = None,
    base: Folder | None = None,
    root: Path | None = None,
    library: PuppetLibrary | None = None,
    font: Font | None = None,
    limits: Limits | None = None,
    dependencies: set[Path] | None = None,
) -> Book:
    r"""Compile a document: every panel of it, and the pages they are laid out on.

    The one entry point, whatever the document is -- a lone panel, a scene of panels and
    pages, a comic script -- and whether it is text or a file. Call it qualified,
    `scenet.compile(...)`, as `re.compile` is: imported bare, it hides Python's own.

    A page decides two things about each panel on it -- the size of its frame, and the
    height its type size is a fraction of -- and nothing else. Each panel is still compiled
    on its own, so a panel on a page is exactly that panel compiled alone at that size, and
    a panel's composition never depends on what sits beside it.

    Args:
        source: The document: a `str` is its text, a :class:`~pathlib.Path` -- or any
            path-like -- its file. A file name given as a `str` is compiled as a document of
            that one line, and refused, with a note saying to pass a `Path`.
        syntax: What it is written in: `yaml`, `json` or `script`. Left out, it is guessed
            from the file's name -- the source's, or `path` -- by its last suffix, in any
            case: `.yaml` or `.yml` is YAML, `.json` JSON, `.script` a comic script. Text
            with no path is YAML.
        path: Where a text came from, as a `str` or a path-like: prefixed to every message,
            the folder it names files in, and the name its syntax is guessed from. Only with a
            text: a file is where it came from already.
        base: The folder the files the document names are read from, in place of its own --
            or the files themselves, by the path the document writes.
        root: The folder every file the document names must be inside, and the document
            too. Defaults to the nearest folder at or above the document's that holds a
            `scenet.toml`, else the document's own; with `base=` a folder, to that folder.
        library: Characters to draw from. Defaults to the two shipped puppets.
        font: A font to letter in, read with :meth:`Font.from_bytes
            <scenet.lettering.Font.from_bytes>`, in place of the regular face the document
            declares or the shipped one. Its bytes come back in each panel's `resources`.
        limits: Limits tighter than the language's, to hold this document to: what a host
            that compiles documents it does not trust asks for, per call.
        dependencies: A set to add every file read to, the document's own included, each
            resolved: what to watch to know when to compile again.

    Returns:
        Every panel, by name in reading order, and the pages they are laid out on -- none
        for a document with no `pages:`. A lone panel is named `panel`.

    Raises:
        SourceError: The syntax is not one Scenet reads, or is guessed from a suffix none
            reads, or the document is malformed or invalid: a :exc:`PanelSyntaxError
            <scenet.errors.PanelSyntaxError>` -- a :exc:`ScriptSyntaxError
            <scenet.errors.ScriptSyntaxError>` for a script -- or a :exc:`CompositionError
            <scenet.errors.CompositionError>`, for an `over:` that names no panel or is a
            cycle. Rule `limit` for a value past `limits`, at the value.
        FileReadError: The file, or one it names, cannot be read: a
            :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
            `FileNotFoundError`, when it is not there.
        UnknownPuppetError: A cast member references a puppet the library lacks.
        UnknownPoseError: A cast member's `pose` is one its puppet does not declare.
        UnknownExpressionError: A cast member's `expression` is one its puppet does not declare.
        LayoutError: The staging cannot be satisfied: a depth order that is a cycle, or a panel
            with no cast to place.
        BalloonPlacementError: A balloon or a caption has no legal position.
        SfxPlacementError: A sound effect has no legal position.

    Note:
        `path` with a `Path` source is refused as a `SourceError`: a file is where it came
        from already.

        Every panel is compiled, whether a page places it or not. A panel a page places is
        compiled at its frame's shape, so it can differ from the same panel compiled alone.
        This is what `scenet build` calls.

        Deterministic: the same text, puppets and fonts give the same Core, byte for byte. A
        compile reads no file but those the document names, and those only from `base` or the
        folder of its path; text with neither can name none. It is safe to call from several
        threads; see the Guarantees page for the caches they share.

    Example:
        >>> import scenet
        >>> book = scenet.compile(
        ...     "pages: [{tiers: [{panels: [a, b]}]}]\n"
        ...     "panels: {a: {cast: {x: {reference: alice}}}, b: {over: a}}"
        ... )
        >>> [(frame.panel, frame.width) for frame in book.pages[0].frames]
        [('a', 880.0), ('b', 880.0)]
        >>> book.panels["a"].core.width
        880.0
        >>> script = scenet.compile(
        ...     "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\nA\nHi.\n", syntax="script"
        ... )
        >>> list(script.panels)
        ['1']

        A file, and what it read:

        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> with TemporaryDirectory() as folder:
        ...     path = Path(folder) / "page.scene.yaml"
        ...     _ = path.write_text(
        ...         "cast: {a: {reference: alice}}\npanels: {one: {}, two: {}}", encoding="utf-8"
        ...     )
        ...     read = set()
        ...     book = scenet.compile(path, dependencies=read)
        >>> list(book.panels), path.resolve() in read
        (['one', 'two'], True)

    See Also:
        :func:`compile_panel <scenet.pipeline.compile_panel>`, for a document of one panel.
        :func:`render_pages <scenet.emit.page.render_pages>` and
        :func:`render_pdf <scenet.emit.pdf.render_pdf>`, to draw its pages.
    """
    return _compile(
        source,
        syntax=syntax,
        path=path,
        base=base,
        root=root,
        library=library,
        font=font,
        limits=limits,
        dependencies=dependencies,
        entry="compile",
    )


def compile_panel(
    source: str | PathLike[str],
    /,
    *,
    syntax: str | None = None,
    path: str | PathLike[str] | None = None,
    base: Folder | None = None,
    root: Path | None = None,
    library: PuppetLibrary | None = None,
    font: Font | None = None,
    limits: Limits | None = None,
    dependencies: set[Path] | None = None,
) -> CompileResult:
    """Compile a document of one panel, and return that panel.

    :func:`compile <scenet.pipeline.compile>`, for the one-panel case: it takes the same
    arguments, and returns the panel rather than a :class:`Book <scenet.pipeline.Book>` of
    one.

    Args:
        source: The document: a `str` is its text, a :class:`~pathlib.Path` its file.
        syntax: What it is written in, as :func:`compile <scenet.pipeline.compile>` takes it.
        path: Where a text came from, as :func:`compile <scenet.pipeline.compile>` takes it.
        base: The folder the files the document names are read from, in place of its own.
        root: The folder every file the document names must be inside.
        library: Characters to draw from. Defaults to the two shipped puppets.
        font: A font to letter in, in place of the regular face.
        limits: Limits tighter than the language's, to hold this document to.
        dependencies: A set to add every file read to, the document's own included.

    Returns:
        The compiled panel, with the intermediate results kept for inspection.

    Raises:
        SourceError: Rule `document-kind` for a scene or a comic script, which is to be
            compiled with :func:`compile <scenet.pipeline.compile>`; and everything
            :func:`compile <scenet.pipeline.compile>` raises.

    Note:
        One panel only: a document with `panels:` -- even one -- or a comic script is
        refused before anything is compiled. Deterministic and thread-safe, as
        :func:`compile <scenet.pipeline.compile>` is.

    Example:
        >>> from scenet import compile_panel, render
        >>> result = compile_panel(
        ...     "{cast: {alice: {reference: alice}}, script: [{say: {by: alice, text: Hello.}}]}"
        ... )
        >>> result.core.balloons[0].lines
        ('Hello.',)
        >>> svg = render(result.core)

    See Also:
        :func:`compile <scenet.pipeline.compile>`, for any document and its pages.
        :func:`compile_ir <scenet.pipeline.compile_ir>`, for a panel built in Python.
    """
    book = _compile(
        source,
        syntax=syntax,
        path=path,
        base=base,
        root=root,
        library=library,
        font=font,
        limits=limits,
        dependencies=dependencies,
        entry="compile_panel",
    )
    (result,) = book.panels.values()
    return result


def _compile(
    source: str | PathLike[str],
    *,
    syntax: str | None,
    path: str | PathLike[str] | None,
    base: Folder | None,
    root: Path | None,
    library: PuppetLibrary | None,
    font: Font | None,
    limits: Limits | None,
    dependencies: set[Path] | None,
    entry: str,
) -> Book:
    """What :func:`compile` and :func:`compile_panel` are: `entry` says which was called."""
    # A `str` is text and anything else a path: `os.fspath` takes every path-like there is.
    file = None if isinstance(source, str) else Path(os.fspath(source))
    if file is not None and path is not None:
        message = f"{entry}() takes path= with a text only: a Path is where it came from"
        raise SourceError(message, source=file)
    where = file if file is not None else None if path is None else Path(os.fspath(path))
    frontend = _frontend(syntax, where)
    # A compile asked for no set leaves one already being filled alone: `--watch` fills one
    # around the whole build.
    tracking = track_dependencies(dependencies) if dependencies is not None else nullcontext()
    try:
        with tracking, reading_within(root=root, base=base, source=where):
            if file is not None:
                record_dependency(file)
                text = read_document(file, error=frontend.error)
            else:
                text = str(source)
            document = frontend.parse(text, source=where)
            if limits is not None:
                _hold_to(limits, document, text, frontend)
            if entry == "compile_panel" and document.form != "panel":
                raise PanelSyntaxError(
                    f"compile_panel compiles a document of one panel, and this is a "
                    f"{document.form}; compile it with scenet.compile, which returns every "
                    "panel and page",
                    rule="document-kind",
                )
            return _compile_document(
                document, library, font, _folder(where, base), source=where, error=frontend.error
            )
    except SourceError as exc:
        if isinstance(source, str) and where is None and _names_a_file(source):
            exc.add_note(
                f"{echo_quoted(source)} was compiled as a document's text; to compile the file it "
                f"names, pass Path({echo_quoted(source)})"
            )
        raise


def _frontend(syntax: str | None, path: Path | None) -> Frontend:
    """The frontend a compile reads with: the syntax named, else the path's, else YAML."""
    if syntax is not None:
        return frontend_named(syntax)
    if path is not None:
        return frontend_for(path)
    return frontend_named("yaml")


def _names_a_file(text: str) -> bool:
    """Whether a text is one line ending in a suffix Scenet reads: a file name, mistaken."""
    line = text.strip()
    return "\n" not in line and Path(line).suffix.lower() in extensions()


def _hold_to(limits: Limits, document: DocumentIR, text: str, frontend: Frontend) -> None:
    """Refuse a document past limits tighter than the language's, at each value past one.

    Raises:
        PanelSyntaxError: Rule `limit`, with a finding for each value past one.
    """
    found = list(exceeded(document.panels, limits, scene=document.form != "panel"))
    if not found:
        return
    written = document._origins.as_written  # pyright: ignore[reportPrivateUsage]  # carried for the errors raised here
    raise PanelSyntaxError(
        found[0].message,
        rule=LIMIT_RULE,
        loc=written(found[0].loc),
        findings=[
            Diagnostic(
                rule=LIMIT_RULE,
                message=item.message,
                path=written(item.loc),
                panel=str(item.loc[1]) if item.loc[0] == "panels" and len(item.loc) > 1 else None,
                # A syntax that cannot place a path -- a comic script -- places it at the
                # start, as `scenet check` and the MCP server do: a limit is always located.
                region=(frontend.locate(text, item.loc) if frontend.locate else None)
                or DOCUMENT_START,
            )
            for item in found
        ],
    )


def compile_text(
    text: str,
    *,
    syntax: str,
    source: Path | None = None,
    base: Folder | None = None,
    library: PuppetLibrary | None = None,
    font: Font | None = None,
    root: Path | None = None,
) -> Book:
    """Compile a document written in the syntax named, every panel and page of it.

    What the MCP server and the playground call with the syntax they were given: no
    guessing, no file. Internal: the syntaxes are those :data:`SYNTAXES
    <scenet.frontends.registry.SYNTAXES>` names; :func:`compile` is the public one.

    Args:
        text: The document.
        syntax: The name of the syntax it is written in: `yaml`, `json` or `script`.
        source: Path it came from, used to prefix error messages and to find the files it
            names beside it.
        base: The folder files the document names are read from, in place of the one
            `source` is in.
        library: Characters to draw from. Defaults to the two shipped puppets.
        font: A font to letter in, in place of the regular face.
        root: The folder every file the document names must be inside, as
            :func:`compile` takes it.

    Returns:
        Every panel, and the pages they are laid out on.

    Raises:
        SourceError: No syntax is called `syntax`, or the document does not compile, as
            :func:`compile` says.
    """
    frontend = frontend_named(syntax)
    with reading_within(root=root, base=base, source=source):
        return _compile_document(
            frontend.parse(text, source=source),
            library,
            font,
            _folder(source, base),
            source=source,
            error=frontend.error,
        )


def _compile_document(
    document: DocumentIR,
    library: PuppetLibrary | None,
    font: Font | None,
    base: Folder | None,
    *,
    source: Path | None,
    error: type[PanelSyntaxError] = PanelSyntaxError,
) -> Book:
    """Lay out every page, then compile every panel at the size its page gave it.

    Every letter of every panel is checked first, so a character no face draws is said
    before anything is solved, as the error its syntax raises: a comic script's is a
    :exc:`ScriptSyntaxError <scenet.errors.ScriptSyntaxError>`. `source` is the document's
    file, which each panel's notes name.
    """
    alone = document.form == "panel"
    origins = document._origins  # pyright: ignore[reportPrivateUsage]  # carried for the errors raised here
    for name, panel in document.panels.items():
        try:
            lettering = typeface_for(panel.lettering, base)
        except ScenetError:
            # A font that cannot be read is said where the panel is compiled, in its turn.
            continue
        with compiling(
            panel=None if alone else name, place=partial(origins.where, document.path_to(name))
        ):
            _every_letter_drawn(panel, _lettered_in(lettering, font), error, font=font)
    library = library or default_library()
    layout = document.layout
    type_height = lettering_height(layout.page)

    pages: list[PageCore] = []
    frames: dict[str, Frame] = {}
    for index, page in enumerate(layout.pages):
        try:
            resolved = resolve_frames(layout.page, page, index=index, direction=document.direction)
        except RuleViolationError as exc:
            raise PanelSyntaxError(exc.detail, rule=exc.rule, loc=exc.loc) from exc
        frames.update((frame.panel, frame) for frame in resolved)
        pages.append(
            PageCore(
                width=rounded(layout.page.width),
                height=rounded(layout.page.height),
                lettering_height=type_height,
                frames=tuple(_core_frame(frame) for frame in resolved),
                direction=document.direction,
                bleed=rounded(layout.page.bleed),
            )
        )
    exclusions = _inset_clearances(frames)

    panels: dict[str, CompileResult] = {}
    for name, panel in document.panels.items():
        frame = frames.get(name)
        # Which panel, and where it is, for every error raised compiling it: the solver
        # knows its own panel and nothing of the document around it.
        with compiling(
            panel=None if alone else name, place=partial(origins.where, document.path_to(name))
        ):
            if frame is None:
                panels[name] = _compile_ir(panel, library=library, font=font, base=base)
                continue
            panels[name] = _compile_ir(
                _framed(name, panel, frame),
                library=library,
                font=font,
                base=base,
                lettering_height=type_height,
                exclusions=exclusions.get(name, ()),
                outline=_local_outline(frame),
                staged_in=_local(frame.visible, frame),
                lettering_box=_local(frame.live, frame),
                open_sides=frame.bleed,
            )
    # What an error raised above says of itself, each panel's notes say too.
    placed = {
        name: replace(
            result,
            core=_in_language(result.core, document.language),
            _path=document.path_to(name),
            _source=source,
        )
        for name, result in panels.items()
    }
    return Book(
        panels=placed,
        pages=tuple(pages),
        notes=document.findings,
        meta=document.meta,
        language=document.language,
    )


def _in_language(core: PanelCore, language: str | None) -> PanelCore:
    """A panel's Core saying which language its document's words are in, when it says one."""
    return core if language is None else core.model_copy(update={"language": language})


def _core_frame(frame: Frame) -> CoreFrame:
    """A resolved frame as the Page Core records it."""
    return CoreFrame(
        panel=frame.panel,
        x=frame.x,
        y=frame.y,
        width=frame.width,
        height=frame.height,
        inset_of=frame.inset_of,
        clearance=box_of(frame.clearance) if frame.clearance is not None else None,
        outline=frame.outline,
        bleed=frame.bleed,
    )


def _local(box: BBox | None, frame: Frame) -> BBox | None:
    """A box on the page, in its frame's own units."""
    if box is None:
        return None
    return BBox(rounded(box.x - frame.x), rounded(box.y - frame.y), box.width, box.height)


def _margined(
    outline: Sequence[tuple[float, float]], margin: float
) -> tuple[tuple[float, float], ...]:
    """An outline drawn in by the panel's margin, square at the corners as a margin is."""
    shrunk = Polygon(outline).buffer(-margin, join_style="mitre") if margin else Polygon(outline)
    if not isinstance(shrunk, Polygon) or shrunk.is_empty:
        return ()
    return tuple((float(x), float(y)) for x, y in shrunk.exterior.coords[:-1])


def _local_outline(frame: Frame) -> tuple[tuple[float, float], ...] | None:
    """A slanted frame's outline in its own panel's units, or `None` for a rectangle."""
    if frame.outline is None:
        return None
    return tuple((rounded(x - frame.x), rounded(y - frame.y)) for x, y in frame.outline)


def _inset_clearances(frames: Mapping[str, Frame]) -> dict[str, tuple[BBox, ...]]:
    """For each panel with insets, what its lettering must keep clear of, in its own units.

    Taken from the very clearance the page paints white, moved into the parent's
    coordinates, so what the lettering avoids and what is drawn over it cannot disagree.
    """
    clearances: dict[str, list[BBox]] = {}
    for frame in frames.values():
        if frame.inset_of is None or frame.clearance is None:
            continue
        parent = frames[frame.inset_of]
        clearances.setdefault(frame.inset_of, []).append(
            BBox(
                rounded(frame.clearance.x - parent.x),
                rounded(frame.clearance.y - parent.y),
                frame.clearance.width,
                frame.clearance.height,
            )
        )
    return {name: tuple(boxes) for name, boxes in clearances.items()}


def _framed(name: str, panel: PanelIR, frame: Frame) -> PanelIR:
    """The panel at its frame's size, its own margin kept.

    The size is validated again, because a margin that fitted the panel's declared size
    may not fit a smaller frame.
    """
    try:
        spec = PanelSpec(size=(frame.width, frame.height), margin=panel.panel.margin)
    except (ValidationError, RuleViolationError) as exc:
        raise PanelSyntaxError(
            f"panel '{name}' has a margin of {panel.panel.margin}, which leaves no room in "
            f"its {frame.width} x {frame.height} frame on the page",
            rule="page-layout",
        ) from exc
    return panel.model_copy(update={"panel": spec})
