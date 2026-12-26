"""What `scenet check` says, and where, held to the decisions no whole document had reached (#579).

`diagnostics.py` checks in stages and deletes what a stage refused before the next, so much
of it only shows with two faults at once, or a fault above the one looked at. Each class
here states one of those behaviours.
"""

import dataclasses
from pathlib import Path

import pytest

from scenet import diagnostics
from scenet.assets.contract import PuppetLibrary, PuppetSpec
from scenet.diagnostics import (
    Diagnostic,
    Position,
    Region,
    diagnose,
    diagnose_script,
    diagnose_source,
)
from scenet.errors import PanelSyntaxError
from scenet.frontends.positions import DOCUMENT_START, locate
from scenet.frontends.registry import SYNTAXES, Frontend
from scenet.ir import DocumentIR, PanelIR
from tests.images import contract, png
from tests.test_diagnostics import _FEATURELESS_PUPPET  # pyright: ignore[reportPrivateUsage]

SHIPPED_FACE = Path(diagnostics.__file__).parent / "fonts"
KANJI = "Kanji 漢 here"
HEAD = "---\ncast: {A: {reference: alice}, B: {reference: bob}}\n---\n"
TOO_LONG = "word " * 401


def _errors(found: list[Diagnostic]) -> list[Diagnostic]:
    return [item for item in found if item.level == "error"]


def _of(found: list[Diagnostic], rule: str) -> list[Diagnostic]:
    return [item for item in found if item.rule == rule]


def _line(item: Diagnostic) -> int:
    assert item.region is not None
    return item.region.start.line


def _lines(found: list[Diagnostic]) -> list[tuple[str, int]]:
    return [(item.rule, _line(item)) for item in _errors(found)]


def _face(folder: Path) -> Path:
    """A shipped face copied into `folder`: one with no kanji, read by a relative path."""
    folder.mkdir(parents=True, exist_ok=True)
    face = next(iter(sorted(SHIPPED_FACE.rglob("*-Regular.*tf"))))
    target = folder / f"face{face.suffix}"
    target.write_bytes(face.read_bytes())
    return target


class _ReadOnce(dict[str, object]):
    """Panels that refuse to be read twice: a walk up `over:` that loops fails, not hangs."""

    def __init__(self, panels: dict[str, object]) -> None:
        super().__init__(panels)
        self._read: set[str] = set()

    def __getitem__(self, key: str) -> object:
        assert key not in self._read, f"panel {key!r} was read twice"
        self._read.add(key)
        return super().__getitem__(key)


class TestTheNearestPlaceWritten:
    TEXT = "panels:\n  a:\n    size: 1\n"

    def test_it_walks_up_one_step_at_a_time(self) -> None:
        nearest = diagnostics._nearest(self.TEXT, ("panels", "a", "cast"))  # pyright: ignore[reportPrivateUsage]
        assert nearest == locate(self.TEXT, ("panels", "a"))

    def test_it_reaches_a_path_of_one_step(self) -> None:
        nearest = diagnostics._nearest(self.TEXT, ("panels",))  # pyright: ignore[reportPrivateUsage]
        assert nearest == locate(self.TEXT, ("panels",))


class TestWhatAFaultNormalisingFindsIsAbout:
    def test_only_a_camera_over_figures_is_taken_whole(self) -> None:
        whole = diagnostics._whole  # pyright: ignore[reportPrivateUsage]
        assert whole("figure-staging", ("camera", "shot")) == ("camera",)
        assert whole("figure-staging", ("staging", 0)) == ("staging", 0)
        assert whole("invalid-field", ("camera", "shot")) == ("camera", "shot")


def _reduced(written: dict[str, object] | None = None) -> "diagnostics._Reduced":  # pyright: ignore[reportPrivateUsage]
    reduced = diagnostics._Reduced((), "", None)  # pyright: ignore[reportPrivateUsage]
    reduced._written = written or {}  # pyright: ignore[reportPrivateUsage]
    return reduced


