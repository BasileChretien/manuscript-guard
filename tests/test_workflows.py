"""The repository's own workflows (.github/workflows) and the composite actions they run
(.github/actions): every action pinned to a commit with its release beside it, no checkout
keeping the token, each job given only the permissions it needs, and the page deployed only
after a release of this repository. zizmor (https://docs.zizmor.sh) reports the same things;
these tests hold them without it and without a network. CI's `zizmor` job runs it for the
rest of what it reads, and the tests after it hold how that job runs it. The last tests hold
the release's tag, which a deploy key pushes.

The action a paper's workflow runs (action.yml) has rules of its own, held in
tests/test_github_action.py."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((REPO / ".github" / "workflows").glob("*.yml"))
ACTIONS = sorted((REPO / ".github" / "actions").glob("*/action.yml"))
PAGES = REPO / ".github" / "workflows" / "pages.yml"
CI = REPO / ".github" / "workflows" / "ci.yml"

#: `owner/repo[/path]@<commit> # v1.2.3`: the commit, which its owner cannot move, and the
#: release it was read from, which Dependabot moves with it (.github/dependabot.yml).
PINNED = re.compile(r"[\w.-]+/[\w.-]+(?:/[\w.-]+)*@[0-9a-f]{40} # v\d+(?:\.\d+){2}")
USES = re.compile(r"^\s*(?:-\s+)?uses:\s+(?P<ref>.+?)\s*$")


def _workflow(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _unpinned(text: str) -> list[str]:
    """The `uses:` lines that name another repository's action by anything but a commit with
    its release beside it. Read as text, since YAML drops the comment that names the release.
    A local action (`./`) is this repository's own, at the files checked out."""
    found = []
    for line in text.splitlines():
        used = USES.match(line)
        if (
            used
            and not used.group("ref").startswith("./")
            and not PINNED.fullmatch(used.group("ref"))
        ):
            found.append(line.strip())
    return found


def test_the_workflows_and_actions_are_the_ones_these_tests_read() -> None:
    assert {path.name for path in WORKFLOWS} >= {"ci.yml", "pages.yml", "publish.yml"}
    assert "audit-page" in [path.parent.name for path in ACTIONS]


def test_every_action_is_pinned_to_a_commit_with_its_release_beside_it() -> None:
    read = 0
    for path in [*WORKFLOWS, *ACTIONS]:
        text = path.read_text(encoding="utf-8")
        assert _unpinned(text) == [], path.name
        read += sum(1 for line in text.splitlines() if USES.match(line))
    assert read > 40, "the `uses:` lines were not found"


@pytest.mark.parametrize(
    "line",
    [
        "      - uses: actions/checkout@v6",
        "        uses: pypa/gh-action-pypi-publish@release/v1",
        "      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803",
        "      - uses: actions/checkout@d23441a4 # v6.1.0",
        "      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803 # v6",
    ],
    ids=["major tag", "branch", "no release beside it", "short commit", "major release"],
)
def test_an_action_named_any_other_way_is_found(line: str) -> None:
    assert _unpinned(line + "\n") == [line.strip()]


def test_an_action_pinned_or_of_this_repository_is_not_found() -> None:
    commit = "1e03434f9fdf4224c0fdecbfa86c12cc9505979a"
    pinned = f"uses: r-lib/actions/setup-pandoc@{commit} # v2.14.1"
    assert _unpinned(f"      - {pinned}\n        {pinned}\n") == []
    assert _unpinned("      - uses: ./.github/actions/audit-page # zizmor: ignore[x]\n") == []


def test_no_checkout_keeps_the_token() -> None:
    """Nothing here pushes with the token: publish.yml's `release` makes its tag through
    GitHub's API, and stable.yml's push to this repository and template.yml's to the template
    repository go with deploy keys. A token kept in .git/config is one a later step could
    read, or upload with the working folder."""
    checkouts = 0
    for path in WORKFLOWS:
        for name, job in _workflow(path)["jobs"].items():
            for step in job.get("steps", []):
                if step.get("uses", "").startswith("actions/checkout@"):
                    checkouts += 1
                    given = step.get("with", {})
                    assert given.get("persist-credentials") is False, (path.name, name)
    assert checkouts > 0


