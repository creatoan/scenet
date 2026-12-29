"""The shipped faces: vendored in Scenet, and named in Panel Core by digest (#435).

Two promises meet here. The output of one release is the same bytes on every platform, which
it was not while the lettering face came from a font package on PyPI that could republish:
so the faces ship inside the `scenet` package, with their licences beside them, and no
dependency supplies font bytes. And a Core is drawn only in the faces it was measured in,
which it could not promise while it left the shipped faces out: so it names every face its
lettering is set in, the shipped ones included, each by the digest of its file, and a
renderer that holds no face with that digest refuses the Core rather than drawing it in
another one.
"""

import hashlib
import json
import shlex
import subprocess
import sys
from importlib.metadata import distribution
from importlib.resources import files
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

import scenet
from scenet.core import CoreFont, PanelCore
from scenet.emit.pdf import render_pdf
from scenet.emit.strip import render_strip
from scenet.emit.svg import render
from scenet.errors import CoreSyntaxError, RenderError
from scenet.ir import Face
from scenet.lettering import shipped_by_digest
from scenet.solve.text import FORMER_FACES, SHIPPED_FACES, FontMetrics
from tests.borrowed_faces import OTHER_REGULAR
from tests.cores import book_of

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_FONTS = Path(str(files("scenet").joinpath("fonts")))

#: The files the shipped text faces are, by name: Comic Neue as `scripts/build_lettering_face.py`
#: completes it, which every golden was measured in. A different file is a different font: it
#: moves the goldens, needs its licence read again, and once a release has carried it, a Core
#: names it by this digest.
COMIC_NEUE = {
    "ComicNeue-Regular.ttf": "2e0c6c3eee6ea5493e72d4a331c0454f4bf5608e45ac1ba01b9ee8ff61f9798c",
    "ComicNeue-Italic.ttf": "0d367cd952a47c60a3a7276c59a0fb43edbe7e04afec2a3b307b9b790cd5635e",
    "ComicNeue-BoldItalic.ttf": "de7e6da80fd5f6686f7a3855d7726fac4531966ca5fd55d84f618aa2d090f3f5",
}

#: The files the text faces were up to 0.17: Source Sans Pro 2.020 (regular) and 1.075
#: (italic, bold italic), byte for byte the files the `font-source-sans-pro` 0.0.1 package
#: carried. A Core compiled then names them by these digests, so they ship still.
SOURCE_SANS = {
    "SourceSansPro-Regular.ttf": "b77f3a700edd0fc0dec73258f882d5c3926c77f5caf6800a201d2166568d2309",
    "SourceSansPro-It.ttf": "36133e9f508b0b4c639e84b2a09855350be0b13700ad729ab519aa78e5c48d20",
    "SourceSansPro-BoldIt.ttf": "eab3e6c76c677dda287b2e56f41f718cc975a14150f72ef82e0a87f1b56eac4c",
}

#: Bangers 2.100, as `tests/test_display_face.py` pins it.
BANGERS = "4160a7311de9342674cce9160cde9fcbb30f48190397d86ff1b70b455af65824"

#: Each Core of 0.11 in `tests/data/`, and the first half of the SHA-256 of what 0.17 upgraded it
#: to, while the default family was still the one these were drawn in.
UPGRADED = {
    "07-gaze.core.json": "aae09b2af54f6f7a091fe9aedfb89009",
    "19-setting.outside.core.json": "8e5158d07401f239f2eda1caf1eed61e",
    "21-atmosphere.midnight.core.json": "46e83b17c51941979c7089547b782a4e",
    "27-slant.standoff.core.json": "2c1a5a7624843371b74d183a9ab9c566",
    "30-sound-effects.core.json": "65485b36d1f414132174941e85aa8835",
    "34-supplied-art.arrival.core.json": "608dfe053981453dc2419334699c491d",
    "35-figures.platform.core.json": "cafa80025ce81e274d1634b945c36962",
}

FONT_SUFFIXES = {".ttf", ".otf", ".ttc", ".woff", ".woff2"}

CAST = "cast: {alice: {reference: alice}}\n"
PLAIN = "script:\n  - say: {by: alice, text: Hello.}\n"
STRESSED = "script:\n  - say: {by: alice, text: I _told_ you so.}\n"
CAPTIONED = "script:\n  - caption: {text: The next day., kind: locale}\n"
SOUNDED = "script:\n  - sfx: {text: KRAK}\n"


def _shipped(face: Face) -> CoreFont:
    metrics = FontMetrics(SHIPPED_FACES[face])
    return CoreFont(family=metrics.family, style=metrics.style, sha256=metrics.sha256)


def _font_files() -> list[Path]:
    return sorted(path for path in PACKAGE_FONTS.rglob("*") if path.suffix in FONT_SUFFIXES)


