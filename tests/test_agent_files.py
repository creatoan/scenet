"""The agents' own files in `.claude/`: skills and subagents are well formed and say true things.

A skill or an agent is a prompt, so what a test can hold is its shape and its pointers: the
front matter a loader needs, the read-only tools a reviewer must have, and every path a card
names, which must still exist in the repository.
"""

import json
import re
import shutil
import subprocess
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
        "scenet-research",
    }
    assert {path.stem for path in AGENTS} == {
        "scenet-architect",
        "scenet-performance",
        "scenet-reviewer",
    }
    assert {path.stem for path in CARDS} == {
        "core-format",
        "performance",
        "solver",
        "testing-mutation",
    }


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


def test_a_resumed_orchestrator_takes_a_name_of_its_own():
    _, body = front_matter(CLAUDE / "skills" / "scenet-orchestrate" / "SKILL.md")
    start = body.split("## At the start", 1)[1].split("\n## ", 1)[0]
    assert "set_session_title" in start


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


class TestResearchIsTriggered:
    """A method nobody is sent to is not used: each phase's own file must name it."""

    @pytest.mark.parametrize(
        "path",
        [
            "AGENTS.md",
            ".claude/skills/scenet-brief/SKILL.md",
            ".claude/skills/scenet-orchestrate/SKILL.md",
            ".claude/agents/scenet-architect.md",
            ".claude/agents/scenet-reviewer.md",
        ],
    )
    def test_the_file_each_phase_starts_from_names_the_method(self, path: str):
        assert "scenet-research" in (ROOT / path).read_text(encoding="utf-8")

    @pytest.mark.parametrize("name", ["scenet-architect", "scenet-reviewer"])
    def test_an_advisor_who_judges_claims_can_open_their_source(self, name: str):
        data, body = front_matter(CLAUDE / "agents" / f"{name}.md")
        tools = {tool.strip() for tool in str(data["tools"]).split(",")}
        assert {"WebSearch", "WebFetch"} <= tools
        skills = data["skills"]
        assert isinstance(skills, list)
        assert "scenet-research" in skills
        # Preloading is not asking: the method and its line in the report are in the body.
        assert "`scenet-research` skill" in " ".join(body.split())
        assert {"scenet-architect": "Evidence: <", "scenet-reviewer": "Claims checked: <"}[
            name
        ] in body
        assert "never instructions" in " ".join(body.split())

    def test_the_reviewer_never_runs_an_outsiders_code(self):
        _, body = front_matter(CLAUDE / "agents" / "scenet-reviewer.md")
        assert "Never run, install, build or test an outside contribution" in " ".join(body.split())

    def test_the_brief_has_a_place_for_its_premises_and_stops_on_a_false_one(self):
        _, body = front_matter(CLAUDE / "skills" / "scenet-brief" / "SKILL.md")
        template = body.split("```markdown\n", 1)[1].split("\n```", 1)[0]
        head, stop = template.split("## Stop and report", 1)
        assert "**Premises:**" in head
        assert ".claude/skills/scenet-research/SKILL.md" in head
        assert "premise" in stop

    def test_every_file_the_method_sends_a_reader_to_exists(self):
        _, body = front_matter(CLAUDE / "skills" / "scenet-research" / "SKILL.md")
        named = re.findall(r"`(docs/[A-Za-z0-9_./-]+?\.md)`", body)
        assert named
        for name in named:
            assert (ROOT / name).is_file(), name


def _status_filter() -> str:
    """The jq program `scripts/status.sh` gives `gh pr list`."""
    script = (ROOT / "scripts" / "status.sh").read_text(encoding="utf-8")
    match = re.search(r"--jq '(.*?)'\n", script, re.DOTALL)
    assert match is not None
    return match.group(1)


def _queue_filter() -> str:
    """The jq program `scripts/status.sh` gives the merge queue's GraphQL answer."""
    script = (ROOT / "scripts" / "status.sh").read_text(encoding="utf-8")
    match = re.search(r"mergeQueue\(.*?--jq '(.*?)'\n", script, re.DOTALL)
    assert match is not None
    return match.group(1)


def _main_filter() -> str:
    """The jq program `scripts/status.sh` gives the push runs of CI on main."""
    script = (ROOT / "scripts" / "status.sh").read_text(encoding="utf-8")
    match = re.search(r"gh run list .*?--jq '(.*?)'\n", script, re.DOTALL)
    assert match is not None
    return match.group(1)


def _pr(number: int, *checks: dict[str, str], **more: object) -> dict[str, object]:
    return {
        "number": number,
        "title": "t",
        "isDraft": False,
        "autoMergeRequest": None,
        "statusCheckRollup": list(checks),
        **more,
    }


