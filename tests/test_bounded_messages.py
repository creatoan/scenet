"""No message grows with the text, the names or the panels it reports on.

Every message that repeats what an author wrote cuts it with `scenet.safe_yaml.echo`, and lists
no more names than `echo_few` does. So a long value in any field of a document gives a finding
of an ordinary length. Each document of the rule corpus breaks one rule; here each of its
values, keys and words is made long in turn, which reaches the messages of nearly every rule.
"""

import hashlib
import json
import re
import warnings
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import scenet
from scenet.cli import main
from scenet.core import BookCore, PageCore, PanelCore
from scenet.diagnostics import Diagnostic, diagnose
from scenet.emit.page import render_page
from scenet.emit.pdf import print_notes, render_pdf
from scenet.emit.svg import render
from scenet.errors import CoreSyntaxError, RenderError, ScenetError, UnknownActorError
from scenet.mcp import RefusedError, compile_panel
from scenet.safe_yaml import echo_few, echo_names, echo_quoted, load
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

    def test_the_others_are_panels_not_messages(self):
        written = "".join(
            f"  p{i}: {{cast: {{c{min(i, 5)}: {{reference: alice}}}}}}\n" for i in range(205)
        )
        (item,) = said(
            f"cast: {{a: {{reference: alice}}}}\nstaging: [a left_of zz]\npanels:\n{written}"
        )
        assert item.message.count("in panel p") == 5
        assert item.message.endswith("; and otherwise in 200 more panels")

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
        assert item.message == "a side of 'size' takes a number"

    def test_one_that_can_be_shown_is_still_rewritten(self):
        shown = "0x" + "f" * 78
        (item,) = said(f"panel: {{size: [{shown}, 1]}}")
        assert item.message.endswith(f"write {16**78 - 1}")
        (longer,) = said(f"panel: {{size: [{shown}f, 1]}}")
        assert longer.message == "a side of 'size' takes a number"


def test_what_a_compile_raises_and_notes_is_bounded_too():
    """`compile` says what `check` does, and what only drawing the panel finds."""
    for text in (
        f"{CAST}script: [{{sfx: {{text: '{'M' * 1_500}', size: large}}}}]",
        f"{CAST}setting: {{place: {LONG}}}",
    ):
        with pytest.raises(ScenetError) as caught:
            scenet.compile(text)
        assert_bounded(list(caught.value.findings))


