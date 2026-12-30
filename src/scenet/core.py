"""Panel Core: the resolved intermediate format.

Every position is absolute and numeric, but identifiers survive -- which is what
separates this from SVG. A Core document can be read, diffed, hand-adjusted and
re-emitted.

Golden-file tests target this tier rather than the SVG, because it changes only when
layout genuinely changes. Diffing SVG text is brittle: a reordered attribute or a
different path-rounding convention produces a huge diff that means nothing.
"""

import functools
import json
import re
import warnings
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Annotated, Any, ClassVar, Literal, NamedTuple, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    JsonValue,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    StringConstraints,
    Tag,
    ValidationError,
    ValidationInfo,
    WithJsonSchema,
    field_validator,
    model_serializer,
    model_validator,
)
from pydantic.fields import FieldInfo
from pydantic.json_schema import SkipJsonSchema

from scenet.assets.contract import PUPPET_RULE, BodyPlan, is_puppet_file
from scenet.errors import CoreSyntaxError, RuleViolationError, UnknownActorError
from scenet.frontends.common import summarise
from scenet.geom import PRECISION, BBox, Circle, Point, Vector, rounded
from scenet.identifiers import END, shown
from scenet.images import MediaType
from scenet.ir import (
    HOLDABLE_PATTERN,
    IDENTIFIER_PATTERN,
    IDENTIFIERS,
    NOT_IN_XML,
    UNTAGGED,
    BalloonKind,
    CameraAngle,
    CaptionKind,
    Direction,
    Face,
    Fit,
    Identifier,
    Mark,
    MassKind,
    Palette,
    Pattern,
    Plane,
    ShotType,
    Side,
    SvgKey,
    SvgText,
    TimeOfDay,
    Weather,
    tag_by,
)
from scenet.namespace import LANGUAGE_CHARACTERS, LANGUAGE_PATTERN
from scenet.paths import check_relative
from scenet.places import Place
from scenet.safe_yaml import echo, echo_few, echo_quoted

#: The format this reader reads and writes, as `major.minor`. A major changes what a reader
#: must understand to read a document at all; a minor only adds what a reader that does not
#: know it can ignore, so a reader of 2.0 reads every 2.x. See docs/reference/panel_core.md.
CORE_FORMAT_MAJOR = 2
CORE_FORMAT_MINOR = 1
CORE_FORMAT_VERSION = f"{CORE_FORMAT_MAJOR}.{CORE_FORMAT_MINOR}"

#: What one unit of every length, position and size in a Core is: a tenth of a millimetre,
#: which is what a unit prints as.
CORE_UNITS = "0.1mm"

#: Where a Core's schemas are published, one folder per format version, so a document's
#: `$schema` is the address of the schema of the version it names and stays so.
CORE_SCHEMA_BASE = "https://creatoan.github.io/scenet/schemas/core"
PANEL_CORE_SCHEMA = f"{CORE_SCHEMA_BASE}/{CORE_FORMAT_VERSION}/panel.schema.json"
PAGE_CORE_SCHEMA = f"{CORE_SCHEMA_BASE}/{CORE_FORMAT_VERSION}/page.schema.json"
BOOK_CORE_SCHEMA = f"{CORE_SCHEMA_BASE}/{CORE_FORMAT_VERSION}/book.schema.json"

#: The extensions a renderer built from this package implements, by name. None: an extension
#: is a renderer's own, and Scenet's emitters do not draw any. A document that *requires* one
#: is refused here, because drawing it without would draw something it said was not it.
KNOWN_EXTENSIONS: frozenset[str] = frozenset()

#: A reverse-DNS name, which an extension is known by: lower case, at least two labels.
EXTENSION_NAME = r"^[a-z0-9][a-z0-9-]*(?:\.[a-z0-9][a-z0-9-]*)+$"
ExtensionName = Annotated[str, StringConstraints(pattern=EXTENSION_NAME)]

#: How a version is written: ASCII digits, without a leading zero, nine at most each side.
#: One way to write each version, so the same document is the same bytes, and a bound, so no
#: version is a number too long to read.
_NUMBER = "(0|[1-9][0-9]{0,8})"
_VERSION = re.compile(rf"{_NUMBER}\.{_NUMBER}", re.ASCII)

#: A version of the format this reader reads: of this major, any minor.
THIS_MAJOR = rf"^{CORE_FORMAT_MAJOR}\.(?:0|[1-9][0-9]{{0,8}})$"


def _schema_address(kind: str) -> str:
    """What a document's `$schema` may be, by the kind of document it is.

    The address of that kind's schema at any version of this major. It is written back as
    this version's.
    """
    return (
        f"^{re.escape(CORE_SCHEMA_BASE)}/{CORE_FORMAT_MAJOR}\\.(?:0|[1-9][0-9]{{0,8}})/"
        f"{kind}\\.schema\\.json$"
    )


def _this_version(_: str) -> str:
    """A version of this major, as this reader writes it: its own."""
    return CORE_FORMAT_VERSION


#: The kinds of `drawing` this version has. A newer minor may add one, which this leaves out.
KNOWN_DRAWINGS: frozenset[str] = frozenset({"mannequin", "parts"})

#: The digest a Core knows a file by: SHA-256, as 64 lowercase hexadecimal digits. A renderer
#: is handed files by it, and a PDF names a picture by it, so it is never anything else.
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

#: Text a Core holds that an output writes -- a line, a name, a pose: any string an SVG can
#: hold, which is every string without a character XML has no way to write. Escaped wherever
#: it is written; refused here only for what no escaping can write.
CoreText = Annotated[SvgKey, Pattern(HOLDABLE_PATTERN)]

#: What every colour a Core holds is: `#rrggbb`, the one form the emitter writes into a
#: `fill`, a `stroke` or a `stop-color`. A Core is hand-edited and read back, so a value that
#: is anything else is refused where it is, instead of being drawn: authored YAML cannot put
#: a quotation mark in a colour, and a document read back must not be able to either.
HEX_COLOUR = r"^#[0-9a-fA-F]{6}$"

#: A colour, `#rrggbb`.
Tone = Annotated[str, StringConstraints(pattern=HEX_COLOUR)]

#: A colour, or nothing: `""` is "none was chosen", left out of the JSON where the field is
#: new, and what a tone without a twin in the palette says.
OptionalTone = Annotated[str, StringConstraints(pattern=r"^(?:#[0-9a-fA-F]{6})?$")]

#: What a shape is filled or stroked with: a colour, or `none`, which a hollow sound effect
#: is filled with.
Paint = Annotated[str, StringConstraints(pattern=r"^(?:#[0-9a-fA-F]{6}|none)$")]

#: The language a document's words are in, a BCP 47 tag, as the document wrote it.
CoreLanguage = Annotated[
    str, StringConstraints(pattern=LANGUAGE_PATTERN, max_length=LANGUAGE_CHARACTERS)
]

#: What a Core calls a thing it draws: an identifier, as the document it was compiled from
#: wrote it, because the SVG it is drawn as writes it into an `id`.
CoreId = Annotated[Identifier, WithJsonSchema({"type": "string", "pattern": IDENTIFIER_PATTERN})]


