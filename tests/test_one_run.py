"""#369: one mistake gives one finding, and one run reports every fault.

`check` promises to report every fault at once. Validation stops after the first stage that
fails, so a document with faults in different stages reports only the first stage's. These
tests hold the promise with fixtures. Those that fail today are strict xfails, for the
fixing PR to unmark.
"""

import pytest

from scenet.diagnostics import diagnose_source

FIVE_FAULTS = """\
panel: {size: [420, 560]}
setting: {place: moon}
cast:
  alice: {reference: alise}
  bob: {reference: bob, pose: pointng, pos: left_third}
script:
  - say: {text: Hello}
"""

#: Twelve typical mistakes, each of a different stage or a different place: the baseline
#: that took nine rounds over MCP (#349). A round is one `check` run.
TWELVE_MISTAKES = """\
panel: {size: [420, 560]}
camra: {shot: close_up}
camera: {shot: closeup}
setting: {place: moon}
cast:
  alice: {reference: alise}
  bob: {reference: bob, pose: pointng}
  carol: {reference: alice, expression: happpy}
  dave: {reference: bob, at: left}
staging:
  - alice is left of bob
script:
  - say: {text: Hello}
  - say: {by: Maya, text: Hi}
  - say: {by: narrator, text: Hi}
  - say: {by: bob, text: Hi, kind: narration}
"""

SPEAKER_FOR_BY = """\
panel: {size: [420, 560]}
cast:
  alice: {reference: alice}
script:
  - say: {speaker: alice, text: Hello}
"""


def _errors(text: str) -> list[str]:
    return [f"{f.rule}: {f.message}" for f in diagnose_source(text) if f.level == "error"]


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="#369: only the first failing stage is reported"
)
def test_five_faults_from_five_stages_give_five_findings_in_one_run() -> None:
    found = _errors(FIVE_FAULTS)
    assert len(found) == 5, found


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="#369: speaker for by gives two findings"
)
def test_speaker_written_for_by_is_one_finding_naming_both_keys() -> None:
    found = _errors(SPEAKER_FOR_BY)
    assert len(found) == 1, found
    assert "speaker" in found[0]
    assert "by" in found[0]


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="#369: only the first failing stage is reported"
)
def test_twelve_mistakes_give_twelve_findings_in_one_run() -> None:
    found = _errors(TWELVE_MISTAKES)
    assert len(found) == 12, found
