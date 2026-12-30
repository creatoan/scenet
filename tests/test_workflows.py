"""The release workflows hold credentials, so their shape is tested.

A workflow is the one place in this repository that can publish to something other
people read. Nothing here runs it -- that needs GitHub -- but the properties that keep
it safe are properties of the file, and a file can be checked: the credential is minted
by one job and no other, nothing installs an unverified binary, and every action is
pinned to a commit rather than to a tag somebody can move.
"""

import importlib.util
import os
import re
import runpy
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.test_agent_guard import find_bash

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def _load(name: str) -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    # YAML 1.1 reads a bare `on` as the boolean True, which is how PyYAML sees it.
    return workflow.get("on") or workflow[True]


@pytest.mark.parametrize("path", sorted(WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_commit(path: Path):
    """A tag can be re-pointed at different code by whoever controls the repository."""
    text = path.read_text(encoding="utf-8")
    for use in re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, re.MULTILINE):
        if use.startswith("$/"):
            continue
        assert re.search(r"@[0-9a-f]{40}$", use), f"{path.name}: {use} is not pinned to a SHA"


class TestRegistryWorkflow:
    """Publishing to the MCP registry, by OIDC, from the repository's own identity."""

    @pytest.fixture(scope="class")
    @classmethod
    def registry(cls) -> dict[Any, Any]:
        return _load("registry.yml")

    def test_it_can_be_run_by_hand_and_called_by_the_release(self, registry: dict[Any, Any]):
        """By hand because the first release needs listing without re-tagging it."""
        triggers = _triggers(registry)
        assert set(triggers) == {"workflow_dispatch", "workflow_call"}
        assert "tag" in triggers["workflow_dispatch"]["inputs"]
        assert "tag" in triggers["workflow_call"]["inputs"]

    def test_nothing_is_granted_workflow_wide(self, registry: dict[Any, Any]):
        assert registry["permissions"] == {"contents": "read"}

    def test_the_credential_is_minted_by_one_job_only(self, registry: dict[Any, Any]):
        minting = [
            name
            for name, job in registry["jobs"].items()
            if (job.get("permissions") or {}).get("id-token") == "write"
        ]
        assert minting == ["publish"]

    def test_the_tool_is_pinned_and_checksummed(self, registry: dict[Any, Any]):
        """The binary runs with the OIDC credential in reach, so it is not `latest`."""
        (step,) = [
            s
            for s in registry["jobs"]["publish"]["steps"]
            if "mcp-publisher" in s.get("name", "") and "Install" in s["name"]
        ]
        assert re.fullmatch(r"v\d+\.\d+\.\d+", step["env"]["VERSION"])
        assert re.fullmatch(r"[0-9a-f]{64}", step["env"]["SHA256"])
        assert "releases/download/${VERSION}/" in step["run"]
        assert "/releases/latest/" not in step["run"]
        assert "sha256sum --check" in step["run"]
        assert step["run"].index("sha256sum --check") < step["run"].index("tar ")

    def test_it_checks_before_it_publishes(self, registry: dict[Any, Any]):
        script = "\n".join(step.get("run", "") for step in registry["jobs"]["publish"]["steps"])
        order = [
            script.index(command)
            for command in (
                "./mcp-publisher validate",
                "./mcp-publisher login github-oidc",
                "./mcp-publisher publish",
            )
        ]
        assert order == sorted(order)

    def test_it_never_relies_on_a_dry_run_flag(self, registry: dict[Any, Any]):
        """`publish` has no such flag, so one would be ignored and the publish would happen."""
        script = "\n".join(step.get("run", "") for step in registry["jobs"]["publish"]["steps"])
        assert "--dry-run" not in script

    def test_it_waits_for_the_package_it_points_at(self, registry: dict[Any, Any]):
        """The registry checks the PyPI description, so the version has to be there."""
        script = "\n".join(step.get("run", "") for step in registry["jobs"]["publish"]["steps"])
        assert "pypi.org/pypi/scenet/" in script


class TestReleaseWorkflowCallsIt:
    @pytest.fixture(scope="class")
    @classmethod
    def release(cls) -> dict[Any, Any]:
        return _load("release.yml")

    def test_it_is_opt_in(self, release: dict[Any, Any]):
        """OIDC login for an org namespace is unproven until it has worked once."""
        assert "vars.MCP_REGISTRY_PUBLISH == 'true'" in release["jobs"]["registry"]["if"]

    def test_it_runs_after_everything_else_and_blocks_nothing(self, release: dict[Any, Any]):
        job = release["jobs"]["registry"]
        assert set(job["needs"]) == {"publish", "github-release"}
        for name, other in release["jobs"].items():
            assert "registry" not in (other.get("needs") or []), name

    def test_it_calls_the_reusable_workflow_with_the_tag(self, release: dict[Any, Any]):
        job = release["jobs"]["registry"]
        assert job["uses"] == "$/.github/workflows/registry.yml"
        assert job["with"]["tag"] == "${{ github.ref_name }}"

    def test_the_credential_is_granted_to_that_job_only(self, release: dict[Any, Any]):
        assert release["permissions"] == {"contents": "read"}
        job = release["jobs"]["registry"]
        assert job["permissions"]["id-token"] == "write"


class TestThePackageIsCheckedOnEveryPullRequest:
    """What `release.yml` checks before publishing, CI checks on every pull request.

    A file missing from the wheel or the sdist, or a README PyPI cannot render, otherwise
    shows only when a tag is pushed -- the one moment it is too late to be cheap.
    """

    @pytest.fixture
    def steps(self) -> str:
        job = _load("ci.yml")["jobs"]["package"]
        return "\n".join(str(step.get("run", "")) for step in job["steps"])

    def test_it_runs_on_pull_requests(self):
        assert "pull_request" in _triggers(_load("ci.yml"))

    def test_it_builds_both_distributions(self, steps: str):
        assert re.search(r"^uv build\s*$", steps, re.MULTILINE)

    def test_it_checks_what_pypi_will_show_with_a_pinned_twine(self, steps: str):
        assert re.search(r"twine==\d+\.\d+\.\d+ twine check --strict", steps)

    def test_it_builds_the_wheel_again_from_the_sdist_alone(self, steps: str):
        assert re.search(r"uv build --wheel \S*\.tar\.gz", steps)

    def test_it_smoke_tests_the_wheel_as_the_release_does(self, steps: str):
        release = _load("release.yml")["jobs"]["build"]
        released = "\n".join(str(step.get("run", "")) for step in release["steps"])
        assert "scripts/smoke_wheel.py" in steps
        assert "scripts/smoke_wheel.py" in released

    def test_it_builds_twice_in_two_directories_and_compares_the_bytes(self, steps: str):
        """The same bytes, wherever and whenever built (#400): `scripts/check_reproducible.py`."""
        assert "scripts/check_reproducible.py" in steps

    def test_the_reproducibility_check_can_neither_be_skipped_nor_ignored(self):
        job = _load("ci.yml")["jobs"]["package"]
        (step,) = (s for s in job["steps"] if "check_reproducible.py" in str(s.get("run", "")))
        assert "continue-on-error" not in step
        assert "if" not in step
        # Nor the job around it: a skipped or tolerated job runs nothing. It is left out of
        # the push to main alone, whose commit the merge queue has just run it on.
        assert "continue-on-error" not in job
        assert job.get("if", NOT_ON_PUSH) == NOT_ON_PUSH

    def test_it_publishes_nothing(self):
        job = _load("ci.yml")["jobs"]["package"]
        assert "environment" not in job
        assert "id-token" not in str(job.get("permissions", {}))


def test_the_python_floor_is_really_tested():
    """`uv run` reads .python-version (3.14) and, finding a 3.12 environment, rebuilds it.

    The 3.12 job synced 3.12, then ran its tests on 3.14 with the default groups only, so
    the floor went untested. Every uv command in the job must name the matrix's Python.
    """
    job = _load("ci.yml")["jobs"]["check"]
    assert job["env"]["UV_PYTHON"] == "${{ matrix.python }}"
    script = "\n".join(str(step.get("run", "")) for step in job["steps"])
    version_check = "uv run python scripts/check_python.py ${{ matrix.python }}"
    assert script.index("uv sync") < script.index(version_check) < script.index("uv run pytest")


@pytest.mark.parametrize("workflow", ["ci.yml", "windows.yml"])
def test_ci_jobs_have_explicit_time_limits(workflow: str):
    for name, job in _load(workflow)["jobs"].items():
        timeout = job.get("timeout-minutes")
        assert isinstance(timeout, int), (workflow, name, timeout)
        assert timeout > 0, (workflow, name, timeout)


@pytest.mark.parametrize("workflow", ["ci.yml", "windows.yml"])
def test_windows_checks_its_pinned_python_before_running_pytest(workflow: str):
    script = _script(_load(workflow)["jobs"]["windows"])
    check = "uv run python scripts/check_python.py"
    assert script.index("uv sync") < script.index(check) < script.index("uv run pytest")


def test_the_python_check_refuses_an_interpreter_that_disagrees(
    monkeypatch: pytest.MonkeyPatch,
):
    script = WORKFLOWS.parents[1] / "scripts" / "check_python.py"
    monkeypatch.setattr(sys, "argv", [str(script), "2.7"])
    with pytest.raises(SystemExit, match=r"Expected Python 2\.7, running Python 3\."):
        runpy.run_path(str(script), run_name="__main__")


def test_the_python_check_uses_the_project_pin_by_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    script = WORKFLOWS.parents[1] / "scripts" / "check_python.py"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(script)])
    version = f"{sys.version_info.major}.{sys.version_info.minor}"
    (tmp_path / ".python-version").write_text(f"{version}\n", encoding="utf-8")
    runpy.run_path(str(script), run_name="__main__")
    assert version in capsys.readouterr().out


