"""The artwork contract: what a supplied picture draws, declared in its own pixels.

A puppet's contract (:mod:`scenet.assets.contract`) declares everything the solver needs
about a character, so it never has to look at the drawing. An artwork contract does the
same for a picture whose people are already drawn in it: where each face is, where each
mouth is, what each body covers, and which regions lettering should stay off. The solver
reads that, and never a pixel::

    # art/p01-street.art.yaml, beside art/p01-street.png
    size: [3000, 2000]
    figures:
      ana:
        face: {center: [1240, 610], radius: 150}
        mouth: [1270, 700]
        body: [[1050, 520], [1450, 520], [1500, 2000], [1000, 2000]]
      ben:
        face: {center: [2210, 580], radius: 140}
    keep_out:
      - [[400, 1200], [900, 1200], [900, 1700], [400, 1700]]

The vocabulary is Manga109's -- a face and a body per character, with an identity -- plus
the one thing a letterer needs that Manga109 does not record: the mouth, where a tail ends.

**It is found beside its picture, by name.** `art/p01-street.png` has its contract at
`art/p01-street.art.yaml`: the contract is a measurement of one picture and travels with
it, as a puppet's joint offsets live in its own file and never in a panel. It is read
through :func:`read_relative <scenet.paths.read_relative>`, from a folder or from the files
sent with a document, exactly as the picture is.

**Coordinates are the picture's own pixels**, `x` rightward and `y` downward from its top
left corner, and the contract states the size it was measured on. That size must be the
picture's: a contract measured on another export of it would put every face in the wrong
place, and nothing could tell.
"""

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import chain
from pathlib import PurePosixPath
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StrictFloat,
    StrictInt,
    ValidationInfo,
    field_validator,
    model_validator,
)
from shapely.geometry import Polygon

from scenet.assets.contract import ReadFrom, at_most, in_range, out_of_range
from scenet.errors import PanelSyntaxError, RuleViolationError
from scenet.frontends.positions import locate
from scenet.images import SuppliedImage
from scenet.ir import HOLDABLE_PATTERN, PanelIR, SayEvent, SfxEvent, SvgKey, Text
from scenet.limits import (
    ASSET_ENTRIES,
    LIMITS,
    OUTLINE_CORNERS,
    OUTLINE_CORNERS_PER_CONTRACT,
    PUPPET_SMALLEST,
)
from scenet.paths import FileFault, Folder, NamedFileError, NotBesideError, model_of, read_relative
from scenet.safe_yaml import echo_few, echo_quoted, is_json_file

__all__ = [
    "CONTRACT_RULE",
    "CONTRACT_SUFFIX",
    "FIGURE_RULE",
    "JSON_CONTRACT_SUFFIX",
    "ArtworkContract",
    "ArtworkFace",
    "ArtworkFigure",
    "ContractError",
    "LoadedContract",
    "contract_path",
    "load_contract",
    "pictureless",
    "undrawn",
]

#: The rule every fault in a contract is reported under.
CONTRACT_RULE = "artwork-contract"

#: The rule a figure its panel's picture does not draw is reported under.
FIGURE_RULE = "unknown-figure"

#: What a contract's name ends in, in place of its picture's extension.
CONTRACT_SUFFIX = ".art.yaml"

#: The same contract written in JSON, read when there is none in YAML beside the picture.
JSON_CONTRACT_SUFFIX = ".art.json"

#: One number of a point. The contract holds it to its own `size`, which says more than any one
#: range could; the schema cannot compare the two, and states the range of every picture.
_Coordinate = Annotated[
    StrictFloat, Field(json_schema_extra={"minimum": 0, "maximum": LIMITS.image_pixels})
]

#: A point in the picture's pixels: `x` rightward, `y` downward, from its top left.
Pixel = tuple[_Coordinate, _Coordinate]

