"""What a character puppet must declare.

The solver never sees artwork -- only this contract. That is what keeps rendering
swappable: the same panel lays out identically whether it is drawn as wireframe
boxes, as vector puppets, or eventually as real artwork.

A character is a skeleton plus parametric limbs rather than a picture, so a pose is
a set of joint angles and not a drawing. That avoids the combinatorial explosion of
one image per pose per expression per facing direction.
"""

import errno
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Self

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    PrivateAttr,
    StrictBool,
    StrictFloat,
    Tag,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import InitErrorDetails, PydanticCustomError

from scenet.errors import (
    FileReadError,
    MalformedAssetError,
    RuleViolationError,
    UnknownExpressionError,
    UnknownPoseError,
    UnknownPuppetError,
)
from scenet.frontends.common import summarise
from scenet.ir import Text
from scenet.limits import (
    ASSET_ENTRIES,
    PUPPET_ANGLE,
    PUPPET_LARGEST,
    PUPPET_PARTS,
    PUPPET_SMALLEST,
    SHAPE_POINTS,
    SHAPE_POINTS_PER_PUPPET,
)
from scenet.namespace import ASSET_KEYS, AssetHead, language_fault, split_head, stripped
from scenet.paths import (
    UNSPELLABLE,
    Folder,
    NamedFileError,
    read_model,
    record_dependency,
)
from scenet.safe_yaml import echo, echo_names, echo_quoted, is_json_file, load

__all__ = [
    "CORE_EXPRESSIONS",
    "CORE_POSES",
    "DEFAULT_LIBRARY_PATH",
    "DEFAULT_POSE",
    "HUED_FILLS",
    "JSON_PUPPET_SUFFIX",
    "PUPPET_RULE",
    "PUPPET_SUFFIX",
    "REQUIRED_LANDMARKS",
    "AnchorSpec",
    "BlobPart",
    "BodyPlan",
    "BonePart",
    "BrowState",
    "ExpressionSpec",
    "EyeState",
    "FaceSpec",
    "FaceView",
    "Feature",
    "FeatureSpec",
    "Fill",
    "GazeSpec",
    "Hue",
    "JointSpec",
    "Landmark",
    "LineWeight",
    "MouthState",
    "Painted",
    "PuppetFileError",
    "PuppetLibrary",
    "PuppetSpec",
    "ShapePart",
    "Strict",
    "default_library",
    "is_puppet_file",
    "library_for",
    "load_puppet",
    "load_puppet_file",
]

#: What a puppet file's name ends in. A cast member's `reference` that ends in it names a
#: file, relative to the document, rather than a shipped puppet.
PUPPET_SUFFIX = ".puppet.yaml"

#: The same file written in JSON, which a cast member's `reference` may name instead.
JSON_PUPPET_SUFFIX = ".puppet.json"

#: The pose a cast member gets when it does not ask for one, which every puppet declares.
DEFAULT_POSE = "standing_neutral"


class BodyPlan(StrEnum):
    """What kind of body a puppet has: which landmarks it declares, and which core poses.

    The solver still sees a hull, anchors, a face disc and a gaze, and shots still frame a
    quadruped by a crop landmark and a headroom in head heights. A plan decides nothing in
    placement: every figure's face is held in the panel by one rule, whatever its plan
    (`docs/reference/shot_types.md`, "A figure wider than its panel"). A later plan, a bird
    say, adds a row to each table here and touches no file written for the others.
    """

    HUMAN = "human"
    QUADRUPED = "quadruped"


#: The poses every puppet of a plan declares, shipped or supplied: a document that names only
#: these is valid with any puppet of that plan, so a model that keeps to them cannot invent
#: one. A puppet may declare more, which are its own. `standing_neutral`, what a member gets
#: unasked, is first in every plan. Normative: `docs/reference/language/puppet.md`.
CORE_POSES: Mapping[BodyPlan, tuple[str, ...]] = MappingProxyType(
    {
        BodyPlan.HUMAN: (
            DEFAULT_POSE,
            "arms_crossed",
            "hands_on_hips",
            "pointing",
            "walking",
            "running",
            "sitting",
            "waving",
            "shrugging",
            "thinking",
        ),
        BodyPlan.QUADRUPED: (DEFAULT_POSE, "sitting", "lying", "running"),
    }
)

#: The expressions every puppet declares, the first the one a member gets unasked.
CORE_EXPRESSIONS: tuple[str, ...] = (
    "neutral",
    "happy",
    "sad",
    "angry",
    "surprise",
    "scared",
    "bored",
    "coy",
    "laughing",
    "shouting",
)

#: The rule every fault in a puppet file a document names is reported under.
PUPPET_RULE = "puppet-file"


def _listed(landmarks: tuple["Landmark", ...]) -> str:
    """Landmarks as a sentence lists them: `head_top, eyes, chin and feet`."""
    names = [landmark.value for landmark in landmarks]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _fault(message: str, *loc: str | int) -> RuleViolationError:
    """A puppet that is wrong at a key: said as it always was, and located at the key.

    A validator of the whole puppet knows exactly which key it found wrong, and pydantic
    would report it at the top of the file. This says where, so `scenet check` can put the
    finding on the line of a puppet file the author has to open.
    """
    return RuleViolationError(message, rule=PUPPET_RULE, loc=loc)


def _refused(message: str) -> PydanticCustomError:
    """The value of one key, refused in these words alone.

    A validator of one key does not know where in the file the key is, and pydantic does. It
    would put "Value error, " before the message of a plain `ValueError`. Its kind is one of
    `OUR_OWN_KINDS`, whose words are kept.
    """
    return PydanticCustomError("puppet_value", "{said}", {"said": message})


@dataclass(frozen=True, slots=True)
class ReadFrom:
    """Where a puppet or an artwork contract was read, for what a message may say of it.

    Of a file a document named, read from disk, a message says where to look and quotes nothing
    it holds: the document may have reached any file. No part of what the file declares, so two
    are always equal, and a puppet read from disk equals the same one sent or built.

    Attributes:
        disk: The path the document reached it by, or `None` for one that was sent, shipped or
            built in Python.
    """

    disk: str | None = field(default=None, compare=False)


def out_of_range(bound: str) -> PydanticCustomError:
    """What the format holds a number, a count, a joint or `head_top` to, and nothing else.

    The one place an `out_of_range` is made. A fault in a file read from disk quotes nothing the
    file holds, since the document may have reached any file (`scenet.paths.read_model`); this
    kind alone is said there in its own words. So `bound` is made when a module is imported,
    from the constants of `scenet.limits`: never from a value, a count or a key of the file.
    """
    return PydanticCustomError("out_of_range", "{said}", {"said": bound})


