"""`font: <a value>` is `font: {regular: <that value>}`, whatever the value reads as.

A file may be called `1000` or `1.50`, and a value that reads as a number is the text it was
written as wherever text goes (`docs/reference/language/yaml_profile.md`).
"""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from scenet import check, parse_panel
from scenet.schema import panel_schema, strict_schema

#: Values that load as a number or a flag, then values that are text in Scenet YAML.
NUMBERS_AND_FLAGS = ["1000", "-0", "1.50", "1e3", "true", "false"]
TEXTS = ["1_000", "0x10", "017", "2026-12-30", "yes", "'1000'", "words.ttf"]


def _yaml(font: str) -> str:
    return f"cast: {{alice: {{reference: alice}}}}\nlettering: {{font: {font}}}\n"


def _json(font: str) -> str:
    return f'{{"cast": {{"alice": {{"reference": "alice"}}}}, "lettering": {{"font": {font}}}}}'


def _regular(text: str) -> str:
    lettering = parse_panel(text).lettering
    assert lettering.font is not None
    return lettering.font.regular


@pytest.mark.parametrize("written", [*NUMBERS_AND_FLAGS, *TEXTS])
def test_both_forms_name_the_file_as_it_is_written(written: str):
    named = written.strip("'")
    assert _regular(_yaml(written)) == named
    assert _regular(_yaml(f"{{regular: {written}}}")) == named


@pytest.mark.parametrize("written", [*NUMBERS_AND_FLAGS, '"1000"', '"words.ttf"'])
def test_and_so_they_do_in_json(written: str):
    named = written.strip('"')
    assert _regular(_json(written)) == named
    assert _regular(_json(f'{{"regular": {written}}}')) == named


@pytest.mark.parametrize("written", [*NUMBERS_AND_FLAGS, "'1000'"])
def test_the_file_that_is_not_there_is_said_at_the_key(written: str, tmp_path: Path):
    path = tmp_path / "one.panel.yaml"
    path.write_text(_yaml(written), encoding="utf-8")
    (found,) = check(path)
    assert (found.rule, found.path) == ("font-file", ("lettering", "font"))
    assert found.region is not None
    assert (found.region.start.line, found.region.start.column) == (2, 19)
    named = written.strip("'")
    assert found.message == f"font file '{named}' was not found beside the document"


def test_a_file_of_such_a_name_letters_the_panel(tmp_path: Path):
    shipped = Path(__file__).resolve().parent.parent / "examples/gallery/fonts"
    face = min(shipped.glob("*.ttf"))
    (tmp_path / "1.50").write_bytes(face.read_bytes())
    path = tmp_path / "one.panel.yaml"
    path.write_text(_yaml("1.50"), encoding="utf-8")
    assert check(path) == []


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("null", []),
        ("[1000]", ["'font' takes a mapping, as in 'font: {font: {regular: MyFont.ttf}}'"]),
        ("{}", ["'font' needs 'regular': write 'regular: MyFont.ttf'"]),
        ("{regular: null}", ["'font' needs 'regular': write 'regular: MyFont.ttf'"]),
    ],
)
def test_what_is_no_name_keeps_its_verdict(written: str, said: list[str]):
    assert [item.message for item in check(_yaml(written), syntax="yaml")] == said


@pytest.mark.parametrize("written", [*NUMBERS_AND_FLAGS, '"words.ttf"'])
def test_the_schema_takes_what_the_language_takes(written: str):
    schema = Draft202012Validator(panel_schema())
    assert not list(schema.iter_errors(json.loads(_json(written))))
    assert list(schema.iter_errors(json.loads(_json(f"[{written}]"))))


def test_the_strict_schema_still_has_the_mapping_only():
    """One form of each thing is what a decoder is given: `strict_schema`."""
    font = strict_schema()["$defs"]["FontSpec"]
    assert [branch["type"] for branch in font["anyOf"]] == ["object"]
