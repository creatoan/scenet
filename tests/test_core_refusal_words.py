"""What reading a Core says when it refuses one, word for word (#433, #345).

A refusal is the only thing a person editing a Core by hand has to go on, so its words are
part of the format: which document it was, where the fault is, what was found and what the
format has there. `tests/test_core_format.py` holds that each document is refused; these
hold what the refusal says.
"""

import json
import warnings
from typing import Any, ClassVar

import pytest

import scenet
import scenet.core as core_module
from scenet.core import DEEPEST, BookCore, PageCore, PanelCore
from scenet.errors import CoreSyntaxError
from tests.under_mutmut import counts_stack_frames

SOURCE = "cast: {alice: {reference: alice}}\nscript:\n  - say: {by: alice, text: Hello}\n"
BOOK = "cast: {a: {reference: alice}}\npages: [{tiers: [{panels: [one]}]}]\npanels: {one: {}}"


def _panel() -> dict[str, Any]:
    return json.loads(scenet.compile_panel(SOURCE).core.to_json())


def _page() -> dict[str, Any]:
    return json.loads(scenet.compile(BOOK).pages[0].to_json())


def _said(text: str, model: type[PanelCore] | type[PageCore] = PanelCore) -> str:
    """What reading `text` as `model` refuses with."""
    with pytest.raises(CoreSyntaxError) as caught:
        model.from_json(text)
    return str(caught.value)


def _without(payload: dict[str, Any], *keys: str) -> str:
    return json.dumps({key: value for key, value in payload.items() if key not in keys})


