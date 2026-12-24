"""No message grows with the text, the names or the panels it reports on.

Every message that repeats what an author wrote cuts it with `scenet.safe_yaml.echo`, and lists
no more names than `echo_few` does. So a long value in any field of a document gives a finding
of an ordinary length. Each document of the rule corpus breaks one rule; here each of its
values, keys and words is made long in turn, which reaches the messages of nearly every rule.
"""

import json
import re
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import scenet
from scenet.core import BookCore, PageCore, PanelCore
from scenet.diagnostics import Diagnostic, diagnose
from scenet.emit.page import render_page
from scenet.emit.pdf import print_notes, render_pdf
from scenet.emit.svg import render
from scenet.errors import CoreSyntaxError, RenderError, ScenetError, UnknownActorError
from scenet.safe_yaml import echo, echo_few, echo_names, load
from tests.cores import book_of

HERE = Path(__file__).parent
CORPUS = sorted(path for path in (HERE / "rule_corpus").iterdir() if path.is_file())
GALLERY = HERE.parent / "examples" / "gallery"
#: Longer than anything a message may hold, by far.
LONG = "x" * 5_000
#: The most a message holds: its own words, and a few pieces of the document cut at 80.
BOUND = 600
#: The most any message holds, one that lists names or panels included.
LIST_BOUND = 1_280


def lengthened(value: object) -> Iterator[object]:
    """The value with each text and each key in it made long, one at a time."""
    if isinstance(value, dict):
        for key, held in value.items():
            yield {(f"{at}{LONG}" if at == key else at): under for at, under in value.items()}
            for changed in lengthened(held):
                yield {**value, key: changed}
    elif isinstance(value, list):
        for index, held in enumerate(value):
            for changed in lengthened(held):
                yield [*value[:index], changed, *value[index + 1 :]]
    elif isinstance(value, str):
        yield value + LONG
        words = value.split(" ")
        if len(words) > 1:
            for index, word in enumerate(words):
                yield " ".join([*words[:index], word + LONG, *words[index + 1 :]])
    else:
        yield LONG


def long_documents(path: Path) -> Iterator[tuple[str, str]]:
    """A corpus document with one thing in it made long, and the syntax it is in."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".script":
        for word in re.finditer(r"[^\s(){}\[\]:,.]+", text):
            yield text[: word.end()] + LONG + text[word.end() :], "script"
            yield text[: word.end()] + LONG.upper() + text[word.end() :], "script"
        return
    try:
        document = load(text)
    except Exception:
        # Not Scenet YAML, which is the fault it is there for: made long as text.
        for word in re.finditer(r"\S+", text):
            yield text[: word.end()] + LONG + text[word.end() :], "yaml"
        return
    for changed in lengthened(document):
        yield json.dumps(changed), "json"


def assert_bounded(found: list[Diagnostic], bound: int = BOUND) -> None:
    for item in found:
        assert len(item.message) <= bound, (item.rule, item.message[:300])


def said(text: str, syntax: str = "yaml", base: dict[str, bytes] | None = None) -> list[Diagnostic]:
    found = diagnose(text, syntax=syntax, base=base)
    assert found
    return found


@pytest.mark.parametrize("path", CORPUS, ids=lambda path: path.name)
def test_a_long_value_in_any_field_gives_a_message_of_an_ordinary_length(path: Path):
    tried = 0
    for text, syntax in long_documents(path):
        assert_bounded(diagnose(text, syntax=syntax, base=path.parent, root=HERE.parent))
        tried += 1
    assert tried


class TestAFileSentWithTheDocument:
    """A file sent beside a document is its sender's, so its names and keys are said back."""

    def test_a_puppet_file(self):
        puppet = load((GALLERY / "puppets" / "pip.puppet.yaml").read_text(encoding="utf-8"))
        for changed in lengthened(puppet):
            sent = {"p.puppet.json": json.dumps(changed).encode()}
            assert_bounded(
                diagnose("cast: {a: {reference: p.puppet.json}}", syntax="yaml", base=sent)
            )

    def test_an_artwork_contract(self):
        picture = (GALLERY / "art" / "figures.png").read_bytes()
        contract = load((GALLERY / "art" / "figures.art.yaml").read_text(encoding="utf-8"))
        document = (
            "setting: {image: figures.png}\ncast: {a: {figure: nobody}}\n"
            "script: [{say: {by: a, text: hi}}]"
        )
        for changed in lengthened(contract):
            sent = {
                "figures.png": picture,
                "figures.art.json": json.dumps(changed).encode(),
            }
            assert_bounded(said(document, base=sent))


