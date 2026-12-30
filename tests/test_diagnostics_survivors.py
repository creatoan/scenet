"""What the `diagnostics` leg let through once findings became data: what each check is given,
and what is said of a panel something was cut from.

A check reads a document with a font, a folder, a root and a library, and hands each to every
stage that needs it. A fault is reported and cut, and the stages after it say nothing that
only the cut made true.
"""

import io
from pathlib import Path

import pytest
from fontTools import subset
from fontTools.ttLib import TTFont

import scenet
from scenet import Font, diagnostics
from scenet.assets.contract import PuppetLibrary, PuppetSpec
from scenet.diagnostics import (
    WORDS_PER_BALLOON,
    Diagnostic,
    _at_the_panels_masses,
    _over_the_word_limits,
    _Reduced,
    diagnose,
    diagnose_file,
    diagnose_script,
    diagnose_source,
)
from scenet.frontends.positions import KEY, locate
from scenet.frontends.registry import SYNTAXES, Frontend
from scenet.frontends.yaml_front import parse_scene_document
from scenet.ir import DocumentIR, PanelIR, SayEvent
from scenet.limits import DOCUMENT_BYTES, LIMITS
from scenet.paths import FileTooLargeError, OutsideRootError
from tests.test_diagnostics import _FEATURELESS_PUPPET  # pyright: ignore[reportPrivateUsage]
from tests.test_glyph_bounds import LATER, _composites  # pyright: ignore[reportPrivateUsage]

NEUE = Path(scenet.__file__).parent / "fonts"
CAST = "cast: {a: {reference: alice}, b: {reference: bob}}\n"
#: Fits in Comic Neue, and in nothing thirty times as wide.
SAID = 'script: [{say: {by: a, text: "Hello there, you."}}]\n'
PLACE = ("setting", "place")


def _face() -> TTFont:
    return TTFont(next(iter(sorted(NEUE.rglob("*-Regular.*tf")))))


def _bytes(face: TTFont) -> bytes:
    written = io.BytesIO()
    face.save(written)
    return written.getvalue()


def _wide() -> Font:
    """A face whose every letter takes the room of thirty, so that no balloon holds a line."""
    face = _face()
    for name, (advance, bearing) in face["hmtx"].metrics.items():
        face["hmtx"].metrics[name] = (min(advance * 30, 60_000), bearing)
    return Font.from_bytes(_bytes(face))


def _without(letter: str) -> bytes:
    """A face with every letter of a plain line but one."""
    face = _face()
    cutter = subset.Subsetter(subset.Options(notdef_outline=True))
    cutter.populate(
        text="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz .".replace(letter, "")
    )
    cutter.subset(face)
    return _bytes(face)


def _said(found: list[Diagnostic]) -> list[tuple[str, tuple[str | int, ...]]]:
    return [(item.rule, item.path) for item in found]


class TestTheFontACheckIsGiven:
    """A deep check compiles with it, as a build given the same font does."""

    DOCUMENTS = (
        ("yaml", CAST + SAID),
        (
            "yaml",
            CAST
            + "page: {size: [900, 900]}\n"
            + "panels: {one: {script: [{say: {by: a, text: Hello there friend.}}]}}\n"
            + "pages: [{tiers: [{panels: [one]}]}]\n",
        ),
        ("script", "---\ncast: {A: {reference: alice}}\n---\nPANEL 1\nA\nHello there, you.\n"),
    )

    @pytest.mark.parametrize(("syntax", "text"), DOCUMENTS, ids=["panel", "book", "script"])
    def test_a_deep_check_letters_in_it(self, syntax: str, text: str):
        assert diagnose(text, syntax=syntax, deep=True) == []
        found = diagnose(text, syntax=syntax, deep=True, font=_wide())
        assert [item.rule for item in found] == ["balloon-placement"]

    def test_so_does_the_check_of_a_syntax_with_none_of_its_own(self, stub: str):
        assert diagnose("x", syntax=stub, deep=True) == []
        found = diagnose("x", syntax=stub, deep=True, font=_wide())
        assert [item.rule for item in found] == ["balloon-placement"]

    def test_a_letter_it_cannot_draw_is_at_the_font_the_document_declares(self):
        """No key names the face given, so the finding is at `font:`, not at `regular:`."""
        text = (
            "lettering:\n  font:\n    regular: mine.ttf\n"
            f"{CAST}script: [{{say: {{by: a, text: {LATER}}}}}]\n"
        )
        found = diagnose(
            text,
            syntax="yaml",
            base={"mine.ttf": _bytes(_face())},
            font=Font.from_bytes(_composites(LATER)),
        )
        (item,) = [item for item in found if item.rule == "font-file"]
        assert item.path == ("lettering", "font")
        assert item.region == locate(text, ("lettering", "font"))


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> str:
    """A syntax with no check of its own, whose every document is one panel with a balloon."""

    def parse(text: str, *, source: Path | None = None) -> DocumentIR:
        del source
        panel = PanelIR.model_validate(
            {
                "cast": {"a": {"reference": "alice"}},
                "lettering": {} if text == "x" else {"font": {"regular": text}},
                "script": [{"verb": "say", "by": "a", "text": "Hello there, you."}],
            }
        )
        return DocumentIR(panels={"one": panel}, form="scene")

    monkeypatch.setitem(SYNTAXES, "stub", Frontend(name="stub", extensions=(".stub",), parse=parse))
    return "stub"