def test_each_workflow_names_its_permissions_and_four_jobs_alone_write() -> None:
    """A job left without `permissions` has the repository's default, a setting outside these
    files. Every workflow names its own; ci.yml's jobs read the repository and nothing more,
    and the jobs that write are the tag, the upload to PyPI, the page's deployment and the
    marks of the release the `stable` branch moved to."""
    writing = {}
    for path in WORKFLOWS:
        workflow = _workflow(path)
        assert "permissions" in workflow, path.name
        for name, job in workflow["jobs"].items():
            given = job.get("permissions", workflow["permissions"]) or {}
            if "write" in given.values():
                writing[f"{path.name} {name}"] = given
    assert writing == {
        "publish.yml release": {"contents": "write"},
        "publish.yml publish": {"id-token": "write"},
        "pages.yml deploy": {"pages": "write", "id-token": "write"},
        "stable.yml mark": {"contents": "write"},
    }
    ci = _workflow(CI)
    assert ci["permissions"] == {"contents": "read"}


# ------------------------------------------------------------------------ the page's start

#: The first job's condition, whole: by hand, or after a run of publish.yml of this repository
#: that passed. Compared word for word, whitespace aside, so that no clause can be dropped or
#: grouped otherwise.
STARTS = (
    "github.repository == 'BasileChretien/manuscript-guard'"
    " && (github.event_name == 'workflow_dispatch'"
    " || (github.event.workflow_run.conclusion == 'success'"
    " && github.event.workflow_run.event == 'workflow_run'"
    " && github.event.workflow_run.head_repository.full_name == github.repository))"
)
RELEASED = (
    'select(.name == "Tag the commit and make the GitHub Release" and .conclusion == "success")'
)
#: The step `tag`: the newest tag, taken only inside the `if` on the job that tags.
TAKEN = re.compile(
    r'^( *)if \[ "\$tagged" != "0" \]; then\n +tag=\$\(git tag --list \'v\*\'[^\n]*\n\1fi$',
    re.MULTILINE,
)


def _deploys_only_after_a_release_here(workflow: dict) -> None:
    """A run is publish.yml's own when workflow_run started it in this repository, since
    nothing else starts that file: a workflow a fork's pull request adds under the same name
    is started by the pull request, and is the fork's. The step `tag` then takes the newest
    tag only where that run's job that tags succeeded, so a run that released nothing deploys
    nothing. Every other job waits for the first."""
    assert workflow[True]["workflow_run"]["workflows"] == ["Publish to PyPI"]
    jobs = workflow["jobs"]
    assert " ".join(jobs["which"]["if"].split()) == STARTS
    (tag,) = [step for step in jobs["which"]["steps"] if step.get("id") == "tag"]
    assert RELEASED in tag["run"], "the job that tags is not asked after"
    assert TAKEN.search(tag["run"]), "the newest tag is taken whatever the run did"
    assert tag["run"].count("git tag --list") == 1, "`git tag --list` is run outside that if too"
    waits = {"which"}
    for name, job in jobs.items():
        if name != "which":
            assert job.get("needs") in waits, name
            waits.add(name)


def test_the_page_is_deployed_after_a_release_of_this_repository_and_nothing_else() -> None:
    _deploys_only_after_a_release_here(_workflow(PAGES))


DISPATCH = "github.event_name == 'workflow_dispatch'"
PASSED = "github.event.workflow_run.conclusion == 'success'"
EVENT = "github.event.workflow_run.event == 'workflow_run'"
HEAD = "github.event.workflow_run.head_repository.full_name == github.repository"
HERE = "github.repository == 'BasileChretien/manuscript-guard'"


