"""A core vocabulary of poses and expressions that every puppet declares (#360).

Poses and expressions were free strings: a model invented `running` or `furious`, and only
the compiler noticed. Now a core vocabulary is normative. Every puppet, shipped or
supplied, declares all of it, so a document that keeps to it is valid with any conforming
puppet; a puppet may declare more, its own. The JSON Schema offers the core names, and
for a member whose `reference` names a shipped puppet, that puppet's names only.
"""

import re
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from pydantic import ValidationError

import scenet
from scenet.assets.contract import (
    CORE_EXPRESSIONS,
    CORE_POSES,
    DEFAULT_POSE,
    BodyPlan,
    PuppetSpec,
    default_library,
)
from scenet.cli import main
from scenet.diagnostics import diagnose_source
from scenet.safe_yaml import load
from scenet.schema import panel_schema, puppet_schema, scene_schema, strict_schema
from tests.puppets import KID, KID_PATH
from tests.strategies import dump

ROOT = Path(__file__).parent.parent
PAGE = ROOT / "docs" / "reference" / "language" / "puppet.md"
HUMAN = CORE_POSES[BodyPlan.HUMAN]


def _errors(schema: dict[str, Any], document: Any) -> list[str]:
    return [error.message for error in Draft202012Validator(schema).iter_errors(document)]


def _kid() -> dict[str, Any]:
    loaded = load(KID)
    assert isinstance(loaded, dict)
    return loaded


class TestEveryPuppet:
    @pytest.mark.parametrize("name", sorted(default_library().names()))
    def test_a_shipped_puppet_declares_it_all(self, name: str):
        puppet = default_library().get(name)
        assert set(HUMAN) <= set(puppet.poses)
        assert set(CORE_EXPRESSIONS) <= set(puppet.expressions)

    def test_the_gallery_puppet_declares_it_all(self):
        puppet = PuppetSpec.model_validate(
            load((ROOT / "examples" / "gallery" / "puppets" / "pip.puppet.yaml").read_text())
        )
        assert set(HUMAN) <= set(puppet.poses)
        assert set(CORE_EXPRESSIONS) <= set(puppet.expressions)

    @pytest.mark.parametrize(
        ("old", "missing", "whose"),
        [
            (
                "  pointing: {elbow_l: -8, elbow_r: -85}\n",
                "'pointing'",
                "of the poses every person declares",
            ),
            (
                "  coy: {eyes: narrowed, mouth: small}\n",
                "'coy'",
                "of the expressions every puppet with a face declares",
            ),
        ],
        ids=["a-pose", "an-expression"],
    )
    def test_a_puppet_that_leaves_one_out_is_a_finding_in_its_file(
        self, old: str, missing: str, whose: str
    ):
        assert old in KID
        files = {KID_PATH: KID.replace(old, "").encode()}
        (found,) = diagnose_source(f"cast: {{a: {{reference: {KID_PATH}}}}}\n", base=files)
        assert found.rule == "puppet-file"
        # Sent with the document, the file is named in the finding, with its line, and the
        # finding is where the document names it.
        assert found.message.startswith(f"puppet file '{KID_PATH}', line ")
        assert found.path == ("cast", "a", "reference")
        assert missing in found.message
        assert whose in found.message

    @pytest.mark.parametrize("command", ["check", "build"])
    @pytest.mark.parametrize(
        ("what", "whose"),
        [("poses", "every person"), ("expressions", "every puppet with a face")],
    )
    def test_a_file_on_disk_is_told_what_to_add_and_not_quoted(
        self,
        command: str,
        what: str,
        whose: str,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ):
        """What it leaves out are Scenet's names. What it holds may be any file's."""
        core = HUMAN if what == "poses" else CORE_EXPRESSIONS
        kid = _kid()
        kid["name"] = "hushed"
        left_out = core[-2:]
        for name in left_out:
            del kid[what][name]
        kid[what]["whispered"] = {}
        (tmp_path / "kid.puppet.yaml").write_text(dump(kid), encoding="utf-8")
        document = tmp_path / "p.panel.yaml"
        document.write_text("cast: {a: {reference: kid.puppet.yaml}}\n", encoding="utf-8")
        output = ["-o", str(tmp_path / "p.svg")] if command == "build" else []
        assert main([command, str(document), *output]) == 1
        printed = capsys.readouterr()
        said = printed.out + printed.err
        assert (
            f": the puppet declares no '{left_out[0]}', '{left_out[1]}' of the {what} {whose} "
            f"declares: {', '.join(core)}. Add them under `{what}`; a puppet may declare more "
            f"{what} of its own"
        ) in said
        assert "hushed" not in said
        assert "whispered" not in said

    def test_one_left_out_is_it_and_not_them(self):
        kid = _kid()
        del kid["poses"]["pointing"]
        with pytest.raises(
            ValidationError, match=r"no 'pointing' of the .*\. Add it under `poses`"
        ):
            PuppetSpec.model_validate(kid)

    def test_a_puppet_may_declare_more(self):
        assert "cartwheel" in KID
        files = {KID_PATH: KID.encode()}
        source = f"cast: {{a: {{reference: {KID_PATH}, pose: cartwheel, expression: dizzy}}}}\n"
        assert diagnose_source(source, base=files) == []


