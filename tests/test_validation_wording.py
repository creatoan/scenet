"""#368: a value the language does not take is said in Scenet's words.

What the models find wrong with a value -- a type, a value out of a set, a bound, a key left
out -- names the key, says what to write, and suggests the nearest value where the language
has a closed set. None of it is in the words of the library that validates.
"""

import copy
import json
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_core import ErrorDetails

from scenet import CoreSyntaxError, PanelCore, PanelIR, PanelSyntaxError, ScriptSyntaxError
from scenet.diagnostics import Diagnostic, diagnose_file, diagnose_source
from scenet.frontends.common import (
    EXAMPLES,
    NUMBER_EXAMPLES,
    _in_our_words,
    errors_of,
    parse_values,
    summarise,
)
from scenet.frontends.script_front import parse_script
from scenet.frontends.yaml_front import parse_panel, parse_scene

_CAST = "cast:\n  alice: {reference: alice}\n"


def _found(text: str, syntax: str = "yaml") -> list[Diagnostic]:
    """What `check` finds in a document of one syntax: `yaml`, `json` or `script`."""
    if syntax == "yaml":
        return diagnose_source(text)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / {"json": "x.panel.json", "script": "x.script"}[syntax]
        path.write_text(text, encoding="utf-8")
        return diagnose_file(path)


def _one(text: str, syntax: str = "yaml") -> Diagnostic:
    found = _found(text, syntax)
    assert len(found) == 1, [(f.rule, f.message) for f in found]
    return found[0]


def _say(body: str) -> str:
    return f"{_CAST}script:\n  - say: {body}\n"


class TestAKeyLeftOut:
    def test_a_say_without_by(self) -> None:
        found = _one(_say("{text: Hello}"))
        assert found.rule == "missing-field"
        assert found.path == ("script", 0, "say", "by")
        assert found.message == "'say' needs 'by': write 'by: alice'"

    def test_a_caption_without_text(self) -> None:
        found = _one(f"{_CAST}script:\n  - caption: {{}}\n")
        assert found.message == """'caption' needs 'text': write 'text: "Hello"'"""

    def test_a_cast_member_with_neither_a_puppet_nor_a_figure(self) -> None:
        found = _one("cast:\n  alice: {}\n")
        assert found.path == ("cast", "alice", "reference")
        assert found.message == (
            "cast member 'alice' needs 'reference', a puppet, or 'figure', a drawing: "
            "write 'reference: alice'"
        )

    def test_a_mass_without_a_kind(self) -> None:
        found = _one("setting: {masses: [{}]}\n")
        assert found.message == "a mass needs 'kind': write 'kind: building'"

    def test_one_value_of_a_pair(self) -> None:
        found = _one("panel: {size: [400]}\n")
        assert found.path == ("panel", "size", 1)
        assert found.message == "'size' is missing a value: write 'size: [1000, 800]'"

    def test_a_panel_placement_without_a_panel(self) -> None:
        text = "panels: {a: {}}\npages: [{tiers: [{panels: [{width: 1}]}]}]\n"
        assert _one(text).message == "a panel placement needs 'use': write 'use: a'"

    def test_a_key_of_no_example(self) -> None:
        error: ErrorDetails = {"type": "missing", "loc": ("qux",), "msg": "", "input": {}}
        (said,) = _in_our_words([error], authored=True)
        assert said["msg"] == "the document needs 'qux'"