#: One side of the picture. No picture Scenet reads has a longer one, since that alone would be
#: more pixels than it reads.
_Side = Annotated[StrictInt, Field(ge=1, le=LIMITS.image_pixels), in_range(1, LIMITS.image_pixels)]

#: A region of the picture: a simple polygon, three corners or more.
Outline = Annotated[
    tuple[Pixel, ...],
    Field(min_length=3, max_length=OUTLINE_CORNERS),
    at_most(OUTLINE_CORNERS, "an outline has at most {limit} corners in Scenet"),
]

#: A figure's name, as the cast's `figure:` gives it.
FigureName = Annotated[SvgKey, Field(min_length=1)]


class _Strict(BaseModel):
    """Frozen, refusing unknown keys and numbers that are not finite.

    The same discipline as the puppet contract and the IR: a misspelled `mouht` is a fault
    to report, not a key to ignore while the tail aims somewhere else.
    """

    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, use_attribute_docstrings=True
    )


class ArtworkFace(_Strict):
    """A face, as a disc no lettering may cover."""

    center: Pixel
    """The face's centre, `[x, y]` in the picture's pixels, from its top left."""
    radius: Annotated[
        StrictFloat,
        Field(ge=PUPPET_SMALLEST, le=LIMITS.image_pixels),
        in_range(PUPPET_SMALLEST, LIMITS.image_pixels),
    ]
    """How far the face reaches, in pixels. Generous is safer than tight: no lettering overlaps
    this disc, and a tail stops on its edge.
    """


class ArtworkFigure(_Strict):
    """One figure the picture draws."""

    face: ArtworkFace
    """The figure's face: a disc no balloon, caption or sound effect may cover."""
    mouth: Pixel | None = None
    """Where the tail of a line the figure speaks ends, or the place a sound it makes comes
    from, in pixels. Left out, a tail aims at the face's centre.
    """
    body: Outline | None = None
    """The figure's silhouette, a polygon in pixels, which a balloon pays to cover: half as much
    over its own speaker.
    """


def _corners(outlines: Iterable[object]) -> int:
    """How many corners these outlines have between them, read or not."""
    return sum(len(outline) for outline in outlines if isinstance(outline, (list, tuple)))


def _bodies(figures: object) -> Iterator[object]:
    """Each figure's body, of a contract read or not. What is no figure has none."""
    if isinstance(figures, Mapping):
        for figure in figures.values():
            yield (
                figure.get("body") if isinstance(figure, Mapping) else getattr(figure, "body", None)
            )


#: What is said of a contract whose outlines have too many corners between them.
_TOO_MANY_CORNERS = (
    f"the outlines of an artwork contract have at most {OUTLINE_CORNERS_PER_CONTRACT} corners in "
    "all in Scenet"
)


