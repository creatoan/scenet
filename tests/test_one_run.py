"""#369: one mistake gives one finding, and one run reports every fault.

`check` promises to report every fault at once. Validation stops after the first stage that
fails, so a document with faults in different stages reports only the first stage's. These
tests hold the promise with fixtures. Those that fail today are strict xfails, for the
fixing PR to unmark.
"""

from pathlib import Path
from typing import Any

import pytest

from scenet import PanelSyntaxError, parse_panel
from scenet.diagnostics import diagnose_file, diagnose_source
from tests.puppets import KID_PATH, kid

FIVE_FAULTS = """\
panel: {size: [420, 560]}
setting: {place: moon}
cast:
  alice: {reference: alise}
  bob: {reference: bob, pose: pointng, pos: left_third}
script:
  - say: {text: Hello}
"""

#: Twelve typical mistakes, each of a different stage or a different place: the baseline
#: that took nine rounds over MCP (#349). A round is one `check` run.
TWELVE_MISTAKES = """\
panel: {size: [420, 560]}
camra: {shot: close_up}
camera: {shot: closeup}
setting: {place: moon}
cast:
  alice: {reference: alise}
  bob: {reference: bob, pose: pointng}
  carol: {reference: alice, expression: happpy}
  dave: {reference: bob, at: left}
staging:
  - alice is left of bob
script:
  - say: {text: Hello}
  - say: {by: Maya, text: Hi}
  - say: {by: narrator, text: Hi}
  - say: {by: bob, text: Hi, kind: narration}
"""

SPEAKER_FOR_BY = """\
panel: {size: [420, 560]}
cast:
  alice: {reference: alice}
script:
  - say: {speaker: alice, text: Hello}
"""


def _errors(text: str) -> list[str]:
    return [f"{f.rule}: {f.message}" for f in diagnose_source(text) if f.level == "error"]


def test_five_faults_from_five_stages_give_five_findings_in_one_run() -> None:
    found = _errors(FIVE_FAULTS)
    assert len(found) == 5, found


def test_speaker_written_for_by_is_one_finding_naming_both_keys() -> None:
    found = _errors(SPEAKER_FOR_BY)
    assert len(found) == 1, found
    assert "speaker" in found[0]
    assert "by" in found[0]


@pytest.mark.parametrize(
    ("say", "found"),
    [
        (
            "{speaker: alice, txt: Hello}",
            [
                ("unknown-key", ("script", 0, "say", "speaker")),
                ("unknown-key", ("script", 0, "say", "txt")),
            ],
        ),
        (
            "{speaker: alice, by: alice, text: Hello}",
            [("unknown-key", ("script", 0, "say", "speaker"))],
        ),
    ],
    ids=["beside-another-unknown-key", "beside-by"],
)
def test_speaker_stands_for_by_only_where_by_is_missing(
    say: str, found: list[tuple[str, tuple[str | int, ...]]]
) -> None:
    text = SPEAKER_FOR_BY.replace("{speaker: alice, text: Hello}", say)
    assert _found(text) == found
    messages = [item.message for item in diagnose_source(text)]
    assert ("did you mean 'by' for 'speaker'?" in messages[0]) is (len(found) == 2)


def test_twelve_mistakes_give_twelve_findings_in_one_run() -> None:
    found = _errors(TWELVE_MISTAKES)
    assert len(found) == 12, found


# --- The reduced panel (#369, YAML) ---------------------------------------------------------
#
# A fault is reported, then deleted from a copy of the panel, and what is left is checked
# again: a later stage sees every part of the document no earlier fault was in.


def _found(text: str, **kwargs: Any) -> list[tuple[str, tuple[str | int, ...]]]:
    return [(item.rule, item.path) for item in diagnose_source(text, **kwargs)]


def test_the_five_faults_are_each_at_their_own_place() -> None:
    found = _found(FIVE_FAULTS)
    assert sorted(found) == sorted(
        [
            ("unknown-place", ("setting", "place")),
            ("unknown-puppet", ("cast", "alice", "reference")),
            ("unknown-pose", ("cast", "bob", "pose")),
            ("unknown-key", ("cast", "bob", "pos")),
            ("missing-field", ("script", 0, "say", "by")),
        ]
    )