#: More names than a message lists.
MANY = 300
CAST = "cast: {a: {reference: alice}, b: {reference: bob}}\n"


class TestAList:
    """However many panels, actors, keys or characters there are, a message names a few."""

    @pytest.mark.parametrize(
        ("text", "rule"),
        [
            (
                "panels:\n" + "".join(f"  p{i}: {{}}\n" for i in range(MANY)) + "  z: {over: no}",
                "composition",
            ),
            (
                "panels:\n"
                + "".join(f"  p{i}: {{over: p{(i + 1) % MANY}}}\n" for i in range(MANY)),
                "composition",
            ),
            (
                "panels:\n"
                + "".join(f"  p{i}: {{}}\n" for i in range(MANY))
                + "pages: [{tiers: [{panels: [zz]}]}]",
                "page-layout",
            ),
            (
                f"cast: {{{', '.join(f'c{i}: {{reference: alice}}' for i in range(50))}}}\n"
                "staging: [zz left_of c1]",
                "unknown-actor",
            ),
            (
                f"cast: [{{id: a, remove: true, {', '.join(f'k{i}: 1' for i in range(MANY))}}}]",
                "invalid-field",
            ),
            (
                f"cast: [{{a: {{{', '.join(f'k{i}: 1' for i in range(MANY))}}}}}]",
                "missing-field",
            ),
            (
                f"{CAST}script: [{{caption: {{text: "
                f"'{''.join(chr(0x4E00 + i) for i in range(1_900))}'}}}}]",
                "missing-glyph",
            ),
        ],
        ids=["over", "cycle", "pages", "cast", "removed", "mapping-form", "glyphs"],
    )
    def test_it_ends_in_how_many_more_there_are(self, text: str, rule: str):
        found = said(text)
        assert_bounded(found, LIST_BOUND)
        assert any(re.search(r"\d+ more\b", item.message) for item in found if item.rule == rule)

    def test_the_problems_of_a_script_s_page_format(self):
        keys = ", ".join(f"k{i}: 1" for i in range(MANY))
        (item,) = said(f"---\n{CAST}page: {{{keys}}}\n---\nPAGE 1\nPANEL 1\n", "script")
        assert item.message.endswith(f"\n  and {MANY - 5} more")
        assert_bounded([item])

    def test_names_as_long_as_they_may_be_are_fewer(self):
        """Two lists in one message, said by each of six panels, is the longest there is."""
        names = [f"{letter * 60}{number}" for letter in "ab" for number in range(10, 30)]
        cast = ", ".join(
            f"{name}: {{{'figure: f' if name[0] == 'a' else 'reference: alice, facing: left, x-'}"
            f"{name[-2:]}{': 1' if name[0] == 'b' else ''}}}"
            for name in names
        )
        for panels in ("", "panels: {" + ", ".join(f"p{i}: {{}}" for i in range(6)) + "}"):
            found = said(f"cast: {{{cast}}}\n{panels}")
            assert any(item.message.count(" more)") == 2 for item in found)
            assert_bounded(found, LIST_BOUND)
        assert echo_few(["n" * 80] * 6) == [*["n" * 80] * 5, "and 1 more"]
        assert echo_few(["n" * 80] * 5) == ["n" * 80] * 5

    def test_a_short_list_is_said_whole(self):
        names = [f"n{number:02}" for number in range(20)]
        assert echo_few(names) == names
        assert echo_names(reversed(names)) == str(names)
        assert echo_few([*names, "n20"]) == [*names, "and 1 more"]


