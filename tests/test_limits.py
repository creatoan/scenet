"""Language limits: every size, count and length has a bound and a finding (#363).

The language had no upper bound on anything, so one line could make the compiler allocate
without end. Each limit is one finding, rule `limit`, at the value, that says the limit.
They are constants in `scenet.limits`, the page `docs/reference/language/limits.md` lists
them, and a host may hold a document to tighter ones.
"""

import re
from dataclasses import fields
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

import scenet
import scenet.limits
from scenet import diagnostics, images, ir
from scenet.diagnostics import RULES, diagnose_source
from scenet.errors import LimitsError, PanelSyntaxError, ScriptSyntaxError
from scenet.frontends import script_front, yaml_front
from scenet.frontends.positions import DOCUMENT_START
from scenet.frontends.script_front import parse_script
from scenet.frontends.yaml_front import parse_panel, parse_scene_document
from scenet.images import IMAGE_RULE, load_image
from scenet.lettering import FONT_RULE, load_font
from scenet.limits import LIMIT_RULE, LIMITS, Limits, exceeded, past
from scenet.safe_yaml import (
    ProfileResolver,
    _deeper_than,
    _fast_loader,
    _load_fast,
    _ProfileConstructor,
    _ProfileLoader,
)
from scenet.schema import panel_schema, scene_schema
from tests.images import png

ROOT = Path(__file__).parent.parent
PAGE = ROOT / "docs" / "reference" / "language" / "limits.md"
GALLERY = ROOT / "examples" / "gallery"
CAST = "cast: {a: {reference: alice}}\n"


def _cast(count: int) -> str:
    return (
        "cast: {" + ", ".join(f"a{index}: {{reference: alice}}" for index in range(count)) + "}\n"
    )


def _panels(count: int) -> str:
    return CAST + "panels: {" + ", ".join(f"p{index}: {{}}" for index in range(count)) + "}\n"


#: The four cases of the issue's acceptance, each with the limit it is past and where.
ACCEPTANCE = {
    "a huge panel": ("panel: {size: [1e12, 1e12]}\n" + CAST, ("panel", "size", 0)),
    "ten thousand and one panels": (_panels(LIMITS.panels_per_document + 1), ("panels",)),
    "two hundred actors": (_cast(200), ("cast",)),
    "a megabyte balloon": (
        CAST + "script: [{say: {by: a, text: " + "x" * 1_000_000 + "}}]\n",
        ("script", 0, "say", "text"),
    ),
}


class TestTheAcceptance:
    @pytest.mark.parametrize(("source", "path"), list(ACCEPTANCE.values()), ids=list(ACCEPTANCE))
    @pytest.mark.parametrize("deep", [False, True], ids=["check", "check --deep"])
    def test_check_finds_it_at_the_value_before_the_work_it_bounds(
        self, source: str, path: tuple[str | int, ...], deep: bool, monkeypatch: pytest.MonkeyPatch
    ):
        """What a limit stops is the work in proportion to the value past it: validating each
        of ten thousand panels, laying out a megabyte of text, compiling. So the finding is
        held to come before any of it, counted, not timed.

        It was timed, under a second, and a busy runner took 1.09 s on Python 3.12 to read
        the ten thousand panels' YAML -- reading, which no limit can come before. A stopwatch
        measured the runner; this measures the order of the work."""
        validated: list[object] = []
        validate = diagnostics._diagnose_panel

        def counting(*args: Any, **kwargs: Any) -> Any:
            validated.append(args)
            return validate(*args, **kwargs)

        def never(*_: object, **__: object) -> object:
            raise AssertionError("compiled a document past a limit")

        monkeypatch.setattr(diagnostics, "_diagnose_panel", counting)
        monkeypatch.setattr(diagnostics, "compile_ir", never)
        monkeypatch.setattr(diagnostics, "compile_text", never)
        found = diagnose_source(source, deep=deep)
        first = found[0]
        assert (first.rule, first.path) == (LIMIT_RULE, path)
        assert first.region is not None
        assert "at most" in first.message
        # A scene past its panel count is refused before any panel is read; a single panel
        # is validated once, which is where its limit is found.
        assert len(validated) == (0 if path == ("panels",) else 1)

    @pytest.mark.parametrize(("source", "path"), list(ACCEPTANCE.values()), ids=list(ACCEPTANCE))
    def test_build_refuses_it_under_the_rule(self, source: str, path: tuple[str | int, ...]):
        with pytest.raises(PanelSyntaxError) as caught:
            scenet.compile(source)
        assert caught.value.rule == LIMIT_RULE

    def test_the_finding_says_the_limit_and_the_value(self):
        (first, _) = diagnose_source(ACCEPTANCE["a huge panel"][0])
        assert first.message == (
            "a panel is at most 10000 units on a side in Scenet, and this is 1e+12"
        )

    def test_the_rule_is_catalogued(self):
        assert RULES[LIMIT_RULE].level == "error"


