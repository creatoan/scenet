"""Panel Core 2.1: a figure drawn from `parts`, and the plan of its body (#462).

A `mannequin` is limbs, then masses, every one the same grey inside the same line. A drawing
of `parts` is an ordered list of capsules, discs and polygons, each with a fill, the fill's
twin in the panel's palette, and the width of its line. Every document here is made by
hand; `tests/test_puppet_shapes.py` has what a puppet file compiles to.
"""

import json
import re
import warnings
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

import scenet
import scenet.core as core_module
from scenet.core import (
    CORE_FORMAT_VERSION,
    CoreMannequin,
    CoreParts,
    PanelCore,
    PartCapsule,
    PartDisc,
    PartPolygon,
)
from scenet.emit import geometry
from scenet.emit.debug_svg import FEATURE, render_debug
from scenet.emit.marks import Circle, Mark, Polygon, Role, Segment, marks
from scenet.emit.pdf import render_pdf
from scenet.emit.pose import MISSING, render_pose
from scenet.emit.preview import render_pose_preview
from scenet.emit.svg import render, typeface_of
from scenet.errors import CoreSyntaxError
from scenet.ir import Palette
from scenet.schema import core_schema
from tests.cores import book_of
from tests.test_marks import _drawn, _painted

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "golden" / "core"
#: The panel's schema as format 2.0 published it.
EARLIER = ROOT / "scripts" / "schemas" / "core" / "2.0" / "panel.schema.json"

SOURCE = """\
cast:
  alice: {reference: alice, marks: [plewds]}
  bob: {reference: bob, facing: left}
staging:
  - alice left_of bob
"""

#: One of each shape, in an order a mannequin cannot say: a mass, a silhouette, a limb.
ITEMS: list[dict[str, Any]] = [
    {"shape": "disc", "centre": [300.0, 200.0], "radius": 60.0},
    {
        "shape": "polygon",
        "points": [[250.0, 120.0], [350.0, 120.0], [300.0, 180.0]],
        "fill": "#222222",
        "colour": "#11111b",
        "line": 1.5,
    },
    {
        "shape": "capsule",
        "start": [300.0, 260.0],
        "end": [300.0, 500.0],
        "width": 40.0,
        "fill": "#ffffff",
        "line": 6.0,
    },
]


def _payload() -> dict[str, Any]:
    return json.loads(scenet.compile_panel(SOURCE).core.to_json())


def _with_parts(items: list[dict[str, Any]] | None = None, **others: object) -> dict[str, Any]:
    """The panel with Alice drawn from parts, her face and emanata kept."""
    payload = _payload()
    drawing = payload["actors"][0]["drawing"]
    payload["actors"][0]["drawing"] = {
        "kind": "parts",
        "items": ITEMS if items is None else items,
        "face_marks": drawing["face_marks"],
        "emanata": drawing["emanata"],
        **others,
    }
    return payload


def _read(payload: dict[str, Any]) -> PanelCore:
    return PanelCore.from_json(json.dumps(payload))