def test_a_later_finding_keeps_its_index_when_an_earlier_entry_is_deleted() -> None:
    text = (
        "cast: {alice: {reference: alice}}\n"
        "script:\n"
        "  - say: {text: No speaker}\n"
        "  - say: {by: alice, text: Fine}\n"
        "  - say: {by: alice, text: Kanji 漢}\n"
    )
    assert _found(text) == [
        ("missing-field", ("script", 0, "say", "by")),
        ("missing-glyph", ("script", 2, "say", "text")),
    ]


def test_a_later_staging_fault_keeps_its_index() -> None:
    text = (
        "cast: {alice: {reference: alice}, bob: {reference: bob}}\n"
        "staging:\n"
        "  - alice floats over bob\n"
        "  - alice left_of bob\n"
        "  - bob hovers by alice\n"
    )
    found = _found(text)
    assert [path for _, path in found] == [("staging", 0), ("staging", 2)], found


def test_a_deleted_pose_is_not_also_a_pose_the_puppet_lacks(tmp_path: Path) -> None:
    # Deleted, the pose falls back to the puppet's default. The design note asked for a
    # puppet without `standing_neutral`, but a puppet file must declare it (`puppet-file`),
    # so the fall-back always resolves: what is held here is that nothing is said of it.
    puppets = tmp_path / "puppets"
    puppets.mkdir()
    (puppets / "kid.puppet.yaml").write_text(kid(), encoding="utf-8")
    document = tmp_path / "kid.panel.yaml"
    document.write_text(f"cast:\n  kid: {{reference: {KID_PATH}, pose: [up]}}\n", encoding="utf-8")
    assert [(item.rule, item.path) for item in diagnose_file(document)] == [
        ("invalid-field", ("cast", "kid", "pose"))
    ]


def test_a_cast_member_that_is_no_mapping_is_not_also_an_unknown_speaker() -> None:
    text = "cast: {alice: 5}\nscript:\n  - say: {by: alice, text: Hi}\n"
    assert _found(text) == [("invalid-field", ("cast", "alice"))]


@pytest.mark.parametrize(
    "member",
    [
        pytest.param(
            "5",
            id="not-a-mapping",
        ),
        pytest.param("{reference: alice, figure: ana}", id="puppet-and-figure"),
    ],
)
def test_an_unknown_actor_beside_a_member_deleted_whole_is_still_reported(member: str) -> None:
    # Only the deleted member's own name is the deletion's doing: `c` is nobody, as written.
    text = f"cast: {{a: {member}, b: {{reference: bob}}}}\nstaging: [a left_of c, b left_of a]\n"
    found = diagnose_source(text)
    assert [item.path for item in found][1:] == [("staging", 0)], found
    assert "'c'" in found[1].message


def test_a_bad_picture_beside_figures_is_one_finding() -> None:
    text = "cast: {a: {figure: a}}\nsetting: {image: 5}\n"
    assert [rule for rule, _ in _found(text)] == ["image-file"]


def test_letters_are_not_checked_against_a_face_the_reduction_took_away() -> None:
    # `lettering` is deleted for its fault, so the shipped face would stand in: whatever it
    # lacks is not the author's to hear about.
    text = (
        "lettering: {size: nine}\n"
        "cast: {alice: {reference: alice}}\n"
        "script:\n  - say: {by: alice, text: Kanji 漢}\n"
    )
    assert [rule for rule, _ in _found(text)] == ["invalid-field"]


def test_a_bad_name_in_a_default_is_reported_once_beside_a_field_fault() -> None:
    text = (
        "cast: {alice: {reference: alise}}\n"
        "panels:\n"
        "  one: {script: [{say: {by: alice, text: Hi}}]}\n"
        "  two: {camera: {shot: 5}}\n"
    )
    found = _found(text)
    assert [rule for rule, _ in found].count("unknown-puppet") == 1, found
    assert "invalid-field" in [rule for rule, _ in found]


def test_the_same_document_gives_the_same_findings() -> None:
    assert diagnose_source(TWELVE_MISTAKES) == diagnose_source(TWELVE_MISTAKES)
    assert diagnose_source(FIVE_FAULTS) == diagnose_source(FIVE_FAULTS)


# --- Checks across fields, after a field fault (#369, #349) ----------------------------------
#
# Who is in the cast, and the order staging gives it, are read across the panel: once the
# fields are valid. A field fault does not hide them, nor does the first name nobody casts
# hide the next.