class TestEachLimit:
    def test_a_page_side(self):
        source = (
            CAST
            + "panels: {a: {}}\npage: {size: [20000, 3000]}\npages: [{tiers: [{panels: [a]}]}]\n"
        )
        (found,) = diagnose_source(source)
        assert (found.rule, found.path) == (LIMIT_RULE, ("page", "size", 0))

    def test_a_script_too_long(self):
        events = ", ".join("{caption: {text: x}}" for _ in range(LIMITS.events_per_panel + 1))
        (found,) = diagnose_source(CAST + f"script: [{events}]\n")
        assert (found.rule, found.path) == (LIMIT_RULE, ("script",))

    def test_a_description_too_long(self):
        (found,) = diagnose_source(CAST + "description: " + "x" * 3000 + "\n")
        assert (found.rule, found.path) == (LIMIT_RULE, ("description",))

    def test_a_list_form_cast(self):
        cast = ", ".join(f"{{id: a{index}, reference: alice}}" for index in range(51))
        (found,) = diagnose_source(f"cast: [{cast}]\n")
        assert (found.rule, found.path) == (LIMIT_RULE, ("cast",))

    def test_too_many_pages(self):
        pages = ", ".join("{tiers: [{panels: [a]}]}" for _ in range(LIMITS.pages_per_document + 1))
        found = diagnose_source(CAST + f"panels: {{a: {{}}}}\npages: [{pages}]\n")
        assert (found[0].rule, found[0].path) == (LIMIT_RULE, ("pages",))

    def test_too_many_panels_on_a_page(self):
        count = LIMITS.panels_per_page + 1
        names = ", ".join(f"p{index}" for index in range(count))
        source = CAST + "panels: {" + ", ".join(f"p{i}: {{}}" for i in range(count)) + "}\n"
        source += f"pages: [{{tiers: [{{panels: [{names}]}}]}}]\n"
        found = diagnose_source(source)
        assert (found[0].rule, found[0].path) == (LIMIT_RULE, ("pages", 0))

    def test_a_document_too_large(self):
        found = diagnose_source("x-pad: '" + "x" * (LIMITS.document_bytes + 1) + "'\n")
        assert [item.rule for item in found] == [LIMIT_RULE]

    def test_a_picture_with_too_many_pixels(self):
        with pytest.raises(PanelSyntaxError) as caught:
            load_image(
                "art/big.png", {"art/big.png": png(20_000, 20_000)}, loc=("setting", "image")
            )
        assert caught.value.rule == LIMIT_RULE
        assert caught.value.loc == ("setting", "image")

    def test_a_font_too_large(self):
        """Refused by its size before it is read, as every file is, under the font's own rule."""
        with pytest.raises(PanelSyntaxError) as caught:
            load_font("fonts/big.ttf", {"fonts/big.ttf": bytes(LIMITS.font_bytes + 1)}, loc=())
        assert caught.value.rule == "font-file"
        assert "larger than 64 MiB" in str(caught.value)

    def test_a_value_at_the_limit_is_taken(self):
        assert scenet.compile_panel(f"panel: {{size: [{LIMITS.panel_side:g}, 500]}}\n" + CAST).core


