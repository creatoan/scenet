"""Parts of a puppet beyond bones and blobs: shapes, and each part's fill and line (#462).

A `shape` is a closed outline at a joint: hair, an ear, the hem of a coat. It poses, mirrors
and scales with its joint, and the solver sees its points in the hull and nothing of what it
is filled with. A puppet that uses none of this compiles to the bytes it always did.
"""

import ast
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from pydantic import ValidationError

import scenet
from scenet.assets.contract import (
    BlobPart,
    BonePart,
    Fill,
    LineWeight,
    PuppetSpec,
    ShapePart,
    _kind_of_part,
    default_library,
    load_puppet_file,
)
from scenet.assets.kinematics import SAMPLES_PER_CORNER, resolve
from scenet.assets.paint import GREYS, LINES
from scenet.core import CoreActor, CoreParts, PartCapsule, PartDisc, PartPolygon
from scenet.diagnostics import diagnose_source
from scenet.emit.geometry import FIGURE_STROKE_WIDTH, FILL_FIGURE, STROKE
from scenet.emit.marks import PAPER
from scenet.emit.pose import MISSING, keypoints
from scenet.geom import Point
from scenet.limits import PUPPET_PARTS, SHAPE_POINTS, SHAPE_POINTS_PER_PUPPET
from scenet.safe_yaml import load
from scenet.schema import puppet_schema
from tests.puppets import KID, KID_PATH

ROOT = Path(__file__).resolve().parents[1]
HEAD = "  - {at: head, radius: 50}\n"
HAIR = "  - {at: head, points: [[-60, 0], [60, 0], [0, -90]], fill: dark, line: thin}\n"
TRIANGLE = [[-60, 0], [60, 0], [0, -90]]
PANEL = f"cast: {{kid: {{reference: {KID_PATH}}}}}\n"


def _kid(*parts: str, old: str = HEAD) -> str:
    """The kid's file with these parts in place of its head, or after it."""
    assert old in KID
    return KID.replace(old, "".join(parts))


def _flat(points: Iterable[Point]) -> list[float]:
    return [value for point in points for value in (point.x, point.y)]


def _spec(text: str) -> PuppetSpec:
    return PuppetSpec.model_validate(load(text))


def _with(*parts: dict[str, Any], base: str = "alice") -> PuppetSpec:
    """A shipped puppet with these parts after its own."""
    spec = default_library().get(base).model_dump(by_alias=True)
    return PuppetSpec.model_validate({**spec, "parts": [*spec["parts"], *parts]})


def _actor(text: str, document: str = PANEL) -> CoreActor:
    core = scenet.compile(document, base={KID_PATH: text.encode()}).core.panels[0].core
    return core.actors[0]


def _drawn(text: str, document: str = PANEL) -> CoreParts:
    drawing = _actor(text, document).drawing
    assert isinstance(drawing, CoreParts)
    return drawing