def _core_missing(names: Iterable[str], core: tuple[str, ...], what: str, whose: str) -> str:
    """What is said of a puppet without some of its core poses or expressions, and what to do.

    The one place a `core_missing` gets its words. They are said of a file read from disk too, as
    an `out_of_range` is, so nothing the file declares goes in: not the puppet's name, nor a pose
    of its own. Every argument is a constant of this module, or made of its constants alone.

    Args:
        names: Those of `core` that the puppet leaves out.
        core: The poses of its plan, or the expressions of a face, all of them.
        what: The key they are declared under, `poses` or `expressions`.
        whose: The puppets that declare them.
    """
    listed = [f"'{name}'" for name in core if name in names]
    return (
        f"the puppet declares no {', '.join(listed)} of the {what} {whose} declares: "
        f"{', '.join(core)}. Add {'it' if len(listed) == 1 else 'them'} under `{what}`; a puppet "
        f"may declare more {what} of its own"
    )


def _placed(error: PydanticCustomError, value: object, *loc: str | int) -> ValidationError:
    """An error of one key, found by a validator of the whole puppet.

    pydantic would put a plain one at the top of the file. It keeps the place of one that a
    validation error of its own carries.
    """
    return ValidationError.from_exception_data(
        "PuppetSpec", [InitErrorDetails(type=error, loc=loc, input=value)]
    )


def _out_of_place(bound: str, value: object, *loc: str | int) -> ValidationError:
    """An `out_of_range` of one key, found by a validator of the whole puppet."""
    return _placed(out_of_range(bound), value, *loc)


def at_most(limit: int, bound: str) -> BeforeValidator:
    """Refuse a list or a mapping of more than `limit` entries, before reading any of them.

    pydantic holds the same bound, which is what puts it in the schema, but only once it has
    read every entry.

    Args:
        limit: The most entries it may hold.
        bound: What the finding says, with `{limit}` where the limit goes.

    Returns:
        A validator to annotate the collection's type with, beside its `Field(max_length=...)`.
    """
    said = bound.format(limit=limit)

    def check(value: object) -> object:
        if isinstance(value, (list, tuple, Mapping)) and len(value) > limit:
            raise out_of_range(said)
        return value

    return BeforeValidator(check)


def in_range(smallest: float, largest: float) -> BeforeValidator:
    """Refuse a number outside `smallest` to `largest`, both allowed, by saying the range.

    pydantic holds the same bounds, which is what puts them in the schema, but it says only the
    one that was passed. What is not a number is left for the field's own type to refuse, `.nan`
    among it, which is outside no range.

    Args:
        smallest: The least the number may be.
        largest: The most it may be.

    Returns:
        A validator to annotate the number's type with, beside its `Field(ge=..., le=...)`.
    """
    said = f"must be from {smallest} to {largest}"

    def check(value: object) -> object:
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and (value < smallest or value > largest)
        ):
            raise out_of_range(said)
        return value

    return BeforeValidator(check)


#: A coordinate in a puppet's own units, either way from where it is measured.
_Along = Annotated[
    StrictFloat,
    Field(ge=-PUPPET_LARGEST, le=PUPPET_LARGEST),
    in_range(-PUPPET_LARGEST, PUPPET_LARGEST),
]

#: A distance in a puppet's own units, which may be nothing.
_Distance = Annotated[StrictFloat, Field(ge=0, le=PUPPET_LARGEST), in_range(0, PUPPET_LARGEST)]

#: A length in a puppet's own units, which must be more than nothing.
_Length = Annotated[
    StrictFloat,
    Field(ge=PUPPET_SMALLEST, le=PUPPET_LARGEST),
    in_range(PUPPET_SMALLEST, PUPPET_LARGEST),
]

#: How far a pose turns a joint, in degrees, either way.
_Angle = Annotated[
    StrictFloat,
    Field(ge=-PUPPET_ANGLE, le=PUPPET_ANGLE),
    in_range(-PUPPET_ANGLE, PUPPET_ANGLE),
]

#: The joints one pose turns, and how far.
_Pose = Annotated[
    dict[str, _Angle],
    Field(max_length=ASSET_ENTRIES),
    at_most(ASSET_ENTRIES, "a pose turns at most {limit} joints in Scenet"),
]

#: What is said of a puppet whose shapes have too many points between them.
_TOO_MANY_POINTS = (
    f"the shapes of a puppet have at most {SHAPE_POINTS_PER_PUPPET} points in all in Scenet"
)

#: What is said of a landmark too near `head_top` for a shot to crop at.
_TOO_NEAR_THE_TOP = (
    f"every landmark below `head_top` must be from {PUPPET_SMALLEST} to {PUPPET_LARGEST}"
)

#: What is said of a `head_top` that is not where every landmark is measured from, of a joint
#: that hangs from nothing, and of a root that hangs from another.
_NOT_THE_ORIGIN = "head_top must be 0, it is the origin"
_NO_PARENT = "every joint but the root must name its `parent`"
_ROOT_WITH_A_PARENT = "the root joint must have no parent"


class Landmark(StrEnum):
    """Vertical body landmarks, measured downward from the top of the head.

    These are the crop lines a shot type names -- see docs/reference/shot_types.md.

    Example:
        >>> from scenet import Landmark, default_library
        >>> alice = default_library().get("alice")
        >>> alice.landmarks[Landmark.CHIN] < alice.landmarks[Landmark.FEET]
        True

    See Also:
        :class:`ShotType <scenet.ir.ShotType>`, each of which crops at one of these.
        :class:`PuppetSpec <scenet.assets.contract.PuppetSpec>`, which declares where each is.
    """

    HEAD_TOP = "head_top"
    EYES = "eyes"
    CHIN = "chin"
    SHOULDERS = "shoulders"
    CHEST = "chest"
    WAIST = "waist"
    MID_THIGH = "mid_thigh"
    KNEES = "knees"
    FEET = "feet"


#: The landmarks a puppet of each plan must declare, head to foot. A person has every one, and
#: any shot may crop at any of them. A quadruped has a head, eyes, a chin and feet in the sense
#: a shot means; it may declare the others too. A shot that names one a puppet leaves out crops
#: at the next it declares below. Normative: `docs/reference/asset_contract.md`.
REQUIRED_LANDMARKS: Mapping[BodyPlan, tuple[Landmark, ...]] = MappingProxyType(
    {
        BodyPlan.HUMAN: tuple(Landmark),
        BodyPlan.QUADRUPED: (Landmark.HEAD_TOP, Landmark.EYES, Landmark.CHIN, Landmark.FEET),
    }
)


class Strict(BaseModel):
    """Base for every puppet model: frozen, and rejecting unknown keys.

    A misspelled key in a puppet file that was silently ignored would produce a
    character that is subtly wrong -- an arm the wrong length, an anchor in the wrong
    place -- with nothing to point at. A length of `.inf` or `.nan` is refused as well:
    it is a valid YAML float, and nothing downstream can draw it.
    """

    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, use_attribute_docstrings=True
    )


