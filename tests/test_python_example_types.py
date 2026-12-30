"""The documented examples that build the language in Python type-check (#348).

The package ships `py.typed`, so an editor underlines what a reader pastes from a page. The
models take enum members and tuples; strings and lists are coerced when they are read, which a
running example accepts and a type checker does not.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from tests.doc_examples import fences
from tests.under_mutmut import reads_the_source

ROOT = Path(__file__).resolve().parents[1]

#: The pages whose examples build a `PanelIR` by hand.
PAGES = ("docs/howto/use_as_a_library.md", "docs/tutorial/python/compile_and_render.md")

CONFIG = """[tool.basedpyright]
typeCheckingMode = "standard"
pythonVersion = "3.12"
"""


def _built_by_hand(page: str) -> list[str]:
    blocks = [fence.text for fence in fences(ROOT / page) if fence.language == "python"]
    return [block for block in blocks if "PanelIR(" in block]


@reads_the_source
def test_an_example_that_builds_a_panel_type_checks():
    tool = shutil.which("basedpyright", path=str(Path(sys.executable).parent))
    if tool is None:
        if sys.platform == "win32":  # `basedpyright.exe`, next to the interpreter, must be found
            pytest.fail("basedpyright is not installed next to this interpreter")
        pytest.skip("basedpyright is not installed in this environment")
    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder)
        (plain / "pyproject.toml").write_text(CONFIG, encoding="utf-8")
        for number, page in enumerate(PAGES):
            examples = _built_by_hand(page)
            assert examples, f"{page} builds no panel by hand"
            for index, block in enumerate(examples):
                (plain / f"example_{number}_{index}.py").write_text(block, encoding="utf-8")
        done = subprocess.run(  # noqa: S603 -- the type checker next to this interpreter
            [tool, "--pythonpath", sys.executable, "--level", "error"],
            cwd=plain,
            capture_output=True,
            text=True,
            check=False,
        )
    assert done.returncode == 0, done.stdout + done.stderr
