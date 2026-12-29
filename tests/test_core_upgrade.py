"""A Core of format 1 reads as the format 2 it was written as (#433, #345).

The upgrade is a pure rearrangement: a document compiled today in the face format 1 lettered in,
written the way format 1 wrote it, and read back, is the document compiled today. These write
one that way -- no header, the drawing at the actor's top, no setting, and fonts only where an
author brought one -- and hold the reading to it, for each face a document can letter in.
"""

import json
from typing import Any

import pytest

import scenet
from scenet.core import PanelCore
from scenet.errors import CoreSyntaxError
from scenet.ir import Face
from scenet.solve.text import FORMER_FACES

CAST = (
    "cast:\n  alice: {reference: alice}\n  bob: {reference: bob}\nstaging:\n  - alice left_of bob\n"
)

EVERYTHING = (
    CAST
    + """\
script:
  - say: {by: alice, text: "Hello _there_, friend."}
  - say: {by: bob, text: "Hmm."}
  - caption: {text: "Dusk.", kind: locale}
  - caption: {text: "Said later.", kind: spoken, by: bob}
  - sfx: {text: "BOOM"}
"""
)

AUTHOR = {"family": "Author Sans", "style": "Regular", "sha256": "ab" * 32}


#: The faces every document that named none was lettered in while format 1 was written, and
#: the key that names them now that they are not the default.
FORMER = {f"{face.value}.ttf": path.read_bytes() for face, path in FORMER_FACES.items()}
LETTERED = (
    "lettering: {font: {regular: regular.ttf, italic: italic.ttf, bold_italic: bold_italic.ttf}}\n"
)


def _compiled(script: str) -> PanelCore:
    return _in_the_former_faces(CAST + "script:\n" + script)


def _in_the_former_faces(source: str) -> PanelCore:
    return scenet.compile_panel(LETTERED + source, base=FORMER).core


def _as_format_one(core: PanelCore, *, keep_setting: bool = False) -> dict[str, Any]:
    """`core` written as format 1 wrote it: what the upgrade has to put back."""
    payload = json.loads(core.to_json())
    for key in ("$schema", "format", "units", "fonts"):
        payload.pop(key, None)
    payload["format_version"] = 1
    for actor in payload["actors"]:
        drawing = actor.pop("drawing")
        drawing.pop("kind")
        actor.update(drawing)
    if not keep_setting:
        for key in ("balloons", "captions"):
            for lettered in payload.get(key, []):
                del lettered["setting"]
    return payload


def _read(payload: dict[str, Any]) -> PanelCore:
    return PanelCore.from_json(json.dumps(payload))


class TestWhatIsPutBack:
    def test_a_document_in_every_face_is_the_document_it_was(self):
        core = _in_the_former_faces(EVERYTHING)
        assert _read(_as_format_one(core)).to_json() == core.to_json()

    def test_it_is_lettered_where_the_emitters_walked_it(self):
        """Each line of each balloon and caption has the setting compiling gave it."""
        core = _in_the_former_faces(EVERYTHING)
        upgraded = _read(_as_format_one(core))
        for kind in ("balloons", "captions"):
            for was, now in zip(getattr(core, kind), getattr(upgraded, kind), strict=True):
                assert now.setting == was.setting
                assert now.setting

    def test_an_italic_caption_is_set_in_italic_and_a_spoken_one_in_roman(self):
        core = _in_the_former_faces(EVERYTHING)
        upgraded = _read(_as_format_one(core))
        assert [caption.italic for caption in upgraded.captions] == [True, False]
        assert [caption.setting for caption in upgraded.captions] == [
            caption.setting for caption in core.captions
        ]

    def test_a_balloon_with_a_tail_is_centred_and_a_caption_is_not(self):
        core = _in_the_former_faces(EVERYTHING)
        upgraded = _read(_as_format_one(core))
        assert upgraded.balloons[1].setting == core.balloons[1].setting
        assert upgraded.captions[0].setting == core.captions[0].setting

    def test_emphasis_is_set_in_its_own_face(self):
        core = _in_the_former_faces(EVERYTHING)
        upgraded = _read(_as_format_one(core))
        faces = [run.face.value for run in upgraded.balloons[0].runs[0]]
        assert faces == ["regular", "bold_italic", "regular"]
        assert upgraded.balloons[0].setting == core.balloons[0].setting