class TestTheRootASyntaxWithNoCheckIsReadWithin:
    """The folder its files must be inside: the one given, or its document's `scenet.toml`."""

    def _check(self, folder: Path, stub: str, *, root: Path | None) -> list[Diagnostic]:
        (folder / "doc").mkdir()
        (folder / "face.ttf").write_bytes(_bytes(_face()))
        source = folder / "doc" / "a.stub"
        return diagnose("../face.ttf", syntax=stub, source=source, deep=True, root=root)

    def test_a_file_beside_the_document_s_folder_is_outside(self, tmp_path: Path, stub: str):
        assert [item.rule for item in self._check(tmp_path, stub, root=None)] == ["font-file"]

    def test_the_root_given_holds_it(self, tmp_path: Path, stub: str):
        assert self._check(tmp_path, stub, root=tmp_path) == []

    def test_a_document_the_root_given_does_not_hold_is_refused(self, tmp_path: Path, stub: str):
        with pytest.raises(OutsideRootError):
            diagnose("x", syntax=stub, source=tmp_path / "a.stub", root=tmp_path / "doc")

    def test_so_does_the_folder_of_the_scenet_toml_above_the_document(
        self, tmp_path: Path, stub: str
    ):
        (tmp_path / "scenet.toml").write_text("", encoding="utf-8")
        assert self._check(tmp_path, stub, root=None) == []


def test_a_panel_that_lays_out_a_page_is_checked_against_the_library_given():
    library = PuppetLibrary({"plain": PuppetSpec.model_validate(_FEATURELESS_PUPPET)})
    text = "cast: {a: {reference: plain}}\npage: {width: 800}\n"
    found = diagnose_source(text, library=library)
    assert _said(found) == [("page-layout", ("page",))]


def test_a_file_over_the_limit_is_refused_as_a_document(tmp_path: Path):
    path = tmp_path / "long.panel.yaml"
    with path.open("wb") as file:
        file.truncate(DOCUMENT_BYTES + 1)
    with pytest.raises(FileTooLargeError) as refused:
        diagnose_file(path)
    assert str(refused.value.strerror).endswith("the most Scenet reads of a document")


def test_a_deep_check_compiles_a_voice_from_the_side_its_speaker_stood_on(
    monkeypatch: pytest.MonkeyPatch,
):
    """As a build does: `null` takes b out of the picture, and the voice stays on their side."""
    compiled: list[PanelIR] = []

    def recorded(panel: PanelIR, **given: object) -> None:
        del given
        compiled.append(panel)

    monkeypatch.setattr(diagnostics, "compile_ir", recorded)
    text = (
        "cast: {a: {reference: alice}, b: {reference: bob, at: left_third}}\n"
        "panels:\n  one:\n    cast: {b: null}\n"
        "    script: [{say: {by: b, off_panel: true, text: Hi.}}]\n"
    )
    assert diagnose_source(text, deep=True) == []
    (built,) = parse_scene_document(text).panels.values()
    assert compiled == [built]
    (line,) = built.script
    assert isinstance(line, SayEvent)
    assert line.off_panel == "left"