@pytest.mark.parametrize(
    "condition",
    [
        f"{HERE} && ({DISPATCH} || (true && {EVENT} && {HEAD}))",
        f"{HERE} && ({DISPATCH} || ({PASSED} && true && {HEAD}))",
        f"{HERE} && ({DISPATCH} || ({PASSED} && {EVENT} && true))",
        f"{HERE} && ({DISPATCH} || ({PASSED} && !({EVENT}) && {HEAD}))",
        f"({HERE} && {DISPATCH} || {PASSED}) && {EVENT} && {HEAD}",
        f"{HERE} && {DISPATCH} || ({PASSED} && {EVENT} && {HEAD})",
        f"{HERE} || ({DISPATCH} || ({PASSED} || {EVENT} || {HEAD}))",
    ],
    ids=[
        "any conclusion",
        "any event",
        "any repository",
        "the event negated",
        "a run by hand never deploys",
        "the repository unchecked after a run",
        "either clause",
    ],
)
def test_a_pages_start_dropped_or_grouped_otherwise_is_found(condition: str) -> None:
    workflow = _workflow(PAGES)
    workflow["jobs"]["which"]["if"] = condition
    with pytest.raises(AssertionError):
        _deploys_only_after_a_release_here(workflow)


NEWEST = "tag=$(git tag --list 'v*' --sort=-v:refname | head -n 1)"


@pytest.mark.parametrize(
    ("said", "instead"),
    [
        (' and .conclusion == "success"', ""),
        (f'  if [ "$tagged" != "0" ]; then\n    {NEWEST}\n  fi', f"  {NEWEST}"),
        (
            f'  if [ "$tagged" != "0" ]; then\n    {NEWEST}\n  fi',
            f'  if [ "$tagged" != "0" ]; then :; fi; {NEWEST}',
        ),
        (
            f'  if [ "$tagged" != "0" ]; then\n    {NEWEST}\n  fi',
            f'  if [ "$tagged" != "0" ]; then\n    {NEWEST}\n  fi\n  {NEWEST}',
        ),
    ],
    ids=["any conclusion of the job that tags", "no if", "an empty if", "taken after the if"],
)
def test_a_pages_tag_taken_after_a_run_which_released_nothing_is_found(
    said: str, instead: str
) -> None:
    workflow = _workflow(PAGES)
    (tag,) = [step for step in workflow["jobs"]["which"]["steps"] if step.get("id") == "tag"]
    assert said in tag["run"]
    tag["run"] = tag["run"].replace(said, instead)
    with pytest.raises(AssertionError):
        _deploys_only_after_a_release_here(workflow)


def test_a_pages_job_that_does_not_wait_for_the_first_is_found() -> None:
    workflow = _workflow(PAGES)
    del workflow["jobs"]["build"]["needs"]
    with pytest.raises(AssertionError, match="build"):
        _deploys_only_after_a_release_here(workflow)


# ------------------------------------------------------------------------ zizmor in CI

#: The condition on every job of ci.yml that waits for no other: no run on a draft.
NOT_A_DRAFT = "github.event_name != 'pull_request' || github.event.pull_request.draft == false"
#: What CI's `zizmor` job gives the action, and nothing else: an input that narrows what is
#: read (`inputs`, `collect`) or what is reported (`persona`, `min-severity`,
#: `min-confidence`) would let a finding through unseen.
ZIZMOR_INPUTS = {"version", "online-audits", "advanced-security"}


def _clauses(condition: object) -> frozenset[str]:
    """The clauses of a condition `a || b`, as a set: in either order, a clause written twice
    counting once, inside `${{ }}` or not. Whitespace, which is any character `str.split()`
    splits on (spaces, tabs and line breaks, but also a no-break space, for instance), is
    dropped at a clause's ends, and a run of it within a clause reads as one space. Nothing else
    is changed, so `a!=b` is another clause than `a != b`. Anything else, `&&` or brackets
    among them, comes out as other clauses, and so as another condition."""
    text = str(condition).strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    return frozenset(" ".join(clause.split()) for clause in text.split("||"))