def test_the_mutation_run_installs_what_the_tests_import():
    """mutmut's clean run is the whole suite, so it needs every group the suite does.

    It synced `mutation` alone, with the default `dev`. `tests/test_site.py` reads the
    documentation's configuration, which needs `docs`, so the clean run failed and no
    mutant was tried: run 39116267418. CI's test jobs sync every group; so must this.
    """
    for name in ("mutmut", "mutmut-clean"):
        job = _load("ci.yml" if name == "mutmut-clean" else "mutation.yml")["jobs"][name]
        syncs = [line for line in _script(job).splitlines() if "uv sync" in line]
        assert syncs, name
        assert all("--all-groups" in line for line in syncs), syncs


def test_the_exploration_installs_what_the_conftest_imports():
    """The root `conftest.py` loads the documentation's example parsers, which import
    `markdown_it` from the `docs` group. The exploring job synced the default groups
    alone, so it failed to load the conftest and explored nothing (#345)."""
    job = _load("mutation.yml")["jobs"]["explore"]
    syncs = [line for line in _script(job).splitlines() if "uv sync" in line]
    assert syncs
    assert all("--all-groups" in line for line in syncs), syncs


def _script(job: dict[Any, Any]) -> str:
    return "\n".join(str(step.get("run", "")) for step in job["steps"])


def _downloads(job: dict[Any, Any]) -> list[str]:
    return [
        step["with"]["name"]
        for step in job["steps"]
        if str(step.get("uses", "")).startswith("actions/download-artifact@")
    ]


#: Grants that publish something: a deployment, an OIDC token, a write to the repository.
PUBLISHING = {"id-token", "pages", "contents", "packages", "attestations", "deployments"}
#: Events a pull request -- possibly from a fork -- can set off.
PULL_REQUEST_EVENTS = {"pull_request", "pull_request_target", "merge_group"}


