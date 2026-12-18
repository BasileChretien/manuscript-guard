"""The template a new paper's repository starts from: the copy in template/, written by
tools/template.py from what `init --github-actions` writes, the version a release puts into
it, and the workflow that pushes it to the template repository at each release
(.github/workflows/template.yml), which runs only on GitHub and is held here by its shape."""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from manuscript_guard import __version__
from manuscript_guard.cli import main
from manuscript_guard.github_workflow import WORKFLOW, github_workflow

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "template.py"
WORKFLOWS = REPO / ".github" / "workflows"
PUSHES = WORKFLOWS / "template.yml"
PUBLISH = WORKFLOWS / "publish.yml"
HOOKS = REPO / ".pre-commit-hooks.yaml"
DOCS = REPO / "docs" / "github-actions.md"
#: The template repository, as the workflow pushes to it and the README names it.
TARGET = "BasileChretien/manuscript-guard-template"
#: A version as a release gives one, and as the package has none.
RELEASE = "0.2.999999"
#: GitHub's SSH host key, as https://api.github.com/meta listed it on 2026-12-17.
GITHUB_HOST_KEY = (
    "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
)

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")


def _load_tool():
    spec = importlib.util.spec_from_file_location("template_tool", TOOL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _load_tool()


@pytest.fixture(scope="module")
def generated(tool) -> dict[str, str]:
    return tool.generated()


def _release(*args: str) -> subprocess.CompletedProcess:
    """tools/template.py run as the workflow runs it, isolated, and without the site
    packages, so that the package and PyYAML cannot be imported."""
    return subprocess.run([sys.executable, "-I", "-S", str(TOOL), *args],
                          capture_output=True, text=True, timeout=60, check=False)  # fmt: skip


# ------------------------------------------------------------------------ the template


def test_the_committed_template_is_what_the_tool_writes(tool, generated) -> None:
    said = tool.differences(tool.TEMPLATE, generated)
    assert said == [], "run `python tools/template.py` and commit template/: " + "; ".join(said)


def test_a_difference_is_named_by_its_file(tool, generated, tmp_path: Path) -> None:
    """The comparison above says which file is missing, extra or changed, and fails for each."""
    tool.write(tmp_path, generated)
    assert tool.differences(tmp_path, generated) == []
    (tmp_path / "paper.yaml").write_text("stage: drafting\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").unlink()
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "model.py").write_text("", encoding="utf-8")
    assert tool.differences(tmp_path, generated) == [
        "AGENTS.md: missing",
        "analysis/model.py: not written by tools/template.py",
        "paper.yaml: differs",
    ]
    # Written again, the folder holds the template and nothing else.
    tool.write(tmp_path, generated)
    assert tool.differences(tmp_path, generated) == []
    assert not (tmp_path / "analysis").exists()


def test_the_template_is_what_init_writes_and_two_files_more(generated, tmp_path: Path) -> None:
    """Every file `init --github-actions` writes, as git commits it (an empty folder is not
    committed), the workflow with the version as a release writes it, the README with its
    section on starting, and the pre-commit configuration."""
    root = tmp_path / "paper"
    (root / ".git").mkdir(parents=True)
    assert main(["init", str(root), "--github-actions"]) == 0
    written = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
               for path in root.rglob("*")
               if path.is_file() and ".git" not in path.parts}  # fmt: skip
    assert set(generated) == set(written) | {".pre-commit-config.yaml"}
    workflow = WORKFLOW.as_posix()
    assert written[workflow] == github_workflow(__version__, ".")
    assert generated[workflow] == github_workflow("X.Y.Z", ".")
    assert generated["README.md"].startswith(written["README.md"])
    for name in set(written) - {workflow, "README.md"}:
        assert generated[name] == written[name], name


def test_the_version_is_written_only_as_the_placeholder(generated) -> None:
    """So that template/ changes when `init` does, and not at each release."""
    assert not [name for name, text in generated.items() if __version__ in text]
    holding = {name for name, text in generated.items() if "X.Y.Z" in text}
    assert holding == {WORKFLOW.as_posix(), ".pre-commit-config.yaml", "README.md"}


def test_a_release_puts_its_version_where_the_placeholder_is(tool, generated, tmp_path) -> None:
    out = tmp_path / "out"
    ran = _release("--release", RELEASE, str(out))
    assert ran.returncode == 0, ran.stderr
    released = tool.read(out)
    assert released == tool.with_version(generated, RELEASE)
    assert released[WORKFLOW.as_posix()] == github_workflow(RELEASE, ".")
    config = yaml.safe_load(released[".pre-commit-config.yaml"])
    assert config["repos"][0]["rev"] == f"v{RELEASE}"
    assert not [name for name, text in released.items() if "X.Y.Z" in text]


@pytest.mark.parametrize("version", ["", "1.0", "v0.2.1", "0.2.1 ", "0.2.1\n", "0.2.1;rm -rf",
                                     "0.2.1-rc1", "X.Y.Z", "../0.2.1",
                                     "\u0661.\u0662.\u0663"])  # fmt: skip