class CoreModel(BaseModel):
    """Base for every Panel Core type: frozen, and rejecting unknown keys.

    Strictness matters more here than in the IR. A Core document is something a user
    may hand-edit and feed back in, and a silently-ignored key would mean their edit
    had no effect with nothing to say so. `json.loads` reads `NaN` and `Infinity`, and
    neither is a coordinate, so a Core holding one is refused rather than drawn.

    What Scenet does not interpret has a place of its own, on every object: `extras`, for
    anything, and `extensions`, for data a renderer reads under its reverse-DNS name. Both
    are read back as values and written as every value is: keys sorted, each number in its
    shortest form, a duplicated key's last value. A field at its declared default is left out of
    the JSON, so what a document does not say is what the model says it is.

    Attributes:
        extras: Anything a tool wants to keep on this object. Never interpreted, never
            checked, its values written back as they were read.
        extensions: Data for a renderer, under its reverse-DNS name: lower-case letters,
            digits and hyphens, in two or more parts joined by dots. Its values are written
            back as they were read; a renderer that does not know the name ignores it, unless
            the document lists it in `extensions_required`.
    """

    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, populate_by_name=True
    )

    #: The fields written whatever their value, though they have a default: a document's
    #: header, and the tag that says which of several shapes an object is.
    always: ClassVar[frozenset[str]] = frozenset()

    extras: dict[str, JsonValue] = Field(default_factory=dict, repr=False)
    extensions: dict[ExtensionName, JsonValue] = Field(default_factory=dict, repr=False)

    @model_validator(mode="before")
    @classmethod
    def _set_aside_what_a_newer_minor_wrote(cls, data: object, info: ValidationInfo) -> object:
        """Under a newer minor, take out what this reader does not know, and say where it was.

        A document of a newer minor version of the format may carry a key this version has no
        field for. That is not a typo, so it is not refused: it is left out of what is read,
        and named for the report. Everywhere else an unknown key stays an error.
        """
        unknown = (info.context or {}).get("unknown")
        if unknown is None or not isinstance(data, dict):
            return data
        known = {
            alias
            for name, field in cls.model_fields.items()
            for alias in (name, field.validation_alias, field.alias)
            if isinstance(alias, str)
        }
        extra = [key for key in data if key not in known]
        if not extra:
            return data
        unknown.extend(f"{cls.__name__}.{key}" for key in extra)
        return {key: value for key, value in data.items() if key in known}

    @model_serializer(mode="wrap")
    def _leave_out_what_is_default(
        self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> dict[str, Any]:
        """Leave a field out of the JSON when it is what the model says it is by default.

        Driven by the model, so a field added with a default needs nothing else to keep a
        document that does not use it as short as it was. Only the JSON is shortened: a model
        dumped to Python keeps every field.
        """
        data: dict[str, Any] = handler(self)
        if info.mode != "json":
            return data
        for name, field in type(self).model_fields.items():
            key = (field.serialization_alias or field.alias or name) if info.by_alias else name
            if key not in data or name in self.always or field.is_required():
                continue
            if getattr(self, name) == field.get_default(call_default_factory=True):
                del data[key]
        return data


def _known(values: Iterable[str]) -> FieldInfo:
    """A schema's note of the values the language has, for a field that takes any string.

    A Core says which place, shot or hour a panel was made with and does not decide what
    there is: the language does, and grows. The note is `examples`, which an editor offers
    and a validator does not enforce, so a document naming a place a newer Scenet added
    still validates -- and still draws, because nothing is drawn from the name.
    """
    return Field(json_schema_extra={"examples": [str(value) for value in values]})


class Transform(CoreModel):
    """Where a puppet's root joint lands, and how it is scaled and mirrored."""

    x: float
    """Where the puppet's root joint lands, across, in panel units."""
    y: float
    """Where it lands, down, in panel units."""
    scale: float
    """Panel units per puppet unit."""
    mirrored: bool
    """Whether the puppet is flipped to face left."""


class Box(CoreModel):
    """A rectangle, as stored in a Core document.

    The serialisable twin of :class:`BBox <scenet.geom.BBox>`. The geometry code works in
    `BBox`; this is what gets written to JSON, with every value already rounded so the
    file is byte-identical across platforms.

    Attributes:
        x: Left edge.
        y: Top edge.
        width: Extent rightward.
        height: Extent downward.
    """

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        """The right edge, `x + width`."""
        return self.x + self.width

    @property
    def bottom(self) -> float:
        """The bottom edge, `y + height`."""
        return self.y + self.height

    @classmethod
    def of(cls, bbox: BBox) -> Self:
        """Build a `Box` from a geometry `BBox`, rounding for emission.

        Args:
            bbox: The box to convert.

        Returns:
            The serialisable equivalent, with all four values rounded.
        """
        return cls(
            x=rounded(bbox.x),
            y=rounded(bbox.y),
            width=rounded(bbox.width),
            height=rounded(bbox.height),
        )

    def as_bbox(self) -> BBox:
        """Convert back to a geometry `BBox` for further computation."""
        return BBox(self.x, self.y, self.width, self.height)


class Disc(CoreModel):
    """A circle, as stored in a Core document.

    Usually a face exclusion zone -- the region no balloon may cover. Also a fleck of
    falling snow, which is the same shape and wants the same rounding.

    Attributes:
        cx: Centre x.
        cy: Centre y.
        r: Radius.
    """

    cx: float
    cy: float
    r: float

    @classmethod
    def of(cls, circle: Circle) -> Self:
        """Build a `Disc` from a geometry `Circle`, rounding for emission.

        Args:
            circle: The circle to convert.

        Returns:
            The serialisable equivalent.
        """
        return cls(cx=rounded(circle.cx), cy=rounded(circle.cy), r=rounded(circle.r))

    def as_circle(self) -> Circle:
        """Convert back to a geometry `Circle` for further computation."""
        return Circle(self.cx, self.cy, self.r)


class Capsule(CoreModel):
    """A limb segment, as a thick line with rounded ends."""

    start: tuple[float, float]
    """One end's centre, in panel units."""
    end: tuple[float, float]
    """The other end's centre, in panel units."""
    width: float
    """How thick it is, in panel units."""


class Blob(CoreModel):
    """A rounded mass -- a head, a hand -- drawn as a filled circle.

    Attributes:
        centre: `(x, y)` of the centre.
        radius: Radius in panel units.
    """

    centre: tuple[float, float]
    radius: float


class FaceStroke(CoreModel):
    """One line of a drawn face, already sampled into straight segments.

    Curves are sampled during compilation rather than emitted as Bezier control
    points, so that everything an expression does is a number here. A face can then be
    read, diffed and hand-adjusted exactly like the rest of this tier, and the emitter
    has nothing left to decide.

    Attributes:
        mark: Always `stroke`. What distinguishes this from a `FaceDisc`.
        id: Which feature this draws -- `brow_l`, `mouth`, and so on.
        points: The polyline, in panel coordinates.
        width: Stroke width in panel units.
        closed: Whether the last point joins back to the first, which is what makes an
            open mouth a shape rather than a stray arc.
    """

    always: ClassVar[frozenset[str]] = frozenset({"mark"})

    mark: Literal["stroke"] = "stroke"
    id: CoreId
    points: tuple[tuple[float, float], ...]
    width: float
    closed: bool = False


class FaceDisc(CoreModel):
    """A round mark on a face -- an eye, or the pupil inside it.

    Attributes:
        mark: Always `disc`.
        id: Which feature this draws.
        centre: `(x, y)` of the centre.
        radius: Radius in panel units.
        filled: Filled marks are pupils; outlined ones are the eyes around them.
        width: Outline width in panel units, ignored when `filled`.
    """

    always: ClassVar[frozenset[str]] = frozenset({"mark"})

    mark: Literal["disc"] = "disc"
    id: CoreId
    centre: tuple[float, float]
    radius: float
    filled: bool = False
    width: float = 0.0


#: One mark on a drawn face, or of the emanata drawn around it -- they are made of the
#: same two primitives. Chosen by its `mark`, exactly as a script entry is by its verb, so
#: a hand-edited disc with a bad radius is not also reported as every reason it is not a
#: stroke. A mark written without the tag is still accepted.
FaceMark = Annotated[
    Annotated[FaceStroke, Tag("stroke")]
    | Annotated[FaceDisc, Tag("disc")]
    | Annotated[SkipJsonSchema[FaceStroke | FaceDisc], Tag(UNTAGGED)],
    tag_by("mark"),
]


class CoreMass(CoreModel):
    """One tonal mass of the backdrop, resolved to a numeric polygon.

    The same discipline as `capsules`, `blobs` and `face_marks`: everything the emitter
    needs is a number by the time it gets here, so drawing a backdrop involves no layout
    decision at all.

    Attributes:
        id: Stable identifier, `m0`, `m1`, ... back to front.
        kind: What the mass is made of. Carried so a Core document stays readable -- it
            is not consulted when drawing, since the tone is already resolved. The depth
            export reads it: the sky is at infinity, and a ground, floor, water or ceiling
            recedes.
        plane: How far back it sits.
        depth: Painter's order, shared with the actors. Backdrop planes are negative;
            a foreground mass sits above the frontmost actor.
        tone: The `#rrggbb` fill, already chosen from the value ladder. Always the grey,
            whatever the palette: it is the value, and every decision was made on it.
        polygon: The silhouette, in panel coordinates.
        colour: The tone's twin in the panel's palette, which is what is drawn when
            there is one. Left out of the JSON in `mono`.
    """

    id: CoreId
    kind: Annotated[CoreText, _known(MassKind)]
    plane: Plane
    depth: int
    tone: Tone
    polygon: tuple[tuple[float, float], ...]
    colour: OptionalTone = ""


class CoreVeil(CoreModel):
    """The atmospheric noise layer, as parameters rather than as pixels.

    SVG has Perlin noise built in through `feTurbulence`, and the specification includes
    reference code, so a fixed `seed` is reproducible **by definition**: the emitted text
    is byte-identical. Browsers agree only approximately on what to paint from it, which
    is fine and is exactly why the determinism contract is on the SVG text and has never
    been on pixels.

    Attributes:
        tone: The `#rrggbb` the veil is tinted.
        opacity: How much of it lands, `0 .. 1`.
        frequency: `baseFrequency`, per panel unit.
        octaves: `numOctaves`.
        seed: `seed`, derived from the declared content and the panel size.
        colour: The tone's twin in the panel's palette, tinting the veil when there is
            one. Left out of the JSON in `mono`.
    """

    tone: Tone
    opacity: float
    frequency: float
    octaves: int
    seed: int
    colour: OptionalTone = ""


class CoreStreak(CoreModel):
    """One streak of falling rain.

    The width is on :class:`CoreAtmosphere <scenet.core.CoreAtmosphere>` rather than
    here: every streak in a panel shares it, and repeating it per streak would make the
    file longer without making it say anything more.
    """

    start: tuple[float, float]
    """Where the streak starts, in panel units."""
    end: tuple[float, float]
    """Where it ends, in panel units."""


class CoreAtmosphere(CoreModel):
    """What the air is doing, resolved.

    Attributes:
        time: When the panel happens. Recorded rather than re-derived, for the same
            reason `CoreCaption.italic` is: the emitter must not be able to draw
            something the solver did not resolve.
        weather: What is falling, if anything.
        tone: The atmosphere's own value at this hour.
        veil: The noise layer -- fog, or cloud for rain and snow.
        streaks: Rain, every streak at the same angle.
        flecks: Snow.
        streak_width: Stroke width for a streak, in panel units.
        fall_tone: What rain and snow are drawn in -- ink over a bright sky, paper over
            a dark one. Resolved rather than left to the emitter, because which one
            reads is a fact about this panel.
        colour: The atmosphere's tone in the panel's palette. Left out of the JSON when
            there is none.
        fall_colour: What rain is drawn in, in the panel's palette. Decided on the grey,
            like `fall_tone`; snow has none, being white by convention. Left out of the
            JSON when there is none.
    """

    time: Annotated[CoreText, _known(TimeOfDay)]
    weather: Weather
    tone: Tone
    veil: CoreVeil | None = None
    streaks: tuple[CoreStreak, ...] = ()
    flecks: tuple[Disc, ...] = ()
    streak_width: float = 0.0
    fall_tone: OptionalTone = ""
    colour: OptionalTone = ""
    fall_colour: OptionalTone = ""

    @property
    def fall_opacity(self) -> float:
        """The layer's translucency, fixed by the Core's kind of falling weather."""
        return 0.50 if self.weather is Weather.RAIN else 0.85


#: What a path a Core keeps may hold, as `check_relative` reads it: no control character and
#: no backslash, and nothing an SVG cannot hold either.
_IN_A_PATH = r"[^\x00-\x1f\x7f\\\ud800-\udfff\ufffe\uffff]"

#: A path read the same way on every system, as a schema pattern: not only white space, not
#: absolute, with no drive (any one character and a colon, as Windows reads one), and no
#: character `check_relative` refuses. The end is `(?![\s\S])`, not `$`, which a validator in
#: Python lets match before a final line break.
RELATIVE_PATH = rf"^(?=[\s\S]*\S)(?!/)(?!.:){_IN_A_PATH}*(?![\s\S])"

#: A cast member's `reference`, as a schema pattern: a puppet's name, which is any text, or a
#: puppet file's path, which is a relative path as above.
PUPPET_REFERENCE = (
    r"^(?:(?![\s\S]*\.[pP][uU][pP][pP][eE][tT]\.(?:[yY][aA][mM][lL]|[jJ][sS][oO][nN])(?![\s\S]))"
    rf"[^{NOT_IN_XML}]*|(?=[\s\S]*\S)(?!/)(?!.:){_IN_A_PATH}*)(?![\s\S])"
)


def _relative(href: str) -> str:
    """Refuse a hand-edited link no document could have written."""
    check_relative(href, what="image", rule="image-file")
    return href


def _puppet_reference(reference: str) -> str:
    """Refuse a hand-edited path to a puppet file that no document could have written."""
    if is_puppet_file(reference):
        check_relative(reference, what="puppet", rule=PUPPET_RULE)
    return reference


class CoreImage(CoreModel):
    """A supplied picture behind the cast, placed.

    Everything a renderer needs, resolved: where the picture is, what it is, and the
    rectangle it is drawn in. Nothing about its content -- the solver never saw any.

    Attributes:
        href: The path exactly as the document wrote it, relative to the document. A
            linked SVG points at the picture by it; nothing else about where the file
            was reaches the output.
        media_type: `image/png` or `image/jpeg`, from the file's own bytes -- what a
            `data:` URI of it is labelled.
        sha256: The digest of its bytes, which is what it is known by: an embedding
            renderer is handed bytes by digest, and refuses a Core naming bytes it was
            not given, or another file handed under that digest, as it refuses a font.
        pixels: Its size, `(width, height)`, read from its header.
        fit: How it fills the panel.
        preserve_aspect_ratio: The same fit in SVG's words, `xMidYMid slice` for `cover`
            and `xMidYMid meet` for `contain`. Recorded rather than derived, as
            :attr:`CoreCaption.italic <scenet.core.CoreCaption.italic>` is: the emitter
            copies it. `box` already has the picture's proportions, so a renderer that
            reads them as the compiler did draws the same either way; this says what to
            do to one that does not.
        box: Where the picture is drawn, in panel units: centred, larger than the panel
            under `cover` and cropped by it, inside it under `contain`. Change it and
            the picture moves.
        keep_out: The regions of the picture its artwork contract asks lettering to stay
            off, in panel units: what balloons, captions and sound effects paid to
            cover, and were never forbidden to. Left out of the JSON when there are none.
    """

    href: Annotated[CoreText, AfterValidator(_relative), Pattern(RELATIVE_PATH)]
    media_type: MediaType
    sha256: Sha256
    pixels: tuple[int, int]
    fit: Fit
    preserve_aspect_ratio: Literal["xMidYMid slice", "xMidYMid meet"]
    box: Box
    keep_out: tuple[tuple[tuple[float, float], ...], ...] = ()


class CoreBackdrop(CoreModel):
    """Where the panel is, resolved: masses, tones, the air, or a supplied picture.

    Attributes:
        horizon: Where the ground meets what is behind it, in panel units. Left out over
            a supplied picture, whose horizon the compiler does not know.
        seed: What every silhouette in here was generated from. Kept so that a Core
            document explains itself: two panels with the same masses and different
            skylines differ here, and here is where to look.
        masses: The tonal masses, back to front.
        atmosphere: The air, or None when the weather is clear.
        image: The supplied picture behind everything, or None. Left out of the JSON
            when unset.
        place: The named place these masses are -- `street`, `docks` -- whether `place:`
            wrote them or an author wrote the same list out. None for masses no place
            expands into, and over a picture. A name for what is here, never read to draw
            it. Left out of the JSON when None.
        time: The hour the values were chosen for, which `atmosphere` records too
            but only when something is in the air. None over a picture, whose hour is in
            the picture. Left out of the JSON when None.

    Optional on :class:`PanelCore <scenet.core.PanelCore>`, so every document written
    before this existed is still a valid one -- which is why adding it did not need a
    `format_version` bump, the same argument captions made. `image` and a missing
    `horizon` are additions of the same kind: a backdrop of masses reads and writes
    byte for byte as it did.
    """

    horizon: float | None = None
    seed: int
    masses: tuple[CoreMass, ...] = ()
    atmosphere: CoreAtmosphere | None = None
    image: CoreImage | None = None
    place: Annotated[CoreText, _known(Place)] | None = None
    time: Annotated[CoreText, _known(TimeOfDay)] | None = None


class CoreMannequin(CoreModel):
    """How a mannequin is drawn: limbs, heads, a face and the marks around it.

    The shipped puppets are mannequins, and these are the primitives the SVG emitter draws
    them from. They are one kind of `drawing` among the kinds a puppet may have, so a puppet
    drawn some other way adds a kind and leaves the contract an actor carries -- where it
    is, how big, where its face and joints are -- exactly as it was.

    Attributes:
        kind: Always `mannequin`: what says this is the shape a mannequin is drawn from.
        capsules: Limb segments, as thick rounded lines.
        blobs: Rounded masses such as the head.
        face_marks: The drawn face -- brows, eyes, pupils, nose, mouth -- as resolved
            numeric primitives. Empty when the puppet declares no features, or when the
            figure is too small for features to read as anything but a smudge.
        emanata: The marks drawn around the character, as the same strokes and discs a face
            is made of. Empty when there are no marks, or when the figure is too small to
            have a face. Ids are numbered per mark: `plewd_0`, `plewd_1`, ...
    """

    always: ClassVar[frozenset[str]] = frozenset({"kind"})

    kind: Literal["mannequin"] = "mannequin"
    capsules: tuple[Capsule, ...] = ()
    blobs: tuple[Blob, ...] = ()
    face_marks: tuple[FaceMark, ...] = ()
    emanata: tuple[FaceMark, ...] = ()


class PartCapsule(CoreModel):
    """A limb of a drawing made of parts: a thick line with rounded ends.

    Attributes:
        shape: Always `capsule`. What distinguishes this from the other two shapes.
        start: One end's centre, in panel units.
        end: The other end's centre.
        width: How thick it is, its line included.
        fill: The value it is filled with. Always the grey, whatever the palette.
        colour: The fill's twin in the panel's palette, drawn in place of it when there is
            one. Left out of the JSON when there is none.
        line: The width of the ink line around it, in panel units, drawn inside `width`; 0
            for no line.
    """

    shape: Literal["capsule"]
    start: tuple[float, float]
    end: tuple[float, float]
    width: Annotated[float, Field(ge=0)]
    fill: Tone = "#e8e6e1"
    colour: OptionalTone = ""
    line: Annotated[float, Field(ge=0)] = 3.0


class PartDisc(CoreModel):
    """A rounded mass of a drawing made of parts: a filled circle.

    Attributes:
        shape: Always `disc`.
        centre: `(x, y)` of the centre, in panel units.
        radius: Its radius, to the middle of its line.
        fill: The value it is filled with. Always the grey, whatever the palette.
        colour: The fill's twin in the panel's palette, drawn in place of it when there is
            one. Left out of the JSON when there is none.
        line: The width of the ink line around it, in panel units; 0 for no line.
    """

    shape: Literal["disc"]
    centre: tuple[float, float]
    radius: Annotated[float, Field(ge=0)]
    fill: Tone = "#e8e6e1"
    colour: OptionalTone = ""
    line: Annotated[float, Field(ge=0)] = 3.0


class PartPolygon(CoreModel):
    """A silhouette of a drawing made of parts: hair, an ear, the fold of a skirt.

    A curve is already sampled into straight segments, as a :class:`FaceStroke
    <scenet.core.FaceStroke>`'s is, so everything drawn is a number here.

    Attributes:
        shape: Always `polygon`.
        points: Its corners, in panel units, three at least; the last joins the first.
        fill: The value it is filled with. Always the grey, whatever the palette.
        colour: The fill's twin in the panel's palette, drawn in place of it when there is
            one. Left out of the JSON when there is none.
        line: The width of the ink line around it, in panel units, centred on its edge; 0
            for no line.
    """

    shape: Literal["polygon"]
    points: Annotated[tuple[tuple[float, float], ...], Field(min_length=3)]
    fill: Tone = "#e8e6e1"
    colour: OptionalTone = ""
    line: Annotated[float, Field(ge=0)] = 3.0


def _read_as(
    value: object,
    info: ValidationInfo,
    *,
    key: str,
    tag: object,
    models: Mapping[str, type[CoreModel]],
) -> object:
    """An object read as the model its tag names, so a fault in it is said of that model alone.

    A union tries every member and reports what each one refused. Read here as the one it
    says it is, it reports that one's faults, each where it is in the document.
    """
    model = models.get(tag) if isinstance(tag, str) else None
    if model is None:
        kinds = " or ".join(json.dumps(name) for name in models)
        found = "is missing" if tag is None else f"is {_shown(tag)}"
        raise ValueError(f'"{key}" {found}, and the format has {kinds} here')
    return model.model_validate(value, context=info.context)


_SHAPES = {"capsule": PartCapsule, "disc": PartDisc, "polygon": PartPolygon}


def _as_its_shape(value: object, info: ValidationInfo) -> object:
    """A part read as the shape it says it is; one built in Python is one already."""
    if not isinstance(value, dict):
        return value
    return _read_as(value, info, key="shape", tag=value.get("shape"), models=_SHAPES)


#: One part of a drawing made of parts, chosen by its `shape`.
Part = Annotated[PartCapsule | PartDisc | PartPolygon, BeforeValidator(_as_its_shape)]


class CoreParts(CoreModel):
    """How a figure is drawn from parts of its own: an ordered list of filled shapes.

    What a :class:`CoreMannequin <scenet.core.CoreMannequin>` cannot say: a silhouette, a
    fill or a line of a part's own, or a mass behind a limb. New in format 2.1, and
    what a puppet that a mannequin cannot say compiles to.

    Attributes:
        kind: Always `parts`: what says this is the shape a figure is drawn from. Never left
            out, since a drawing that names no kind is a mannequin.
        items: The parts, back to front: each is drawn over the ones before it.
        face_marks: The drawn face, exactly as a mannequin's, over every part.
        emanata: The marks drawn around the character, as a mannequin's, over the face.
    """

    kind: Literal["parts"]
    items: tuple[Part, ...] = ()
    face_marks: tuple[FaceMark, ...] = ()
    emanata: tuple[FaceMark, ...] = ()


_DRAWINGS = {"mannequin": CoreMannequin, "parts": CoreParts}


def _as_its_kind(value: object, info: ValidationInfo) -> object:
    """A drawing read as the kind it says it is, and as a mannequin when it does not say."""
    if not isinstance(value, dict):
        return value
    tag = value.get("kind", "mannequin")
    return _read_as(value, info, key="kind", tag=tag, models=_DRAWINGS)


#: How an actor is drawn, chosen by its `kind`.
Drawing = Annotated[CoreMannequin | CoreParts, BeforeValidator(_as_its_kind)]


class CoreActor(CoreModel):
    """One character, fully resolved: placed, posed, scaled and measured.

    This is the geometric contract in its final form. Everything the emitter needs to
    draw the figure, and everything the balloon placer needed to avoid it, with no
    reference to artwork of any kind.

    Attributes:
        id: The actor id from the panel source.
        reference: Which puppet was used, as the cast names it: a shipped puppet's name,
            or a puppet file's path relative to the document, exactly as written.
            Two actors may share one.
        pose: Which named pose was applied.
        expression: Which named expression was applied.
        transform: Where the root joint landed, and the scale and mirroring applied.
        anchors: Named attachment points -- `mouth`, `eyes`, and whatever else the
            puppet declared -- already in panel coordinates.
        face_exclusion: The disc no balloon may overlap.
        gaze: Unit direction the character is facing, `(dx, dy)`. Derived from the
            head's rotation, and what balloon placement reads to keep out of a line of
            sight.
        gaze_aim: Unit direction from the eyes to whoever this character is
            `looking_at`, or None when they are looking at nobody. Separate from
            `gaze` because it is known only after every actor has been placed, and
            because balloon placement must go on reading the same vector it always
            has. This is what aims the pupils.
        marks: Which emanata were asked for -- `plewds`, `grawlixes`, and so on. Any string:
            the language checks them, the reader does not.
        emanata_zones: One polygon per mark, enclosing what it draws. Balloons and
            captions pay to cover these and are never forbidden to. Kept apart from
            `hull` on purpose: the hull is what staging spaces characters by, and a
            character who starts sweating must not move.
        hull: Convex silhouette, used for the soft occlusion cost.
        drawing: How the figure is drawn, apart from where it is. For a puppet the shipped
            library makes, a :class:`CoreMannequin <scenet.core.CoreMannequin>`; for one drawn
            from shapes of its own, a :class:`CoreParts <scenet.core.CoreParts>`. Nothing
            above is read from it, so a renderer that draws some other way reads the same
            contract. Left out of the JSON when None.
        depth: Painter's order. Lower is drawn first, so higher sits in front.
        joints: Where every joint of the skeleton landed, by the puppet's name for it, in
            panel coordinates. `_l` and `_r` are the sides of the screen in the
            puppet's rest pose, so on a figure facing left `shoulder_l` is on the right.
            Nothing here draws from them; they are the posed skeleton, for an export.
        features: Where each face feature point sits -- `eye_l`, `nose`, `mouth` and the
            rest the puppet declares -- in panel coordinates. The anatomy, not the
            marks: the same whatever the expression, and recorded when the face is too
            small to draw.
        looking_at: Whom this character looks at: an actor id, or the name of
            somebody heard from off panel. `gaze_aim` is the direction; this is who.
        body_plan: What kind of body it has: `human`, `quadruped`. Any string, as `pose` is:
            the drawing and the contract are the same whatever it says. The OpenPose export
            reads it, since only a person has a person's skeleton. Left out of the JSON for
            `human`.

    The geometric contract is above; what is drawn is under `drawing`.
    """

    id: CoreId
    reference: Annotated[CoreText, AfterValidator(_puppet_reference), Pattern(PUPPET_REFERENCE)]
    pose: CoreText
    transform: Transform
    anchors: dict[CoreText, tuple[float, float]]
    face_exclusion: Disc
    gaze: tuple[float, float]
    hull: tuple[tuple[float, float], ...]
    expression: CoreText = "neutral"
    gaze_aim: tuple[float, float] | None = None
    marks: tuple[Annotated[CoreText, _known(Mark)], ...] = ()
    emanata_zones: tuple[tuple[tuple[float, float], ...], ...] = ()
    # Of the kinds of drawing this version has: a mannequin, or parts. A kind is a value of the
    # format, as a key is, so one this version does not have is refused where it is written --
    # `"mannequinn"` is a typo, not a drawing of nothing -- and a newer minor's is left out and
    # named, as a key it added would be.
    drawing: Drawing | None = None
    # Painter's order: lower values are drawn first, so higher values sit in front.
    depth: int = 0
    joints: dict[CoreText, tuple[float, float]] = Field(default_factory=dict)
    features: dict[CoreText, tuple[float, float]] = Field(default_factory=dict)
    looking_at: SvgText | None = None
    body_plan: Annotated[CoreText, _known(BodyPlan)] = BodyPlan.HUMAN.value

    @model_validator(mode="before")
    @classmethod
    def _leave_out_a_drawing_a_newer_minor_drew(cls, data: object, info: ValidationInfo) -> object:
        """Under a newer minor, take out a drawing of a kind this version has not, and say so.

        Kept, it would be written back as a document of this version that this version
        refuses. Left out, the actor is its contract alone: drawn as nothing, with everything
        placed around it where it was.
        """
        unknown = (info.context or {}).get("unknown")
        if unknown is None or not isinstance(data, dict):
            return data
        drawing = data.get("drawing")
        kind = drawing.get("kind", "mannequin") if isinstance(drawing, dict) else "mannequin"
        if isinstance(kind, str) and kind in KNOWN_DRAWINGS:
            return data
        unknown.append(f"a drawing of kind {json.dumps(kind)}")
        return {key: value for key, value in data.items() if key != "drawing"}

    @property
    def mannequin(self) -> CoreMannequin | None:
        """The mannequin this actor is drawn as, or None when it is drawn some other way."""
        return self.drawing if isinstance(self.drawing, CoreMannequin) else None

    @property
    def bounds(self) -> BBox:
        """Axis-aligned bounds of the silhouette."""
        xs = [x for x, _ in self.hull]
        ys = [y for _, y in self.hull]
        return BBox(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _in_grey(actor: CoreActor) -> CoreActor:
    """An actor with the colour of every part it is drawn from taken out: its fills stay."""
    drawing = actor.drawing
    if not isinstance(drawing, CoreParts):
        return actor
    items = tuple(item.model_copy(update={"colour": ""}) for item in drawing.items)
    return actor.model_copy(update={"drawing": drawing.model_copy(update={"items": items})})


class CoreFigure(CoreModel):
    """A figure a supplied picture draws, as its artwork contract declares it.

    Not a :class:`CoreActor <scenet.core.CoreActor>`: nobody posed it, so it has no
    transform, no skeleton and nothing to draw -- the picture draws it. What is here is
    what lettering worked around, in panel units, mapped from the picture's pixels through
    the same fit as the picture's `box`.

    Attributes:
        figure: Its name in the contract.
        actor: The cast member it plays, or None for a figure nobody cast -- whose face
            lettering kept clear of just the same. Left out of the JSON when None.
        face_exclusion: The disc no balloon, caption or sound effect may overlap.
        mouth: Where a tail it speaks aims, if the contract declares one; otherwise the
            face's centre. Left out of the JSON when None.
        body: Its silhouette, which lettering paid to cover. Left out of the JSON when
            the contract declares none.
    """

    figure: SvgText
    face_exclusion: Disc
    actor: SvgText | None = None
    mouth: tuple[float, float] | None = None
    body: tuple[tuple[float, float], ...] = ()


class Speaking(NamedTuple):
    """Somebody a balloon points at, in a Core: the face, and where its tail aims."""

    face: Disc
    mouth: tuple[float, float]


class Tail(CoreModel):
    """The pointer from a balloon to its speaker's mouth.

    `control` is present only when the straight route was obstructed and the tail had
    to bend, which keeps the common case honest about being a simple straight line.
    """

    start: tuple[float, float]
    """Where it leaves the balloon, in panel units."""
    end: tuple[float, float]
    """Its point, at the speaker's mouth, or on the frame for a speaker off panel."""
    control: tuple[float, float] | None = None
    """The control point of the curve it bends along, or `None` when it is straight."""
    width: float = 14.0
    """How wide it is where it leaves the balloon, in panel units."""

    @property
    def is_curved(self) -> bool:
        """Whether this tail had to bend around an obstacle."""
        return self.control is not None


class CoreRun(CoreModel):
    """A stretch of one line set in one face.

    Attributes:
        text: The characters.
        face: The face they are measured and drawn in.
    """

    text: CoreText
    face: Face


def _check_runs(lines: tuple[str, ...], runs: tuple[tuple[CoreRun, ...], ...]) -> None:
    """Refuse runs that do not spell their lines, which would draw text never measured."""
    if not runs:
        return
    if len(runs) != len(lines):
        raise ValueError(f"runs must be given for every line: {len(lines)} lines, {len(runs)} runs")
    for index, (line, cut) in enumerate(zip(lines, runs, strict=True)):
        spelled = "".join(run.text for run in cut)
        if spelled != line:
            raise ValueError(
                f"the runs of line {index} spell {echo_quoted(spelled)}, not {echo_quoted(line)}"
            )


class CoreFont(CoreModel):
    """A font file the lettering was measured in, named by what is in it.

    Attributes:
        family: Its family name, from the font's own `name` table.
        style: Its style within the family.
        sha256: The digest of the file's bytes. A renderer is handed fonts by this, and
            refuses to draw a panel whose fonts it was not handed: lettering drawn in a
            face it was not measured in would not fit the balloons drawn for it.

    Never a path. Where the file was is a fact about one machine, and a Core is the same
    wherever it was compiled.
    """

    family: CoreText
    style: CoreText
    sha256: Sha256


class CoreLine(CoreModel):
    """Where one line of lettering is set: its baseline, and every letter along it.

    Panel Core says where the letters are, so that no renderer has to measure a font to
    draw a balloon: it looks each letter's outline up by its character and its face, and
    puts it where this says. The numbers are the solver's measurement, rounded; they are
    what the balloon was sized for.

    Attributes:
        origin: Where the line starts: the left edge of its first letter, on its baseline,
            in panel units. A balloon centres its lines, a caption sets them flush left, and
            both are already in this number.
        width: How far the line runs from `origin`, to the end of its last letter's advance.
            The balloon's margin on either side of a line is read from this and `origin`
            with the box.
        offsets: For each run of the line -- or the whole line as one, when it has no
            emphasis -- the distance from `origin` along the baseline to the origin of each
            of its characters, in panel units, whether or not the character has an outline.
            Kerning is in these numbers. A letter and the combining marks after it are drawn
            as the one letter they make when the face has it, at the letter's origin; each
            mark's offset is then the letter's end, and nothing is drawn there.
        glyph_ids: Reserved for text that has been shaped, where what is drawn is not one
            glyph per character. Scenet does not shape text yet, so it is always empty, left
            out of the JSON, and refused when a document gives it.
    """

    origin: tuple[float, float]
    width: float
    offsets: tuple[tuple[float, ...], ...]
    glyph_ids: Annotated[tuple[tuple[int, ...], ...], Field(json_schema_extra={"maxItems": 0})] = ()

    @field_validator("glyph_ids")
    @classmethod
    def _not_shaped_yet(cls, value: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
        """Refuse glyph ids: no emitter draws them, so a document that gave them would lie.

        Returns:
            The value, empty.

        Raises:
            ValueError: It is not empty.
        """
        if value:
            raise ValueError(
                "glyph_ids is reserved for shaped text, which this Scenet does not draw; "
                "leave it out"
            )
        return value


def _check_setting(
    lines: tuple[str, ...],
    runs: tuple[tuple[CoreRun, ...], ...],
    setting: tuple[CoreLine, ...],
) -> None:
    """Refuse a setting that does not give every line its letters, which would draw none."""
    if len(setting) != len(lines):
        raise ValueError(
            f"setting must be given for every line: {len(lines)} lines, {len(setting)} set"
        )
    for index, (line, placed) in enumerate(zip(lines, setting, strict=True)):
        shape = [len(run.text) for run in runs[index]] if runs else [len(line)]
        if [len(offsets) for offsets in placed.offsets] != shape:
            raise ValueError(
                f"the offsets of line {index} must give one for each character of each run: "
                f"[{', '.join(echo_few(map(str, shape)))}]"
            )


class CoreBalloon(CoreModel):
    """One balloon, placed and with its lettering already broken into lines.

    Attributes:
        id: Stable identifier, `b0`, `b1`, ... in script order.
        speaker: Actor id of whoever is talking -- or, when `off_panel` is set, the name
            of somebody off panel, who is not an actor.
        order: Position in reading order, counting from zero.
        kind: Which sort of balloon to draw.
        box: Where it sits.
        lines: The **resolved** line breaking, not the source string.
        font_size: Type size in panel units.
        line_height: Baseline-to-baseline distance in panel units.
        tail: The pointer to the speaker's mouth.
        runs: For a line with emphasis, the line cut wherever its face changes, so each
            run is drawn in the face it was measured in. Empty when no line has any --
            and then left out of the JSON, so a balloon without emphasis reads and writes
            exactly as it did before emphasis existed. `lines` stays the plain text.
        setting: Where each line is set, one for each of `lines`: its baseline, and where
            every letter of it sits. A renderer looks the outlines up and places them here.
        label: Who says it, how, and the words -- `Bob, whispering: I know.` -- as
            accessible output reads it. Left out of the JSON when unset.
        off_panel: The side of the frame an off-panel speaker is on, which the tail ends on;
            then `speaker` names somebody who is not an actor. Left out of the JSON when
            unset, so every Core written before it reads, and is written, as it was.

    Storing broken lines rather than the original string is deliberate. Wrapping is
    decided during compilation against real font metrics; if the emitter re-measured,
    it could disagree with the solver about how wide the balloon needed to be, and the
    text would overflow the shape drawn for it.
    """

    id: CoreId
    speaker: CoreText
    order: int
    kind: BalloonKind
    box: Box
    # The *resolved* line breaking, not the source string. Wrapping is decided during
    # compilation using real font metrics, so the emitter never re-measures and can
    # never disagree with the solver about how wide the balloon needed to be.
    lines: tuple[CoreText, ...]
    font_size: Annotated[float, Field(gt=0)]
    line_height: float
    tail: Tail
    setting: tuple[CoreLine, ...]
    runs: tuple[tuple[CoreRun, ...], ...] = ()
    # Set when the speaker is off panel: the side of the frame they are on, which the
    # tail ends on. Then `speaker` names somebody who is not an actor. Left out of the
    # document when unset, so every Core written before it reads -- and is written --
    # exactly as it was.
    off_panel: Side | None = None
    # Who says it, how, and the words, as a screen reader is to read them. Left out of the
    # document when unset, so a Core written before it reads as it did.
    label: SvgText | None = None

    @model_validator(mode="after")
    def check_runs(self) -> "CoreBalloon":
        """Runs, when given, must spell each line exactly.

        Returns:
            The validated balloon.

        Raises:
            ValueError: A line has no runs, or its runs spell something else.
        """
        _check_runs(self.lines, self.runs)
        _check_setting(self.lines, self.runs, self.setting)
        return self


class CoreCaption(CoreModel):
    """One caption box, placed and with its lettering already broken into lines.

    Attributes:
        id: Stable identifier, `c0`, `c1`, ... in the order the captions appear.
        order: Position in the panel's reading order. Captions and balloons share one
            sequence, so a caption written between two lines of dialogue takes the
            number between theirs.
        kind: What the box is doing, which is what decides how it is set.
        box: Where it sits.
        lines: The **resolved** line breaking, quotation marks included. A `spoken`
            caption's quotes are part of the text by the time it reaches here, because
            marks added after measurement would not fit the box drawn for them.
        font_size: Type size in panel units.
        line_height: Baseline-to-baseline distance in panel units.
        italic: Whether the lettering is set in the italic face. Recorded rather than
            re-derived from `kind` so the emitter cannot draw the box in a face the
            solver did not measure it in.
        fill: The value the box is filled with, resolved from the declared tone.
        ink: The value the lettering is drawn in. Chosen against `fill` by contrast, so
            a dark box is lettered in paper -- reversed type. Resolved rather than left
            to the emitter for the same reason `italic` is, and the same reason
            :attr:`CoreAtmosphere.fall_tone <scenet.core.CoreAtmosphere>` is: which
            mark reads is a fact about the panel.
        speaker: Who is talking, for a `spoken` caption. **Not an actor id**: the
            speaker is off panel, so this resolves to nobody in `actors`.
        setting: Where each line is set, exactly as on
            :class:`CoreBalloon <scenet.core.CoreBalloon>`: flush left inside the box's
            padding, not centred.
        runs: For a line with emphasis, the line cut wherever its face changes, exactly
            as on :class:`CoreBalloon <scenet.core.CoreBalloon>`. Left out of the JSON
            when empty.
        label: What the box says, and in whose voice -- `Caption: Midnight.` -- without
            the quotation marks a `spoken` caption is lettered with. Left out of the JSON
            when unset.
        colour: The fill's twin in the panel's palette: a `warm` caption's yellow,
            drawn in place of `fill` when there is one. `fill` stays the value, and `ink`
            was chosen against it. Left out of the JSON when there is none.

    There is no tail. That is the difference that makes this its own type rather than
    a fifth :class:`BalloonKind <scenet.ir.BalloonKind>`.

    `fill` and `ink` are defaulted to the white and the near-black every caption has
    had since captions shipped, so a Core document written before tones existed is
    still a valid one -- which is why adding them needed no `format_version` bump.
    """

    id: CoreId
    order: int
    kind: CaptionKind
    box: Box
    lines: tuple[CoreText, ...]
    font_size: Annotated[float, Field(gt=0)]
    line_height: float
    italic: bool
    setting: tuple[CoreLine, ...]
    fill: Tone = "#ffffff"
    ink: Tone = "#111111"
    speaker: CoreText | None = None
    runs: tuple[tuple[CoreRun, ...], ...] = ()
    label: SvgText | None = None
    colour: OptionalTone = ""

    @model_validator(mode="after")
    def check_runs(self) -> "CoreCaption":
        """Runs, when given, must spell each line exactly.

        Returns:
            The validated caption.

        Raises:
            ValueError: A line has no runs, or its runs spell something else.
        """
        _check_runs(self.lines, self.runs)
        _check_setting(self.lines, self.runs, self.setting)
        return self


class CoreGlyph(CoreModel):
    """One letter of a sound effect, where it is drawn.

    Attributes:
        char: The letter, one character. Its outline comes from the display face the Core
            names.
        origin: Where its baseline starts, in panel units.
        angle: Its rotation about `origin`, in degrees clockwise.
    """

    char: Annotated[CoreText, StringConstraints(min_length=1, max_length=1)]
    origin: tuple[float, float]
    angle: float


class CoreSfx(CoreModel):
    """One sound effect, placed, with every letter resolved.

    Attributes:
        id: `s0`, `s1`, ... in script order.
        order: Its number in the panel's one reading order, which it shares with
            balloons and captions. It is exempt from the geometric reading-order rule: a
            sound sits where the sound is.
        text: The sound, as written -- what a reader of the text is given.
        source: The actor it comes from, if it names one.
        font_size: Its type size in panel units, in the display face.
        glyphs: Every letter: where it starts, and how far it is turned. The arc and the
            rotation are already in these numbers, so the emitter decides nothing.
        zone: What the letters cover, outline included: the polygon balloons and captions
            paid to avoid, and which no face was allowed inside.
        fill: What the letters are filled with -- ink, or `none` for a hollow effect.
        stroke: What they are outlined in -- a paper halo, or ink for a hollow effect.
        stroke_width: The outline's width, in panel units.
        hollow: Whether it is an open effect: all outline, so the art shows through.
        label: The sound as it is read -- `Sound effect, from Bob: BLAM.` Left out of the
            JSON when unset.
    """

    id: CoreId
    order: int
    text: CoreText
    font_size: Annotated[float, Field(gt=0)]
    glyphs: tuple[CoreGlyph, ...]
    zone: tuple[tuple[float, float], ...]
    fill: Paint
    stroke: Paint
    stroke_width: float
    source: CoreText | None = None
    hollow: bool = False
    label: SvgText | None = None


class CoreCamera(CoreModel):
    """The camera's verdict for a panel, recorded.

    Every position in a Core already follows from it, so nothing here is read to draw the
    panel; it says what framed it. The shot asked for and the angle are what a reader of
    the panel would name; the numbers are what the solver made of them.

    Attributes:
        shot: The shot asked for -- the tightest the camera would go.
        angle: The camera's height, which changed the headroom and nothing else.
        reference: The puppet the shot was composed on, as the cast names it: the
            `reference` of the member written first.
        scale: The one scale every actor is drawn at.
        headroom: The air above the reference actor's head, as a fraction of the panel's
            height.
        footroom: The room below the crop line, as a fraction of the panel's height.
        pullback: How far the camera retreated to fit the cast in the frame: 1.0 for
            the shot as asked, less when it was loosened.
    """

    shot: Annotated[CoreText, _known(ShotType)]
    angle: Annotated[CoreText, _known(CameraAngle)]
    reference: Annotated[CoreText, AfterValidator(_puppet_reference), Pattern(PUPPET_REFERENCE)]
    scale: float
    headroom: float
    footroom: float
    pullback: float = 1.0


class CoreDocument(CoreModel):
    """What every Core document says first: what it is, which version, in which units.

    Attributes:
        schema_url: The versioned address of the JSON Schema it is written to, `$schema` in
            the file.
        format: Which document this is: `scenet.panel`, `scenet.page` or `scenet.book`.
        format_version: `major.minor`. A reader refuses a major it does not know, and reads
            a newer minor of one it does, ignoring what it cannot interpret and saying so.
        units: What one unit of every length and position is: `0.1mm`, a tenth of a
            millimetre.
        extensions_required: The names, in `extensions`, a reader must implement to draw
            this document as it was meant: lower-case letters, digits and hyphens, in two or
            more parts joined by dots. A reader that does not refuses it.
    """

    always: ClassVar[frozenset[str]] = frozenset(
        {"schema_url", "format", "format_version", "units"}
    )

    #: Whether a document of this kind without a header is one of format 1, to upgrade.
    #: Format 1 had panels and pages, and no books.
    upgraded_from_one: ClassVar[bool] = True

    format_version: Annotated[
        str, StringConstraints(pattern=THIS_MAJOR), AfterValidator(_this_version)
    ] = CORE_FORMAT_VERSION
    units: Literal["0.1mm"] = CORE_UNITS
    extensions_required: tuple[ExtensionName, ...] = ()


def lettered_faces(
    balloons: Iterable[CoreBalloon], captions: Iterable[CoreCaption], sfx: Iterable[CoreSfx]
) -> tuple[Face, ...]:
    """The faces lettering is set in, in the order :class:`Face <scenet.ir.Face>` lists them.

    A balloon is set in the regular face, a caption in the regular or the italic, a sound
    effect in the display face, and a run of emphasis in the face it names. These are the
    faces :attr:`PanelCore.fonts <scenet.core.PanelCore.fonts>` must name.

    Example:
        >>> import scenet
        >>> from scenet.core import lettered_faces
        >>> core = scenet.compile_panel(
        ...     "{cast: {a: {reference: alice}}, script: [{say: {by: a, text: Hi _you_.}}]}"
        ... ).core
        >>> [face.value for face in lettered_faces(core.balloons, core.captions, core.sfx)]
        ['regular', 'bold_italic']
    """
    used: set[Face] = set()
    for balloon in balloons:
        used.add(Face.REGULAR)
        used.update(run.face for line in balloon.runs for run in line)
    for caption in captions:
        used.add(Face.ITALIC if caption.italic else Face.REGULAR)
        used.update(run.face for line in caption.runs for run in line)
    if any(True for _ in sfx):
        used.add(Face.DISPLAY)
    return tuple(face for face in Face if face in used)


class PanelCore(CoreDocument):
    """A fully resolved panel: numeric, named, and ready to emit.

    The middle tier, and the architectural idea of the project. Every position here is
    absolute and final, but **identifiers survive** -- which is exactly what separates
    this from SVG. You can read a Core document, see that `alice` sits at x=280 with her
    balloon top-left of her head, change one number, and emit it again.

    The approach is borrowed from Vega-Lite, which compiles a high-level grammar into a
    lower-level one before emitting anything drawable.

    Attributes:
        schema_url: `$schema` in the file: the versioned address of the schema it is
            written to.
        format: Always `scenet.panel`.
        format_version: The version of the format, `major.minor`.
        units: Always `0.1mm`: a unit is a tenth of a millimetre.
        extensions_required: The extensions a reader must implement to draw this document as
            it was meant, by reverse-DNS name: lower-case letters, digits and hyphens, in two
            or more parts joined by dots. A reader that does not refuses it. Left out when
            empty.
        extras: Anything a tool wants to keep on the document, never interpreted. Left out
            when empty.
        extensions: Data for a renderer, under its reverse-DNS name: lower-case letters,
            digits and hyphens, in two or more parts joined by dots. Left out when empty.
        width: Panel width in panel units.
        height: Panel height in panel units.
        actors: Resolved characters, back to front by `depth`, and at one depth left to
            right as staged. The SVG draws them back to front too, but breaks a tie at one
            depth by id (`scenet.core.art_in_paint_order`).
        balloons: Resolved balloons, in reading order.
        captions: Resolved caption boxes, in reading order. Balloons and captions
            share one `order` sequence, since the reader takes them in one sequence.
        backdrop: Where the panel is, or None when it says nothing about that -- which
            is every panel written before the setting layer existed.
        exclusions: Areas the lettering kept clear of because something is drawn over
            them: on a page, the insets set into this panel, ringed by a gutter. The art
            under them is drawn as if they were not there. Left out of the JSON when
            empty, so a panel with no inset reads and writes exactly as it always did.
        outline: For a panel in a slanted tier, the shape of its border: four corners,
            clockwise from the top left, in panel units. The panel is drawn clipped to it,
            and its lettering stays inside it. Left out of the JSON for a rectangle.
        sfx: Sound effects, in script order. Left out of the JSON when there are none.
        fonts: Every face the lettering is set in, by face, the shipped ones included:
            each by its family, style and the digest of its file. A renderer draws a face
            only in the font with that digest, and refuses the panel when it holds none.
            A face the balloons, captions or sound effects are set in and this does not
            name is refused when the document is read. Left out of the JSON when nothing
            is lettered.
        description: What the panel shows, in words, for a reader who cannot see it: the
            author's, or generated from what it holds. With the labels in `order`, it is
            what accessible output reads. Left out of the JSON when unset.
        figures: The figures a supplied picture draws, as its artwork contract declares
            them, whether cast or not. Left out of the JSON when there are none, so
            every panel without them reads and writes as it always did.
        direction: Which way the panel is read, which is why its lettering is where it is.
            Left out of the JSON for `ltr`, so every panel written before it reads
            and writes as it always did.
        camera: What framed the panel, or None when a supplied picture draws the
            cast: the artist framed it, and the camera did not run. Left out of the JSON
            when None.
        palette: What the panel is drawn in. Each value it tints keeps its grey,
            and gains its colour beside it. Left out of the JSON for `mono`, so every
            panel written before it reads and writes as it always did.
        open: For a panel that bleeds past the trim, the sides its frame runs out to
            the bleed line on: no border is drawn there. Left out of the JSON when empty.
        lettering: For a panel that bleeds, the box its balloons, captions and sound effects
            keep inside: its frame as it was before bleeding, inset by its margin, so the
            page's margin stays the live area. Left out of the JSON otherwise.
        language: The language the author's words are written in, a BCP 47 tag, which the
            SVG says as `lang`. New in format 2.1. Left out of the JSON when the document
            does not say.

    Golden-file tests target this tier rather than the SVG, because it changes only when
    the layout genuinely changes. Diffing SVG text is brittle -- a reordered attribute or
    a different path-rounding convention produces an enormous diff that means nothing.

    Example:
        >>> import scenet
        >>> from scenet import PanelCore
        >>> core = scenet.compile_panel("{cast: {a: {reference: alice}}}").core
        >>> isinstance(core, PanelCore), core.width, core.height
        (True, 1000.0, 1000.0)
        >>> core.actor("a").reference
        'alice'
        >>> core.to_json().splitlines()[0]
        '{'

    See Also:
        :meth:`PanelCore.to_json <scenet.core.PanelCore.to_json>` and
        :meth:`PanelCore.from_json <scenet.core.PanelCore.from_json>`, the format on disk.
        :func:`render <scenet.emit.svg.render>`, to draw it.
    """

    schema_url: Annotated[
        str,
        StringConstraints(pattern=_schema_address("panel")),
        AfterValidator(lambda _: PANEL_CORE_SCHEMA),
    ] = Field(default=PANEL_CORE_SCHEMA, alias="$schema")
    format: Literal["scenet.panel"] = "scenet.panel"
    width: float
    height: float
    actors: tuple[CoreActor, ...] = ()
    balloons: tuple[CoreBalloon, ...] = ()
    captions: tuple[CoreCaption, ...] = ()
    backdrop: CoreBackdrop | None = None
    exclusions: tuple[Box, ...] = ()
    outline: tuple[tuple[float, float], ...] | None = None
    fonts: dict[Face, CoreFont] = Field(default_factory=dict)
    sfx: tuple[CoreSfx, ...] = ()
    description: SvgText | None = None
    figures: tuple[CoreFigure, ...] = ()
    direction: Direction = Direction.LTR
    camera: CoreCamera | None = None
    palette: Palette = Palette.MONO
    open: tuple[Side, ...] = ()
    lettering: Box | None = None
    language: CoreLanguage | None = None

    @model_validator(mode="after")
    def check_fonts(self) -> "PanelCore":
        """Every face the lettering is set in must be named, or it could be drawn in another.

        Returns:
            The validated panel.

        Raises:
            ValueError: A face a balloon, caption or sound effect is set in is not in `fonts`.
        """
        missing = [
            face.value
            for face in lettered_faces(self.balloons, self.captions, self.sfx)
            if face not in self.fonts
        ]
        if missing:
            raise ValueError(
                f"fonts names no {' or '.join(missing)} face, which the lettering is set in: "
                "every face is named by the font it was measured in, so that it is drawn in "
                "no other"
            )
        return self

    @property
    def bounds(self) -> BBox:
        """The panel rectangle, origin at `(0, 0)`."""
        return BBox(0.0, 0.0, self.width, self.height)

    def face_exclusions(self) -> tuple[Disc, ...]:
        """Every face lettering kept clear of: the actors', then the figures'.

        Example:
            >>> import scenet
            >>> len(scenet.compile_panel("{cast: {a: {reference: alice}}}").core.face_exclusions())
            1
        """
        return (
            *(actor.face_exclusion for actor in self.actors),
            *(figure.face_exclusion for figure in self.figures),
        )

    def speaker(self, actor_id: str) -> Speaking:
        """Who speaks a balloon, wherever they are drawn: a puppet, or a figure a picture draws.

        Args:
            actor_id: The id a balloon names as its `speaker`.

        Returns:
            Their face, and where a tail to them aims -- the mouth, or the face's centre
            when there is none.

        Raises:
            UnknownActorError: Nobody in this panel plays that part. Also a `KeyError`.
        """
        for actor in self.actors:
            if actor.id == actor_id:
                face = actor.face_exclusion
                return Speaking(face, actor.anchors.get("mouth", (face.cx, face.cy)))
        for figure in self.figures:
            if figure.actor == actor_id:
                face = figure.face_exclusion
                return Speaking(face, figure.mouth or (face.cx, face.cy))
        raise UnknownActorError(f"nobody in panel plays '{echo(actor_id)}'")

    def as_mono(self) -> "PanelCore":
        """The same panel in monochrome: every colour its palette added, taken back out.

        Every value was decided on the grey and its colour only added beside it, so
        this is exactly the panel compiled with `palette: mono`. It is what lets a tinted
        panel be drawn in grey -- a black-and-white edition -- without the emitter choosing
        anything.

        Returns:
            A copy whose `palette` is `mono` and whose every `colour` and `fall_colour` is
            empty: the masses', the air's, a `warm` caption's, and a figure's parts'.

        Example:
            >>> import scenet
            >>> grey = "{setting: {place: street}, cast: {a: {reference: alice}}}"
            >>> tinted = scenet.compile_panel("{palette: tinted, " + grey[1:]).core
            >>> tinted.as_mono() == scenet.compile_panel(grey).core
            True
        """
        backdrop = self.backdrop
        if backdrop is not None:
            air = backdrop.atmosphere
            if air is not None:
                veil = air.veil
                air = air.model_copy(
                    update={
                        "colour": "",
                        "fall_colour": "",
                        "veil": None if veil is None else veil.model_copy(update={"colour": ""}),
                    }
                )
            masses = tuple(mass.model_copy(update={"colour": ""}) for mass in backdrop.masses)
            backdrop = backdrop.model_copy(update={"masses": masses, "atmosphere": air})
        captions = tuple(caption.model_copy(update={"colour": ""}) for caption in self.captions)
        return self.model_copy(
            update={
                "palette": Palette.MONO,
                "backdrop": backdrop,
                "captions": captions,
                "actors": tuple(_in_grey(actor) for actor in self.actors),
            }
        )

    def actor(self, actor_id: str) -> CoreActor:
        """Look up one actor by id.

        Args:
            actor_id: The id used in the panel source.

        Returns:
            That actor.

        Raises:
            UnknownActorError: No actor in this panel has that id. Also a `KeyError`.
        """
        for actor in self.actors:
            if actor.id == actor_id:
                return actor
        raise UnknownActorError(f"no actor '{echo(actor_id)}' in panel")

    def to_json(self) -> str:
        """Serialise deterministically.

        Keys are sorted and floats already rounded at construction, so the same input
        yields byte-identical output on any platform. A trailing newline keeps the
        file well-formed for line-oriented tools like git diff.
        """
        return _written(self)

    @classmethod
    def from_json(cls, text: str) -> Self:
        """Read a Core document back in.

        The inverse of :meth:`to_json <scenet.core.PanelCore.to_json>`, and the reason Panel
        Core is a real format rather than a private data structure: a layout can be
        exported, adjusted by hand or by another tool, and read back for emission.

        Args:
            text: A Core document.

        Returns:
            The parsed panel.

        Raises:
            CoreSyntaxError: The text is not JSON, or not a Panel Core. Also a
                `ValueError`.
        """
        return _read_back(cls, text, "Panel Core")


def _written(document: CoreDocument) -> str:
    """A document as JSON: keys sorted, two-space indented, with a trailing newline.

    Rounded already, and each field at its default left out, so the same document is the
    same bytes on any platform and a field added later with a default changes nothing for
    a document that does not use it.
    """
    payload = document.model_dump(mode="json", by_alias=True)
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _shown(value: object) -> str:
    """A value as a refusal quotes it: as JSON, and cut short when it is long."""
    shown = json.dumps(value)
    return shown if len(shown) <= 40 else f"{shown[:37]}..."


def _refuse_version(what: str, version: object) -> CoreSyntaxError:
    """The refusal of a document whose `format_version` this reader cannot read."""
    shown = _shown(version)
    return CoreSyntaxError(
        f"this {what} is of format {shown}, which this Scenet cannot read: it reads format "
        f"{CORE_FORMAT_MAJOR} (version {CORE_FORMAT_VERSION}) and upgrades format 1. "
        "Write it with a Scenet that reads it, or read it with one that does."
    )


def _upgrade_from_one(
    payload: dict[str, Any], model: "type[CoreDocument]", what: str
) -> dict[str, Any]:
    """A Core of format 1, as the format 2 it is.

    Format 1 named its version as the integer 1 and had no header; every actor carried its
    drawing at the top. The upgrade is a pure rearrangement, so what is read draws exactly
    as it did, and the same document upgraded twice is the same.

    Raises:
        CoreSyntaxError: An actor already has a `drawing`, which format 1 never had: this is
            a document of format 2 that lost its header, and read as format 1 its drawings
            would be wiped.
    """
    upgraded = {key: value for key, value in payload.items() if key != "format_version"}
    header = model.model_fields
    upgraded["$schema"] = header["schema_url"].default
    upgraded["format"] = header["format"].default
    upgraded["format_version"] = CORE_FORMAT_VERSION
    upgraded["units"] = CORE_UNITS
    actors = upgraded.get("actors")
    if isinstance(actors, list):
        upgraded["actors"] = [
            _drawn_as_a_mannequin(actor, index, what) for index, actor in enumerate(actors)
        ]
    for key in ("balloons", "captions"):
        lettered = upgraded.get(key)
        if isinstance(lettered, list):
            upgraded[key] = [_set_as_it_was(item, upgraded.get("fonts")) for item in lettered]
    if model is PanelCore:
        named = _shipped_where_unnamed(upgraded)
        if named:
            upgraded["fonts"] = named
    return upgraded


#: Every face's name, as a document writes it.
FACES = frozenset(face.value for face in Face)


def _shipped_where_unnamed(payload: dict[str, Any]) -> dict[str, Any] | None:
    """A format 1 panel's `fonts`, with each face it letters in and does not name: the shipped one.

    Format 1 named only an author's faces, and any other was the shipped family's, which is
    what its emitters drew it in. Format 2 names every face, so the upgrade names those for
    it, by the digest of the files this Scenet ships. A damaged document is left as it is,
    for validation to say where.
    """
    fonts = payload.get("fonts", {})
    if not isinstance(fonts, dict):
        return None
    used: set[Face] = set()
    for key, base in (("balloons", Face.REGULAR), ("captions", None)):
        for item in payload.get(key) or ():
            if not isinstance(item, dict):
                continue
            used.add(base or (Face.ITALIC if item.get("italic") else Face.REGULAR))
            for line in item.get("runs") or ():
                for run in line if isinstance(line, list) else ():
                    face = run.get("face") if isinstance(run, dict) else None
                    if isinstance(face, str) and face in FACES:
                        used.add(Face(face))
    if payload.get("sfx"):
        used.add(Face.DISPLAY)
    unnamed = [face for face in Face if face in used and face.value not in fonts]
    if not unnamed:
        return None
    # Imported here: which files the shipped faces are is the solver's, and only an old
    # document, which does not name them, is told.
    from scenet.solve.text import former_typeface  # noqa: PLC0415

    shipped = former_typeface()
    named = dict(fonts)
    for face in unnamed:
        metrics = shipped.face(face)
        named[face.value] = {
            "family": metrics.family,
            "style": metrics.style,
            "sha256": metrics.sha256,
        }
    return named


def _set_as_it_was(item: object, fonts: object) -> object:
    """A balloon or caption of format 1, with the setting its emitters used to work out.

    Format 1 left every letter's place to the emitter, which walked each line in the shipped
    faces, so the same walk written down is what the document drew. A document lettered in
    a font of its own cannot be set here, for the font is not in it: it is refused, and
    compiling the source again writes it in format 2. A damaged item is left as it is, for
    validation to say where.
    """
    if not isinstance(item, dict) or "setting" in item:
        return item
    if fonts:
        raise CoreSyntaxError(
            "this Panel Core is format 1 and was lettered in a font of its own, whose letters "
            "format 2 places where it was compiled; compile the source again to write it"
        )
    # Imported here: what a balloon says of its letters is the solver's, and only an old
    # document, which has none, is set after it is read.
    from scenet.solve.lines import set_lines  # noqa: PLC0415
    from scenet.solve.text import former_typeface  # noqa: PLC0415

    try:
        box = Box.model_validate(item["box"])
        lines = tuple(str(line) for line in item["lines"])
        runs = tuple(
            tuple(CoreRun.model_validate(run) for run in line) for line in item.get("runs", [])
        )
        italic = bool(item.get("italic", False))
        base = Face.ITALIC if italic else Face.REGULAR
        setting = set_lines(
            box,
            lines,
            runs,
            font_size=float(item["font_size"]),
            line_height=float(item["line_height"]),
            base=base,
            centred="tail" in item,
            family=former_typeface(),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return item
    return {**item, "setting": [json.loads(line.model_dump_json()) for line in setting]}


def _drawn_as_a_mannequin(actor: object, index: int, what: str) -> object:
    """An actor of format 1, with its drawing primitives moved under `drawing`."""
    if not isinstance(actor, dict):
        return actor
    if "drawing" in actor:
        raise CoreSyntaxError(
            f'invalid {what}:\n  at actors.{index}.drawing: format 1 has no "drawing", so this '
            "is a document of format 2 without its header; it needs "
            f'"format_version": "{CORE_FORMAT_VERSION}" and its "format"'
        )
    moved = ("capsules", "blobs", "face_marks", "emanata")
    drawing = {"kind": "mannequin", **{key: actor[key] for key in moved if key in actor}}
    return {**{key: value for key, value in actor.items() if key not in moved}, "drawing": drawing}


def _versioned(
    payload: dict[str, Any], model: "type[CoreDocument]", what: str
) -> tuple[dict[str, Any], str | None]:
    """The document as format 2 and the version a newer minor wrote it as, or the refusal.

    Returns:
        The payload ready to validate, and the version it names when that is a newer minor
        of the format this reads -- which is when keys it does not know are not typos.
    """
    if "format_version" not in payload:
        if "format" in payload or "$schema" in payload:
            raise CoreSyntaxError(
                f"this {what} names its format but not its version: it needs a "
                f'"format_version", `"{CORE_FORMAT_VERSION}"` for this one'
            )
        if not model.upgraded_from_one:
            raise CoreSyntaxError(
                f"this {what} has no header: a book is of format {CORE_FORMAT_MAJOR}, and names "
                f'its "format", {json.dumps(model.model_fields["format"].default)}, and its '
                f'"format_version", "{CORE_FORMAT_VERSION}". Format 1 had no books, so there '
                "is none to upgrade."
            )
        return _upgrade_from_one(payload, model, what), None
    version = payload["format_version"]
    if isinstance(version, int) and not isinstance(version, bool):
        if version == 1:
            return _upgrade_from_one(payload, model, what), None
        raise _refuse_version(what, version)
    found = _VERSION.fullmatch(version) if isinstance(version, str) else None
    if found is None:
        raise CoreSyntaxError(
            f'invalid {what}: "format_version" is {_shown(version)}, and a version is '
            f'"major.minor" in quotes, in ASCII digits with no leading zero, like '
            f'"{CORE_FORMAT_VERSION}"'
        )
    major, minor = int(found[1]), int(found[2])
    if major != CORE_FORMAT_MAJOR:
        raise _refuse_version(what, version)
    expected = model.model_fields["format"].default
    if "format" not in payload:
        raise CoreSyntaxError(
            f'invalid {what}: it names its "format_version" but not its "format", '
            f"which is {json.dumps(expected)}"
        )
    named = payload["format"]
    if named != expected:
        raise CoreSyntaxError(
            f"this document is a {_shown(named)}, not a {what} ({json.dumps(expected)})"
        )
    # Written by a newer minor, what it adds is not a typo. Either way the version and the
    # schema are written back as this version's, which the model sees to.
    return payload, (found.string if minor > CORE_FORMAT_MINOR else None)


#: How many of a document's problems its refusal lists, before it says how many more.
_PROBLEMS_NAMED = 20


def _echo_written(said: str) -> str:
    """What a newer minor adds, cut: a name, or a kind already quoted as JSON writes it."""
    return echo_quoted(said, str)


def _read_back[M: CoreDocument](model: type[M], text: str, what: str) -> M:
    """A Core document read back as `model`, or the reason it cannot be, located.

    The policy, which `docs/reference/panel_core.md` states: a document of format 1 is
    upgraded; an unknown major, a format that is not `model`'s and a version that is not
    `major.minor` are refused; a newer minor of this major is read, and what it adds that
    this does not know is left out and reported; and an extension the document requires and
    this does not implement is refused.
    """
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CoreSyntaxError(
            f"not JSON: {exc.msg} at line {exc.lineno}, column {exc.colno}"
        ) from exc
    except ValueError as exc:
        # A number longer than Python converts: thousands of digits, which no Core holds.
        raise CoreSyntaxError("not JSON a Core can hold: a number has thousands of digits") from exc
    except RecursionError as exc:
        raise CoreSyntaxError(
            "not JSON a Core can hold: it nests deeper than any document does"
        ) from exc
    _refuse_what_nests_too_deep(payload, model, what)
    if not isinstance(payload, dict):
        raise CoreSyntaxError(f"invalid {what}: a document is a JSON object, not {_a(payload)}")
    halved = _lone_surrogate(payload)
    if halved is not None:
        where, character = halved
        raise CoreSyntaxError(
            f"invalid {what}:\n  at {where}: contains U+{ord(character):04X}, half of a surrogate "
            "pair, which no file can hold; delete it"
        )
    payload, newer = _versioned(payload, model, what)
    mistyped = _mistyped(payload, _types_of(model), _types_of(model).get("$defs", {}), ())
    if mistyped is None and model is BookCore:
        mistyped = _headers_in_a_book(payload)
    if mistyped is not None:
        where, said = mistyped
        raise CoreSyntaxError(f"invalid {what}:\n  at {_at(where)}: {said}")
    unknown: list[str] = []
    try:
        context: dict[str, object] = {"reading": True}
        if newer:
            context["unknown"] = unknown
        core = model.model_validate(payload, context=context)
    except ValidationError as exc:
        raise CoreSyntaxError(summarise(exc, what=what, most=_PROBLEMS_NAMED)) from exc
    except RecursionError as exc:
        raise CoreSyntaxError(f"invalid {what}: it nests deeper than any document does") from exc
    _hold(core, what)
    if unknown and newer is not None:
        named = ", ".join(echo_few(sorted(set(unknown)), _echo_written))
        warnings.warn(
            f"this {what} was written by a newer Scenet ({newer}); this reads "
            f"{CORE_FORMAT_VERSION}. It names {named}, which this "
            "does not know and has left out.",
            stacklevel=3,
        )
    return core


def _hold(core: CoreDocument, what: str) -> None:
    """Refuse a document read back that does not hold as it was meant to be drawn.

    An extension it requires and this does not implement, in it or in any document it holds;
    or, for a book, an id held twice or a frame naming a panel it does not hold.
    """
    for path, document in _documents(core):
        for name in document.extensions_required:
            if name not in KNOWN_EXTENSIONS:
                inside = f" in {_at(path)}" if path else ""
                raise CoreSyntaxError(
                    f"this {what} requires the extension {echo_quoted(name, json.dumps)}{inside}, "
                    "which this Scenet does not implement, so it would not be drawn as it was "
                    "meant"
                )
    unheld = _unheld(core) if isinstance(core, BookCore) else None
    if unheld is not None:
        where, said = unheld
        raise CoreSyntaxError(f"invalid {what}:\n  at {_at(where)}: {said}")


#: How deep a Core's arrays and objects nest at most, `extras` included: a document nests
#: some ten deep, and what nests further is refused before it is read, as a whole. Checked by
#: the reader itself, and well under pydantic-core's own guard on every platform -- about 100
#: deep on Windows, 255 elsewhere -- so the same document reads, or is refused in the same
#: words, everywhere.
DEEPEST = 64


def _refuse_what_nests_too_deep(payload: object, model: "type[CoreDocument]", what: str) -> None:
    """Refuse a document, or a document in a book, that nests deeper than any document does."""
    for where, part in _counted(payload, model):
        if _depth(part) > DEEPEST:
            deep = f"it nests more than {DEEPEST} deep, which no document does"
            if where:
                raise CoreSyntaxError(f"invalid {what}:\n  at {_at(where)}: {deep}")
            raise CoreSyntaxError(f"not JSON a Core can hold: {deep}")


def _counted(
    payload: object, model: "type[CoreDocument]"
) -> Iterator[tuple[tuple[str | int, ...], object]]:
    """Each document whose depth is counted on its own, by where it is.

    A document nests as deep as its own file may, wherever it is: in a book, each panel and
    each page is counted from itself, and the book without them, so a Core that reads alone
    reads in a book too.
    """
    if model is not BookCore or not isinstance(payload, dict):
        yield (), payload
        return
    book = dict(payload)
    panels = payload.get("panels")
    if isinstance(panels, list):
        book["panels"] = []
        for index, entry in enumerate(panels):
            if isinstance(entry, dict) and "core" in entry:
                yield ("panels", index, "core"), entry["core"]
                entry = {**entry, "core": {}}  # noqa: PLW2901 -- counted apart, above
            book["panels"].append(entry)
    pages = payload.get("pages")
    if isinstance(pages, list):
        for index, page in enumerate(pages):
            yield ("pages", index), page
        book["pages"] = [{} for _ in pages]
    yield (), book


def _depth(value: object) -> int:
    """How deep a JSON value's arrays and objects nest, counted without recursion."""
    deepest = 0
    pending: list[tuple[object, int]] = [(value, 1)]
    while pending:
        node, depth = pending.pop()
        children = (
            node.values() if isinstance(node, dict) else node if isinstance(node, list) else None
        )
        if children is None:
            continue
        deepest = max(deepest, depth)
        if deepest > DEEPEST:
            return deepest
        pending.extend((child, depth + 1) for child in children)
    return deepest


def _at(path: tuple[str | int, ...]) -> str:
    """A place in a document, as a refusal names it: `actors.0.depth`."""
    return ".".join(echo_few(map(str, path)))


def _lone_surrogate(payload: object) -> tuple[str, str] | None:
    r"""Where a string -- a key or a value -- holds half of a surrogate pair, and that half.

    `json.loads` reads `"\ud800"` as one, and Python holds it, but UTF-8 cannot write it: a
    Core holding one would read and could not be saved. Looked for without recursion.
    """
    pending: list[tuple[object, tuple[str | int, ...]]] = [(payload, ())]
    while pending:
        node, path = pending.pop()
        if isinstance(node, str):
            found = _HALF.search(node)
            if found is not None:
                return _at(path), found.group()
        elif isinstance(node, list):
            pending.extend((item, (*path, index)) for index, item in enumerate(node))
        elif isinstance(node, dict):
            for key, item in node.items():
                found = _HALF.search(key)
                if found is not None:
                    return _at(path), found.group()
                pending.append((item, (*path, key)))
    return None


_HALF = re.compile("[\ud800-\udfff]")

#: What each JSON type is called, as a refusal names it.
_JSON_TYPES = {
    "string": "a string",
    "number": "a number",
    "integer": "an integer",
    "boolean": "a boolean",
    "array": "an array",
    "object": "an object",
    "null": "null",
}


@functools.cache
def _types_of(model: "type[CoreDocument]") -> dict[str, Any]:
    """The model's JSON Schema, which says the JSON type of every value: what the format is."""
    return model.model_json_schema()


def _is(value: object, kind: str) -> bool:
    """Whether a JSON value is of a JSON Schema type, as a schema validator decides it."""
    if kind in {"number", "integer"}:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return False
        return kind == "number" or isinstance(value, int) or value.is_integer()
    expected = {"string": str, "boolean": bool, "array": list, "object": dict}.get(kind)
    return value is None if kind == "null" else expected is None or isinstance(value, expected)


def _mistyped(
    value: object, node: dict[str, Any], definitions: dict[str, Any], path: tuple[str | int, ...]
) -> tuple[tuple[str | int, ...], str] | None:
    """Where a value is not of the JSON type the format gives it, and what it is instead.

    pydantic would read `"100"` as a number and `"yes"` as true, and the schema refuses both:
    a Core is JSON, and its types are JSON's. Only the types are checked here; the models
    check the rest.
    """
    node = _resolved(node, definitions)
    branches = node.get("anyOf") or node.get("oneOf")
    if branches:
        # The branch a value says it is -- a `disc` mark is no stroke -- or, if none, every one.
        possible = [b for b in branches if _could_be(value, b, definitions)]
        mistagged = None if possible else _mistagged(value, branches, definitions, path)
        if mistagged is not None:
            return mistagged
        branches = possible or branches
        found = [_mistyped(value, branch, definitions, path) for branch in branches]
        if any(each is None for each in found):
            return None
        return max((each for each in found if each is not None), key=lambda each: len(each[0]))
    kinds = node.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not any(_is(value, kind) for kind in kinds):
            expected = (
                json.dumps(node["const"])
                if "const" in node
                else " or ".join(_JSON_TYPES.get(kind, kind) for kind in kinds)
            )
            return path, f"{_shown(value)} is {_a(value)}, and the format has {expected} here"
    for key, item, member in _members(value, node):
        found = _mistyped(item, member, definitions, (*path, key))
        if found is not None:
            return found
    return None


def _resolved(node: dict[str, Any], definitions: dict[str, Any]) -> dict[str, Any]:
    """The schema a node is, or the one its `$ref` names."""
    while "$ref" in node:
        node = definitions[node["$ref"].rsplit("/", 1)[-1]]
    return node


def _mistagged(
    value: object,
    branches: list[dict[str, Any]],
    definitions: dict[str, Any],
    path: tuple[str | int, ...],
) -> tuple[tuple[str | int, ...], str] | None:
    """The tag that says which branch an object is, when it is no string, and every one it has.

    Each branch gives its tag the one word it is read by, so each branch alone would name only
    its own.
    """
    if not isinstance(value, dict):
        return None
    words: dict[str, list[str]] = {}
    for branch in branches:
        for key, member in _resolved(branch, definitions).get("properties", {}).items():
            if "const" in member and key in value and not isinstance(value[key], str):
                words.setdefault(key, []).append(json.dumps(member["const"]))
    for key, known in words.items():
        said = f"{_shown(value[key])} is {_a(value[key])}"
        return (*path, key), f"{said}, and the format has {' or '.join(known)} here"
    return None


def _could_be(value: object, node: dict[str, Any], definitions: dict[str, Any]) -> bool:
    """Whether an object is of the shape a branch describes: its tags, and keys it has room for."""
    node = _resolved(node, definitions)
    kinds = node.get("type")
    if kinds is not None and not any(
        _is(value, kind) for kind in ([kinds] if isinstance(kinds, str) else kinds)
    ):
        return False
    properties = node.get("properties")
    if not isinstance(value, dict) or properties is None:
        return True
    if node.get("additionalProperties") is False and not set(value) <= set(properties):
        return False
    return all(
        value[key] == member["const"]
        for key, member in properties.items()
        if key in value and "const" in member
    )


def _members(
    value: object, node: dict[str, Any]
) -> Iterable[tuple[str | int, object, dict[str, Any]]]:
    """Each member of an array or an object, with the schema the format gives it, if any."""
    if isinstance(value, list):
        prefix = node.get("prefixItems", [])
        for index, item in enumerate(value):
            member = prefix[index] if index < len(prefix) else node.get("items")
            if isinstance(member, dict):
                yield index, item, member
    elif isinstance(value, dict):
        properties = node.get("properties", {})
        others = [*node.get("patternProperties", {}).values(), node.get("additionalProperties")]
        fallback = next((other for other in others if isinstance(other, dict)), None)
        for key, item in value.items():
            member = properties.get(key, fallback)
            if member is not None:
                yield key, item, member


def _a(value: object) -> str:
    """What a JSON value is, as a refusal names it."""
    if isinstance(value, dict):
        return "an object"
    if isinstance(value, list):
        return "an array"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, bool):
        return "a boolean"
    return "null" if value is None else "a number"


CoreArt = CoreActor | CoreMass
CoreForeground = CoreArt | CoreAtmosphere | CoreSfx | CoreBalloon | CoreCaption


def art_in_paint_order(core: PanelCore) -> list[CoreArt]:
    """The actors and masses from far to near, as their Core depth records.

    At equal depth, masses retain their list order, and actors sort by id. Masses are not
    sorted by id because their ids are `m1`, `m2`, … `m10`, and as text `m10` would come
    before `m2`. Authored backdrops and foreground masses occupy depths apart from every actor.
    """
    masses = core.backdrop.masses if core.backdrop is not None else ()
    actors = sorted(core.actors, key=lambda actor: actor.id)
    return sorted([*masses, *actors], key=lambda item: item.depth)


def paint_layers(core: PanelCore) -> tuple[list[CoreArt], list[CoreForeground]]:
    """The Core art behind the veil and the ordered items in front of it.

    A supplied picture is behind both layers. Falling weather is in front of the
    figures and foreground masses, with the whole lettering layer above it.
    """
    art = art_in_paint_order(core)
    behind_veil = [item for item in art if item.depth < 0]
    foreground: list[CoreForeground] = [item for item in art if item.depth >= 0]
    air = core.backdrop.atmosphere if core.backdrop is not None else None
    if air is not None and (air.streaks or air.flecks):
        foreground.append(air)
    foreground.extend(core.sfx)
    lettering = sorted([*core.balloons, *core.captions], key=lambda item: item.order)
    foreground.extend(lettering)
    return behind_veil, foreground


class CoreFrame(CoreModel):
    """Where one panel sits on a page.

    Attributes:
        panel: The panel's name, as `panels:` gives it. Its own Panel Core is a separate
            document, compiled at exactly this width and height.
        x: Left edge, in page units.
        y: Top edge, in page units.
        width: Frame width, which is the panel's width.
        height: Frame height, which is the panel's height.
        inset_of: For an inset, the panel it is set into. Left out of the JSON otherwise.
        clearance: For an inset, the area it covers with its ring of white, in page
            units: painted white under it, and kept clear by its parent's lettering. Left
            out of the JSON otherwise.
        outline: For a panel in a slanted tier, its four corners in page units, clockwise
            from the top left; the frame is their bounding box. Left out of the JSON for a
            rectangle.
        bleed: The sides the frame runs out to the bleed line on, past the trim:
            its frame is then that larger box, partly off the page. Left out of the JSON
            when empty.
    """

    panel: CoreText
    x: float
    y: float
    width: float
    height: float
    inset_of: CoreText | None = None
    clearance: Box | None = None
    outline: tuple[tuple[float, float], ...] | None = None
    bleed: tuple[Side, ...] = ()


class PageCore(CoreDocument):
    r"""A fully resolved page: where every panel's frame is.

    The page tier of the same idea as :class:`PanelCore <scenet.core.PanelCore>`. It holds
    the frames and nothing drawn: each panel's contents are its own Panel Core, compiled
    at its frame's size, so a page adds no layout decision to a panel and a panel's Core
    reads the same whether or not it is on a page.

    Attributes:
        schema_url: `$schema` in the file: the versioned address of the schema it is
            written to.
        format: Always `scenet.page`.
        format_version: The version of the format, `major.minor`.
        units: Always `0.1mm`.
        extensions_required: The extensions a reader must implement to draw this document as
            it was meant, by reverse-DNS name: lower-case letters, digits and hyphens, in two
            or more parts joined by dots. A reader that does not refuses it. Left out when
            empty.
        extras: Anything a tool wants to keep on the document, never interpreted. Left out
            when empty.
        extensions: Data for a renderer, under its reverse-DNS name: lower-case letters,
            digits and hyphens, in two or more parts joined by dots. Left out when empty.
        width: Page width, in page units.
        height: Page height.
        lettering_height: The height every panel on the page took its type size from, in
            place of its own -- so that a short panel and a tall one letter alike.
        frames: One per panel, in reading order: tier by tier, left to right, or right to
            left for a page read that way.
        direction: Which way the page is read. Left out of the JSON for `ltr`, so every
            page written before it reads and writes as it always did.
        bleed: How far the printed sheet runs past the trim on every side, in page units.
            Left out of the JSON when 0, as `direction` is when `ltr`.

    Example:
        >>> import scenet
        >>> from scenet import PageCore
        >>> book = scenet.compile(
        ...     "cast: {a: {reference: alice}}\n"
        ...     "pages: [{tiers: [{panels: [one]}]}]\npanels: {one: {}}"
        ... )
        >>> isinstance(book.pages[0], PageCore)
        True
        >>> [(f.panel, f.width) for f in book.pages[0].frames]
        [('one', 1800.0)]

    See Also:
        :func:`render_page <scenet.emit.page.render_page>`, to draw it.
        :class:`PanelCore <scenet.core.PanelCore>`, what each frame holds.
    """

    schema_url: Annotated[
        str,
        StringConstraints(pattern=_schema_address("page")),
        AfterValidator(lambda _: PAGE_CORE_SCHEMA),
    ] = Field(default=PAGE_CORE_SCHEMA, alias="$schema")
    format: Literal["scenet.page"] = "scenet.page"
    width: float
    height: float
    lettering_height: float
    frames: tuple[CoreFrame, ...] = ()
    direction: Direction = Direction.LTR
    bleed: float = 0.0

    def to_json(self) -> str:
        """Serialise deterministically, exactly as a Panel Core is."""
        return _written(self)

    @classmethod
    def from_json(cls, text: str) -> Self:
        """Read a Page Core back in.

        Args:
            text: A Page Core document.

        Returns:
            The parsed page.

        Raises:
            CoreSyntaxError: The text is not JSON, or not a Page Core. Also a
                `ValueError`.
        """
        return _read_back(cls, text, "Page Core")


#: Where one id ends, inside a panel's id: at a `/`, or at the end.
_PART_ENDS = rf"(?=/|{END})"

#: The pattern a panel's id in a book matches: an id, or ids joined by `/` -- `chapter/panel`,
#: as the album model qualifies a panel. Each part is the language's identifier, so a part
#: is never empty, and no `/` starts or ends one. Written in the dialect Python and
#: ECMAScript share, as the identifier is.
PANEL_ID_PATTERN = (
    f"^(?:{IDENTIFIER_PATTERN.removeprefix('^').replace(END, _PART_ENDS)}"
    f"(?:/(?!{END})|(?={END})))+{END}"
)


def _panel_id(value: str) -> str:
    """Refuse a panel's id that is not ids joined by `/`, saying which part is not one."""
    for part in value.split("/"):
        problem = IDENTIFIERS.problem(part)
        if problem is not None:
            message = (
                f"{shown(value)} is not a panel's id: a panel's id is an id, or ids joined by "
                f"'/', and {problem}"
            )
            raise RuleViolationError(message, rule="invalid-identifier")
    return value


#: A panel's id in a book: an id, or ids joined by `/`.
PanelId = Annotated[
    str, AfterValidator(_panel_id), WithJsonSchema({"type": "string", "pattern": PANEL_ID_PATTERN})
]


class BookPanel(CoreModel):
    r"""One panel of a book: its id, and its Panel Core.

    Attributes:
        id: The panel's id: its name, as `panels:` gives it, or names joined by `/`.
        core: The panel, a whole Panel Core with its own header: the document its own
            `.core.json` is, value for value.
        extras: Anything a tool wants to keep on this entry, never interpreted. Left out
            when empty.
        extensions: Data for a renderer, under its reverse-DNS name: lower-case letters,
            digits and hyphens, in two or more parts joined by dots. Left out when empty.

    Example:
        >>> import scenet
        >>> from scenet import BookPanel
        >>> book = scenet.compile("cast: {a: {reference: alice}}\npanels: {one: {}}")
        >>> (entry,) = book.core.panels
        >>> isinstance(entry, BookPanel), entry.id, entry.core == book.panels["one"].core
        (True, 'one', True)

    See Also:
        :class:`BookCore <scenet.core.BookCore>`, the book it is in.
    """

    id: PanelId
    core: PanelCore


class BookCore(CoreDocument):
    r"""A whole document compiled: every panel and every page, in one Core document.

    The third kind of Core, beside :class:`PanelCore <scenet.core.PanelCore>` and
    :class:`PageCore <scenet.core.PageCore>`, and of the same format: it adds nothing to
    either. Each panel is its whole Panel Core and each page its Page Core, written as their
    own files are, so a book is the files a build writes, in one. No two of its panels have
    one id, built in Python or read back. Reading one back also holds it together: every frame
    names a panel the book holds, and every document in it is of the book's version.

    Attributes:
        schema_url: `$schema` in the file: the versioned address of the schema it is
            written to.
        format: Always `scenet.book`.
        format_version: The version of the format, `major.minor`; every document in the
            book is of it.
        units: Always `0.1mm`.
        extensions_required: The extensions a reader must implement to draw this document as
            it was meant, by reverse-DNS name: lower-case letters, digits and hyphens, in two
            or more parts joined by dots. A reader that does not refuses it. Left out when
            empty.
        extras: Anything a tool wants to keep on the document, never interpreted. Left out
            when empty.
        extensions: Data for a renderer, under its reverse-DNS name: lower-case letters,
            digits and hyphens, in two or more parts joined by dots. Left out when empty.
        panels: Every panel, in reading order, each under its id.
        pages: One Page Core per page, in order; empty, and still written, for a document
            with no pages.
        meta: Anything said of the book as a whole, as JSON. The keys a document's `meta:`
            takes -- `title`, `rights`, `identifier`, `creators` and `date` -- are written
            into the pages and the PDF when they hold what a document may write there;
            nothing else is interpreted, or refused. Left out when empty.
        language: The language the author's words are written in, a BCP 47 tag, which the
            pages and the PDF say. New in format 2.1. Left out when the document does not
            say.

    Example:
        >>> import scenet
        >>> from scenet import BookCore
        >>> book = scenet.compile(
        ...     "cast: {a: {reference: alice}}\n"
        ...     "panels: {one: {}, two: {}}\n"
        ...     "pages: [{tiers: [{panels: [one, two]}]}]"
        ... )
        >>> core = book.core
        >>> isinstance(core, BookCore), [panel.id for panel in core.panels], len(core.pages)
        (True, ['one', 'two'], 1)
        >>> BookCore.from_json(core.to_json()) == core
        True

    See Also:
        :attr:`Book.core <scenet.pipeline.Book.core>`, which builds one.
        :class:`BookPanel <scenet.core.BookPanel>`, one panel of it.
    """

    always: ClassVar[frozenset[str]] = CoreDocument.always | {"pages"}
    upgraded_from_one: ClassVar[bool] = False

    schema_url: Annotated[
        str,
        StringConstraints(pattern=_schema_address("book")),
        AfterValidator(lambda _: BOOK_CORE_SCHEMA),
    ] = Field(default=BOOK_CORE_SCHEMA, alias="$schema")
    format: Literal["scenet.book"] = "scenet.book"
    panels: tuple[BookPanel, ...]
    pages: tuple[PageCore, ...] = ()
    meta: dict[str, JsonValue] = Field(default_factory=dict)
    language: CoreLanguage | None = None

    @model_validator(mode="after")
    def _each_id_once(self, info: ValidationInfo) -> "BookCore":
        """Refuse two panels of one id, which `cores()` would hold as one.

        A book read back is refused where it is read, in the same words and after everything
        else it is checked for, so the reader says so and this does not.
        """
        twice = None if (info.context or {}).get("reading") else _held_twice(self.panels)
        if twice is not None:
            where, said = twice
            raise RuleViolationError(f"at {_at(where)}: {said}")
        return self

    def cores(self) -> dict[str, PanelCore]:
        """Each panel's Core, by its id, in reading order: what a frame names it by.

        Returns:
            Panel id to Panel Core.
        """
        return {panel.id: panel.core for panel in self.panels}

    def digests(self) -> tuple[str, ...]:
        """Every file the book names by digest, once, in the order its panels name them.

        Each panel's fonts, in the order :class:`Face <scenet.ir.Face>` lists them, then the
        picture it is drawn over. Shipped faces are among them: a renderer finds those
        itself, and is handed the rest.

        Returns:
            The SHA-256 digests, each once.
        """
        named: dict[str, None] = {}
        for panel in self.panels:
            fonts = panel.core.fonts
            named.update((fonts[face].sha256, None) for face in Face if face in fonts)
            backdrop = panel.core.backdrop
            if backdrop is not None and backdrop.image is not None:
                named[backdrop.image.sha256] = None
        return tuple(named)

    def to_json(self) -> str:
        """Serialise deterministically, exactly as a Panel Core is."""
        return _written(self)

    @classmethod
    def from_json(cls, text: str) -> Self:
        """Read a Book Core back in.

        Args:
            text: A Book Core document.

        Returns:
            The parsed book.

        Raises:
            CoreSyntaxError: The text is not JSON, not a Book Core, or a book that does not
                hold together. Also a `ValueError`.
        """
        return _read_back(cls, text, "Book Core")


def _documents(core: CoreDocument) -> Iterator[tuple[tuple[str | int, ...], CoreDocument]]:
    """A document, then each document in it, by where it is."""
    yield (), core
    if isinstance(core, BookCore):
        for index, panel in enumerate(core.panels):
            yield ("panels", index, "core"), panel.core
        for index, page in enumerate(core.pages):
            yield ("pages", index), page


def _headers_in_a_book(
    payload: dict[str, Any],
) -> tuple[tuple[str | int, ...], str] | None:
    """Where a document in a book does not say it is of its kind and of the book's version.

    Read before the models, which would take a missing header for this version's, and write
    any version of this major as this one.
    """
    nested: list[tuple[tuple[str | int, ...], object, str, str]] = [
        (("panels", index, "core"), entry.get("core"), "panel", "scenet.panel")
        for index, entry in enumerate(payload.get("panels") or ())
        if isinstance(entry, dict)
    ]
    nested += [
        (("pages", index), page, "page", "scenet.page")
        for index, page in enumerate(payload.get("pages") or ())
    ]
    version = payload["format_version"]
    for path, document, noun, kind in nested:
        if not isinstance(document, dict):
            continue
        for key, said in (
            ("format", f"a {noun} in a book is a {json.dumps(kind)}"),
            (
                "format_version",
                f"every document in a book is of the book's version, {json.dumps(version)}",
            ),
        ):
            expected = kind if key == "format" else version
            if document.get(key) != expected:
                found = f"it is {_shown(document[key])}" if key in document else "it is missing"
                return (*path, key), f"{found}, and {said}"
    return None


def _held_twice(panels: "Sequence[BookPanel]") -> tuple[tuple[str | int, ...], str] | None:
    """Where a book holds a panel's id a second time, and what is said of it."""
    held: dict[str, int] = {}
    for index, panel in enumerate(panels):
        if panel.id in held:
            return ("panels", index, "id"), (
                f"{echo_quoted(panel.id, json.dumps)} is the id of panels.{held[panel.id]} "
                "already, and each panel in a book has its own"
            )
        held[panel.id] = index
    return None


def _unheld(book: BookCore) -> tuple[tuple[str | int, ...], str] | None:
    """Where a book does not hold together: an id held twice, or a frame naming no panel."""
    twice = _held_twice(book.panels)
    if twice is not None:
        return twice
    held = {panel.id for panel in book.panels}
    for page_index, page in enumerate(book.pages):
        for frame_index, frame in enumerate(page.frames):
            for key in ("panel", "inset_of"):
                named = getattr(frame, key)
                if named is not None and named not in held:
                    return ("pages", page_index, "frames", frame_index, key), (
                        f"names the panel {echo_quoted(named, json.dumps)}, which this "
                        "book does not hold"
                    )
    return None


def point_pair(point: Point) -> tuple[float, float]:
    """Convert a point to the rounded `(x, y)` pair a Core document stores."""
    return point.as_tuple()


def vector_pair(vector: Vector) -> tuple[float, float]:
    """Convert a vector to the rounded `(dx, dy)` pair a Core document stores."""
    return vector.as_tuple()


def round_pairs(points: tuple[Point, ...]) -> tuple[tuple[float, float], ...]:
    """Convert a sequence of points -- a hull, typically -- to rounded pairs."""
    return tuple(point.as_tuple() for point in points)


__all__ = [
    "BOOK_CORE_SCHEMA",
    "CORE_FORMAT_MAJOR",
    "CORE_FORMAT_MINOR",
    "CORE_FORMAT_VERSION",
    "CORE_UNITS",
    "PANEL_ID_PATTERN",
    "PRECISION",
    "Blob",
    "BookCore",
    "BookPanel",
    "Box",
    "Capsule",
    "CoreActor",
    "CoreAtmosphere",
    "CoreBackdrop",
    "CoreBalloon",
    "CoreCamera",
    "CoreCaption",
    "CoreDocument",
    "CoreFigure",
    "CoreFont",
    "CoreFrame",
    "CoreGlyph",
    "CoreImage",
    "CoreLine",
    "CoreMannequin",
    "CoreMass",
    "CoreModel",
    "CoreParts",
    "CoreRun",
    "CoreSfx",
    "CoreStreak",
    "CoreVeil",
    "Disc",
    "FaceDisc",
    "FaceMark",
    "FaceStroke",
    "PageCore",
    "PanelCore",
    "PartCapsule",
    "PartDisc",
    "PartPolygon",
    "Speaking",
    "Tail",
    "Transform",
    "lettered_faces",
    "point_pair",
    "round_pairs",
    "vector_pair",
]