def _runs_zizmor_as_decided(job: dict) -> None:
    """CI's `zizmor` job runs on every pull request that is not a draft, at a version named
    rather than the newest, with its online audits off, so that neither a release's new audit
    nor an advisory published later fails a pull request that changed nothing here. Its
    findings are printed and fail the job: neither the job nor its step may go on after a
    failure, and the step has no condition of its own. Uploading them would need
    `security-events: write`."""
    assert _clauses(job.get("if")) == _clauses(NOT_A_DRAFT), "the job runs on drafts, or on nothing"
    (step,) = [
        step
        for step in job["steps"]
        if step.get("uses", "").startswith("zizmorcore/zizmor-action@")
    ]
    for part in (job, step):
        assert part.get("continue-on-error", False) is False, "a finding fails nothing"
    assert "if" not in step, "zizmor is not run on every pull request the job runs on"
    given = step.get("with", {})
    assert set(given) == ZIZMOR_INPUTS, sorted(set(given) ^ ZIZMOR_INPUTS)
    assert re.fullmatch(r"\d+\.\d+\.\d+", str(given["version"])), "no version named"
    assert str(given["online-audits"]).lower() == "false", "online audits on"
    assert str(given["advanced-security"]).lower() == "false", "findings uploaded"


def test_ci_runs_zizmor_at_a_version_named_offline_and_prints_its_findings() -> None:
    _runs_zizmor_as_decided(_workflow(CI)["jobs"]["zizmor"])


#: The two clauses of NOT_A_DRAFT.
OTHER_EVENT = "github.event_name != 'pull_request'"
READY = "github.event.pull_request.draft == false"


@pytest.mark.parametrize(
    ("where", "key", "value"),
    [
        ("with", "version", "latest"),
        ("with", "version", None),
        ("with", "online-audits", True),
        ("with", "online-audits", None),
        ("with", "advanced-security", True),
        ("with", "advanced-security", None),
        ("with", "min-severity", "high"),
        ("with", "inputs", ".github/workflows"),
        ("job", "if", None),
        ("job", "if", "always()"),
        ("job", "if", f"{OTHER_EVENT} && {READY}"),
        ("job", "if", f"{OTHER_EVENT} || {READY} || always()"),
        ("job", "continue-on-error", True),
        ("step", "continue-on-error", True),
        ("step", "if", "false"),
        ("step", "if", "github.event_name == 'push'"),
    ],
    ids=[
        "the newest version",
        "no version",
        "online audits",
        "online audits by default",
        "findings uploaded",
        "findings uploaded by default",
        "findings below high unreported",
        "action.yml unread",
        "run on drafts",
        "run on drafts too",
        "run on no pull request",
        "run on drafts, a clause added",
        "the job's failure ignored",
        "the step's failure ignored",
        "the step never run",
        "the step run on main only",
    ],
)
def test_a_zizmor_job_run_otherwise_is_found(where: str, key: str, value: object) -> None:
    job = _workflow(CI)["jobs"]["zizmor"]
    (step,) = [step for step in job["steps"] if "zizmor-action" in step.get("uses", "")]
    given = {"job": job, "step": step, "with": step["with"]}[where]
    if value is None:
        del given[key]
    else:
        given[key] = value
    with pytest.raises(AssertionError):
        _runs_zizmor_as_decided(job)


@pytest.mark.parametrize(
    "condition",
    [
        f"${{{{ {OTHER_EVENT} || {READY} }}}}",
        f"{READY} || {OTHER_EVENT}",
        f"{OTHER_EVENT}\n  ||  {READY}\n",
        f"${{{{ {OTHER_EVENT} || {READY} }}}}\n",
        f"{OTHER_EVENT.replace(' ', chr(9), 1)} || {READY}",
        f"{OTHER_EVENT} || {READY} || {OTHER_EVENT}",
    ],
    ids=[
        "inside ${{ }}",
        "the clauses swapped",
        "other spacing",
        "inside ${{ }}, as a block",
        "a tab for a space",
        "a clause written twice",
    ],
)
def test_the_zizmor_job_s_condition_written_otherwise_is_read_as_the_same(condition: str) -> None:
    job = _workflow(CI)["jobs"]["zizmor"]
    job["if"] = condition
    _runs_zizmor_as_decided(job)


# --------------------------------------------------------------------------- the release's tag

PUBLISH = REPO / ".github" / "workflows" / "publish.yml"

#: GitHub's host key, as https://api.github.com/meta lists it (stable.yml writes the same).
GITHUB_HOST_KEY = (
    "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
)

_POSIX = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="the jobs run on Ubuntu; a bash on Windows may be WSL's, which takes no "
    "environment from here",
)