class TestTheyShipInThePackage:
    @pytest.mark.parametrize("face", list(Face), ids=str)
    def test_every_shipped_face_is_a_file_of_the_package(self, face: Face):
        path = SHIPPED_FACES[face]
        assert path.is_file()
        assert path.resolve().is_relative_to(PACKAGE_FONTS.resolve())

    def test_the_text_faces_are_the_files_the_goldens_were_measured_in(self):
        found = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in _font_files()}
        assert {name: found.get(name) for name in COMIC_NEUE} == COMIC_NEUE

    def test_the_former_text_faces_are_the_files_older_cores_name(self):
        found = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in FORMER_FACES.values()
        }
        assert found == SOURCE_SANS

    def test_the_faces_named_are_every_font_the_package_carries(self):
        named = (*SHIPPED_FACES.values(), *FORMER_FACES.values())
        assert sorted(path.resolve() for path in named) == [
            path.resolve() for path in _font_files()
        ]

    @pytest.mark.parametrize("font", _font_files(), ids=lambda path: path.name)
    def test_each_font_has_its_licence_beside_it(self, font: Path):
        licence = (font.parent / "OFL.txt").read_text(encoding="utf-8")
        copyright_line = TTFont(str(font))["name"].getDebugName(0)
        assert copyright_line
        assert licence.splitlines()[0] == copyright_line
        assert "SIL OPEN FONT LICENSE Version 1.1" in licence

    @pytest.mark.parametrize("font", _font_files(), ids=lambda path: path.name)
    def test_each_font_says_the_same_licence(self, font: Path):
        name = TTFont(str(font))["name"]
        assert "SIL Open Font License, Version 1.1" in (name.getDebugName(13) or "")

    def test_one_folder_holds_one_family(self):
        for folder in {font.parent for font in _font_files()}:
            families = {TTFont(str(font))["name"].getDebugName(1) for font in folder.glob("*.ttf")}
            assert len(families) == 1, folder.name

    def test_the_notices_record_each_family(self):
        notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
        for font in _font_files():
            family = TTFont(str(font))["name"].getDebugName(1)
            assert f"### {family}" in notices
            assert f"src/scenet/fonts/{font.parent.name}/" in notices


def _requirements() -> list[Requirement]:
    """Every runtime dependency, and theirs, as installed: no extra, no dev group."""
    import tomllib  # noqa: PLC0415 -- only this test reads the project file

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    pending = [Requirement(line) for line in project["dependencies"]]
    seen: dict[str, Requirement] = {}
    while pending:
        requirement = pending.pop()
        name = canonicalize_name(requirement.name)
        if name in seen or (requirement.marker and not requirement.marker.evaluate({"extra": ""})):
            continue
        seen[name] = requirement
        pending.extend(Requirement(line) for line in distribution(name).requires or [])
    return sorted(seen.values(), key=lambda requirement: canonicalize_name(requirement.name))


class TestNoDependencySuppliesFontBytes:
    @pytest.mark.parametrize("requirement", _requirements(), ids=lambda req: req.name)
    def test_no_runtime_dependency_carries_a_font_file(self, requirement: Requirement):
        carried = distribution(requirement.name).files or []
        assert not [str(path) for path in carried if path.suffix.lower() in FONT_SUFFIXES]

    def test_the_font_packages_are_gone(self):
        names = {canonicalize_name(requirement.name) for requirement in _requirements()}
        assert not names & {"fonts", "font-source-sans-pro"}