class TestWhatIsSaidOfWhatIsLeft:
    """Once a fault is cut: each later finding where it was written, and none the cut made."""

    def test_a_later_relation_keeps_the_place_it_was_written_at(self):
        text = (
            CAST + "staging:\n  - nonsense\n"
            "  - {subject: a, predicate: left_of, object: b, gap: 1}\n"
        )
        found = diagnose_source(text)
        assert _said(found) == [
            ("invalid-field", ("staging", 0)),
            ("unknown-key", ("staging", 1, "gap")),
        ]
        assert found[1].region == locate(text, ("staging", 1, "gap", KEY))

    def test_a_finding_of_a_member_cut_does_not_end_the_check(self):
        """The member cut goes on as a copy of the first, whose fault is not said of it."""
        text = (
            "cast: {a: {reference: nobody}, kid: {reference: alice, figure: ana}}\n"
            "setting: {image: p.png}\n"
        )
        assert _said(diagnose_source(text)) == [
            ("unknown-puppet", ("cast", "a", "reference")),
            ("conflicting-cast", ("cast", "kid", "reference")),
            ("image-file", ("setting", "image")),
        ]

    def test_a_fault_in_a_file_does_not_end_the_check(self, tmp_path: Path):
        """It is in that file, so there is no place in the panel to read back."""
        (tmp_path / "mine.puppet.yaml").write_text("puppet: 5\n", encoding="utf-8")
        text = (
            "cast: {a: {reference: ./mine.puppet.yaml}}\n"
            "staging: [nonsense]\nsetting: {image: nowhere.png}\n"
        )
        found = diagnose_source(text, source=tmp_path / "one.panel.yaml")
        assert {item.rule for item in found} == {"invalid-field", "puppet-file", "image-file"}

    def test_a_cast_somebody_was_cut_from_is_not_said_to_mix(self):
        """Who is a puppet and who a figure is not as written, with g's figure cut."""
        text = (
            "setting: {image: p.png}\n"
            "cast: {f: {figure: ana}, q: {reference: alice}, g: {figure: [1]}}\n"
        )
        assert _said(diagnose_source(text)) == [
            ("image-file", ("setting", "image")),
            ("invalid-field", ("cast", "g", "figure")),
        ]

    def test_figures_whose_setting_was_cut_are_not_said_to_lack_a_picture(self):
        text = "setting: {place: nowhere}\ncast: {f: {figure: ana}}\n"
        assert _said(diagnose_source(text)) == [("unknown-place", ("setting", "place"))]

    def test_a_scene_s_script_too_long_is_said_beside_an_entry_at_fault(self):
        """One entry past the limit, counting the one cut."""
        lines = "".join("      - {caption: {text: Hi.}}\n" for _ in range(LIMITS.events_per_panel))
        text = f"{CAST}panels:\n  p:\n    script:\n      - {{say: {{by: a, text: [1]}}}}\n{lines}"
        assert _said(diagnose_source(text)) == [
            ("limit", ("panels", "p", "script")),
            ("invalid-field", ("panels", "p", "script", 0, "say", "text")),
        ]

    def test_so_is_a_comic_script_s(self):
        text = "PANEL 1\n" + f"CAPTION: {'word ' * (LIMITS.characters_per_text // 4)}\n"
        text += "CAPTION: Hi.\n" * LIMITS.events_per_panel
        assert set(_said(diagnose_script(text))) == {
            ("limit", ("panels", "1", "script")),
            ("limit", ("panels", "1", "script", 0, "caption", "text")),
        }

    def test_only_its_length_is_said_of_a_script_an_entry_was_cut_from(self):
        reduced = _Reduced((), "", None)
        reduced.removed = [("script", 0)]
        assert not reduced._deleted("limit", ("script",))
        assert reduced._deleted("invalid-field", ("script",))

    def test_a_key_that_is_no_actor_id_is_said_once_however_many_sentences_fail(self):
        text = 'cast: {"the kid": {reference: alice}}\nstaging: [nonsense, more, again]\n'
        assert _said(diagnose_source(text)) == [
            ("invalid-identifier", ("cast", "the kid", KEY)),
            *(("invalid-field", ("staging", index)) for index in range(3)),
        ]

    def test_no_letter_is_said_of_a_caption_cut_from_a_script(self):
        """What stands in its place is no word of the author's, whatever the face lacks."""
        text = (
            "---\nlettering: {font: mine.ttf}\n---\n"
            f"PANEL 1\nCAPTION: {'word ' * (LIMITS.characters_per_text // 4)}\n"
        )
        found = diagnose_script(text, source=Path("p.script"), base={"mine.ttf": _without("x")})
        assert _said(found) == [("limit", ("panels", "1", "script", 0, "caption", "text"))]


def test_a_conflict_is_in_the_panel_that_wrote_the_masses():
    """Not in the one over it that was being checked, and whatever its name is."""
    item = Diagnostic(rule="conflicting-setting", message="m", path=("panels", "p", *PLACE))
    panels: dict[str, object] = {"p": {"over": "a b"}, "a b": {"setting": {"masses": []}}}
    found = _at_the_panels_masses(item, panels, "p", "", None)
    assert found is not None
    assert (found.path, found.panel) == (("panels", "a b", "setting", "masses"), "a b")


def test_a_panel_s_words_are_said_before_its_balloons():
    lines = [{"verb": "caption", "text": "so " * (WORDS_PER_BALLOON + 1)} for _ in range(2)]
    found = _over_the_word_limits(PanelIR.model_validate({"script": lines}))
    assert [path[:2] for path, _ in found] == [("script",), ("script", 0), ("script", 1)]
