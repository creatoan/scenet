"""A long balloon is laid out without the work blowing up with its length (#371).

A 400-word balloon once kept `scenet check --deep` busy for minutes: wrapping rebuilt and
measured each line again for every word tried on it, and the search tried every run of
words as a measure. These tests go through the command line, as a writer or a model's
repair loop does, and count the work instead of timing it: how many characters are
stepped through the font, how many of those steps are added to a line's width, and how
many places are scored for a balloon. A count is the same on every machine.

A balloon that covers somebody is now looked another place for, and a panel too full is laid
out again, set closer each time (#458, #387). So the cases are here twice: as they were written,
with their bounds, on a panel laid out once from the usual places (`once`); and as shipped, each
under the old bound where it holds, and else one a tenth above what it was measured to do.
"""

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from scenet.cli import main
from scenet.limits import LIMITS
from scenet.solve import balloons
from scenet.solve.text import FontMetrics, _Runs

GALLERY = Path(__file__).resolve().parents[1] / "examples" / "gallery"

#: Short words, so that 400 of them stay inside the length limit on a text.
_WORDS = ["I", "am", "so", "we", "do", "it", "no", "go"]

#: Steps a character may cost from source to picture: measured once to wrap it, once more
#: at the end of a line, and set once more each to place and draw it. Generous, but a
#: wrapping that measured each line again per word would step a 400-word balloon's
#: characters hundreds of times each.
_STEPS_PER_CHARACTER = 6


