"""`scenet check` resolves a cast against the library it is given, at every step (#345).

`diagnose_file`, `diagnose_source` and `diagnose_script` take a puppet library, and hand it
on to each check and, with `deep`, to the compiler. The mutation run found that dropping it
at any of those steps went unnoticed: every test used the shipped puppets, which are what a
dropped library falls back to. Here the library holds one puppet the shipped one does not,
so a step that loses it finds a puppet nobody wrote.
"""

import dataclasses
import hashlib
import json
from pathlib import Path

import pytest

import scenet
from scenet.assets.contract import PuppetLibrary, PuppetSpec
from scenet.diagnostics import diagnose_file, diagnose_script, diagnose_source
from tests.images import contract, png
from tests.test_diagnostics import _FEATURELESS_PUPPET  # pyright: ignore[reportPrivateUsage]

PANEL = """\
panel: {size: [900, 600]}
cast: {a: {reference: plain}}
script: [{say: {by: a, text: "Hello."}}]
"""

SCENE = """\
panel: {size: [900, 600]}
cast: {a: {reference: plain}}
panels:
  one: {script: [{say: {by: a, text: "Hello."}}]}
  two: {over: one}
"""

PAGED = SCENE + "pages:\n  - tiers:\n      - panels: [one, two]\n"

SCRIPT = """\
---
panel: {size: [900, 600]}
cast: {A: {reference: plain}}
---
PANEL 1
A
Hello.
"""


VOICE = """---
panel: {size: [900, 600]}
cast: {A: {reference: plain}, B: {reference: plain}}
---
PANEL 1
A
Hello?

B (OP)
Out here.
"""


@pytest.fixture(scope="module")
def library() -> PuppetLibrary:
    return PuppetLibrary({"plain": PuppetSpec.model_validate(_FEATURELESS_PUPPET)})


@pytest.mark.parametrize("deep", [False, True], ids=["checked", "deep"])
class TestEveryStepUsesTheLibrary:
    @pytest.mark.parametrize("text", [PANEL, SCENE, PAGED], ids=["panel", "scene", "paged"])
    def test_a_document(self, library: PuppetLibrary, text: str, deep: bool):
        assert diagnose_source(text, library=library, deep=deep) == []

    def test_a_script(self, library: PuppetLibrary, deep: bool):
        assert diagnose_script(SCRIPT, library=library, deep=deep) == []

    def test_a_script_with_a_voice_no_panel_draws(self, library: PuppetLibrary, deep: bool):
        """B is heard from off panel only, so no panel's cast holds them: they are checked
        on their own, against the same library."""
        assert diagnose_script(VOICE, library=library, deep=deep) == []

    @pytest.mark.parametrize(
        ("name", "text"),
        [("one.panel.yaml", PANEL), ("book.scene.yaml", PAGED), ("comic.script", SCRIPT)],
    )
    def test_a_file(self, library: PuppetLibrary, tmp_path: Path, name: str, text: str, deep: bool):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8", newline="\n")
        assert diagnose_file(path, library=library, deep=deep) == []


def test_without_it_the_puppet_is_unknown():
    """What each test above would see if a step lost the library."""
    assert [item.rule for item in diagnose_source(PANEL)] == ["unknown-puppet"]
    assert [item.rule for item in diagnose_script(SCRIPT)] == ["unknown-puppet"]


class TestAPuppetWithNoDrawnParts:
    """A puppet file need not draw anything but a face. Its silhouette is then a line
    between two joints, and balloon placement made a polygon of it, which shapely refuses
    with a `ValueError` -- out of `scenet build`, not as a finding. Found by these tests."""

    def test_it_compiles_and_speaks(self, library: PuppetLibrary):
        result = scenet.compile_panel(PANEL, library=library)
        (balloon,) = result.core.balloons
        assert balloon.speaker == "a"

    def test_lettering_sees_its_face_alone(self, library: PuppetLibrary):
        result = scenet.compile_panel(PANEL, library=library)
        (actor,) = result.core.actors
        speaker = result.core.speaker("a")
        assert speaker.face == actor.face_exclusion