@st.composite
def _puppets(draw: st.DrawFn) -> dict[str, Any]:
    """A conforming puppet: the kid, its core poses bent any way, and more of its own."""
    puppet = _kid()
    angle = st.floats(min_value=-170, max_value=170, allow_nan=False).map(lambda a: round(a, 1))
    puppet["poses"] = {
        name: {"elbow_l": draw(angle), "elbow_r": draw(angle)}
        for name in (
            *HUMAN,
            *draw(st.lists(st.sampled_from(["jump", "duck", "spin"]), unique=True)),
        )
    }
    puppet["name"] = draw(st.sampled_from(["kid", "imp", "sprite"]))
    return puppet


@settings(max_examples=25, deadline=None)
@given(
    puppet=_puppets(),
    pose=st.sampled_from(HUMAN),
    expression=st.sampled_from(CORE_EXPRESSIONS),
)
def test_a_document_of_core_names_is_valid_with_any_conforming_puppet(
    puppet: dict[str, Any], pose: str, expression: str
):
    files = {KID_PATH: dump(puppet).encode()}
    source = (
        f"cast: {{a: {{reference: {KID_PATH}, pose: {pose}, expression: {expression}}}}}\n"
        "script: [{say: {by: a, text: Hello.}}]\n"
    )
    assert diagnose_source(source, base=files) == []
    assert scenet.compile_panel(source, base=files).core.actors


class TestTheSchema:
    def test_it_refuses_an_invented_pose_for_a_shipped_puppet(self):
        document = {"cast": {"a": {"reference": "alice", "pose": "levitating"}}}
        assert _errors(panel_schema(), document)
        assert _errors(scene_schema(), {**document, "panels": {"one": {}}})

    def test_it_takes_the_core_and_a_shipped_puppets_own(self):
        for pose in HUMAN:
            assert (
                _errors(panel_schema(), {"cast": {"a": {"reference": "bob", "pose": pose}}}) == []
            )

    def test_a_supplied_puppet_may_name_any_pose(self):
        document = {"cast": {"a": {"reference": KID_PATH, "pose": "cartwheel"}}}
        assert _errors(panel_schema(), document) == []

    def test_it_offers_the_core_vocabulary(self):
        member = panel_schema()["$defs"]["CastMember"]["properties"]
        # The human core: a member's puppet file is not read by a schema, so its plan is not
        # known, and a puppet is a human unless it says otherwise.
        assert member["pose"]["anyOf"][0]["enum"] == list(HUMAN)
        assert member["expression"]["anyOf"][0]["enum"] == list(CORE_EXPRESSIONS)

    def test_the_puppet_schema_states_the_obligation(self):
        schema = puppet_schema()
        assert "poses" in schema["required"]
        assert schema["properties"]["expressions"]["required"] == list(CORE_EXPRESSIONS)
        for plan in BodyPlan:
            assert {"properties": {"poses": {"required": list(CORE_POSES[plan])}}} in [
                {"properties": {"poses": rule["then"]["properties"]["poses"]}}
                for rule in schema["allOf"]
                if "poses" in rule.get("then", {}).get("properties", {})
            ]
        assert "Every puppet declares" in schema["properties"]["poses"]["description"]
        assert _errors(schema, {**_kid(), "poses": {"standing_neutral": {}}})

    def test_the_strict_schema_offers_it_too(self):
        member = strict_schema()["$defs"]["CastEntry"]["properties"]
        assert {"enum": list(HUMAN)} in [
            {k: v for k, v in branch.items() if k == "enum"} for branch in member["pose"]["anyOf"]
        ]


