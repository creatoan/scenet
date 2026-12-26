"""Draw the panels of `tests/invariants_sample.yaml`, by hand: no test runs this.

    uv run python -m tests.draw_invariants_sample

The file is committed so that the sample is the same whatever Hypothesis or
`tests/strategies.py` become. Run this only to draw a new one on purpose; the lines of
`tests/invariants_known.yaml` that name a sampled panel then have to be written again.
"""

import importlib
from pathlib import Path

import yaml
from hypothesis import HealthCheck, Phase, given, seed, settings

import scenet
from scenet.errors import BalloonPlacementError, LayoutError, SfxPlacementError
from tests.strategies import LIBRARY, Drawn, panels

SEED = 385
SAMPLE = 40
TARGET = Path(__file__).with_name("invariants_sample.yaml")

HEADER = """\
# Forty generated panels that tests/test_invariants_generated.py holds to the rules of the
# page (#385): the text of each, its margin, and the files it names. Drawn once by
#
#     uv run python -m tests.draw_invariants_sample
#
# and committed, so that they do not change under a new Hypothesis or a new strategy.
"""


class _Readable(yaml.SafeDumper):
    """Text of several lines as a block, so that a panel reads as it was written."""


def _text(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|" if "\n" in data else "")


_Readable.add_representer(str, _text)


def _draw() -> list[Drawn]:
    drawn_panels: list[Drawn] = []

    @seed(SEED)
    @settings(
        max_examples=SAMPLE,
        derandomize=False,
        database=None,
        deadline=None,
        phases=[Phase.generate],
        suppress_health_check=[HealthCheck.too_slow],
    )
    @given(panels())
    def draw(drawn: Drawn):
        drawn_panels.append(drawn)

    # Hypothesis also draws from the constants of whatever local modules are imported,
    # so they are emptied here. Seen: run by itself, on one PC, this wrote the committed
    # file again; in CI's full suite the same seed, emptied so, drew other panels.
    providers = importlib.import_module("hypothesis.internal.conjecture.providers")
    constants = importlib.import_module("hypothesis.internal.constants_ast")
    vars(providers)["_get_local_constants"] = constants.Constants
    draw()
    return drawn_panels


def _fits(drawn: Drawn) -> bool:
    """Whether the language has room to letter the panel."""
    try:
        scenet.compile_panel(drawn.text, library=LIBRARY, base=drawn.base)
    except (BalloonPlacementError, LayoutError, SfxPlacementError):
        return False
    return True


def main() -> None:
    sample: dict[str, dict[str, object]] = {}
    for number, drawn in enumerate(filter(_fits, _draw())):
        entry: dict[str, object] = {"margin": drawn.margin, "document": drawn.text}
        if drawn.files:
            entry["base"] = drawn.files
        sample[f"sample-{number:02}"] = entry
    body = yaml.dump(sample, Dumper=_Readable, allow_unicode=True, sort_keys=False)
    TARGET.write_text(f"{HEADER}\n{body}", encoding="utf-8", newline="\n")
    print(f"{len(sample)} panels written to {TARGET.name}")


if __name__ == "__main__":
    main()