class ArtworkContract(_Strict):
    """Everything the solver may know about a supplied picture's content."""

    size: tuple[_Side, _Side]
    """The picture's size in pixels, `[width, height]`, as it was measured. It must be the
    picture's own.
    """
    figures: Annotated[
        dict[FigureName, ArtworkFigure],
        Field(max_length=ASSET_ENTRIES),
        at_most(ASSET_ENTRIES, "an artwork contract has at most {limit} figures in Scenet"),
    ] = Field(
        default_factory=dict,
        json_schema_extra={"propertyNames": {"minLength": 1, "pattern": HOLDABLE_PATTERN}},
    )
    """Each figure the picture draws, by the name a cast member's `figure` gives it. Every face
    here is kept clear of lettering, cast or not.
    """
    keep_out: Annotated[
        tuple[Outline, ...],
        Field(max_length=ASSET_ENTRIES),
        at_most(ASSET_ENTRIES, "an artwork contract has at most {limit} regions in Scenet"),
    ] = ()
    """Regions lettering should stay off, each a polygon in pixels: a sign, a hand, what the
    panel is about. A cost, not a rule.
    """

    _read_from: ReadFrom = PrivateAttr(default=ReadFrom())

    @field_validator("figures", mode="before")
    @classmethod
    def check_corners_of_the_bodies(cls, figures: object) -> object:
        """Count the corners of every body together, before reading any.

        Returns:
            The figures, untouched.

        Raises:
            PydanticCustomError: There are more than `OUTLINE_CORNERS_PER_CONTRACT`.
        """
        if _corners(_bodies(figures)) > OUTLINE_CORNERS_PER_CONTRACT:
            raise out_of_range(_TOO_MANY_CORNERS)
        return figures

    @field_validator("keep_out", mode="before")
    @classmethod
    def check_corners_in_all(cls, regions: object, info: ValidationInfo) -> object:
        """Count the corners of the regions with those of the bodies, before reading any.

        Returns:
            The regions, untouched.

        Raises:
            PydanticCustomError: There are more than `OUTLINE_CORNERS_PER_CONTRACT`.
        """
        outlines = regions if isinstance(regions, (list, tuple)) else ()
        bodies = _bodies(info.data.get("figures"))
        if _corners(chain(outlines, bodies)) > OUTLINE_CORNERS_PER_CONTRACT:
            raise out_of_range(_TOO_MANY_CORNERS)
        return regions

    def drawn(self) -> str:
        """Which figures the picture draws, as a message says it.

        Their names, or, of a contract read from disk, where they are: it may be any file the
        document reached, and no message quotes what one holds. One that declares no figure has
        none to look at.
        """
        if self._read_from.disk is not None and self.figures:
            return (
                f"the figures it draws are under `figures` in {echo_quoted(self._read_from.disk)}"
            )
        return f"its contract declares {', '.join(echo_few(self.figures)) or 'nobody'}"

    @model_validator(mode="after")
    def check_inside_the_picture(self) -> Self:
        """Every point lies on the picture, and every region is a simple polygon.

        A point off the picture is a slip -- a coordinate measured on another export, or
        `x` and `y` swapped -- and a polygon that crosses itself has no inside to cost.
        """
        for name, figure in self.figures.items():
            self._on_picture(figure.face.center, ("figures", name, "face", "center"))
            if figure.mouth is not None:
                self._on_picture(figure.mouth, ("figures", name, "mouth"))
            if figure.body is not None:
                self._region(figure.body, ("figures", name, "body"))
        for index, region in enumerate(self.keep_out):
            self._region(region, ("keep_out", index))
        return self

    def _on_picture(self, point: Pixel, loc: tuple[str | int, ...]) -> None:
        width, height = self.size
        x, y = point
        if not (0 <= x <= width and 0 <= y <= height):
            raise RuleViolationError(
                f"[{x:g}, {y:g}] is off the picture, which is {width} by {height} pixels",
                rule=CONTRACT_RULE,
                loc=loc,
            )

    def _region(self, region: Sequence[Pixel], loc: tuple[str | int, ...]) -> None:
        for index, point in enumerate(region):
            self._on_picture(point, (*loc, index))
        shape = Polygon(region)
        if not shape.is_valid or shape.area == 0:
            raise RuleViolationError(
                "a region must be a simple polygon with an inside: its edges may not cross "
                "or fold back, and its corners may not all lie on one line",
                rule=CONTRACT_RULE,
                loc=loc,
            )


class ContractError(NamedFileError):
    """A contract that cannot be read, located in it as well as where its picture is named.

    Its `file` is the contract's path, as derived from the picture's -- relative to the
    document -- and its `loc` is where the document names the picture.
    """

    KIND = "artwork contract"
    RULE = CONTRACT_RULE

    @property
    def contract(self) -> str:
        """The contract's path, relative to the document: its `file`."""
        return self.file


@dataclass(frozen=True, slots=True)
class LoadedContract:
    """A contract, read and held to its picture.

    Attributes:
        path: Where it was found, relative to the document.
        contract: What it declares.
        sha256: The digest of its bytes.
    """

    path: Text
    contract: ArtworkContract
    sha256: str


