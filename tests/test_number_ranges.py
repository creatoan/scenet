"""Every number a puppet file or an artwork contract holds has a range, and says it.

The fields are found by walking the models, not listed by hand: one added later is missing from
the table below, which fails, and with no bound it takes a number no file may hold, which fails
too. The ranges are written out here because 1.0 freezes them: they may be widened, never
narrowed.
"""

import contextlib
import copy
import io
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple, get_args

import pytest
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ValidationError

from scenet.assets.artwork import ArtworkContract
from scenet.assets.contract import JointSpec, PuppetSpec
from scenet.cli import main
from scenet.diagnostics import diagnose_file, diagnose_source
from scenet.frontends.positions import locate
from scenet.safe_yaml import load
from scenet.schema import artwork_schema, puppet_schema
from tests.images import png
from tests.puppets import KID
from tests.test_mcp_folders import call

#: A model and one of its fields: `BonePart.width`.
type Name = str

#: What is said of a joint, or of `head_top`, that is not where a puppet's own has to be.
NO_PARENT = "every joint but the root must name its `parent`"
ROOT_WITH_A_PARENT = "the root joint must have no parent"
NOT_THE_TOP = "head_top must be 0, it is the origin"

#: A finding that says a range, a count or one of those: words of Scenet's alone.
BOUND = re.compile(
    r"must be from \S+ to \S+$|at most \d+ \w+ (in all )?in Scenet$"
    f"|{NO_PARENT}$|{ROOT_WITH_A_PARENT}$|{NOT_THE_TOP}$"
)
type Keys = tuple[str | int, ...]


class Range(NamedTuple):
    low: float
    high: float
    #: The least step past either end that is out of it.
    step: float = 0.0001


ALONG = Range(-100_000, 100_000, 0.5)
LENGTH = Range(0.001, 100_000)
PICTURE = (300, 200)
ON_PICTURE = Range(0, 200)

PUPPET: dict[Name, Range] = {
    "PuppetSpec.units_per_head": LENGTH,
    "PuppetSpec.landmarks": LENGTH,
    "PuppetSpec.poses": Range(-360, 360),
    "JointSpec.offset": ALONG,
    "BonePart.width": LENGTH,
    "BlobPart.radius": LENGTH,
    "BlobPart.offset": ALONG,
    "ShapePart.points": ALONG,
    "ShapePart.offset": ALONG,
    "AnchorSpec.offset": ALONG,
    "FaceSpec.radius": LENGTH,
    "FaceSpec.offset": ALONG,
    "FeatureSpec.size": Range(0, 100_000),
    "FeatureSpec.offset": ALONG,
}

#: In a picture 300 by 200. A contract's size is the picture's own, so it is tried apart.
ARTWORK: dict[Name, Range] = {
    "ArtworkContract.size": Range(1, 200_000_000, 1),
    "ArtworkFace.center": ON_PICTURE,
    "ArtworkFace.radius": Range(0.001, 200_000_000, 0.0005),
    "ArtworkFigure.mouth": ON_PICTURE,
    "ArtworkFigure.body": ON_PICTURE,
    "ArtworkContract.keep_out": ON_PICTURE,
}

#: What no field takes. The whole number is one no float holds.
HUGE = (1e308, -1e308, 1e18, -1e18, 10**400, -(10**400))
#: What a field may take or refuse, and never fail on.
ODD = (0, -1, 1e-300, -1e-300, 5e-324, 1e-7, 1, 359.999, 1e4, -1e4)


def _models_in(annotation: object) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
    for inner in get_args(annotation):
        yield from _models_in(inner)


def _holds_a_number(annotation: object) -> bool:
    return (
        annotation is int or annotation is float or any(map(_holds_a_number, get_args(annotation)))
    )


def numeric_fields(model: type[BaseModel]) -> set[Name]:
    """Each field a number can be written in, in this model and those it is made of."""
    found: set[Name] = set()
    waiting, seen = [model], {model}
    while waiting:
        each = waiting.pop()
        for name, field in each.model_fields.items():
            if _holds_a_number(field.annotation):
                found.add(f"{each.__name__}.{name}")
            new = set(_models_in(field.annotation)) - seen
            seen |= new
            waiting.extend(new)
    return found