class TestCoreNamesEveryFaceItLettersIn:
    def test_dialogue_names_the_regular_face(self):
        assert scenet.compile_panel(CAST + PLAIN).core.fonts == {
            Face.REGULAR: _shipped(Face.REGULAR)
        }

    def test_the_regular_face_is_named_by_the_digest_of_its_file(self):
        font = scenet.compile_panel(CAST + PLAIN).core.fonts[Face.REGULAR]
        assert font == CoreFont(
            family="Comic Neue",
            style="Regular",
            sha256=COMIC_NEUE["ComicNeue-Regular.ttf"],
        )

    def test_emphasis_names_the_bold_italic(self):
        fonts = scenet.compile_panel(CAST + STRESSED).core.fonts
        assert set(fonts) == {Face.REGULAR, Face.BOLD_ITALIC}
        assert fonts[Face.BOLD_ITALIC].sha256 == COMIC_NEUE["ComicNeue-BoldItalic.ttf"]

    def test_an_italic_caption_names_the_italic(self):
        fonts = scenet.compile_panel(CAST + CAPTIONED).core.fonts
        assert fonts == {Face.ITALIC: _shipped(Face.ITALIC)}
        assert fonts[Face.ITALIC].sha256 == COMIC_NEUE["ComicNeue-Italic.ttf"]

    def test_a_sound_effect_names_the_display_face(self):
        fonts = scenet.compile_panel(CAST + SOUNDED).core.fonts
        assert fonts == {Face.DISPLAY: _shipped(Face.DISPLAY)}
        assert fonts[Face.DISPLAY].sha256 == BANGERS

    def test_a_panel_with_no_lettering_names_no_face(self):
        core = scenet.compile_panel(CAST).core
        assert core.fonts == {}
        assert '"fonts"' not in core.to_json()

    def test_a_declared_face_is_named_only_where_it_is_used(self):
        base = {"fonts/Own.ttf": OTHER_REGULAR.read_bytes()}
        core = scenet.compile_panel(
            "lettering: {font: fonts/Own.ttf}\n" + CAST + PLAIN, base=base
        ).core
        assert set(core.fonts) == {Face.REGULAR}
        assert core.fonts[Face.REGULAR].style == "Bold"

    def test_it_is_written_and_read_back(self):
        core = scenet.compile_panel(CAST + STRESSED + "  - sfx: {text: KRAK}\n").core
        payload = json.loads(core.to_json())
        assert payload["fonts"]["regular"]["sha256"] == COMIC_NEUE["ComicNeue-Regular.ttf"]
        assert PanelCore.from_json(core.to_json()) == core

    def test_every_panel_of_a_book_names_its_faces(self):
        book = scenet.compile(
            CAST + "panels:\n"
            "  one: {script: [{say: {by: alice, text: Hi.}}]}\n"
            "  two: {script: [{sfx: {text: BAM}}]}\n"
        )
        assert set(book.panels["one"].core.fonts) == {Face.REGULAR}
        assert set(book.panels["two"].core.fonts) == {Face.DISPLAY}


class TestACoreMustNameItsFaces:
    @pytest.mark.parametrize(
        ("source", "face"),
        [
            (PLAIN, "regular"),
            (STRESSED, "bold_italic"),
            (CAPTIONED, "italic"),
            (SOUNDED, "display"),
        ],
    )
    def test_a_face_it_letters_in_and_does_not_name_is_refused(self, source: str, face: str):
        payload = json.loads(scenet.compile_panel(CAST + source).core.to_json())
        del payload["fonts"][face]
        if not payload["fonts"]:
            del payload["fonts"]
        with pytest.raises(CoreSyntaxError, match=rf"\b{face}\b"):
            PanelCore.from_json(json.dumps(payload))

    def test_a_face_named_and_not_used_is_kept(self):
        payload = json.loads(scenet.compile_panel(CAST + PLAIN).core.to_json())
        payload["fonts"]["italic"] = payload["fonts"]["regular"]
        assert Face.ITALIC in PanelCore.from_json(json.dumps(payload)).fonts

    def test_a_format_one_core_is_named_in_the_faces_shipped_when_it_was_written(self):
        """It names no face, and was drawn in the one Scenet had: never today's default."""
        old = ROOT / "tests" / "data" / "core-0.11.1" / "07-gaze.core.json"
        core = PanelCore.from_json(old.read_text(encoding="utf-8"))
        assert core.balloons
        assert core.fonts[Face.REGULAR].sha256 == SOURCE_SANS["SourceSansPro-Regular.ttf"]

    @pytest.mark.parametrize("name", UPGRADED)
    def test_a_format_one_core_upgrades_to_the_bytes_it_did(self, name: str):
        old = (ROOT / "tests" / "data" / "core-0.11.1" / name).read_text(encoding="utf-8")
        upgraded = PanelCore.from_json(old).to_json()
        assert hashlib.sha256(upgraded.encode("utf-8")).hexdigest()[:32] == UPGRADED[name]

    def test_a_format_one_core_is_set_where_its_own_face_puts_the_letters(self):
        old = ROOT / "tests" / "data" / "core-0.11.1" / "07-gaze.core.json"
        core = PanelCore.from_json(old.read_text(encoding="utf-8"))
        regular = FontMetrics(FORMER_FACES[Face.REGULAR])
        balloon = core.balloons[0]
        width = regular.measure(balloon.lines[0], balloon.font_size)
        assert balloon.setting[0].width == pytest.approx(width, abs=0.01)

    @pytest.mark.parametrize(
        "path",
        sorted((ROOT / "tests" / "golden" / "core").glob("*.core.json")),
        ids=lambda path: path.name,
    )
    def test_every_golden_core_names_every_face_with_its_digest(self, path: Path):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["format"] != "scenet.panel":
            pytest.skip("a Page Core holds no lettering")
        core = PanelCore.from_json(json.dumps(payload))
        lettered = bool(core.balloons or core.captions or core.sfx)
        assert bool(core.fonts) == lettered
        for font in payload.get("fonts", {}).values():
            assert len(font["sha256"]) == 64
            assert font["family"]
            assert font["style"]