def test_a_release_refuses_what_is_not_a_version(version: str, tmp_path: Path) -> None:
    out = tmp_path / "out"
    ran = _release("--release", version, str(out))
    assert ran.returncode != 0
    assert not out.exists() or not any(out.iterdir())


def test_a_release_writes_only_into_an_empty_folder(tmp_path: Path) -> None:
    (tmp_path / "kept.txt").write_text("", encoding="utf-8")
    ran = _release("--release", RELEASE, str(tmp_path))
    assert ran.returncode != 0 and "not an empty folder" in ran.stderr
    assert [path.name for path in tmp_path.iterdir()] == ["kept.txt"]


def _paper(tool, generated, tmp_path: Path) -> Path:
    """A paper's repository as "Use this template" makes it, at the version installed here."""
    root = tmp_path / "paper"
    tool.write(root, tool.with_version(generated, __version__))
    (root / ".git").mkdir()
    return root


def test_a_paper_made_from_the_template_passes_check(tool, generated, tmp_path: Path) -> None:
    """GitHub runs the workflow on the commit a repository made from a template starts with,
    and a paper's first run is its first sight of the checks."""
    assert main(["check", str(_paper(tool, generated, tmp_path))]) == 0


@needs_pandoc
def test_a_paper_made_from_the_template_builds(tool, generated, tmp_path: Path) -> None:
    """The workflow builds where check passed, as the action does, offline."""
    root = _paper(tool, generated, tmp_path)
    assert main(["build", "--offline", str(root)]) == 0
    assert (root / "build" / "manuscript.docx").is_file()


def test_the_pre_commit_configuration_runs_this_repository_s_hook(generated) -> None:
    config = yaml.safe_load(generated[".pre-commit-config.yaml"])
    (repo,) = config["repos"]
    assert repo["repo"] == "https://github.com/BasileChretien/manuscript-guard"
    assert repo["rev"] == "vX.Y.Z"
    ids = {hook["id"] for hook in yaml.safe_load(HOOKS.read_text(encoding="utf-8"))}
    assert {hook["id"] for hook in repo["hooks"]} <= ids
    # The lines docs/github-actions.md gives a paper's repository.
    page = DOCS.read_text(encoding="utf-8")
    section = page.split("\n## Before each commit, with pre-commit\n")[1]
    given = re.search(r"```yaml\n(.*?)```", section, flags=re.DOTALL).group(1)
    assert yaml.safe_load(given) == config


def test_pre_commit_reads_the_configuration_as_written(generated, tmp_path: Path) -> None:
    clientlib = pytest.importorskip("pre_commit.clientlib")
    path = tmp_path / ".pre-commit-config.yaml"
    path.write_text(generated[".pre-commit-config.yaml"], encoding="utf-8")
    clientlib.load_config(str(path))


def test_the_readme_leads_to_the_template_and_to_pages_this_repository_has(generated) -> None:
    """The README is read on GitHub, in another repository: each link is a full address, and
    one to a page of this repository's names a page it has."""
    links = re.findall(r"\]\(([^)]+)\)", generated["README.md"])
    assert links and all(link.startswith("https://") for link in links), links
    assert f"https://github.com/{TARGET}" in links
    pages = [link.split("/blob/main/", 1)[1] for link in links if "/blob/main/" in link]
    assert pages and all((REPO / page).is_file() for page in pages), pages


# ------------------------------------------------------------------------ the workflow


def _workflow() -> dict:
    return yaml.safe_load(PUSHES.read_text(encoding="utf-8"))