class TestWhichFacesAreNamed:
    """Format 2 names every face a document letters in; format 1 named none of the shipped ones."""

    @pytest.mark.parametrize(
        ("script", "named"),
        [
            ("  - say: {by: alice, text: Hello}\n", {"regular"}),
            (
                "  - say: {by: alice, text: Hello}\n"
                "  - caption: {text: Hi, kind: spoken, by: bob}\n",
                {"regular"},
            ),
            ("  - caption: {text: Dusk., kind: locale}\n", {"italic"}),
            ("  - say: {by: alice, text: Hello _there_}\n", {"regular", "bold_italic"}),
            ("  - sfx: {text: BOOM}\n", {"display"}),
        ],
        ids=["dialogue", "a spoken caption", "a caption", "emphasis", "a sound effect"],
    )
    def test_each_face_the_document_letters_in_is_named_and_no_other(
        self, script: str, named: set[str]
    ):
        core = _compiled(script)
        upgraded = _read(_as_format_one(core))
        assert set(upgraded.fonts) == named
        assert upgraded.fonts == core.fonts

    def test_a_face_the_document_names_is_kept_as_the_author_named_it(self):
        core = _compiled("  - say: {by: alice, text: Hello}\n")
        payload = _as_format_one(core, keep_setting=True)
        payload["fonts"] = {"regular": AUTHOR}
        upgraded = _read(payload)
        assert upgraded.fonts[Face.REGULAR].family == "Author Sans"
        assert upgraded.fonts[Face.REGULAR].sha256 == "ab" * 32

    def test_a_face_the_author_did_not_bring_is_the_shipped_one_beside_the_author_s(self):
        core = _compiled("  - say: {by: alice, text: 'Hello _there_'}\n")
        payload = _as_format_one(core, keep_setting=True)
        payload["fonts"] = {"regular": AUTHOR}
        upgraded = _read(payload)
        assert upgraded.fonts[Face.REGULAR].family == "Author Sans"
        assert upgraded.fonts[Face.BOLD_ITALIC] == core.fonts[Face.BOLD_ITALIC]
        assert set(upgraded.fonts) == {"regular", "bold_italic"}


class TestADamagedDocument:
    """What the upgrade cannot make sense of is left as it is, for validation to say where."""

    @pytest.mark.parametrize(
        "runs",
        [
            ["abc"],
            [5],
            [[5]],
            [[{"text": "Hello", "face": "nonsense"}]],
            [[{"text": "Hello", "face": ["regular"]}]],
        ],
        ids=[
            "a line that is a string",
            "a line that is a number",
            "a run that is a number",
            "a face of no name",
            "a face that is a list",
        ],
    )
    def test_runs_that_are_not_runs_are_refused_where_they_are_not_crashed_on(self, runs: object):
        core = _compiled("  - say: {by: alice, text: Hello}\n")
        payload = _as_format_one(core, keep_setting=True)
        payload["balloons"][0]["runs"] = runs
        with pytest.raises(CoreSyntaxError, match=r"balloons\.0\.runs"):
            _read(payload)


class TestAFontOfItsOwn:
    def test_a_lettering_that_is_already_set_is_left_as_it_is_in_any_font(self):
        core = _compiled("  - say: {by: alice, text: Hello}\n")
        payload = _as_format_one(core, keep_setting=True)
        payload["fonts"] = {"regular": AUTHOR}
        upgraded = _read(payload)
        assert upgraded.balloons[0].setting == core.balloons[0].setting

    def test_a_lettering_that_is_not_set_cannot_be_set_in_it_and_the_refusal_says_why(self):
        core = _compiled("  - say: {by: alice, text: Hello}\n")
        payload = _as_format_one(core)
        payload["fonts"] = {"regular": AUTHOR}
        with pytest.raises(CoreSyntaxError) as caught:
            _read(payload)
        assert str(caught.value) == (
            "this Panel Core is format 1 and was lettered in a font of its own, whose letters "
            "format 2 places where it was compiled; compile the source again to write it"
        )

    def test_a_document_that_is_not_set_and_has_no_font_of_its_own_is_set(self):
        core = _compiled("  - say: {by: alice, text: Hello}\n")
        payload = _as_format_one(core)
        assert "setting" not in payload["balloons"][0]
        assert _read(payload).balloons[0].setting == core.balloons[0].setting


class TestWhereTheActorsDrawingGoes:
    def test_a_format_one_document_that_names_its_actors_drawing_is_refused_naming_the_document(
        self,
    ):
        core = _compiled("  - say: {by: alice, text: Hello}\n")
        payload = _as_format_one(core)
        payload["actors"][1]["drawing"] = {"kind": "mannequin"}
        with pytest.raises(CoreSyntaxError) as caught:
            _read(payload)
        assert str(caught.value) == (
            'invalid Panel Core:\n  at actors.1.drawing: format 1 has no "drawing", so this '
            "is a document of format 2 without its header; it needs "
            '"format_version": "2.1" and its "format"'
        )