def _puppet() -> dict[str, Any]:
    """The kid, with a value written at every number a puppet may hold."""
    data = json.loads(json.dumps(load(KID)))
    data["parts"] += [
        {"at": "head", "radius": 16, "offset": [0, -56]},
        {"at": "head", "points": [[-9, -9], [9, -9], [0, -30]], "smooth": True, "offset": [1, 2]},
    ]
    data["face"]["offset"] = [1, 1]
    data["face"]["features"]["nose"] = {"offset": [0, 12], "size": 6}
    return data


def _contract() -> dict[str, Any]:
    return {
        "size": list(PICTURE),
        "figures": {
            "ana": {
                "face": {"center": [100, 50], "radius": 20},
                "mouth": [100, 60],
                "body": [[80, 30], [120, 30], [120, 190]],
            }
        },
        "keep_out": [[[200, 100], [250, 100], [250, 150]]],
    }


def _numbers(value: object, name: Name, keys: Keys = ()) -> Iterator[tuple[Name, Keys]]:
    """Each number of a validated file: the field that holds it, and its path in the file."""
    if isinstance(value, BaseModel):
        for field in value.model_fields_set:
            alias = type(value).model_fields[field].alias or field
            yield from _numbers(
                getattr(value, field), f"{type(value).__name__}.{field}", (*keys, alias)
            )
    elif isinstance(value, dict):
        for key, inner in value.items():
            yield from _numbers(inner, name, (*keys, str(key)))
    elif isinstance(value, tuple):
        for index, inner in enumerate(value):
            yield from _numbers(inner, name, (*keys, index))
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield name, keys


def _places(model: BaseModel) -> dict[Name, Keys]:
    """The first number each field holds, by path."""
    places: dict[Name, Keys] = {}
    for name, keys in sorted(_numbers(model, "")):
        places.setdefault(name, keys)
    return places


PUPPET_PLACES = _places(PuppetSpec.model_validate(_puppet()))
ARTWORK_PLACES = _places(ArtworkContract.model_validate(_contract()))
# The first landmark below the top is the one that may be too small, and `feet` the only one
# that may be as large as can be: the others are between them.
EYES, FEET = ("landmarks", "eyes"), ("landmarks", "feet")


def _place(name: Name, *, high: bool) -> Keys:
    if name == "PuppetSpec.landmarks":
        return FEET if high else EYES
    return (PUPPET_PLACES | ARTWORK_PLACES)[name]


def _with(data: dict[str, Any], keys: Keys, value: object) -> dict[str, Any]:
    changed = copy.deepcopy(data)
    holder: Any = changed
    for key in keys[:-1]:
        holder = holder[key]
    holder[keys[-1]] = value
    return changed


def _cast(folder: Path, puppet: dict[str, Any], shot: str = "extreme_close_up") -> Path:
    """A document that draws this puppet, alone so that nobody else moves the camera."""
    (folder / "kid.puppet.json").write_text(json.dumps(puppet), encoding="utf-8")
    document = folder / "p.panel.yaml"
    document.write_text(
        f"camera: {{shot: {shot}}}\ncast: {{kid: {{reference: kid.puppet.json}}}}\n",
        encoding="utf-8",
    )
    return document


def _lettered(folder: Path, contract: dict[str, Any]) -> Path:
    (folder / "a.png").write_bytes(png(*PICTURE))
    (folder / "a.art.json").write_text(json.dumps(contract), encoding="utf-8")
    document = folder / "p.panel.yaml"
    document.write_text(
        "setting: {image: a.png}\ncast: {ana: {figure: ana}}\n"
        'script: [{say: {by: ana, text: "Hm."}}]\n',
        encoding="utf-8",
    )
    return document


def _not_finite(written: str) -> float:
    raise AssertionError(f"the Core holds {written}")