class TestWhatAReductionRemembers:
    def test_every_round_of_deletions_is_remembered(self) -> None:
        reduced = _reduced()
        first = reduced._cut({"a": 1, "b": 2}, [("a",)])  # pyright: ignore[reportPrivateUsage]
        assert first is not None
        assert reduced._cut(first.document, [("b",)]) is not None  # pyright: ignore[reportPrivateUsage]
        assert reduced.took(("a",))
        assert reduced.took(("b",))

    def test_a_member_cut_whole_is_still_somebody(self) -> None:
        reduced = _reduced()
        reduced.removed = [("cast", "kid"), ("cast", "other", "pose"), ("staging", "cast")]
        assert reduced.cut_names() == {"kid"}

    def test_a_voice_in_a_line_cut_is_still_somebody(self) -> None:
        voice = {"say": {"by": "voice", "off_panel": True, "text": "x"}}
        heard = {"say": {"by": "there", "text": "x"}}
        reduced = _reduced({"script": [voice, heard], "other": [voice]})
        reduced.removed = [("script", 0), ("script", 1)]
        assert reduced.cut_names() == {"voice"}

    def test_only_a_line_of_the_script_is_heard(self) -> None:
        voice = {"say": {"by": "voice", "off_panel": True, "text": "x"}}
        reduced = _reduced({"other": [voice]})
        reduced.removed = [("other", 0)]
        assert reduced.cut_names() == frozenset()

    def test_a_line_the_panel_does_not_write_has_nobody_in_it(self) -> None:
        reduced = _reduced({"script": []})
        assert reduced._heard(("script", 5)) == set()  # pyright: ignore[reportPrivateUsage]

    def test_a_sentence_naming_a_member_cut_whole_is_not_said_to_name_nobody(self) -> None:
        reduced = _reduced({"staging": ["a left_of kid", "a left_of b"]})
        reduced.removed = [("cast", "kid")]
        assert reduced._deleted("unknown-actor", ("staging", 0))  # pyright: ignore[reportPrivateUsage]
        assert not reduced._deleted("unknown-actor", ("staging", 1))  # pyright: ignore[reportPrivateUsage]
        assert not reduced._deleted("invalid-field", ("staging", 0))  # pyright: ignore[reportPrivateUsage]

    def test_a_member_a_copy_stands_in_for_is_known(self) -> None:
        reduced = _reduced({"staging": ["a left_of kid"]})
        reduced.removed = [("cast", "kid")]
        reduced._stood_in = {"kid"}  # pyright: ignore[reportPrivateUsage]
        assert not reduced._deleted("unknown-actor", ("staging", 0))  # pyright: ignore[reportPrivateUsage]


class TestTheCopyThatStandsInForAMember:
    """A member cut whole is stood in for by a copy of a puppet the panel keeps, so that
    lines naming it go on being read -- never beside a figure, which would mix the cast."""

    def _stand_in(self, cast: dict[str, object]) -> object:
        reduced = _reduced()
        reduced.removed = [("cast", "gone")]
        return reduced._stand_in({"cast": cast})["cast"]  # pyright: ignore[reportPrivateUsage]

    def test_a_puppet_is_copied(self) -> None:
        kept = {"reference": "alice"}
        assert self._stand_in({"a": kept}) == {"a": kept, "gone": {"reference": "alice"}}

    @pytest.mark.parametrize(
        "cast",
        [
            {"a": {"reference": "alice"}, "b": {"figure": "bo"}},
            {"a": {"reference": "alice"}, "b": 5},
        ],
        ids=["beside-a-figure", "beside-what-is-no-member"],
    )
    def test_no_copy_is_made(self, cast: dict[str, object]) -> None:
        assert self._stand_in(cast) == cast


def test_a_line_a_deletion_leaves_naming_nobody_is_deleted_too() -> None:
    """A mixed cast cuts the puppet, and then her line names nobody: that is the deletion's
    doing, so nothing later is said of the line, its missing letter included."""
    text = (
        "cast:\n  p: {reference: alice}\n  f: {figure: ana}\nsetting: {image: p.png}\n"
        f'script:\n  - say: {{by: p, text: "{KANJI}"}}\n  - say: {{by: f, text: "Hi."}}\n'
    )
    assert [item.rule for item in diagnose_source(text)] == ["conflicting-cast", "image-file"]