class TestAFaultInADefault:
    """Said once, with what each panel said of it: the first few, and how many others."""

    @staticmethod
    def message(panels: int) -> str:
        written = "".join(
            f"  p{i}: {{cast: {{c{i}: {{reference: alice}}}}}}\n" for i in range(panels)
        )
        (item,) = said(
            f"cast: {{a: {{reference: alice}}}}\nstaging: [a left_of b]\npanels:\n{written}"
        )
        assert item.path == ("staging", 0)
        return item.message

    def test_five_panels_are_each_named(self):
        message = self.message(5)
        assert [f"in panel p{i}: " in message for i in range(5)] == [True] * 5
        assert "more" not in message

    def test_a_sixth_is_counted(self):
        assert self.message(6) == self.message(5) + "; and otherwise in 1 more panel"

    def test_its_length_does_not_grow_with_the_panels(self):
        message = self.message(MANY)
        assert message == self.message(5) + f"; and otherwise in {MANY - 5} more panels"
        assert len(message) <= LIST_BOUND

    def test_long_messages_are_said_of_fewer_panels(self):
        written = "".join(
            f"  {chr(97 + i) * 64}: {{cast: {{{chr(97 + i) * 60}: {{reference: alice}}}}}}\n"
            for i in range(20)
        )
        (item,) = said(
            f"cast: {{a: {{reference: alice}}}}\nstaging: [{'y' * 64} left_of {'z' * 64}]\n"
            f"panels:\n{written}"
        )
        assert re.search(r"; and otherwise in 1[6-9] more panels$", item.message)
        assert_bounded([item], LIST_BOUND)


class TestANumberInAnotherBase:
    """`0x400` is text, and the message says what to write; no number too long to say is said."""

    @pytest.mark.parametrize(
        "written", ["0x" + "f" * 5_000, "0b" + "1" * 20_000, "0" + "7" * 5_000]
    )
    def test_one_of_thousands_of_digits_is_an_ordinary_finding(self, written: str):
        (item,) = said(f"panel: {{size: [{written}, 1]}}")
        assert (item.rule, item.path) == ("invalid-field", ("panel", "size", 0))
        assert item.message == "Input should be a valid number"

    def test_one_that_can_be_shown_is_still_rewritten(self):
        shown = "0x" + "f" * 78
        (item,) = said(f"panel: {{size: [{shown}, 1]}}")
        assert item.message.endswith(f"write {16**78 - 1}")
        (longer,) = said(f"panel: {{size: [{shown}f, 1]}}")
        assert longer.message == "Input should be a valid number"


def test_what_a_compile_raises_and_notes_is_bounded_too():
    """`compile` says what `check` does, and what only drawing the panel finds."""
    for text in (
        f"{CAST}script: [{{sfx: {{text: '{'M' * 1_500}', size: large}}}}]",
        f"{CAST}setting: {{place: {LONG}}}",
    ):
        with pytest.raises(ScenetError) as caught:
            scenet.compile(text)
        assert_bounded(list(caught.value.findings))


def test_a_control_character_in_a_name_is_written_out():
    (item,) = said('setting: {place: "a\\u202Eb"}')
    assert "\u202e" not in item.message
    assert echo("a\u202eb") in item.message


GOLDEN_CORES = HERE / "golden" / "core"
BOOK = (
    "cast: {a: {reference: alice}}\npages: [{tiers: [{panels: [one, two]}]}]\n"
    "panels: {one: {script: [{say: {by: a, text: hi}}]}, two: {}}"
)
CoreModels = type[PanelCore] | type[PageCore] | type[BookCore]