def _taken(document: Path) -> bool:
    """Whether `check` and `build` both take the document, which they do or refuse alike.

    One case is `build`'s alone, since `check` places nothing: a face so large that no balloon
    has a place, which is a finding of its own and not a fault in the file.
    """
    checked = main(["check", str(document)])
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        built = main(["build", str(document), "--core", "--debug", "--pdf"])
    if (checked, built) == (0, 1):
        assert "balloon-placement: no legal position" in said.getvalue()
        return True
    assert (checked, built) in {(0, 0), (1, 1)}
    if built == 0:
        core = document.with_name("p.core.json").read_text(encoding="utf-8")
        json.loads(core, parse_constant=_not_finite)
        svg = document.with_name("p.svg").read_text(encoding="utf-8")
        assert not re.search(r"[\"\s,-](nan|inf)\b", svg, re.IGNORECASE)
    return built == 0


def _finding(document: Path, rule: str) -> str:
    """What the finding says when the files are sent with the document, which may be quoted.

    Read from disk, where nothing the file holds is quoted, it says a range or a count all the
    same, after where it is.
    """
    (on_disk,) = diagnose_file(document)
    assert on_disk.region is not None
    sent = {each.name: each.read_bytes() for each in document.parent.iterdir()}
    (found,) = diagnose_source(document.read_text(encoding="utf-8"), base=sent)
    assert found.rule == on_disk.rule == rule
    if BOUND.search(found.message):
        assert on_disk.message.endswith(found.message.rpartition(": ")[2])
    else:
        assert on_disk.message.endswith(": a value it does not allow here")
    return found.message


class TestEveryNumberIsKnown:
    """What makes a field added later say its range here."""

    @pytest.mark.parametrize(
        ("model", "ranges", "places"),
        [(PuppetSpec, PUPPET, PUPPET_PLACES), (ArtworkContract, ARTWORK, ARTWORK_PLACES)],
        ids=["puppet", "contract"],
    )
    def test_each_field_that_holds_one_is_in_the_table_and_in_the_file_tried(
        self, model: type[BaseModel], ranges: dict[Name, Range], places: dict[Name, Keys]
    ):
        assert numeric_fields(model) == set(ranges) == set(places)


class TestAPuppetsNumbers:
    @pytest.mark.parametrize("value", HUGE, ids=["1e308", "-1e308", "1e18", "-1e18", "int", "-int"])
    @pytest.mark.parametrize("name", PUPPET)
    def test_none_takes_a_huge_one(self, tmp_path: Path, name: Name, value: float):
        document = _cast(tmp_path, _with(_puppet(), _place(name, high=value > 0), value))
        assert not _taken(document)
        assert "must be from " in _finding(document, "puppet-file")

    @pytest.mark.parametrize("name", PUPPET)
    def test_a_strange_one_is_refused_or_drawn(self, tmp_path: Path, name: Name):
        for index, value in enumerate(ODD):
            folder = tmp_path / str(index)
            folder.mkdir()
            document = _cast(folder, _with(_puppet(), _place(name, high=False), value))
            if not _taken(document):
                assert _finding(document, "puppet-file")

    @pytest.mark.parametrize("shot", ["extreme_close_up", "full_shot"])
    @pytest.mark.parametrize("high", [False, True], ids=["low", "high"])
    @pytest.mark.parametrize("name", PUPPET)
    def test_the_ends_of_its_range_are_in_it(
        self, tmp_path: Path, name: Name, high: bool, shot: str
    ):
        end = PUPPET[name].high if high else PUPPET[name].low
        puppet = _with(_puppet(), _place(name, high=high), end)
        assert _taken(_cast(tmp_path, puppet, shot))

    @pytest.mark.parametrize("high", [False, True], ids=["low", "high"])
    @pytest.mark.parametrize("name", PUPPET)
    def test_just_past_an_end_is_refused_with_the_range(
        self, tmp_path: Path, name: Name, high: bool
    ):
        low, highest, step = PUPPET[name]
        value = highest + step if high else low - step
        document = _cast(tmp_path, _with(_puppet(), _place(name, high=high), value))
        assert not _taken(document)
        said = _finding(document, "puppet-file")
        if high and name == "PuppetSpec.landmarks":
            low = 0  # what every landmark is held to, `head_top` among them, before the order
        assert said.endswith(f"must be from {low} to {highest}")
        assert str(value) not in said

    def test_all_of_them_at_once_at_the_worst_ends(self, tmp_path: Path):
        """The smallest head under the longest limbs: the largest figure a file can ask for."""
        puppet = _puppet()
        for name, keys in _numbers(PuppetSpec.model_validate(puppet), ""):
            if name not in ("PuppetSpec.landmarks", "PuppetSpec.poses"):
                puppet = _with(puppet, keys, PUPPET[name].high)
        below = [key for key in puppet["landmarks"] if key != "head_top"]
        for index, key in enumerate(below):
            puppet["landmarks"][key] = 0.001 * (index + 1)
        assert _taken(_cast(tmp_path, puppet))

    def test_a_landmark_level_with_the_top_is_out_of_order(self, tmp_path: Path):
        puppet = _with(_puppet(), EYES, 0)
        said = _finding(_cast(tmp_path, puppet), "puppet-file")
        assert "must increase downward" in said