class TestAtTheEdge:
    """A value at a limit is taken, and one past it is refused, where it is read.

    Each with the limit tightened where it is read, so a document at it is a short one.
    """

    TEXT = "cast: {a: {reference: alice}}\n"
    SCRIPT = "PANEL 1\nA street.\n"

    @pytest.fixture
    def tight(self, monkeypatch: pytest.MonkeyPatch) -> int:
        size = len(self.TEXT.encode())
        for module in (yaml_front, diagnostics):
            monkeypatch.setattr(module, "LIMITS", Limits(document_bytes=size))
        return size

    def test_a_document_of_the_limit_is_read(self, tight: int):
        assert parse_panel(self.TEXT).cast
        assert diagnose_source(self.TEXT) == []

    def test_a_byte_more_is_refused(self, tight: int):
        source = Path("x.panel.yaml")
        with pytest.raises(PanelSyntaxError) as caught:
            parse_panel(self.TEXT + " ", source=source)
        assert (caught.value.rule, caught.value.source) == (LIMIT_RULE, source)
        assert past("document_bytes", tight + 1, tight) in str(caught.value)
        (found,) = diagnose_source(self.TEXT + " ", source=source)
        assert (found.rule, found.source, found.region) == (LIMIT_RULE, source, DOCUMENT_START)
        assert found.message == past("document_bytes", tight + 1, tight)

    def test_a_script_of_the_limit_is_read(self, monkeypatch: pytest.MonkeyPatch):
        size = len(self.SCRIPT.encode())
        monkeypatch.setattr(script_front, "LIMITS", Limits(document_bytes=size))
        assert parse_script(self.SCRIPT)
        with pytest.raises(ScriptSyntaxError) as caught:
            parse_script(self.SCRIPT + " ", source=Path("x.script.md"))
        assert (caught.value.rule, caught.value.source) == (LIMIT_RULE, Path("x.script.md"))
        assert past("document_bytes", size + 1, size) in str(caught.value)

    @pytest.mark.parametrize("count", [2, 3])
    def test_panels_up_to_the_limit_are_read(self, monkeypatch: pytest.MonkeyPatch, count: int):
        for module in (yaml_front, diagnostics):
            monkeypatch.setattr(module, "LIMITS", Limits(panels_per_document=2))
        names = ", ".join(f"p{index}: {{}}" for index in range(count))
        text, source = self.TEXT + f"panels: {{{names}}}\n", Path("x.scene.yaml")
        found = diagnose_source(text, source=source)
        if count == 2:
            assert found == []
            assert len(parse_scene_document(text).panels) == 2
            return
        assert [(item.rule, item.path, item.message) for item in found] == [
            (LIMIT_RULE, ("panels",), past("panels_per_document", 3, 2))
        ]
        assert found[0].source == source
        assert found[0].region is not None
        assert found[0].region.start.line == 2
        with pytest.raises(PanelSyntaxError) as caught:
            parse_scene_document(text, source=source)
        error = caught.value
        assert (error.rule, error.loc, error.source) == (LIMIT_RULE, ("panels",), source)
        assert past("panels_per_document", 3, 2) in str(error)

    @pytest.mark.parametrize("count", [2, 3])
    def test_panels_on_a_page_up_to_the_limit(self, monkeypatch: pytest.MonkeyPatch, count: int):
        monkeypatch.setattr(ir, "LIMITS", Limits(panels_per_page=2))
        names = [f"p{index}" for index in range(count)]
        text = self.TEXT + "panels: {" + ", ".join(f"{name}: {{}}" for name in names) + "}\n"
        text += "pages: [{tiers: [{panels: [" + ", ".join(names) + "]}]}]\n"
        found = [(item.rule, item.path, item.message) for item in diagnose_source(text)]
        expected = [(LIMIT_RULE, ("pages", 0), past("panels_per_page", 3, 2))]
        assert found == ([] if count == 2 else expected)

    def test_a_host_limit_of_one_is_a_limit(self):
        assert Limits(panels_per_page=1).panels_per_page == 1

    def test_a_host_limit_takes_what_is_at_it(self):
        text = (
            self.TEXT + "panels: {a: {panel: {size: [500, 400]}, script: [{caption: {text: x}}]}}\n"
        )
        panels = parse_scene_document(text).panels
        at_it = Limits(
            panels_per_document=1, panel_side=500, actors_per_panel=1, events_per_panel=1
        )
        assert list(exceeded(panels, at_it)) == []
        below = Limits(
            panels_per_document=1, panel_side=499, actors_per_panel=1, events_per_panel=1
        )
        (found,) = exceeded(panels, below)
        assert found.loc == ("panels", "a", "panel", "size")
        assert found.message == past("panel_side", 500, 499)

    def test_a_host_limit_on_text_takes_a_text_at_it(self):
        text = self.TEXT + "script: [{caption: {text: abc}}]\n"
        panels = {"one": parse_panel(text)}
        assert list(exceeded(panels, Limits(characters_per_text=3))) == []
        (found,) = exceeded(panels, Limits(characters_per_text=2))
        assert found.message == past("characters_per_text", 3, 2)

    @pytest.mark.parametrize(
        ("event", "verb"),
        [
            ("{say: {by: a, text: abc}}", "say"),
            ("{caption: {text: abc}}", "caption"),
            ("{sfx: {text: abc}}", "sfx"),
        ],
    )
    def test_a_text_past_a_host_limit_is_found_where_it_is(self, event: str, verb: str):
        panels = {"one": parse_panel(self.TEXT + f"script: [{{caption: {{text: x}}}}, {event}]\n")}
        (found,) = exceeded(panels, Limits(characters_per_text=2))
        assert found.loc == ("panels", "one", "script", 1, verb, "text")

    def test_a_host_limit_on_panels_counts_them(self):
        panels = parse_scene_document(self.TEXT + "panels: {a: {}, b: {}}\n").panels
        (found,) = exceeded(panels, Limits(panels_per_document=1))
        assert found.loc == ("panels",)
        assert found.message == past("panels_per_document", 2, 1)

    def test_a_host_limit_on_events_and_people(self):
        two = "cast: {a: {reference: alice}, b: {reference: bob}}\n"
        text = two + "script: [{caption: {text: x}}, {caption: {text: y}}]\n"
        panels = {"one": parse_panel(text)}
        found = [
            item.loc for item in exceeded(panels, Limits(actors_per_panel=2, events_per_panel=2))
        ]
        assert found == []
        found = [
            item.loc for item in exceeded(panels, Limits(actors_per_panel=1, events_per_panel=1))
        ]
        assert found == [("panels", "one", "cast"), ("panels", "one", "script")]
        messages = [
            item.message
            for item in exceeded(panels, Limits(actors_per_panel=1, events_per_panel=1))
        ]
        assert messages == [past("actors_per_panel", 2, 1), past("events_per_panel", 2, 1)]