class TestAValueOfTheWrongShape:
    def test_a_size_written_as_text(self) -> None:
        found = _one("panel: {size: 1000x800}\n")
        assert found.rule == "invalid-field"
        assert found.message == "'size' takes a list, as in 'size: [1000, 800]'"

    def test_marks_written_as_a_mapping(self) -> None:
        found = _one("cast:\n  alice: {reference: alice, marks: {a: 1}}\n")
        assert found.message == "'marks' takes a list, as in 'marks: [plewds]'"

    def test_a_mapping_written_as_a_number(self) -> None:
        found = _one("camera: 5\n")
        assert found.message == "'camera' takes a mapping, as in 'camera: {shot: close_up}'"

    def test_a_cast_member_that_is_no_mapping(self) -> None:
        found = _one("cast:\n  alice: 5\n")
        assert found.message == (
            "cast member 'alice' is a mapping, as in 'alice: {reference: alice}'"
        )

    def test_an_item_of_a_list_that_is_no_mapping(self) -> None:
        found = _one("setting: {masses: [5]}\n")
        assert found.message == "a mass is a mapping, as in '{kind: building}'"

    def test_a_number_written_as_a_list(self) -> None:
        found = _one("panel: {margin: [1]}\n")
        assert found.message == "'margin' takes a number, as in 'margin: 10'"

    def test_text_written_as_a_list(self) -> None:
        found = _one(_say("{by: alice, text: [a]}"))
        assert found.message == """'text' takes text, as in 'text: "Hello"'"""

    @pytest.mark.parametrize(
        ("written", "message"),
        [
            (5, "'x' takes text, not a number: put it in quotes"),
            (1.5, "'x' takes text, not a number: put it in quotes"),
            (True, "'x' takes text, not true or false: put it in quotes"),
            (None, "'x' takes text"),
        ],
    )
    def test_a_value_that_is_no_text(self, written: object, message: str) -> None:
        error: ErrorDetails = {"type": "string_type", "loc": ("x",), "msg": "", "input": written}
        (said,) = _in_our_words([error], authored=True)
        assert said["msg"] == message

    def test_a_yes_or_no_written_as_a_list(self) -> None:
        found = _one(f"{_CAST}script:\n  - sfx: {{text: BANG, hollow: [1]}}\n")
        assert found.message == "'hollow' takes true or false"

    def test_a_key_of_no_example_says_the_shape_alone(self) -> None:
        error: ErrorDetails = {"type": "dict_type", "loc": ("qux",), "msg": "", "input": 5}
        (said,) = _in_our_words([error], authored=True)
        assert said["msg"] == "'qux' takes a mapping"