class TestAPartIsTheKindItIsWrittenAs:
    def test_a_shape_is_known_by_its_points(self):
        part = _spec(_kid(HEAD, HAIR)).parts[-1]
        assert isinstance(part, ShapePart)
        assert part.points == ((-60.0, 0.0), (60.0, 0.0), (0.0, -90.0))
        assert (part.smooth, part.offset) == (False, (0.0, 0.0))

    def test_a_part_that_says_neither_is_filled_and_lined_as_it_always_was(self):
        for part in _spec(KID).parts:
            assert (part.fill, part.line) == (Fill.FIGURE, LineWeight.REGULAR)

    @pytest.mark.parametrize(
        "part",
        [
            {"at": "head", "radius": 50, "points": TRIANGLE},
            {"from": "neck", "to": "root", "width": 9, "points": TRIANGLE},
            {"points": TRIANGLE},
        ],
        ids=["blob-and-shape", "bone-and-shape", "no-joint"],
    )
    def test_one_that_is_not_one_of_the_three_is_one_error(self, part: dict[str, Any]):
        with pytest.raises(ValidationError) as caught:
            _with(part)
        ((loc, said),) = [(error["loc"], error["msg"]) for error in caught.value.errors()]
        assert loc[0] == "parts"
        assert len(loc) == 2
        assert said == (
            "a part is a bone, with `from`, `to` and `width`; a blob, with `at` and `radius`; "
            "or a shape, with `at` and `points`; this one is not exactly one of the three"
        )

    @pytest.mark.parametrize(
        ("part", "key"),
        [
            ({"at": "head", "points": TRIANGLE[:2]}, "points"),
            ({"at": "head", "points": TRIANGLE, "smooth": "yes"}, "smooth"),
            ({"at": "head", "points": TRIANGLE, "fill": "#222222"}, "fill"),
            ({"at": "head", "points": TRIANGLE, "line": 3}, "line"),
            ({"at": "head", "points": TRIANGLE, "radious": 3}, "radious"),
            ({"at": "head", "points": [[0, 0]] * (SHAPE_POINTS + 1)}, "points"),
        ],
        ids=["two-points", "smooth-text", "a-hex", "a-number", "misspelt", "too-many-points"],
    )
    def test_a_fault_in_a_shape_is_one_error_at_its_key(self, part: dict[str, Any], key: str):
        with pytest.raises(ValidationError) as caught:
            _with(part)
        (error,) = caught.value.errors()
        assert error["loc"][-1] == key

    def test_a_shape_at_a_joint_nobody_declared(self):
        text = _kid(HEAD, HAIR.replace("at: head", "at: hed"))
        with pytest.raises(scenet.ScenetError, match="references unknown joint 'hed'"):
            load_puppet_file(KID_PATH, {KID_PATH: text.encode()}, loc=("cast",))

    def test_a_joint_named_shape_keeps_its_name_in_a_fault(self):
        text = KID.replace(
            "  knee_l: {parent: hip_l,", "  shape: {parnt: root}\n  knee_l: {parent: hip_l,"
        )
        with pytest.raises(scenet.ScenetError) as caught:
            load_puppet_file(KID_PATH, {KID_PATH: text.encode()}, loc=("cast",))
        assert getattr(caught.value, "inner", None) == ("joints", "shape", "parnt")

    @pytest.mark.parametrize(
        ("value", "kind"),
        [
            ({"from": "a"}, "bone"),
            ({"to": "a"}, "bone"),
            ({"from_joint": "a"}, "bone"),
            ({"to_joint": "a"}, "bone"),
            ({"at": "a"}, "blob"),
            ({"at": "a", "radius": 1}, "blob"),
            ({"at": "a", "points": []}, "shape"),
            ({"at": "a", "points": [], "radius": 1}, None),
            ({"from": "a", "points": []}, None),
            ({"from": "a", "at": "a"}, None),
            ({"points": []}, None),
            ({"radius": 1}, None),
            ({}, None),
            ("at", None),
            (["from", "to"], None),
            (BlobPart(at="head", radius=9.0), "blob"),
            (ShapePart(at="head", points=((0.0, 0.0), (9.0, 0.0), (0.0, 9.0))), "shape"),
            (default_library().get("alice").parts[0], "bone"),
        ],
        ids=[
            "from", "to", "from-joint", "to-joint", "at", "radius", "points", "points-and-radius",
            "bone-with-points", "bone-with-at", "points-alone", "radius-alone", "empty", "text",
            "list", "a-blob", "a-shape", "a-bone",
        ],
    )  # fmt: skip
    def test_its_keys_say_its_kind(self, value: object, kind: str | None):
        assert _kind_of_part(value) == kind