class TestWhatTheFormatHasHere:
    """A value of the wrong JSON type is named, quoted, and set against what the format has."""

    @pytest.mark.parametrize(
        ("value", "named"),
        [
            ({}, "an object"),
            ([], "an array"),
            ("s", "a string"),
            (True, "a boolean"),
            (None, "null"),
        ],
        ids=["an object", "an array", "a string", "a boolean", "null"],
    )
    def test_the_value_is_quoted_and_named_by_its_json_type(self, value: object, named: str):
        payload = _panel()
        payload["width"] = value
        assert _said(json.dumps(payload)) == (
            f"invalid Panel Core:\n  at width: {json.dumps(value)} is {named}, "
            "and the format has a number here"
        )

    def test_a_number_is_a_number(self):
        payload = _panel()
        payload["units"] = 5
        assert _said(json.dumps(payload)) == (
            'invalid Panel Core:\n  at units: 5 is a number, and the format has "0.1mm" here'
        )

    def test_a_value_the_format_has_three_types_for_names_each(self):
        payload = _panel()
        payload["balloons"][0]["label"] = [1]
        assert _said(json.dumps(payload)) == (
            "invalid Panel Core:\n  at balloons.0.label: [1] is an array, and the format "
            "has a string or a number or a boolean here"
        )

    def test_what_is_wrong_is_the_deepest_place_every_branch_agrees_on(self):
        """A value that fits no branch of a union is refused for the first branch, not the last.

        `label` is a string, a number, a boolean, or null: a list is none of them, and it is
        said to be wrong about the first, which is the one that names the type most
        authors meant.
        """
        payload = _panel()
        payload["description"] = {"a": 1}
        assert "the format has a string or a number or a boolean here" in _said(json.dumps(payload))

    @pytest.mark.parametrize(
        ("field", "value", "named", "wanted"),
        [
            ("actors", "x", "a string", "an array"),
            ("camera", 5, "a number", "an object"),
            ("fonts", [], "an array", "an object"),
        ],
        ids=["an array", "an object", "an object by name"],
    )
    def test_an_array_and_an_object_are_each_what_they_are(
        self, field: str, value: object, named: str, wanted: str
    ):
        payload = _panel()
        payload[field] = value
        assert _said(json.dumps(payload)) == (
            f"invalid Panel Core:\n  at {field}: {json.dumps(value)} is {named}, "
            f"and the format has {wanted} here"
        )

    def test_a_string_where_the_format_has_a_number_says_so_and_a_number_is_fine_as_a_float(self):
        payload = _panel()
        payload["height"] = "tall"
        assert _said(json.dumps(payload)).endswith(
            'at height: "tall" is a string, and the format has a number here'
        )

    def test_an_integer_may_be_written_as_a_float_with_no_fraction(self):
        payload = _panel()
        payload["balloons"][0]["order"] = 0.0
        assert PanelCore.from_json(json.dumps(payload)).balloons[0].order == 0

    def test_an_integer_is_not_a_fraction(self):
        payload = _panel()
        payload["balloons"][0]["order"] = 0.5
        assert _said(json.dumps(payload)) == (
            "invalid Panel Core:\n  at balloons.0.order: 0.5 is a number, "
            "and the format has an integer here"
        )

    def test_a_long_value_is_quoted_to_forty_characters_and_no_more(self):
        """Forty characters of JSON are quoted whole; one more is cut to 37 and three dots."""
        payload = _panel()
        whole = "x" * 38
        payload["format_version"] = whole
        assert f'"format_version" is "{whole}", and a version is' in _said(json.dumps(payload))
        payload["format_version"] = "x" * 39
        assert f'"format_version" is "{"x" * 36}..., and a version is' in _said(json.dumps(payload))
        payload["format_version"] = "x" * 400
        assert f'"format_version" is "{"x" * 36}..., and a version is' in _said(json.dumps(payload))

    def test_a_mark_of_a_face_is_refused_where_it_is_by_the_tag_it_gives(self):
        """`mark: disc` is no stroke: a bad radius is the disc's, not a stroke's too."""
        payload = _panel()
        payload["actors"][0]["drawing"]["face_marks"] = [
            {"mark": "disc", "id": "eye_l", "centre": [1, 1], "radius": "big"}
        ]
        assert _said(json.dumps(payload)) == (
            "invalid Panel Core:\n  at actors.0.drawing.face_marks.0.radius: "
            '"big" is a string, and the format has a number here'
        )

    def test_a_mark_with_no_tag_is_the_one_whose_keys_it_has(self):
        payload = _panel()
        payload["actors"][0]["drawing"]["face_marks"] = [
            {"id": "eye_l", "centre": [1, 1], "radius": "big"},
            {"id": "brow_l", "points": [[0, 0]], "width": "thick"},
        ]
        assert _said(json.dumps(payload)).endswith(
            'at actors.0.drawing.face_marks.0.radius: "big" is a string, '
            "and the format has a number here"
        )
        del payload["actors"][0]["drawing"]["face_marks"][0]
        assert _said(json.dumps(payload)).endswith(
            'at actors.0.drawing.face_marks.0.width: "thick" is a string, '
            "and the format has a number here"
        )

    def test_a_mark_that_has_every_key_of_its_kind_is_still_that_kind(self):
        payload = _panel()
        payload["actors"][0]["drawing"]["face_marks"] = [
            {
                "mark": "stroke",
                "id": "m",
                "points": "line",
                "width": 1,
                "closed": False,
                "extras": {},
                "extensions": {},
            }
        ]
        assert _said(json.dumps(payload)).endswith(
            'at actors.0.drawing.face_marks.0.points: "line" is a string, '
            "and the format has an array here"
        )

    def test_a_value_inside_a_table_of_objects_is_refused_where_it_is(self):
        payload = _panel()
        payload["fonts"]["regular"]["sha256"] = 5
        assert _said(json.dumps(payload)).endswith(
            "at fonts.regular.sha256: 5 is a number, and the format has a string here"
        )