def _text(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _refusal(payload: dict[str, Any]) -> str:
    with pytest.raises(CoreSyntaxError) as caught:
        _read(payload)
    return str(caught.value)


def _group(svg: str, actor: str = "alice") -> list[str]:
    """The lines an actor's group holds in an SVG."""
    found = re.search(rf'<g id="actor-{actor}"[^>]*>\n(.*?)\n    </g>', svg, re.DOTALL)
    assert found is not None
    return [line.strip() for line in found[1].splitlines()]


def _figure(core: PanelCore) -> list[Mark]:
    """What Alice's own shapes are painted as, without her face and emanata."""
    drawing = core.actors[0].drawing
    assert isinstance(drawing, CoreParts)
    after = len(drawing.face_marks) + len(drawing.emanata)
    drawn = [mark for mark in marks(core, typeface_of(core)) if mark.owner == "actor-alice"]
    return drawn[: len(drawn) - after]


def _as_parts(core: PanelCore) -> PanelCore:
    """The same panel, each mannequin said as the parts it is made of."""

    def said(drawing: CoreMannequin | CoreParts | None) -> CoreParts:
        assert isinstance(drawing, CoreMannequin)
        limbs = [
            PartCapsule(shape="capsule", start=c.start, end=c.end, width=c.width)
            for c in drawing.capsules
        ]
        masses = [PartDisc(shape="disc", centre=b.centre, radius=b.radius) for b in drawing.blobs]
        return CoreParts(
            kind="parts",
            items=(*limbs, *masses),
            face_marks=drawing.face_marks,
            emanata=drawing.emanata,
        )

    actors = tuple(
        actor.model_copy(update={"drawing": said(actor.drawing)}) for actor in core.actors
    )
    return core.model_copy(update={"actors": actors})


class TestReading:
    def test_the_format_is_two_point_one(self):
        assert CORE_FORMAT_VERSION == "2.1"

    def test_a_drawing_of_parts_reads_and_writes_back_byte_for_byte(self):
        payload = _with_parts()
        core = _read(payload)
        assert core.to_json() == _text(payload)
        drawing = core.actors[0].drawing
        assert isinstance(drawing, CoreParts)
        assert [type(item) for item in drawing.items] == [PartDisc, PartPolygon, PartCapsule]

    def test_the_schema_accepts_it(self):
        assert Draft202012Validator(core_schema()).is_valid(_with_parts())

    def test_a_fill_and_a_line_left_out_are_a_figures(self):
        """So a part that says neither is drawn as a mannequin's is."""
        (part,) = _read_items([{"shape": "disc", "centre": [1.0, 2.0], "radius": 3.0}])
        assert (part.fill, part.colour, part.line) == (
            geometry.FILL_FIGURE,
            "",
            geometry.FIGURE_STROKE_WIDTH,
        )

    def test_a_part_at_its_defaults_is_written_without_them(self):
        core = _read(_with_parts([{**ITEMS[0], "fill": "#e8e6e1", "colour": "", "line": 3.0}]))
        written = json.loads(core.to_json())["actors"][0]["drawing"]["items"]
        assert written == [ITEMS[0]]

    def test_it_is_not_a_mannequin(self):
        core = _read(_with_parts())
        assert core.actors[0].mannequin is None
        assert core.actors[1].mannequin == core.actors[1].drawing

    def test_a_drawing_that_names_no_kind_is_a_mannequin(self):
        payload = _payload()
        del payload["actors"][0]["drawing"]["kind"]
        assert _read(payload).to_json() == _text(_payload())

    def test_parts_built_in_python_read_back_as_they_were(self):
        core = _as_parts(_read(_payload()))
        assert PanelCore.from_json(core.to_json()) == core

    def test_a_document_of_the_version_before_reads_and_is_written_as_this_one(self):
        payload = _payload()
        payload["format_version"] = "2.0"
        payload["$schema"] = payload["$schema"].replace("/2.1/", "/2.0/")
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            core = _read(payload)
        assert core.to_json() == _text(_payload())

    def test_what_this_version_added_reads_in_a_document_marked_with_the_one_before(self):
        """A reader checks a document against its own version; its schema, against the one named."""
        payload = _with_parts()
        payload["actors"][0]["body_plan"] = "quadruped"
        marked = {
            **payload,
            "format_version": "2.0",
            "$schema": payload["$schema"].replace("/2.1/", "/2.0/"),
        }
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            core = _read(marked)
        assert isinstance(core.actors[0].drawing, CoreParts)
        assert core.to_json() == _text(payload)
        earlier = Draft202012Validator(json.loads(EARLIER.read_text(encoding="utf-8")))
        refused = {".".join(map(str, error.absolute_path)) for error in earlier.iter_errors(marked)}
        assert refused == {"actors.0", "actors.0.drawing"}


def _read_items(items: list[dict[str, Any]]) -> tuple[Any, ...]:
    drawing = _read(_with_parts(items)).actors[0].drawing
    assert isinstance(drawing, CoreParts)
    return drawing.items


class TestAReaderThatDoesNotKnowIt:
    """What a Scenet of format 2.0 does with a document of 2.1: a minor adds, and says so."""

    @pytest.fixture(autouse=True)
    def _of_two_point_nought(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(core_module, "KNOWN_DRAWINGS", frozenset({"mannequin"}))
        monkeypatch.setattr(core_module, "CORE_FORMAT_MINOR", 0)

    def test_parts_are_left_out_and_named(self):
        with pytest.warns(UserWarning, match="newer Scenet") as caught:
            core = _read(_with_parts())
        assert len(caught) == 1
        assert 'It names a drawing of kind "parts", which' in str(caught[0].message)
        assert core.actors[0].drawing is None
        assert core.actors[0].hull == _read(_payload()).actors[0].hull
        assert 'id="actor-alice"' not in render(core)

    def test_a_mannequin_reads_with_nothing_to_say(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert _read(_payload()).to_json() == _text(_payload())


class TestAKindANewerMinorAdds:
    def test_a_kind_neither_has_is_still_left_out(self):
        payload = _with_parts()
        payload["format_version"] = "2.2"
        payload["actors"][1]["drawing"] = {"kind": "paper_doll"}
        with pytest.warns(UserWarning, match='a drawing of kind "paper_doll"'):
            core = _read(payload)
        assert isinstance(core.actors[0].drawing, CoreParts)
        assert core.actors[1].drawing is None

    def test_a_key_it_adds_to_a_part_is_left_out_and_named(self):
        payload = _with_parts([{**ITEMS[0], "hatching": 3}])
        payload["format_version"] = "2.2"
        with pytest.warns(UserWarning, match=r"PartDisc\.hatching"):
            core = _read(payload)
        assert core.to_json() == _text(_with_parts([ITEMS[0]]))

    def test_a_shape_is_refused_whichever_minor_names_it(self):
        """A kind can be left out whole; a figure with one shape missing is another figure.

        So a newer minor adds no shape inside `parts`, and one it names is a typo there too.
        """
        payload = _with_parts([ITEMS[1], {**ITEMS[0], "shape": "ellipse"}])
        payload["format_version"] = "2.2"
        assert _refusal(payload) == (
            'invalid Panel Core:\n  at actors.0.drawing.items.1: "shape" is "ellipse", '
            'and the format has "capsule" or "disc" or "polygon" here'
        )


#: Edits of a drawing's first part, or of the drawing: each refused by the reader and the schema.
REFUSED: list[tuple[str, dict[str, Any]]] = [
    ("no shape", {"centre": [1.0, 1.0], "radius": 2.0}),
    ("another shape", {"shape": "ellipse", "centre": [1.0, 1.0], "radius": 2.0}),
    ("a shape of another's keys", {"shape": "capsule", "centre": [1.0, 1.0], "radius": 2.0}),
    ("two points", {"shape": "polygon", "points": [[0.0, 0.0], [1.0, 1.0]]}),
    ("a line below nothing", {**ITEMS[0], "line": -0.5}),
    ("a radius below nothing", {**ITEMS[0], "radius": -1.0}),
    ("a width below nothing", {**ITEMS[2], "width": -1.0}),
    ("a fill that is no colour", {**ITEMS[0], "fill": 'x" onload="alert(1)'}),
    ("no fill at all", {**ITEMS[0], "fill": "none"}),
    ("a twin that is no colour", {**ITEMS[1], "colour": "red"}),
    ("a key it has not", {**ITEMS[0], "filled": True}),
]


class TestRefusing:
    @pytest.mark.parametrize("part", [part for _, part in REFUSED], ids=[why for why, _ in REFUSED])
    def test_a_part_that_is_not_one_is_refused_where_it_is(self, part: dict[str, Any]):
        payload = _with_parts([ITEMS[1], part])
        assert "at actors.0.drawing.items.1" in _refusal(payload)
        assert not Draft202012Validator(core_schema()).is_valid(payload)

    def test_a_mannequins_keys_are_not_a_drawing_of_partss(self):
        payload = _with_parts(capsules=[])
        assert "at actors.0.drawing.capsules" in _refusal(payload)
        assert not Draft202012Validator(core_schema()).is_valid(payload)

    def test_parts_without_their_kind_are_not_taken_for_them(self):
        """Without a `kind` a drawing is a mannequin, which has no `items`."""
        payload = _with_parts()
        del payload["actors"][0]["drawing"]["kind"]
        assert "at actors.0.drawing.items" in _refusal(payload)
        assert not Draft202012Validator(core_schema()).is_valid(payload)

    def test_what_is_wrong_in_a_mannequin_is_said_of_a_mannequin_alone(self):
        payload = _payload()
        payload["actors"][0]["drawing"]["face_marks"][0]["id"] = "a b"
        message = _refusal(payload)
        assert message.count("\n  at ") == 1
        assert "at actors.0.drawing.face_marks.0." in message


class TestTheSvg:
    def test_parts_are_drawn_in_the_order_they_are_listed(self):
        assert _group(render(_read(_with_parts())))[:4] == [
            '<circle cx="300" cy="200" r="60" fill="#e8e6e1" stroke="#111111" stroke-width="3"/>',
            '<polygon points="250,120 350,120 300,180" fill="#11111b" stroke="#111111" '
            'stroke-width="1.5"/>',
            '<path d="M300 260 L300 500" fill="none" stroke="#111111" stroke-width="40"/>',
            '<path d="M300 260 L300 500" fill="none" stroke="#ffffff" stroke-width="28"/>',
        ]

    def test_a_part_with_no_line_is_its_fill_alone(self):
        """No ink is laid under it either: a limb with no line is one stroke, at its width."""
        core = _read(_with_parts([{**item, "line": 0} for item in ITEMS]))
        assert _group(render(core))[:3] == [
            '<circle cx="300" cy="200" r="60" fill="#e8e6e1" stroke="none"/>',
            '<polygon points="250,120 350,120 300,180" fill="#11111b" stroke="none"/>',
            '<path d="M300 260 L300 500" fill="none" stroke="#ffffff" stroke-width="40"/>',
        ]

    def test_the_face_and_the_emanata_go_over_the_parts(self):
        lines = _group(render(_read(_with_parts())))
        assert all('id="face-alice-' in line or 'id="emanata-alice-' in line for line in lines[4:])
        assert lines[4:] == _group(render(_read(_payload())))[-len(lines[4:]) :]

    @pytest.mark.parametrize(
        "name", ["01-two-characters", "11-poses.sit", "40-tinted-hours.midnight", "23-emanata"]
    )
    def test_a_mannequin_said_as_parts_draws_the_same_bytes(self, name: str):
        paths = sorted(GOLDEN.glob(f"{name}*.core.json"))
        assert paths
        for path in paths:
            core = PanelCore.from_json(path.read_text(encoding="utf-8"))
            again = _as_parts(core)
            assert render(again) == render(core)
            assert render_debug(again) == render_debug(core)
            assert marks(again, typeface_of(again)) == marks(core, typeface_of(core))


class TestTheMarks:
    @pytest.mark.parametrize("line", [None, 0.0], ids=["lines", "no lines"])
    def test_they_are_what_the_svg_paints_in_order(self, line: float | None):
        items = ITEMS if line is None else [{**item, "line": line} for item in ITEMS]
        core = _read(_with_parts(items))
        assert _drawn(core, typeface_of(core)) == _painted(render(core, aria=False))

    def test_each_shape_is_where_the_core_puts_it(self):
        disc, polygon, under, over = _figure(_read(_with_parts()))
        assert disc.shape == Circle(300.0, 200.0, 60.0)
        assert polygon.shape == Polygon(((250.0, 120.0), (350.0, 120.0), (300.0, 180.0)))
        assert under.shape == over.shape == Segment((300.0, 260.0), (300.0, 500.0))

    @pytest.mark.parametrize(
        ("fill", "colour", "role"),
        [
            ("#111111", "", Role.SOLID),
            ("#ffffff", "", Role.PAPER),
            ("#8a8a8a", "", Role.TONE),
            ("#111111", "#11111b", Role.TONE),
            ("#ffffff", "#ddf2ff", Role.TONE),
        ],
    )
    def test_what_a_fill_is_printed_as(self, fill: str, colour: str, role: Role):
        """Ink is a solid that knocks out what it covers, and paper prints nothing.

        A colour is neither, whatever its grey: it prints its own twin.
        """
        for item in ITEMS:
            drawn = _figure(_read(_with_parts([{**item, "fill": fill, "colour": colour}])))[-1]
            paint = drawn.stroke if isinstance(drawn.shape, Segment) else drawn.fill
            assert paint is not None
            assert (paint.colour, paint.role, paint.grey) == (colour or fill, role, fill)

    def test_it_prints(self):
        """The polygon's own ink is its colour's CMYK, painted and outlined in one operator."""
        core = _read(_with_parts([ITEMS[1]]))
        data = render_pdf(book_of((), {"panel": core}))
        assert data != render_pdf(book_of((), {"panel": core.as_mono()}))
        assert data == render_pdf(book_of((), {"panel": core}))


class TestInMono:
    def _tinted(self) -> PanelCore:
        return _read(_with_parts() | {"palette": "tinted"})

    def test_every_part_loses_its_colour_and_keeps_its_grey(self):
        grey = [{k: v for k, v in item.items() if k != "colour"} for item in ITEMS]
        assert self._tinted().as_mono() == _read(_with_parts(grey))
        assert self._tinted().as_mono().palette is Palette.MONO

    def test_drawn_in_mono_it_is_the_mono_panel_byte_for_byte(self):
        grey = [{k: v for k, v in item.items() if k != "colour"} for item in ITEMS]
        svg = render(self._tinted(), mono=True)
        assert svg == render(_read(_with_parts(grey)))
        assert "#11111b" in render(self._tinted())
        assert "#11111b" not in svg

    def test_an_actor_drawn_any_other_way_is_as_it_was(self):
        core = self._tinted()
        assert core.as_mono().actors[1] == core.actors[1]
        payload = _payload()
        del payload["actors"][0]["drawing"]
        contract = _read(payload)
        assert contract.as_mono() == contract


class TestTheDebugOverlay:
    def test_a_face_over_parts_has_its_features_marked(self):
        core = _read(_with_parts())
        drawing = core.actors[0].drawing
        assert drawing is not None
        assert drawing.face_marks
        assert render_debug(core) == render_debug(_read(_payload()))
        assert f'fill="{FEATURE}"' in render_debug(core)


class TestTheBodyPlan:
    def _quadruped(self, plan: str = "quadruped") -> PanelCore:
        payload = _payload()
        payload["actors"][0]["body_plan"] = plan
        return _read(payload)

    def test_a_human_is_not_said_to_be_one(self):
        assert _read(_payload()).actors[0].body_plan == "human"
        assert "body_plan" not in _payload()["actors"][0]
        assert "body_plan" not in json.loads(self._quadruped("human").to_json())["actors"][0]

    def test_a_quadruped_is_and_reads_back(self):
        core = self._quadruped()
        assert json.loads(core.to_json())["actors"][0]["body_plan"] == "quadruped"
        assert PanelCore.from_json(core.to_json()) == core

    def test_a_plan_this_does_not_know_still_reads_and_draws(self):
        """A plan is a name the language knows, like a pose: a newer Scenet may add one."""
        assert render(self._quadruped("bird")) == render(_read(_payload()))

    def test_the_schema_offers_the_plans_there_are(self):
        said = core_schema()["$defs"]["CoreActor"]["properties"]["body_plan"]
        assert said["examples"] == ["human", "quadruped"]
        assert said["default"] == "human"

    @pytest.mark.parametrize("plan", ["quadruped", "bird"])
    def test_openpose_has_no_body_that_is_not_human(self, plan: str):
        """COCO-18 is a person's skeleton: a dog's hind leg is not a person's left hip."""
        whole = json.loads(render_pose(_read(_payload())))["people"]
        people = json.loads(render_pose(self._quadruped(plan)))["people"]
        assert people[0]["pose_keypoints_2d"] == [*MISSING] * 18
        assert people[1] == whole[1]
        assert any(whole[0]["pose_keypoints_2d"])

    def test_its_pose_preview_draws_no_skeleton_for_it(self):
        svg = render_pose_preview(self._quadruped())
        assert svg.count("<circle") < render_pose_preview(_read(_payload())).count("<circle")