class TestTheReference:
    def test_it_lists_the_vocabulary_in_one_table(self):
        text = PAGE.read_text(encoding="utf-8")
        section = text[text.index("## The core vocabulary") :]
        rows = dict(
            re.findall(
                r"^\| (Poses of a `[a-z]+`|Expressions) \| (.+) \|$", section, flags=re.MULTILINE
            )
        )
        for plan in BodyPlan:
            listed = re.findall(r"`([a-z_]+)`", rows[f"Poses of a `{plan.value}`"])
            assert listed == list(CORE_POSES[plan])
        assert re.findall(r"`([a-z_]+)`", rows["Expressions"]) == list(CORE_EXPRESSIONS)
        assert len(rows) == len(BodyPlan) + 1


class TestEachPlanHasItsOwnCore:
    """Decided in #462: the core vocabulary is stated per body plan."""

    def test_every_plan_has_the_default_pose(self):
        for plan in BodyPlan:
            assert CORE_POSES[plan][0] == DEFAULT_POSE

    def test_the_human_core_is_the_ten_of_388(self):
        # Final: a puppet somebody wrote declares these, and one more would refuse it.
        assert HUMAN == (
            "standing_neutral",
            "arms_crossed",
            "hands_on_hips",
            "pointing",
            "walking",
            "running",
            "sitting",
            "waving",
            "shrugging",
            "thinking",
        )

    def test_a_quadrupeds_is_its_own(self):
        assert CORE_POSES[BodyPlan.QUADRUPED] == ("standing_neutral", "sitting", "lying", "running")

    def test_a_quadruped_without_sitting_is_refused_at_its_poses(self):
        dog = load(_rex_text())
        assert isinstance(dog, dict)
        del dog["poses"]["sitting"]
        files = {"puppets/rex.puppet.yaml": dump(dog).encode()}
        (found,) = diagnose_source("cast: {a: {reference: puppets/rex.puppet.yaml}}\n", base=files)
        assert found.rule == "puppet-file"
        assert "'sitting'" in found.message
        assert "every quadruped declares" in found.message

    def test_a_quadruped_need_not_point(self):
        dog = load(_rex_text())
        assert isinstance(dog, dict)
        assert "pointing" not in dog["poses"]
        files = {"puppets/rex.puppet.yaml": _rex_text().encode()}
        assert (
            diagnose_source("cast: {a: {reference: puppets/rex.puppet.yaml}}\n", base=files) == []
        )

    def test_a_file_without_a_plan_is_a_human(self):
        assert "body_plan" not in KID
        assert PuppetSpec.model_validate(_kid()).body_plan is BodyPlan.HUMAN


def _rex_text() -> str:
    source = (ROOT / "docs" / "reference" / "asset_contract.md").read_text(encoding="utf-8")
    block = re.search(
        r"```\{code-block\} yaml\n:caption: rex\.puppet\.yaml\n\n(.*?)```", source, re.DOTALL
    )
    assert block is not None
    return block.group(1)
