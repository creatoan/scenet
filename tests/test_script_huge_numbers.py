"""A number too long for Python to read, wherever a comic script holds one, is an ordinary label.

Python reads no integer of more than 4,300 digits, so `PANEL` and five thousand nines ended in
an internal error. A label is text, and a count past any page's is simply too many.
"""

import pytest

from scenet.diagnostics import Diagnostic, diagnose_script
from scenet.frontends.script_front import (
    _number_label,  # pyright: ignore[reportPrivateUsage]
    parse_script_document,
)

FRONT = "---\ncast: {ANNA: {reference: alice}}\n---\n"
#: The line the body's first line is on.
FIRST = FRONT.count("\n") + 1
LINE = "ANNA: Hi\n"
NINES = "9" * 5_000
ZEROS = "0" * 5_000


def found(body: str) -> list[tuple[str, int]]:
    return [(item.rule, line_of(item)) for item in diagnose_script(FRONT + body)]


def line_of(item: Diagnostic) -> int:
    assert item.region is not None
    return item.region.start.line


class TestALabel:
    @pytest.mark.parametrize("heading", ["PANEL {}", "PANEL {}. Anna waits.", "CASE {}"])
    def test_a_huge_panel_number_is_a_name_too_long(self, heading: str):
        """Refused as any other label of five thousand characters is, at its heading."""
        assert found(heading.format(NINES) + "\n" + LINE) == [("invalid-identifier", FIRST)]
        assert found(f"PANEL {'x' * 5_000}\n{LINE}") == [("invalid-identifier", FIRST)]

    def test_a_huge_page_number_names_its_panels(self):
        """A page's label is in a panel's name only where the numbers start again."""
        assert found(f"PAGE {NINES}\nPANEL 1\n{LINE}") == []
        again = f"PAGE {NINES}\nPANEL 1\n{LINE}\nPAGE 2\nPANEL 1\n{LINE}"
        assert found(again) == [("invalid-identifier", FIRST + 1)]

    def test_two_huge_numbers_are_two_labels(self):
        assert _number_label(NINES) == NINES
        assert _number_label(NINES[:-1] + "8") != _number_label(NINES)

    def test_leading_zeros_are_no_part_of_a_number_however_many(self):
        assert [_number_label(ZEROS + "7"), _number_label(ZEROS)] == ["7", "0"]
        assert set(parse_script_document(f"{FRONT}PANEL {ZEROS}7\n{LINE}").panels) == {"7"}

    def test_a_panel_over_a_huge_number_is_over_no_panel(self):
        body = f"PANEL 1\n{LINE}\nPANEL 2\n@over: {NINES}\n{LINE}"
        assert found(body) == [("composition", FIRST + 4)]


class TestACount:
    def test_a_heading_that_promises_a_huge_count_is_held_to_it(self):
        assert found(f"PAGE 1 ({NINES} panels)\nPANEL 1\n{LINE}") == [("panel-count", FIRST)]

    def test_a_count_with_many_leading_zeros_is_the_number_it_is(self):
        assert found(f"PAGE 1 ({ZEROS}1 panels)\nPANEL 1\n{LINE}") == []


class TestTiers:
    @pytest.mark.parametrize("counts", [NINES, f"1 {NINES}", f"{'9' * 4_300} {'9' * 4_300}"])
    def test_a_huge_tier_is_a_page_layout_fault_at_its_line(self, counts: str):
        assert found(f"PAGE 1\n@tiers: {counts}\nPANEL 1\n{LINE}") == [("page-layout", FIRST + 1)]

    @pytest.mark.parametrize("zero", ["0", "\u0660"])
    def test_leading_zeros_are_no_part_of_a_tier(self, zero: str):
        """`\\d` takes the decimal digits of every script, and so does what reads them."""
        one = chr(ord(zero) + 1)
        assert found(f"PAGE 1\n@tiers: {zero * 5_000}{one}\nPANEL 1\n{LINE}") == []

    def test_a_huge_zero_is_an_empty_tier(self):
        assert found(f"PAGE 1\n@tiers: {ZEROS}\nPANEL 1\n{LINE}") == [("page-layout", FIRST + 1)]

    @pytest.mark.parametrize("count", [201, 999_999_999])
    def test_a_tier_of_an_ordinary_length_is_repeated_as_before(self, count: int):
        (item,) = diagnose_script(f"{FRONT}PAGE 1\n@tiers: {count}\nPANEL 1\n{LINE}")
        assert item.message.endswith(f"'@tiers' places {count} panels, but PAGE 1 has 1")
