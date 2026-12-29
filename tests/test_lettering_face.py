"""An author's lettering face: font files the document declares, read beside it.

The rule is AGENTS.md's: a font is a **declared file, never a system lookup**, so the
same document letters the same way on every machine. Until now only a library caller
could swap the face; an author could not, captions always used the shipped italic, and
`--live-text` named Source Sans Pro whatever was measured.

`lettering: {font: ...}` names the files, relative to the document -- a path written as
it would be in a link, never an absolute one, so a document carries its fonts with it
and a server compiling documents it was sent cannot be steered at its own files. The
fonts the letterers use are mostly commercial: an author can declare one; the project
can never ship one.

Two promises are checked here beyond "the face is used". Nothing about where the file
was reaches the output: Panel Core records each face by its family, style and a digest
of its bytes, and `tests/test_golden.py` holds the output to being the same from any
directory. And a Core can only be drawn in the font it was measured in: a renderer
handed a different file, or none, refuses rather than drawing text that does not fit.
"""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

import scenet
from scenet import Font
from scenet.core import CoreFont, PanelCore
from scenet.diagnostics import diagnose_file, diagnose_source
from scenet.emit.page import render_page, render_pages
from scenet.emit.strip import render_strip
from scenet.emit.svg import render
from scenet.errors import PanelSyntaxError
from scenet.frontends.script_front import parse_script
from scenet.frontends.yaml_front import parse_panel
from scenet.ir import Face
from scenet.paths import MARKER, resolve_relative
from scenet.pipeline import (
    compile_ir,
)
from scenet.solve.text import FontMetrics, load_metrics
from tests.borrowed_faces import OTHER_ITALIC, OTHER_REGULAR
from tests.cores import book_of
from tests.invariants import assert_svg_is_sound