class TestWhatIsSaidOfADrawing:
    """A drawing, and a part of one, is refused as the kind or the shape it says it is (#462)."""

    DISC: ClassVar[dict[str, Any]] = {"shape": "disc", "centre": [1, 1], "radius": 2}

    @staticmethod
    def _drawn(drawing: object) -> str:
        payload = _panel()
        payload["actors"][0]["drawing"] = drawing
        return _said(json.dumps(payload)).removeprefix("invalid Panel Core:\n  at actors.0.drawing")

    def _part(self, part: object) -> str:
        said = self._drawn({"kind": "parts", "items": [self.DISC, part]})
        return said.removeprefix(".items.1")

    @pytest.mark.parametrize(
        ("kind", "quoted"),
        [("mannequinn", '"mannequinn"'), ("", '""'), ("x" * 60, f'"{"x" * 36}...')],
        ids=["a typo", "nothing", "a long one"],
    )
    def test_a_kind_it_does_not_have_names_the_ones_it_has(self, kind: str, quoted: str):
        assert self._drawn({"kind": kind}) == (
            f': "kind" is {quoted}, and the format has "mannequin" or "parts" here'
        )

    def test_a_shape_it_does_not_have_names_the_ones_it_has(self):
        assert self._part({**self.DISC, "shape": "ellipse"}) == (
            ': "shape" is "ellipse", and the format has "capsule" or "disc" or "polygon" here'
        )

    def test_a_part_that_names_no_shape(self):
        assert self._part({"centre": [1, 1], "radius": 2}) == (
            ': "shape" is missing, and the format has "capsule" or "disc" or "polygon" here'
        )

    def test_a_part_is_read_as_the_shape_it_says_and_no_other(self):
        assert self._part({"shape": "disc", "centre": [1, 1]}) == ".radius: Field required"

    @pytest.mark.parametrize("line", [-0.5, -3])
    def test_a_line_narrower_than_nothing(self, line: float):
        assert self._part({**self.DISC, "line": line}) == (
            ".line: Input should be greater than or equal to 0"
        )

    def test_a_silhouette_of_two_points(self):
        assert self._part({"shape": "polygon", "points": [[0, 0], [1, 1]]}) == (
            ".points: Tuple should have at least 3 items after validation, not 2"
        )

    @pytest.mark.parametrize(
        ("tag", "said"),
        [
            (5, "5 is a number"),
            (None, "null is null"),
            (True, "true is a boolean"),
            (["disc"], '["disc"] is an array'),
            ({}, "{} is an object"),
        ],
        ids=["a number", "null", "a boolean", "an array", "an object"],
    )
    def test_a_tag_that_is_no_string_names_every_one_it_could_be(self, tag: object, said: str):
        assert self._drawn({"kind": tag}) == (
            f'.kind: {said}, and the format has "mannequin" or "parts" here'
        )
        assert self._part({"shape": tag}) == (
            f'.shape: {said}, and the format has "capsule" or "disc" or "polygon" here'
        )
        assert self._drawn({"kind": "mannequin", "face_marks": [{"mark": tag}]}) == (
            f'.face_marks.0.mark: {said}, and the format has "stroke" or "disc" here'
        )

    def test_a_tag_that_is_no_string_is_said_before_what_is_wrong_beside_it(self):
        """Which shape it is comes first: what its other keys should hold hangs on it."""
        assert self._part({"centre": "here", "points": 3, "shape": 5}) == (
            '.shape: 5 is a number, and the format has "capsule" or "disc" or "polygon" here'
        )

    def test_a_tag_that_is_no_string_is_refused_whichever_minor_wrote_it(self):
        payload = _panel()
        payload["format_version"] = "2.2"
        payload["actors"][0]["drawing"] = {"kind": 5}
        assert _said(json.dumps(payload)) == (
            "invalid Panel Core:\n  at actors.0.drawing.kind: 5 is a number, "
            'and the format has "mannequin" or "parts" here'
        )

    def test_a_drawing_that_is_no_object(self):
        assert self._drawn(5) == ": 5 is a number, and the format has an object here"
        assert self._part(5) == ": 5 is a number, and the format has an object here"


