"""The JSON Schema of a Panel Core and of a Page Core, published beside the language's (#365).

A Core is a format people edit, share and read with other tools, so it has a schema as the
documents people write do: generated from the models that read it back, so the two cannot
disagree, and checked here against every Core the gallery compiles to.
"""

import copy
import json
import warnings
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

from scenet.cli import main
from scenet.core import PageCore, PanelCore
from scenet.errors import CoreSyntaxError
from scenet.schema import core_schema, page_core_schema
from tests.plain_ids import plain

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = sorted((ROOT / "tests" / "golden" / "core").glob("*.core.json"))
SHIPPED = {
    "core": ROOT / "editor" / "schemas" / "core.schema.json",
    "page-core": ROOT / "editor" / "schemas" / "page-core.schema.json",
}


def _written(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def _is_page(path: Path) -> bool:
    return "frames" in json.loads(path.read_text(encoding="utf-8"))


def test_the_gallery_compiled_cores_to_check():
    assert len(GOLDEN) > 100
    assert any(_is_page(path) for path in GOLDEN)
    assert not all(_is_page(path) for path in GOLDEN)


@pytest.mark.parametrize("make", [core_schema, page_core_schema])
def test_it_is_a_valid_schema(make: Any):
    Draft202012Validator.check_schema(make())


@pytest.mark.parametrize("path", GOLDEN, ids=lambda path: path.name)
def test_every_golden_core_validates_against_its_schema(path: Path):
    schema = page_core_schema() if _is_page(path) else core_schema()
    document = json.loads(path.read_text(encoding="utf-8"))
    errors = [
        f"{'/'.join(str(part) for part in error.absolute_path)}: {error.message[:120]}"
        for error in Draft202012Validator(schema).iter_errors(document)
    ]
    assert not errors


def _a_panel(name: str = "30-sound-effects") -> dict[str, Any]:
    return json.loads((ROOT / "tests" / "golden" / "core" / f"{name}.core.json").read_text())


@pytest.mark.parametrize(
    ("name", "path", "value"),
    [
        ("30-sound-effects", ("sfx", 0, "fill"), 'x" onload="alert(1)'),
        ("21-atmosphere.midnight", ("backdrop", "masses", 0, "tone"), "red"),
        ("30-sound-effects", ("actors", 0, "id"), "a b"),
        ("30-sound-effects", ("width",), "wide"),
    ],
)
def test_a_hostile_core_does_not_validate(name: str, path: tuple[str | int, ...], value: object):
    document = copy.deepcopy(_a_panel(name))
    node: Any = document
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    assert not Draft202012Validator(core_schema()).is_valid(document)


def test_an_unknown_key_is_refused_as_the_reader_refuses_it():
    document = _a_panel()
    document["extra_key"] = 1
    assert not Draft202012Validator(core_schema()).is_valid(document)


def test_the_schema_says_what_it_describes():
    assert core_schema()["title"] == "Scenet Panel Core"
    assert page_core_schema()["title"] == "Scenet Page Core"
    assert core_schema()["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_an_identifier_is_written_once():
    """Its pattern is some twelve thousand characters; every id refers to the one definition."""
    text = _written(core_schema())
    assert text.count('"pattern": "^(?!') == 1
    assert len(text) < 400_000


@pytest.mark.parametrize(("flag", "kind"), [("--core", "core"), ("--page-core", "page-core")])
def test_the_command_writes_it(tmp_path: Path, flag: str, kind: str):
    target = tmp_path / "out.json"
    assert main(["schema", flag, "-o", str(target)]) == 0
    expected = {"core": core_schema, "page-core": page_core_schema}[kind]()
    assert target.read_text(encoding="utf-8") == _written(expected)


def test_it_is_one_schema_at_a_time(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit):
        main(["schema", "--core", "--scene"])
    assert "not allowed with" in capsys.readouterr().err


@pytest.mark.parametrize("kind", ["core", "page-core"])
def test_the_shipped_schema_is_up_to_date(kind: str):
    make = {"core": core_schema, "page-core": page_core_schema}[kind]
    path = SHIPPED[kind]
    assert path.exists(), f"{path} is missing; run `npm run schemas` in editor/"
    assert path.read_text(encoding="utf-8") == _written(make()), (
        f"{path} is stale; run `npm run schemas` in editor/"
    )


def _strings_without_a_rule(node: object, path: str = "") -> list[str]:
    """Every place a schema takes a string and says nothing of which strings."""
    found: list[str] = []
    if isinstance(node, dict):
        kinds = node.get("type")
        takes_text = kinds == "string" or (isinstance(kinds, list) and "string" in kinds)
        if takes_text and not {"pattern", "enum", "const"} & set(node):
            found.append(path)
        for key, value in node.items():
            found += _strings_without_a_rule(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += _strings_without_a_rule(value, f"{path}/{index}")
    return found


@pytest.mark.parametrize("make", [core_schema, page_core_schema])
def test_every_string_an_output_is_drawn_from_says_what_it_may_hold(make: Any):
    """Text a Core holds reaches an SVG, a PDF and an export; what none can hold is refused.

    `extras` and `extensions` are the exception: never interpreted, and never drawn.
    """
    schema = make()
    unruled = [
        path for path in _strings_without_a_rule(schema) if not path.startswith("/$defs/JsonValue")
    ]
    assert unruled == []


def _edit(document: dict[str, Any], path: tuple[str | int, ...], value: object) -> dict[str, Any]:
    document = copy.deepcopy(document)
    node: Any = document
    for part in path[:-1]:
        node = node[part]
    if value is DELETE:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return document


DELETE = object()
SITE = "https://creatoan.github.io/scenet/schemas/core"

#: Edits of a format-2 panel, hostile and not. Each is refused by both or accepted by both.
#: What a schema cannot say is not here: a balloon's runs spelling its lines, and whether this
#: reader implements an extension a document requires.
EDITS: list[tuple[tuple[str | int, ...], object]] = [
    (("extensions",), {"BAD": 1}),
    (("extensions",), {"com.example.x": 1}),
    (("extensions",), {"com.example": {"BAD": 1}}),
    (("actors", 0, "extensions"), {"x": 1}),
    (("format_version",), "banana"),
    (("format_version",), "3.0"),
    (("format_version",), "1.0"),
    (("format_version",), "2.3"),
    (("format_version",), "02.0"),
    (("format_version",), chr(0x0662) + "." + chr(0x0660)),
    (("format_version",), "2." + "9" * 12),
    (("format_version",), DELETE),
    (("format",), DELETE),
    (("format",), "scenet.page"),
    (("$schema",), "javascript:alert(1)"),
    (("$schema",), f"{SITE}/2.1/page.schema.json"),
    (("$schema",), f"{SITE}/2.4/panel.schema.json"),
    (("$schema",), DELETE),
    (("units",), "1mm"),
    (("units",), DELETE),
    (("extensions_required",), ["Not A Name"]),
    (("actors", 0, "drawing", "kind"), "mannequinn"),
    (("actors", 0, "drawing", "kind"), "parts"),
    (("actors", 0, "drawing"), {"kind": "parts"}),
    (("actors", 0, "drawing"), {}),
    (("actors", 0, "body_plan"), "quadruped"),
    (("actors", 0, "body_plan"), "a\x01b"),
    (("actors", 0, "drawing", "kind"), DELETE),
    (("actors", 0, "drawing"), DELETE),
    (("actors", 0, "pose"), "a\x01b"),
    (("actors", 0, "pose"), "</text><script>"),
    (("balloons", 0, "lines", 0), "a\x1bb"),
    (("sfx", 0, "glyphs", 0, "char"), ""),
    (("sfx", 0, "glyphs", 0, "char"), "AB"),
    (("sfx", 0, "text"), "￾"),
    (("backdrop", "masses", 0, "kind"), "</text><script>alert(1)</script>"),
    (("fonts", "regular"), {"family": "F", "style": "R", "sha256": "a(HI)Tj/Imb>>/X"}),
    (("fonts", "regular"), {"family": "F", "style": "R", "sha256": "0" * 64}),
    (("fonts", "regular"), {"family": "F\x01", "style": "R", "sha256": "0" * 64}),
]


def _reads(document: dict[str, Any]) -> bool:
    try:
        PanelCore.from_json(json.dumps(document))
    except CoreSyntaxError:
        return False
    return True


@pytest.mark.parametrize(
    ("path", "value"),
    EDITS,
    ids=lambda part: plain(part)[:24] if part is not DELETE else "del",
)
def test_the_schema_and_the_reader_agree(path: tuple[str | int, ...], value: object):
    document = _edit(_a_panel("37-left-to-right.street"), path, value)
    if path == ("format_version",) and value is DELETE:
        # Without its version a document reads as format 1, if it is one.
        document = _edit(document, ("format",), DELETE)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        read = _reads(document)
    assert Draft202012Validator(core_schema()).is_valid(document) == read


@pytest.mark.parametrize("path", GOLDEN, ids=lambda path: path.name)
def test_every_golden_core_is_read_as_its_schema_says(path: Path):
    text = path.read_text(encoding="utf-8")
    (PageCore if _is_page(path) else PanelCore).from_json(text)


@cache
def _validator(page: bool) -> Validator:
    return Draft202012Validator(page_core_schema() if page else core_schema())


def _agree(document: dict[str, Any], *, page: bool = False) -> tuple[bool, bool]:
    """What the schema says of a document, and what the reader does with it."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            (PageCore if page else PanelCore).from_json(json.dumps(document))
        except CoreSyntaxError:
            read = False
        else:
            read = True
    return _validator(page).is_valid(document), read


def _leaves(node: object, path: tuple[str | int, ...] = ()) -> list[tuple[str | int, ...]]:
    """Every number and boolean in a document, by its path."""
    if isinstance(node, bool | int | float):
        return [path]
    if isinstance(node, list):
        return [leaf for index, item in enumerate(node) for leaf in _leaves(item, (*path, index))]
    if isinstance(node, dict):
        return [leaf for key, item in node.items() for leaf in _leaves(item, (*path, key))]
    return []


def _retyped() -> list[tuple[str, tuple[str | int, ...], object]]:
    """Each kind of number and boolean once, written as JSON's other types are."""
    seen: set[tuple[str | int, ...]] = set()
    cases: list[tuple[str, tuple[str | int, ...], object]] = []
    for name in (
        "37-left-to-right.street",
        "35-figures.platform",
        "30-sound-effects",
        "24-page.page-1",
    ):
        document = _a_panel(name)
        for path in _leaves(document):
            shape = tuple("*" if isinstance(part, int) else part for part in path)
            if shape in seen:
                continue
            seen.add(shape)
            node: Any = document
            for part in path:
                node = node[part]
            others = ("yes", "true", 1, 0) if isinstance(node, bool) else (f"{node}", True, "1e2")
            cases += [(name, path, other) for other in others]
    return cases


@pytest.mark.parametrize(
    ("name", "path", "value"),
    _retyped(),
    ids=lambda part: ".".join(map(str, part)) if isinstance(part, tuple) else repr(part)[:20],
)
def test_a_number_or_a_boolean_is_one_as_the_schema_says(
    name: str, path: tuple[str | int, ...], value: object
):
    """The reader takes JSON's types as they are written: `"100"` is a string, never a number."""
    document = _edit(_a_panel(name), path, value)
    schema, read = _agree(document, page=name.endswith("page-1"))
    assert schema == read
    assert not read, f"{'.'.join(map(str, path))} took {value!r}"


#: Paths a Core keeps -- a picture's, a puppet file's -- hostile and not. A path must be read the
#: same way on every system: not empty, not absolute, no drive, no backslash, no control.
PATHS = [
    "art/x.png",
    "x.png",
    "a b/x.png",
    "",
    " ",
    "/abs/x.png",
    "//host/x.png",
    "C:/x.png",
    "C:x.png",
    "c:",
    "1:x.png",
    "a\\b.png",
    "x.png\t",
    "x.png\n",
    "\tx.png",
    "x\x7f.png",
    "ab:x.png",
    "./x.png",
]
PUPPETS = [
    "alice",
    "/alice",
    "a\\b",
    "puppets/pip.puppet.yaml",
    "pip.PUPPET.YAML",
    "pip.puppet.json",
    "/abs/pip.puppet.yaml",
    "C:/pip.puppet.yaml",
    "a\\pip.puppet.yaml",
    "pip.puppet.yaml\t",
    "pip.puppet.yaml\n",
    "",
    " ",
]


@pytest.mark.parametrize("value", PATHS, ids=plain)
def test_a_picture_path_is_one_the_schema_and_the_reader_agree_on(value: str):
    document = _edit(_a_panel("35-figures.platform"), ("backdrop", "image", "href"), value)
    assert _agree(document)[0] == _agree(document)[1]


@pytest.mark.parametrize("value", PUPPETS, ids=plain)
@pytest.mark.parametrize("where", [("actors", 0, "reference"), ("camera", "reference")])
def test_a_puppet_reference_is_one_the_schema_and_the_reader_agree_on(
    value: str, where: tuple[str | int, ...]
):
    document = _edit(_a_panel("37-left-to-right.street"), where, value)
    schema, read = _agree(document)
    assert schema == read, f"schema {schema}, reader {read}"