class TestACoreOfAnEarlierReleaseStillDraws:
    """The faces of 0.17 ship on, so a Core that names them needs no font handed over."""

    OLD = ROOT / "tests" / "data" / "core-0.17.0" / "53-too-many-words.core.json"

    def test_the_former_faces_are_found_by_digest(self):
        found = shipped_by_digest()
        assert {found[digest].family for digest in SOURCE_SANS.values()} == {"Source Sans Pro"}
        assert {found[digest].family for digest in COMIC_NEUE.values()} == {"Comic Neue"}
        assert BANGERS in found

    def test_a_core_of_0_17_is_drawn_in_the_face_it_names(self):
        core = PanelCore.from_json(self.OLD.read_text(encoding="utf-8"))
        regular = FontMetrics(FORMER_FACES[Face.REGULAR])
        assert core.fonts[Face.REGULAR].sha256 == regular.sha256
        letter = core.balloons[0].lines[0][0]
        assert regular.glyph_outlines(letter)[0][0] in render(core)


class TestADifferentFaceIsRefused:
    def _with_regular(self, sha256: str) -> PanelCore:
        payload = json.loads(scenet.compile_panel(CAST + PLAIN).core.to_json())
        payload["fonts"]["regular"]["sha256"] = sha256
        return PanelCore.from_json(json.dumps(payload))

    def test_the_shipped_faces_need_not_be_handed_over(self):
        every_face = (
            "script:\n"
            "  - say: {by: alice, text: I _told_ you so.}\n"
            "  - caption: {text: The next day., kind: locale}\n"
            "  - sfx: {text: KRAK}\n"
        )
        result = scenet.compile_panel(CAST + every_face)
        assert set(result.core.fonts) == set(Face)
        assert render(result.core) == render(result.core, resources=result.resources)

    def test_a_shipped_face_handed_over_draws_the_same(self):
        core = scenet.compile_panel(CAST + PLAIN).core
        regular = FontMetrics(SHIPPED_FACES[Face.REGULAR])
        assert render(core, resources={regular.sha256: regular.data}) == render(core)

    def test_a_default_face_of_another_digest_is_refused_naming_the_face(self):
        core = self._with_regular("0" * 64)
        with pytest.raises(RenderError, match=r"regular face .*Comic Neue Regular"):
            render(core)

    def test_the_refusal_names_the_digest_it_wanted(self):
        core = self._with_regular("ab" * 32)
        with pytest.raises(RenderError, match=r"sha256 abababababab"):
            render(core)

    def test_every_renderer_refuses_it(self):
        core = self._with_regular("0" * 64)
        with pytest.raises(RenderError, match="Comic Neue Regular"):
            render_strip([("one", core)])
        with pytest.raises(RenderError, match="Comic Neue Regular"):
            render_pdf(book_of([], {"one": core}))

    def test_live_text_refuses_it_too(self):
        with pytest.raises(RenderError, match="Comic Neue Regular"):
            render(self._with_regular("0" * 64), live_text=True)

    def test_handing_over_the_font_with_that_digest_draws_it(self):
        other = FontMetrics(OTHER_REGULAR)
        core = self._with_regular(other.sha256)
        assert render(core, resources={other.sha256: other.data}) != render(
            scenet.compile_panel(CAST + PLAIN).core
        )


class TestTheFormerFaceIsOneYouCanName:
    """The way back the changelog gives, as `docs/howto/letter_in_your_own_font.md` writes it."""

    def test_the_command_and_the_key_letter_in_source_sans_pro(self, tmp_path: Path):
        page = (ROOT / "docs" / "howto" / "letter_in_your_own_font.md").read_text(encoding="utf-8")
        section = page.split("## Keep Source Sans Pro\n", 1)[1]
        command = section.split("```bash\n", 1)[1].split("\n```", 1)[0]
        key = section.split(".scene.yaml\n\n", 1)[1].split("```", 1)[0]
        program, *arguments = shlex.split(command)
        assert program == "python"
        subprocess.run([sys.executable, *arguments], cwd=tmp_path, check=True)  # noqa: S603 -- the command the page gives, on this Python
        document = tmp_path / "one.panel.yaml"
        document.write_text(
            key + CAST + STRESSED + "  - caption: {text: The next day., kind: locale}\n",
            encoding="utf-8",
        )
        fonts = scenet.compile_panel(document).core.fonts
        assert {font.sha256 for font in fonts.values()} == set(SOURCE_SANS.values())