class JointSpec(Strict):
    """One joint in the skeleton.

    `offset` is the rest-pose displacement from the parent joint, in native units.
    A joint's pose angle rotates the bone arriving at it *and* everything below it,
    which is the formulation that makes posing read naturally: bending `elbow_l`
    swings the upper arm and takes the forearm and hand with it.
    """

    parent: Text | None = None
    """The joint it hangs from. Left out for the root."""
    offset: tuple[_Along, _Along] = (0.0, 0.0)
    """Where it is from its parent in the rest pose, in the puppet's own units."""


class Fill(StrEnum):
    """The value a part is filled with, from pale to dark: a name, never a colour code."""

    PAPER = "paper"
    FIGURE = "figure"
    LIGHT = "light"
    MID = "mid"
    DARK = "dark"
    INK = "ink"


class Hue(StrEnum):
    """The colour family a part's fill turns to in a tinted panel: a name, never a colour code."""

    RED = "red"
    ORANGE = "orange"
    YELLOW = "yellow"
    GREEN = "green"
    BLUE = "blue"
    PURPLE = "purple"
    PINK = "pink"
    BROWN = "brown"


#: The fills a hue may colour. Paper is as light as a colour goes, so it has no room for a hue,
#: and ink prints as solid black.
HUED_FILLS = (Fill.FIGURE, Fill.LIGHT, Fill.MID, Fill.DARK)

#: What to write instead of a word that names no hue, but that somebody will try.
_NOT_A_HUE = {
    "black": "black is not a hue but a value: write `fill: ink`",
    "white": "white is not a hue but a value: write `fill: paper`",
    "grey": "grey is not a hue but a value: write a `fill` alone, such as `fill: mid`",
    "gray": "gray is not a hue but a value: write a `fill` alone, such as `fill: mid`",
    "skin": "skin is not a hue: write `hue: brown`, and the `fill` for how light the skin is",
}


class LineWeight(StrEnum):
    """How heavy the ink line around a part is."""

    NONE = "none"
    THIN = "thin"
    REGULAR = "regular"
    BOLD = "bold"


class Painted(Strict):
    """What a part of any kind says of how it is drawn. The solver sees none of it."""

    fill: Fill = Fill.FIGURE
    """The value it is filled with, from pale to dark."""
    hue: Hue | None = None
    """The colour that value turns to in a tinted panel, as light as the fill's grey."""
    line: LineWeight = LineWeight.REGULAR
    """How heavy the ink line around it is."""

    @field_validator("hue", mode="before")
    @classmethod
    def check_it_is_not_a_value(cls, hue: object) -> object:
        """Say what to write for a word that is a value's, or a use of a colour.

        Returns:
            The hue, untouched.

        Raises:
            PydanticCustomError: It is `black`, `white`, `grey`, `gray` or `skin`.
        """
        if isinstance(hue, str) and hue in _NOT_A_HUE:
            raise _refused(_NOT_A_HUE[hue])
        return hue

    @field_validator("hue")
    @classmethod
    def check_the_fill_takes_one(cls, hue: Hue | None, info: ValidationInfo) -> Hue | None:
        """Refuse a hue on paper or ink, whatever palette the panel is drawn in.

        Returns:
            The hue, untouched.

        Raises:
            PydanticCustomError: The part's fill is one no hue colours.
        """
        # A fill that was refused itself is not here, and is its own error.
        fill = info.data.get("fill", Fill.FIGURE)
        if hue is not None and fill not in HUED_FILLS:
            taken = [each.value for each in HUED_FILLS]
            raise _refused(
                f"`fill: {fill.value}` takes no hue; the fills that do are "
                f"{', '.join(taken[:-1])} and {taken[-1]}"
            )
        return hue


class BonePart(Painted):
    """A limb segment drawn as a capsule between two joints."""

    from_joint: Text = Field(alias="from")
    """The joint the bone starts at."""
    to_joint: Text = Field(alias="to")
    """The joint the bone ends at."""
    width: _Length
    """How thick it is drawn, in the puppet's own units."""

    model_config = ConfigDict(
        extra="forbid", frozen=True, populate_by_name=True, allow_inf_nan=False
    )


class BlobPart(Painted):
    """A rounded mass -- the head, or a torso -- centred on a joint."""

    at: Text
    """The joint it is centred on."""
    radius: _Length
    """Its radius, in the puppet's own units."""
    offset: tuple[_Along, _Along] = (0.0, 0.0)
    """Where its centre is from that joint, in the puppet's own units."""


class ShapePart(Painted):
    """A closed outline at a joint -- hair, an ear, the hem of a coat -- which turns with it."""

    at: Text
    """The joint it is attached to."""
    points: Annotated[
        tuple[tuple[_Along, _Along], ...],
        Field(min_length=3, max_length=SHAPE_POINTS),
        at_most(SHAPE_POINTS, "a shape has at most {limit} points in Scenet"),
    ]
    """Its corners, in order, each from that joint in the puppet's own units. The last joins
    the first.
    """
    smooth: StrictBool = False
    """Whether its corners are rounded into one closed curve."""
    offset: tuple[_Along, _Along] = (0.0, 0.0)
    """How far the whole outline is moved from that joint, in the puppet's own units."""


def _kind_of_part(value: object) -> str | None:
    """Say which kind of part `value` is written as, from the keys it uses.

    A part carries no tag, but its keys tell: a bone joins two joints with `from` and `to`,
    a blob and a shape sit `at` one, and only a shape has `points`. Validated as a plain
    union, a part that failed as a bone was tried as a blob too, and pydantic reported both
    -- one bad `width` was six errors, five of them about a blob nobody wrote. Picking the
    kind first reports only the one that was meant.

    Returns:
        `"bone"`, `"blob"` or `"shape"`, or `None` for a part that uses the keys of no kind
        or of two, which is then one error saying what a part must be.
    """
    for kind, model in (("bone", BonePart), ("blob", BlobPart), ("shape", ShapePart)):
        if isinstance(value, model):
            return kind
    if not isinstance(value, dict):
        return None
    bone = any(key in value for key in ("from", "to", "from_joint", "to_joint"))
    seated = "at" in value
    shape = "points" in value
    if bone == seated or (shape and (bone or "radius" in value)):
        return None
    return "bone" if bone else "shape" if shape else "blob"


#: One drawn part of a puppet, a bone, a blob or a shape, chosen by the keys it is written with.
Part = Annotated[
    Annotated[BonePart, Tag("bone")]
    | Annotated[BlobPart, Tag("blob")]
    | Annotated[ShapePart, Tag("shape")],
    Discriminator(
        _kind_of_part,
        custom_error_type="part_kind",
        custom_error_message=(
            "a part is a bone, with `from`, `to` and `width`; a blob, with `at` and `radius`; "
            "or a shape, with `at` and `points`; this one is not exactly one of the three"
        ),
    ),
]


