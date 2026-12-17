"""Hypothesis strategies that write Scenet documents.

Pydantic v2 dropped its Hypothesis plugin, and `st.builds(PanelIR)` would be no use
anyway: the model validators -- every id resolves, no ordering cycle, the margin leaves
room -- reject nearly everything it drew. So these are hand-written builders that produce
the document an author would write, as a dict, valid by construction. Black's fuzzer
works the same way: it generates valid input rather than deriving it from a model.

**The vocabulary comes from the code, never a copy of it**: the enums, the poses and
expressions of the shipped puppets, the named places, and the characters the shipped
fonts can draw. A new shot type or a new expression is drawn the day it lands.

Each strategy returns a :class:`Drawn`, which keeps the authored document beside its
YAML text, so a test can derive what it expects -- the margin, say -- from what was
written rather than from what the compiler made of it.

**The YAML is written as an author writes it, not as PyYAML would.** `yaml.safe_dump`
quotes `No`, `1984` and `on`, because YAML 1.1 reads them as a boolean and a number.
Scenet YAML letters them as written (#352), so :func:`dump` leaves every string unquoted
that Scenet YAML can read back as the same text -- and the strategies draw such lines,
and such actor ids, on purpose.
"""

import copy
import hashlib
import json
import math
import string
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from typing import IO, Any

import yaml
from fontTools.ttLib import TTFont
from hypothesis import strategies as st
from yaml.emitter import Emitter
from yaml.nodes import ScalarNode
from yaml.representer import SafeRepresenter
from yaml.serializer import Serializer

from scenet import (
    AnchorX,
    BalloonKind,
    CameraAngle,
    CaptionKind,
    CaptionTone,
    Facing,
    Fit,
    Mark,
    PlacementZone,
    SfxSize,
    ShotType,
    TimeOfDay,
    Weather,
)
from scenet.assets.contract import PuppetLibrary, default_library
from scenet.ir import RESERVED_WORDS
from scenet.places import Place
from scenet.safe_yaml import NULL_TAG, ProfileResolver, WrittenFloat, WrittenInt
from scenet.solve.text import DEFAULT_FONT_PATH, ITALIC_FONT_PATH
from tests.images import contract, jpeg, png

__all__ = ["AS_WRITTEN", "LIBRARY", "Drawn", "Mutant", "dump", "mutants", "panels", "words"]

#: The shipped puppets, loaded once. `default_library()` reads the files on every call.
LIBRARY: PuppetLibrary = default_library()

#: Lines YAML 1.1 read as something other than text -- a boolean, a number, a time of day
#: in base 60, a date -- which Scenet YAML letters exactly as written. Drawn whole, since
#: a line with any other word in it was always text.
AS_WRITTEN = (
    "No",
    "no",
    "Yes",
    "on",
    "OFF",
    "y",
    "true",
    "false",
    "1984",
    "007",
    "-3",
    "1.50",
    "1e3",
    "0x400",
    "12:30",
    "2024-05-01",
)

#: Actor ids YAML 1.1 read as a boolean, which are names like any other in Scenet YAML:
#: keys are text as written, and so is a speaker's `by`. Not `true` or `false`, which a key
#: may be but a `by:` names only in quotes (#355), and :func:`dump` writes them plain.
_YES_AND_NO_IDS = ("on", "no", "yes", "off", "y", "n")


class _AsAuthored(Emitter, Serializer, SafeRepresenter, ProfileResolver):
    """PyYAML's safe dumper, deciding what to quote by Scenet YAML's resolver."""

    def __init__(self, stream: IO[str], **options: Any) -> None:
        Emitter.__init__(self, stream, allow_unicode=options.get("allow_unicode"))
        Serializer.__init__(self)
        SafeRepresenter.__init__(self, default_flow_style=False, sort_keys=False)
        ProfileResolver.__init__(self)


def _text(dumper: SafeRepresenter, data: str) -> ScalarNode:
    """A string, unquoted wherever Scenet YAML reads it back as the same text.

    Given the tag the profile's resolver reads it as, `1984` and `true` are written plain --
    and read back where text is expected as the text they are. `null` never is, so it is
    quoted.
    """
    tag = ProfileResolver().resolve(ScalarNode, data, (True, False))
    return dumper.represent_scalar("tag:yaml.org,2002:str" if tag == NULL_TAG else tag, data)


def _number(dumper: SafeRepresenter, data: float) -> ScalarNode:
    """A float; one that is not finite as the text YAML 1.1 wrote it as, `.nan` or `.inf`."""
    if math.isfinite(data):
        return dumper.represent_float(data)
    return dumper.represent_scalar(
        "tag:yaml.org,2002:str", SafeRepresenter.represent_float(dumper, data).value
    )


def _as_written(dumper: SafeRepresenter, data: WrittenInt | WrittenFloat) -> ScalarNode:
    """A number read from a document, written back as it was written: `1.50`, not `1.5`."""
    tag = "tag:yaml.org,2002:int" if isinstance(data, int) else "tag:yaml.org,2002:float"
    return dumper.represent_scalar(tag, data.source)


_AsAuthored.add_representer(str, _text)
_AsAuthored.add_representer(float, _number)
_AsAuthored.add_representer(WrittenInt, _as_written)
_AsAuthored.add_representer(WrittenFloat, _as_written)


def dump(document: object) -> str:
    """A document as YAML, as an author writes it: see the module's docstring."""
    return yaml.dump(document, Dumper=_AsAuthored, allow_unicode=True)


#: How many lines of script a panel may hold at each of the tightest shots.
_LINES_AT: dict[ShotType, int] = {
    ShotType.CLOSE_UP: 1,
    ShotType.BIG_CLOSE_UP: 0,
    ShotType.EXTREME_CLOSE_UP: 0,
}


@dataclass(frozen=True, slots=True)
class Drawn:
    """One generated document, as written.

    Attributes:
        document: The mapping an author would have written.
        files: The files it names, by the path it writes: a picture behind the cast.
        text: The same document as YAML, which is what goes to the compiler, so the
            frontend is exercised along with everything after it.
    """

    document: dict[str, Any]
    files: dict[str, bytes] = field(default_factory=dict[str, bytes])

    @property
    def base(self) -> dict[str, bytes] | None:
        """What to compile it against: the files it names, or no folder at all."""
        return self.files or None

    @property
    def files_by_digest(self) -> dict[str, bytes]:
        """The same files, by the digest a renderer is handed them by."""
        return {hashlib.sha256(data).hexdigest(): data for data in self.files.values()}

    @property
    def text(self) -> str:
        return dump(self.document)

    @property
    def margin(self) -> float:
        return float(self.document["panel"].get("margin", 0.0))

    @property
    def size(self) -> tuple[float, float]:
        width, height = self.document["panel"]["size"]
        return float(width), float(height)


@cache
def _letterable() -> str:
    """Characters both shipped faces can draw, so every caption kind can letter them.

    Printable ASCII and Latin-1 letters only: enough to exercise kerning, accents and
    punctuation without drawing from the whole cmap, whose rarer corners are not what
    these properties are about.
    """
    roman = TTFont(DEFAULT_FONT_PATH).getBestCmap() or {}
    italic = TTFont(ITALIC_FONT_PATH).getBestCmap() or {}
    wanted = string.ascii_letters + string.digits + ".,!?'-:;" + "éèàçüöñÉ"
    return "".join(sorted(char for char in wanted if ord(char) in roman and ord(char) in italic))


