"""No two findings of one document share a fingerprint, whatever the panels inherit (#366).

A fault in a scene's top-level `cast` or `staging`, or in a script's front matter, is found
by every panel that inherits it, and a page label or a loose cue can repeat: each place a
path is built is a place two findings of one rule could be given one path. A code-scanning
alert is its fingerprint, so two that shared one would be one alert.
"""

from collections import Counter

from hypothesis import given, settings

from scenet.diagnostics import diagnose
from scenet.findings import Diagnostic
from tests.strategies import shared_scenes, shared_scripts


def _shared(found: list[Diagnostic]) -> list[tuple[str, tuple[str | int, ...], str]]:
    prints = Counter(item.fingerprint() for item in found)
    return [
        (item.rule, item.path, item.message[:90])
        for item in found
        if prints[item.fingerprint()] > 1
    ]


@settings(max_examples=150)
@given(shared_scenes())
def test_no_two_findings_of_a_scene_share_a_fingerprint(text: str):
    for deep in (False, True):
        assert _shared(diagnose(text, syntax="yaml", deep=deep)) == [], text


@settings(max_examples=150)
@given(shared_scripts())
def test_no_two_findings_of_a_script_share_a_fingerprint(text: str):
    for deep in (False, True):
        assert _shared(diagnose(text, syntax="script", deep=deep)) == [], text