class TestWhatIsSaidOfTheDocument:
    @pytest.mark.parametrize(
        ("text", "named"),
        [
            ("[1]", "an array"),
            ('"s"', "a string"),
            ("1", "a number"),
            ("null", "null"),
            ("true", "a boolean"),
        ],
        ids=["an array", "a string", "a number", "null", "a boolean"],
    )
    @pytest.mark.parametrize(
        ("model", "what"),
        [(PanelCore, "Panel Core"), (PageCore, "Page Core")],
        ids=["panel", "page"],
    )
    def test_a_document_that_is_not_an_object_is_refused_naming_what_it_is(
        self, text: str, named: str, model: type[PanelCore] | type[PageCore], what: str
    ):
        assert _said(text, model) == f"invalid {what}: a document is a JSON object, not {named}"

    def test_a_number_of_thousands_of_digits_is_said_to_be_one(self):
        assert _said('{"width": 1' + "0" * 5000 + "}") == (
            "not JSON a Core can hold: a number has thousands of digits"
        )

    def test_arrays_nested_past_what_json_reads_are_said_to_be_deep(
        self, monkeypatch: pytest.MonkeyPatch
    ):
        """Whether `json.loads` runs out of stack on a deep array depends on the platform and
        its Python, so the reader's answer to it is held with a `loads` that does."""

        def too_deep(_text: str) -> object:
            raise RecursionError

        monkeypatch.setattr(core_module.json, "loads", too_deep)
        assert _said("[]") == "not JSON a Core can hold: it nests deeper than any document does"

    def test_nesting_is_counted_in_every_branch_not_only_the_last_one_read(self):
        """A scalar after the deep branch does not end the count: the deep one is still deep."""
        deep = "[" * (DEEPEST + 1) + "]" * (DEEPEST + 1)
        text = '{"a": ' + deep + ', "z": 1}'
        assert _said(text) == (
            f"not JSON a Core can hold: it nests more than {DEEPEST} deep, which no document does"
        )

    def test_a_depth_the_reader_counts_includes_the_object_it_is_in(self):
        inside = "[" * (DEEPEST - 1) + "]" * (DEEPEST - 1)
        assert "nests" not in _said('{"a": ' + inside + "}")
        over = "[" * DEEPEST + "]" * DEEPEST
        assert "nests more than" in _said('{"a": ' + over + "}")

    def test_a_lone_surrogate_names_where_it_is_and_which_half(self):
        text = json.dumps({"extras": {"a": "\ud800"}})
        assert _said(text) == (
            "invalid Panel Core:\n  at extras.a: contains U+D800, half of a surrogate pair, "
            "which no file can hold; delete it"
        )


class TestWhatIsSaidOfTheVersion:
    def test_a_document_that_names_its_format_but_not_its_version_is_told_which(self):
        for keys in (("format_version", "$schema"), ("format_version", "format")):
            assert _said(_without(_panel(), *keys)) == (
                "this Panel Core names its format but not its version: it needs a "
                '"format_version", `"2.1"` for this one'
            )

    def test_a_page_says_it_is_a_page(self):
        assert _said(_without(_page(), "format_version", "$schema"), PageCore) == (
            "this Page Core names its format but not its version: it needs a "
            '"format_version", `"2.1"` for this one'
        )

    def test_a_document_that_names_no_format_at_all_is_read_as_format_one(self):
        """With neither a `format` nor a `$schema`, and no version, it is format 1: and a
        drawing in it is a refusal, which says which document it was."""
        message = _said(_without(_panel(), "format_version", "$schema", "format", "units"))
        assert message.startswith("invalid Panel Core:\n  at actors.0.drawing:")

    @pytest.mark.parametrize(
        ("version", "shown"),
        [(3, "3"), ("3.0", '"3.0"'), ("1.0", '"1.0"')],
        ids=["int", "str", "one"],
    )
    @pytest.mark.parametrize(("which", "what"), [("panel", "Panel Core"), ("page", "Page Core")])
    def test_a_major_it_cannot_read_is_refused_naming_the_document_and_what_it_reads(
        self, version: object, shown: str, which: str, what: str
    ):
        payload = _panel() if which == "panel" else _page()
        payload["format_version"] = version
        model = PanelCore if which == "panel" else PageCore
        assert _said(json.dumps(payload), model) == (
            f"this {what} is of format {shown}, which this Scenet cannot read: it reads format "
            "2 (version 2.1) and upgrades format 1. Write it with a Scenet that reads it, or "
            "read it with one that does."
        )

    def test_a_version_in_a_word_is_refused_naming_the_document_and_what_a_version_is(self):
        payload = _panel()
        payload["format_version"] = "two"
        assert _said(json.dumps(payload)) == (
            'invalid Panel Core: "format_version" is "two", and a version is "major.minor" in '
            'quotes, in ASCII digits with no leading zero, like "2.1"'
        )

    def test_a_version_without_a_format_is_told_the_format_it_wants(self):
        assert _said(_without(_panel(), "format")) == (
            'invalid Panel Core: it names its "format_version" but not its "format", '
            'which is "scenet.panel"'
        )
        assert _said(_without(_page(), "format"), PageCore) == (
            'invalid Page Core: it names its "format_version" but not its "format", '
            'which is "scenet.page"'
        )

    def test_a_format_that_is_another_is_told_which_it_is_and_which_it_is_not(self):
        payload = _panel()
        payload["format"] = "y"
        assert _said(json.dumps(payload)) == (
            'this document is a "y", not a Panel Core ("scenet.panel")'
        )

    def test_a_format_one_document_that_gives_a_drawing_is_told_where_and_which_document(self):
        payload = _panel()
        for key in ("$schema", "format", "format_version", "units"):
            del payload[key]
        message = _said(json.dumps(payload))
        assert message.startswith(
            'invalid Panel Core:\n  at actors.0.drawing: format 1 has no "drawing"'
        )
        payload["format_version"] = 1
        assert _said(json.dumps(payload)) == message
        assert message.endswith('it needs "format_version": "2.1" and its "format"')

    def test_a_required_extension_is_refused_naming_the_document_and_the_extension(self):
        payload = _panel()
        payload["extensions_required"] = ["a.b"]
        assert _said(json.dumps(payload)) == (
            'this Panel Core requires the extension "a.b", which this Scenet does not '
            "implement, so it would not be drawn as it was meant"
        )