def test_a_field_fault_does_not_hide_an_unknown_speaker() -> None:
    text = (
        "camera: {shot: 5}\n"
        "cast: {alice: {reference: alice}}\n"
        "script:\n  - say: {by: maya, text: Hi}\n"
    )
    assert _found(text) == [
        ("invalid-field", ("camera", "shot")),
        ("unknown-actor", ("script", 0, "say", "by")),
    ]


TWO_UNKNOWN_SPEAKERS = """\
cast: {alice: {reference: alice}}
script:
  - say: {by: maya, text: Hi}
  - sfx: {text: BANG, from: zed}
  - say: {by: nobody, text: Hi}
"""


def test_every_unknown_name_is_a_finding_of_its_own() -> None:
    assert _found(TWO_UNKNOWN_SPEAKERS) == [
        ("unknown-actor", ("script", 0, "say", "by")),
        ("unknown-actor", ("script", 1, "sfx", "from")),
        ("unknown-actor", ("script", 2, "say", "by")),
    ]


def test_the_library_still_refuses_the_first_unknown_name() -> None:
    with pytest.raises(PanelSyntaxError, match="script entry 0 is spoken by unknown actor 'maya'"):
        parse_panel(TWO_UNKNOWN_SPEAKERS)


def test_a_staging_relation_naming_two_unknown_actors_is_one_finding() -> None:
    text = "cast: {alice: {reference: alice}}\nstaging: [x left_of y]\n"
    found = diagnose_source(text)
    assert [(item.rule, item.path) for item in found] == [("unknown-actor", ("staging", 0))]
    assert "'x'" in found[0].message
    assert "'y'" in found[0].message


@pytest.mark.parametrize(
    "cast", ["{alice: 5}", "{alice: 5, bob: {reference: bob}}"], ids=["alone", "beside-another"]
)
def test_a_member_cut_for_a_field_fault_is_known_but_somebody_never_cast_is_not(
    cast: str,
) -> None:
    text = (
        f"cast: {cast}\n"
        "script:\n  - say: {by: alice, text: Hi}\n  - say: {by: maya, text: Hi}\n"
    )
    assert _found(text) == [
        ("invalid-field", ("cast", "alice")),
        ("unknown-actor", ("script", 1, "say", "by")),
    ]


def test_a_cast_cut_whole_leaves_no_name_to_judge() -> None:
    text = "cast: 5\nscript:\n  - say: {by: alice, text: Hi}\n  - say: {by: maya, text: Hi}\n"
    assert _found(text) == [("invalid-field", ("cast",))]


def test_a_member_of_a_cast_in_the_list_form_cut_for_a_field_fault_is_known() -> None:
    text = (
        "cast:\n  - {id: alice, reference: alice, figure: ana}\n  - {id: bob, reference: bob}\n"
        "staging: [bob looking_at alice]\n"
        "script:\n  - say: {by: alice, text: Hi}\n"
    )
    assert [rule for rule, _ in _found(text)] == ["conflicting-cast"]


def test_a_speaker_whose_off_panel_was_cut_is_still_somebody_to_look_at() -> None:
    text = (
        "cast: {a: {reference: alice}}\n"
        "staging: [a looking_at carol]\n"
        "script:\n  - say: {by: carol, text: Hi, off_panel: 5}\n"
    )
    assert _found(text) == [("invalid-field", ("script", 0, "say", "off_panel"))]


def test_a_cycle_an_unknown_actor_and_a_field_fault_are_three_findings() -> None:
    text = (
        "camera: {shot: 5}\n"
        "cast: {a: {reference: alice}, b: {reference: bob}}\n"
        "staging: [a left_of b, b left_of a, a left_of zed]\n"
    )
    assert sorted(_found(text)) == [
        ("invalid-field", ("camera", "shot")),
        ("ordering-cycle", ("staging", 1)),
        ("unknown-actor", ("staging", 2)),
    ]


def test_a_cycle_and_an_unknown_actor_in_a_valid_panel_are_two_findings() -> None:
    text = (
        "cast: {a: {reference: alice}, b: {reference: bob}}\n"
        "staging: [a left_of zed, a in_front_of b, b in_front_of a]\n"
    )
    assert _found(text) == [
        ("unknown-actor", ("staging", 0)),
        ("ordering-cycle", ("staging", 2)),
    ]