class TestTheFilesAtTheEdge:
    """A picture or a font of a limit's size is read, and one past it is refused."""

    LOC = ("setting", "image")

    def test_a_picture_of_the_limit_in_bytes_is_read(self, monkeypatch: pytest.MonkeyPatch):
        """One byte more is refused before it is read, under the picture's own rule."""
        data = png(10, 20)
        monkeypatch.setattr(scenet.limits, "IMAGE_BYTES", len(data))
        assert load_image("art/a.png", {"art/a.png": data}, loc=self.LOC).width == 10
        monkeypatch.setattr(scenet.limits, "IMAGE_BYTES", len(data) - 1)
        with pytest.raises(PanelSyntaxError) as caught:
            load_image("art/a.png", {"art/a.png": data}, loc=self.LOC)
        assert (caught.value.rule, caught.value.loc) == (IMAGE_RULE, self.LOC)
        assert f"larger than {scenet.limits.describe(len(data) - 1)}" in str(caught.value)

    def test_a_picture_of_the_limit_in_pixels_is_read(self, monkeypatch: pytest.MonkeyPatch):
        data = png(10, 20)
        monkeypatch.setattr(images, "LIMITS", Limits(image_pixels=200))
        assert load_image("art/a.png", {"art/a.png": data}, loc=self.LOC).height == 20
        monkeypatch.setattr(images, "LIMITS", Limits(image_pixels=199))
        with pytest.raises(PanelSyntaxError) as caught:
            load_image("art/a.png", {"art/a.png": data}, loc=self.LOC)
        assert (caught.value.rule, caught.value.loc) == (LIMIT_RULE, self.LOC)
        said = f"image file 'art/a.png' is 10 by 20: {past('image_pixels', 200, 199)}"
        assert said in str(caught.value)

    def test_a_file_that_is_no_picture_is_found_where_it_is_named(self):
        with pytest.raises(PanelSyntaxError) as caught:
            load_image("art/a.png", {"art/a.png": b"no picture"}, loc=self.LOC)
        assert caught.value.loc == self.LOC

    def test_a_font_of_the_limit_is_read(self, monkeypatch: pytest.MonkeyPatch):
        """Read, and refused for what it is, which is no font; one byte more, for its size."""
        monkeypatch.setattr(scenet.limits, "FONT_BYTES", 8)
        where = ("lettering", "font")
        with pytest.raises(PanelSyntaxError) as caught:
            load_font("fonts/a.ttf", {"fonts/a.ttf": bytes(8)}, loc=where)
        assert (caught.value.rule, caught.value.loc) == (FONT_RULE, where)
        assert "larger than" not in str(caught.value)
        with pytest.raises(PanelSyntaxError) as caught:
            load_font("fonts/a.ttf", {"fonts/a.ttf": bytes(9)}, loc=where)
        assert (caught.value.rule, caught.value.loc) == (FONT_RULE, where)
        assert "larger than 8 bytes" in str(caught.value)


