"""The agents' own files in `.claude/`: skills and subagents are well formed and say true things.

A skill or an agent is a prompt, so what a test can hold is its shape and its pointers: the
front matter a loader needs, the read-only tools a reviewer must have, and every path a card
names, which must still exist in the repository.
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CLAUDE = ROOT / ".claude"
SKILLS = sorted(path.parent for path in (CLAUDE / "skills").glob("*/SKILL.md"))
AGENTS = sorted((CLAUDE / "agents").glob("*.md"))
CARDS = sorted((CLAUDE / "skills" / "scenet-areas" / "cards").glob("*.md"))

#: The orchestrator's body stays short: its details live in files beside it.
ORCHESTRATE_BODY_LINES = 150


def front_matter(path: Path) -> tuple[dict[str, object], str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    assert match is not None, f"{path} has no front matter"
    data = yaml.safe_load(match.group(1))
    assert isinstance(data, dict)
    return data, match.group(2)


def test_the_expected_pieces_exist():
    assert {path.name for path in SKILLS} == {
        "scenet-areas",
        "scenet-brief",
        "scenet-done-check",
        "scenet-orchestrate",
    }
    assert {path.stem for path in AGENTS} == {"scenet-architect", "scenet-reviewer"}
    assert {path.stem for path in CARDS} == {"core-format", "solver", "testing-mutation"}


@pytest.mark.parametrize("folder", SKILLS, ids=lambda path: path.name)
def test_a_skill_is_named_for_its_folder_and_says_when_to_use_it(folder: Path):
    data, body = front_matter(folder / "SKILL.md")
    assert data["name"] == folder.name
    description = data["description"]
    assert isinstance(description, str)
    assert "use when" in description.lower() or "use before" in description.lower()
    assert len(description) <= 1024
    assert body.strip()


def test_the_orchestrator_body_stays_short_and_its_files_exist():
    _, body = front_matter(CLAUDE / "skills" / "scenet-orchestrate" / "SKILL.md")
    assert len(body.strip().splitlines()) <= ORCHESTRATE_BODY_LINES
    folder = CLAUDE / "skills" / "scenet-orchestrate"
    for name in re.findall(r"`([a-z-]+\.md)`", body):
        assert (folder / name).is_file(), name


@pytest.mark.parametrize("path", AGENTS, ids=lambda path: path.stem)
def test_an_advisor_is_opus_high_and_cannot_write(path: Path):
    data, body = front_matter(path)
    assert data["name"] == path.stem
    assert data["model"] == "opus"
    assert data["effort"] == "high"
    tools = {tool.strip() for tool in str(data["tools"]).split(",")}
    assert tools.isdisjoint({"Edit", "Write", "NotebookEdit"})
    assert {"Edit", "Write"} <= {tool.strip() for tool in str(data["disallowedTools"]).split(",")}
    assert "post" in body.lower()  # it says it posts nothing


@pytest.mark.parametrize("path", [*SKILLS, *AGENTS], ids=lambda path: path.name)
def test_nothing_personal_or_absolute_is_committed(path: Path):
    files = [path] if path.is_file() else sorted(path.rglob("*"))
    for file in files:
        if file.is_file() and file.suffix in {".md", ".py", ".sh"}:
            text = file.read_text(encoding="utf-8")
            assert "/Users/" not in text, file
            assert "@gmail" not in text, file
            assert "~/.claude" not in text, file


@pytest.mark.parametrize("path", CARDS, ids=lambda path: path.stem)
def test_every_path_a_card_names_exists(path: Path):
    text = path.read_text(encoding="utf-8")
    named = re.findall(r"`((?:src|tests|docs|scripts|\.github)/[A-Za-z0-9_./-]+?)`", text)
    assert named, "a card points at the repository's files"
    for name in named:
        if "*" in name or name.endswith("/**"):
            assert list(
                ROOT.glob(name.removesuffix("/**") + ("/*" if name.endswith("/**") else ""))
            ), name
        else:
            assert (ROOT / name.rstrip("/")).exists(), f"{path.name} names {name}"


def test_the_area_skill_lists_each_card_it_has():
    text = (CLAUDE / "skills" / "scenet-areas" / "SKILL.md").read_text(encoding="utf-8")
    for card in CARDS:
        assert f"cards/{card.name}" in text
