"""A picture's contract is checked once, however many panels are lettered over the picture.

What is counted is how often one is checked, not how long it takes: the heaviest contract takes
over a second, and a scene names the same picture in every panel.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import scenet
from scenet.assets import artwork
from scenet.assets.artwork import ArtworkContract, ContractError, LoadedContract, load_contract
from scenet.diagnostics import diagnose_file, diagnose_source
from scenet.errors import PanelSyntaxError
from scenet.images import load_image
from scenet.paths import FileFault
from scenet.safe_yaml import load
from tests.images import png
from tests.puppets import KID

ANA = {"face": {"center": [100, 50], "radius": 20}, "mouth": [100, 60]}
GOOD: dict[str, Any] = {"size": [300, 200], "figures": {"ana": ANA}}
#: Its last region has no inside, which is found once everything else has been read.
BAD = GOOD | {"keep_out": [[[1, 1], [2, 2], [3, 3]]]}
PANELS = 8


class _Counted:
    """How many contracts are checked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.checked = 0
        validate = ArtworkContract.model_validate

        def counting(obj: object) -> ArtworkContract:
            self.checked += 1
            return validate(obj)

        monkeypatch.setattr(ArtworkContract, "model_validate", counting)


@pytest.fixture
def counted(monkeypatch: pytest.MonkeyPatch) -> _Counted:
    artwork._remembered.clear()
    return _Counted(monkeypatch)


def _files(contract: dict[str, Any], name: str = "a") -> dict[str, bytes]:
    return {f"{name}.png": png(300, 200), f"{name}.art.json": json.dumps(contract).encode()}


def _scene(pictures: list[str]) -> str:
    panels = "".join(
        f"  p{index}:\n    setting: {{image: {name}.png}}\n"
        f"    script: [{{say: {{by: ana, text: Line {index}.}}}}]\n"
        for index, name in enumerate(pictures)
    )
    return f"cast: {{ana: {{figure: ana}}}}\npanels:\n{panels}"


def _load(contract: dict[str, Any], *, loc: tuple[str | int, ...] = ()) -> LoadedContract:
    files = _files(contract)
    return load_contract(load_image("a.png", files, loc=()), files, loc=loc)


class TestOnceForAScene:
    def test_checked_once_for_every_panel(self, counted: _Counted):
        assert diagnose_source(_scene(["a"] * PANELS), base=_files(GOOD)) == []
        assert counted.checked == 1

    def test_built_once_for_every_panel(self, counted: _Counted):
        built = scenet.compile(_scene(["a"] * PANELS), base=_files(GOOD))
        assert len(built.panels) == PANELS
        assert counted.checked == 1

    def test_each_picture_has_its_own(self, counted: _Counted):
        files = _files(GOOD) | _files(GOOD | {"keep_out": []}, "b")
        assert diagnose_source(_scene(["a", "b"] * 4), base=files) == []
        assert counted.checked == 2

    def test_a_wrong_one_is_checked_once_and_said_as_often_as_before(self, counted: _Counted):
        found = diagnose_source(_scene(["a"] * PANELS), base=_files(BAD))
        assert counted.checked == 1
        each = [diagnose_source(_scene(["a"]), base=_files(BAD))[0].message]
        assert {finding.message for finding in found} == set(each)

    def test_on_disk_too(self, tmp_path: Path, counted: _Counted):
        for name, data in _files(GOOD).items():
            (tmp_path / name).write_bytes(data)
        document = tmp_path / "s.panel.yaml"
        document.write_text(_scene(["a"] * PANELS), encoding="utf-8")
        assert diagnose_file(document) == []
        assert counted.checked == 1