class TestTheMessage:
    @pytest.mark.parametrize(
        ("value", "written"),
        [
            (200, "200"),
            (1_000_000_000, "1000000000"),
            (2.5, "2.5"),
            (1e9, "1e+09"),
            (999_999_999.0, "999999999"),
            (1e12, "1e+12"),
        ],
    )
    def test_a_number_is_written_as_it_reads(self, value: float, written: str):
        assert past("panel_side", value, 10000.0).endswith(f"and this is {written}")
        assert past("panel_side", value, 10000.0).startswith("a panel is at most 10000 units")

    def test_a_side_says_whose_it_is(self):
        page = CAST + "panels: {a: {}}\npage: {size: [20000, 3000]}\n"
        (found,) = diagnose_source(page + "pages: [{tiers: [{panels: [a]}]}]\n")
        assert found.message.startswith("a page is at most")
        (found,) = diagnose_source(CAST + "panel: {size: [20000, 3000]}\n")
        assert found.message.startswith("a panel is at most")

    def test_a_bound_that_is_no_limit_is_an_ordinary_fault(self):
        (found,) = diagnose_source(CAST + "script: [{sfx: {text: BAM, rotate: 50}}]\n")
        assert (found.rule, found.path) == ("invalid-field", ("script", 0, "sfx", "rotate"))


class TestTheSchemaStatesThem:
    def test_the_panel_schema(self):
        schema = panel_schema()
        size = schema["$defs"]["PanelSpec"]["properties"]["size"]["anyOf"][0]["prefixItems"]
        assert {item["maximum"] for item in size} == {LIMITS.panel_side}
        cast = next(b for b in schema["properties"]["cast"]["anyOf"] if "maxItems" in b)
        assert (cast["maxProperties"], cast["maxItems"]) == (LIMITS.actors_per_panel,) * 2

    def test_the_scene_schema(self):
        panels = scene_schema()["properties"]["panels"]
        assert (panels["maxProperties"], panels["maxItems"]) == (LIMITS.panels_per_document,) * 2


class TestALimitsValue:
    def test_it_only_tightens(self):
        with pytest.raises(ValueError, match="at most"):
            Limits(actors_per_panel=LIMITS.actors_per_panel + 1)
        with pytest.raises(ValueError, match="above 0"):
            Limits(panel_side=0)

    def test_a_tighter_one_finds_what_the_language_allows(self):
        panels = parse_scene_document(_cast(3)).panels
        (found,) = exceeded(panels, Limits(actors_per_panel=2), scene=False)
        assert found.loc == ("cast",)
        assert found.message == past("actors_per_panel", 3, 2)
        assert list(exceeded(panels, LIMITS, scene=False)) == []