class TestACastKeyThatIsNoActorId:
    def test_the_key_is_said_even_when_the_sentences_end_the_check(self) -> None:
        """After 32 rounds the check gives up, and nothing reads the cast again."""
        sentences = ", ".join(["nonsense"] * 40)
        text = f'cast:\n  "the kid": {{reference: alice}}\nstaging: [{sentences}]\n'
        assert ("invalid-identifier", 2) in _lines(diagnose_source(text))


class TestTheMassesBeneathAPlaceTheSceneWrote:
    TEXT = "panels:\n  p:\n    setting:\n      masses: []\n"

    ITEM = Diagnostic(
        rule="conflicting-setting",
        message="m",
        path=("panels", "p", "setting", "place"),
        source=Path("s.yaml"),
    )

    def _at(self, item: Diagnostic, panels: dict[str, object]) -> Diagnostic | None:
        return diagnostics._at_the_panels_masses(  # pyright: ignore[reportPrivateUsage]
            item, panels, "p", self.TEXT, Path("s.yaml")
        )

    MASSES: dict[str, object] = {"p": {"setting": {"masses": []}}}

    def test_it_is_found_at_the_masses_in_the_same_file(self) -> None:
        found = self._at(self.ITEM, self.MASSES)
        assert found is not None
        assert found.path == ("panels", "p", "setting", "masses")
        assert found.source == Path("s.yaml")
        assert found.region == locate(self.TEXT, ("panels", "p", "setting", "masses"))

    def test_another_place_is_left_where_it_is(self) -> None:
        item = dataclasses.replace(self.ITEM, path=("panels", "q", "setting", "place"))
        assert self._at(item, self.MASSES) is None

    def test_another_rule_is_left_where_it_is(self) -> None:
        item = dataclasses.replace(self.ITEM, rule="invalid-field")
        assert self._at(item, self.MASSES) is None

    def test_a_panel_that_wrote_the_place_is_left_where_it_is(self) -> None:
        panels: dict[str, object] = {"p": {"setting": {"place": "street", "masses": []}}}
        assert self._at(self.ITEM, panels) is None

    @pytest.mark.parametrize(
        "panels",
        [
            {"p": {"over": "q"}, "q": {"over": "p"}},
            {"p": {"over": "nowhere"}},
            {"p": "no mapping"},
        ],
        ids=["a-loop", "over-nobody", "no-mapping"],
    )
    def test_the_walk_up_ends(self, panels: dict[str, object]) -> None:
        assert self._at(self.ITEM, _ReadOnce(panels)) is None


class TestTheLineThatWritesADroppedRelation:
    TEXT = "panels:\n  p:\n    staging:\n      - a left_of b\n      - a left_of c\n"
    PANELS: dict[str, object] = {"p": {"staging": ["a left_of b", "a left_of c"]}}

    def _item(self, index: int, source: str = "s.yaml") -> Diagnostic:
        return Diagnostic(
            rule="dropped-relation",
            message="m",
            path=("panels", "p", "staging", index),
            source=Path(source),
        )

    def _at(self, item: Diagnostic, panels: dict[str, object]) -> Diagnostic | None:
        return diagnostics._at_the_relation_written(  # pyright: ignore[reportPrivateUsage]
            item, panels, "p", self.TEXT, Path("s.yaml")
        )

    def test_it_is_the_relation_at_the_same_index(self) -> None:
        found = self._at(self._item(1), self.PANELS)
        assert found is not None
        assert _line(found) == 5

    def test_a_finding_of_another_file_is_left_where_it_is(self) -> None:
        assert self._at(self._item(1, "other.yaml"), self.PANELS) is None

    def test_a_text_that_cannot_be_read_places_nothing(self) -> None:
        found = diagnostics._at_the_relation_written(  # pyright: ignore[reportPrivateUsage]
            self._item(1), self.PANELS, "p", "panels: [", Path("s.yaml")
        )
        assert found is None

    @pytest.mark.parametrize(
        "panels",
        [{"p": {"over": "q"}, "q": {"over": "p"}}, {"p": {"over": "nowhere"}}],
        ids=["a-loop", "over-nobody"],
    )
    def test_the_walk_up_ends(self, panels: dict[str, object]) -> None:
        assert self._at(self._item(0), _ReadOnce(panels)) is None