#: How many contracts are remembered once checked, the longest unused forgotten first. The one
#: with the most corners takes some 12 MiB.
REMEMBERED_CONTRACTS = 8

#: The most characters one is remembered with: its figures' names, or a fault's message and the
#: keys that lead to it. A key is as long as its file, 8 MiB, and may take four times that kept.
REMEMBERED_CHARACTERS = 100_000

#: What checking a contract found, by how it is written, whether a message may quote it, and the
#: digest of its bytes. Nothing in it is of the document that names the picture. Of a fault,
#: pydantic's own account is not kept: the first to meet it is raised from that, which holds all
#: that was read, several times the size of a good contract.
_remembered: OrderedDict[tuple[bool, bool, str], ArtworkContract | FileFault] = OrderedDict()
_remembered_lock = threading.Lock()


def contract_path(image: str) -> str:
    """Where a picture's contract is: beside it, its extension replaced.

    Args:
        image: The picture's path, as the document writes it.

    Returns:
        The contract's path, relative to the document as the picture's is.

    Example:
        >>> from scenet.assets.artwork import contract_path
        >>> contract_path("art/p01-street.png")
        'art/p01-street.art.yaml'
        >>> contract_path("cover.final.jpg")
        'cover.final.art.yaml'
    """
    path = PurePosixPath(image)
    return str(path.with_name(path.stem + CONTRACT_SUFFIX))


def load_contract(
    image: SuppliedImage, base: Folder | None, *, loc: tuple[str | int, ...] = ()
) -> LoadedContract:
    """Read the contract beside a picture, and hold it to the picture's size.

    Args:
        image: The picture, already read.
        base: The document's folder, or the files sent with it.
        loc: Where in the document the picture is named.

    Returns:
        The contract.

    Raises:
        PanelSyntaxError: Rule `artwork-contract`, for a contract that is not there or
            cannot be read -- located where the picture is named.
        ContractError: The same rule, for a contract that is there and wrong, located in
            it too: not text, not YAML, a key written twice or unknown, a value out of
            place, or a size that is not the picture's.
    """
    path, (contract, data) = _either_contract(contract_path(image.href), base, loc)
    if contract.size != (image.width, image.height):
        width, height = contract.size
        # Read from disk, the contract may be any file the document reached: what it says
        # is not said back. Sent with the document, it is its sender's.
        said = (
            f"a picture {width} by {height} pixels, and {echo_quoted(image.href)} is {image.width} "
            f"by {image.height}"
            if isinstance(base, Mapping)
            else "a picture of another size"
        )
        raise ContractError(
            f"it was measured on {said}: measure it again on this one, or scale every "
            "coordinate in it",
            file=path,
            folder=base,
            inner=("size",),
            region=locate(data.decode(), ("size",)),
            loc=loc,
        )
    if not isinstance(base, Mapping):
        contract._read_from = ReadFrom(path)  # pyright: ignore[reportPrivateUsage]  # set by the reader, in the model's own module
    return LoadedContract(path=path, contract=contract, sha256=hashlib.sha256(data).hexdigest())


def _either_contract(
    path: str, base: Folder | None, loc: tuple[str | int, ...]
) -> tuple[str, tuple[ArtworkContract, bytes]]:
    """The contract beside a picture in YAML, or else in JSON, and the path it was read at.

    Not there in either, the fault is the YAML one's, the name the reference gives.
    """
    try:
        return path, _read_contract(path, base, loc)
    except NotBesideError as missing:
        in_json = path.removesuffix(CONTRACT_SUFFIX) + JSON_CONTRACT_SUFFIX
        try:
            return in_json, _read_contract(in_json, base, loc)
        except NotBesideError:
            raise missing from None


