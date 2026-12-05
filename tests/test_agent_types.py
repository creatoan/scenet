"""The agents' Python scripts are held to the strict type check, like the package.

basedpyright skips every folder whose name starts with a dot, whatever the project's `include`
says, so `.claude/` is never in its run. `ty` is told to include it in `pyproject.toml`; this
test gives basedpyright the same scripts, copied into a plain folder.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = [
    ROOT / ".claude" / "hooks" / "guard_public_actions.py",
    ROOT / ".claude" / "skills" / "scenet-done-check" / "done_check.py",
]
CONFIG = """[tool.basedpyright]
typeCheckingMode = "strict"
pythonVersion = "3.12"
reportMissingTypeStubs = false
"""


def test_the_scripts_pass_the_strict_type_check():
    tool = shutil.which("basedpyright", path=str(Path(sys.executable).parent))
    if tool is None:
        if sys.platform == "win32":  # `basedpyright.exe`, next to the interpreter, must be found
            pytest.fail("basedpyright is not installed next to this interpreter")
        pytest.skip("basedpyright is not installed in this environment")
    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder)
        (plain / "pyproject.toml").write_text(CONFIG, encoding="utf-8")
        for script in SCRIPTS:
            shutil.copy2(script, plain / script.name)
        done = subprocess.run(  # noqa: S603 -- the type checker next to this interpreter
            [tool], cwd=plain, capture_output=True, text=True, check=False
        )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "0 errors" in done.stdout