def test_a_picture_whose_data_is_cut_short():
    picture = (GALLERY / "art" / "figures.png").read_bytes()
    at = picture.index(b"IDAT")
    held = int.from_bytes(picture[at - 4 : at])
    body = b"IDAT" + picture[at + 4 : at + 4 + held // 2]
    short = b"".join(
        [
            picture[: at - 4],
            (len(body) - 4).to_bytes(4),
            body,
            zlib.crc32(body).to_bytes(4),
            picture[-12:],
        ]
    )
    found = said(f"setting: {{image: {LONG}.png}}", base={f"{LONG}.png": short})
    assert any("PNG whose image data" in item.message for item in found)
    assert_bounded(found)


def test_a_control_character_in_a_name_is_written_out():
    (item,) = said('cast: {a: {reference: "é\\u202e"}}')
    assert "\u202e" not in item.message
    assert r"é\u202e" in item.message


class TestAQuotedValue:
    """Cut like any other, and never inside an escape its quoting wrote."""

    @pytest.mark.parametrize(
        ("char", "quote", "escape"),
        [
            ("\x1b", repr, r"\x1b"),
            ("\n", repr, r"\n"),
            ("\\", repr, r"\\"),
            ("\u202e", repr, r"\u202e"),
            ("\U000e0001", repr, r"\U000e0001"),
            ("é", json.dumps, r"\u00e9"),
            ("\U0001f600", json.dumps, r"\ud83d\ude00"),
        ],
        ids=["x", "n", "backslash", "u", "U", "json", "json-pair"],
    )
    def test_an_escape_is_whole_or_not_there(self, char: str, quote: Any, escape: str):
        for before in range(60, 81):
            shown = echo_quoted("a" * before + char * 30, quote)
            assert shown.endswith("...")
            assert len(shown) <= 83
            assert shown[1:-3].lstrip("a").replace(escape, "") == ""

    def test_a_short_one_is_what_the_quoting_wrote(self):
        for value in ("a\nb", "\u202e", 'say "é"', "it's", 3, None, ["a"]):
            assert echo_quoted(value) == repr(value)
            assert echo_quoted(value, json.dumps) == json.dumps(value)


class TestWhatACutDoesNotDecide:
    """A cut is how a name is shown: two long names that start alike are still two."""

    ALIKE = "k" * 90

    @pytest.mark.parametrize("key", ["setting", "lettering", "camera"])
    def test_two_faults_in_a_script_s_front_matter(self, key: str):
        found = said(
            f"---\ncast: {{a: {{reference: alice}}}}\n{key}:\n  {self.ALIKE}1: 1\n"
            f"  {self.ALIKE}2: 1\n---\nPAGE 1\nPANEL 1\n\nPANEL 2\n",
            "script",
        )
        assert [(item.rule, item.path) for item in found] == [
            ("unknown-key", (key, f"{self.ALIKE}1")),
            ("unknown-key", (key, f"{self.ALIKE}2")),
        ]

    def test_two_kinds_of_drawing_a_newer_minor_adds(self):
        document = {**golden("01-two-characters"), "format_version": "2.9"}
        document["actors"] = [
            {**actor, "drawing": {"kind": f"{self.ALIKE}{index}"}}
            for index, actor in enumerate(golden("01-two-characters")["actors"])
        ]
        with pytest.warns(UserWarning, match="a drawing of kind") as noted:
            PanelCore.from_json(json.dumps(document))
        assert str(noted[0].message).count("a drawing of kind") == 2


def test_a_name_too_long_for_a_panel_is_cut_where_check_and_build_say_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    path = tmp_path / "a.scene.json"
    path.write_text(json.dumps({"panels": {LONG: {"zz": 1}}}), encoding="utf-8")
    for command in (["check"], ["build", "-o", str(tmp_path / "out")]):
        assert main([command[0], str(path), *command[1:]]) == 1
        lines = capsys.readouterr().err.splitlines()
        # In the message: no panel compiles under it, so no finding names one (#617).
        assert any("'xxx" in line for line in lines)
        assert not any("[panel " in line for line in lines)
        for line in lines:
            assert len(line.replace(str(path), "")) <= BOUND


def test_what_mcp_refuses_with_shows_a_long_place_cut():
    """The prose, which a person reads; the finding's `where` is the whole place."""
    with pytest.raises(RefusedError) as caught:
        compile_panel(json.dumps({"panels": {LONG: {"zz": 1}}}))
    assert len(str(caught.value)) <= len(caught.value.findings) * LIST_BOUND
    assert f"panels.{LONG}.zz" in [finding.where for finding in caught.value.findings]
    with pytest.raises(RefusedError, match=r" at staging\.0\n"):
        compile_panel("staging: [a left_of b]")


@pytest.mark.parametrize(
    "written",
    [
        f"[{LONG}]\n[{LONG}]\n",
        f"{LONG} = {{a = 1}}\n{LONG}.b = 1\n",
        f"a = {{{LONG} = 1, {LONG} = 2}}\n",
    ],
    ids=["twice", "immutable", "inline"],
)
def test_a_long_key_of_a_scenet_toml_that_is_not_toml(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], written: str
):
    (tmp_path / "scenet.toml").write_text(written, encoding="utf-8")
    path = tmp_path / "a.panel.yaml"
    path.write_text("cast: {a: {reference: alice}}\n", encoding="utf-8")
    assert main(["check", str(path)]) == 1
    (line,) = capsys.readouterr().err.splitlines()
    assert re.search(r"is not TOML: .*x\.\.\. .*\(at .*\); it holds nothing yet", line)
    assert len(line.replace(str(tmp_path), "")) <= BOUND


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
        held = b"no picture"
        image = core.backdrop.image.model_copy(update={"sha256": hashlib.sha256(held).hexdigest()})
        backdrop = core.backdrop.model_copy(update={"image": image})
        core = core.model_copy(update={"backdrop": backdrop})
        with pytest.raises(RenderError, match=r"^a/xxx") as caught:
            render_pdf(book_of([], {"one": core}), resources={image.sha256: held})
        assert len(str(caught.value)) <= BOUND

    def test_a_picture_whose_bytes_are_another_file_s(self):
        core = self.framed()
        assert core.backdrop is not None
        assert core.backdrop.image is not None
        resources = {core.backdrop.image.sha256: b"another"}
        for draw in (
            lambda: render(core, resources=resources, embed_images=True),
            lambda: render_pdf(book_of([], {"one": core}), resources=resources),
        ):
            with pytest.raises(RenderError, match="is drawn over 'a/xxx") as caught:
                draw()
            assert "another file" in str(caught.value)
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

    def test_a_font_that_is_not_among_the_resources(self):
        document = golden("01-two-characters")
        for font in document["fonts"].values():
            font.update(family=LONG, style=LONG, sha256="0" * 64)
        core = PanelCore.from_json(json.dumps(document))
        for resources in (None, {"0" * 64: b"another file"}):
            with pytest.raises(RenderError, match="was lettered in xxx") as caught:
                render(core, resources=resources)
            assert len(str(caught.value)) <= BOUND