def _limits(**values: Any) -> Limits:
    """A `Limits` of values its types do not allow, which is what a host's own code can pass."""
    return Limits(**values)


class TestALimitIsANumber:
    """`not a number` compared false with every bound, so it lifted the bound it was (#348)."""

    @pytest.mark.parametrize("name", [item.name for item in fields(Limits)])
    @pytest.mark.parametrize("value", [float("nan"), "3", None, True, [1]])
    def test_what_is_no_number_is_refused(self, name: str, value: Any):
        with pytest.raises(LimitsError, match=f"^{name} must be"):
            _limits(**{name: value})

    @pytest.mark.parametrize(
        "name", [item.name for item in fields(Limits) if isinstance(item.default, int)]
    )
    @pytest.mark.parametrize("value", [1.5, 2.0, float("inf"), 0, -1])
    def test_a_count_is_a_whole_number(self, name: str, value: float):
        said = "a whole number, not" if isinstance(value, float) else "above 0"
        with pytest.raises(LimitsError, match=f"^{name} must be {said}"):
            _limits(**{name: value})

    @pytest.mark.parametrize(
        "name", [item.name for item in fields(Limits) if isinstance(item.default, float)]
    )
    def test_a_length_need_not_be_whole(self, name: str):
        assert getattr(_limits(**{name: 2.5}), name) == 2.5
        assert getattr(_limits(**{name: 3}), name) == 3
        with pytest.raises(LimitsError, match=f"^{name} must be above 0"):
            _limits(**{name: float("-inf")})

    def test_numpy_s_numbers_are_numbers(self):
        limits = _limits(actors_per_panel=np.int64(3), panel_side=np.float32(2.5))
        assert (limits.actors_per_panel, limits.panel_side) == (3, 2.5)

    @pytest.mark.parametrize(
        ("name", "value", "said"),
        [
            ("actors_per_panel", "3", "must be a whole number, not '3'"),
            ("panel_side", "3", "must be a number, not '3'"),
            ("panel_side", True, "must be a number, not True"),
            ("actors_per_panel", 51, "must be above 0 and at most the language's 50, not 51"),
            ("actors_per_panel", 0, "must be above 0 and at most the language's 50, not 0"),
            (
                "panel_side",
                float("nan"),
                "must be above 0 and at most the language's 10000.0, not nan",
            ),
        ],
    )
    def test_the_message_says_what_was_given(self, name: str, value: Any, said: str):
        with pytest.raises(LimitsError) as caught:
            _limits(**{name: value})
        assert str(caught.value) == f"{name} {said}"

    def test_the_bounds_themselves(self):
        assert _limits(actors_per_panel=1, panel_side=0.5).actors_per_panel == 1
        assert _limits(actors_per_panel=LIMITS.actors_per_panel, panel_side=LIMITS.panel_side)


class TestThePage:
    def test_it_lists_every_limit_with_its_value(self):
        text = PAGE.read_text(encoding="utf-8")
        for item in fields(LIMITS):
            value = getattr(LIMITS, item.name)
            row = re.search(rf"^\| `{item.name}` \| ([^|]+) \|", text, flags=re.MULTILINE)
            assert row is not None, item.name
            assert row[1].strip() == f"{value:,.0f}".replace(",", " "), item.name

    @pytest.mark.parametrize(
        "page", [ROOT / "docs" / "reference" / "api" / "guarantees.md", ROOT / "SECURITY.md"]
    )
    def test_it_is_linked_from(self, page: Path):
        assert "limits" in page.read_text(encoding="utf-8")