class TestWhatIsRemembered:
    def test_a_contract_that_changed_is_checked_again(self, counted: _Counted):
        first = _load(GOOD)
        second = _load(GOOD | {"figures": {"ben": ANA}})
        assert counted.checked == 2
        assert (list(first.contract.figures), list(second.contract.figures)) == (["ana"], ["ben"])

    def test_one_handed_out_and_changed_is_not_the_one_remembered(self, counted: _Counted):
        _load(GOOD).contract.figures.clear()
        assert list(_load(GOOD).contract.figures) == ["ana"]
        assert counted.checked == 1

    def test_one_read_from_disk_is_not_one_that_was_sent(self, tmp_path: Path, counted: _Counted):
        """The same bytes may be quoted when they were sent, and not when they were found."""
        files = _files(GOOD | {"figures": {"SECRET": ANA}})
        for name, data in files.items():
            (tmp_path / name).write_bytes(data)
        image = load_image("a.png", files, loc=())
        said = [load_contract(image, base).contract.drawn() for base in (files, tmp_path, files)]
        assert said == [
            "its contract declares SECRET",
            "the figures it draws are under `figures` in 'a.art.json'",
            "its contract declares SECRET",
        ]

    def test_a_fault_from_disk_is_not_one_that_was_sent(self, tmp_path: Path, counted: _Counted):
        files = _files(GOOD | {"SECRET": 1})
        for name, data in files.items():
            (tmp_path / name).write_bytes(data)
        image = load_image("a.png", files, loc=())
        said: list[bool] = []
        for base in (files, tmp_path, files):
            with pytest.raises(ContractError) as caught:
                load_contract(image, base)
            said.append("SECRET" in str(caught.value))
        assert said == [True, False, True]

    def test_a_fault_is_where_each_panel_names_the_picture(self, counted: _Counted):
        faults: list[ContractError] = []
        for loc in (("panels", "a"), ("panels", "b")):
            with pytest.raises(ContractError) as caught:
                _load(BAD, loc=loc)
            faults.append(caught.value)
        first, second = faults
        assert counted.checked == 1
        assert first is not second
        assert (first.loc, second.loc) == (("panels", "a"), ("panels", "b"))
        assert str(first) == str(second)
        assert first.inner == second.inner == ("keep_out", 0)
        assert first.region == second.region is not None
        assert (first.file, first.rule) == (second.file, second.rule)
        # Pydantic's account holds all that was read: it goes with the first, and is not kept.
        assert isinstance(first.__cause__, ValidationError)
        assert second.__cause__ is None
        (kept,) = artwork._remembered.values()
        assert isinstance(kept, FileFault)

    def test_the_same_file_beside_another_picture_is_named_as_its_own(self, counted: _Counted):
        files = _files(BAD) | _files(BAD, "b")
        for name in ("a", "b"):
            with pytest.raises(ContractError) as caught:
                load_contract(load_image(f"{name}.png", files, loc=()), files)
            assert caught.value.file == f"{name}.art.json"
        assert counted.checked == 1

    def test_a_fault_two_documents_have_is_in_the_file_of_each(
        self, tmp_path: Path, counted: _Counted
    ):
        """The same bytes at the same path in two folders: checked once, and never one's file
        reported for the other's (#372)."""
        text = "cast: {ana: {figure: ana}}\nsetting: {image: a.png}\n"
        for folder in (tmp_path / "one", tmp_path / "two"):
            folder.mkdir()
            for name, data in _files(BAD).items():
                (folder / name).write_bytes(data)
            document = folder / "s.panel.yaml"
            document.write_text(text, encoding="utf-8")
            with pytest.raises(ContractError) as caught:
                scenet.compile(document)
            (found,) = caught.value.findings
            assert (found.source, found.path) == (folder / "a.art.json", ())
            assert found.region == caught.value.region is not None
            assert [found] == scenet.check(document)
            assert caught.value.source == document
        assert counted.checked == 1

    @pytest.mark.parametrize("key", ["k" * 100_001, "k\U0001f600" * 50_001])
    def test_a_fault_at_a_very_long_key_is_not_kept(self, counted: _Counted, key: str):
        said: set[str] = set()
        for _ in range(2):
            with pytest.raises(ContractError) as caught:
                _load(GOOD | {key: 1})
            said.add(str(caught.value))
        assert counted.checked == 2
        assert len(said) == 1
        assert not artwork._remembered

    def test_only_so_many_and_the_longest_unused_is_forgotten(
        self, counted: _Counted, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(artwork, "REMEMBERED_CONTRACTS", 2)
        first, second, third = (GOOD | {"figures": {name: ANA}} for name in ("a", "b", "c"))

        def load(contract: dict[str, Any]) -> int:
            _load(contract)
            return counted.checked

        assert [load(first), load(second), load(first)] == [1, 2, 2]
        # The third pushes out the second, which was used longer ago than the first.
        assert [load(third), load(first), load(second)] == [3, 3, 4]
        assert len(artwork._remembered) == 2

    @pytest.mark.parametrize(("over", "kept"), [(0, 1), (1, 0)])
    def test_the_longest_kept(self, counted: _Counted, over: int, kept: int):
        fault = FileFault("m" * (99_997 + over), inner=("k", 12))
        artwork._remember((True, True, "a fault"), fault)
        assert len(artwork._remembered) == kept

    @pytest.mark.parametrize(("over", "kept"), [(0, 1), (1, 0)])
    def test_the_longest_names_of_figures_kept(self, counted: _Counted, over: int, kept: int):
        """A figure's name has no bound but its file's, 8 MiB."""
        _load(GOOD | {"figures": {"ana": ANA, "n" * (99_997 + over): ANA}})
        assert len(artwork._remembered) == kept

    def test_the_number_remembered(self):
        assert artwork.REMEMBERED_CONTRACTS == 8


ANOTHERS = "alices_own_panel"


def _cyclic() -> dict[str, bytes]:
    puppet = json.loads(json.dumps(load(KID)))
    puppet["joints"]["ring"] = {"parent": "ring"}
    return {"kid.puppet.json": json.dumps(puppet, indent=1).encode()}


def _cast_of_the_kid(panel: str) -> str:
    return f"cast: {{kid: {{reference: kid.puppet.json}}}}\npanels: {{{panel}: {{}}}}\n"


def _in_a_picture(panel: str) -> str:
    return _scene(["a"]).replace("  p0:", f"  {panel}:")


CONTRACT_FILES = _files(BAD) | {"a.art.json": json.dumps(BAD, indent=1).encode()}


@pytest.mark.parametrize("on_disk", [False, True], ids=["sent", "disk"])
@pytest.mark.parametrize(
    ("document", "files", "place"),
    [(_in_a_picture, CONTRACT_FILES, "keep_out.0: "), (_cast_of_the_kid, _cyclic(), "joints.ring")],
    ids=["contract", "puppet"],
)
class TestAFaultIsSaidAlikeWhateverCameBefore:
    """A fault met in a compile was placed in the panel compiled: at the file's line 1, naming a
    panel that may be another document's."""

    @pytest.fixture(autouse=True)
    def _nothing_remembered(self) -> None:
        artwork._remembered.clear()

    def _base(self, folder: Path, files: dict[str, bytes], on_disk: bool) -> Any:
        if not on_disk:
            return files
        for name, data in files.items():
            (folder / name).write_bytes(data)
        return folder

    def _compiled(self, source: str, base: Any) -> str:
        with pytest.raises(PanelSyntaxError) as caught:
            scenet.compile(source, base=base)
        return caught.value.findings[0].message

    def test_a_check_after_a_compile_says_what_a_fresh_one_does(
        self,
        tmp_path: Path,
        on_disk: bool,
        document: Callable[[str], str],
        files: dict[str, bytes],
        place: str,
    ):
        base = self._base(tmp_path, files, on_disk)
        (fresh,) = diagnose_source(document("mine"), base=base)
        assert ", line 1:" not in fresh.message
        assert (place in fresh.message) is not on_disk
        artwork._remembered.clear()
        assert self._compiled(document(ANOTHERS), base) == fresh.message
        (after,) = diagnose_source(document("mine"), base=base)
        assert after == fresh

    def test_another_document_is_told_nothing_of_the_first(
        self,
        tmp_path: Path,
        on_disk: bool,
        document: Callable[[str], str],
        files: dict[str, bytes],
        place: str,
    ):
        base = self._base(tmp_path, files, on_disk)
        self._compiled(document(ANOTHERS), base)
        assert ANOTHERS not in repr(artwork._remembered)
        said = self._compiled(document("mine"), base)
        assert ANOTHERS not in said
        assert "panels" not in said
        assert (place in said) is not on_disk

    def test_a_file_of_a_later_language_too(
        self,
        tmp_path: Path,
        on_disk: bool,
        document: Callable[[str], str],
        files: dict[str, bytes],
        place: str,
    ):
        del place
        later = {
            name: data if name.endswith(".png") else data.replace(b"{", b'{\n"scenet": 99,', 1)
            for name, data in files.items()
        }
        base = self._base(tmp_path, later, on_disk)
        said = self._compiled(document(ANOTHERS), base)
        assert ", line 2: " in said
        (after,) = diagnose_source(document("mine"), base=base)
        assert after.message == said