class AnchorSpec(Strict):
    """A named point that rides along with a joint.

    Anchors are how the solver addresses anatomy without knowing anatomy: the balloon
    tail terminates at `mouth`, and it neither knows nor cares how the head is drawn.
    """

    joint: Text
    """The joint it rides along with."""
    offset: tuple[_Along, _Along] = (0.0, 0.0)
    """Where it is from that joint, in the puppet's own units, before posing."""


class Feature(StrEnum):
    """The points on a face that an expression can move.

    Named after the **groups** of the MPEG-4 FBA facial definition parameters -- brow,
    eye, nose, mouth -- rather than its full point set. The standard defines 66
    displacements over dozens of points, which is a measurement rather than a
    notation; the grouping is the part worth reusing, and it lands at about the right
    size for a drawn face. `docs/reference/asset_contract.md` records the mapping to
    MediaPipe landmark indices, which is what buys convertibility later without
    importing 478 points into the language now.

    Two omissions are deliberate. **Pupils are derived, not declared** -- they are
    offset inside the eye by where the character is looking, so authoring them would
    be authoring something the compiler already knows. And there is **no jaw**: the
    head is a circle that does not deform, so a jaw group would have no geometry to
    move.
    """

    BROW_L = "brow_l"
    BROW_R = "brow_r"
    EYE_L = "eye_l"
    EYE_R = "eye_r"
    NOSE = "nose"
    MOUTH = "mouth"

    @property
    def is_paired(self) -> bool:
        """Whether this feature is one of a left/right pair."""
        return self.value.endswith(("_l", "_r"))

    @property
    def twin(self) -> "Feature | None":
        """The other half of a left/right pair, or None for a single feature."""
        if not self.is_paired:
            return None
        stem, side = self.value[:-2], self.value[-1]
        return Feature(f"{stem}_{'r' if side == 'l' else 'l'}")


class FeatureSpec(Strict):
    """Where one facial feature sits, and how big it is.

    Structurally an :class:`AnchorSpec <scenet.assets.contract.AnchorSpec>` with a size,
    and resolved through exactly the same forward kinematics -- but declared under
    `face` rather than in `anchors`, deliberately. Anchors are how the *solver*
    addresses anatomy: the balloon tail terminates at `mouth` and the solver never
    learns how a head is drawn. Features are artwork. Mixing them would put drawing
    landmarks into the one namespace that is supposed to be free of them.
    """

    joint: Text = "head"
    """The joint the feature rides, practically always `head`."""
    offset: tuple[_Along, _Along] = (0.0, 0.0)
    """Where the feature is from that joint, in the puppet's own units, before posing."""
    size: _Distance = 0.0
    """How big the feature is drawn, in the puppet's own units: an eye's radius, a brow's or a
    mouth's half-width, a nose's length.
    """


class BrowState(StrEnum):
    """What the eyebrows are doing.

    `angled_in` puts the inner ends down, which is the anger brow; `angled_out` puts
    them up, which is the sad or frightened one. Inner and outer are resolved against
    the face centre rather than the screen, so both survive mirroring.
    """

    NEUTRAL = "neutral"
    RAISED = "raised"
    LOWERED = "lowered"
    ANGLED_IN = "angled_in"
    ANGLED_OUT = "angled_out"


class EyeState(StrEnum):
    """How open the eyes are.

    `half` is the heavy-lidded eye of boredom, distinct from `narrowed`, which is the
    squint of anger or suspicion: one is drooping, the other is tightened.
    """

    OPEN = "open"
    WIDE = "wide"
    NARROWED = "narrowed"
    HALF = "half"
    CLOSED = "closed"


class MouthState(StrEnum):
    """What the mouth is doing.

    `grin` is an open smile, `smile` a closed one, and `small` the reticent little
    mouth that does most of the work in a coy face.
    """

    NEUTRAL = "neutral"
    FLAT = "flat"
    SMILE = "smile"
    GRIN = "grin"
    FROWN = "frown"
    OPEN = "open"
    SMALL = "small"


class ExpressionSpec(Strict):
    """One named expression, as a state per feature.

    An expression is to features what a pose is to joints: a record the panel selects
    by name. A face **deforms** rather than rotating about bones, which is why this is
    a set of states and not a set of angles -- a nose joint would swing a nose.

    Every field defaults, so a `neutral` expression is `{}` and a happy one is
    `{mouth: smile}`. Unknown keys are rejected, so `mouth: raised` -- a real state,
    on the wrong feature -- is an error rather than a silently ignored line.
    """

    brow: BrowState = BrowState.NEUTRAL
    """The brows' state."""
    eyes: EyeState = EyeState.OPEN
    """The eyes' state."""
    mouth: MouthState = MouthState.NEUTRAL
    """The mouth's state."""


class FaceView(StrEnum):
    """How a face is seen: from the front, or from the side.

    A front face's paired features come in pairs, and a brow's inner end is the one toward the
    face's centre. A profile may declare one eye and one brow, and a brow's inner end is the
    one toward the side the figure faces. Nothing else differs: the face is the same disc to
    the solver either way.
    """

    FRONT = "front"
    PROFILE = "profile"


class FaceSpec(Strict):
    """The region a balloon may never cover, and what is drawn inside it.

    A circle rather than a polygon: faces are roughly round, the test is cheap, and
    the cost of being slightly generous here is a balloon placed a little further
    away, which is never wrong.

    `features` is optional. A puppet that declares none is drawn exactly as it was
    before faces existed -- a head is a filled circle -- and a puppet that declares
    some has those drawn and no others. There is no requirement to declare all of
    them, because a stylised character genuinely may have no eyebrows.
    """

    joint: Text = "head"
    """The joint the face is centred on: the head, unless the puppet says otherwise."""
    radius: _Length
    """The face's radius, in the puppet's own units: the circle no balloon covers."""
    offset: tuple[_Along, _Along] = (0.0, 0.0)
    """Where the face's centre is from that joint, in the puppet's own units."""
    features: dict[Feature, FeatureSpec] = Field(default_factory=dict)
    """What is drawn inside the face, by feature. Empty for a plain round head."""
    view: FaceView = FaceView.FRONT
    """How the face is seen: `front`, whose paired features come in pairs, or `profile`."""


class GazeSpec(Strict):
    """Where a character's line of sight starts.

    The *direction* is not stored: it is derived at solve time from whom the character
    is looking at, so a `looking_at` relation is enough and nobody has to compute an
    angle by hand.
    """

    origin: Text = "eyes"
    """The anchor the line of sight starts at, conventionally `eyes`. It must be declared."""