def _margins() -> list[tuple[str, str, float]]:
    """How close each gallery document comes to each limit it can approach, as a fraction."""
    margins: list[tuple[str, str, float]] = []
    for path in sorted([*GALLERY.glob("*.panel.yaml"), *GALLERY.glob("*.scene.yaml")]):
        document = parse_scene_document(path.read_text(encoding="utf-8"))
        used = {
            "panels_per_document": len(document.panels),
            "pages_per_document": len(document.layout.pages),
            "panel_side": max(max(panel.panel.size) for panel in document.panels.values()),
            "page_side": max(document.layout.page.size),
            "actors_per_panel": max(len(panel.cast) for panel in document.panels.values()),
            "events_per_panel": max(len(panel.script) for panel in document.panels.values()),
        }
        margins += [
            (path.name, name, value / getattr(LIMITS, name)) for name, value in used.items()
        ]
    return margins


def test_no_gallery_example_is_near_a_limit():
    """Generous for real comics: nothing in the gallery comes within half of one."""
    margins = _margins()
    closest = max(margins, key=lambda margin: margin[2])
    print(f"closest to a limit: {closest[0]} at {closest[2]:.1%} of {closest[1]}")
    assert closest[2] < 0.5, closest


class TestTheFastReader:
    """libyaml reads a document the profile allows; anything else goes back to the profile."""

    DOCUMENTS = sorted(
        path
        for folder in (
            ROOT / "examples",
            ROOT / "tests" / "rule_corpus",
            ROOT / "tests" / "finding_corpus",
        )
        for path in folder.rglob("*.yaml")
    )

    @pytest.mark.parametrize("path", DOCUMENTS, ids=[path.name for path in DOCUMENTS])
    def test_it_reads_what_the_profile_reads(self, path: Path):
        text = path.read_text(encoding="utf-8")
        fast, data = _load_fast(text)
        loader = _ProfileLoader(text)
        try:
            slow: object = loader.get_single_data()
        except yaml.YAMLError:
            assert not fast
            return
        finally:
            loader.dispose()
        if fast:
            assert repr(data) == repr(slow)

    @pytest.mark.parametrize(
        "text",
        [
            "a: !!str x\n",
            "a: &x 1\nb: *x\n",
            "a: {<<: {b: 1}}\n",
            "a:\t1\n",
            "a: 1\na: 2\n",
            "? [a]\n: 1\n",
        ],
        ids=["tag", "anchor", "merge-key", "tab", "twice", "list-key"],
    )
    def test_what_the_profile_refuses_goes_back_to_it(self, text: str):
        assert _load_fast(text) == (False, None)

    def test_a_document_the_profile_allows_is_read_fast(self):
        assert _load_fast("a: 1\nb: [x, {c: y}]\n") == (True, {"a": 1, "b": ["x", {"c": "y"}]})

    def test_every_gallery_document_is_read_fast(self):
        """None writes a tab, a tag or an anchor, so libyaml reads every one."""
        slow = [
            path.name
            for path in sorted((ROOT / "examples" / "gallery").glob("*.yaml"))
            if not _load_fast(path.read_text(encoding="utf-8"))[0]
        ]
        assert slow == []

    def test_the_fast_loader_is_libyaml_s_parser_with_the_profile_s_reading(self):
        """Built once as the module is imported, so it is asked here, where it is built."""
        loader = _fast_loader()
        assert loader is not None
        assert loader.__name__ == "_FastLoader"
        assert {_ProfileConstructor, ProfileResolver} <= set(loader.__mro__)
        assert any(base.__module__ == "yaml._yaml" for base in loader.__mro__)
        read = loader("a: 1.50\nb: yes\n")
        try:
            data = read.get_single_data()
        finally:
            read.dispose()
        assert data == {"a": 1.5, "b": "yes"}
        assert data["a"].source == "1.50"

    @pytest.mark.parametrize(
        ("text", "levels"), [("[[1]]", 2), ("{a: {b: 1}}", 2), ("[1, [2, [3]]]", 3), ("1", 0)]
    )
    def test_how_deep_a_document_is(self, text: str, levels: int):
        node = yaml.compose(text)
        assert node is not None
        assert not _deeper_than(node, levels)
        if levels:
            assert _deeper_than(node, levels - 1)