class TestAContractsNumbers:
    IN_PICTURE = tuple(name for name in ARTWORK if name != "ArtworkContract.size")

    @pytest.mark.parametrize("value", HUGE, ids=["1e308", "-1e308", "1e18", "-1e18", "int", "-int"])
    @pytest.mark.parametrize("name", ARTWORK)
    def test_none_takes_a_huge_one(self, tmp_path: Path, name: Name, value: float):
        document = _lettered(tmp_path, _with(_contract(), _place(name, high=True), value))
        assert not _taken(document)
        assert _finding(document, "artwork-contract")

    @pytest.mark.parametrize("name", ARTWORK)
    def test_a_strange_one_is_refused_or_drawn(self, tmp_path: Path, name: Name):
        for index, value in enumerate(ODD):
            folder = tmp_path / str(index)
            folder.mkdir()
            document = _lettered(folder, _with(_contract(), _place(name, high=False), value))
            if not _taken(document):
                assert _finding(document, "artwork-contract")

    @pytest.mark.parametrize("name", IN_PICTURE)
    def test_the_ends_of_its_range_are_in_it(self, name: Name):
        for end in ARTWORK[name][:2]:
            ArtworkContract.model_validate(_with(_contract(), _place(name, high=True), end))

    @pytest.mark.parametrize("high", [False, True], ids=["low", "high"])
    def test_a_radius_past_an_end_is_refused_with_the_range(self, tmp_path: Path, high: bool):
        keys = _place("ArtworkFace.radius", high=high)
        contract = _with(_contract(), keys, 200_000_001 if high else 0.0009)
        document = _lettered(tmp_path, contract)
        assert not _taken(document)
        said = _finding(document, "artwork-contract")
        assert said.endswith("must be from 0.001 to 200000000")

    def test_a_side_is_as_long_as_a_picture_scenet_reads_may_be(self):
        for size in ([200_000_000, 1], [1, 200_000_000]):
            assert ArtworkContract.model_validate({"size": size}).size == tuple(size)
            for index, wrong in ((0, 0), (1, 200_000_001)):
                with pytest.raises(ValidationError) as caught:
                    ArtworkContract.model_validate(_with({"size": size}, ("size", index), wrong))
                (error,) = caught.value.errors()
                assert error["msg"] == "must be from 1 to 200000000"


MANY = {f"n{index}": index for index in range(201)}
CORNERS = [[index / 20, (index * index) / 40000] for index in range(2001)]


def _more(data: dict[str, Any], keys: Keys, entries: object, count: int) -> dict[str, Any]:
    """The file with `count` entries at `keys`: its own, then as many of these as it takes."""
    held: Any = data
    for key in keys:
        held = held.setdefault(key, {}) if isinstance(held, dict) else held[key]
    if isinstance(entries, dict):
        assert isinstance(held, dict)
        room = count - len(held)
        value: Any = {**held, **dict(list(entries.items())[:room])}
    else:
        assert isinstance(entries, list)
        value = entries[:count]
    return _with(data, keys, value)


def _each(value: object) -> dict[str, object]:
    return dict.fromkeys(MANY, value)