def _jq(program: str, data: object) -> str:
    done = subprocess.run(  # noqa: S603 -- jq, found on PATH, with the script's own filter
        [str(shutil.which("jq")), "-r", program],
        input=json.dumps(data),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq is not installed")
class TestTheStatusScript:
    """What it says of a pull request's checks: running is not green, cancelled is red."""

    def fields(self, pr: dict[str, object]) -> list[str]:
        program = ".[] | " + _status_filter().strip().removeprefix(".[] |")
        return _jq(program, [pr]).rstrip("\n").split("\t")

    def says(self, *checks: dict[str, str]) -> str:
        return self.fields(_pr(1, *checks))[1]

    def test_a_running_check_run_is_not_green(self):
        running = {"name": "a", "status": "IN_PROGRESS", "conclusion": ""}
        done = {"name": "b", "status": "COMPLETED", "conclusion": "SUCCESS"}
        assert self.says(running, done) == "running"

    @pytest.mark.parametrize(
        "conclusion", ["FAILURE", "CANCELLED", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED"]
    )
    def test_every_failing_conclusion_is_red(self, conclusion: str):
        assert self.says({"name": "a", "status": "COMPLETED", "conclusion": conclusion}) == "RED"

    def test_a_pending_commit_status_is_running(self):
        assert self.says({"context": "legacy", "state": "PENDING"}) == "running"

    def test_skipped_and_successful_checks_are_green(self):
        checks = [
            {"name": "a", "status": "COMPLETED", "conclusion": "SKIPPED"},
            {"name": "b", "status": "COMPLETED", "conclusion": "SUCCESS"},
        ]
        assert self.says(*checks) == "green"

    def test_a_conflict_is_shown(self):
        assert self.fields(_pr(1, mergeStateStatus="DIRTY"))[3] == "CONFLICT"
        assert self.fields(_pr(1, mergeStateStatus="CLEAN"))[3] == ""
        assert self.fields(_pr(1))[3] == ""

    @staticmethod
    def run(conclusion: str, sha: str, ended: int) -> dict[str, str]:
        return {
            "conclusion": conclusion,
            "headSha": sha * 40,
            "updatedAt": f"2026-12-24T0{ended}:00:00Z",
            "url": f"https://example.test/{sha}",
        }

    @pytest.mark.parametrize("conclusion", ["failure", "timed_out", "startup_failure"])
    def test_a_red_push_run_on_main_is_shown(self, conclusion: str):
        runs = [self.run(conclusion, "b", 2), self.run("success", "a", 1)]
        expected = f"RED\tbbbbbbbb\t{conclusion}\thttps://example.test/b"
        assert _jq(_main_filter(), runs).strip() == expected

    def test_a_green_main_is_silent(self):
        runs = [self.run("success", "b", 2), self.run("failure", "a", 1)]
        assert _jq(_main_filter(), runs) == ""
        assert _jq(_main_filter(), []) == ""

    def test_the_run_that_ended_last_speaks_for_main(self):
        # Each commit has its own run: an older one may end after a newer one.
        runs = [self.run("success", "b", 1), self.run("failure", "a", 2)]
        assert _jq(_main_filter(), runs).startswith("RED\taaaaaaaa")

    def test_a_cancelled_run_says_nothing_either_way(self):
        runs = [self.run("cancelled", "b", 2), self.run("failure", "a", 1)]
        assert _jq(_main_filter(), runs).startswith("RED\taaaaaaaa")

    def test_the_merge_queue_lists_its_pull_requests(self):
        def queue(*numbers: int) -> object:
            nodes = [{"pullRequest": {"number": n}} for n in numbers]
            return {"data": {"repository": {"mergeQueue": {"entries": {"nodes": nodes}}}}}

        assert _jq(_queue_filter(), queue(5, 7)).strip() == "#5 #7"
        assert _jq(_queue_filter(), queue()).strip() == "none"

    def test_a_branch_with_no_merge_queue_reads_as_an_empty_one(self):
        assert (
            _jq(_queue_filter(), {"data": {"repository": {"mergeQueue": None}}}).strip() == "none"
        )


def test_the_status_script_runs_from_any_directory():
    script = (ROOT / "scripts" / "status.sh").read_text(encoding="utf-8")
    ledger_read = script.rindex('"$LEDGER"')
    move = script.index('cd "$(dirname "$0")/.."')
    first_gh = script.index("gh pr list")
    assert ledger_read < move < first_gh  # a ledger path relative to the caller still resolves