class PuppetSpec(Strict):
    """The complete geometric contract for one character.

    Everything the solver may know about a character, and nothing it draws: proportions in
    head units, a skeleton, named anchors, the face, its poses and expressions. The asset
    contract reference describes the file format, field by field.

    Example:
        >>> from scenet import PuppetSpec, default_library
        >>> alice = default_library().get("alice")
        >>> isinstance(alice, PuppetSpec), alice.name, "mouth" in alice.anchors
        (True, 'alice', True)

    See Also:
        :func:`load_puppet <scenet.assets.contract.load_puppet>`, to read one from a file.
        :class:`Landmark <scenet.assets.contract.Landmark>`, the crop lines it declares.
    """

    name: Text
    """The name a cast member's `reference` uses."""
    units_per_head: _Length
    """How many of the puppet's own units one head height is."""
    body_plan: BodyPlan = BodyPlan.HUMAN
    """What kind of body it has, which decides the landmarks and core poses it declares."""
    landmarks: dict[Landmark, _Distance]
    """Each vertical body landmark, as a distance down from the top of the head, in the
    puppet's own units: the crop lines a shot type names.
    """
    joints: Annotated[
        dict[str, JointSpec],
        Field(max_length=ASSET_ENTRIES),
        at_most(ASSET_ENTRIES, "a puppet has at most {limit} joints in Scenet"),
    ]
    """The skeleton, by joint name."""
    root: Text = "root"
    """The joint every other one hangs from."""
    # Which landmark the root joint physically sits at. The skeleton is built outward
    # from the root, while landmarks are measured downward from the top of the head;
    # this is what bridges the two frames. Declared rather than assumed, because a
    # puppet is free to root itself somewhere other than the waist.
    root_landmark: Landmark = Landmark.WAIST
    """The landmark the root joint sits at."""
    parts: Annotated[
        tuple[Part, ...],
        Field(max_length=PUPPET_PARTS),
        at_most(PUPPET_PARTS, "a puppet has at most {limit} parts in Scenet"),
    ] = ()
    """The shapes the body is drawn from, back to front."""
    anchors: Annotated[
        dict[str, AnchorSpec],
        Field(max_length=ASSET_ENTRIES),
        at_most(ASSET_ENTRIES, "a puppet has at most {limit} anchors in Scenet"),
    ] = Field(default_factory=dict)
    """Named attachment points, such as `mouth` and `eyes`, each on a joint."""
    face: FaceSpec
    """Where the face is, and what is drawn in it."""
    gaze: GazeSpec = GazeSpec()
    """Where the puppet's line of sight starts."""
    poses: Annotated[
        dict[str, _Pose],
        Field(max_length=ASSET_ENTRIES),
        at_most(ASSET_ENTRIES, "a puppet has at most {limit} poses in Scenet"),
    ] = Field(default_factory=dict)
    """Named poses, each a set of joint angles, in degrees."""
    expressions: Annotated[
        dict[str, ExpressionSpec],
        Field(max_length=ASSET_ENTRIES),
        at_most(ASSET_ENTRIES, "a puppet has at most {limit} expressions in Scenet"),
    ] = Field(default_factory=dict)
    """Named expressions, each a state of brow, eyes and mouth."""
    _read_from: ReadFrom = PrivateAttr(default=ReadFrom())

    @field_validator("parts")
    @classmethod
    def check_how_many_points_in_all(cls, parts: tuple[Part, ...]) -> tuple[Part, ...]:
        """Count the points of every shape together, which no schema can.

        Returns:
            The parts, untouched.

        Raises:
            PydanticCustomError: There are more than `SHAPE_POINTS_PER_PUPPET`.
        """
        points = sum(len(part.points) for part in parts if isinstance(part, ShapePart))
        if points > SHAPE_POINTS_PER_PUPPET:
            raise out_of_range(_TOO_MANY_POINTS)
        return parts

    @field_validator("landmarks")
    @classmethod
    def check_each_is_a_length_down(cls, landmarks: dict[Landmark, float]) -> dict[Landmark, float]:
        """Refuse a landmark a hair below the top: a shot divides by how far down it crops.

        One at the top, or above it, is out of order, which says more; so is `head_top` anywhere
        but 0.

        Returns:
            The landmarks, untouched.

        Raises:
            PydanticCustomError: One is above 0 and less than `PUPPET_SMALLEST`.
        """
        if any(
            0 < down < PUPPET_SMALLEST
            for landmark, down in landmarks.items()
            if landmark is not Landmark.HEAD_TOP
        ):
            raise out_of_range(_TOO_NEAR_THE_TOP)
        return landmarks

    @model_validator(mode="after")
    def check_landmarks_complete_and_ordered(self) -> Self:
        """Require every landmark of the puppet's plan, and all it declares in head-to-foot order.

        Returns:
            The validated puppet.

        Raises:
            ValueError: A landmark its plan requires is missing, `head_top` is not zero, the
                values do not increase downward, or the root sits at a landmark it does not declare.

        A human's nine are required rather than optional-with-defaults because any shot
        type may crop at any of them, so a person missing one is a puppet that cannot be
        framed at some perfectly ordinary shot. A quadruped's four are what a shot means on
        any body; one it leaves out is cropped at the next one below it.
        """
        required = REQUIRED_LANDMARKS[self.body_plan]
        missing = [landmark for landmark in required if landmark not in self.landmarks]
        if missing:
            why = (
                "every landmark is required because any shot type may crop there"
                if self.body_plan is BodyPlan.HUMAN
                else f"a {self.body_plan.value} declares {_listed(required)}, and a shot that "
                "crops at another it leaves out crops at the next one below"
            )
            raise _fault(
                f"puppet '{echo(self.name)}' is missing landmarks "
                f"{[m.value for m in missing]}; {why}",
                "landmarks",
            )
        if self.landmarks[Landmark.HEAD_TOP] != 0:
            raise _out_of_place(
                _NOT_THE_ORIGIN,
                self.landmarks[Landmark.HEAD_TOP],
                "landmarks",
                Landmark.HEAD_TOP.value,
            )

        declared = [landmark for landmark in Landmark if landmark in self.landmarks]
        for earlier, later in pairwise(declared):
            if self.landmarks[later] <= self.landmarks[earlier]:
                raise _fault(
                    f"puppet '{echo(self.name)}': landmarks must increase downward from head_top "
                    f"to feet, but {self.landmarks[later]} follows {self.landmarks[earlier]}",
                    "landmarks",
                    later.value,
                )
        if self.root_landmark not in self.landmarks:
            raise _fault(
                f"puppet '{echo(self.name)}': root_landmark '{self.root_landmark.value}' is not "
                "one of its landmarks; declare it, or set `root_landmark` to one it declares",
                "root_landmark",
            )
        return self

    @model_validator(mode="after")
    def check_skeleton_is_a_tree(self) -> Self:
        """Require the skeleton to be a tree rooted at `root`.

        Returns:
            The validated puppet.

        Raises:
            ValueError: The root is undefined or has a parent, another joint has none or
                names one that does not exist, or a joint sits in a cycle.

        Forward kinematics accumulates each joint's transform from its parent's. A
        cycle would make that non-terminating and an orphan would leave a limb with no
        defined position, so both are rejected here rather than discovered at pose time.
        """
        if self.root not in self.joints:
            raise _fault(
                f"puppet '{echo(self.name)}': root joint '{echo(self.root)}' is not defined", "root"
            )
        if self.joints[self.root].parent is not None:
            raise _out_of_place(
                _ROOT_WITH_A_PARENT, self.joints[self.root].parent, "joints", self.root, "parent"
            )

        for name, joint in self.joints.items():
            if joint.parent is None and name != self.root:
                raise _out_of_place(_NO_PARENT, joint, "joints", name)
            if joint.parent is not None and joint.parent not in self.joints:
                raise _fault(
                    f"puppet '{echo(self.name)}': joint '{echo(name)}' names unknown "
                    f"parent '{echo(joint.parent)}'",
                    "joints",
                    name,
                    "parent",
                )

        # Every joint but the root has a parent, so a walk up from one ends at the root or goes
        # round. A joint already known to reach it ends the walk, so each joint is stepped
        # through once in all.
        reach: set[str] = {self.root}
        for name in self.joints:
            walked: set[str] = set()
            cursor: str | None = name
            while cursor is not None and cursor not in reach:
                if cursor in walked:
                    raise _fault(
                        f"puppet '{echo(self.name)}': joint '{echo(name)}' sits in a cycle",
                        "joints",
                        name,
                        "parent",
                    )
                walked.add(cursor)
                cursor = self.joints[cursor].parent
            reach |= walked
        return self

    @model_validator(mode="after")
    def check_joint_references(self) -> Self:
        """Require every joint name mentioned anywhere to exist.

        Covers parts, anchors, the face, the gaze origin, and every angle in every
        declared pose.

        Returns:
            The validated puppet.

        Raises:
            ValueError: Something references a joint or anchor that is not declared.
        """

        def require(joint: str, context: str, *loc: str | int) -> None:
            if joint not in self.joints:
                raise _fault(
                    f"puppet '{echo(self.name)}': {context} references unknown joint "
                    f"'{echo(joint)}'",
                    *loc,
                )

        for index, part in enumerate(self.parts):
            if isinstance(part, BonePart):
                require(part.from_joint, "part", "parts", index, "from")
                require(part.to_joint, "part", "parts", index, "to")
            else:
                require(part.at, "part", "parts", index, "at")
        for anchor_name, anchor in self.anchors.items():
            require(anchor.joint, f"anchor '{echo(anchor_name)}'", "anchors", anchor_name, "joint")
        require(self.face.joint, "face", "face", "joint")
        for feature, spec in self.face.features.items():
            require(
                spec.joint,
                f"face feature '{feature.value}'",
                "face",
                "features",
                feature.value,
                "joint",
            )

        if self.gaze.origin not in self.anchors:
            raise _fault(
                f"puppet '{echo(self.name)}': gaze origin '{echo(self.gaze.origin)}' is "
                "not a declared anchor",
                "gaze",
                "origin",
            )
        for pose_name, angles in self.poses.items():
            for joint in angles:
                require(joint, f"pose '{echo(pose_name)}'", "poses", pose_name, joint)
        return self

    @model_validator(mode="after")
    def check_face_is_drawable(self) -> Self:
        """Require paired features to come in pairs, and expressions to be usable.

        Returns:
            The validated puppet.

        Raises:
            ValueError: One half of a left/right pair is declared without the other,
                a puppet declares expressions but no features for them to move, or it
                declares expressions without a `neutral` one.

        The `neutral` check is not pedantry. `CastMember.expression` defaults to
        `neutral`, so a puppet that declares expressions without one fails on every
        panel that does not name an expression explicitly -- which is most of them.
        """
        # Seen from the side, one eye is all there is to see.
        paired = self.face.view is FaceView.FRONT
        for feature in self.face.features:
            twin = feature.twin
            if paired and twin is not None and twin not in self.face.features:
                raise _fault(
                    f"puppet '{echo(self.name)}': face feature '{feature.value}' is declared "
                    f"without its pair '{twin.value}'; a face with one eyebrow is a "
                    "typo far more often than it is a character. A face seen from the side "
                    "says `face: {view: profile}`, and may then declare one",
                    "face",
                    "features",
                    feature.value,
                )

        if self.expressions and not self.face.features:
            raise _fault(
                f"puppet '{echo(self.name)}' declares expressions but no face features for "
                "them to move; add `face.features` or drop the expressions",
                "expressions",
            )
        return self

    @model_validator(mode="after")
    def check_default_pose(self) -> Self:
        """Require the core vocabulary: each core pose of its plan, each core expression of a face.

        Returns:
            The validated puppet.

        Raises:
            ValidationError: The puppet leaves out a core pose or a core expression.

        A document that names only core poses and expressions is then valid with any
        puppet, so a model that keeps to them cannot name one the puppet lacks -- the
        fault the compiler alone used to notice. `standing_neutral` and `neutral` are what
        a member gets unasked, so without them every member that names none would fail
        on its own line, and nothing would say the puppet is what is wrong.
        """
        # A puppet with no face has nothing for an expression to move: it draws every one
        # alike, and so takes every core expression without declaring any.
        faced = bool(self.face.features)
        # Each plan has its own core poses, so the message names whose; the core
        # expressions are every faced puppet's, whatever its plan.
        every = "every person" if self.body_plan is BodyPlan.HUMAN else f"every {self.body_plan}"
        for declared, core, what, whose in (
            (self.poses, CORE_POSES[self.body_plan], "poses", every),
            (
                self.expressions,
                CORE_EXPRESSIONS if faced else (),
                "expressions",
                "every puppet with a face",
            ),
        ):
            missing = [name for name in core if name not in declared]
            if missing:
                said = _core_missing(missing, core, what, whose)
                raise _placed(
                    PydanticCustomError("core_missing", "{said}", {"said": said}), missing, what
                )
        return self

    @property
    def total_height(self) -> float:
        """Head top to feet, in the puppet's own native units."""
        return self.landmarks[Landmark.FEET]

    @property
    def heads_tall(self) -> float:
        """Height in head-heights -- the classic figure-drawing proportion.

        The unit the camera works in. Two puppets of different `heads_tall` framed at
        the same shot produce figures of visibly different build, which is the whole
        reason the shipped library has a 7.5-head character and a taller one.
        """
        return self.total_height / self.units_per_head

    def _without(self, kind: str, wanted: str, names: Iterable[str]) -> str:
        """What is said of a pose or an expression this puppet does not have.

        The ones it has are named, unless the puppet is a file a document named and was read from
        disk: it may be any file the document reached, and no message quotes what one holds.
        """
        if self._read_from.disk is not None:
            return (
                f"puppet file '{echo(self._read_from.disk)}' has no {kind} '{echo(wanted)}'; "
                f"the ones it has are under `{kind}s` in it"
            )
        return (
            f"puppet '{echo(self.name)}' has no {kind} '{echo(wanted)}'; available: "
            f"{echo_names(names)}"
        )

    def pose_angles(self, pose: str) -> dict[str, float]:
        """Look up the joint angles for a named pose.

        Args:
            pose: Name of a pose this puppet declares.

        Returns:
            Joint name to angle in degrees. Joints absent from the mapping keep their
            rest angle.

        Raises:
            UnknownPoseError: This puppet has no pose by that name. The message lists
                the ones it does have. Also a `KeyError`, so `except KeyError` keeps
                working.
        """
        if pose not in self.poses:
            raise UnknownPoseError(self._without("pose", pose, self.poses))
        return self.poses[pose]

    def expression_states(self, expression: str) -> ExpressionSpec:
        """Look up the feature states for a named expression.

        The counterpart of :meth:`pose_angles <scenet.assets.contract.PuppetSpec.pose_angles>`,
        and deliberately identical in shape down to the error: an expression is
        selected by name exactly as a pose is.

        Args:
            expression: Name of an expression this puppet declares.

        Returns:
            The states its features take.

        Raises:
            UnknownExpressionError: This puppet has no expression by that name. The
                message lists the ones it does have. Also a `KeyError`, so
                `except KeyError` keeps working.

        Example:
            >>> from scenet import default_library
            >>> alice = default_library().get("alice")
            >>> alice.expression_states("angry").mouth.value
            'frown'
        """
        if expression not in self.expressions:
            raise UnknownExpressionError(self._without("expression", expression, self.expressions))
        return self.expressions[expression]


