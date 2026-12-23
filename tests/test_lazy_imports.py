"""What a command loads: the printing, conditioning, diagnostics and schema modules wait for the
command that uses them, and `scenet`'s public names still resolve when asked for.

Each command runs in a subprocess, because what a process has already imported is the thing
measured, and this one has imported everything.
"""

import subprocess
import sys
from pathlib import Path

import pytest

import scenet
from scenet.emit import export, pdf

#: The modules a command only pays for when it needs them.
HEAVY = ("scenet.emit.pdf", "scenet.emit.export", "scenet.diagnostics", "scenet.schema")

DOCUMENT = """\
panel: {size: [420, 560]}
cast:
  alice: {reference: alice, at: left_third}
  bob:   {reference: bob,   at: right_third}
staging:
  - alice left_of bob
script:
  - say: {by: alice, text: "Hello there."}
"""

PROBE = """\
import sys
from scenet.cli import main
try:
    status = main(sys.argv[1:])
except SystemExit as stop:
    status = stop.code
print(",".join(name for name in {heavy!r} if name in sys.modules))
sys.exit(status)
"""


@pytest.fixture
def document(tmp_path: Path) -> Path:
    path = tmp_path / "doc.panel.yaml"
    path.write_text(DOCUMENT, encoding="utf-8")
    return path


def loaded_by(*argv: str) -> set[str]:
    """The heavy modules in `sys.modules` after `scenet <argv>` has run."""
    run = subprocess.run(  # noqa: S603 -- this interpreter, a fixed probe
        [sys.executable, "-I", "-c", PROBE.format(heavy=HEAVY), *argv],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    last = run.stdout.splitlines()[-1]
    return set(last.split(",")) - {""}


class TestCommandsLoadOnlyWhatTheyUse:
    def test_version_loads_none_of_them(self):
        assert loaded_by("--version") == set()

    def test_check_loads_diagnostics_and_nothing_else(self, document: Path):
        assert loaded_by("check", str(document)) == {"scenet.diagnostics"}

    def test_build_without_pdf_loads_none_of_them(self, document: Path, tmp_path: Path):
        out = tmp_path / "out" / "doc.svg"
        assert loaded_by("build", str(document), "-o", str(out), "--quiet") == set()

    def test_schema_loads_the_schema_and_nothing_else(self):
        assert loaded_by("schema") == {"scenet.schema"}

    def test_build_with_pdf_loads_the_printing(self, document: Path, tmp_path: Path):
        out = tmp_path / "out" / "doc.svg"
        assert "scenet.emit.pdf" in loaded_by("build", str(document), "-o", str(out), "--pdf")

    def test_build_with_conditioning_loads_the_exports(self, document: Path, tmp_path: Path):
        out = tmp_path / "out" / "doc.svg"
        found = loaded_by("build", str(document), "-o", str(out), "--conditioning")
        assert "scenet.emit.export" in found


class TestPublicNamesResolve:
    @pytest.mark.parametrize("name", scenet.__all__)
    def test_every_name_in_all_resolves(self, name: str):
        assert getattr(scenet, name) is not None

    @pytest.mark.parametrize("name", ["Conditioning", "render_conditioning", "render_pdf"])
    def test_a_lazy_name_is_the_one_its_module_defines(self, name: str):
        module = export if name != "render_pdf" else pdf
        assert getattr(scenet, name) is getattr(module, name)

    def test_an_unknown_name_raises_attribute_error(self):
        with pytest.raises(AttributeError, match="no_such_name"):
            scenet.no_such_name  # noqa: B018

    def test_a_submodule_import_does_not_load_the_lazy_names(self):
        """`from scenet import limits` asks `__getattr__` for `limits` first; answering it
        by importing everything would defeat the point."""
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                "import sys; from scenet import limits; "
                "print('scenet.emit.pdf' in sys.modules, 'scenet.emit.export' in sys.modules)",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert run.stdout.split() == ["False", "False"]

    def test_dir_lists_the_lazy_names(self):
        assert {"render_pdf", "render_conditioning", "Conditioning"} <= set(dir(scenet))