#: Every list and mapping with no bound but this one: where, what fills it, what is said.
COUNTS: dict[str, tuple[bool, Keys, object, str]] = {
    "joints": (True, ("joints",), _each({"parent": "root"}), "a puppet has at most 200 joints"),
    "anchors": (True, ("anchors",), _each({"joint": "head"}), "a puppet has at most 200 anchors"),
    "poses": (True, ("poses",), _each({"head": 5}), "a puppet has at most 200 poses"),
    "expressions": (
        True, ("expressions",), _each({}), "a puppet has at most 200 expressions",
    ),
    "one-pose": (
        True, ("poses", "standing_neutral"), _each(5), "a pose turns at most 200 joints",
    ),
    "figures": (
        False,
        ("figures",),
        _each({"face": {"center": [1, 1], "radius": 0.01}}),
        "an artwork contract has at most 200 figures",
    ),
    "keep_out": (
        False,
        ("keep_out",),
        [[[200, 100], [250, 100], [250, 150]]] * 201,
        "an artwork contract has at most 200 regions",
    ),
    "body": (
        False, ("figures", "ana", "body"), CORNERS, "an outline has at most 2000 corners",
    ),
    "one-region": (False, ("keep_out", 0), CORNERS, "an outline has at most 2000 corners"),
}  # fmt: skip


def _limit(what: str) -> int:
    return 2000 if COUNTS[what][2] is CORNERS else 200


def _counted(what: str, count: int) -> tuple[bool, dict[str, Any]]:
    puppet, keys, entries, _ = COUNTS[what]
    data = _more(_puppet() if puppet else _contract(), keys, entries, count)
    if what == "one-pose":
        # The joints a pose turns are declared, however many there are.
        data["joints"] |= {
            name: {"parent": "root"} for name in list(MANY)[: 200 - len(data["joints"])]
        }
    return puppet, data


def _open_ended(node: object, at: str = "") -> Iterator[str]:
    """Each list or mapping of a schema that may hold any number of entries."""
    if isinstance(node, list):
        for index, inner in enumerate(node):
            yield from _open_ended(inner, f"{at}/{index}")
        return
    if not isinstance(node, dict):
        return
    if node.get("type") == "array" and "maxItems" not in node:
        yield at
    named = "$ref" in str(node.get("propertyNames"))
    if (
        node.get("type") == "object"
        and isinstance(node.get("additionalProperties"), dict)
        and "maxProperties" not in node
        and not named  # its keys are the names of an enum, so it holds no more than they are
    ):
        yield at
    for key, inner in node.items():
        yield from _open_ended(inner, f"{at}/{key}")


class TestHowManyEntries:
    """Every list and mapping is counted before an entry of it is read."""

    @pytest.mark.parametrize("schema", [puppet_schema, artwork_schema])
    def test_none_is_left_with_no_bound(self, schema: Callable[[], dict[str, Any]]):
        assert list(_open_ended(schema())) == []

    @pytest.mark.parametrize("what", COUNTS)
    def test_as_many_as_the_limit(self, what: str):
        puppet, data = _counted(what, _limit(what))
        if puppet and what != "one-pose":
            PuppetSpec.model_validate(data)
        elif not puppet:
            ArtworkContract.model_validate(data)
        assert not _faults(puppet_schema() if puppet else artwork_schema(), data)

    def test_a_pose_may_turn_every_joint_there_can_be(self):
        _, data = _counted("joints", 200)
        data["poses"]["standing_neutral"] = dict.fromkeys(data["joints"], 1)
        assert len(PuppetSpec.model_validate(data).poses["standing_neutral"]) == 200

    @pytest.mark.parametrize("what", COUNTS)
    def test_one_more_is_refused_with_the_limit(self, tmp_path: Path, what: str):
        puppet, data = _counted(what, _limit(what) + 1)
        document = (_cast if puppet else _lettered)(tmp_path, data)
        assert not _taken(document)
        said = _finding(document, "puppet-file" if puppet else "artwork-contract")
        assert said.endswith(f": {COUNTS[what][3]} in Scenet")
        assert _faults(puppet_schema() if puppet else artwork_schema(), data)

    @pytest.mark.parametrize("what", COUNTS)
    def test_it_is_said_once_and_of_nothing_inside(self, what: str):
        """So 2,500 entries of no kind at all are one error, not 2,500."""
        puppet, keys, entries, said = COUNTS[what]
        wrong: object = dict.fromkeys(map(str, range(2500)), "x")
        if isinstance(entries, list):
            wrong = ["x"] * 2500
        data = _with(_puppet() if puppet else _contract(), keys, wrong)
        with pytest.raises(ValidationError) as caught:
            (PuppetSpec if puppet else ArtworkContract).model_validate(data)
        (error,) = caught.value.errors()
        assert error["msg"] == f"{said} in Scenet"