class TestAValueOutOfItsSet:
    def test_a_value_near_one_is_suggested(self) -> None:
        found = _one("camera: {shot: closeup}\n")
        assert found.message == (
            "'shot' is one of long_shot, full_shot, medium_full_shot, cowboy_shot, "
            "medium_shot, medium_close_up, close_up, big_close_up, extreme_close_up; "
            "did you mean 'close_up'?"
        )
        assert found.suggestion == "close_up"
        assert found.allowed is not None
        assert "close_up" in found.allowed

    def test_a_first_word_of_two_values_names_both(self) -> None:
        found = _one("cast:\n  alice: {reference: alice, at: left}\n")
        assert found.message == (
            "'at' is one of left_edge, left_third, center, right_third, right_edge; "
            "did you mean 'left_edge' or 'left_third'?"
        )
        assert found.suggestion is None

    def test_a_first_word_is_read_in_any_case(self) -> None:
        found = _one("cast:\n  alice: {reference: alice, at: Right}\n")
        assert found.message.endswith("did you mean 'right_third' or 'right_edge'?")

    def test_a_first_word_of_one_value_suggests_it(self) -> None:
        found = _one("camera: {shot: cowboy}\n")
        assert found.suggestion == "cowboy_shot"

    def test_a_first_word_of_three_values_names_them(self) -> None:
        found = _one(_say("{by: alice, text: Hi, prefer: top}"))
        assert found.message.endswith("did you mean 'top_left', 'top_center' or 'top_right'?")

    def test_nothing_near_lists_the_values_alone(self) -> None:
        found = _one("palette: rainbow\n")
        assert found.message == "'palette' is one of mono, tinted"
        assert found.suggestion is None
        assert found.allowed == ("mono", "tinted")

    def test_a_value_that_is_no_text_is_near_none(self) -> None:
        found = _one("palette: [x]\n")
        assert found.message == "'palette' is one of mono, tinted"
        assert found.suggestion is None

    def test_an_item_of_a_list(self) -> None:
        found = _one("cast:\n  alice: {reference: alice, marks: [plewd]}\n")
        assert found.message == (
            "a mark is one of plewds, squeans, grawlixes, briffits; did you mean 'plewds'?"
        )

    @pytest.mark.parametrize("word", ["narration", "Narrator", "caption"])
    def test_a_narrators_kind_is_a_caption(self, word: str) -> None:
        found = _one(_say(f"{{by: alice, text: Hi, kind: {word}}}"))
        assert found.message == (
            "'kind' is one of speech, thought, whisper, shout; for a narrator's box, write "
            "a caption entry instead: '- caption: {text: \"Meanwhile\"}'"
        )
        assert found.suggestion is None

    def test_a_narrators_word_elsewhere_is_only_a_value(self) -> None:
        found = _one(f"{_CAST}script:\n  - caption: {{text: Hi, kind: narration}}\n")
        assert "caption entry" not in found.message

    def test_a_retired_value_suggests_what_replaced_it(self) -> None:
        found = _one("camera: {shot: wide}\n")
        assert found.message == "'wide' is no longer a shot: write 'long_shot', the same shot"
        assert found.suggestion == "long_shot"

    def test_a_comic_scripts_front_matter_says_it_too(self) -> None:
        text = "---\ncast: {A: {reference: alice, at: left}}\n---\nPANEL 1\nA\nHi\n"
        found = _one(text, "script")
        assert "did you mean 'left_edge' or 'left_third'?" in found.message
        assert found.allowed is not None

    def test_a_comic_script_that_is_refused_carries_the_set(self) -> None:
        text = "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\n@shot: close_up\nA\nHi\n"
        bad = text.replace("---\ncast", "---\npalette: monochrome\ncast")
        with pytest.raises(ScriptSyntaxError) as caught:
            parse_script(bad)
        (found,) = caught.value.findings
        assert found.allowed == ("mono", "tinted")
        assert "'palette' is one of mono, tinted" in str(caught.value)


class TestABound:
    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("panel: {margin: -1}\n", "'margin' must be 0 or more"),
            ("lettering: {size: 0}\n", "'size' must be more than 0"),
            (
                f"{_CAST}script:\n  - sfx: {{text: BANG, rotate: 90}}\n",
                "'rotate' must be 45 or less",
            ),
            (
                f"{_CAST}script:\n  - sfx: {{text: BANG, arc: -900}}\n",
                "'arc' must be -120 or more",
            ),
        ],
    )
    def test_says_the_bound(self, text: str, message: str) -> None:
        assert _one(text).message == message

    def test_too_many_values(self) -> None:
        found = _one("panel: {size: [1, 2, 3]}\n")
        assert found.message == ("'size' takes at most 2 items, not 3: write 'size: [1000, 800]'")

    def test_too_few_items(self) -> None:
        found = _one("panels: {a: {}}\npages: [{tiers: []}]\n")
        assert found.message == "'tiers' needs at least 1 item"

    @pytest.mark.parametrize(
        ("kind", "ctx", "message"),
        [
            ("less_than", {"lt": 2.0}, "'x' must be less than 2"),
            ("string_too_short", {"min_length": 1}, "'x' needs at least 1 character"),
            ("string_too_long", {"max_length": 5}, "'x' takes at most 5 characters"),
            ("string_pattern_mismatch", {}, "'x' is not written as this key takes it"),
            ("finite_number", {}, "'x' takes a finite number"),
            ("int_from_float", {}, "'x' takes a whole number"),
            ("a_type_of_no_name", {}, "'x' does not take this value"),
        ],
    )
    def test_of_a_type_no_document_here_makes(
        self, kind: str, ctx: dict[str, Any], message: str
    ) -> None:
        error: ErrorDetails = {"type": kind, "loc": ("x",), "msg": "m", "input": "v", "ctx": ctx}
        (said,) = _in_our_words([error], authored=False)
        assert said["msg"] == message
        assert said["type"] == kind
        assert said["loc"] == ("x",)

    @pytest.mark.parametrize("kind", ["value_error", "assertion_error"])
    def test_what_scenet_says_itself_is_kept(self, kind: str) -> None:
        error: ErrorDetails = {"type": kind, "loc": ("x",), "msg": "ours", "input": 1}
        assert _in_our_words([error], authored=True) == [error]

    def test_the_tag_of_a_command_is_cut(self) -> None:
        error: ErrorDetails = {
            "type": "union_tag_invalid",
            "loc": (),
            "msg": "",
            "input": {},
            "ctx": {"discriminator": "'op'", "tag": "z" * 500, "expected_tags": "'a', 'b'"},
        }
        (said,) = _in_our_words([error], authored=False)
        assert said["msg"].startswith("'op' is one of a, b, not 'zzz")
        assert len(said["msg"]) < 200

    def test_a_missing_tag(self) -> None:
        error: ErrorDetails = {
            "type": "union_tag_not_found",
            "loc": (),
            "msg": "",
            "input": {},
            "ctx": {"discriminator": "'op'"},
        }
        (said,) = _in_our_words([error], authored=False)
        assert said["msg"] == "the document needs 'op'"


