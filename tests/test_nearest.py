"""The nearest word to a misspelt one, for a message that says what to write instead (#368)."""

import random

import pytest

from scenet import nearest as nearest_module
from scenet.nearest import nearest


@pytest.mark.parametrize(
    ("wanted", "offered", "expected"),
    [
        ("cmaera", ["camera", "cast"], "camera"),  # a swap of two letters is one edit
        ("Maya", ["maya", "mara"], "maya"),  # a difference of case only
        ("x", ["y", "xx"], None),  # one letter: only case can differ
        ("X", ["x"], "x"),
        ("pos", ["pose", "post_"], "pose"),  # three letters allow one edit
        ("pos", ["posture"], None),
        ("pose", ["pace", "poise"], "poise"),
        ("expresion", ["expression"], "expression"),
        ("expresion", ["exp"], None),
        ("colour", ["color", "colours"], "color"),
        ("abcde", ["axyde"], "axyde"),  # five letters allow two edits
        ("abcde", ["axyze"], None),  # three edits is too far
        ("", ["a"], None),
        ("camera", [], None),
    ],
    ids=repr,
)
def test_the_nearest_word_by_length_band(wanted: str, offered: list[str], expected: str | None):
    assert nearest(wanted, offered) == expected


def test_it_never_returns_what_was_written():
    assert nearest("camera", ["camera", "cameras"]) == "cameras"
    assert nearest("camera", ["camera"]) is None


def test_a_tie_is_broken_by_the_words_not_by_their_order():
    offered = ["bake", "cake", "fake", "lake", "make", "Bake"]
    first = nearest("zake", offered)
    assert first == "Bake"  # then the spelling that sorts first
    generator = random.Random(1)  # noqa: S311 -- shuffling a test, not a secret
    for _ in range(20):
        shuffled = offered[:]
        generator.shuffle(shuffled)
        assert nearest("zake", shuffled) == first


def test_a_nearer_word_beats_a_word_that_sorts_first():
    assert nearest("camra", ["camer", "camera"]) == "camera"


def test_a_huge_key_is_not_measured(monkeypatch: pytest.MonkeyPatch):
    measured: list[tuple[int, int]] = []
    real = nearest_module._distance  # pyright: ignore[reportPrivateUsage]

    def counting(left: str, right: str, limit: int) -> int | None:
        measured.append((len(left), len(right)))
        return real(left, right, limit)

    monkeypatch.setattr(nearest_module, "_distance", counting)
    assert nearest("k" * 1_000_000, ["camera", "cast"]) is None
    assert nearest("camera", ["k" * 1_000_000]) is None
    assert measured == []  # words too far apart in length are never compared
    assert nearest("camera", ["camra"]) == "camra"
    assert measured == [(6, 5)]  # and the counter does count a comparison