def _additions(*texts: str) -> int:
    """The most steps choosing each text's block may add to line widths: half its words
    times its characters.

    Wrapping at one measure adds each character at most twice, but the search tries a
    measure for each width at which the wrapping changes, and each wrapping sums the lines
    it starts anew -- an exact compensated sum cannot be taken apart into prefix sums. So
    the search is quadratic in a text, about a quarter of words times characters measured;
    it was cubic before #547, and this bound is the line between the two.
    """
    return sum(len(text.split()) * len(text) // 2 for text in texts)


#: The places a balloon is tried in: a ring round its speaker's head, and the four corners.
_PLACES_PER_BALLOON = balloons.RING_DIRECTIONS * len(balloons.RING_RADII) + 4


def _text(count: int, offset: int = 0) -> str:
    return " ".join(_WORDS[(index + offset) % len(_WORDS)] for index in range(count))


def _counted[**P, R](function: Callable[P, R], tally: Counter[str], key: str) -> Callable[P, R]:
    """`function`, adding one to `tally[key]` each time it is called."""

    def counting(*args: P.args, **kwargs: P.kwargs) -> R:
        tally[key] += 1
        return function(*args, **kwargs)

    return counting


class _Tally(list[float]):
    """A text's steps, counting each one read: every addition to a line's width reads one."""

    def __init__(self, items: list[float], tally: Counter[str]) -> None:
        super().__init__(items)
        self._tally = tally

    def __getitem__(self, index):
        self._tally["add"] += 1
        return super().__getitem__(index)


class _Work:
    """The work one command does, counted."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._tally: Counter[str] = Counter()
        tally, made = self._tally, _Runs.__init__

        def tallied(runs: _Runs, *args: Any, **kwargs: Any) -> None:
            made(runs, *args, **kwargs)
            runs._ahead = _Tally(runs._ahead, tally)

        monkeypatch.setattr(FontMetrics, "step", _counted(FontMetrics.step, tally, "step"))
        monkeypatch.setattr(_Runs, "__init__", tallied)
        monkeypatch.setattr(balloons, "_score", _counted(balloons._score, tally, "score"))

    @property
    def stepped(self) -> int:
        """Characters stepped through a font."""
        return self._tally["step"]

    @property
    def added(self) -> int:
        """Steps added to a line's width, while text is wrapped and its block chosen."""
        return self._tally["add"]

    @property
    def scored(self) -> int:
        """Places a balloon was scored in."""
        return self._tally["score"]


@pytest.fixture
def work(monkeypatch: pytest.MonkeyPatch) -> _Work:
    return _Work(monkeypatch)


@pytest.fixture
def once(monkeypatch: pytest.MonkeyPatch) -> None:
    """A panel is laid out once, as it is normally set, and only the usual places are tried."""

    def usual_place(
        _scene: object, _speaker: str, usual: balloons._Place, *_: object, **__: object
    ) -> balloons._Place:
        return usual

    monkeypatch.setattr(balloons, "_FITS", balloons._FITS[:1])
    monkeypatch.setattr(balloons, "_better_place", usual_place)


def _panel(tmp_path: Path, text: str, size: tuple[int, int] = (1000, 800)) -> Path:
    source = (GALLERY / "01-two-characters.panel.yaml").read_text(encoding="utf-8")
    source = source.replace('"You forgot your umbrella!"', f'"{text}"')
    source = source.replace("size: [1000, 800]", f"size: [{size[0]}, {size[1]}]")
    path = tmp_path / "long.panel.yaml"
    path.write_text(source, encoding="utf-8")
    return path


class TestA400WordBalloon:
    TEXT = _text(400)

    def test_it_fits_the_length_limit_on_a_text(self):
        assert len(self.TEXT.split()) == 400
        assert len(self.TEXT) <= LIMITS.characters_per_text

    @pytest.mark.usefixtures("once")
    def test_where_it_fits_it_is_built_in_work_proportional_to_its_length(
        self, tmp_path: Path, work: _Work
    ):
        panel = _panel(tmp_path, self.TEXT, size=(4000, 2000))
        assert main(["build", str(panel), "-o", str(tmp_path / "long.svg")]) == 0
        lettered = len(self.TEXT) + len("I know.")
        assert 0 < work.stepped <= _STEPS_PER_CHARACTER * lettered
        assert 0 < work.added <= _additions(self.TEXT, "I know.")
        assert 0 < work.scored <= _PLACES_PER_BALLOON * 2

    @pytest.mark.usefixtures("once")
    def test_where_it_does_not_fit_the_deep_check_locates_it(
        self, tmp_path: Path, work: _Work, capsys: pytest.CaptureFixture[str]
    ):
        panel = _panel(tmp_path, self.TEXT)
        assert main(["check", "--deep", str(panel)]) == 1
        out = capsys.readouterr()
        assert f"{panel}:20:" in out.out + out.err
        assert "balloon-placement" in out.out + out.err
        assert work.stepped <= _STEPS_PER_CHARACTER * (len(self.TEXT) + len("I know."))
        assert work.added <= _additions(self.TEXT, "I know.")
        assert work.scored <= _PLACES_PER_BALLOON * 2

    def test_as_shipped_where_it_fits(self, tmp_path: Path, work: _Work):
        """It covers somebody, so the places between are looked at; its text is set once."""
        panel = _panel(tmp_path, self.TEXT, size=(4000, 2000))
        assert main(["build", str(panel), "-o", str(tmp_path / "long.svg")]) == 0
        lettered = len(self.TEXT) + len("I know.")
        assert 0 < work.stepped <= _STEPS_PER_CHARACTER * lettered
        assert 0 < work.added <= _additions(self.TEXT, "I know.")
        assert 0 < work.scored <= 165

    def test_as_shipped_where_it_fits_set_closer(self, tmp_path: Path, work: _Work):
        """The panel refused above, which the ninth way of setting it has room for."""
        panel = _panel(tmp_path, self.TEXT)
        assert main(["build", str(panel), "-o", str(tmp_path / "long.svg")]) == 0
        assert 0 < work.stepped <= 18_000
        assert 0 < work.added <= 1_670_000
        assert 0 < work.scored <= 6_100

    def test_as_shipped_where_no_way_of_setting_it_fits(
        self, tmp_path: Path, work: _Work, capsys: pytest.CaptureFixture[str]
    ):
        """The most work there is: every way is tried before the panel is refused."""
        panel = _panel(tmp_path, self.TEXT, size=(500, 400))
        assert main(["check", "--deep", str(panel)]) == 1
        out = capsys.readouterr()
        assert f"{panel}:20:" in out.out + out.err
        assert "balloon-placement" in out.out + out.err
        assert 0 < work.stepped <= 20_500
        assert 0 < work.added <= 2_820_000
        assert 0 < work.scored <= 8_200


def test_a_4000_word_balloon_is_refused_before_it_is_lettered(
    tmp_path: Path, work: _Work, capsys: pytest.CaptureFixture[str]
):
    """Past the length limit on a text, the cheap check refuses it at its line, and the
    deep check never lays a glyph of it out."""
    panel = _panel(tmp_path, _text(4000))
    assert main(["check", "--deep", str(panel)]) == 1
    out = capsys.readouterr()
    assert f"{panel}:20:" in out.out + out.err
    assert "limit" in out.out + out.err
    assert work.stepped == 0
    assert work.added == 0
    assert work.scored == 0


def _nine_panels(tmp_path: Path) -> tuple[Path, list[tuple[str, str]]]:
    """A script of nine small panels, and the two lines of each."""
    front = (GALLERY / "13-comic-script.script").read_text(encoding="utf-8")
    front = front.split("PAGE ONE")[0]
    panels = [(_text(10, number), _text(4, number + 3)) for number in range(1, 10)]
    body = "".join(
        f"PANEL {number}\nAlice and Bob argue.\n\nALICE\n{alice}\n\nBOB\n{bob}\n\n"
        for number, (alice, bob) in enumerate(panels, start=1)
    )
    script = tmp_path / "nine.script"
    script.write_text(f"{front}PAGE ONE\n\n{body}", encoding="utf-8")
    return script, panels


@pytest.mark.usefixtures("once")
def test_a_nine_panel_script_is_built_in_work_proportional_to_its_lettering(
    tmp_path: Path, work: _Work
):
    """The scriptwriters' trial (#350): nine small panels took half a minute to check."""
    script, panels = _nine_panels(tmp_path)
    assert main(["build", str(script), "-o", str(tmp_path / "nine")]) == 0
    lettered = sum(len(alice) + len(bob) for alice, bob in panels)
    assert 0 < work.stepped <= _STEPS_PER_CHARACTER * lettered
    assert 0 < work.added <= _additions(*(text for pair in panels for text in pair))
    assert 0 < work.scored <= _PLACES_PER_BALLOON * 2 * len(panels)


def test_as_shipped_a_nine_panel_script(tmp_path: Path, work: _Work):
    """Balloons that cover somebody are looked another place for; their text is set once."""
    script, panels = _nine_panels(tmp_path)
    assert main(["build", str(script), "-o", str(tmp_path / "nine")]) == 0
    lettered = sum(len(alice) + len(bob) for alice, bob in panels)
    assert 0 < work.stepped <= _STEPS_PER_CHARACTER * lettered
    assert 0 < work.added <= _additions(*(text for pair in panels for text in pair))
    assert 0 < work.scored <= 3_050