def test_a_long_name_is_cut() -> None:
    found = _one(f"cast:\n  {'a' * 60}: 5\n")
    assert len(found.message) < 300


def test_the_values_of_a_set_are_read_from_what_the_library_says() -> None:
    assert parse_values("'a', 'b' or 'c'") == ("a", "b", "c")
    assert parse_values("'a'") == ("a",)


def test_a_union_is_said_at_its_field() -> None:
    """Each branch of `bleed` is a finding, and neither names a branch."""
    text = "panels: {a: {}}\npages: [{tiers: [{panels: [{use: a, bleed: 5}]}]}]\n"
    found = diagnose_source(text)
    assert [item.message for item in found] == [
        "'bleed' is true, false, or a list of sides: left, right, top, bottom"
    ] * 2
    with pytest.raises(PanelSyntaxError) as caught:
        parse_scene(text)
    assert "at pages.0.tiers.0.panels.0.bleed: 'bleed' is true" in str(caught.value)
    assert "str-enum" not in str(caught.value)


def test_a_side_in_a_bleed_list() -> None:
    text = "panels: {a: {}}\npages: [{tiers: [{panels: [{use: a, bleed: [lft]}]}]}]\n"
    messages = [item.message for item in diagnose_source(text)]
    assert "a side of 'bleed' is one of left, right, top, bottom; did you mean 'left'?" in messages


def test_a_core_document_is_said_in_scenets_words() -> None:
    with pytest.raises(CoreSyntaxError) as caught:
        PanelCore.from_json('{"width": "SECRET", "bogus": 1}')
    assert not _library_words(str(caught.value))
    with pytest.raises(CoreSyntaxError) as caught:
        PanelCore.from_json('{"width": 1}')
    assert "at height: the document needs 'height'" in str(caught.value)


def test_the_root_is_no_class_name() -> None:
    with pytest.raises(PanelSyntaxError) as caught:
        parse_panel("panel: {size: [1, 1]}\ncamera: 5\n")
    assert "CameraSpec" not in str(caught.value)


#: Wording that is pydantic's, never Scenet's.
_LIBRARY = re.compile(
    r"Input should|Field required|Extra inputs|(Tuple|List|String|Dictionary) should|"
    r"Unable to |valid dictionary|instance of|str-enum|Value error"
)


def _library_words(message: str) -> list[str]:
    return [found.group() for found in _LIBRARY.finditer(message)]