def words(min_words: int = 1, max_words: int = 12) -> st.SearchStrategy[str]:
    """A line of 1 to 12 words, written as an author would: single spaces, no newlines.

    Sometimes one of :data:`AS_WRITTEN`, which YAML 1.1 would not have read as text.
    """
    word = st.text(alphabet=_letterable(), min_size=1, max_size=10)
    line = st.lists(word, min_size=min_words, max_size=max_words).map(" ".join)
    return st.one_of(st.sampled_from(AS_WRITTEN), line) if min_words <= 1 else line


def _actor_ids() -> st.SearchStrategy[str]:
    """Identifiers: a word, never one the grammar reserves, as `behind` and `cap` are (#355)."""
    words = st.from_regex(r"[a-z][a-z0-9_]{0,7}", fullmatch=True)
    return st.one_of(
        st.sampled_from(_YES_AND_NO_IDS), words.filter(lambda name: name not in RESERVED_WORDS)
    )


@st.composite
def _cast_member(draw: st.DrawFn) -> dict[str, Any]:
    reference = draw(st.sampled_from(LIBRARY.names()))
    puppet = LIBRARY.get(reference)
    member: dict[str, Any] = {"reference": reference}
    if draw(st.booleans()):
        member["pose"] = draw(st.sampled_from(sorted(puppet.poses)))
    if draw(st.booleans()):
        member["expression"] = draw(st.sampled_from(sorted(puppet.expressions)))
    if draw(st.booleans()):
        marks = draw(st.lists(st.sampled_from(list(Mark)), max_size=2, unique=True))
        member["marks"] = [mark.value for mark in marks]
    if draw(st.booleans()):
        member["at"] = draw(st.sampled_from(list(AnchorX))).value
    if draw(st.booleans()):
        member["facing"] = draw(st.sampled_from(list(Facing))).value
    return member


@st.composite
def _sfx(draw: st.DrawFn, cast: list[str]) -> dict[str, Any]:
    """A sound effect: a word or three, sometimes from a cast member, turned or bent."""
    sfx: dict[str, Any] = {"text": draw(words(max_words=3))}
    if cast and draw(st.booleans()):
        sfx["from"] = draw(st.sampled_from(cast))
    if draw(st.booleans()):
        sfx["size"] = draw(st.sampled_from(list(SfxSize))).value
    if draw(st.booleans()):
        sfx["rotate"] = draw(st.integers(-45, 45))
    if draw(st.booleans()):
        sfx["arc"] = draw(st.integers(-120, 120))
    if draw(st.booleans()):
        sfx["hollow"] = True
    if draw(st.booleans()):
        sfx["prefer"] = draw(st.sampled_from(list(PlacementZone))).value
    return {"sfx": sfx}


@st.composite
def _event(draw: st.DrawFn, cast: list[str]) -> dict[str, Any]:
    # One entry in five a sound effect: often enough to meet every combination of its
    # fields, rarely enough that most panels are still about their dialogue.
    if draw(st.integers(0, 4)) == 0:
        return draw(_sfx(cast))
    if draw(st.integers(0, 5)) == 0:
        # Somebody nobody draws, speaking from off panel: a tail to the frame.
        return {
            "say": {
                "by": draw(_actor_ids().filter(lambda name: name not in cast)),
                "text": draw(words(max_words=8)),
                "off_panel": draw(st.sampled_from([True, "left", "right", "top", "bottom"])),
            }
        }
    if cast and draw(st.booleans()):
        say: dict[str, Any] = {"by": draw(st.sampled_from(cast)), "text": draw(words(max_words=8))}
        if draw(st.booleans()):
            say["kind"] = draw(st.sampled_from(list(BalloonKind))).value
        if draw(st.booleans()):
            say["prefer"] = draw(st.sampled_from(list(PlacementZone))).value
        return {"say": say}
    kind = draw(st.sampled_from(list(CaptionKind)))
    caption: dict[str, Any] = {"text": draw(words(max_words=8)), "kind": kind.value}
    if draw(st.booleans()):
        caption["tone"] = draw(st.sampled_from(list(CaptionTone))).value
    if draw(st.booleans()):
        caption["prefer"] = draw(st.sampled_from(list(PlacementZone))).value
    # `by` names an off-panel speaker, which only a `spoken` caption has.
    if kind.is_quoted and draw(st.booleans()):
        caption["by"] = draw(_actor_ids())
    return {"caption": caption}