def test_it_starts_after_a_release_and_asks_after_the_job_that_tags() -> None:
    """Started by name when a run of publish.yml has finished, it goes on where that run's job
    that tags the commit succeeded, found by its name: a name changed in one file and not the
    other would leave every release without its template, and nothing would fail."""
    workflow, publish = _workflow(), yaml.safe_load(PUBLISH.read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as true.
    triggers = workflow[True]
    assert triggers["workflow_run"] == {"workflows": [publish["name"]], "types": ["completed"]}
    assert triggers["workflow_dispatch"]["inputs"]["tag"]["required"] is True
    named = re.search(r'select\(\.name == "([^"]+)"', PUSHES.read_text(encoding="utf-8"))
    assert named.group(1) in {job.get("name") for job in publish["jobs"].values()}


def test_it_runs_in_this_repository_only_and_only_once_turned_on() -> None:
    jobs = _workflow()["jobs"]
    first = " ".join(jobs["which"]["if"].split())
    pyproject = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    here = re.search(r'^Homepage = "https://github\.com/([^"]+)"$', pyproject, re.MULTILINE)
    assert first.startswith(f"github.repository == '{here.group(1)}' "
                            "&& vars.MANUSCRIPT_GUARD_TEMPLATE == 'true' && (")  # fmt: skip
    for condition in ("github.event.workflow_run.conclusion == 'success'",
                      "github.event.workflow_run.event == 'workflow_run'",
                      "github.event.workflow_run.head_repository.full_name == github.repository"):
        assert condition in first  # fmt: skip
    for name, job in jobs.items():
        assert name == "which" or job["needs"] == "which", name


def test_the_key_is_read_by_one_job_which_installs_nothing() -> None:
    """The deploy key can write to the template repository. The job that holds it runs only
    git, ssh and the standard library on the release's own files: nothing of PyPI's, and no
    action but the checkout."""
    workflow = _workflow()
    assert workflow["permissions"] == {}
    holding = [name for name, job in workflow["jobs"].items() if "secrets." in str(job)]
    assert holding == ["push"]
    push = workflow["jobs"]["push"]
    assert push["environment"]["name"] == "template"
    assert push["permissions"] == {"contents": "read"}
    steps = push["steps"]
    assert [step["uses"].split("@")[0] for step in steps if "uses" in step] == ["actions/checkout"]
    assert all(step["with"]["persist-credentials"] is False for step in steps if "uses" in step)
    scripts = [step["run"] for step in steps if "run" in step]
    for word in ("pip", "pip3", "uv", "uvx", "npm", "npx", "curl", "wget"):
        assert not [script for script in scripts if re.search(rf"\b{word}\b", script)], word
    assert scripts[0].startswith("python3 -I -S tools/template.py --release ")
    # Given to the step in its environment, never typed into a command.
    assert not [script for script in scripts if "${{" in script]
    assert [step["env"]["DEPLOY_KEY"] for step in steps if "DEPLOY_KEY" in step.get("env", {})] \
        == ["${{ secrets.TEMPLATE_DEPLOY_KEY }}"]  # fmt: skip


def test_the_push_trusts_github_s_host_key_alone_and_goes_to_the_template() -> None:
    push = _workflow()["jobs"]["push"]
    script = push["steps"][-1]["run"]
    assert f'echo "{GITHUB_HOST_KEY}" > "$known"' in script
    assert "StrictHostKeyChecking=yes" in script and "GlobalKnownHostsFile=/dev/null" in script
    assert push["steps"][-1]["env"]["TARGET"] == TARGET
    assert push["environment"]["url"] == f"https://github.com/{TARGET}"


def test_only_a_release_s_push_waits_its_turn() -> None:
    """GitHub keeps one run waiting in a concurrency group, and a newer one cancels it. Every
    run of publish.yml starts this workflow, most releasing nothing, so a group on the whole
    workflow let one of those cancel a release's push that was waiting (round 1 of #1144).
    On the push job, which no run of publish.yml that releases nothing reaches, a waiting
    push is cancelled when another push joins the group: a later release's writes the newer
    tag, while a run by hand or a re-run of an earlier run's push can write an older one
    (round 2 of #1144, rounds 4 and 5 of #1161)."""
    workflow = _workflow()
    assert "concurrency" not in workflow
    assert "concurrency" not in workflow["jobs"]["which"]
    assert workflow["jobs"]["push"]["concurrency"] == {"group": "template",
                                                       "cancel-in-progress": False}


def test_a_key_ssh_add_cannot_read_is_said_to_be_so() -> None:
    """ssh-add's own message is the only word on a key stored wrong; the step keeps it, and
    names the secret (round 1 of #1144)."""
    script = _workflow()["jobs"]["push"]["steps"][-1]["run"]
    (line,) = [line for line in script.splitlines() if "ssh-add -" in line]
    assert "2>" not in line and line.strip().startswith("if !"), line
    assert "::error::TEMPLATE_DEPLOY_KEY is not a key ssh-add can read" in script


def test_the_template_is_written_from_the_newest_tag_a_limit_known_gaps_names() -> None:
    """A limit (Known gaps, "The template repository is written from the newest `v` tag";
    round 1 of #1144): where the release run tagged, the template is written from the newest
    `v` tag, as pages.yml builds its page. A change to how the tag is chosen updates that
    entry. The job that holds the key runs that tag's `tools/template.py`, as the entry says
    (round 2 of #1144)."""
    text = PUSHES.read_text(encoding="utf-8")
    assert "tag=$(git tag --list 'v*' --sort=-v:refname | head -n 1)" in text
    checkout = _workflow()["jobs"]["push"]["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["ref"] == "${{ needs.which.outputs.tag }}"
    page = (REPO / "docs" / "design" / "known-gaps.md").read_text(encoding="utf-8")
    gaps = page.split("Closed since, and why", 1)[0]
    assert "**The template repository is written from the newest `v` tag**" in gaps


def test_every_action_is_pinned_to_a_commit_with_its_release_named() -> None:
    lines = [line.strip() for line in PUSHES.read_text(encoding="utf-8").splitlines()
             if line.strip().startswith(("uses:", "- uses:"))]  # fmt: skip
    assert lines
    for line in lines:
        assert re.fullmatch(r"(- )?uses: [\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+(\.\d+)*", line), line