class PuppetLibrary:
    """A set of puppets, by name: what a cast member's `reference` is looked up in.

    Built by hand from a mapping, read from a directory of `*.puppet.yaml` files, or the two
    shipped puppets from :func:`default_library <scenet.assets.contract.default_library>`.
    Every compile takes one as `library=`.

    Example:
        >>> import scenet
        >>> from scenet import PuppetLibrary, default_library
        >>> alice = default_library().get("alice")
        >>> library = PuppetLibrary({"alice": alice})
        >>> library.names()
        ('alice',)
        >>> scenet.compile_panel("cast: {a: {reference: alice}}", library=library).core.actors[
        ...     0
        ... ].reference
        'alice'

    See Also:
        :func:`load_puppet <scenet.assets.contract.load_puppet>`, to read one puppet.
        :class:`PuppetSpec <scenet.assets.contract.PuppetSpec>`, what each puppet is.
    """

    def __init__(self, puppets: Mapping[str, PuppetSpec]) -> None:
        """Hold a copy of an already-loaded mapping of puppets.

        Args:
            puppets: Puppet name to specification. Usually built by
                :meth:`from_directory <scenet.assets.contract.PuppetLibrary.from_directory>`
                rather than passed in directly -- but constructing one by hand is how
                you supply your own characters without touching the filesystem. Changing the
                mapping afterwards changes nothing here, so threads can share a library.

        Raises:
            MalformedAssetError: A name is not a `str`, or a value is not a `PuppetSpec`. Also
                a `ValueError`.
        """
        self._puppets = dict(puppets)
        for name, spec in self._puppets.items():
            if not isinstance(name, str):
                raise MalformedAssetError(
                    f"a puppet's name is a str, not {type(name).__name__}: {echo_quoted(name)}"
                )
            if not isinstance(spec, PuppetSpec):
                raise MalformedAssetError(
                    "a PuppetLibrary holds PuppetSpec values, and the one named "
                    f"{echo_quoted(name)} is of type {type(spec).__name__}; read one with "
                    "load_puppet"
                )

    @classmethod
    def from_directory(cls, directory: Path) -> Self:
        """Load every `*.puppet.yaml` in a directory.

        Args:
            directory: Directory to scan. Not searched recursively.

        Returns:
            A library containing every puppet found.

        Raises:
            MalformedAssetError: Two files declare the same puppet name, or one is not a
                well-formed puppet. Also a `ValueError`.
            FileReadError: The directory or a file cannot be read: a
                :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
                `FileNotFoundError`, for a directory that is not there.

        Files are visited in sorted order so that a duplicate-name collision reports the
        same offender on every platform, whatever order the filesystem hands them back.
        """
        record_dependency(directory)
        # Opened first: `glob` gives nothing, in silence, for a directory that is not there.
        try:
            with os.scandir(directory):
                pass
        except OSError as exc:
            raise FileReadError.of(exc) from exc
        except ValueError as exc:
            raise FileReadError(errno.EINVAL, UNSPELLABLE, str(directory)) from exc
        puppets: dict[str, PuppetSpec] = {}
        # Sorted so that a duplicate-name collision reports the same offender on
        # every platform, whatever order the filesystem hands files back in.
        for path in sorted(directory.glob("*.puppet.yaml")):
            spec = load_puppet(path)
            if spec.name in puppets:
                raise MalformedAssetError(
                    f"duplicate puppet name '{echo(spec.name)}': an earlier file declares it too",
                    source=path,
                )
            puppets[spec.name] = spec
        return cls(puppets)

    def get(self, name: str) -> PuppetSpec:
        """Look up one puppet by name.

        Args:
            name: The name a cast member's `reference` field points at.

        Returns:
            That puppet's specification.

        Raises:
            UnknownPuppetError: No puppet by that name. The message lists what is
                available, because the usual cause is a typo.
        """
        if name not in self._puppets:
            raise UnknownPuppetError(
                f"unknown character '{echo(name)}'; the library has {echo_names(self._puppets)}"
            )
        return self._puppets[name]

    def names(self) -> tuple[str, ...]:
        """Every puppet name in this library, sorted.

        Example:
            >>> from scenet import default_library
            >>> default_library().names()
            ('alice', 'bob')
        """
        return tuple(sorted(self._puppets))

    def with_puppets(self, puppets: Mapping[str, PuppetSpec]) -> "PuppetLibrary":
        """This library and more puppets, each under the reference that names it.

        Args:
            puppets: Reference to puppet: a puppet file's, by the path a cast member writes.

        Returns:
            A new library. This one is unchanged.
        """
        return PuppetLibrary({**self._puppets, **puppets})