class TestHowManyThereMayBe:
    """A puppet file is small and what it draws need not be, so both counts are bounded."""

    BLOB = "  - {at: head, radius: 5}\n"

    def _said(self, text: str) -> tuple[str, tuple[str | int, ...]]:
        with pytest.raises(scenet.ScenetError) as caught:
            load_puppet_file(KID_PATH, {KID_PATH: text.encode()}, loc=("cast",))
        inner = getattr(caught.value, "inner", None)
        assert inner is not None
        return str(caught.value), inner

    def _parts(self, count: int) -> str:
        return _kid(HEAD, self.BLOB * (count - len(_spec(KID).parts)))

    def _points(self, count: int) -> str:
        points = ", ".join(f"[{index}, {index % 7}]" for index in range(count))
        return _kid(HEAD, f"  - {{at: head, points: [{points}]}}\n")

    def test_as_many_as_the_limit(self):
        assert (PUPPET_PARTS, SHAPE_POINTS) == (200, 200)
        assert len(_spec(self._parts(200)).parts) == 200
        part = _spec(self._points(200)).parts[-1]
        assert isinstance(part, ShapePart)
        assert len(part.points) == 200

    def test_one_part_more_is_refused_with_the_count_and_the_limit(self):
        said, where = self._said(self._parts(201))
        assert said.endswith("parts: a puppet has at most 200 parts in Scenet, and this one 201")
        assert where == ("parts",)

    def test_one_point_more_is_refused_with_the_count_and_the_limit(self):
        said, where = self._said(self._points(201))
        assert "a shape has at most 200 points in Scenet, and this one 201" in said
        assert where == ("parts", len(_spec(KID).parts), "points")

    def _shapes(self, *counts: int) -> str:
        """The kid with a shape of each of these many points."""
        lines = (
            f"  - {{at: head, points: [{', '.join(f'[{i}, {i % 7}]' for i in range(count))}]}}\n"
            for count in counts
        )
        return _kid(HEAD, *lines)

    def test_as_many_points_in_all_as_the_limit(self):
        assert SHAPE_POINTS_PER_PUPPET == 2000
        parts = _spec(self._shapes(*[200] * 10)).parts
        assert sum(len(part.points) for part in parts if isinstance(part, ShapePart)) == 2000

    def test_one_more_in_all_is_refused_with_the_count_and_the_limit(self):
        """Ten full shapes and a triangle, less two points: no shape is past its own limit."""
        said, where = self._said(self._shapes(*[200] * 9, 198, 3))
        assert said.endswith(
            "parts: the shapes of a puppet have at most 2000 points in all in Scenet, "
            "and these 2001"
        )
        assert where == ("parts",)

    def test_a_check_of_the_document_reports_it_as_the_files_fault(self):
        for text in (self._parts(201), self._points(201), self._shapes(*[200] * 10, 3)):
            (found,) = diagnose_source(PANEL, base={KID_PATH: text.encode()})
            assert found.rule == "puppet-file"
            assert " in Scenet, and th" in found.message

    def test_no_fault_of_a_puppet_file_says_it_is_a_value_error(self):
        """What a validator raises, pydantic says with those two words before it."""
        said, where = self._said(_kid(HEAD.replace("at: head", "at: ' '")))
        assert "Value error" not in said
        assert where[-1] == "at"

    def test_it_is_said_once_and_of_nothing_inside(self):
        """Counted before anything is read, so 500 wrong parts are one error and not 500."""
        with pytest.raises(ValidationError) as caught:
            _with(*[{"at": "head", "radius": "wide"}] * 500)
        (error,) = caught.value.errors()
        have = len(default_library().get("alice").parts)
        assert error["msg"] == (
            f"a puppet has at most 200 parts in Scenet, and this one {have + 500}"
        )

    @pytest.mark.parametrize("value", [3, "many", None, {"at": "head"}])
    def test_what_is_not_a_list_is_refused_as_that(self, value: object):
        spec = default_library().get("alice").model_dump(by_alias=True)
        with pytest.raises(ValidationError, match="valid tuple"):
            PuppetSpec.model_validate({**spec, "parts": value})