class TestTheCornersOfAContractInAll:
    """Two thousand to an outline, and no more than the solver reads in about two seconds."""

    SAID = "the outlines of an artwork contract have at most 100000 corners in all in Scenet"

    def _of(self, bodies: int, regions: int, last: int) -> dict[str, Any]:
        """A contract of this many full bodies and regions, and one region more of `last`."""
        face = {"center": [1, 1], "radius": 0.01}
        return {
            "size": list(PICTURE),
            "figures": {
                f"f{index}": {"face": face, "body": CORNERS[:2000]} for index in range(bodies)
            },
            "keep_out": [CORNERS[:2000]] * regions + [CORNERS[:last]],
        }

    def test_as_many_as_the_limit(self):
        contract = ArtworkContract.model_validate(self._of(20, 29, 2000))
        assert len(contract.keep_out) == 30

    @pytest.mark.parametrize(
        ("contract", "where"), [((20, 30, 3), "keep_out"), ((51, 0, 3), "figures")]
    )
    def test_more_is_refused_at_the_key_that_passes_it(
        self, tmp_path: Path, contract: tuple[int, int, int], where: str
    ):
        (found,) = diagnose_file(_lettered(tmp_path, self._of(*contract)))
        assert found.rule == "artwork-contract"
        assert found.source is not None
        assert found.region == locate(found.source.read_text(encoding="utf-8"), (where,))
        assert found.path == ()
        assert found.message.endswith(f": {self.SAID}")

    def test_one_more_and_none_is_read(self):
        data = self._of(20, 29, 2000)
        data["keep_out"].append(["x"])
        with pytest.raises(ValidationError) as caught:
            ArtworkContract.model_validate(data)
        (error,) = caught.value.errors()
        assert (error["loc"], error["msg"]) == (("keep_out",), self.SAID)

    def test_a_contract_built_in_python_is_counted_too(self):
        built = ArtworkContract.model_validate(self._of(20, 0, 3))
        with pytest.raises(ValidationError, match="100000 corners"):
            ArtworkContract(
                size=PICTURE, figures=dict(built.figures), keep_out=self._of(0, 40, 3)["keep_out"]
            )

    @pytest.mark.parametrize("figures", [3, ["x"], {"ana": 3}, {"ana": {"body": 3}}])
    def test_what_is_no_outline_is_refused_as_that(self, figures: object):
        with pytest.raises(ValidationError) as caught:
            ArtworkContract.model_validate({"size": PICTURE, "figures": figures, "keep_out": 3})
        assert "corners" not in str(caught.value)


class TestEveryJointHangsFromTheRoot:
    """A second root had no place in the figure, and a part on it ended a build in an error."""

    @pytest.mark.parametrize("drawn", [False, True], ids=["unused", "drawn"])
    def test_a_second_root_is_refused_at_the_joint(self, tmp_path: Path, drawn: bool):
        puppet = _puppet()
        puppet["joints"]["root2"] = {"offset": [5, 5]}
        if drawn:
            puppet["parts"].append({"at": "root2", "radius": 5})
        self._refused(tmp_path, puppet, f"joints.root2: {NO_PARENT}")

    def test_a_joint_that_lost_its_parent(self, tmp_path: Path):
        puppet = _puppet()
        del puppet["joints"]["head"]["parent"]
        self._refused(tmp_path, puppet, f"joints.head: {NO_PARENT}")

    def test_a_root_with_a_parent(self, tmp_path: Path):
        puppet = _with(_puppet(), ("joints", "root", "parent"), "head")
        self._refused(tmp_path, puppet, f"joints.root.parent: {ROOT_WITH_A_PARENT}")

    def test_a_head_top_that_is_not_the_origin(self, tmp_path: Path):
        puppet = _with(_puppet(), ("landmarks", "head_top"), 0.0005)
        self._refused(tmp_path, puppet, f"landmarks.head_top: {NOT_THE_TOP}")

    def _refused(self, folder: Path, puppet: dict[str, Any], said: str) -> None:
        document = _cast(folder, puppet)
        assert not _taken(document)
        assert main(["check", "--deep", str(document)]) == 1
        assert _finding(document, "puppet-file").endswith(f": {said}")