def _publish_step(job: str) -> dict:
    """The one step of a job of publish.yml that runs a script."""
    (step,) = [step for step in _workflow(PUBLISH)["jobs"][job]["steps"] if "run" in step]
    return step


def test_the_release_s_tag_is_pushed_with_the_key_alone_and_never_moved() -> None:
    """GitHub refuses the run's own token a tag on a commit that adds or changes a workflow
    file against main as it stands, whether the release makes it, the API of git references
    or git's push, and the token can never be given the right to: 0.2.499 and 0.2.559 never
    reached PyPI for it. So a deploy key pushes the tag. The key can write any branch of the
    repository: one job holds it, with no right of the token, in an environment only main can
    use, and runs git and ssh alone. Its push has neither `+` nor --force, so git never moves
    a tag that is there."""
    jobs = _workflow(PUBLISH)["jobs"]
    holding = [name for name, job in jobs.items() if "secrets." in str(job)]
    assert holding == ["tag"]
    tag = jobs["tag"]
    assert tag["needs"] == ["decide", "build"]
    assert tag["environment"]["name"] == "release"
    assert tag["permissions"] == {}
    assert "github.token" not in str(tag)
    (step,) = tag["steps"]
    assert "uses" not in step, "nothing checked out or run"
    assert step["env"]["DEPLOY_KEY"] == "${{ secrets.RELEASE_DEPLOY_KEY }}"
    script = step["run"]
    assert "${{" not in script, "values reach the script through its environment alone"
    for word in ("pip", "uv", "npm", "curl", "wget", "gh", "python"):
        assert not re.search(rf"(?<![-.])\b{word}\b(?![-.])", script), word
    assert f'echo "{GITHUB_HOST_KEY}" > "$known"' in script
    assert "StrictHostKeyChecking=yes" in script and "GlobalKnownHostsFile=/dev/null" in script
    commands = [
        line.strip()
        for line in script.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    (push,) = [command for command in commands if "git push" in command]
    assert push == 'git push origin "$COMMIT:refs/tags/$TAG"'
    assert not [command for command in commands if "--force" in command or "+$COMMIT" in command]
    # The job that makes the release waits for the tag, under the name the workflows that
    # follow a release read it by.
    release = jobs["release"]
    assert release["needs"] == ["decide", "build", "tag"]
    assert release["name"] == "Tag the commit and make the GitHub Release"
    assert jobs["publish"]["needs"] == ["decide", "build", "release"]


def _stand_ins(folder: Path, scripts: dict[str, str]) -> Path:
    """Programs written as shell scripts in a folder of their own, to go first on PATH."""
    folder.mkdir()
    for name, body in scripts.items():
        program = folder / name
        program.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        program.chmod(0o755)
    return folder


#: git says where the tag is from TAG_AT; gh says whether the release is there from
#: RELEASED, fails to make one where CREATE_FAILS is set, and writes each call to CALLS.
RELEASE_STAND_INS = {
    "git": 'echo "git $*" >> "$CALLS"\n[ -n "$TAG_AT" ] && echo "$TAG_AT"\n',
    "gh": 'echo "gh $*" >> "$CALLS"\n'
    'case "$1 $2" in\n'
    '  "release view") [ -n "$RELEASED" ] ;;\n'
    '  "release create") [ -z "$CREATE_FAILS" ] ;;\n'
    "  *) exit 2 ;;\n"
    "esac\n",
}
COMMIT = "a" * 40
ELSEWHERE = "b" * 40
HINT = 'CONTRIBUTING.md, "Releases on PyPI"'


@_POSIX
@pytest.mark.parametrize(
    ("tag_at", "released", "create_fails", "made_on", "fails", "said"),
    [
        (COMMIT, "", "", "--verify-tag", False, ""),
        ("", "", "", f"--target {COMMIT}", False, ""),
        (COMMIT, "yes", "", None, False, ""),
        ("", "yes", "", None, False, ""),
        (ELSEWHERE, "", "", None, True, f"::error::v0.2.9 is already at {ELSEWHERE}"),
        ("", "", "yes", f"--target {COMMIT}", True, HINT),
        (COMMIT, "", "yes", "--verify-tag", True, ""),
    ],
    ids=[
        "tag pushed",
        "no key, so no tag",
        "made already",
        "made already, no tag here",
        "tag on another commit",
        "no tag, refused",
        "tag pushed, refused",
    ],
)
def test_the_release_names_the_commit_only_where_no_tag_is_there(
    tmp_path: Path, tag_at: str, released: str, create_fails: str, made_on: str | None,
    fails: bool, said: str,
) -> None:  # fmt: skip
    """A release given a commit whose workflow files differ from main's is refused to the
    run's token even where the tag is there already (a scratch repository refused it each
    time), so the release on a tag the job before pushed names the tag alone, with
    --verify-tag. Only where there is no tag, the job before having no key, is GitHub given
    the commit to make the tag with, as before; and a refusal there says how the key is set.
    A tag on another commit stops the release before anything is made."""
    step = _publish_step("release")
    bin_ = _stand_ins(tmp_path / "bin", RELEASE_STAND_INS)
    calls = tmp_path / "calls"
    env = {
        "PATH": os.pathsep.join([str(bin_), os.environ.get("PATH", "")]),
        "CALLS": str(calls), "TAG": "v0.2.9", "COMMIT": COMMIT, "GH_TOKEN": "",
        "TAG_AT": tag_at, "RELEASED": released, "CREATE_FAILS": create_fails,
    }  # fmt: skip
    ran = subprocess.run(
        ["bash", "--noprofile", "--norc", "-e", "-c", step["run"]],
        env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    made = [line for line in calls.read_text(encoding="utf-8").splitlines()
            if line.startswith("gh release create")]  # fmt: skip
    if made_on is None:
        assert made == []
    else:
        assert made == [
            f"gh release create v0.2.9 {made_on} --title v0.2.9 --generate-notes --prerelease"
        ]
    assert (ran.returncode != 0) is fails, (ran.stdout, ran.stderr)
    assert said in ran.stdout
    if HINT not in said:
        assert HINT not in ran.stdout, "the hint is for a tag GitHub was asked to make"


@_POSIX
def test_without_the_key_the_tag_job_pushes_nothing_and_says_the_next_job_tags(
    tmp_path: Path,
) -> None:
    """Until the secret is set, a release goes as it went before: the tag job runs nothing
    and says why, and the next job makes the tag with the run's token."""
    step = _publish_step("tag")
    log = 'echo "$0 $*" >> "$CALLS"\n'
    bin_ = _stand_ins(
        tmp_path / "bin", {name: log for name in ("git", "ssh", "ssh-agent", "ssh-add")}
    )
    calls = tmp_path / "calls"
    env = {
        "PATH": os.pathsep.join([str(bin_), os.environ.get("PATH", "")]),
        "CALLS": str(calls), "RUNNER_TEMP": str(tmp_path), "DEPLOY_KEY": "",
        "REPO": "BasileChretien/manuscript-guard", "TAG": "v0.2.9", "COMMIT": COMMIT,
    }  # fmt: skip
    ran = subprocess.run(
        ["bash", "--noprofile", "--norc", "-e", "-c", step["run"]],
        env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert ran.returncode == 0, (ran.stdout, ran.stderr)
    assert "::warning::the release environment has no secret RELEASE_DEPLOY_KEY" in ran.stdout
    assert not calls.exists(), calls.read_text(encoding="utf-8")


#: git writes each call to CALLS and makes the folder `git init` is given; `git ls-remote`
#: exits with LS_REMOTE and `git push` with PUSHED, writing down the ssh it would run.
#: ssh-add keeps the key it read in KEY_READ and exits with KEY_REFUSED; ssh-agent prints
#: nothing for the job to eval.
KEY_STAND_INS = {
    "git": 'echo "git $*" >> "$CALLS"\n'
    'case "$1" in\n'
    '  init) for last; do :; done; mkdir -p "$last" ;;\n'
    '  ls-remote) exit "$LS_REMOTE" ;;\n'
    '  push) echo "ssh: $GIT_SSH_COMMAND" >> "$CALLS"; exit "$PUSHED" ;;\n'
    "esac\n",
    "ssh-agent": "",
    "ssh-add": 'cat > "$KEY_READ"\nexit "$KEY_REFUSED"\n',
}
PUSHED_AS = [
    "git init --quiet {temp}/repository",
    "git remote add origin git@github.com:BasileChretien/manuscript-guard.git",
    "git ls-remote --exit-code origin refs/tags/v0.2.9",
]
FETCHED_AND_PUSHED = [
    f"git fetch --quiet --no-tags origin +refs/heads/main:refs/remotes/origin/main {COMMIT}",
    f"git push origin {COMMIT}:refs/tags/v0.2.9",
    "ssh: ssh -o StrictHostKeyChecking=yes -o UserKnownHostsFile={temp}/known_hosts"
    " -o GlobalKnownHostsFile=/dev/null",
]


@_POSIX
@pytest.mark.parametrize(
    ("ls_remote", "pushed", "refused", "commit", "fails", "calls", "said"),
    [
        (2, 0, 0, COMMIT, False, PUSHED_AS + FETCHED_AND_PUSHED, ""),
        (0, 0, 0, COMMIT, False, PUSHED_AS, "v0.2.9 is there already"),
        (2, 1, 0, COMMIT, True, PUSHED_AS + FETCHED_AND_PUSHED, ""),
        (2, 0, 1, COMMIT, True, [], "::error::RELEASE_DEPLOY_KEY is not a key ssh-add can read"),
        (2, 0, 0, "main", True, [], "::error::main is not a commit"),
    ],
    ids=["tag pushed", "tag there already", "push refused", "key unreadable", "not a commit"],
)
def test_with_the_key_the_tag_is_pushed_once_and_a_tag_there_is_left(
    tmp_path: Path, ls_remote: int, pushed: int, refused: int, commit: str, fails: bool,
    calls: list[str], said: str,
) -> None:  # fmt: skip
    """With the key, the job pushes the tag over ssh that trusts GitHub's written host key
    alone, after fetching main and the commit. A tag of that name already there is left
    alone and nothing is pushed, so that re-running a release whose tag went up before a
    later job failed finishes it, rather than failing at the push every time. A key ssh-add
    refuses, or a commit that is not one, stops the job before git runs; the key reaches
    ssh-add with its line ends made LF."""
    step = _publish_step("tag")
    bin_ = _stand_ins(tmp_path / "bin", KEY_STAND_INS)
    temp = tmp_path / "runner"
    temp.mkdir()
    log, key_read = tmp_path / "calls", tmp_path / "key"
    env = {
        "PATH": os.pathsep.join([str(bin_), os.environ.get("PATH", "")]),
        "CALLS": str(log), "KEY_READ": str(key_read), "RUNNER_TEMP": str(temp),
        "DEPLOY_KEY": "-----BEGIN KEY-----\r\nsecret\r\n-----END KEY-----\r\n",
        "REPO": "BasileChretien/manuscript-guard", "TAG": "v0.2.9", "COMMIT": commit,
        "LS_REMOTE": str(ls_remote), "PUSHED": str(pushed), "KEY_REFUSED": str(refused),
    }  # fmt: skip
    ran = subprocess.run(
        ["bash", "--noprofile", "--norc", "-e", "-c", step["run"]],
        env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert (ran.returncode != 0) is fails, (ran.stdout, ran.stderr)
    assert said in ran.stdout
    made = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    assert made == [call.format(temp=temp) for call in calls]
    if commit == COMMIT:
        assert key_read.read_bytes() == b"-----BEGIN KEY-----\nsecret\n-----END KEY-----\n\n"
    else:
        assert not key_read.exists(), "the key is read before the commit is checked"


def test_contributing_says_how_the_release_s_key_is_set() -> None:
    """The section a failed release's message sends the maintainer to names what to set."""
    text = (REPO / "CONTRIBUTING.md").read_text(encoding="utf-8")
    section = text.split("## Releases on PyPI", 1)[1].split("\n## ", 1)[0]
    flat = " ".join(section.split())
    for said in ("`RELEASE_DEPLOY_KEY`", "the `release` environment", "Allow write access",
                 "Resource not accessible by integration"):  # fmt: skip
        assert said in flat, said