class TestWhatIsSaidOfWhatANewerMinorWrote:
    @staticmethod
    def _warned(model: type[PanelCore] | type[PageCore]) -> list[warnings.WarningMessage]:
        payload = _panel() if model is PanelCore else _page()
        payload["format_version"] = "2.5"
        payload["flair"] = 1
        payload["aura"] = 2
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            model.from_json(json.dumps(payload))
        return caught

    @pytest.mark.parametrize("model", [PanelCore, PageCore], ids=["panel", "page"])
    def test_it_is_said_once_with_every_name_sorted(self, model: type[PanelCore] | type[PageCore]):
        caught = self._warned(model)
        assert len(caught) == 1
        what = "Panel Core" if model is PanelCore else "Page Core"
        name = model.__name__
        assert str(caught[0].message) == (
            f"this {what} was written by a newer Scenet (2.5); this reads 2.1. It names "
            f"{name}.aura, {name}.flair, which this does not know and has left out."
        )

    @counts_stack_frames
    @pytest.mark.parametrize("model", [PanelCore, PageCore], ids=["panel", "page"])
    def test_it_points_at_the_line_that_read_the_document(
        self, model: type[PanelCore] | type[PageCore]
    ):
        assert self._warned(model)[0].filename == __file__


SCENE = (
    "cast: {a: {reference: alice}}\n"
    "panels: {one: {}, two: {}}\n"
    "pages: [{tiers: [{panels: [one, two]}]}]\n"
)


def _book() -> dict[str, Any]:
    return json.loads(scenet.compile(SCENE).core.to_json())


def _said_of_a_book(payload: dict[str, Any]) -> str:
    with pytest.raises(CoreSyntaxError) as caught:
        BookCore.from_json(json.dumps(payload))
    return str(caught.value)