class _Counted(dict[str, JointSpec]):
    """Joints that count how often one is looked up."""

    looked = 0

    def __getitem__(self, name: str) -> JointSpec:
        self.looked += 1
        return super().__getitem__(name)


def test_a_chain_of_joints_is_walked_once():
    """Deepest first, which walked it all from every joint in turn."""
    for length in (100, 1000):
        chain = {f"j{index}": JointSpec(parent=f"j{index - 1}") for index in range(1, length)}
        joints = _Counted({**dict(reversed(chain.items())), "j0": JointSpec()})
        spec = PuppetSpec.model_construct(name="chain", root="j0", joints=joints)
        PuppetSpec.__dict__["check_skeleton_is_a_tree"](spec)
        assert joints.looked <= 2 * length


MARKED_NAME, MARKED_NUMBER = "MARKERQZ", 918273645


class TestAFileOnDiskIsNeverQuoted:
    """The bound is said from disk, where the document may have reached any file."""

    def _outputs(self, document: Path, capsys: pytest.CaptureFixture[str]) -> str:
        for arguments in (
            ["check"],
            ["check", "--format", "sarif"],
            ["build"],
        ):
            assert main([*arguments, str(document)]) == 1
        said = capsys.readouterr()
        source = document.read_text(encoding="utf-8")
        by_mcp = [
            call(tool, {"source": source, "folder": "."}, root=document.parent)
            for tool in ("validate", "compile")
        ]
        return said.out + said.err + "".join(each.model_dump_json() for each in by_mcp)

    @pytest.mark.parametrize("key", ["pose", "expression"])
    def test_a_name_the_puppet_does_not_have(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], key: str
    ):
        """The file is a good one: what it holds is still nobody's to read in a message."""
        puppet = _puppet()
        puppet["name"] = MARKED_NAME
        puppet["poses"][MARKED_NAME] = {}
        puppet["expressions"][MARKED_NAME] = {}
        document = _cast(tmp_path, puppet)
        written = document.read_text(encoding="utf-8").replace(".json}", f".json, {key}: wrongly}}")
        document.write_text(written, encoding="utf-8")
        out = self._outputs(document, capsys)
        assert MARKED_NAME not in out
        said = (
            f"puppet file 'kid.puppet.json' has no {key} 'wrongly'; the ones it has are under "
            f"`{key}s` in it"
        )
        assert said in out
        sent = {"kid.puppet.json": (tmp_path / "kid.puppet.json").read_bytes()}
        (found,) = diagnose_source(written, base=sent)
        assert MARKED_NAME in found.message

    def test_a_figure_the_picture_does_not_draw(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        contract = _contract()
        contract["figures"] = {MARKED_NAME: contract["figures"]["ana"]}
        document = _lettered(tmp_path, contract)
        out = self._outputs(document, capsys)
        assert MARKED_NAME not in out
        assert "does not draw: the figures it draws are under `figures` in 'a.art.json'. " in out
        sent = {each.name: each.read_bytes() for each in tmp_path.iterdir()}
        (found,) = diagnose_source(document.read_text(encoding="utf-8"), base=sent)
        assert f"its contract declares {MARKED_NAME}." in found.message

    def test_a_contract_with_no_figure_has_none_to_look_at(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ):
        out = self._outputs(_lettered(tmp_path, {"size": list(PICTURE)}), capsys)
        assert "does not draw: its contract declares nobody. " in out
        assert "under `figures`" not in out

    @pytest.mark.parametrize(
        ("keys", "value", "said"),
        [
            (("joints", MARKED_NAME), {"offset": [1, MARKED_NUMBER / 1e6]}, NO_PARENT),
            (("joints", "root", "parent"), MARKED_NAME, ROOT_WITH_A_PARENT),
            (("landmarks", "head_top"), MARKED_NUMBER / 1e6, NOT_THE_TOP),
        ],
        ids=["second-root", "root-with-a-parent", "head-top"],
    )
    def test_what_is_not_where_it_has_to_be(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        keys: Keys,
        value: object,
        said: str,
    ):
        puppet = _with(_puppet() | {"name": MARKED_NAME}, keys, value)
        out = self._outputs(_cast(tmp_path, puppet), capsys)
        assert said in out
        assert MARKED_NAME not in out
        assert str(MARKED_NUMBER / 1e6) not in out

    @pytest.mark.parametrize(
        ("part", "said"),
        [
            ({"parts": [{"at": MARKED_NAME, "radius": 1}] * 201}, "at most 200 parts in Scenet"),
            (
                {"parts": [{"at": "head", "points": [[1, 1]] * 201}]},
                "a shape has at most 200 points in Scenet",
            ),
            (
                {"parts": [{"at": "head", "points": [[1, 1]] * 200}] * 11},
                "at most 2000 points in all in Scenet",
            ),
        ],
        ids=["parts", "points", "points-in-all"],
    )
    def test_what_it_is_drawn_from(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], part: dict[str, Any], said: str
    ):
        out = self._outputs(_cast(tmp_path, _puppet() | part), capsys)
        assert said in out
        assert MARKED_NAME not in out

    @pytest.mark.parametrize("name", [*PUPPET, *ARTWORK])
    def test_a_number(self, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: Name):
        puppet = name in PUPPET
        data = _with(_puppet() if puppet else _contract(), _place(name, high=True), MARKED_NUMBER)
        if puppet:
            data["name"] = MARKED_NAME
            data["poses"][MARKED_NAME] = {"head": MARKED_NUMBER}
        else:
            data["figures"][MARKED_NAME] = data["figures"]["ana"]
        out = self._outputs((_cast if puppet else _lettered)(tmp_path, data), capsys)
        assert MARKED_NAME not in out
        assert str(MARKED_NUMBER) not in out
        if puppet:
            assert "must be from " in out

    @pytest.mark.parametrize("what", COUNTS)
    def test_a_count(self, tmp_path: Path, capsys: pytest.CaptureFixture[str], what: str):
        puppet, keys, entries, said = COUNTS[what]
        data = _with(
            _puppet() if puppet else _contract(),
            keys,
            {f"{MARKED_NAME}{index}": MARKED_NUMBER for index in range(2500)}
            if isinstance(entries, dict)
            else [MARKED_NAME] * 2500,
        )
        out = self._outputs((_cast if puppet else _lettered)(tmp_path, data), capsys)
        assert said in out
        assert MARKED_NAME not in out
        assert str(MARKED_NUMBER) not in out