def load_puppet(path: Path) -> PuppetSpec:
    """Read one `*.puppet.yaml` file into a validated specification.

    Args:
        path: The puppet file to read.

    Returns:
        The validated puppet, ready to be posed.

    Raises:
        MalformedAssetError: The file is not UTF-8, not valid YAML -- including a key
            written twice in one mapping -- or not a mapping; or the mapping is not a
            well-formed puppet: an out-of-order landmark, a skeleton that is not a tree, a
            joint referring to a parent that does not exist. Also a `ValueError`.
        FileReadError: The file cannot be read: a
            :exc:`MissingFileError <scenet.errors.MissingFileError>`, also a
            `FileNotFoundError`, when it is not there.

    Note:
        A puppet a document names by path is read by the compile instead, and a fault in it
        is located in the document as well.

    Example:
        >>> from scenet import default_library, load_puppet
        >>> from scenet.assets.contract import DEFAULT_LIBRARY_PATH
        >>> alice = load_puppet(DEFAULT_LIBRARY_PATH / "alice.puppet.yaml")
        >>> alice.name
        'alice'
        >>> round(alice.heads_tall, 1)
        7.5

    See Also:
        :meth:`PuppetLibrary.from_directory <scenet.assets.contract.PuppetLibrary.from_directory>`,
        to read a whole directory at once.
    """
    record_dependency(path)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise MalformedAssetError("not UTF-8 text", source=path) from exc
    except OSError as exc:
        raise FileReadError.of(exc) from exc
    # After the clause for UTF-8, which is one too: what is left is the name.
    except ValueError as exc:
        raise FileReadError(errno.EINVAL, UNSPELLABLE, str(path)) from exc
    try:
        # A second `pointing:` used to replace the first without a word.
        data = load(text, as_json=is_json_file(path))
    except yaml.YAMLError as exc:
        raise MalformedAssetError(str(exc), source=path) from exc
    if not isinstance(data, dict):
        raise MalformedAssetError("expected a mapping at the top level", source=path)
    # Its extension keys are nobody's, and its language and schema are the file's own.
    head, data = split_head(stripped(data), ASSET_KEYS)
    later = language_fault(head)
    if later is not None:
        raise MalformedAssetError(f"scenet: {later}", source=path)
    try:
        AssetHead.model_validate(head)
        return PuppetSpec.model_validate(data)
    except ValidationError as exc:
        raise MalformedAssetError(summarise(exc, what="puppet"), source=path) from exc