def golden(name: str) -> dict[str, Any]:
    return json.loads((GOLDEN_CORES / f"{name}.core.json").read_text(encoding="utf-8"))


def refusal(model: CoreModels, document: object) -> str:
    """What reading the document as a Core is refused with."""
    with pytest.raises(CoreSyntaxError) as caught:
        model.from_json(json.dumps(document))
    return str(caught.value)


def with_a_key_longer(value: object) -> Iterator[object]:
    """The value with a long key more in each object in it, one at a time."""
    if isinstance(value, dict):
        yield {**value, LONG: 1}
        for key, held in value.items():
            for changed in with_a_key_longer(held):
                yield {**value, key: changed}
    elif isinstance(value, list):
        for index, held in enumerate(value):
            for changed in with_a_key_longer(held):
                yield [*value[:index], changed, *value[index + 1 :]]


class TestACore:
    """A Core read back is a document too, whoever wrote it: panel, page and book."""

    @pytest.mark.parametrize(
        ("model", "name"),
        [
            (PanelCore, "01-two-characters"),
            (PanelCore, "34-supplied-art.framed"),
            (PageCore, "26-insets.page-1"),
            (BookCore, ""),
        ],
        ids=["panel", "supplied-art", "page", "book"],
    )
    def test_a_long_value_in_any_field_is_refused_or_noted_in_a_few_words(
        self, model: CoreModels, name: str
    ):
        document = golden(name) if name else json.loads(scenet.compile(BOOK).core.to_json())
        refused: list[str] = []
        for changed in (*lengthened(document), *with_a_key_longer(document)):
            assert isinstance(changed, dict)
            for version in ("2.0", "2.9"):
                sent = {**changed, "format_version": version}
                with warnings.catch_warnings(record=True) as noted:
                    warnings.simplefilter("always")
                    try:
                        model.from_json(json.dumps(sent))
                    except CoreSyntaxError as raised:
                        refused.append(str(raised))
                for note in noted:
                    assert len(str(note.message)) <= BOUND, str(note.message)[:300]
        assert refused
        for message in refused:
            assert len(message) <= LIST_BOUND, message[:300]

    def test_a_list_of_problems_ends_in_how_many_more_there_are(self):
        document = golden("01-two-characters")
        keys = {f"k{number:03}": 1 for number in range(MANY)}
        message = refusal(PanelCore, {**document, **keys})
        assert message.endswith(f"\n  and {MANY - 20} more")
        assert message.count("\n") == 21
        few = refusal(PanelCore, {**document, **dict(list(keys.items())[:20])})
        assert few.count("\n") == 20
        assert "more" not in few

    def test_what_a_newer_minor_adds_is_named_a_few_at_a_time(self):
        document = {**golden("01-two-characters"), "format_version": "2.9"}
        keys = {f"k{number:03}": 1 for number in range(MANY)}
        with pytest.warns(UserWarning, match=f"PanelCore.k019, and {MANY - 20} more, which"):
            PanelCore.from_json(json.dumps({**document, **keys}))

    def test_a_drawing_of_an_unknown_kind(self):
        document = {**golden("01-two-characters"), "format_version": "2.9"}
        actor = golden("01-two-characters")["actors"][0]
        document["actors"] = [{**actor, "drawing": {"kind": LONG}}]
        with pytest.warns(UserWarning, match="a drawing of kind") as noted:
            PanelCore.from_json(json.dumps(document))
        assert len(str(noted[0].message)) <= BOUND

    def test_an_extension_it_requires(self):
        document = {**golden("01-two-characters"), "extensions_required": [f"org.{LONG}"]}
        message = refusal(PanelCore, document)
        assert 'requires the extension "org.xxx' in message
        assert len(message) <= BOUND

    def test_a_place_however_deep(self):
        """Half a surrogate pair is looked for in what the format leaves open too."""
        inner: object = "\ud800"
        for _ in range(40):
            inner = {LONG: inner}
        message = refusal(PanelCore, {**golden("01-two-characters"), "extras": inner})
        assert "half of a surrogate pair" in message
        assert re.search(r"\.and \d+ more: contains", message)
        assert len(message) <= BOUND

    def test_the_lettering_s_runs_and_offsets(self):
        document = json.loads(scenet.compile(BOOK).core.to_json())["panels"][0]["core"]
        balloon = document["balloons"][0]
        misspelled = {**balloon, "runs": [[{"text": LONG, "face": "regular"}]]}
        message = refusal(PanelCore, {**document, "balloons": [misspelled]})
        assert "the runs of line 0 spell" in message
        assert len(message) <= BOUND
        line = "a" * MANY
        cut = {
            **balloon,
            "lines": [line],
            "runs": [[{"text": letter, "face": "regular"} for letter in line]],
        }
        message = refusal(PanelCore, {**document, "balloons": [cut]})
        assert f": [{', '.join('1' * 20)}, and {MANY - 20} more]" in message

    def test_a_panel_s_id_held_twice(self):
        document = json.loads(scenet.compile(BOOK).core.to_json())
        for panel in document["panels"]:
            panel["id"] = "/".join(["x" * 60] * 80)
        message = refusal(BookCore, document)
        assert "is the id of panels.0 already" in message
        assert len(message) <= BOUND

    def test_an_actor_asked_for(self):
        core = PanelCore.model_validate(golden("01-two-characters"))
        for ask in (core.actor, core.speaker):
            with pytest.raises(UnknownActorError) as caught:
                ask(LONG)
            assert len(str(caught.value)) <= BOUND