def test_figures_are_not_judged_once_the_cast_was_cut() -> None:
    # `a`'s figure cut, `a` would be a puppet beside a figure: the cut's doing, not the author's.
    text = "cast: {a: {figure: [x]}, b: {figure: b}}\n"
    assert _found(text) == [
        ("invalid-field", ("cast", "a", "figure")),
        ("unknown-figure", ("cast", "b", "figure")),
    ]


def test_a_mixed_cast_is_still_judged_once_a_puppet_key_is_cut_from_a_figure() -> None:
    # Cutting `facing` leaves who is a puppet and who is a figure as written.
    text = "cast: {a: {reference: alice}, b: {figure: ana, facing: left}}\n"
    assert sorted(_found(text)) == [
        ("conflicting-cast", ("cast", "a", "reference")),
        ("conflicting-cast", ("cast", "b", "facing")),
        ("unknown-figure", ("cast", "b", "figure")),
    ]


def test_who_makes_a_sound_is_judged_in_a_line_left_once_a_key_is_cut() -> None:
    # Only `size` goes: the line stays, and still names somebody nobody casts.
    text = (
        "cast: {a: {reference: alice}}\n"
        "script:\n  - sfx: {text: BANG, from: zed, size: [x]}\n  - sfx: {text: BOOM, from: kim}\n"
    )
    assert _found(text) == [
        ("unknown-actor", ("script", 0, "sfx", "from")),
        ("invalid-field", ("script", 0, "sfx", "size")),
        ("unknown-actor", ("script", 1, "sfx", "from")),
    ]


def test_who_speaks_in_a_line_cut_for_its_own_fault_is_not_judged_but_the_next_is() -> None:
    text = (
        "cast: {a: {reference: alice}}\n"
        "script:\n  - say: {by: zed, text: [x]}\n  - say: {by: kim, text: Hi}\n"
    )
    assert _found(text) == [
        ("invalid-field", ("script", 0, "say", "text")),
        ("unknown-actor", ("script", 1, "say", "by")),
    ]


# A member keeps its place in the order when only part of it was cut, and so does a
# member whose line was: only a name the cast no longer holds leaves the order.
_CYCLE = "staging: [a left_of b, b left_of a]\n"


@pytest.mark.parametrize(
    ("text", "fault"),
    [
        (
            "cast: {a: {reference: alice, pose: [x]}, b: {reference: bob}}\n" + _CYCLE,
            ("invalid-field", ("cast", "a", "pose")),
        ),
        (
            "cast:\n  - {id: a, reference: alice, pose: [x]}\n  - {id: b, reference: bob}\n"
            + _CYCLE,
            ("invalid-field", ("cast", 0, "pose")),
        ),
        (
            "cast: {a: {reference: alice}, b: {reference: bob}}\n"
            + _CYCLE
            + "script:\n  - say: {by: a, text: [x]}\n",
            ("invalid-field", ("script", 0, "say", "text")),
        ),
    ],
    ids=["member-key-cut", "list-member-key-cut", "speaker-line-cut"],
)
def test_a_cycle_between_members_still_cast_is_found_beside_a_cut(
    text: str, fault: tuple[str, tuple[str | int, ...]]
) -> None:
    assert sorted(_found(text)) == sorted([fault, ("ordering-cycle", ("staging", 1))])


def test_a_name_spoken_in_a_line_cut_is_still_unknown_in_the_next() -> None:
    text = (
        "cast: {a: {reference: alice}}\n"
        "script:\n  - say: {by: maya, text: [x]}\n  - say: {by: maya, text: Hi}\n"
    )
    assert _found(text) == [
        ("invalid-field", ("script", 0, "say", "text")),
        ("unknown-actor", ("script", 1, "say", "by")),
    ]


@pytest.mark.parametrize(
    ("off_panel", "looked_at"),
    [("true", []), ("left", []), ("false", [("unknown-actor", ("staging", 0))])],
)
def test_a_line_cut_makes_its_speaker_somebody_to_look_at_only_if_heard_from_off_panel(
    off_panel: str, looked_at: list[tuple[str, tuple[str | int, ...]]]
) -> None:
    text = (
        "cast: {a: {reference: alice}}\n"
        "staging: [a looking_at carol]\n"
        f"script:\n  - say: {{by: carol, text: [x], off_panel: {off_panel}}}\n"
    )
    assert sorted(_found(text)) == sorted(
        [("invalid-field", ("script", 0, "say", "text")), *looked_at]
    )