class PuppetFileError(NamedFileError):
    """A puppet file a cast member names, there and wrong: located in it.

    Its `file` is the path the member's `reference` writes, relative to the document, and
    its `loc` is that `reference`.
    """

    KIND = "puppet file"
    RULE = PUPPET_RULE


def is_puppet_file(reference: str) -> bool:
    """Whether a cast member's `reference` names a puppet file rather than a shipped puppet.

    A path is never a name: `alice` is the shipped puppet whatever sits beside the
    document, and `puppets/alice.puppet.yaml` is a file, whatever it calls itself.

    Example:
        >>> from scenet.assets.contract import is_puppet_file
        >>> is_puppet_file("puppets/pip.puppet.yaml"), is_puppet_file("alice")
        (True, False)
    """
    return reference.lower().endswith((PUPPET_SUFFIX, JSON_PUPPET_SUFFIX))


def load_puppet_file(
    declared: str, base: Folder | None, *, loc: tuple[str | int, ...] = ()
) -> PuppetSpec:
    """Read the puppet file a cast member names, beside the document or among the files sent.

    Read as a document's font and picture are: relative to the folder it is in, with `/`
    between folders, never absolute -- so a document and its puppets travel together, and
    the command line, the playground and the MCP server all read it the same way.

    Args:
        declared: The path the member's `reference` writes.
        base: The document's folder, or the files sent with it, or `None` for text with
            neither.
        loc: Where in the document the file is named: the member's `reference`.

    Returns:
        The validated puppet.

    Raises:
        PanelSyntaxError: Rule `puppet-file`, for a path that cannot be read, located
            where the document names it.
        PuppetFileError: The same rule, for a file that is there and is not a puppet,
            located in it too: not text, not YAML, a key written twice or unknown, or a
            puppet the validators refuse -- at the key they find wrong.

    Example:
        >>> from scenet.assets.contract import DEFAULT_LIBRARY_PATH, load_puppet_file
        >>> bob = (DEFAULT_LIBRARY_PATH / "bob.puppet.yaml").read_bytes()
        >>> load_puppet_file("puppets/mine.puppet.yaml", {"puppets/mine.puppet.yaml": bob}).name
        'bob'
    """
    puppet, _, _ = read_model(
        declared,
        base,
        PuppetSpec,
        what="puppet",
        error=PuppetFileError,
        holds="a puppet's name, landmarks, joints, parts, anchors, face and the rest",
        unknown_key="not a key a puppet has here",
        loc=loc,
        tags=frozenset({"bone", "blob", "shape"}),
    )
    if not isinstance(base, Mapping):
        puppet._read_from = ReadFrom(declared)  # pyright: ignore[reportPrivateUsage]  # set by the reader, in the model's own module
    return puppet


def library_for(
    puppets: Mapping[str, str], base: Folder | None, library: PuppetLibrary
) -> PuppetLibrary:
    """The puppets a cast is drawn from: a library, and every puppet file the cast names.

    Each file is read once, however many members it draws, and filed under the reference
    that names it, so everything downstream looks a member's puppet up by its `reference`
    as it always has. Only what the cast names is read: a file beside the document that
    nobody casts changes nothing.

    Args:
        puppets: Each cast member's `reference`, by actor id, in the cast's order.
        base: The document's folder, or the files sent with it.
        library: The puppets a name finds: the shipped ones, unless a caller gave others.

    Returns:
        `library` itself when the cast names no file, or a new one with them added.

    Raises:
        PanelSyntaxError: Rule `puppet-file`, for the first member whose file cannot be
            read, as :func:`load_puppet_file <scenet.assets.contract.load_puppet_file>`
            reports it.
    """
    files: dict[str, PuppetSpec] = {}
    for actor, reference in puppets.items():
        if is_puppet_file(reference) and reference not in files:
            files[reference] = load_puppet_file(reference, base, loc=("cast", actor, "reference"))
    return library.with_puppets(files) if files else library


DEFAULT_LIBRARY_PATH = Path(__file__).parent / "library"


def default_library() -> PuppetLibrary:
    """Load the puppets shipped with Scenet.

    Two characters of deliberately different build, so that a bug in camera scaling
    cannot hide behind two figures that happen to be the same height.

    Returns:
        A library containing `alice` and `bob`.

    Note:
        It reads the shipped puppet files on every call, and caches nothing: call it once
        and pass the library on. It raises nothing; the shipped puppets are checked when the
        package is built.

    Example:
        >>> from scenet import default_library
        >>> library = default_library()
        >>> round(library.get("alice").heads_tall, 1)
        7.5

    See Also:
        :class:`PuppetLibrary <scenet.assets.contract.PuppetLibrary>`, to build one of your own.
    """
    return PuppetLibrary.from_directory(DEFAULT_LIBRARY_PATH)