@st.composite
def panels(draw: st.DrawFn, *, images: bool = True, direction: str | None = None) -> Drawn:
    """A single-panel document the compiler should accept.

    With `images`, sometimes set in front of a supplied picture of a drawn size, which the
    document names and `Drawn.files` holds. Without, it names no file, so a document can
    be checked with no folder and make exactly the findings a test puts in it.

    Draws a size and a margin that leaves room, one to three cast members, `left_of`
    relations read off a drawn permutation -- so they can never form a cycle -- and up to
    four lines of dialogue or captions. A panel that is valid but too crowded to letter
    is still possible, and is what the failure property is about.
    """
    width = draw(st.integers(min_value=360, max_value=1400))
    # No taller than two and a half times the width, nor wider than that times the height:
    # beyond it a panel is a sliver with no room to letter, which tests nothing new.
    height = draw(
        st.integers(min_value=max(360, int(width / 2.5)), max_value=min(1400, int(width * 2.5)))
    )
    panel: dict[str, Any] = {"size": [width, height]}
    if draw(st.booleans()):
        # Up to a tenth of the shorter side: `2 * margin < min(width, height)` with
        # plenty to spare, since a margin that leaves no room for a balloon is a
        # different property.
        panel["margin"] = draw(st.integers(min_value=0, max_value=min(width, height) // 10))

    document: dict[str, Any] = {"panel": panel}
    shot = draw(st.sampled_from(list(ShotType)))
    document["camera"] = {
        "shot": shot.value,
        "angle": draw(st.sampled_from(list(CameraAngle))).value,
    }

    ids = draw(st.lists(_actor_ids(), min_size=1, max_size=3, unique=True))
    document["cast"] = {actor: draw(_cast_member()) for actor in ids}

    order = draw(st.permutations(ids))
    staging = [f"{left} left_of {right}" for left, right in pairwise(order) if draw(st.booleans())]
    if staging:
        document["staging"] = staging

    if draw(st.booleans()):
        setting: dict[str, Any] = {
            "place": draw(st.sampled_from(list(Place))).value,
            "time": draw(st.sampled_from(list(TimeOfDay))).value,
            "weather": draw(st.sampled_from(list(Weather))).value,
        }
        document["setting"] = setting

    # The tighter the shot, the more of the frame is face, and a balloon may never cover
    # a face. At the two tightest there is often no legal place for even one word, which
    # is the language working as designed rather than anything worth generating.
    lines = _LINES_AT.get(shot, 4)
    script = draw(st.lists(_event(ids), min_size=min(1, lines), max_size=lines))
    if script:
        document["script"] = script
    # Drawn last, so every panel drawn before descriptions existed is drawn as it was.
    if draw(st.booleans()):
        document["description"] = draw(words(max_words=30))
    # Drawn last again, for the same reason. A picture replaces any place drawn above.
    files: dict[str, bytes] = {}
    if images and draw(st.booleans()):
        across = draw(st.integers(min_value=1, max_value=6000))
        down = draw(st.integers(min_value=1, max_value=6000))
        name, picture = draw(
            st.sampled_from(
                [("art/drawn.png", png(across, down)), ("art/drawn.jpg", jpeg(across, down))]
            )
        )
        setting = {
            "image": name,
            "time": draw(st.sampled_from(list(TimeOfDay))).value,
            "weather": draw(st.sampled_from(list(Weather))).value,
        }
        if draw(st.booleans()):
            setting["fit"] = draw(st.sampled_from(list(Fit))).value
        document["setting"] = setting
        files[name] = picture
    # Given, never drawn: Hypothesis shares one random stream across a run's examples, so
    # even a draw made last changes every example after the first few. As a parameter, a
    # property that does not ask for a direction draws exactly what it always did (#68).
    if direction is not None:
        document["direction"] = direction
    return Drawn(document, files)


@st.composite
def _figure(draw: st.DrawFn, *, cell: tuple[float, float, float], down: int) -> dict[str, Any]:
    """One figure of an artwork contract, in its cell of the picture: a face, maybe a
    mouth, maybe a body -- every point on the picture, every region a simple polygon."""
    left, width, across = cell
    radius = round(max(1.0, min(width, down) * draw(st.floats(0.04, 0.18))), 1)
    cx = round(left + width * draw(st.floats(0.3, 0.7)), 1)
    cy = round(down * draw(st.floats(0.15, 0.6)), 1)
    figure: dict[str, Any] = {"face": {"center": [cx, cy], "radius": radius}}
    if draw(st.booleans()):
        # Inside the face, as a mouth usually is, or a little below it.
        below = draw(st.floats(0.2, 1.6))
        figure["mouth"] = [cx, round(min(float(down), cy + radius * below), 1)]
    if draw(st.booleans()) and cy + radius < down:
        top = round(cy + radius, 1)
        near = round(max(0.0, cx - radius), 1), round(min(across, cx + radius), 1)
        far = round(max(0.0, cx - radius * 1.3), 1), round(min(across, cx + radius * 1.3), 1)
        if near[1] > near[0] and far[1] > far[0] and down > top:
            figure["body"] = [[near[0], top], [near[1], top], [far[1], down], [far[0], down]]
    return figure


@st.composite
def figure_panels(draw: st.DrawFn, *, direction: str | None = None) -> Drawn:
    """A single panel whose people a supplied picture draws (#71), and the files it names.

    The picture and its artwork contract are in `Drawn.files`. One to four figures sit in
    cells across the picture, so their faces never overlap; some are cast, under their
    own name or another, and one may be left uncast to stand in the way. A keep-out may
    lie anywhere. There is no camera and no staging -- neither applies -- and the script
    is spoken by the cast, from off panel, or by nobody.
    """
    width = draw(st.integers(min_value=360, max_value=1400))
    height = draw(
        st.integers(min_value=max(360, int(width / 2.5)), max_value=min(1400, int(width * 2.5)))
    )
    panel: dict[str, Any] = {"size": [width, height]}
    if draw(st.booleans()):
        panel["margin"] = draw(st.integers(min_value=0, max_value=min(width, height) // 10))

    across = draw(st.integers(min_value=60, max_value=4000))
    down = draw(st.integers(min_value=60, max_value=4000))
    names = draw(st.lists(_actor_ids(), min_size=1, max_size=4, unique=True))
    cell = across / len(names)
    figures = {
        name: draw(_figure(cell=(cell * index, cell, float(across)), down=down))
        for index, name in enumerate(names)
    }
    keep_out: list[list[tuple[float, float]]] = []
    if draw(st.booleans()):
        x, y = draw(st.floats(0, 0.7)) * across, draw(st.floats(0, 0.7)) * down
        w, h = draw(st.floats(0.05, 0.3)) * across, draw(st.floats(0.05, 0.3)) * down
        keep_out.append(
            [
                (round(x, 1), round(y, 1)),
                (round(x + w, 1), round(y, 1)),
                (round(x + w, 1), round(y + h, 1)),
                (round(x, 1), round(y + h, 1)),
            ]
        )

    cast_names = draw(st.lists(st.sampled_from(names), min_size=1, unique=True))
    # An actor is often called by its figure's name, and sometimes not: the two are
    # different namespaces, which is what the speaker discount once got wrong.
    cast = {
        (name.upper() if draw(st.booleans()) else name): {"figure": name} for name in cast_names
    }
    ids = list(cast)
    picture, data = draw(
        st.sampled_from(
            [("art/drawn.png", png(across, down)), ("art/drawn.jpg", jpeg(across, down))]
        )
    )
    setting: dict[str, Any] = {
        "image": picture,
        "time": draw(st.sampled_from(list(TimeOfDay))).value,
        "weather": draw(st.sampled_from(list(Weather))).value,
    }
    if draw(st.booleans()):
        setting["fit"] = draw(st.sampled_from(list(Fit))).value

    document: dict[str, Any] = {"panel": panel, "cast": cast, "setting": setting}
    script = draw(st.lists(_event(ids), max_size=3))
    if script:
        document["script"] = script
    if draw(st.booleans()):
        document["description"] = draw(words(max_words=30))
    contract_name = picture.rsplit(".", 1)[0] + ".art.yaml"
    files = {picture: data, contract_name: contract((across, down), figures, keep_out)}
    # Given, never drawn: Hypothesis shares one random stream across a run's examples, so
    # even a draw made last changes every example after the first few. As a parameter, a
    # property that does not ask for a direction draws exactly what it always did (#68).
    if direction is not None:
        document["direction"] = direction
    return Drawn(document, files)


# ---------------------------------------------------------------- scenes and pages

#: Panel names a scene draws from. Plain words, so no name clashes with the files a
#: build writes beside it (`page-1`, `strip`) -- that is #93's business, not this one's.
_PANEL_NAMES: tuple[str, ...] = (
    "dawn",
    "door",
    "hall",
    "stair",
    "roof",
    "yard",
    "gate",
    "well",
    "loft",
)


@dataclass(frozen=True, slots=True)
class DrawnScene:
    """A generated scene and the reading order its pages promise.

    Attributes:
        document: The scene as written.
        order: Each page's panel names in the order a reader takes them -- tier by tier,
            left to right, down each column, an inset before or after its parent as its
            `read` says. Worked out from the authored structure alone, never by asking
            `solve/page.py`, so it can catch the solver getting it wrong.
    """

    document: dict[str, Any]
    order: tuple[tuple[str, ...], ...]

    @property
    def text(self) -> str:
        return dump(self.document)

    @property
    def page_margin(self) -> float:
        return float(self.document.get("page", {}).get("margin", 100.0))


@st.composite
def _scene_panel(draw: st.DrawFn, cast: list[str], earlier: list[str]) -> dict[str, Any]:
    """What one panel of a scene overrides, perhaps building on an earlier one."""
    panel: dict[str, Any] = {}
    if earlier and draw(st.booleans()):
        # Only ever an earlier panel, so `over:` chains cannot form a cycle.
        panel["over"] = draw(st.sampled_from(earlier))
    if draw(st.booleans()):
        shot = draw(st.sampled_from([ShotType.LONG_SHOT, ShotType.FULL_SHOT, ShotType.MEDIUM_SHOT]))
        panel["camera"] = {"shot": shot.value}
    script = draw(st.lists(_event(cast), max_size=2))
    if script:
        panel["script"] = script
    return panel


@st.composite
def _placement(
    draw: st.DrawFn, names: list[str], *, stacked: bool, allow_insets: bool
) -> tuple[dict[str, Any], list[str]]:
    """One panel in a tier or column, and the names it puts on the page in reading order."""
    use = names.pop(0)
    entry: dict[str, Any] = {"use": use}
    weight = draw(st.sampled_from([1, 1, 2]))
    if weight != 1:
        entry["height" if stacked else "width"] = weight
    order = [use]
    if allow_insets and names and draw(st.integers(0, 3)) == 0:
        inset = names.pop(0)
        read = draw(st.sampled_from(["before", "after"]))
        entry["insets"] = [
            {
                "use": inset,
                "at": draw(
                    st.sampled_from(["top_left", "top_right", "bottom_left", "bottom_right"])
                ),
                "scale": draw(st.sampled_from([0.25, 0.3, 0.35])),
                "read": read,
            }
        ]
        order = [inset, use] if read == "before" else [use, inset]
    return entry, order


@st.composite
def _tier(draw: st.DrawFn, names: list[str]) -> tuple[dict[str, Any], list[str]]:
    tier: dict[str, Any] = {}
    order: list[str] = []
    if len(names) >= 3 and draw(st.integers(0, 2)) == 0:
        # Columns: a stack beside a single panel, never two stacks side by side.
        stack_first = draw(st.booleans())
        columns: list[dict[str, Any]] = []
        for is_stack in (stack_first, not stack_first):
            count = 2 if is_stack else 1
            panels = []
            for _ in range(count):
                entry, read = draw(_placement(names, stacked=True, allow_insets=False))
                panels.append(entry)
                order += read
            columns.append({"panels": panels})
        tier["columns"] = columns
    else:
        across = draw(st.integers(1, min(3, len(names))))
        slanted = across > 1 and draw(st.integers(0, 2)) == 0
        panels = []
        for _ in range(across):
            if not names:
                break
            entry, read = draw(_placement(names, stacked=False, allow_insets=not slanted))
            panels.append(entry)
            order += read
        tier["panels"] = panels
        if slanted and len(panels) > 1:
            tier["slant"] = draw(st.sampled_from([-8, -4, 4, 8]))
    if draw(st.booleans()):
        tier["height"] = draw(st.sampled_from([1, 2]))
    return tier, order


@st.composite
def scenes(draw: st.DrawFn, *, direction: str | None = None) -> DrawnScene:
    """A scene of one to five panels laid out on one or two pages.

    Every panel is placed exactly once, insets included. Tiers hold panels or columns,
    never two stacked columns side by side, and an inset is a quarter to a third of its
    parent, in a corner, read before or after it.
    """
    ids = draw(st.lists(_actor_ids(), min_size=1, max_size=2, unique=True))
    document: dict[str, Any] = {
        "cast": {actor: {"reference": draw(st.sampled_from(LIBRARY.names()))} for actor in ids}
    }
    count = draw(st.integers(1, 5))
    names = list(draw(st.permutations(_PANEL_NAMES)))[:count]
    panels: dict[str, Any] = {}
    for index, name in enumerate(names):
        panels[name] = draw(_scene_panel(ids, names[:index]))
    document["panels"] = panels

    document["page"] = {
        "size": [draw(st.sampled_from([1600, 2000])), draw(st.sampled_from([2400, 3000]))],
        "margin": draw(st.sampled_from([60, 100])),
        "gutter": draw(st.sampled_from([30, 40])),
        "bleed": draw(st.sampled_from([0, 30, 31.75])),
    }
    remaining = list(names)
    pages: list[dict[str, Any]] = []
    order: list[tuple[str, ...]] = []
    page_count = draw(st.integers(1, 2)) if len(remaining) > 1 else 1
    for page_index in range(page_count):
        last = page_index == page_count - 1
        share = remaining if last else remaining[: draw(st.integers(1, len(remaining) - 1))]
        on_page = list(share)
        del remaining[: len(on_page)]
        tiers: list[dict[str, Any]] = []
        read: list[str] = []
        while on_page:
            tier, tier_order = draw(_tier(on_page))
            tiers.append(tier)
            read += tier_order
        # The first panel of a page always reaches its top margin, so it may bleed (#281).
        if draw(st.integers(0, 3)) == 0:
            first = (
                tiers[0]["columns"][0]["panels"] if "columns" in tiers[0] else tiers[0]["panels"]
            )
            first[0]["bleed"] = True
        pages.append({"tiers": tiers})
        order.append(tuple(read))
    document["pages"] = pages
    # Given, never drawn, as for `panels` (#68): the order is the order written either way.
    if direction is not None:
        document["direction"] = direction
    return DrawnScene(document, tuple(order))


# ---------------------------------------------------------------- comic scripts


@dataclass(frozen=True, slots=True)
class DrawnScript:
    """A generated comic script, and what it says each panel holds.

    Attributes:
        text: The script.
        lines: For each panel, in order, how many balloons and captions it was written
            with. The compiled book must hold exactly that many -- nothing lost silently.
        said: For each panel, what each of those lines is: `("say", speaker)`, or
            `("caption", None)`. Counting them would not notice a line read as the wrong
            thing, or as said by somebody else.
    """

    text: str
    lines: tuple[int, ...]
    said: tuple[tuple[tuple[str, str | None], ...], ...] = ()


def _spoken() -> st.SearchStrategy[str]:
    """A line of dialogue that cannot be mistaken for anything else in a script.

    A line in capitals reads as a character cue, one starting `@` as a directive and
    one starting `PAGE`, `PANEL` or `CAPTION` as a heading, so a lowercase word leads.
    """
    return st.tuples(st.sampled_from(["so", "well", "and", "oh", "look"]), words(max_words=6)).map(
        " ".join
    )


@st.composite
def scripts(draw: st.DrawFn, *, direction: str | None = None) -> DrawnScript:
    """A comic script of one to three pages, each with one to three panels.

    Panel numbers either run straight through or start again on each page, the case
    #63 was about. Cues carry balloon modifiers, speeches run on over continuation
    lines, and captions name their kind.

    The second speaker's name may carry an accent, and a cue may spell it decomposed, as
    a macOS editor stores it, while the front matter has it composed: one name either way.

    Headings come as publishers write them: a title before the first page, `PAGE TWO
    (three panels)` with the count it really has, `Panel 2. A description.`, numbers in
    words, and Markdown's `##` and `**`. So do captions -- `CAP:` with its text under it,
    Dark Horse's `CAP/ALICE` -- and cues with their line on theirs, `ALICE: Hello.`, and a
    voice over, which is a spoken caption.
    """
    second = draw(st.sampled_from(["BOB", "JOSÉ", "ZOË"]))
    spellings = {
        "ALICE": ["ALICE"],
        second: sorted({second, unicodedata.normalize("NFD", second)}),
    }
    cast = list(spellings)
    restart = draw(st.booleans())
    out = [
        "---",
        "cast:",
        "  ALICE: {reference: alice, at: left_third}",
        f"  {second}: {{reference: bob, at: right_third}}",
        f"staging: [ALICE left_of {second}]",
        *([f"direction: {direction}"] if direction is not None else []),
        "---",
        "",
    ]
    if draw(st.booleans()):
        out += ["The Lighthouse, Issue 1", "by a writer", ""]  # a title page
    counts: list[int] = []
    said: list[tuple[tuple[str, str | None], ...]] = []
    number = 0
    for page in range(1, draw(st.integers(1, 3)) + 1):
        panels_on_page = draw(st.integers(1, 3))
        out += [_page_heading(draw, page, panels_on_page), ""]
        if restart:
            number = 0
        for index in range(panels_on_page):
            number += 1
            # A panel after the first on its page may be written over the one before it,
            # which it inherits the directives of and never the dialogue.
            over = index > 0 and draw(st.integers(0, 3)) == 0
            directive = f"@over: {number - 1}" if over else "@shot: full_shot"
            out += [_panel_heading(draw, number), directive, "They stand on a corner.", ""]
            lines: list[tuple[str, str | None]] = []
            for _ in range(draw(st.integers(0, 3))):
                if draw(st.integers(0, 3)) == 0:
                    out += [*draw(_caption(cast)), ""]
                    lines.append(("caption", None))
                elif draw(st.integers(0, 5)) == 0:
                    # A voice over: the speaker is heard, in a spoken caption.
                    name = draw(st.sampled_from(cast))
                    out += [f"{name} (V.O.)", draw(_spoken()), ""]
                    lines.append(("caption", None))
                elif draw(st.integers(0, 6)) == 0:
                    # Somebody never drawn, heard from off panel.
                    marker = draw(st.sampled_from(["(OP)", "(OFF)", "(O.S.)", "(OP, left)"]))
                    out += [f"PHONE {marker}", draw(_spoken()), ""]
                    lines.append(("say", "PHONE"))
                elif draw(st.integers(0, 3)) == 0:
                    # A cue with its line on the same line.
                    speaker = draw(st.sampled_from(cast))
                    out += [f"{speaker}: {draw(_spoken())}", ""]
                    lines.append(("say", speaker))
                else:
                    modifier = draw(
                        st.sampled_from(
                            [
                                "",
                                " (whisper)",
                                " (shouting)",
                                " (thinking)",
                                " (murmure)",
                                " (crié)",
                                " (pensée)",
                                " (à voix basse)",
                            ]
                        )
                    )
                    speaker = draw(st.sampled_from(cast))
                    name = draw(st.sampled_from(spellings[speaker]))
                    out += [f"{name}{modifier}", draw(_spoken())]
                    if draw(st.integers(0, 3)) == 0:
                        out.append(draw(_spoken()))  # a continuation line
                    out.append("")
                    lines.append(("say", speaker))
            counts.append(len(lines))
            said.append(tuple(lines))
    return DrawnScript("\n".join(out) + "\n", tuple(counts), tuple(said))


@st.composite
def _caption(draw: st.DrawFn, cast: list[str]) -> list[str]:
    """A caption, as any of the labels a script may give one: `CAPTION:`, `CAP:` with its
    text on the line or under it, a kind, or Dark Horse's `CAP/NAME` carrying speech."""
    label = draw(st.sampled_from(["CAPTION", "CAP"]))
    speaker = draw(st.sampled_from(["", *(f"/{name}" for name in cast)]))
    kind = "" if speaker else draw(st.sampled_from(["", " (locale)", " (monologue)"]))
    text = draw(_spoken())
    if speaker:
        text = f'"{text}"'
    if draw(st.booleans()):
        return [f"{label}{speaker}{kind}: {text}"]
    return [f"{label}{speaker}{kind}", text]


#: Numbers as a script may spell them, for headings.
_IN_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def _page_heading(draw: st.DrawFn, page: int, panels: int) -> str:
    """`PAGE 2`, `PAGE TWO`, or Dark Horse's `PAGE TWO (three panels)`, its count true."""
    label = _IN_WORDS[page].upper() if draw(st.booleans()) else str(page)
    plural = "panel" if panels == 1 else "panels"
    count = draw(st.sampled_from(["", f" ({_IN_WORDS[panels]} {plural})", f" ({panels} {plural})"]))
    marker = draw(st.sampled_from(["", "# "]))
    return f"{marker}PAGE {label}{count}"


def _panel_heading(draw: st.DrawFn, number: int) -> str:
    """A panel heading as publishers and Markdown write one."""
    label = _IN_WORDS[number].capitalize() if number < 10 and draw(st.booleans()) else str(number)
    return draw(
        st.sampled_from(
            [
                f"PANEL {number}",
                f"Panel {label}.",
                f"Panel {number}. Close on the corner.",
                f"## PANEL {number}",
                f"**PANEL {number}**",
            ]
        )
    )


# ---------------------------------------------------------------- broken documents


@dataclass(frozen=True, slots=True)
class Mistake:
    """A valid document with exactly one mistake in it, and the finding it must produce.

    Attributes:
        name: Which mistake from the catalogue, for `hypothesis.event` statistics.
        text: The document, as written.
        rule: The rule `scenet check` must report it under.
        path: Where the finding must point, in pydantic's `loc` form.
        needle: Text the finding's first line must contain, or `None` where the mistake
            leaves nothing to point at -- a key that is missing, say.
        exact: Whether `path` is the whole path or only the start of it. A cycle is
            reported at whichever of its relations closes it, so only `staging` is fixed.
        files: The files the document names, by the path it writes, for a mistake made
            in a picture's artwork contract.
    """

    name: str
    text: str
    rule: str
    path: tuple[str | int, ...]
    needle: str | None
    exact: bool = True
    files: dict[str, bytes] = field(default_factory=dict[str, bytes])


def _dump(document: object) -> str:
    return dump(document)


def _with_two_actors(document: dict[str, Any]) -> tuple[dict[str, Any], str, str]:
    """The document, sure to have two cast members, and their ids."""
    cast = dict(document["cast"])
    for spare in ("zed", "yan"):
        if len(cast) >= 2:
            break
        if spare not in cast:
            cast[spare] = {"reference": LIBRARY.names()[0]}
    first, second = list(cast)[:2]
    return {**document, "cast": cast}, first, second


def _swap(word: str) -> str:
    """A typo: two adjacent letters swapped, guaranteed to differ from the word."""
    for index in range(len(word) - 1):
        if word[index] != word[index + 1]:
            return word[:index] + word[index + 1] + word[index] + word[index + 2 :]
    return word + "x"


# Each mistake takes a valid panel, a cast member's id and Hypothesis's `draw`, and
# returns the broken document with the finding it must produce. The document and the
# member are copies, free to change.
_Breaker = Callable[[dict[str, Any], str, st.DrawFn], Mistake]


def _misspelled_key(document: dict[str, Any], actor: str, draw: st.DrawFn) -> Mistake:
    key = draw(st.sampled_from([key for key in document if key != "cast"]))
    typo = _swap(key)
    broken = {typo if name == key else name: value for name, value in document.items()}
    return Mistake("misspelled-key", _dump(broken), "unknown-key", (typo,), typo)


def _misspelled_required_key(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    member = document["cast"][actor]
    member["referecne"] = member.pop("reference")
    path = ("cast", actor, "referecne")
    return Mistake("misspelled-required-key", _dump(document), "unknown-key", path, "referecne")


def _missing_field(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    del document["cast"][actor]["reference"]
    path = ("cast", actor, "reference")
    # Nothing to point at but the member it is missing from.
    return Mistake("missing-field", _dump(document), "missing-field", path, actor)


def _wrong_type(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["camera"] = {**document["camera"], "shot": 5}
    return Mistake("wrong-type", _dump(document), "invalid-field", ("camera", "shot"), "shot")


def _out_of_range(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["panel"] = {**document["panel"], "margin": -5}
    path = ("panel", "margin")
    return Mistake("out-of-range", _dump(document), "invalid-field", path, "margin")


def _nan(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    _, height = document["panel"]["size"]
    document["panel"] = {**document["panel"], "size": [float("nan"), height]}
    return Mistake("nan", _dump(document), "invalid-field", ("panel", "size", 0), ".nan")


def _infinity(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["panel"] = {**document["panel"], "margin": float("inf")}
    path = ("panel", "margin")
    return Mistake("infinity", _dump(document), "invalid-field", path, "margin")


def _unknown_actor_in_script(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["script"] = [{"say": {"by": "nobody_here", "text": "Hello."}}]
    path = ("script", 0, "say", "by")
    return Mistake("unknown-actor-in-script", _dump(document), "unknown-actor", path, "nobody_here")


def _unknown_actor_in_staging(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["staging"] = [f"{actor} left_of nobody_here"]
    path = ("staging", 0)
    return Mistake(
        "unknown-actor-in-staging", _dump(document), "unknown-actor", path, "nobody_here"
    )


def _reflexive_relation(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["staging"] = [f"{actor} left_of {actor}"]
    path = ("staging", 0)
    return Mistake("reflexive-relation", _dump(document), "reflexive-relation", path, "left_of")


def _caption_speaker(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["script"] = [{"caption": {"text": "Midnight.", "kind": "locale", "by": actor}}]
    path = ("script", 0, "caption", "by")
    return Mistake("caption-speaker", _dump(document), "caption-speaker", path, "by")


def _ordering_cycle(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document, first, second = _with_two_actors(document)
    document["staging"] = [f"{first} left_of {second}", f"{second} left_of {first}"]
    text = _dump(document)
    return Mistake("ordering-cycle", text, "ordering-cycle", ("staging",), "left_of", exact=False)


def _unknown_puppet(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    # The pose and expression go too: they belong to the puppet that no longer resolves.
    document["cast"][actor] = {"reference": "nobody_drawn"}
    path = ("cast", actor, "reference")
    return Mistake("unknown-puppet", _dump(document), "unknown-puppet", path, "nobody_drawn")


def _unknown_pose(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["cast"][actor]["pose"] = "levitating"
    path = ("cast", actor, "pose")
    return Mistake("unknown-pose", _dump(document), "unknown-pose", path, "levitating")


def _unknown_expression(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["cast"][actor]["expression"] = "smug"
    path = ("cast", actor, "expression")
    return Mistake("unknown-expression", _dump(document), "unknown-expression", path, "smug")


def _unknown_place(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["setting"] = {"place": "moon"}
    return Mistake("unknown-place", _dump(document), "unknown-place", ("setting", "place"), "moon")


def _conflicting_setting(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["setting"] = {"place": "shore", "masses": [{"kind": "sky"}]}
    path = ("setting", "place")
    return Mistake("conflicting-setting", _dump(document), "conflicting-setting", path, "place")


def _image_beside(key: str, value: object) -> _Breaker:
    """A picture written beside another backdrop, reported at the other one.

    The picture is there to read: one that is not is a fault of its own, which `scenet
    check` reports beside this one (#369).
    """

    def breaker(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
        document["setting"] = {"image": "art/street.png", key: value}
        path = ("setting", key)
        files = {"art/street.png": png(300, 200)}
        text = _dump(document)
        return Mistake(f"image-beside-{key}", text, "conflicting-setting", path, key, files=files)

    return breaker


def _fit_without_image(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["setting"] = {"fit": "contain"}
    path = ("setting", "fit")
    return Mistake("fit-without-image", _dump(document), "invalid-field", path, "fit")


def _font_file(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    """A font path written with Windows' separator, which only Windows reads as one."""
    document["lettering"] = {"font": "fonts\\Comic.ttf"}
    path = ("lettering", "font")
    return Mistake("font-file", _dump(document), "font-file", path, "Comic")


def _figures_only(document: dict[str, Any], cast: dict[str, Any]) -> dict[str, Any]:
    """The document with a cast of figures, and nothing a figure cannot have: no camera,
    no staging, and no script naming the puppets it had."""
    kept = {
        key: value for key, value in document.items() if key not in ("camera", "staging", "script")
    }
    return {**kept, "cast": cast}


#: A picture and its contract, for the mistakes made in one.
_PICTURE = "art/p.png"
_ANA = {"face": {"center": [100, 100], "radius": 20}, "mouth": [100, 110]}
_BEN = {"face": {"center": [200, 100], "radius": 20}, "mouth": [200, 110]}


def _pictured(document: dict[str, Any]) -> dict[str, bytes]:
    """Give the panel a picture that draws ana and ben, and return its files.

    A figure no picture draws is a fault of its own, which `scenet check` reports beside
    whatever else is wrong (#369): a mistake made on figures is made on drawn ones.
    """
    document["setting"] = {"image": _PICTURE}
    return {
        _PICTURE: png(300, 200),
        "art/p.art.yaml": contract((300, 200), {"ana": _ANA, "ben": _BEN}),
    }


def _reference_beside_figure(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document["cast"][actor]["figure"] = "ana"
    files = _pictured(document)
    path = ("cast", actor, "reference")
    return Mistake(
        "reference-beside-figure",
        _dump(document),
        "conflicting-cast",
        path,
        "reference",
        files=files,
    )


def _pose_on_figure(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document = _figures_only(document, {actor: {"figure": "ana", "pose": "pointing"}})
    files = _pictured(document)
    path = ("cast", actor, "pose")
    return Mistake("pose-on-figure", _dump(document), "conflicting-cast", path, "pose", files=files)


def _figure_without_picture(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document = _figures_only(document, {actor: {"figure": "ana"}})
    document.pop("setting", None)
    path = ("cast", actor, "figure")
    return Mistake("figure-without-picture", _dump(document), "unknown-figure", path, "figure")


def _staging_on_figure(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    other = "zed" if actor != "zed" else "yan"
    document = _figures_only(document, {actor: {"figure": "ana"}, other: {"figure": "ben"}})
    document["staging"] = [f"{actor} left_of {other}"]
    files = _pictured(document)
    return Mistake(
        "staging-on-figure",
        _dump(document),
        "figure-staging",
        ("staging", 0),
        "left_of",
        files=files,
    )


def _camera_on_figures(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    camera = document["camera"]
    document = _figures_only(document, {actor: {"figure": "ana"}})
    document["camera"] = camera
    files = _pictured(document)
    first = next(iter(camera))
    path = ("camera", first)
    return Mistake("camera-on-figures", _dump(document), "figure-staging", path, first, files=files)


def _contract_of_another_size(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    """A contract measured on another export: reported where the picture is named, since
    a document checked as text has only its own lines to point at."""
    document = _figures_only(document, {actor: {"figure": "ana"}})
    document["setting"] = {"image": _PICTURE}
    files = {_PICTURE: png(300, 200), "art/p.art.yaml": contract((600, 400), {"ana": _ANA})}
    path = ("setting", "image")
    return Mistake(
        "artwork-contract", _dump(document), "artwork-contract", path, "image", files=files
    )


def _line_by_an_undrawn_figure(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    document = _figures_only(document, {actor: {"figure": "anna"}})
    document["setting"] = {"image": _PICTURE}
    document["script"] = [{"say": {"by": actor, "text": "Here."}}]
    files = {_PICTURE: png(300, 200), "art/p.art.yaml": contract((300, 200), {"ana": _ANA})}
    path = ("script", 0, "say", "by")
    return Mistake("undrawn-figure", _dump(document), "unknown-figure", path, "by", files=files)


def _duplicate_key(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    text = _dump(document) + "camera: {shot: long_shot}\n"
    return Mistake("duplicate-key", text, "duplicate-key", (), "camera")


def _panel_geometry(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    width, height = document["panel"]["size"]
    # Half the shorter side, rounded up: two margins then meet or cross.
    document["panel"] = {**document["panel"], "margin": -(-min(width, height) // 2)}
    return Mistake("panel-geometry", _dump(document), "panel-geometry", ("panel",), "panel")


def _not_a_mapping(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    return Mistake("not-a-mapping", _dump(list(document)), "not-a-mapping", (), None)


def _unbalanced(document: dict[str, Any], actor: str, _: st.DrawFn) -> Mistake:
    text = _dump(document) + "staging: [unclosed\n"
    return Mistake("syntax", text, "syntax", (), None)


def _truncated(document: dict[str, Any], actor: str, draw: st.DrawFn) -> Mistake:
    """Cut off in the middle of a flow mapping, as a document saved half-written is."""
    text = _dump(document) + "camera: {shot: long_shot, angle"
    return Mistake("truncated", text, "syntax", (), None)


#: Every mistake a single-panel document can make, after #92's catalogue.
MISTAKES: dict[str, _Breaker] = {
    "misspelled-key": _misspelled_key,
    "misspelled-required-key": _misspelled_required_key,
    "missing-field": _missing_field,
    "wrong-type": _wrong_type,
    "out-of-range": _out_of_range,
    "nan": _nan,
    "infinity": _infinity,
    "unknown-actor-in-script": _unknown_actor_in_script,
    "unknown-actor-in-staging": _unknown_actor_in_staging,
    "reflexive-relation": _reflexive_relation,
    "caption-speaker": _caption_speaker,
    "ordering-cycle": _ordering_cycle,
    "unknown-puppet": _unknown_puppet,
    "unknown-pose": _unknown_pose,
    "unknown-expression": _unknown_expression,
    "unknown-place": _unknown_place,
    "conflicting-setting": _conflicting_setting,
    "image-beside-place": _image_beside("place", "street"),
    "image-beside-masses": _image_beside("masses", [{"kind": "sky"}]),
    "image-beside-horizon": _image_beside("horizon", "low"),
    "fit-without-image": _fit_without_image,
    "font-file": _font_file,
    "reference-beside-figure": _reference_beside_figure,
    "pose-on-figure": _pose_on_figure,
    "figure-without-picture": _figure_without_picture,
    "staging-on-figure": _staging_on_figure,
    "camera-on-figures": _camera_on_figures,
    "artwork-contract": _contract_of_another_size,
    "undrawn-figure": _line_by_an_undrawn_figure,
    "duplicate-key": _duplicate_key,
    "panel-geometry": _panel_geometry,
    "not-a-mapping": _not_a_mapping,
    "syntax": _unbalanced,
    "truncated": _truncated,
}


@st.composite
def mistakes(draw: st.DrawFn, kind: str) -> Mistake:
    """The mistake `kind` from the catalogue, applied to a generated panel.

    Each mistake carries the rule and the path its one finding must have, so a test can
    hold `scenet check` to *exactly one* finding per mistake, at the right place.
    """
    document = draw(panels(images=False)).document
    document = {
        **document,
        "cast": {name: dict(member) for name, member in document["cast"].items()},
    }
    actor = next(iter(document["cast"]))
    return MISTAKES[kind](document, actor, draw)


@st.composite
def two_mistakes(draw: st.DrawFn, first: str, second: str) -> tuple[Mistake, Mistake]:
    """Two mistakes from the catalogue made in one generated panel, the second over the first.

    Each writes into the document it is given, so the second mistake's text holds both. For
    two mistakes in different places, which one run must report together (#369).
    """
    document = draw(panels(images=False)).document
    document = {
        **document,
        "cast": {name: dict(member) for name, member in document["cast"].items()},
    }
    actor = next(iter(document["cast"]))
    return MISTAKES[first](document, actor, draw), MISTAKES[second](document, actor, draw)


# ---------------------------------------------------------------- mutated documents

#: What a mutation writes in place of a value, beside a key, or at the end of a list: a
#: value of each type the language reads, each written the way a slip writes it -- a
#: number quoted, a flag as a word, text that is blank -- and words the language uses
#: somewhere, in places it does not. No `.nan` or `.inf`: JSON cannot carry either, so a
#: JSON Schema has nothing to say about them, and the validator refuses both anyway.
ODD_VALUES: tuple[object, ...] = (
    None,
    "",
    " ",
    "\t \n",
    "words",
    "1000",
    "true",
    "left",
    "top_left",
    "speech",
    "spoken",
    "medium_shot",
    "a left_of b",
    "fonts/Comic.ttf",
    "bell\x07",
    0,
    1,
    -5,
    2.5,
    46,
    100000,
    True,
    False,
    [],
    {},
    ["words"],
    {"words": 1},
)

#: Keys a mutation adds: one the language has nowhere, and ones it has somewhere, which
#: written in the wrong mapping are as unknown as the first.
ODD_KEYS = (
    "colour",
    "by",
    "kind",
    "size",
    "text",
    "off_panel",
    "hollow",
    "figure",
    "reference",
    "image",
    "fit",
    "place",
    "masses",
    "horizon",
    "margin",
    "shot",
    "angle",
    "tone",
    "prefer",
    "from",
    "camera",
    # The document's own keys, and an extension, which any mapping takes (#357).
    "scenet",
    "meta",
    "include",
    "x-note",
)

_Path = tuple[str | int, ...]


def _value_paths(node: object, path: _Path = ()) -> list[_Path]:
    """Every path to a value in a document, its containers included, the root left out."""
    found: list[_Path] = [path] if path else []
    if isinstance(node, dict):
        for key, value in node.items():
            found += _value_paths(value, (*path, key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += _value_paths(value, (*path, index))
    return found


def _containers(node: object, path: _Path = ()) -> list[_Path]:
    """Every path to a mapping or a list in a document, the root included."""
    found: list[_Path] = []
    if isinstance(node, dict | list):
        found.append(path)
        items = node.items() if isinstance(node, dict) else enumerate(node)
        for key, value in items:
            found += _containers(value, (*path, key))
    return found


def _at(document: Any, path: _Path) -> Any:
    for step in path:
        document = document[step]
    return document


@st.composite
def _mutation(draw: st.DrawFn, document: dict[str, Any]) -> str:
    """Make one mutation to `document`, in place, and say which kind it was."""
    kind = draw(st.sampled_from(("replace", "remove", "add")))
    if kind == "replace":
        path = draw(st.sampled_from(_value_paths(document)))
        # Sometimes a value from elsewhere in the same document: right in its own
        # place, a number or a word the language uses, and wrong in this one.
        elsewhere = [_at(document, other) for other in _value_paths(document)]
        value = draw(st.sampled_from(ODD_VALUES) | st.sampled_from(elsewhere))
        _at(document, path[:-1])[path[-1]] = copy.deepcopy(value)
        return f"replace {type(value).__name__}"
    containers = [path for path in _containers(document) if _at(document, path) or kind == "add"]
    path = draw(st.sampled_from(containers))
    container = _at(document, path)
    if kind == "remove":
        if isinstance(container, dict):
            del container[draw(st.sampled_from(list(container)))]
        else:
            del container[draw(st.integers(0, len(container) - 1))]
        return f"remove from a {type(container).__name__}"
    value = copy.deepcopy(draw(st.sampled_from(ODD_VALUES)))
    if isinstance(container, dict):
        container[draw(st.sampled_from(ODD_KEYS))] = value
    else:
        container.append(value)
    return f"add to a {type(container).__name__}"


@dataclass(frozen=True, slots=True)
class Mutant:
    """A generated document, with up to three mutations made to it, or none.

    Attributes:
        document: The document, as written.
        mutations: What was done to it, for `hypothesis.event` statistics.
    """

    document: dict[str, Any]
    mutations: tuple[str, ...]

    @property
    def text(self) -> str:
        return dump(self.document)


@st.composite
def mutants(draw: st.DrawFn, of: st.SearchStrategy[Drawn | DrawnScene] | None = None) -> Mutant:
    """A document `of` draws, valid or broken in up to three places.

    Without `of`, a single panel :func:`panels` draws, naming no file.

    Unlike :func:`mistakes`, which makes one mistake and knows the finding it must
    produce, a mutation knows nothing about what it breaks -- or whether it breaks
    anything: deleting a key with a default, or writing `1` where `1` was, leaves the
    document as valid as it was. That is what holding the published schema to the
    validator needs, a document either may be right or wrong about.
    """
    document = copy.deepcopy(draw(panels(images=False) if of is None else of).document)
    mutations = tuple(
        draw(_mutation(document)) for _ in range(draw(st.integers(min_value=0, max_value=3)))
    )
    return Mutant(document, mutations)


# --- documents that share structure -----------------------------------------------------
#
# What a scene's top-level `cast` and `staging`, or a script's front matter, say is read by
# every panel, so a fault there is found by each of them. These draw documents full of such
# faults -- a pose or an expression no puppet has, a ghost actor in `staging`, figures a
# relation cannot name -- with panels that override, remove or inherit the members, so that
# a test can ask whether two findings of one document ever share a fingerprint (#366).

_SHARED_ACTORS = ["a", "b", "c", "d"]
_SHARED_REFERENCES = ["alice", "bob"]
_SCRIPT_ACTORS = ["ALICE", "BOB", "CAROL"]
_LOOSE_SPEAKERS = ["STRANGER", "DAVE"]


SHARED_FILES: dict[str, bytes] = {
    "art/bad.png": png(300, 200),
    "art/bad.art.yaml": contract((300, 200), {"ana": {"face": {"center": [10, 10], "radius": 0}}}),
    "puppets/broken.puppet.yaml": b"name: broken\n",
}
"""The files a shared-structure document names, beside it: a picture whose contract has one
fault, and a puppet file that is no puppet. A test writes them to a folder and checks there."""

_SHARED_PICTURE = {"image": "art/bad.png"}


@st.composite
def _shared_member(draw: st.DrawFn, *, figures: bool = True) -> dict[str, Any]:
    if figures and draw(st.integers(0, 6)) == 0:
        return {"figure": draw(st.sampled_from(["F", "G", "ana"]))}
    if draw(st.integers(0, 12)) == 0:
        return {"reference": "puppets/broken.puppet.yaml"}
    member: dict[str, Any] = {"reference": draw(st.sampled_from(_SHARED_REFERENCES))}
    if draw(st.booleans()):
        member["pose"] = draw(st.sampled_from(["pointing", "nosuchpose"]))
    if draw(st.booleans()):
        member["expression"] = draw(st.sampled_from(["happy", "nosuchface"]))
    return member


def _shared_relation(names: list[str]) -> st.SearchStrategy[str]:
    return (
        st.tuples(
            st.sampled_from(names),
            st.sampled_from(["left_of", "looking_at", "in_front_of"]),
            st.sampled_from(names),
        )
        .filter(lambda parts: parts[0] != parts[2])
        .map(" ".join)
    )


@st.composite
def shared_scenes(draw: st.DrawFn) -> str:
    """A scene whose top-level cast and staging are inherited, and often faulty, as YAML."""
    document: dict[str, Any] = {
        "cast": draw(
            st.dictionaries(
                st.sampled_from(_SHARED_ACTORS), _shared_member(), min_size=1, max_size=3
            )
        )
    }
    staging = draw(st.lists(_shared_relation([*_SHARED_ACTORS, "ghost"]), max_size=3))
    if staging:
        document["staging"] = staging
    if draw(st.booleans()):
        document["setting"] = _SHARED_PICTURE
    panels: dict[str, Any] = {}
    for index in range(draw(st.integers(2, 3))):
        panel: dict[str, Any] = {}
        if index and draw(st.booleans()):
            panel["over"] = f"p{draw(st.integers(1, index))}"
        if draw(st.booleans()):
            own = draw(
                st.dictionaries(
                    st.sampled_from(_SHARED_ACTORS),
                    st.one_of(
                        st.none(),
                        _shared_member(),
                        st.fixed_dictionaries({"reference": st.sampled_from(_SHARED_REFERENCES)}),
                    ),
                    max_size=3,
                )
            )
            if own:
                panel["cast"] = own
        panels[f"p{index + 1}"] = panel
    document["panels"] = panels
    return yaml.safe_dump(document, sort_keys=False)


@st.composite
def shared_scripts(draw: st.DrawFn) -> str:
    """A comic script whose front matter is inherited, and often faulty.

    Its panels recast members, speak from off panel, and sit on pages that may share a label;
    a cue may be loose, before any page or on one, and a page may announce the wrong number of
    panels -- every place a note's path must tell two of one rule apart.
    """
    cast = {name: draw(_shared_member()) for name in _SCRIPT_ACTORS}
    out = ["---", "cast: " + json.dumps(cast)]
    staging = draw(st.lists(_shared_relation([*_SCRIPT_ACTORS, "GHOST"]), max_size=3))
    if staging:
        out.append("staging: " + json.dumps(staging))
    if draw(st.booleans()):
        out.append("setting: " + json.dumps(_SHARED_PICTURE))
    out.append("---")
    for _ in range(draw(st.integers(0, 2))):
        out += [draw(st.sampled_from(_LOOSE_SPEAKERS)), "Hi.", ""]
    pages = draw(st.integers(1, 2))
    repeat_label = draw(st.booleans())
    number = 0
    for page in range(pages):
        count = draw(st.integers(1, 2))
        label = "1" if repeat_label else str(page + 1)
        announced = count + draw(st.integers(0, 1))
        out += [f"PAGE {label} ({announced} panels)", ""]
        for _ in range(draw(st.integers(0, 2))):
            out += [draw(st.sampled_from(_LOOSE_SPEAKERS)), "Hey.", ""]
        for _ in range(count):
            number += 1
            out += [f"PANEL {number}"]
            left_out = None
            if draw(st.booleans()):
                who = draw(st.sampled_from(_SCRIPT_ACTORS))
                recast = draw(st.sampled_from([{"reference": "bob"}, None]))
                left_out = who if recast is None else None
                out += ["@cast: " + json.dumps({who: recast})]
            speakers = [name for name in _SCRIPT_ACTORS if name != left_out]
            for who in draw(
                st.lists(st.sampled_from(speakers), min_size=1, max_size=2, unique=True)
            ):
                off_panel = " (OP)" if draw(st.integers(0, 4)) == 0 else ""
                out += [who + off_panel, "Hello.", ""]
    return "\n".join(out) + "\n"