class TestASceneFindingInAFile:
    def test_a_dropped_relation_is_at_the_panel_that_writes_it(self, tmp_path: Path) -> None:
        text = (
            "panel: {size: [900, 600]}\n"
            "cast: {a: {reference: alice}, b: {reference: bob}}\n"
            "panels:\n"
            "  one:\n"
            "    staging:\n"
            "      - a left_of b\n"
            "  two:\n"
            "    over: one\n"
            "    cast: {b: null}\n"
        )
        found = diagnose_source(text, source=tmp_path / "s.scene.yaml")
        assert [_line(item) for item in _of(found, "dropped-relation")] == [6]

    def test_an_unknown_key_in_a_default_no_panel_reads_is_at_the_key(self) -> None:
        text = (
            "panel: {size: [900, 600]}\n"
            "cast: {a: {reference: alice, posse: 1}}\n"
            "panels:\n"
            "  one:\n"
            "    cast: {a: null}\n"
        )
        (found,) = _of(diagnose_source(text), "unknown-key")
        assert found.region == locate(text, ("cast", "a", "posse", "[key]"))


class TestMissingLettersOfAScript:
    def test_each_is_named_at_its_own_cue(self, tmp_path: Path) -> None:
        script = HEAD + f"PANEL 1\nA\n{KANJI}\n\nPANEL 2\nB\n{KANJI}\n"
        source = tmp_path / "page.script"
        found = _of(diagnose_script(script, source=source), "missing-glyph")
        assert [(item.path, item.source, _line(item)) for item in found] == [
            (("panels", "1", "script", 0, "say", "text"), source, 5),
            (("panels", "2", "script", 0, "say", "text"), source, 9),
        ]
        assert all("U+6F22" in item.message for item in found)

    def test_a_panel_whose_lettering_was_cut_does_not_end_the_search(self) -> None:
        script = HEAD + f"PANEL 1\n@lettering: {{size: [1]}}\nA\n{KANJI}\n\nPANEL 2\nB\n{KANJI}\n"
        assert [item.panel for item in _of(diagnose_script(script), "missing-glyph")] == ["2"]

    def test_a_panel_whose_font_cannot_be_read_does_not_end_the_search(self) -> None:
        script = (
            HEAD
            + f"PANEL 1\n@lettering: {{font: nowhere.ttf}}\nA\n{KANJI}\n\nPANEL 2\nB\n{KANJI}\n"
        )
        assert [item.panel for item in _of(diagnose_script(script), "missing-glyph")] == ["2"]

    def test_its_font_is_read_from_the_folder_given(self, tmp_path: Path) -> None:
        face = _face(tmp_path / "fonts")
        script = (
            "---\ncast: {A: {reference: alice}}\n"
            f"lettering: {{font: {face.name}}}\n---\nPANEL 1\nA\n{KANJI}\n"
        )
        found = diagnose_script(script, base=face.parent)
        assert [item.rule for item in _errors(found)] == ["missing-glyph"]


class TestWhatAPanelOfAScriptIsReducedTo:
    def test_a_fault_normalising_found_and_one_validation_finds_are_both_said(self) -> None:
        script = HEAD + "PANEL 1\n@staging: 5\n@camera: {shot: huge}\nA\nHi.\n"
        assert _lines(diagnose_script(script)) == [("invalid-field", 5), ("invalid-field", 6)]

    def test_it_says_what_an_unknown_key_could_have_been(self) -> None:
        script = HEAD + "PANEL 1\n@cast: {A: {reference: alice, posse: x}}\nA\nHi.\n"
        (found,) = diagnose_script(script)
        assert found.suggestion == "pose"
        assert found.allowed is not None
        assert "expression" in found.allowed

    def test_after_thirty_two_rounds_it_says_nothing_more(self) -> None:
        sentences = ", ".join(["nonsense"] * 40)
        script = HEAD + f"PANEL 1\n@staging: [{sentences}]\nA\nHi.\n"
        found = diagnose_script(script)
        assert len(found) == 32

    def test_a_front_matter_fault_says_what_it_allows(self) -> None:
        script = "---\ncast: {A: {reference: alice, posse: x}}\n---\nPANEL 1\nA\nHi.\n"
        (found,) = diagnose_script(script)
        assert found.suggestion == "pose"
        assert found.allowed is not None
        assert "expression" in found.allowed