_PANEL: dict[str, Any] = {
    "panel": {"size": [420, 560], "margin": 4},
    "camera": {"shot": "close_up", "angle": "high"},
    "setting": {
        "horizon": "low",
        "time": "night",
        "weather": "rain",
        "masses": [{"kind": "wall", "plane": "far", "spans": "left"}],
    },
    "lettering": {"size": 14, "font": {"regular": "a.ttf", "bold": "b.ttf"}},
    "cast": {
        "alice": {
            "reference": "alice",
            "pose": "pointing",
            "expression": "happy",
            "marks": ["plewds"],
            "at": "center",
            "facing": "left",
        },
        "bob": {"reference": "bob"},
    },
    "staging": ["alice left_of bob"],
    "script": [
        {
            "say": {
                "by": "alice",
                "text": "Hi",
                "prefer": "top_left",
                "kind": "speech",
                "off_panel": False,
                "size": "normal",
            }
        },
        {"caption": {"text": "Then", "kind": "locale", "tone": "paper", "by": "Al"}},
        {
            "sfx": {
                "text": "BANG",
                "from": "bob",
                "size": "large",
                "rotate": 2,
                "arc": 2,
                "hollow": True,
            }
        },
    ],
    "description": "x",
    "direction": "ltr",
    "palette": "mono",
}
_SCENE: dict[str, Any] = {
    "panels": {"a": {"cast": {"alice": {"reference": "alice"}}}, "b": {"over": "a"}},
    "page": {"size": [800, 1200], "margin": 10, "gutter": 10, "tier_gutter": 10, "bleed": 1},
    "pages": [
        {
            "tiers": [
                {
                    "panels": [
                        {
                            "use": "a",
                            "width": 2,
                            "bleed": ["left"],
                            "insets": [{"use": "b", "at": "top_left", "scale": 0.3}],
                        }
                    ],
                    "height": 1,
                },
                {"columns": [{"panels": [{"use": "b"}], "width": 1}], "slant": 2},
            ]
        }
    ],
}
_WRONG: tuple[Any, ...] = (
    None,
    -1,
    0,
    1.5,
    1e300,
    "",
    "x",
    True,
    [],
    [1],
    [1, 2, 3],
    [None],
    {},
    {"a": 1},
)


