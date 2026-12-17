"""The weekly fuzz script is run by libFuzzer itself when it minimises a crash (#615)."""

import os
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "fuzz" / "atheris_fuzz.py"


@pytest.mark.skipif(os.name == "nt", reason="Windows has no executable bit")
def test_the_atheris_script_is_executable_with_a_shebang():
    """Minimising re-runs the script by its path, which `sh` refuses unless it can execute it."""
    assert os.access(SCRIPT, os.X_OK)
    assert SCRIPT.read_text(encoding="utf-8").startswith("#!/usr/bin/env python3\n")