class TestWhatIsSaidOfABook:
    """A Book Core (#436) is refused in the words a panel or a page is, and says where."""

    def test_a_frame_naming_a_panel_it_does_not_hold(self):
        payload = _book()
        payload["pages"][0]["frames"][1]["panel"] = "three"
        assert _said_of_a_book(payload) == (
            'invalid Book Core:\n  at pages.0.frames.1.panel: names the panel "three", which '
            "this book does not hold"
        )

    def test_an_inset_set_into_a_panel_it_does_not_hold(self):
        payload = _book()
        payload["pages"][0]["frames"][1]["inset_of"] = "three"
        assert _said_of_a_book(payload) == (
            'invalid Book Core:\n  at pages.0.frames.1.inset_of: names the panel "three", '
            "which this book does not hold"
        )

    def test_an_id_held_twice(self):
        payload = _book()
        payload["panels"][1]["id"] = "one"
        assert _said_of_a_book(payload) == (
            'invalid Book Core:\n  at panels.1.id: "one" is the id of panels.0 already, and '
            "each panel in a book has its own"
        )

    def test_an_id_that_is_not_ids_joined_by_a_slash(self):
        payload = _book()
        payload["panels"][1]["id"] = payload["pages"][0]["frames"][1]["panel"] = "a//b"
        assert _said_of_a_book(payload).startswith(
            "invalid Book Core:\n  at panels.1.id: 'a//b' is not a panel's id: a panel's id "
            "is an id, or ids joined by '/', and '' is not an id: it is empty."
        )

    @pytest.mark.parametrize(
        ("where", "what"), [(("panels", 1, "core"), "panel"), (("pages", 0), "page")]
    )
    def test_a_document_in_it_of_another_version(self, where: tuple[str | int, ...], what: str):
        payload = _book()
        node: Any = payload
        for part in where:
            node = node[part]
        node["format_version"] = "2.0"
        at = ".".join(map(str, where))
        assert _said_of_a_book(payload) == (
            f'invalid Book Core:\n  at {at}.format_version: it is "2.0", and every document '
            'in a book is of the book\'s version, "2.1"'
        )

    def test_a_document_in_it_that_names_no_version(self):
        payload = _book()
        del payload["panels"][0]["core"]["format_version"]
        assert _said_of_a_book(payload) == (
            "invalid Book Core:\n  at panels.0.core.format_version: it is missing, and every "
            'document in a book is of the book\'s version, "2.1"'
        )

    def test_a_page_where_a_panel_is(self):
        payload = _book()
        payload["panels"][0]["core"] = payload["pages"][0]
        assert _said_of_a_book(payload) == (
            'invalid Book Core:\n  at panels.0.core.format: it is "scenet.page", and a panel '
            'in a book is a "scenet.panel"'
        )

    def test_a_page_that_names_no_format(self):
        payload = _book()
        del payload["pages"][0]["format"]
        assert _said_of_a_book(payload) == (
            "invalid Book Core:\n  at pages.0.format: it is missing, and a page in a book is "
            'a "scenet.page"'
        )

    def test_an_extension_a_panel_in_it_requires(self):
        payload = _book()
        payload["panels"][1]["core"]["extensions_required"] = ["org.example.glow"]
        assert _said_of_a_book(payload) == (
            'this Book Core requires the extension "org.example.glow" in panels.1.core, which '
            "this Scenet does not implement, so it would not be drawn as it was meant"
        )

    def test_an_extension_the_book_requires_is_said_as_a_panel_says_it(self):
        payload = _book()
        payload["extensions_required"] = ["org.example.glow"]
        assert _said_of_a_book(payload) == (
            'this Book Core requires the extension "org.example.glow", which this Scenet does '
            "not implement, so it would not be drawn as it was meant"
        )

    def test_a_book_with_no_header(self):
        payload = _book()
        for key in ("$schema", "format", "format_version", "units"):
            del payload[key]
        assert _said_of_a_book(payload) == (
            'this Book Core has no header: a book is of format 2, and names its "format", '
            '"scenet.book", and its "format_version", "2.1". Format 1 had no books, so there '
            "is none to upgrade."
        )

    def test_a_panel_core_read_as_a_book(self):
        assert _said_of_a_book(_panel()) == (
            'this document is a "scenet.panel", not a Book Core ("scenet.book")'
        )

    @pytest.mark.parametrize(
        ("model", "what", "expected"),
        [(PanelCore, "Panel Core", "scenet.panel"), (PageCore, "Page Core", "scenet.page")],
        ids=["panel", "page"],
    )
    def test_a_book_read_as_a_panel_or_a_page(
        self, model: type[PanelCore] | type[PageCore], what: str, expected: str
    ):
        assert _said(json.dumps(_book()), model) == (
            f'this document is a "scenet.book", not a {what} ("{expected}")'
        )