@pytest.mark.parametrize("path", sorted(WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_no_pull_request_holds_a_publishing_credential(path: Path):
    """A workflow a pull request sets off writes nothing and deploys nothing."""
    workflow = _load(path.name)
    if not PULL_REQUEST_EVENTS & set(_triggers(workflow)):
        return
    grants = [workflow.get("permissions") or {}]
    for name, job in workflow["jobs"].items():
        assert "environment" not in job, f"{path.name}: {name} deploys to an environment"
        grants.append(job.get("permissions") or {})
    for grant in grants:
        assert isinstance(grant, dict), f"{path.name}: permissions must be listed one by one"
        for scope, level in grant.items():
            assert scope not in PUBLISHING or level != "write", f"{path.name}: {scope}: write"


def _tag_check() -> str:
    (step,) = (
        step
        for step in _load("release.yml")["jobs"]["verify"]["steps"]
        if step.get("name") == "Tag must be on main"
    )
    return step["run"]


class TestOnlyACommitOnMainIsReleased:
    """A tag on a release branch, a pull request's head or a local commit releases nothing.

    The check is read from the tagged commit, like the rest of `release.yml`, so it stops a
    mistake and not a commit that removes it: the approval on the `pypi` environment does that.
    """

    def test_it_runs_first_with_the_history_it_needs(self):
        steps = _load("release.yml")["jobs"]["verify"]["steps"]
        checkout, check = steps[0], steps[1]
        assert checkout["uses"].startswith("actions/checkout@")
        # The default is one commit, from which no ancestor can be told apart.
        assert checkout["with"] == {"fetch-depth": 0, "persist-credentials": False}
        assert check["name"] == "Tag must be on main"

    def test_it_can_neither_be_skipped_nor_ignored(self):
        job = _load("release.yml")["jobs"]["verify"]
        for scope in (job, job["steps"][1]):
            assert "if" not in scope
            assert "continue-on-error" not in scope

    def test_nothing_is_built_or_published_without_it(self):
        jobs = _load("release.yml")["jobs"]

        def waits_for_verify(name: str) -> bool:
            needs = jobs[name].get("needs", [])
            needs = [needs] if isinstance(needs, str) else needs
            condition = jobs[name].get("if", "")
            if "always()" in condition:
                # A skipped need does not stop such a job: its condition has to.
                needs = [n for n in needs if f"needs.{n}.result == 'success'" in condition]
            return "verify" in needs or any(waits_for_verify(need) for need in needs)

        assert [name for name in jobs if name != "verify" and not waits_for_verify(name)] == []


@pytest.mark.skipif(
    find_bash() is None or shutil.which("git") is None, reason="needs git and a bash to run"
)
class TestWhatTheTagCheckRefuses:
    """The step's own script, in a clone shaped as the job's checkout. No tag is pushed."""

    @staticmethod
    def _git(root: Path, *args: str) -> str:
        git = shutil.which("git")
        assert git is not None
        # No user or system configuration: no signing, no hooks, no default branch of theirs.
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        identity = ("-c", "user.name=Scenet contributors", "-c", "user.email=ci@example.invalid")
        return subprocess.run(  # noqa: S603 -- git, found on the path, in a temporary repository
            [git, *identity, *args], cwd=root, env=env, check=True, capture_output=True, text=True
        ).stdout.strip()

    @pytest.fixture
    def remote(self, tmp_path: Path) -> dict[str, str]:
        """`main` with two commits, and a branch leaving the first with one of its own."""
        root = tmp_path / "remote"
        root.mkdir()
        self._git(root, "init", "--quiet", "--initial-branch=main")
        commits = {"url": root.as_uri()}
        for name, start in (("behind", None), ("tip", None), ("off main", "behind")):
            if start:
                self._git(root, "switch", "--quiet", "--create", "release", commits[start])
            self._git(root, "commit", "--quiet", "--allow-empty", "--message", name)
            commits[name] = self._git(root, "rev-parse", "HEAD")
        return commits

    def _clone(self, tmp_path: Path, remote: dict[str, str], *options: str) -> Path:
        self._git(tmp_path, "clone", "--quiet", *options, remote["url"], "clone")
        return tmp_path / "clone"

    def _refused(self, clone: Path, sha: str) -> bool:
        bash = find_bash()
        assert bash is not None
        env = {**os.environ, "GITHUB_SHA": sha, "GITHUB_REF_NAME": "v9.9.9"}
        done = subprocess.run(  # noqa: S603 -- the workflow's own script, in a temporary clone
            [str(bash), "-e", "-c", _tag_check()],
            cwd=clone,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode in (0, 1), done.stderr
        assert ("::error::" in done.stdout) == bool(done.returncode), done.stdout
        return bool(done.returncode)

    @pytest.mark.parametrize("commit", ["tip", "behind"])
    def test_a_commit_of_main_is_accepted(
        self, tmp_path: Path, remote: dict[str, str], commit: str
    ):
        assert not self._refused(self._clone(tmp_path, remote), remote[commit])

    def test_a_commit_off_main_is_refused(self, tmp_path: Path, remote: dict[str, str]):
        assert self._refused(self._clone(tmp_path, remote), remote["off main"])

    def test_an_annotated_tag_is_read_as_its_commit(self, tmp_path: Path, remote: dict[str, str]):
        clone = self._clone(tmp_path, remote)
        for name, commit in (("on", "behind"), ("off", "off main")):
            self._git(clone, "tag", "--annotate", "--message", name, name, remote[commit])
        assert not self._refused(clone, self._git(clone, "rev-parse", "on"))
        assert self._refused(clone, self._git(clone, "rev-parse", "off"))

    def test_a_tag_named_like_the_branch_does_not_stand_for_it(
        self, tmp_path: Path, remote: dict[str, str]
    ):
        """Git reads `origin/main` as a tag of that name before the remote's branch."""
        clone = self._clone(tmp_path, remote)
        self._git(clone, "tag", "origin/main", remote["off main"])
        assert self._refused(clone, remote["off main"])

    def test_it_refuses_when_main_was_not_fetched(self, tmp_path: Path, remote: dict[str, str]):
        clone = self._clone(tmp_path, remote)
        self._git(clone, "update-ref", "-d", "refs/remotes/origin/main")
        assert self._refused(clone, remote["tip"])

    def test_it_refuses_what_a_shallow_checkout_cannot_tell(
        self, tmp_path: Path, remote: dict[str, str]
    ):
        clone = self._clone(tmp_path, remote, "--depth=1", "--no-single-branch")
        assert self._refused(clone, remote["behind"])


class TestZizmorAuditsEveryWorkflow:
    """zizmor reads the workflows for what gets a repository taken over (#399)."""

    COMMAND = "uv run zizmor --offline --strict-collection .github/workflows"

    @pytest.fixture(scope="class")
    @classmethod
    def step(cls) -> dict[str, Any]:
        steps = _load("ci.yml")["jobs"]["check"]["steps"]
        (step,) = (s for s in steps if "zizmor" in str(s.get("run", "")))
        return step

    def test_it_reads_every_workflow_offline(self, step: dict[str, Any]):
        """Offline, so that a red run comes from this tree and not from what a server says."""
        assert step["run"] == self.COMMAND

    def test_a_required_check_runs_it_and_cannot_tolerate_a_finding(self, step: dict[str, Any]):
        assert step["if"] == "matrix.python == '3.14'"
        assert "continue-on-error" not in step
        job = _load("ci.yml")["jobs"]["check"]
        assert "continue-on-error" not in job
        assert job.get("if", NOT_ON_PUSH) == NOT_ON_PUSH

    @staticmethod
    def _audit(tmp_path: Path, workflow: str) -> int:
        """The command of the CI step, on a folder holding this one workflow."""
        zizmor = shutil.which("zizmor", path=str(Path(sys.executable).parent))
        assert zizmor is not None, "uv sync --all-groups installs zizmor beside the interpreter"
        folder = tmp_path / ".github" / "workflows"
        folder.mkdir(parents=True)
        (folder / "one.yml").write_text(workflow, encoding="utf-8")
        flags = TestZizmorAuditsEveryWorkflow.COMMAND.split()[3:-1]
        return subprocess.run(  # noqa: S603 -- the locked zizmor, on a temporary folder
            [zizmor, *flags, str(folder)], capture_output=True, check=False
        ).returncode

    READABLE = "on: push\npermissions: {}\njobs:\n  a:\n    name: a\n    runs-on: x\n"
    STEPS = "    steps:\n      - run: echo\n"

    def test_it_passes_a_workflow_it_can_read(self, tmp_path: Path):
        assert self._audit(tmp_path, self.READABLE + self.STEPS) == 0

    @pytest.mark.parametrize(
        "workflow",
        [
            READABLE.replace("on: push", "on: nosuchevent") + STEPS,
            READABLE.replace("permissions: {}", "permissions: {contents: admin}") + STEPS,
            READABLE + "    timeout-minutes: [5]\n" + STEPS,
            "on: push\njobs: [\n",
        ],
        ids=["unknown event", "unknown permission", "list for a number", "broken YAML"],
    )
    def test_a_workflow_it_cannot_read_fails_it(self, tmp_path: Path, workflow: str):
        """Without `--strict-collection` it warns, skips the file and exits 0."""
        assert self._audit(tmp_path, workflow) != 0

    def test_it_is_locked_like_the_other_tools(self):
        root = WORKFLOWS.parents[1]
        pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        assert any(r.startswith("zizmor") for r in pyproject["dependency-groups"]["dev"])
        assert 'name = "zizmor"' in (root / "uv.lock").read_text(encoding="utf-8")

    def test_every_ignored_finding_says_why_beside_it(self):
        ignored = [
            (path.name, line)
            for path in sorted(WORKFLOWS.glob("*.yml"))
            for line in path.read_text(encoding="utf-8").splitlines()
            if "zizmor:" in line
        ]
        for name, line in ignored:
            found = re.search(r"# zizmor: ignore\[[a-z-]+\] (.+)$", line)
            assert found, f"{name}: {line.strip()}"
            assert len(found[1].split()) >= 4, f"{name}: no reason in {line.strip()}"

    def test_no_file_switches_a_rule_off_out_of_sight(self):
        """A configuration file would ignore findings far from the lines they are about."""
        root = WORKFLOWS.parents[1]
        for folder in (root, root / ".github"):
            assert not [*folder.glob("zizmor.y*ml"), *folder.glob(".zizmor.y*ml")]


#: A command that fetches a tool before running it, at the start of a command of a script.
FETCHES = re.compile(r"(?:^|[;&|]\s*|\bxvfb-run(?: -a)? )(npx|uvx|uv pip install|pip install)\b")


@pytest.mark.parametrize("path", sorted(WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_no_workflow_runs_a_tool_of_whatever_release_is_newest(path: Path):
    """What builds or checks what is published is locked, as the actions are pinned (#399).

    `npx --no-install` runs what `npm ci` installed from the lockfile and downloads nothing, where
    `npx --yes` would fetch the newest release once the dependency was gone.
    """
    for command in _commands(path.name):
        found = FETCHES.search(command)
        if found is None:
            continue
        tool = found[1]
        if tool == "npx":
            assert "npx --no-install " in command, command
        elif tool == "uvx":
            assert "==" in command, command
        else:
            assert "==" in command or "--constraint" in command, command


def _step_script(job: str, name: str) -> str:
    (step,) = (s for s in _load("release.yml")["jobs"][job]["steps"] if s.get("name") == name)
    return step["run"]


class TestAReleaseCandidateIsNotTheLatest:
    """`1.0.0rc1` is a release to try: nothing takes it for the latest one (#403)."""

    def test_the_registry_job_leaves_it_out(self):
        """The registry orders versions by semver, and takes a non-semver one for the latest."""
        condition = _load("release.yml")["jobs"]["registry"]["if"]
        assert "&& !contains(github.ref_name, 'rc')" in condition

    def test_the_registry_workflow_refuses_it_by_hand_too(self):
        job = _load("registry.yml")["jobs"]["publish"]
        assert job["if"] == "${{ !contains(inputs.tag, 'rc') }}"


@pytest.mark.skipif(find_bash() is None, reason="needs a bash to run the step's script")
class TestWhatTheReleaseSaysOfACandidate:
    """The two steps' own scripts, with a `gh` that only writes down what it was asked."""

    #: Before the script: `release view` answers as `RELEASE_EXISTS` says.
    FAKE_GH = """gh() {
  printf '%s\\n' "$*" >> gh.log
  [ "$2" != view ] || [ -n "$RELEASE_EXISTS" ]
}
"""

    @staticmethod
    def _run(tmp_path: Path, script: str, **env: str) -> None:
        bash = find_bash()
        assert bash is not None
        path = tmp_path / "step.sh"
        path.write_text(script, encoding="utf-8", newline="\n")
        subprocess.run(  # noqa: S603 -- the workflow's own script, in a temporary folder
            [str(bash), "-e", "step.sh"],
            cwd=tmp_path,
            env={**os.environ, "GITHUB_REPOSITORY": "creatoan/scenet", **env},
            check=True,
            capture_output=True,
        )

    @pytest.mark.parametrize("exists", ["", "yes"], ids=["created", "edited"])
    @pytest.mark.parametrize(("tag", "pre"), [("v1.0.0rc1", True), ("v1.0.0", False)])
    def test_only_a_candidate_is_a_github_prerelease(
        self, tmp_path: Path, tag: str, pre: bool, exists: str
    ):
        """A pre-release is never shown as "Latest", created or written again by a re-run."""
        (tmp_path / "dist").mkdir()
        (tmp_path / "dist" / "scenet.whl").touch()
        script = self.FAKE_GH + _step_script("github-release", "Publish or update the release")
        self._run(tmp_path, script, GITHUB_REF_NAME=tag, RELEASE_EXISTS=exists)
        calls = (tmp_path / "gh.log").read_text(encoding="utf-8").splitlines()
        verb = "release edit" if exists else "release create"
        (written,) = (call for call in calls if call.startswith(verb))
        assert ("--prerelease" in written.split()) is pre

    @pytest.mark.parametrize(("version", "linked"), [("1.0.0rc1", False), ("1.0.0", True)])
    def test_its_notes_link_no_page_the_site_does_not_serve(
        self, tmp_path: Path, version: str, linked: bool
    ):
        """`/v1.0/` exists from `1.0.0` on; how to install the candidate is still said."""
        script = _step_script("github-release", "Append installation instructions")
        self._run(tmp_path, script, GITHUB_REF_NAME=f"v{version}", PUBLISHED="success")
        notes = (tmp_path / "release-notes.md").read_text(encoding="utf-8")
        assert f"pip install scenet=={version}" in notes
        assert ("creatoan.github.io/scenet/v1.0/" in notes) is linked


class TestTheReleaseBuildsItsSite:
    """Pages serves every release from the site attached to it, built by the release."""

    @pytest.fixture(scope="class")
    @classmethod
    def release(cls) -> dict[Any, Any]:
        return _load("release.yml")

    def test_it_is_built_from_the_wheel_the_release_publishes(self, release: dict[Any, Any]):
        job = release["jobs"]["site"]
        assert job["needs"] == "build"
        assert _downloads(job) == ["distributions"]
        assert "scripts/build_site.py --release-archive" in _script(job)

    def test_it_publishes_nothing_itself(self, release: dict[Any, Any]):
        job = release["jobs"]["site"]
        assert "permissions" not in job
        assert "environment" not in job
        uploads = [s for s in job["steps"] if "upload-artifact@" in str(s.get("uses", ""))]
        assert [step["with"]["name"] for step in uploads] == ["site"]

    def test_pypi_waits_for_it(self, release: dict[Any, Any]):
        """Everything that can fail runs before anything is published."""
        assert "site" in release["jobs"]["publish"]["needs"]

    def test_pypi_gets_the_distributions_only(self, release: dict[Any, Any]):
        assert _downloads(release["jobs"]["publish"]) == ["distributions"]

    def test_the_github_release_attaches_it(self, release: dict[Any, Any]):
        job = release["jobs"]["github-release"]
        assert "site" in job["needs"]
        assert "needs.site.result == 'success'" in job["if"]
        assert "site" in _downloads(job)

    def test_the_notes_link_the_releases_own_documentation(self, release: dict[Any, Any]):
        """The root moves on to the next release; the notes are forever."""
        assert "creatoan.github.io/scenet/v${MINOR}/" in _script(release["jobs"]["github-release"])


class TestPagesWorkflow:
    """The latest release at the root, main under /dev/, assembled on every deploy."""

    @pytest.fixture(scope="class")
    @classmethod
    def pages(cls) -> dict[Any, Any]:
        return _load("pages.yml")

    def test_a_push_or_a_finished_release_deploys(self, pages: dict[Any, Any]):
        triggers = _triggers(pages)
        assert set(triggers) == {"push", "workflow_run", "workflow_dispatch"}
        assert triggers["push"] == {"branches": ["main"]}
        assert triggers["workflow_run"] == {"workflows": ["Release"], "types": ["completed"]}

    def test_only_a_release_a_push_started(self, pages: dict[Any, Any]):
        """A pull request can add a workflow called Release; its runs must not deploy."""
        condition = pages["jobs"]["build"]["if"]
        assert "github.event_name != 'workflow_run'" in condition
        assert "github.event.workflow_run.event == 'push'" in condition
        assert "conclusion" not in condition  # a failed registry listing must not stop it

    def test_it_builds_main_and_nothing_the_trigger_named(self, pages: dict[Any, Any]):
        """Never the triggering run's commit or artifacts: main, and the releases."""
        build = pages["jobs"]["build"]
        (checkout,) = [s for s in build["steps"] if "checkout@" in str(s.get("uses", ""))]
        assert "ref" not in checkout.get("with", {})
        assert _downloads(build) == []
        assert "head_sha" not in str(pages)

    def test_it_reads_the_releases_with_a_read_only_token(self, pages: dict[Any, Any]):
        build = pages["jobs"]["build"]
        assert "permissions" not in build
        assert pages["permissions"] == {"contents": "read"}
        (step,) = [s for s in build["steps"] if "scripts/build_site.py" in str(s.get("run", ""))]
        assert step["env"]["GH_TOKEN"] == "${{ github.token }}"  # noqa: S105 -- not a secret
        assert "--release-archive" not in step["run"]

    def test_only_the_deploy_holds_the_credential(self, pages: dict[Any, Any]):
        holders = [
            name
            for name, job in pages["jobs"].items()
            if (job.get("permissions") or {}).get("id-token") == "write"
            or (job.get("permissions") or {}).get("pages") == "write"
        ]
        assert holders == ["deploy"]
        assert pages["jobs"]["deploy"]["environment"]["name"] == "github-pages"

    def test_deploys_queue_rather_than_cancel(self, pages: dict[Any, Any]):
        assert pages["concurrency"]["cancel-in-progress"] is False


class TestSiteBackfill:
    """Attaching a site to a release made before releases carried one."""

    @pytest.fixture(scope="class")
    @classmethod
    def backfill(cls) -> dict[Any, Any]:
        return _load("site-backfill.yml")

    def test_it_is_run_by_hand_for_one_tag(self, backfill: dict[Any, Any]):
        triggers = _triggers(backfill)
        assert set(triggers) == {"workflow_dispatch"}
        assert triggers["workflow_dispatch"]["inputs"]["tag"]["required"] is True

    def test_only_attaching_can_write(self, backfill: dict[Any, Any]):
        """The build runs an old release's npm install and build; it holds nothing."""
        assert backfill["permissions"] == {"contents": "read"}
        writers = [
            name
            for name, job in backfill["jobs"].items()
            if "write" in (job.get("permissions") or {}).values()
        ]
        assert writers == ["attach"]
        assert backfill["jobs"]["attach"]["permissions"] == {"contents": "write"}

    def test_the_tag_never_reaches_a_shell_as_code(self, backfill: dict[Any, Any]):
        """An input interpolated into `run:` is spliced into the script before it runs."""
        for job in backfill["jobs"].values():
            assert "${{" not in _script(job)
            assert "inputs.tag" not in _script(job)

    def test_it_builds_with_the_backfill_script(self, backfill: dict[Any, Any]):
        job = backfill["jobs"]["build"]
        assert "scripts/backfill_site.py" in _script(job)
        (checkout,) = [s for s in job["steps"] if "checkout@" in str(s.get("uses", ""))]
        assert checkout["with"]["fetch-depth"] == 0
        assert checkout["with"]["persist-credentials"] is False

    def test_it_never_replaces_an_attached_site(self, backfill: dict[Any, Any]):
        script = _script(backfill["jobs"]["attach"])
        assert "gh release upload" in script
        assert "--clobber" not in script
        assert backfill["jobs"]["attach"]["needs"] == "build"


# ---------------------------------------------------------------- which event runs what

NOT_ON_PUSH = "github.event_name != 'push'"
#: The condition of a job that reads what the jobs it needs came to: it runs even when one
#: failed or was cancelled, so it is never skipped, which would read as success.
ALWAYS_BUT_ON_PUSH = "${{ always() && github.event_name != 'push' }}"


def _runs_on(job: dict[Any, Any], event: str) -> bool:
    """A job's `if`, which in these workflows asks only which event it is, or is not."""
    condition = job.get("if")
    if condition is None:
        return True
    if condition == ALWAYS_BUT_ON_PUSH:
        condition = NOT_ON_PUSH
    wanted = [
        re.fullmatch(r"github\.event_name == '(\w+)'", part) for part in condition.split(" || ")
    ]
    if all(wanted):
        return event in {part[1] for part in wanted if part}
    match = re.fullmatch(r"github\.event_name != '(\w+)'", condition)
    assert match, f"a condition this test cannot read: {condition}"
    return match[1] != event


def _excluded(value: str, event: str) -> str:
    """The leg a `matrix.exclude` entry drops on `event`, or `none`."""
    match = re.fullmatch(
        r"\$\{\{ github\.event_name == '(\w+)' && '([\w.]+)' \|\| 'none' \}\}", value
    )
    assert match, f"an exclusion this test cannot read: {value}"
    return match[2] if match[1] == event else "none"


def _names(job_id: str, job: dict[Any, Any], event: str) -> list[str]:
    """The check names a job reports on `event`: none when skipped, one for each leg.

    A matrix job skipped by its `if` never expands, so not one of its names arrives.
    """
    if not _runs_on(job, event):
        return []
    name = job.get("name", job_id)
    matrix = dict(job.get("strategy", {}).get("matrix", {}))
    if not matrix:
        return [name]
    # `include` is applied after `exclude`, so it would bring a dropped leg back.
    assert "include" not in matrix, job_id
    exclusions = matrix.pop("exclude", [])
    ((key, values),) = matrix.items()
    dropped = {_excluded(entry[key], event) for entry in exclusions}
    return [
        name.replace(f"${{{{ matrix.{key} }}}}", str(value))
        for value in values
        if str(value) not in dropped
    ]


def _checks(workflow: str, event: str) -> list[str]:
    jobs = _load(workflow)["jobs"]
    return [name for job_id, job in jobs.items() for name in _names(job_id, job, event)]


@pytest.fixture(scope="module")
def required_checks() -> set[str]:
    """The names the ruleset waits for, which no test can read from GitHub.

    `scripts/prepush.py` lists those a step replays or explains; `Package` is required too.
    """
    path = WORKFLOWS.parents[1] / "scripts" / "prepush.py"
    spec = importlib.util.spec_from_file_location("prepush", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["prepush"] = module
    spec.loader.exec_module(module)
    return {*module.REQUIRED, "Package"}


class TestEachCommitIsTestedOnce:
    """The pull request runs every job; then each runs in the merge queue or on main.

    The queue's commit is the one that reaches `main`, so running a job on both repeats
    what that exact commit has just passed.
    """

    def test_no_required_check_can_be_skipped_before_a_merge(self, required_checks: set[str]):
        """A job skipped by `if` reports success, even a required one: it would fail open.

        So a job behind a required check has no `needs`, whose failure would skip it, and
        no condition but the one that leaves the push to main out. The one exception needs
        jobs and runs `always()`, and fails unless they succeeded (`TestWindowsInTwo`).
        """
        for workflow in ("ci.yml", "dependency-review.yml"):
            for job_id, job in _load(workflow)["jobs"].items():
                if required_checks & set(_names(job_id, job, "pull_request")):
                    if "needs" in job:
                        assert (job_id, job["if"]) == ("windows-result", ALWAYS_BUT_ON_PUSH)
                    else:
                        assert job.get("if", NOT_ON_PUSH) == NOT_ON_PUSH, job_id

    @pytest.mark.parametrize("event", ["pull_request", "merge_group"])
    def test_every_required_check_is_reported_before_a_merge(
        self, required_checks: set[str], event: str
    ):
        """A name that never arrives holds the queue until it times out."""
        reported = {
            name
            for workflow in ("ci.yml", "dependency-review.yml")
            for name in _checks(workflow, event)
        }
        assert required_checks - reported == set()

    def test_the_test_matrix_drops_the_legs_each_event_leaves_out(self):
        job = _load("ci.yml")["jobs"]["check"]
        # A job-level `if` cannot read `matrix`, and would stop the names expanding.
        assert "if" not in job
        legs = {
            event: [name.split("Python ")[1].rstrip(")") for name in _names("check", job, event)]
            for event in ("pull_request", "workflow_dispatch", "merge_group", "push")
        }
        assert legs == {
            "pull_request": ["3.12", "3.13", "3.14"],
            "workflow_dispatch": ["3.12", "3.13", "3.14"],
            "merge_group": ["3.12", "3.14"],
            "push": ["3.13"],
        }

    def test_every_job_runs_on_a_pull_request_and_then_in_one_place(self):
        everything = _checks("ci.yml", "pull_request")
        assert len({*everything}) == len(everything)

        # The job that only fills the cache tests nothing, so it is no part of the count.
        def tests_on(event: str) -> list[str]:
            return [n for n in _checks("ci.yml", event) if not n.startswith("Dependency cache")]

        assert tests_on("workflow_dispatch") == everything
        assert sorted(tests_on("merge_group") + tests_on("push")) == sorted(everything)

    def test_a_push_to_main_keeps_its_run(self):
        """Nothing else runs what the queue leaves out, so a later merge must not cancel it.

        A push has a group of its own commit: nothing replaces it, running or waiting, and
        it is in no group a run by hand is in, so it cancels no full check of `main`.
        """
        assert _load("ci.yml")["concurrency"] == {
            "group": "${{ github.workflow }}-"
            "${{ github.event_name == 'push' && github.sha || github.ref }}",
            "cancel-in-progress": True,
        }

    def test_the_gallery_findings_still_reach_code_scanning_from_main(self):
        assert "Gallery diagnostics" in _checks("ci.yml", "push")

    def test_ci_still_answers_the_four_events(self):
        triggers = _triggers(_load("ci.yml"))
        assert set(triggers) == {"push", "pull_request", "merge_group", "workflow_dispatch"}
        assert triggers["push"]["branches"] == ["main"]

    def test_the_playground_runs_in_the_queue_only_if_it_is_required(
        self, required_checks: set[str]
    ):
        """A required check must run there; any other would only hold the queue up."""
        triggers = _triggers(_load("playground-e2e.yml"))
        assert ("merge_group" in triggers) == ("Playground end to end" in required_checks)


# ---------------------------------------------------------------- the uv cache

#: The one job that saves a uv cache, and the key suffix it shares with its readers.
CACHE_JOB = ("ci.yml", "cache")
CACHE_SUFFIX = "locked"

#: The inputs of `setup-uv` that change the cache key: a reader has the writer's, or misses.
KEY_INPUTS = (
    "cache-suffix",
    "cache-dependency-glob",
    "cache-python",
    "prune-cache",
    "python-version",
)


def _uv_jobs() -> list[tuple[str, str, dict[Any, Any], dict[str, Any]]]:
    """(workflow, job id, job, the `with` of its `setup-uv` step) for every such step."""
    return [
        (path.name, job_id, job, step.get("with", {}))
        for path in sorted(WORKFLOWS.glob("*.yml"))
        for job_id, job in _load(path.name)["jobs"].items()
        for step in job.get("steps", [])
        if str(step.get("uses", "")).startswith("astral-sh/setup-uv@")
    ]


def _installs_from_the_lock(job: dict[Any, Any]) -> bool:
    return any("uv sync" in str(step.get("run", "")) for step in job.get("steps", []))


def _cache_job() -> dict[Any, Any]:
    return _load(CACHE_JOB[0])["jobs"][CACHE_JOB[1]]


def test_only_the_cache_job_saves_a_uv_cache():
    """A cache is never saved over once it exists, so whoever saves first decides it.

    A job that installs less would leave every later job to download the rest, on every
    run until the lock file changes.
    """
    saving = {
        (workflow, job_id)
        for workflow, job_id, _, inputs in _uv_jobs()
        # A step with no cache at all saves none.
        if inputs.get("save-cache") is not False and inputs.get("enable-cache") is not False
    }
    assert saving == {CACHE_JOB}


#: The workflows whose output is published: the package and the site. They read no shared
#: cache, so that nothing another run wrote reaches what they build.
PUBLISHED_FROM = ("pages.yml", "release.yml", "site-backfill.yml", "testpypi.yml")


def test_what_publishes_reads_no_cache():
    found = {workflow for workflow, _, _, _ in _uv_jobs()}
    assert found >= {*PUBLISHED_FROM}
    for workflow, job_id, _, inputs in _uv_jobs():
        if workflow not in PUBLISHED_FROM:
            continue
        # `auto` is off on a tag push; the other workflows run on events it caches for.
        expected = "auto" if workflow == "release.yml" else False
        assert inputs.get("enable-cache") == expected, (workflow, job_id)
        assert "cache-suffix" not in inputs, (workflow, job_id)


def test_only_a_tag_starts_a_release():
    """What makes `enable-cache: auto` mean off in release.yml."""
    triggers = _triggers(_load("release.yml"))
    assert triggers == {"push": {"tags": ["v*"]}}


def test_every_job_that_installs_from_the_lock_reads_the_key_the_cache_job_writes():
    """Every one but those that publish, which read no cache at all."""
    readers = [
        found
        for found in _uv_jobs()
        if _installs_from_the_lock(found[2]) and found[0] not in PUBLISHED_FROM
    ]
    assert CACHE_JOB in {(workflow, job_id) for workflow, job_id, _, _ in readers}
    for workflow, job_id, _, inputs in readers:
        key = {name: inputs[name] for name in KEY_INPUTS if name in inputs}
        assert key == {"cache-suffix": CACHE_SUFFIX}, (workflow, job_id)
        assert inputs.get("enable-cache") is True, (workflow, job_id)


def test_the_cache_job_installs_what_every_job_of_ci_needs():
    job = _cache_job()
    jobs = _load("ci.yml")["jobs"]
    systems = {other["runs-on"] for other in jobs.values() if _installs_from_the_lock(other)}
    assert set(job["strategy"]["matrix"]["os"]) == systems - {"${{ matrix.os }}"}

    default = (WORKFLOWS.parents[1] / ".python-version").read_text(encoding="utf-8").strip()
    pythons = re.fullmatch(
        r"\$\{\{ matrix\.os == 'windows-latest' && '([\d. ]+)' \|\| '([\d. ]+)' \}\}",
        job["env"]["PYTHONS"],
    )
    assert pythons
    assert pythons[1].split() == [default]
    # One cache holds the wheels of every interpreter the test matrix runs.
    assert set(pythons[2].split()) == {default, *jobs["check"]["strategy"]["matrix"]["python"]}

    setup, sync = job["steps"][-2:]
    assert setup["id"] == "uv"
    assert sync["if"] == "steps.uv.outputs.cache-hit != 'true'"
    assert sync["shell"] == "bash"
    assert (
        'uv sync --frozen --all-groups --all-extras --no-group fuzz --python "$python"'
        in sync["run"]
    )


def test_the_cache_job_tests_nothing_and_holds_nothing_up(required_checks: set[str]):
    job = _cache_job()
    events = ("pull_request", "merge_group", "push", "workflow_dispatch")
    assert [event for event in events if _runs_on(job, event)] == ["push", "workflow_dispatch"]
    assert not required_checks & set(_names("cache", job, "push"))
    assert "needs" not in job
    for other in _load("ci.yml")["jobs"].values():
        assert "cache" not in [*[other.get("needs")], *other.get("needs", [])]
    assert not any("pytest" in str(step.get("run", "")) for step in job["steps"])


# ---------------------------------------------------------------- Windows in two


class TestWindowsInTwo:
    """Whole, the suite on Windows was cut at 30 minutes with every test passing.

    Two jobs run a half each (`tests/halves.py`), and one of the old name, which the ruleset
    requires, succeeds only when both did.
    """

    @pytest.fixture
    def jobs(self) -> dict[str, Any]:
        return _load("ci.yml")["jobs"]

    def test_two_jobs_run_the_two_halves(self, jobs: dict[str, Any]):
        halves = jobs["windows"]
        assert halves["strategy"] == {"fail-fast": False, "matrix": {"half": [1, 2]}}
        assert halves["runs-on"] == "windows-latest"
        assert halves["timeout-minutes"] == 30
        assert _names("windows", halves, "pull_request") == [
            "Tests on Windows (half 1 of 2)",
            "Tests on Windows (half 2 of 2)",
        ]

    def test_the_required_name_waits_for_both(self, jobs: dict[str, Any]):
        result = jobs["windows-result"]
        assert result["name"] == "Tests on Windows"
        assert result["needs"] == "windows"
        assert result["if"] == ALWAYS_BUT_ON_PUSH
        assert "continue-on-error" not in result
        (step,) = result["steps"]
        assert "if" not in step
        assert step["env"] == {"HALVES": "${{ needs.windows.result }}"}

    @pytest.mark.skipif(find_bash() is None, reason="needs a bash to run the step's script")
    @pytest.mark.parametrize(
        ("halves", "passes"),
        [
            ("success", True),
            ("failure", False),
            ("cancelled", False),
            ("skipped", False),
            ("", False),
        ],
    )
    def test_only_two_successes_pass_it(self, jobs: dict[str, Any], halves: str, passes: bool):
        """`needs.windows.result` is `success` only when every job of the matrix succeeded."""
        bash = find_bash()
        assert bash is not None
        (step,) = jobs["windows-result"]["steps"]
        ran = subprocess.run(  # noqa: S603 -- the workflow's own script
            [bash, "-e", "-c", step["run"]],
            env={**os.environ, "HALVES": halves},
            capture_output=True,
            check=False,
        )
        assert (ran.returncode == 0) is passes


# ---------------------------------------------------------------- downloads

#: Seconds of silence uv accepts in a download before it starts again. Its default, 30, ran
#: out four times in a row in a merge queue run, which dropped the pull request. It tries
#: four times, so a connection that stays silent costs a job four minutes, within the ten
#: the shortest of them has.
UV_HTTP_TIMEOUT = "60"

#: The workflows that install uv, and so download through it.
UV_WORKFLOWS = tuple(
    path.name
    for path in sorted(WORKFLOWS.glob("*.yml"))
    if "astral-sh/setup-uv@" in path.read_text(encoding="utf-8")
)


def _commands(workflow: str) -> list[str]:
    return [
        line.strip()
        for job in _load(workflow)["jobs"].values()
        for step in job.get("steps", [])
        for line in str(step.get("run", "")).splitlines()
    ]


@pytest.mark.parametrize("workflow", UV_WORKFLOWS)
def test_every_workflow_that_installs_uv_waits_out_a_slow_download(workflow: str):
    loaded = _load(workflow)
    assert loaded.get("env", {}).get("UV_HTTP_TIMEOUT") == UV_HTTP_TIMEOUT
    # One value for the whole workflow: a job or a step does not shorten it.
    for job in loaded["jobs"].values():
        for scope in (job, *job.get("steps", [])):
            assert "UV_HTTP_TIMEOUT" not in scope.get("env", {})


def test_the_workflows_that_install_uv_are_found():
    assert {"ci.yml", "release.yml", "windows.yml"} <= set(UV_WORKFLOWS)


def test_only_the_weekly_fuzzing_downloads_atheris():
    """A 35 MB wheel that nothing else imports: the other jobs leave its group out."""
    installing = set()
    for workflow in UV_WORKFLOWS:
        for command in _commands(workflow):
            if "--all-groups" in command:
                assert "--no-group fuzz" in command, (workflow, command)
            if "--group fuzz" in command.replace("--no-group fuzz", ""):
                installing.add(workflow)
    assert installing == {"fuzz-weekly.yml"}


def test_every_python_the_package_claims_is_tested():
    """PyPI shows the classifiers as a promise; each version in them gets a CI job."""
    pyproject = (WORKFLOWS.parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    claimed = re.findall(r'"Programming Language :: Python :: (3\.\d+)"', pyproject)
    tested = _load("ci.yml")["jobs"]["check"]["strategy"]["matrix"]["python"]
    assert claimed
    assert tested == claimed


def test_coverage_is_measured_on_the_newest_python_only():
    """The 90% branch gate is one number, and one leg is enough to hold the suite to it.

    Before 3.14, coverage cannot use `sys.monitoring` for branches and falls back to its
    tracer: the tests took 11 to 14 minutes on 3.12, against 4 to 7 on 3.14, and 3.12 is a
    required check. The older legs keep everything else -- doctests, the documentation
    examples, the strict options -- and drop only the measurement.
    """
    job = _load("ci.yml")["jobs"]["check"]
    pythons = job["strategy"]["matrix"]["python"]
    newest = max(pythons, key=lambda version: tuple(map(int, version.split("."))))
    runs = [str(step.get("run", "")) for step in job["steps"]]
    assert f"uv run pytest ${{{{ matrix.python != '{newest}' && '--no-cov' || '' }}}}" in runs

    windows = [str(step.get("run", "")) for step in _load("ci.yml")["jobs"]["windows"]["steps"]]
    assert "uv run pytest --no-cov --half ${{ matrix.half }}/2" in windows


def test_every_pull_request_checks_the_docs_say_their_version():
    """The switcher, the banner and canonical links rest on settings a build carries."""
    steps = _load("ci.yml")["jobs"]["docs"]["steps"]
    script = "\n".join(str(step.get("run", "")) for step in steps)
    assert "scripts/site_versions.py check docs/_build/html" in script
    assert script.index("sphinx-build") < script.index("site_versions.py check")


def test_the_smoke_test_runs_outside_the_checkout():
    """`import scenet` succeeding in the repository root proves nothing."""
    text = (Path(__file__).resolve().parents[1] / "scripts" / "smoke_wheel.py").read_text(
        encoding="utf-8"
    )
    assert "py.typed" in text
    assert "__version__" in text


def _text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


class TestCodeQL:
    """The Python, the TypeScript and the workflows themselves, analysed by CodeQL."""

    @pytest.fixture(scope="class")
    @classmethod
    def codeql(cls) -> dict[Any, Any]:
        return _load("codeql.yml")

    def test_it_runs_on_pull_requests_on_main_and_every_week(self, codeql: dict[Any, Any]):
        """Weekly too, because new queries find old code: nothing has to change for that."""
        triggers = _triggers(codeql)
        assert "pull_request" in triggers
        assert triggers["push"] == {"branches": ["main"]}
        assert [entry["cron"] for entry in triggers["schedule"]]

    def test_it_covers_python_and_typescript(self, codeql: dict[Any, Any]):
        matrix = codeql["jobs"]["analyze"]["strategy"]["matrix"]["include"]
        assert {"python", "javascript-typescript"} <= {entry["language"] for entry in matrix}

    def test_only_the_analysis_can_write_to_code_scanning(self, codeql: dict[Any, Any]):
        assert codeql["permissions"] == {"contents": "read"}
        writers = [
            name
            for name, job in codeql["jobs"].items()
            if (job.get("permissions") or {}).get("security-events") == "write"
        ]
        assert writers == ["analyze"]
        # The one other write is the scheduled run's report, held to issues alone by
        # tests/test_scheduled_runs.py.
        assert codeql["jobs"]["report"]["permissions"] == {"issues": "write"}
        # `actions: read` is for private repositories only; this one is public.
        assert codeql["jobs"]["analyze"]["permissions"] == {
            "contents": "read",
            "security-events": "write",
        }

    def test_it_is_the_codeql_action_the_gallery_uploads_with(self):
        """One pin for the whole action, so Dependabot moves it in one pull request."""
        pins = set(
            re.findall(
                r"github/codeql-action/[\w-]+@([0-9a-f]{40})", _text("ci.yml") + _text("codeql.yml")
            )
        )
        assert len(pins) == 1


class TestDependencyReview:
    """A pull request adding a known high or critical vulnerability fails before it merges."""

    @pytest.fixture(scope="class")
    @classmethod
    def review(cls) -> dict[Any, Any]:
        return _load("dependency-review.yml")

    @pytest.fixture(scope="class")
    @classmethod
    def step(cls, review: dict[Any, Any]) -> dict[Any, Any]:
        (step,) = [
            s
            for job in review["jobs"].values()
            for s in job["steps"]
            if str(s.get("uses", "")).startswith("actions/dependency-review-action@")
        ]
        return step

    def test_it_reviews_pull_requests_and_the_merge_queue(self, review: dict[Any, Any]):
        """The queue too, if one returns: a required check it never ran would stall it."""
        assert set(_triggers(review)) == {"pull_request", "merge_group"}

    def test_a_fork_can_run_it(self, review: dict[Any, Any]):
        """Read-only and secret-free, so a fork's pull request is reviewed like any other."""
        assert review["permissions"] == {"contents": "read"}
        for job in review["jobs"].values():
            assert "permissions" not in job
        assert "secrets." not in _text("dependency-review.yml")

    def test_high_and_critical_fail_it(self, step: dict[Any, Any]):
        assert step["with"]["fail-on-severity"] == "high"

    def test_development_dependencies_count(self, step: dict[Any, Any]):
        """They run in CI, with a token in reach; the default would ignore them."""
        scopes = {scope.strip() for scope in step["with"]["fail-on-scopes"].split(",")}
        assert {"runtime", "development", "unknown"} <= scopes

    def test_it_never_comments(self, step: dict[Any, Any]):
        """Commenting needs `pull-requests: write`, which a fork's token does not carry."""
        assert step["with"]["comment-summary-in-pr"] == "never"

    def test_the_queue_compares_the_commit_it_queued(self, step: dict[Any, Any]):
        assert "merge_group.base_sha" in step["with"]["base-ref"]
        assert "merge_group.head_sha" in step["with"]["head-ref"]


UBUNTU = "ubuntu-26.04"


def test_every_linux_job_runs_on_the_one_pinned_image():
    """`ubuntu-latest` moves between images over weeks, so a build can land on either.

    Moving to a newer Ubuntu is a decision made here, in this one constant and the files
    it names, after the workflows have passed on it -- not something that happens to the
    next release.
    """
    runners = {
        path.name: {
            str(job["runs-on"])
            for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values()
            if str(job.get("runs-on", "")).startswith("ubuntu-")
        }
        for path in WORKFLOWS.glob("*.yml")
    }
    assert {name: images for name, images in runners.items() if images - {UBUNTU}} == {}


class TestThePullRequestRunsOneLeg:
    """A pull request that changes the mutation workflow runs it, to see it work (#345).

    Every leg would hold the runners for hours, again on every push. One leg, with a
    threshold, goes through every step a scheduled leg does.
    """

    def test_its_plan_names_one_leg_on_a_pull_request(self):
        (step,) = [
            step
            for step in _load("mutation.yml")["jobs"]["legs"]["steps"]
            if step.get("id") == "plan"
        ]
        assert step["env"]["LEGS"] == (
            "${{ github.event_name == 'pull_request' && 'emit/other' || inputs.legs }}"
        )

    def test_a_new_push_replaces_the_last_run(self):
        concurrency = _load("mutation.yml")["concurrency"]
        assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


def test_a_leg_runs_from_nothing():
    """mutmut re-tests only functions whose code changed, so a kept `mutants/` keeps a
    survivor a new test now kills, and the weekly list drifts from the truth (#345)."""
    job = _load("mutation.yml")["jobs"]["mutmut"]
    cached = [
        step
        for step in job["steps"]
        if str(step.get("uses", "")).startswith("actions/cache@")
        and "mutants" in str(step.get("with", {}).get("path", ""))
    ]
    assert cached == []


@pytest.fixture(scope="module")
def on_demand() -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / "windows.yml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def required() -> dict[Any, Any]:
    return yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))["jobs"]["windows"]


class TestWindowsOnDemand:
    """`windows.yml` asks the Windows question of a branch that has no pull request yet."""

    def test_it_is_run_by_hand_only(self, on_demand: dict[Any, Any]):
        assert set(_triggers(on_demand)) == {"workflow_dispatch"}

    def test_it_takes_the_tests_and_more_arguments(self, on_demand: dict[Any, Any]):
        inputs = _triggers(on_demand)["workflow_dispatch"]["inputs"]
        assert set(inputs) == {"tests", "extra_args", "runner"}
        assert all(
            not field.get("required") and field["default"] == ""
            for name, field in inputs.items()
            if name != "runner"
        )

    def test_the_runner_is_a_choice_that_defaults_to_the_required_one(
        self, on_demand: dict[Any, Any], required: dict[Any, Any]
    ):
        """x86 stays the verdict; Windows on ARM is asked for, never required or run by CI."""
        runner = _triggers(on_demand)["workflow_dispatch"]["inputs"]["runner"]
        assert runner["type"] == "choice"
        assert runner["default"] == required["runs-on"]
        assert runner["options"] == [required["runs-on"], "windows-11-arm"]
        (job,) = on_demand["jobs"].values()
        assert job["runs-on"] == "${{ inputs.runner }}"
        assert "windows-11-arm" not in (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")

    def test_it_never_satisfies_the_required_check(self, on_demand: dict[Any, Any]):
        """A job of the same name would report the context the ruleset waits for."""
        (job,) = on_demand["jobs"].values()
        assert job["name"].startswith("Windows on demand")
        assert job["name"] != "Tests on Windows"
        assert on_demand["name"] != "CI"

    def test_it_reads_and_writes_nothing_else(self, on_demand: dict[Any, Any]):
        assert on_demand["permissions"] == {"contents": "read"}

    def test_it_sets_up_as_the_required_job_does(
        self, on_demand: dict[Any, Any], required: dict[Any, Any]
    ):
        (job,) = on_demand["jobs"].values()
        assert job["timeout-minutes"] == required["timeout-minutes"]
        assert [step.get("uses") for step in job["steps"][:2]] == [
            step.get("uses") for step in required["steps"][:2]
        ]
        assert [step.get("with") for step in job["steps"][:2]] == [
            step.get("with") for step in required["steps"][:2]
        ]
        assert job["steps"][2:-1] == required["steps"][2:-1]

    def test_it_runs_the_required_job_s_tests(
        self, on_demand: dict[Any, Any], required: dict[Any, Any]
    ):
        """The whole suite here, so the command of a half without its `--half`."""
        (job,) = on_demand["jobs"].values()
        command = required["steps"][-1]["run"].removesuffix(" --half ${{ matrix.half }}/2")
        assert command == "uv run pytest --no-cov"
        assert command in job["steps"][-1]["run"]

    def test_the_whole_suite_runs_in_the_two_halves(self, on_demand: dict[Any, Any]):
        """In one job it meets the limit that cut the required one; named tests run once."""
        (job,) = on_demand["jobs"].values()
        assert job["strategy"] == {
            "fail-fast": False,
            "matrix": {"half": "${{ fromJSON(inputs.tests == '' && '[1, 2]' || '[0]') }}"},
        }
        assert job["name"] == (
            "Windows on demand (${{ inputs.runner }}"
            "${{ matrix.half && format(', half {0} of 2', matrix.half) || '' }})"
        )
        assert job["steps"][-1]["env"]["EXTRA_ARGS"] == (
            "${{ matrix.half && format('--half {0}/2', matrix.half) || '' }} "
            "${{ inputs.extra_args }}"
        )

    def test_the_inputs_never_reach_a_shell_as_code(self, on_demand: dict[Any, Any]):
        (job,) = on_demand["jobs"].values()
        for step in job["steps"]:
            assert "inputs." not in step.get("run", "")
        assert {"TESTS", "EXTRA_ARGS"} <= set(job["steps"][-1]["env"])


@pytest.fixture(scope="module")
def macos() -> dict[Any, Any]:
    return _load("macos.yml")


class TestMacOSOnDemand:
    """`macos.yml` asks the macOS question of a branch; it is never a check anybody waits for."""

    def test_it_is_run_by_hand_only(self, macos: dict[Any, Any]):
        assert set(_triggers(macos)) == {"workflow_dispatch"}

    def test_it_takes_the_tests_and_more_arguments(self, macos: dict[Any, Any]):
        inputs = _triggers(macos)["workflow_dispatch"]["inputs"]
        assert set(inputs) == {"tests", "extra_args", "runner"}
        for name in ("tests", "extra_args"):
            assert not inputs[name].get("required")
            assert inputs[name]["default"] == ""
            assert inputs[name]["type"] == "string"

    def test_the_runners_are_the_documented_labels(self, macos: dict[Any, Any]):
        """Apple Silicon by default, Intel second; both free for a public repository.

        Labels as GitHub's runner reference lists them (checked 2026-12-06): `macos-latest` is
        arm64, `macos-26-intel` is x64. No `-large` or `-xlarge` label: those are billed.
        """
        runner = _triggers(macos)["workflow_dispatch"]["inputs"]["runner"]
        assert runner["type"] == "choice"
        assert runner["default"] == "macos-latest"
        assert runner["options"] == ["macos-latest", "macos-26-intel"]
        (job,) = macos["jobs"].values()
        assert job["runs-on"] == "${{ inputs.runner }}"

    def test_it_is_neither_required_nor_part_of_ci(self, macos: dict[Any, Any]):
        ci = _load("ci.yml")
        assert macos["name"] != ci["name"]
        assert "macos" not in (WORKFLOWS / "ci.yml").read_text(encoding="utf-8").lower()
        (job,) = macos["jobs"].values()
        for key, other in ci["jobs"].items():
            assert job["name"] != other.get("name", key)
        assert job["name"].startswith("macOS on demand")

    def test_it_reads_and_writes_nothing_else(self, macos: dict[Any, Any]):
        assert macos["permissions"] == {"contents": "read"}

    def test_it_has_a_time_limit(self, macos: dict[Any, Any]):
        (job,) = macos["jobs"].values()
        assert job["timeout-minutes"] == _load("windows.yml")["jobs"]["windows"]["timeout-minutes"]

    def test_it_sets_up_and_runs_as_the_windows_run_does(self, macos: dict[Any, Any]):
        """Same pins, same steps, same pytest line: only the machine differs."""
        (job,) = macos["jobs"].values()
        windows = _load("windows.yml")["jobs"]["windows"]
        assert job["steps"][:-1] == windows["steps"][:-1]
        assert windows["steps"][-1]["run"] in job["steps"][-1]["run"]

    def test_the_inputs_never_reach_a_shell_as_code(self, macos: dict[Any, Any]):
        (job,) = macos["jobs"].values()
        for step in job["steps"]:
            assert "inputs." not in step.get("run", "")
        assert {"TESTS", "EXTRA_ARGS"} <= set(job["steps"][-1]["env"])