def _places(node: object, at: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    if at:
        yield at
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _places(value, (*at, key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _places(value, (*at, index))


def _wrong_documents(base: dict[str, Any]) -> Iterator[str]:
    for place in _places(base):
        for wrong in _WRONG:
            document = copy.deepcopy(base)
            node: Any = document
            for step in place[:-1]:
                node = node[step]
            node[place[-1]] = wrong
            yield json.dumps(document)


@pytest.mark.parametrize("base", [_PANEL, _SCENE], ids=["panel", "scene"])
def test_no_wrong_value_anywhere_is_said_in_the_librarys_words(base: dict[str, Any]) -> None:
    """Every place of a document, given every kind of wrong value."""
    said = 0
    for text in _wrong_documents(base):
        for item in _found(text, "json"):
            said += 1
            assert not _library_words(item.message), (item.rule, item.path, item.message)
    assert said > 500


def test_each_example_is_a_value_the_language_takes() -> None:
    """A message says to write it, so it can be pasted."""
    documents = {
        "size": "panel: {EXAMPLE}\n",
        "number size": "lettering: {EXAMPLE}\n",
        "margin": "panel: {EXAMPLE}\n",
        "marks": "cast: {a: {reference: alice, EXAMPLE}}\n",
        "staging": "cast: {alice: {reference: alice}, bob: {reference: bob}}\nEXAMPLE\n",
        "script": "cast: {alice: {reference: alice}}\nEXAMPLE\n",
        "masses": "setting: {EXAMPLE}\n",
        "pages": "panels: {a: {}}\nEXAMPLE\n",
        "tiers": "panels: {a: {}}\npages: [{EXAMPLE}]\n",
        "panels": "panels: {a: {}}\npages: [{tiers: [{EXAMPLE}]}]\n",
        "columns": "panels: {a: {}}\npages: [{tiers: [{EXAMPLE}]}]\n",
        "insets": "panels: {a: {}, b: {}}\npages: [{tiers: [{panels: [{use: a, EXAMPLE}]}]}]\n",
        "gutter": "panels: {a: {}}\npage: {EXAMPLE}\n",
        "tier_gutter": "panels: {a: {}}\npage: {EXAMPLE}\n",
        "height": "panels: {a: {}}\npages: [{tiers: [{EXAMPLE, panels: [{use: a}]}]}]\n",
        "width": "panels: {a: {}}\npages: [{tiers: [{panels: [{use: a, EXAMPLE}]}]}]\n",
        "scale": (
            "panels: {a: {}, b: {}}\n"
            "pages: [{tiers: [{panels: [{use: a, insets: [{use: b, at: top_left, "
            "EXAMPLE}]}]}]}]\n"
        ),
        "slant": "panels: {a: {}}\npages: [{tiers: [{EXAMPLE, panels: [{use: a}]}]}]\n",
        "rotate": "cast: {a: {reference: alice}}\nscript: [{sfx: {text: BANG, EXAMPLE}}]\n",
        "arc": "cast: {a: {reference: alice}}\nscript: [{sfx: {text: BANG, EXAMPLE}}]\n",
        "by": "cast: {alice: {reference: alice}}\nscript: [{say: {EXAMPLE, text: Hi}}]\n",
        "text": "cast: {alice: {reference: alice}}\nscript: [{say: {by: alice, EXAMPLE}}]\n",
        "reference": "cast: {a: {EXAMPLE}}\n",
        "pose": "cast: {a: {reference: alice, EXAMPLE}}\n",
        "expression": "cast: {a: {reference: alice, EXAMPLE}}\n",
        "use": "panels: {a: {}}\npages: [{tiers: [{panels: [{EXAMPLE}]}]}]\n",
        "description": "EXAMPLE\n",
        "from": "cast: {bob: {reference: bob}}\nscript: [{sfx: {text: BANG, EXAMPLE}}]\n",
        "kind": "setting: {masses: [{EXAMPLE}]}\n",
        "at": "panels: {a: {}, b: {}}\n"
        "pages: [{tiers: [{panels: [{use: a, insets: [{use: b, scale: 0.3, EXAMPLE}]}]}]}]\n",
        "regular": "lettering: {font: {EXAMPLE}}\n",
        "panel": "EXAMPLE\n",
        "camera": "EXAMPLE\n",
        "setting": "EXAMPLE\n",
        "lettering": "EXAMPLE\n",
        "cast": "EXAMPLE\n",
        "page": "panels: {a: {}}\nEXAMPLE\n",
        "font": "lettering: {EXAMPLE}\n",
    }
    numbers = {"number size" if key == "size" else key for key in NUMBER_EXAMPLES}
    written = {**EXAMPLES, **{key: NUMBER_EXAMPLES[key.split()[-1]] for key in numbers}}
    assert EXAMPLES["gutter"] == NUMBER_EXAMPLES["gutter"]
    for name, value in written.items():
        key = name.split()[-1]
        example = f"{key}: {value}"
        if key == "font":
            example = value[1:-1]
        text = documents[name].replace("EXAMPLE", example)
        found = [
            item
            for item in diagnose_source(text)
            if item.rule in {"invalid-field", "missing-field", "unknown-key", "syntax"}
        ]
        assert found == [], (name, text, [item.message for item in found])


def test_a_summary_and_its_findings_say_the_same() -> None:
    with pytest.raises(ValidationError) as caught:
        PanelIR.model_validate({"camera": {"shot": "closeup"}})
    (error,) = errors_of(caught.value, model=PanelIR)
    assert error["msg"] in summarise(caught.value, model=PanelIR)