def _read_contract(
    path: str, base: Folder | None, loc: tuple[str | int, ...]
) -> tuple[ArtworkContract, bytes]:
    """The contract at a path, and its bytes: read each time, and checked once.

    Every panel lettered over a picture reads the picture's contract, and the heaviest takes
    over a second to check, so what the check found is remembered by the file's bytes.
    """
    data = read_relative(path, base, what="artwork contract", rule=CONTRACT_RULE, loc=loc)
    quoted = isinstance(base, Mapping)
    key = (is_json_file(path), quoted, hashlib.sha256(data).hexdigest())
    with _remembered_lock:
        found = _remembered.get(key)
        if found is not None:
            _remembered.move_to_end(key)
    if found is None:
        try:
            found = _checked(data, path, base, loc)
        except ContractError as exc:
            _remember(key, exc.fault)
            raise
        _remember(key, found)
    elif isinstance(found, FileFault):
        raise found.error(ContractError, file=path, folder=base, loc=loc)
    # Its figures are a plain mapping, so each reader has its own.
    return found.model_copy(update={"figures": dict(found.figures)}), data


def _remember(key: tuple[bool, bool, str], found: ArtworkContract | FileFault) -> None:
    """Keep what a check found, unless the file wrote so much in it that keeping it is dear."""
    written = (
        (found.message, *map(str, found.inner)) if isinstance(found, FileFault) else found.figures
    )
    if sum(map(len, written)) > REMEMBERED_CHARACTERS:
        return
    with _remembered_lock:
        _remembered[key] = found
        while len(_remembered) > REMEMBERED_CONTRACTS:
            _remembered.popitem(last=False)


def _checked(
    data: bytes, path: str, base: Folder | None, loc: tuple[str | int, ...]
) -> ArtworkContract:
    contract, _ = model_of(
        data,
        path,
        ArtworkContract,
        folder=base,
        error=ContractError,
        holds="size, figures and keep_out",
        unknown_key=(
            "not a key an artwork contract has: size, figures and keep_out at the top, "
            "and face, mouth and body for a figure"
        ),
        loc=loc,
    )
    return contract


def pictureless(panel: PanelIR) -> PanelSyntaxError:
    """A cast of figures with no picture to be drawn by, reported once, at the first.

    Args:
        panel: A validated panel that casts a figure and names no picture.

    Returns:
        The fault.
    """
    actor = next(iter(panel.figures()))
    return PanelSyntaxError(
        f"cast member {echo_quoted(actor)} is a figure a picture draws, and this panel names no "
        "picture to draw it: name one with `setting.image`, beside its artwork contract",
        rule=FIGURE_RULE,
        loc=("cast", actor, "figure"),
    )


def undrawn(panel: PanelIR, contract: ArtworkContract, image: str) -> list[PanelSyntaxError]:
    """Every line spoken, or sound made, by a cast figure this panel's picture does not draw.

    A figure is in a panel when the panel's picture draws it, so a script's front matter
    or a scene's defaults can cast every figure of a chapter and each panel holds those
    its picture draws. One that is not drawn is not there, which is a fault only when the
    panel has it say something -- and that is where a misspelt name is caught.

    Args:
        panel: The validated panel.
        contract: Its picture's contract.
        image: The picture's path, as the document writes it.

    Returns:
        One fault per such line, in script order, at the key naming the figure.
    """
    figures = panel.figures()
    found: list[PanelSyntaxError] = []
    for index, event in enumerate(panel.script):
        if isinstance(event, SayEvent) and event.off_panel is False:
            actor, key, does = event.by, "by", "speaks"
        elif isinstance(event, SfxEvent) and event.source is not None:
            actor, key, does = event.source, "from", "makes a sound"
        else:
            continue
        figure = figures.get(actor)
        if figure is None or figure in contract.figures:
            continue
        found.append(
            PanelSyntaxError(
                f"{echo_quoted(actor)} {does} in script entry {index}, as figure "
                f"{echo_quoted(figure)}, which {echo_quoted(image)} does not draw: "
                f"{contract.drawn()}. Check the name, or say the line from off panel, leaving the "
                "member out of this panel's cast",
                rule=FIGURE_RULE,
                loc=("script", index, event.verb, key),
            )
        )
    return found