class TestDrawingACore:
    """What an emitter refuses or notes names the Core's picture, panel or colour, cut."""

    PICTURE = f"a/{LONG}.png"

    def framed(self) -> PanelCore:
        document = golden("34-supplied-art.framed")
        document["backdrop"]["image"]["href"] = self.PICTURE
        return PanelCore.from_json(json.dumps(document))

    def test_a_picture_whose_bytes_are_not_given(self):
        core = self.framed()
        for draw in (
            lambda: render(core, embed_images=True),
            lambda: render_pdf(book_of([], {"one": core})),
        ):
            with pytest.raises(RenderError, match="is drawn over 'a/xxx") as caught:
                draw()
            assert len(str(caught.value)) <= BOUND

    def test_a_picture_print_cannot_read(self):
        core = self.framed()
        assert core.backdrop is not None
        assert core.backdrop.image is not None
        with pytest.raises(RenderError, match=r"^a/xxx") as caught:
            render_pdf(
                book_of([], {"one": core}), resources={core.backdrop.image.sha256: b"no picture"}
            )
        assert len(str(caught.value)) <= BOUND

    def test_what_print_notes(self):
        core = self.framed()
        assert core.backdrop is not None
        assert core.backdrop.image is not None
        small = core.backdrop.image.model_copy(update={"pixels": (10, 10)})
        backdrop = core.backdrop.model_copy(update={"image": small})
        notes = print_notes({LONG: core.model_copy(update={"backdrop": backdrop})})
        assert any("the picture 'a/xxx" in note for note in notes)
        for note in notes:
            assert len(note) <= BOUND

    def test_a_page_that_places_a_panel_the_book_does_not_hold(self):
        book = scenet.compile(BOOK).core
        assert isinstance(book, BookCore)
        page = book.pages[0]
        frame = page.frames[0].model_copy(update={"panel": LONG})
        other = book.model_copy(update={"pages": (page.model_copy(update={"frames": (frame,)}),)})
        for draw in (lambda: render_page(other, 0), lambda: render_pdf(other)):
            with pytest.raises(RenderError, match="places panel 'xxx") as caught:
                draw()
            assert len(str(caught.value)) <= BOUND