class TestScriptPictures:
    """A fault of a picture or its figures is at the line that brought it, `@over:` or not."""

    def _files(self, folder: Path, *, contract_too: bool) -> None:
        (folder / "p.png").write_bytes(png(900, 600))
        if contract_too:
            figures: dict[str, dict[str, object]] = {
                "ana": {"face": {"center": [250, 180], "radius": 50}, "mouth": [255, 210]}
            }
            (folder / "p.art.yaml").write_bytes(contract((900, 600), figures, []))

    def _check(self, folder: Path, script: str) -> list[Diagnostic]:
        source = folder / "page.script"
        source.write_text(script, encoding="utf-8")
        return diagnose_script(script, source=source)

    def test_a_picture_inherited_through_over_is_at_the_heading(self, tmp_path: Path) -> None:
        script = (
            HEAD + "PANEL 1\n@setting: {image: nowhere.png}\nA\nHi.\n\nPANEL 2\n@over: 1\nA\nHi.\n"
        )
        found = _of(self._check(tmp_path, script), "image-file")
        assert [(item.panel, _line(item)) for item in found] == [("1", 5), ("2", 9)]

    def test_a_missing_contract_inherited_through_over_is_at_the_heading(
        self, tmp_path: Path
    ) -> None:
        self._files(tmp_path, contract_too=False)
        script = (
            "---\ncast: {ANA: {figure: ana}}\n---\n"
            "PANEL 1\n@setting: {image: p.png}\nANA\nHi.\n\nPANEL 2\n@over: 1\nANA\nHi.\n"
        )
        found = _errors(self._check(tmp_path, script))
        assert [(item.path[:2], _line(item)) for item in found] == [
            (("panels", "1", "setting"), 5),
            (("panels", "2", "setting"), 9),
        ]

    def test_a_figure_with_no_picture_inherited_through_over_is_at_the_heading(
        self, tmp_path: Path
    ) -> None:
        script = (
            "---\npanel: {size: [900, 600]}\n---\n"
            "PANEL 1\n@cast: {ANA: {figure: ana}}\nANA\nHi.\n\nPANEL 2\n@over: 1\nANA\nHi.\n"
        )
        found = _of(self._check(tmp_path, script), "unknown-figure")
        assert [(item.panel, _line(item)) for item in found] == [("1", 5), ("2", 9)]

    def test_a_panel_whose_picture_was_cut_does_not_end_the_search(self, tmp_path: Path) -> None:
        self._files(tmp_path, contract_too=True)
        script = (
            "---\ncast: {BO: {figure: bo}}\nsetting: {image: p.png}\n---\n"
            "PANEL 1\n@setting: {place: nowhere}\nBO\nHi.\n\nPANEL 2\nBO\nHi.\n"
        )
        found = _of(self._check(tmp_path, script), "unknown-figure")
        assert [item.panel for item in found] == ["2"]

    def test_an_undrawn_figure_below_a_cut_cue_is_at_its_own_cue(self, tmp_path: Path) -> None:
        self._files(tmp_path, contract_too=True)
        script = (
            "---\ncast: {ANA: {figure: ana}, BO: {figure: bo}}\nsetting: {image: p.png}\n---\n"
            f"PANEL 1\nANA\n{TOO_LONG}\n\nBO\nHi.\n"
        )
        (found,) = _of(self._check(tmp_path, script), "unknown-figure")
        assert (found.path, _line(found)) == (("panels", "1", "script", 1, "say", "by"), 9)