CAST = "cast: {alice: {reference: alice}}\n"
SAY = "script:\n  - say: {by: alice, text: I _told_ you so.}\n"
CAPTION = "  - caption: {text: The next day., kind: locale}\n"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A document folder with a `fonts/` beside it, as an author would keep one."""
    fonts_dir = tmp_path / "comic" / "fonts"
    fonts_dir.mkdir(parents=True)
    shutil.copy(OTHER_REGULAR, fonts_dir / "Lettering-Regular.ttf")
    shutil.copy(OTHER_ITALIC, fonts_dir / "Lettering-Italic.ttf")
    return tmp_path / "comic"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(folder: Path, body: str, name: str = "page.panel.yaml") -> Path:
    path = folder / name
    path.write_text(body, encoding="utf-8")
    return path


class TestDeclaringIt:
    def test_a_path_names_the_regular_face(self):
        panel = parse_panel("lettering: {font: fonts/Lettering-Regular.ttf}")
        assert panel.lettering.font is not None
        assert panel.lettering.font.regular == "fonts/Lettering-Regular.ttf"
        assert panel.lettering.font.italic is None

    def test_a_mapping_names_each_face(self):
        panel = parse_panel(
            "lettering: {font: {regular: a.ttf, italic: b.ttf, bold_italic: c.ttf}}"
        )
        assert panel.lettering.font is not None
        assert (panel.lettering.font.italic, panel.lettering.font.bold_italic) == ("b.ttf", "c.ttf")

    def test_a_mapping_needs_a_regular_face(self):
        with pytest.raises(PanelSyntaxError, match="regular"):
            parse_panel("lettering: {font: {italic: b.ttf}}")


class TestTheFaceIsUsed:
    def test_dialogue_is_measured_and_drawn_in_it(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        declared = scenet.compile_panel(path)
        shipped = scenet.compile_panel(CAST + SAY)
        assert declared.core.balloons[0].box.width != shipped.core.balloons[0].box.width
        svg = render(declared.core, resources=declared.resources)
        other = FontMetrics(OTHER_REGULAR)
        assert other.glyph_outlines("y")[0][0] in svg

    def test_core_names_the_face_by_family_style_and_digest(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        core = scenet.compile_panel(path).core
        assert core.fonts[Face.REGULAR] == CoreFont(
            family="Comic Neue",
            style="Regular",
            sha256=_digest(folder / "fonts" / "Lettering-Regular.ttf"),
        )

    def test_a_declared_italic_sets_the_italic_captions(self, folder: Path):
        fonts_key = "{regular: fonts/Lettering-Regular.ttf, italic: fonts/Lettering-Italic.ttf}"
        path = _write(folder, f"lettering: {{font: {fonts_key}}}\n{CAST}{SAY}{CAPTION}")
        result = scenet.compile_panel(path)
        assert result.core.fonts[Face.ITALIC].sha256 == _digest(OTHER_ITALIC)
        assert not any("no italic face" in note.message for note in result.notes)

    def test_an_undeclared_face_falls_back_to_the_regular_and_says_so(self, folder: Path):
        path = _write(
            folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}{CAPTION}"
        )
        result = scenet.compile_panel(path)
        regular = _digest(OTHER_REGULAR)
        assert result.core.fonts[Face.ITALIC].sha256 == regular
        assert result.core.fonts[Face.BOLD_ITALIC].sha256 == regular
        assert any("no italic face" in note.message for note in result.notes)
        assert any("no bold italic face" in note.message for note in result.notes)

    def test_every_face_can_be_named(self, folder: Path):
        faces = (
            "{regular: fonts/Lettering-Regular.ttf, italic: fonts/Lettering-Italic.ttf,"
            " bold_italic: fonts/Lettering-Italic.ttf}"
        )
        path = _write(folder, f"lettering: {{font: {faces}}}\n{CAST}{SAY}{CAPTION}")
        result = scenet.compile_panel(path)
        assert result.core.fonts[Face.BOLD_ITALIC].sha256 == _digest(OTHER_ITALIC)
        assert result.notes == ()

    def test_no_note_for_a_face_nothing_uses(self, folder: Path):
        plain = "script:\n  - say: {by: alice, text: Hello.}\n"
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{plain}")
        assert scenet.compile_panel(path).notes == ()

    def test_a_panel_without_a_font_records_the_shipped_faces(self):
        fonts = scenet.compile_panel(CAST + SAY).core.fonts
        assert {font.family for font in fonts.values()} == {"Source Sans Pro"}
        assert not scenet.compile_panel(CAST + SAY).resources

    def test_the_scene_default_letters_every_panel(self, folder: Path):
        body = (
            "lettering: {font: fonts/Lettering-Regular.ttf}\n"
            "cast: {alice: {reference: alice}}\n"
            "panels:\n"
            "  one: {script: [{say: {by: alice, text: Hi.}}]}\n"
            "  two: {script: [{say: {by: alice, text: Bye.}}]}\n"
        )
        book = scenet.compile(_write(folder, body, "story.scene.yaml"))
        digests = {result.core.fonts[Face.REGULAR].sha256 for result in book.panels.values()}
        assert digests == {_digest(OTHER_REGULAR)}
        assert set(book.resources) == digests

    def test_a_comic_script_declares_it_in_the_front_matter(self, folder: Path):
        script = (
            "---\ncast: {ALICE: {reference: alice}}\n"
            "lettering: {font: fonts/Lettering-Regular.ttf}\n---\n"
            "PANEL 1\n\nALICE\nHello.\n"
        )
        path = _write(folder, script, "story.script")
        book = scenet.compile(path)
        assert book.panels["1"].core.fonts[Face.REGULAR].sha256 == _digest(OTHER_REGULAR)

    def test_live_text_names_the_declared_family(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        result = scenet.compile_panel(path)
        svg = render(result.core, resources=result.resources, live_text=True)
        assert 'font-family="Comic Neue, sans-serif"' in svg

    def test_live_text_without_a_font_names_the_shipped_family(self):
        svg = render(scenet.compile_panel(CAST + SAY).core, live_text=True)
        assert 'font-family="Source Sans Pro, sans-serif"' in svg

    def test_the_drawing_is_at_the_size_measured(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        result = scenet.compile_panel(path)
        core = result.core
        assert_svg_is_sound(
            render(core, resources=result.resources),
            size=(core.width, core.height),
            font_sizes=[balloon.font_size for balloon in core.balloons],
        )


class TestWhereTheFileIs:
    def test_it_is_read_beside_the_document_not_the_working_directory(
        self, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(elsewhere)
        regular = scenet.compile_panel(path).core.fonts[Face.REGULAR]
        assert regular.sha256 == _digest(OTHER_REGULAR)

    def test_text_can_be_given_the_folder_it_belongs_to(self, folder: Path):
        source = f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}"
        assert scenet.compile_panel(source, base=folder).core.fonts[Face.REGULAR].sha256 == _digest(
            OTHER_REGULAR
        )

    def test_text_with_no_folder_cannot_declare_a_font(self):
        source = f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}"
        with pytest.raises(PanelSyntaxError, match="no folder") as raised:
            scenet.compile_panel(source)
        assert raised.value.rule == "font-file"

    @pytest.mark.parametrize(
        "declared", ["/etc/fonts/x.ttf", "C:/Windows/Fonts/arial.ttf", "C:x.ttf"]
    )
    def test_an_absolute_path_is_refused(self, declared: str, folder: Path):
        with pytest.raises(PanelSyntaxError, match="relative") as raised:
            resolve_relative(declared, folder, what="font", rule="font-file")
        assert raised.value.rule == "font-file"

    @pytest.mark.parametrize("declared", ["fonts\\Lettering-Regular.ttf", "fonts/a\\b.ttf"])
    def test_a_backslash_is_refused_on_every_platform(self, declared: str, folder: Path):
        """A backslash separates folders on Windows and is part of a file name elsewhere,
        so a document that wrote one found its font on one machine and not another."""
        with pytest.raises(PanelSyntaxError, match="/ between folders") as raised:
            resolve_relative(declared, folder, what="font", rule="font-file")
        assert raised.value.rule == "font-file"

    def test_a_backslash_is_refused_where_the_file_would_open(self, folder: Path):
        path = _write(folder, f"lettering: {{font: 'fonts\\Lettering-Regular.ttf'}}\n{CAST}{SAY}")
        with pytest.raises(PanelSyntaxError, match="/ between folders") as raised:
            scenet.compile_panel(path)
        assert raised.value.rule == "font-file"

    def test_check_locates_a_backslash(self, folder: Path):
        path = _write(folder, f"{CAST}lettering: {{font: 'fonts\\Lettering-Regular.ttf'}}\n{SAY}")
        found = diagnose_file(path)
        assert [(item.rule, item.path) for item in found] == [("font-file", ("lettering", "font"))]
        assert found[0].region is not None
        assert found[0].region.start.line == 2

    def test_a_path_out_of_the_document_folder_is_refused_by_default(self, folder: Path):
        """A shared `../fonts/` is read only within a root that holds it (#432): an empty
        `scenet.toml` above both, or `root=` that folder."""
        (folder / "chapter").mkdir()
        path = _write(
            folder / "chapter",
            f"lettering: {{font: ../fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}",
        )
        with pytest.raises(PanelSyntaxError, match="outside the root folder") as raised:
            scenet.compile_panel(path)
        assert raised.value.rule == "font-file"
        assert scenet.compile_panel(path, root=folder).core.fonts[Face.REGULAR].sha256 == _digest(
            OTHER_REGULAR
        )
        (folder / MARKER).write_text("", encoding="utf-8")
        regular = scenet.compile_panel(path).core.fonts[Face.REGULAR]
        assert regular.sha256 == _digest(OTHER_REGULAR)

    def test_no_path_reaches_the_output(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        result = scenet.compile_panel(path)
        outputs = [
            result.core.to_json(),
            render(result.core, resources=result.resources),
            render(result.core, resources=result.resources, live_text=True),
        ]
        for text in outputs:
            assert str(folder) not in text
            assert "fonts/Lettering" not in text
            assert "Lettering-Regular" not in text

    def test_it_is_byte_identical_across_runs(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        first, second = scenet.compile_panel(path), scenet.compile_panel(path)
        assert first.core.to_json() == second.core.to_json()
        assert render(first.core, resources=first.resources) == render(
            second.core, resources=second.resources
        )

    def test_a_changed_file_is_read_again(self, folder: Path):
        """Fonts are cached by what is in them, not by where they are, so replacing the
        file -- as the playground does on every upload -- is never answered from memory."""
        font = folder / "fonts" / "Lettering-Regular.ttf"
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        before = scenet.compile_panel(path).core.fonts[Face.REGULAR].sha256
        shutil.copy(OTHER_ITALIC, font)
        assert scenet.compile_panel(path).core.fonts[Face.REGULAR].sha256 != before


class TestMistakes:
    def test_a_missing_file_is_named_as_written(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Missing.ttf}}\n{CAST}{SAY}")
        with pytest.raises(PanelSyntaxError, match=r"fonts/Missing\.ttf") as raised:
            scenet.compile_panel(path)
        assert raised.value.rule == "font-file"
        assert str(folder) not in str(raised.value).replace(str(path), "")

    def test_a_file_that_is_not_a_font_is_refused(self, folder: Path):
        (folder / "fonts" / "notes.ttf").write_text("not a font", encoding="utf-8")
        path = _write(folder, f"lettering: {{font: fonts/notes.ttf}}\n{CAST}{SAY}")
        with pytest.raises(PanelSyntaxError, match="not a font") as raised:
            scenet.compile_panel(path)
        assert raised.value.rule == "font-file"

    def test_check_locates_a_missing_font(self, folder: Path):
        path = _write(folder, f"{CAST}lettering:\n  font: fonts/Missing.ttf\n{SAY}")
        (found,) = diagnose_file(path)
        assert found.rule == "font-file"
        assert found.path == ("lettering", "font")
        assert found.region is not None
        assert found.region.start.line == 3

    def test_check_locates_the_face_in_a_mapping(self, folder: Path):
        body = (
            f"{CAST}lettering:\n  font:\n    regular: fonts/Lettering-Regular.ttf\n"
            f"    italic: fonts/Missing.ttf\n{SAY}"
        )
        (found,) = diagnose_file(_write(folder, body))
        assert found.path == ("lettering", "font", "italic")
        assert found.region is not None
        assert found.region.start.line == 5

    def test_check_reports_a_scene_default_once(self, folder: Path):
        body = (
            "lettering: {font: fonts/Missing.ttf}\n"
            "cast: {alice: {reference: alice}}\n"
            "panels:\n  one: {}\n  two: {}\n"
        )
        found = diagnose_file(_write(folder, body, "story.scene.yaml"))
        assert [(item.rule, item.path) for item in found] == [("font-file", ("lettering", "font"))]

    def test_check_of_text_with_no_folder_reports_it(self):
        (found,) = diagnose_source(f"lettering: {{font: fonts/x.ttf}}\n{CAST}")
        assert found.rule == "font-file"

    def test_check_of_a_script_finds_it_in_the_front_matter(self, folder: Path):
        script = (
            "---\ncast: {ALICE: {reference: alice}}\n"
            "lettering: {font: fonts/Missing.ttf}\n---\nPANEL 1\n\nALICE\nHello.\n"
        )
        (found,) = diagnose_file(_write(folder, script, "story.script"))
        assert found.rule == "font-file"
        assert found.path == ("lettering", "font")
        assert found.region is not None
        assert found.region.start.line == 3

    def test_a_folder_named_as_a_font_cannot_be_read(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts}}\n{CAST}{SAY}")
        with pytest.raises(PanelSyntaxError, match="is not a regular file") as raised:
            scenet.compile_panel(path)
        assert raised.value.rule == "font-file"

    def test_an_empty_path_is_refused(self, folder: Path):
        path = _write(folder, f"lettering: {{font: ''}}\n{CAST}{SAY}")
        with pytest.raises(PanelSyntaxError, match="empty") as raised:
            scenet.compile_panel(path)
        assert raised.value.rule == "font-file"

    @pytest.mark.parametrize("control", ["\\0", "\\x01", "\\x1f", "\\x7f"])
    def test_a_control_character_is_refused_not_a_crash(self, control: str, folder: Path):
        """A NUL reached the file system, which raises `ValueError` -- not an error the
        compiler reports, so `build` and `check` both ended in a traceback."""
        path = _write(folder, f'lettering: {{font: "fonts/a{control}b.ttf"}}\n{CAST}{SAY}')
        with pytest.raises(PanelSyntaxError, match="control character") as raised:
            scenet.compile_panel(path)
        assert raised.value.rule == "font-file"

    def test_check_locates_a_control_character(self, folder: Path):
        path = _write(folder, f'{CAST}lettering: {{font: "fonts/a\\0b.ttf"}}\n{SAY}')
        found = diagnose_file(path)
        assert [(item.rule, item.path) for item in found] == [("font-file", ("lettering", "font"))]
        assert "U+0000" in found[0].message

    def test_a_font_a_script_panel_names_is_reported_against_that_panel(self, folder: Path):
        script = (
            "---\ncast: {ALICE: {reference: alice}}\n---\n"
            "PANEL 1\n@lettering: {font: fonts/Missing.ttf}\n\nALICE\nHello.\n"
        )
        (found,) = diagnose_file(_write(folder, script, "story.script"))
        assert found.rule == "font-file"
        assert found.path == ("panels", "1", "lettering", "font")

    def test_check_takes_the_folder_for_text(self, folder: Path):
        source = f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}"
        assert diagnose_source(source, base=folder) == []

    def test_a_good_font_is_not_a_finding(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        assert diagnose_file(path) == []


class TestRenderingNeedsTheFont:
    def test_a_core_is_never_drawn_in_a_font_it_was_not_measured_in(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        core = scenet.compile_panel(path).core
        with pytest.raises(ValueError, match="Comic Neue"):
            render(core)

    def test_a_hand_edited_core_can_be_drawn_given_its_font(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        core = PanelCore.from_json(scenet.compile_panel(path).core.to_json())
        file = folder / "fonts" / "Lettering-Regular.ttf"
        assert render(core, resources={_digest(file): file.read_bytes()}) == render(
            scenet.compile_panel(path).core, resources=scenet.compile_panel(path).resources
        )

    def test_a_strip_and_a_page_are_drawn_from_the_same_fonts(self, folder: Path):
        body = (
            "lettering: {font: fonts/Lettering-Regular.ttf}\n"
            "cast: {alice: {reference: alice}}\n"
            "pages: [{tiers: [{panels: [one, two]}]}]\n"
            "panels:\n"
            "  one: {script: [{say: {by: alice, text: Hi.}}]}\n"
            "  two: {script: [{say: {by: alice, text: Bye.}}]}\n"
        )
        book = scenet.compile(_write(folder, body, "story.scene.yaml"))
        cores = {name: result.core for name, result in book.panels.items()}
        assert render_page(book_of((book.pages[0],), cores), 0, resources=book.resources)
        assert render_pages(book_of(book.pages, cores), resources=book.resources)
        assert render_strip(list(cores.items()), resources=book.resources)
        with pytest.raises(ValueError, match="Comic Neue"):
            render_page(book_of((book.pages[0],), cores), 0)

    def test_the_refusal_names_the_font_by_the_start_of_its_digest(self, folder: Path):
        path = _write(folder, f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        digest = _digest(folder / "fonts" / "Lettering-Regular.ttf")
        with pytest.raises(ValueError, match=rf"\(sha256 {digest[:12]}\), and that font"):
            render(scenet.compile_panel(path).core)

    def test_a_library_caller_can_still_replace_the_regular_face(self):
        other = Font.from_bytes(OTHER_REGULAR.read_bytes())
        result = scenet.compile_panel(CAST + SAY, font=other)
        assert result.core.fonts[Face.REGULAR].sha256 == other.sha256
        assert render(result.core, resources=result.resources).startswith("<?xml")

    def test_the_shipped_regular_passed_by_hand_records_the_shipped_regular(self):
        shipped = Font.from_bytes(load_metrics().data)
        result = scenet.compile_panel(CAST + SAY, font=shipped)
        assert result.core == scenet.compile_panel(CAST + SAY).core
        assert result.core.fonts[Face.REGULAR].family == "Source Sans Pro"

    def test_compile_ir_takes_the_folder_too(self, folder: Path):
        panel = parse_panel(f"lettering: {{font: fonts/Lettering-Regular.ttf}}\n{CAST}{SAY}")
        assert compile_ir(panel, base=folder).core.fonts[Face.REGULAR].sha256 == _digest(
            OTHER_REGULAR
        )

    def test_the_book_of_a_scene_given_as_text_uses_its_folder(self, folder: Path):
        body = "lettering: {font: fonts/Lettering-Regular.ttf}\n" + CAST + SAY
        book = scenet.compile(body, base=folder)
        assert (
            json.loads(book.panels["panel"].core.to_json())["fonts"]["regular"]["style"]
            == "Regular"
        )

    def test_a_script_parsed_alone_can_be_compiled_against_its_folder(self, folder: Path):
        script = (
            "---\ncast: {ALICE: {reference: alice}}\n"
            "lettering: {font: fonts/Lettering-Regular.ttf}\n---\nPANEL 1\n\nALICE\nHello.\n"
        )
        (panel,) = parse_script(script).values()
        assert compile_ir(panel, base=folder).core.fonts[Face.REGULAR].sha256 == _digest(
            OTHER_REGULAR
        )
