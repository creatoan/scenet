"""A long balloon is laid out in time proportional to its length (#371).

A 400-word balloon once kept `scenet check --deep` busy for minutes: wrapping rebuilt and
measured each line again for every word tried on it, and the search tried every run of
words as a measure. These tests go through the command line, as a writer or a model's
repair loop does, and count the work instead of timing it: how many characters are
stepped through the font, and how many places are scored for a balloon. A count is the
same on every machine, and a quadratic one grows past these bounds by orders of magnitude.
"""

from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

from scenet.cli import main
from scenet.limits import LIMITS
from scenet.solve import balloons
from scenet.solve.text import FontMetrics

GALLERY = Path(__file__).resolve().parents[1] / "examples" / "gallery"

#: Short words, so that 400 of them stay inside the length limit on a text.
_WORDS = ["I", "am", "so", "we", "do", "it", "no", "go"]

#: Steps a character may cost from source to picture: measured once to wrap it, once more
#: at the end of a line, and set once more each to place and draw it. Generous, but a
#: wrapping that measured each line again per word would step a 400-word balloon's
#: characters hundreds of times each.
_STEPS_PER_CHARACTER = 6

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


class _Work:
    """The work one command does, counted."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._tally: Counter[str] = Counter()
        monkeypatch.setattr(FontMetrics, "step", _counted(FontMetrics.step, self._tally, "step"))
        monkeypatch.setattr(balloons, "_score", _counted(balloons._score, self._tally, "score"))

    @property
    def stepped(self) -> int:
        """Characters stepped through a font."""
        return self._tally["step"]

    @property
    def scored(self) -> int:
        """Places a balloon was scored in."""
        return self._tally["score"]


@pytest.fixture
def work(monkeypatch: pytest.MonkeyPatch) -> _Work:
    return _Work(monkeypatch)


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

    def test_where_it_fits_it_is_built_in_work_proportional_to_its_length(
        self, tmp_path: Path, work: _Work
    ):
        panel = _panel(tmp_path, self.TEXT, size=(4000, 2000))
        assert main(["build", str(panel), "-o", str(tmp_path / "long.svg")]) == 0
        lettered = len(self.TEXT) + len("I know.")
        assert 0 < work.stepped <= _STEPS_PER_CHARACTER * lettered
        assert 0 < work.scored <= _PLACES_PER_BALLOON * 2

    def test_where_it_does_not_fit_the_deep_check_locates_it(
        self, tmp_path: Path, work: _Work, capsys: pytest.CaptureFixture[str]
    ):
        panel = _panel(tmp_path, self.TEXT)
        assert main(["check", "--deep", str(panel)]) == 1
        out = capsys.readouterr()
        assert f"{panel}:20:" in out.out + out.err
        assert "balloon-placement" in out.out + out.err
        assert work.stepped <= _STEPS_PER_CHARACTER * (len(self.TEXT) + len("I know."))
        assert work.scored <= _PLACES_PER_BALLOON * 2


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
    assert work.scored == 0


def test_a_nine_panel_script_is_built_in_work_proportional_to_its_lettering(
    tmp_path: Path, work: _Work
):
    """The scriptwriters' trial (#350): nine small panels took half a minute to check."""
    front = (GALLERY / "13-comic-script.script").read_text(encoding="utf-8")
    front = front.split("PAGE ONE")[0]
    panels = [(_text(10, number), _text(4, number + 3)) for number in range(1, 10)]
    body = "".join(
        f"PANEL {number}\nAlice and Bob argue.\n\nALICE\n{alice}\n\nBOB\n{bob}\n\n"
        for number, (alice, bob) in enumerate(panels, start=1)
    )
    script = tmp_path / "nine.script"
    script.write_text(f"{front}PAGE ONE\n\n{body}", encoding="utf-8")
    assert main(["build", str(script), "-o", str(tmp_path / "nine")]) == 0
    lettered = sum(len(alice) + len(bob) for alice, bob in panels)
    assert 0 < work.stepped <= _STEPS_PER_CHARACTER * lettered
    assert 0 < work.scored <= _PLACES_PER_BALLOON * 2 * len(panels)