class TestADeepCheck:
    """`deep` compiles the document as `build` does: with the file, the folder and the library
    the check was given."""

    def _fonts(self, tmp_path: Path) -> str:
        return _face(tmp_path / "fonts").name

    def test_a_script_reads_its_fonts_from_the_folder_given(self, tmp_path: Path) -> None:
        face = self._fonts(tmp_path)
        script = (
            "---\ncast: {A: {reference: alice}}\n"
            f"lettering: {{font: {face}}}\n---\nPANEL 1\nA\nHi.\n"
        )
        source = tmp_path / "doc" / "page.script"
        assert diagnose_script(script, source=source, base=tmp_path / "fonts", deep=True) == []

    def test_a_book_reads_its_fonts_from_the_folder_given(self, tmp_path: Path) -> None:
        face = self._fonts(tmp_path)
        text = (
            "cast: {a: {reference: alice}}\n"
            f"lettering: {{font: {face}}}\n"
            'panels:\n  one: {script: [{say: {by: a, text: "Hi."}}]}\n'
            "pages: [{tiers: [{panels: [one]}]}]\n"
        )
        source = tmp_path / "doc" / "book.scene.yaml"
        assert diagnose_source(text, source=source, base=tmp_path / "fonts", deep=True) == []


class _Stub:
    """A syntax that parses to what it is told, and records what it is asked."""

    region = Region(start=Position(line=3, column=1), end=Position(line=3, column=2))

    def __init__(self) -> None:
        self.panel: dict[str, object] = {}
        self.raises: list[Diagnostic] = []
        self.sources: list[Path | None] = []
        self.asked: list[tuple[str, tuple[str | int, ...]]] = []

    def parse(self, text: str, *, source: Path | None = None) -> DocumentIR:
        self.sources.append(source)
        if self.raises:
            raise PanelSyntaxError("refused", findings=self.raises)
        return DocumentIR(panels={"one": PanelIR.model_validate(self.panel)}, form="scene")

    def locate(self, text: str, path: tuple[str | int, ...]) -> Region:
        self.asked.append((text, path))
        return self.region


class TestASyntaxWithNoCheckOfItsOwn:
    """It is checked by parsing it, and with `deep` by compiling it, given what was given."""

    @pytest.fixture
    def stub(self, monkeypatch: pytest.MonkeyPatch) -> _Stub:
        stub = _Stub()
        frontend = Frontend(
            name="stub", extensions=(".stub",), parse=stub.parse, locate=stub.locate
        )
        monkeypatch.setitem(SYNTAXES, frontend.name, frontend)
        return stub

    def test_the_compile_is_given_the_file_the_folder_and_the_library(
        self, tmp_path: Path, stub: _Stub
    ) -> None:
        face = _face(tmp_path / "fonts")
        stub.panel = {
            "cast": {"a": {"reference": "plain"}},
            "lettering": {"font": {"regular": face.name}},
            "script": [{"verb": "say", "by": "a", "text": "Hi."}],
        }
        library = PuppetLibrary({"plain": PuppetSpec.model_validate(_FEATURELESS_PUPPET)})
        source = tmp_path / "doc" / "a.stub"
        found = diagnose(
            "x",
            syntax="stub",
            source=source,
            base=tmp_path / "fonts",
            library=library,
            deep=True,
        )
        assert found == []
        assert stub.sources == [source, source]

    def test_an_error_is_placed_by_the_frontend_in_the_file_given(self, stub: _Stub) -> None:
        stub.raises = [Diagnostic(rule="unknown-key", message="m", path=("cast", "k"))]
        (found,) = diagnose("text", syntax="stub", source=Path("a.stub"))
        assert stub.asked == [("text", ("cast", "k", "[key]"))]
        assert (found.source, found.region) == (Path("a.stub"), stub.region)

    def test_a_finding_keeps_the_file_and_place_it_has(self, stub: _Stub) -> None:
        region = Region(start=Position(line=7, column=2), end=Position(line=7, column=3))
        stub.raises = [Diagnostic(rule="syntax", message="m", source=Path("other"), region=region)]
        (found,) = diagnose("text", syntax="stub", source=Path("a.stub"))
        assert (found.source, found.region, stub.asked) == (Path("other"), region, [])

    def test_a_frontend_that_places_nothing_puts_it_at_the_start(
        self, stub: _Stub, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(SYNTAXES, "stub", dataclasses.replace(SYNTAXES["stub"], locate=None))
        stub.raises = [Diagnostic(rule="syntax", message="m")]
        (found,) = diagnose("text", syntax="stub")
        assert found.region == DOCUMENT_START