class TestTheFindingsAPI:
    """What a caller of the functions gets without asking for more (#345)."""

    def test_a_file_is_checked_without_compiling_unless_asked(self):
        """`deep` is off by default: the panel below only fails once compiled."""
        corpus = Path(__file__).parent / "rule_corpus"
        assert diagnose_file(corpus / "balloon-placement.panel.yaml") == []

    def test_a_finding_with_no_file_has_a_fingerprint_of_its_rule_and_path_alone(self):
        """Checked as text -- the playground, a model over MCP -- a finding names no file,
        and its fingerprint is of its rule and path alone: its path as JSON, so that a
        name holding a dot is not another path's steps."""
        (finding,) = diagnose_source("cast: {a: {reference: nobody}}\n")
        assert finding.source is None
        parts = [finding.rule, '["cast","a","reference"]', ""]
        expected = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]
        assert finding.fingerprint() == expected

    def test_a_name_out_of_ascii_enters_the_fingerprint_as_it_is_written(self):
        """A cast name in any script is a step of the path, hashed as its own characters
        and not as `\\u` escapes of them."""
        (finding,) = diagnose_source("cast: {エマ: {reference: nobody}}\n")
        assert finding.path == ("cast", "エマ", "reference")
        parts = [finding.rule, '["cast","エマ","reference"]', ""]
        expected = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]
        assert finding.fingerprint() == expected

    def test_a_reworded_finding_keeps_its_fingerprint(self):
        """The wording of a message is not a contract (#366): rewording it must not
        re-raise every code-scanning alert it stands for."""
        (finding,) = diagnose_source("cast: {a: {reference: nobody}}\n")
        reworded = dataclasses.replace(finding, message="other")
        assert reworded.fingerprint() == finding.fingerprint()

    def test_no_two_findings_of_one_document_share_a_fingerprint(self):
        """Without the message, the path alone tells two findings of one rule apart: two
        that shared a fingerprint would be one alert. Every finding the goldens hold."""
        golden = Path(__file__).parent / "golden" / "findings.json"
        held: dict[str, list[dict[str, object]]] = json.loads(golden.read_text(encoding="utf-8"))
        shared = {
            document: prints
            for document, findings in held.items()
            if len(prints := [item["fingerprint"] for item in findings]) != len(set(prints))
        }
        assert sum(len(findings) for findings in held.values()) > 100
        assert shared == {}

    @pytest.mark.parametrize(
        ("text", "paths"),
        [
            (
                "---\ncast: {ALICE: {reference: alice}}\n---\n"
                "BOB\nhello there\n\nBOB\nagain\n\nPANEL 1\nALICE\nHi.\n",
                [("outside", "BOB", 0), ("outside", "BOB", 1)],
            ),
            (
                "---\ncast: {ALICE: {reference: alice}}\n---\n"
                "BOB\nhello there\n\n"
                "PAGE ONE\nBOB\nagain\n\nPANEL 1\nALICE\nHi.\n\n"
                "PAGE TWO\nBOB\nonce more\n\nPANEL 1\nALICE\nHey.\n",
                [
                    ("outside", "BOB", 0),
                    ("page", "1", 0, "outside", "BOB", 0),
                    ("page", "2", 0, "outside", "BOB", 0),
                ],
            ),
            (
                "---\ncast: {ALICE: {reference: alice}}\n---\n"
                "PAGE 1\nBOB\nhi\n\nPANEL 1\nALICE\nHi.\n\n"
                "PAGE 1\nBOB\nho\n\nPANEL 2\nALICE\nHo.\n",
                [
                    ("page", "1", 0, "outside", "BOB", 0),
                    ("page", "1", 1, "outside", "BOB", 0),
                ],
            ),
        ],
        ids=[
            "twice-before-the-first-panel",
            "before-the-first-panel-and-on-two-pages",
            "on-two-pages-of-one-label",
        ],
    )
    def test_a_loose_cue_s_note_names_the_stretch_it_is_in(
        self, text: str, paths: list[tuple[str | int, ...]]
    ):
        """A cue outside any panel is noted at a path that names where it is -- before
        any page, or on its page -- and which of that name's cues there it is: two such
        notes are never one alert."""
        noted = [item for item in diagnose_script(text) if item.rule == "looks-like-dialogue"]
        assert [item.path for item in noted] == paths
        assert len({item.fingerprint() for item in noted}) == len(paths)

    @pytest.mark.parametrize(
        ("text", "paths"),
        [
            (
                "---\ncast: {ALICE: {reference: alice}}\n---\n"
                "PAGE 1 (two panels)\n\nPAGE 1 (two panels)\nPANEL 1\nALICE\nHi.\n",
                [("page", "1", 0), ("page", "1", 1)],
            ),
            (
                "---\ncast: {ALICE: {reference: alice}}\n---\n"
                "PAGE ONE (two panels)\n\nPAGE 1 (three panels)\nPANEL 1\nALICE\nHi.\n",
                [("page", "1", 0), ("page", "1", 1)],
            ),
        ],
        ids=["one-label-twice", "one-label-in-words-and-in-digits"],
    )
    def test_a_page_s_count_note_names_which_page_of_its_label_it_is(
        self, text: str, paths: list[tuple[str | int, ...]]
    ):
        """Two pages may share a label: each one's `panel-count` note has its own path, the
        label then which page of that label it is, so the two are never one alert."""
        noted = [item for item in diagnose_script(text) if item.rule == "panel-count"]
        assert [item.path for item in noted] == paths
        assert len({item.fingerprint() for item in noted}) == len(paths)

    @pytest.mark.parametrize("deep", [False, True], ids=["shallow", "deep"])
    def test_two_dropped_relations_of_one_panel_each_name_their_own_entry(self, deep: bool):
        """A relation the panel's `null` cast drops and one its off-panel speaker drops are
        each at the index they have in the staging as inherited, so the two notes of one panel
        are never one alert."""
        text = (
            "---\ncast:\n  ALICE: {reference: alice}\n  BOB: {reference: bob}\n"
            "  CAROL: {reference: alice}\n"
            "staging: [CAROL left_of BOB, ALICE left_of BOB]\n---\n"
            "PANEL 1\n@cast: {BOB: {}, CAROL: null}\nALICE (OP)\nHello.\n"
        )
        noted = [
            item for item in diagnose_script(text, deep=deep) if item.rule == "dropped-relation"
        ]
        assert [item.path for item in noted] == [
            ("panels", "1", "staging", 0),
            ("panels", "1", "staging", 1),
        ]

    @pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
    def test_two_relations_dropped_with_one_actor_are_two_notes_with_two_paths(self, deep: bool):
        """A panel that leaves `c` out drops every relation naming `c`: each note's path
        is its relation's entry in `staging`, not `c`'s cast entry, so two such notes
        are never one alert."""
        text = (
            "panel: {size: [900, 600]}\n"
            "cast: {a: {reference: plain}, b: {reference: plain}, c: null}\n"
            "staging: [c left_of b, c right_of b]\n"
            "script: [{say: {by: a, text: Hello.}}]\n"
        )
        noted = [
            item for item in diagnose_source(text, deep=deep) if item.rule == "dropped-relation"
        ]
        assert [item.path for item in noted] == [("staging", 0), ("staging", 1)]
        assert len({item.fingerprint() for item in noted}) == 2

    @pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
    def test_a_default_s_fault_found_in_two_ways_is_one_alert_at_the_default(self, deep: bool):
        """`staging` is written once and each panel finds its own fault in it: panel one
        casts only `alice`, so `bob` is unknown there; panel two, the other way round. It
        is one fault in one place, so one finding at the default's own path, which says
        each panel's message: its fingerprint never depends on what the panels hold."""
        text = (
            "panel: {size: [900, 600]}\n"
            "staging: [alice left_of bob]\n"
            "panels:\n"
            "  p1: {cast: {alice: {reference: alice}}, script: [{say: {by: alice, text: Hi.}}]}\n"
            "  p2: {cast: {bob: {reference: bob}}, script: [{say: {by: bob, text: Hi.}}]}\n"
        )
        (noted,) = (
            item for item in diagnose_source(text, deep=deep) if item.rule == "unknown-actor"
        )
        assert noted.path == ("staging", 0)
        assert "unknown actor 'bob'" in noted.message
        assert "in panel p2: " in noted.message
        assert "unknown actor 'alice'" in noted.message.split("; in panel p2: ")[1]

    @pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
    def test_a_pose_two_references_lack_is_one_alert_at_the_default(self, deep: bool):
        """A pose no puppet has is one fault of the default `alice`; panel two changes
        the reference to `bob`, whose message then names `bob`. One finding, at the
        default, naming both."""
        text = (
            "panel: {size: [900, 600]}\n"
            "cast: {alice: {reference: alice, pose: nosuchpose}}\n"
            "panels:\n"
            "  p1: {script: [{say: {by: alice, text: Hi.}}]}\n"
            "  p2: {cast: {alice: {reference: bob}}, script: [{say: {by: alice, text: Hi.}}]}\n"
        )
        (noted,) = (
            item for item in diagnose_source(text, deep=deep) if item.rule == "unknown-pose"
        )
        assert noted.path == ("cast", "alice", "pose")
        assert noted.message.startswith("in panel p1: puppet 'alice' has no pose")
        assert "; in panel p2: puppet 'bob' has no pose" in noted.message

    def test_a_default_s_fingerprint_does_not_depend_on_what_the_panels_say(self):
        """The same fault, found by one panel or by two with other words, is one alert."""
        one = (
            "panel: {size: [900, 600]}\n"
            "cast: {alice: {reference: alice, pose: nosuchpose}}\n"
            "panels:\n"
            "  p1: {script: [{say: {by: alice, text: Hi.}}]}\n"
        )
        two = (
            one
            + "  p2: {cast: {alice: {reference: bob}}, script: [{say: {by: alice, text: Hi.}}]}\n"
        )
        prints = {
            text: [
                item.fingerprint() for item in diagnose_source(text) if item.rule == "unknown-pose"
            ]
            for text in (one, two)
        }
        assert prints[one] == prints[two]
        assert len(prints[one]) == 1

    @pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
    @pytest.mark.parametrize(
        ("text", "rule", "path", "also"),
        [
            (
                "---\ncast: {ALICE: {reference: alice, pose: nosuchpose}}\n---\n"
                "PANEL 1\nALICE\nHi.\n\n"
                "PANEL 2\n@cast: {ALICE: {reference: bob}}\nALICE\nHo.\n",
                "unknown-pose",
                ("cast", "ALICE", "pose"),
                "; in panel 2: puppet 'bob' has no pose",
            ),
            (
                "---\nstaging: [ALICE left_of BOB]\n---\n"
                "PANEL 1\n@cast: {ALICE: {reference: alice}}\nALICE\nHi.\n\n"
                "PANEL 2\n@cast: {BOB: {reference: bob}}\nBOB\nHo.\n",
                "unknown-actor",
                ("staging", 0),
                "; in panel 2: staging relation 'left_of' names unknown actor 'ALICE'",
            ),
        ],
        ids=["a-pose-two-references-lack", "a-relation-two-panels-cast-differently"],
    )
    def test_a_script_default_s_fault_found_in_two_ways_is_one_alert(
        self, text: str, rule: str, path: tuple[str | int, ...], also: str, deep: bool
    ):
        """The same in a comic script: a fault in the front matter that panels find with
        different messages is one finding at the front matter's path, naming each."""
        (noted,) = (item for item in diagnose_script(text, deep=deep) if item.rule == rule)
        assert noted.path == path
        assert also in noted.message

    @pytest.mark.parametrize("deep", [False, True], ids=["cheap", "deep"])
    def test_a_fault_in_a_contract_is_one_alert_however_many_panels_read_it(
        self, tmp_path: Path, deep: bool
    ):
        """A default picture's contract has one fault, and a default relation names an actor
        no panel casts. Each panel's check rebases the findings it reads back onto the
        panel, but not one in another file: that is at its line in the contract, once."""
        (tmp_path / "art").mkdir()
        (tmp_path / "art" / "bad.png").write_bytes(png(300, 200))
        (tmp_path / "art" / "bad.art.yaml").write_bytes(
            contract((300, 200), {"ana": {"face": {"center": [10, 10], "radius": 0}}})
        )
        text = (
            "setting: {image: art/bad.png}\n"
            "cast: {a: {figure: ana}}\n"
            "staging: [a looking_at ghost]\n"
            "panels:\n  p1: {}\n  p2: {}\n"
        )
        document = tmp_path / "x.scene.yaml"
        document.write_text(text, encoding="utf-8")
        noted = [
            item for item in diagnose_file(document, deep=deep) if item.rule == "artwork-contract"
        ]
        assert [(item.path, item.source) for item in noted] == [
            ((), tmp_path / "art" / "bad.art.yaml")
        ]

    def test_one_fault_of_a_default_found_by_two_panels_is_still_one_alert(self):
        """Two panels that read the same wrong default find the same fault: it is
        reported once, at the default."""
        text = (
            "panel: {size: [900, 600]}\n"
            "cast: {alice: {reference: alice, pose: nosuchpose}}\n"
            "panels:\n"
            "  p1: {script: [{say: {by: alice, text: Hi.}}]}\n"
            "  p2: {script: [{say: {by: alice, text: Hi.}}]}\n"
        )
        noted = [item for item in diagnose_source(text) if item.rule == "unknown-pose"]
        assert [item.path for item in noted] == [("cast", "alice", "pose")]