class TestPosing:
    ORIGIN = Point(500.0, 500.0)

    def test_a_smooth_corner_is_eight_points(self):
        """In what is drawn, so another number would move every smooth outline there is."""
        assert SAMPLES_PER_CORNER == 8

    def _shape(self, *, right: bool = True, scale: float = 1.0, **part: Any) -> tuple[Point, ...]:
        spec = _with({"at": "head", "points": TRIANGLE, **part})
        posed = resolve(spec, pose="pointing", facing_right=right, scale=scale, origin=self.ORIGIN)
        return posed.shapes[-1].points

    def test_its_corners_ride_its_joint(self):
        head = resolve(
            default_library().get("alice"),
            pose="pointing",
            facing_right=True,
            scale=2.0,
            origin=self.ORIGIN,
        ).joints["head"]
        points = self._shape(scale=2.0, offset=[10, 5])
        assert _flat(points) == pytest.approx(
            [v for x, y in TRIANGLE for v in (head.x + 2 * (x + 10), head.y + 2 * (y + 5))]
        )

    @pytest.mark.parametrize("smooth", [False, True])
    def test_a_mirrored_figure_is_the_exact_reflection(self, smooth: bool):
        right, left = self._shape(smooth=smooth), self._shape(smooth=smooth, right=False)
        reflected = [Point(2 * self.ORIGIN.x - p.x, p.y) for p in left]
        assert _flat(reflected) == pytest.approx(_flat(right), abs=1e-9)

    def test_a_smooth_outline_passes_through_the_middle_of_each_side(self):
        sharp, smooth = self._shape(), self._shape(smooth=True)
        assert len(smooth) == SAMPLES_PER_CORNER * len(TRIANGLE)
        for index, corner in enumerate(sharp):
            before = sharp[index - 1]
            start = smooth[index * SAMPLES_PER_CORNER]
            assert (start.x, start.y) == pytest.approx(
                ((before.x + corner.x) / 2, (before.y + corner.y) / 2)
            )

    def test_a_smooth_corner_is_cut_halfway(self):
        """The curve at a corner is a quadratic: halfway along, half the way to the corner."""
        sharp, smooth = self._shape(), self._shape(smooth=True)
        before, corner, after = sharp[0], sharp[1], sharp[2]
        middle = smooth[SAMPLES_PER_CORNER + SAMPLES_PER_CORNER // 2]
        assert (middle.x, middle.y) == pytest.approx(
            (
                (before.x + 6 * corner.x + after.x) / 8,
                (before.y + 6 * corner.y + after.y) / 8,
            )
        )

    def test_every_point_of_a_smooth_outline_is_on_its_corners_parabola(self):
        """Drawn another way, halving towards the corner: a line slid along two sides."""
        offset = (30.0, -20.0)
        sharp = self._shape(offset=offset)
        smooth = self._shape(smooth=True, offset=offset)

        def along(one: Point, two: Point, t: float) -> Point:
            return Point(one.x + (two.x - one.x) * t, one.y + (two.y - one.y) * t)

        expected = []
        for index, corner in enumerate(sharp):
            start = along(sharp[index - 1], corner, 0.5)
            end = along(corner, sharp[(index + 1) % len(sharp)], 0.5)
            for step in range(SAMPLES_PER_CORNER):
                t = step / SAMPLES_PER_CORNER
                expected.append(along(along(start, corner, t), along(corner, end, t), t))
        assert _flat(smooth) == pytest.approx(_flat(expected), abs=1e-9)

    def test_the_outline_around_it_is_the_same_whatever_order_its_parts_are_in(self):
        """Each kind of part is looked for among them all, not up to the first of another."""
        spec = _with({"at": "wrist_l", "points": [[-300, 0], [0, 300], [300, 0]]})
        parts = spec.parts

        def around(ordered: tuple[Any, ...]) -> list[float]:
            posed = resolve(
                spec.model_copy(update={"parts": ordered}),
                pose="pointing",
                facing_right=True,
                scale=1.0,
                origin=self.ORIGIN,
            )
            return _flat(posed.hull)

        whole = around(parts)
        assert around(parts[::-1]) == whole
        for kind in (BonePart, BlobPart, ShapePart):
            first = tuple(part for part in parts if isinstance(part, kind))
            rest = tuple(part for part in parts if not isinstance(part, kind))
            assert around((*first, *rest)) == whole
            assert around((*rest, *first)) == whole
            assert around(rest) != whole

    def test_its_parts_are_kept_in_order_and_told_by_kind(self):
        spec = _with({"at": "head", "points": TRIANGLE}, {"at": "head", "radius": 5})
        posed = resolve(spec, pose="pointing", facing_right=True, scale=2.0, origin=self.ORIGIN)
        assert posed.parts[-2:] == (posed.shapes[0], posed.blobs[-1])
        assert (*posed.capsules, *posed.blobs[:-1], *posed.shapes, posed.blobs[-1]) == posed.parts
        assert posed.blobs[-1].radius == 10.0


# A module function: as a method, mutmut's clean run fails Hypothesis' `differing_executors`.
@given(
    points=st.lists(
        st.tuples(st.integers(-300, 300), st.integers(-300, 300)), min_size=3, max_size=8
    ),
    smooth=st.booleans(),
    right=st.booleans(),
    pose=st.sampled_from(["standing_neutral", "arms_crossed", "hands_on_hips", "pointing"]),
    joint=st.sampled_from(["head", "wrist_l", "knee_r"]),
)
def test_the_hull_holds_every_point_that_is_drawn(
    points: list[tuple[int, int]], smooth: bool, right: bool, pose: str, joint: str
):
    spec = _with({"at": joint, "points": [list(p) for p in points], "smooth": smooth})
    posed = resolve(spec, pose=pose, facing_right=right, scale=0.7, origin=Point(500.0, 500.0))
    hull = posed.hull
    for point in posed.shapes[-1].points:
        for one, two in zip(hull, (*hull[1:], hull[0]), strict=True):
            turn = (two.x - one.x) * (point.y - one.y) - (two.y - one.y) * (point.x - one.x)
            assert turn >= -1e-6 * max(1.0, abs(two.x - one.x) + abs(two.y - one.y))


class TestTheSolverSeesNoPaint:
    def test_fill_and_line_move_nothing(self):
        plain = _actor(_kid(HEAD, HAIR.replace(", fill: dark, line: thin", "")))
        painted = _actor(_kid(HEAD, HAIR))
        assert plain.drawing != painted.drawing
        assert plain.model_copy(update={"drawing": None}) == painted.model_copy(
            update={"drawing": None}
        )

    def test_no_module_of_the_solver_imports_a_part_or_its_paint(self):
        named = {"BonePart", "BlobPart", "ShapePart", "Part", "Fill", "Hue", "LineWeight"}
        for path in sorted((ROOT / "src" / "scenet" / "solve").glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom):
                    assert node.module != "scenet.assets.paint", path.name
                    assert not named & {alias.name for alias in node.names}, path.name


class TestWhatIsWritten:
    def test_the_parts_in_the_order_they_are_declared(self):
        """Hair behind the head, then a fringe over it: what a mannequin cannot say."""
        drawing = _drawn(_kid(HAIR, HEAD, HAIR.replace("dark", "ink")))
        behind, head, fringe = drawing.items[-3:]
        assert isinstance(behind, PartPolygon)
        assert isinstance(head, PartDisc)
        assert isinstance(fringe, PartPolygon)
        assert (behind.fill, behind.line) == (GREYS[Fill.DARK], LINES[LineWeight.THIN])
        assert (head.fill, head.line) == (FILL_FIGURE, FIGURE_STROKE_WIDTH)
        assert fringe.fill == STROKE
        assert all(isinstance(limb, PartCapsule) for limb in drawing.items[:-3])

    @pytest.mark.parametrize("line", LineWeight)
    @pytest.mark.parametrize(
        ("part", "item"),
        [
            ("from: neck, to: root, width: 9", PartCapsule),
            ("at: head, radius: 9", PartDisc),
            ("at: head, points: [[0, 0], [9, 0], [0, 9]]", PartPolygon),
        ],
        ids=["bone", "blob", "shape"],
    )
    def test_every_kind_of_part_has_the_line_it_names(
        self, part: str, item: type, line: LineWeight
    ):
        text = _kid(HEAD, f"  - {{{part}, fill: mid, line: {line.value}}}\n")
        drawn = _drawn(text).items[-1]
        assert isinstance(drawn, item)
        assert (drawn.fill, drawn.line) == (GREYS[Fill.MID], LINES[line])

    def test_a_shapes_points_are_the_posed_ones_in_order_and_rounded(self):
        shape = "  - {at: head, points: [[-3.337, 1], [40.123, 2.5], [7, 31.119], [-9, 12]]}\n"
        files = {KID_PATH: _kid(HEAD, shape).encode()}
        panel = scenet.compile(PANEL, base=files).panels
        (compiled,) = panel.values()
        assert compiled.trace is not None
        posed = compiled.trace.posed["kid"].shapes[0].points
        drawing = compiled.core.actors[0].drawing
        assert isinstance(drawing, CoreParts)
        drawn = drawing.items[-1]
        assert isinstance(drawn, PartPolygon)
        assert [tuple(point) for point in drawn.points] == [
            (round(point.x, 2), round(point.y, 2)) for point in posed
        ]
        assert _flat(posed) != [value for point in drawn.points for value in point]

    def test_a_limb_and_a_mass_are_where_a_mannequin_has_them(self):
        mannequin = _actor(KID).mannequin
        assert mannequin is not None
        items = _drawn(_kid(HEAD.replace("}", ", line: bold}"))).items
        limbs = [part for part in items if isinstance(part, PartCapsule)]
        masses = [part for part in items if isinstance(part, PartDisc)]
        assert [(p.start, p.end, p.width) for p in limbs] == [
            (c.start, c.end, c.width) for c in mannequin.capsules
        ]
        assert [(p.centre, p.radius) for p in masses] == [
            (b.centre, b.radius) for b in mannequin.blobs
        ]
        assert {(p.fill, p.line) for p in limbs} == {(FILL_FIGURE, FIGURE_STROKE_WIDTH)}

    def test_the_face_and_the_emanata_are_drawn_as_on_a_mannequin(self):
        document = f"cast: {{kid: {{reference: {KID_PATH}, marks: [plewds]}}}}\n"
        mannequin = _actor(KID, document).mannequin
        drawing = _drawn(_kid(HEAD.replace("}", ", line: bold}")), document)
        assert mannequin is not None
        assert (drawing.face_marks, drawing.emanata) == (mannequin.face_marks, mannequin.emanata)
        assert drawing.emanata

    @pytest.mark.parametrize(
        "text",
        [
            KID,
            _kid(HEAD.replace("}", ", fill: figure, line: regular}")),
            _kid(HEAD, HEAD.replace("50", "20")),
        ],
        ids=["as-it-was", "defaults-written-out", "two-blobs"],
    )
    def test_a_puppet_a_mannequin_can_say_is_still_one(self, text: str):
        assert _actor(text).mannequin is not None

    @pytest.mark.parametrize(
        "part",
        [
            HAIR,
            HEAD.replace("}", ", fill: light}"),
            HEAD.replace("}", ", line: none}"),
        ],
        ids=["shape", "fill", "line"],
    )
    def test_one_it_cannot_is_parts(self, part: str):
        assert _drawn(_kid(part)).items

    def test_a_blob_before_a_bone_is_parts(self):
        """A mannequin draws its limbs first, so only `parts` keeps a mass behind a limb."""
        bone = "  - {from: neck, to: root, width: 64}\n"
        items = _drawn(_kid(HEAD, bone, old=bone)).items
        assert isinstance(items[0], PartDisc)
        assert isinstance(items[1], PartCapsule)

    def test_mono_draws_the_grey(self):
        assert all(item.colour == "" for item in _drawn(_kid(HEAD, HAIR)).items)

    def test_it_renders_to_every_output(self):
        book = scenet.compile(PANEL, base={KID_PATH: _kid(HEAD, HAIR).encode()})
        assert f'fill="{GREYS[Fill.DARK]}"' in scenet.render(book.core.panels[0].core)
        assert scenet.render_pdf(book.core, resources=book.resources).startswith(b"%PDF")

    def test_a_mark_the_panel_crops_is_said_of_parts_too(self):
        document = (
            f"cast: {{kid: {{reference: {KID_PATH}, marks: [plewds]}}}}\n"
            "camera: {shot: extreme_close_up}\n"
        )

        def notes(text: str) -> list[str]:
            book = scenet.compile(document, base={KID_PATH: text.encode()})
            return [note.message for panel in book.panels.values() for note in panel.notes]

        assert notes(KID)
        assert notes(KID) == notes(_kid(HEAD.replace("}", ", line: thin}")))


class TestTheBodyPlan:
    def _rex(self) -> str:
        doc = (ROOT / "docs" / "reference" / "asset_contract.md").read_text(encoding="utf-8")
        return doc.split(":caption: rex.puppet.yaml\n\n")[1].split("```")[0]

    def test_a_quadruped_says_so_in_the_core_and_exports_no_persons_skeleton(self):
        files = {"rex.puppet.yaml": self._rex().encode()}
        core = scenet.compile("cast: {rex: {reference: rex.puppet.yaml}}", base=files)
        panel = core.core.panels[0].core
        assert panel.actors[0].body_plan == "quadruped"
        assert set(zip(*[iter(keypoints(panel, panel.actors[0]))] * 3, strict=True)) == {MISSING}

    def test_a_human_leaves_it_out(self):
        payload = json.loads(scenet.compile_panel("cast: {a: {reference: alice}}").core.to_json())
        assert "body_plan" not in payload["actors"][0]


class TestTheValuesAreTheEmitters:
    def test_figure_paper_and_ink_are_what_a_figure_is_drawn_with(self):
        assert (GREYS[Fill.FIGURE], GREYS[Fill.PAPER], GREYS[Fill.INK]) == (
            FILL_FIGURE,
            PAPER,
            STROKE,
        )
        assert LINES[LineWeight.REGULAR] == FIGURE_STROKE_WIDTH
        assert dict(LINES) == {
            LineWeight.NONE: 0.0,
            LineWeight.THIN: 1.5,
            LineWeight.REGULAR: 3.0,
            LineWeight.BOLD: 5.0,
        }

    def test_every_name_has_a_value_and_they_go_from_pale_to_dark(self):
        assert tuple(GREYS) == tuple(Fill)
        assert tuple(LINES) == tuple(LineWeight)
        values = [int(grey[1:3], 16) for grey in GREYS.values()]
        assert values == sorted(set(values), reverse=True)
        assert list(LINES.values()) == sorted(set(LINES.values()))


class TestTheSchema:
    def _faults(self, *parts: dict[str, Any]) -> bool:
        data = json.loads(json.dumps(load(KID)))
        data["parts"] = [*data["parts"], *parts]
        return bool(list(Draft202012Validator(puppet_schema()).iter_errors(data)))

    @pytest.mark.parametrize(
        ("part", "taken"),
        [
            ({"at": "head", "points": TRIANGLE}, True),
            ({"at": "head", "points": TRIANGLE, "smooth": True, "fill": "ink"}, True),
            ({"at": "head", "radius": 5, "fill": "mid", "line": "none"}, True),
            ({"from": "neck", "to": "root", "width": 5, "fill": "paper"}, True),
            ({"at": "head", "points": TRIANGLE[:2]}, False),
            ({"at": "head", "points": TRIANGLE, "radius": 5}, False),
            ({"at": "head", "points": TRIANGLE, "fill": "grey"}, False),
            ({"at": "head", "points": [[0, 0]] * (SHAPE_POINTS + 1)}, False),
        ],
        ids=[
            "shape", "smooth", "blob", "bone",
            "two-points", "both", "unknown-fill", "too-many",
        ],
    )  # fmt: skip
    def test_it_takes_what_the_model_takes(self, part: dict[str, Any], taken: bool):
        assert self._faults(part) is not taken
        if taken:
            _with(part)
        else:
            with pytest.raises(ValidationError):
                _with(part)


def test_parts_built_in_python_are_taken():
    parts = (
        BonePart.model_validate(
            {"from_joint": "neck", "to_joint": "root", "width": 9.0, "line": LineWeight.BOLD}
        ),
        BlobPart(at="head", radius=9.0, fill=Fill.MID),
        ShapePart(at="head", points=((0.0, 0.0), (9.0, 0.0), (0.0, 9.0)), smooth=True),
    )
    spec = default_library().get("alice").model_copy(update={"parts": parts})
    assert PuppetSpec.model_validate(spec.model_dump(by_alias=True)).parts == parts