def _faults(schema: dict[str, Any], data: dict[str, Any]) -> bool:
    return bool(list(Draft202012Validator(schema).iter_errors(data)))


class TestTheSchemasSayTheSame:
    @pytest.mark.parametrize("high", [False, True], ids=["low", "high"])
    @pytest.mark.parametrize("name", PUPPET)
    def test_a_puppets(self, name: Name, high: bool):
        schema, keys = puppet_schema(), _place(name, high=high)
        low, highest, step = PUPPET[name]
        end, past = (highest, highest + step) if high else (low, low - step)
        assert not _faults(schema, _with(_puppet(), keys, end))
        assert _faults(schema, _with(_puppet(), keys, past))

    @pytest.mark.parametrize("name", ARTWORK)
    def test_a_contracts(self, name: Name):
        """A schema cannot compare a point with the size, so its top is the longest side."""
        schema, keys = artwork_schema(), _place(name, high=True)
        low, _, step = ARTWORK[name]
        for inside, outside in ((low, low - step), (200_000_000, 200_000_001)):
            assert not _faults(schema, _with(_contract(), keys, inside))
            assert _faults(schema, _with(_contract(), keys, outside))


@pytest.mark.parametrize(
    ("keys", "value"),
    [
        (("joints", "root2"), {"offset": [5, 5]}),
        (("joints", "root", "parent"), "head"),
        (("landmarks", "head_top"), 7),
    ],
)
def test_a_program_that_builds_a_puppet_is_shown_the_value(keys: Keys, value: object):
    with pytest.raises(ValidationError) as caught:
        PuppetSpec.model_validate(_with(_puppet(), keys, value))
    (error,) = caught.value.errors()
    assert error["loc"] == keys
    shown = error["input"]
    assert shown == (JointSpec.model_validate(value) if isinstance(value, dict) else value)
