"""The `stable` branch, the plugin's channel for the named release, moves by the rules of
.github/scripts/stable_decision.py, which .github/workflows/stable.yml runs every Monday
(CONTRIBUTING.md, "The named release"). Each rule is held here, then what the script reads
from PyPI, GitHub and git, then the workflow that acts on its answer. No test opens a
connection: the script takes its reader as an argument."""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".github" / "scripts" / "stable_decision.py"
WORKFLOW = REPO / ".github" / "workflows" / "stable.yml"
CONTRIBUTING = REPO / "CONTRIBUTING.md"
#: A Monday at six, when the workflow runs.
NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def _load():
    spec = importlib.util.spec_from_file_location("stable_decision", SCRIPT)
    assert spec and spec.loader, SCRIPT
    module = importlib.util.module_from_spec(spec)
    # A dataclass reads its module's names from sys.modules while it is made.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rules = _load()


def commit_of(version: str) -> str:
    return version.replace(".", "").ljust(40, "a")


def released(version: str, days: float, *, yanked: bool = False, complete: bool = True):
    """A release whose two files PyPI has had for `days` days."""
    when = NOW - timedelta(days=days) if complete else None
    return rules.Release(version, when, yanked)


def decide(releases, *, stable="0.2.534", latest=None, holds=(), ci="success", **given):
    """The rules, with the branch and GitHub's latest at `stable`, every release tagged and
    after the branch, no hold and CI passed on main, unless the test says otherwise."""
    listed = {release.version: release for release in releases}
    tags = given.get("tags", {version: commit_of(version) for version in [*listed, stable]})
    return rules.decide(
        now=NOW,
        stable=stable,
        latest=stable if latest is None else latest,
        releases=listed,
        tags=tags,
        descends=given.get("descends", lambda commit: True),
        holds=list(holds),
        ci=ci,
    )


# ------------------------------------------------------------------------------ the rules


def test_the_newest_release_pypi_has_had_for_seven_days_is_named():
    decision = decide([released("0.2.540", 10), released("0.2.545", 7), released("0.2.550", 3)])
    assert (decision.move, decision.version, decision.previous) == (True, "0.2.545", "0.2.534")
    assert "since 2026-12-14" in decision.why


def test_seven_days_are_counted_to_the_second():
    week = rules.AGE.total_seconds() / 86400
    assert timedelta(days=7) == rules.AGE
    assert decide([released("0.2.540", week)]).version == "0.2.540"
    short = decide([released("0.2.540", week - 1 / 86400)])
    assert not short.move and "stays at v0.2.534" in short.why


@pytest.mark.parametrize(
    "newest",
    [
        released("0.2.545", 10, complete=False),
        released("0.2.545", 10, yanked=True),
    ],
    ids=["a file missing", "a file yanked"],
)
def test_a_release_missing_a_file_or_with_one_yanked_is_passed_over(newest):
    assert decide([released("0.2.540", 10), newest]).version == "0.2.540"


def test_a_release_with_no_tag_or_a_tag_not_after_the_branch_is_passed_over():
    releases = [released("0.2.540", 10), released("0.2.545", 9), released("0.2.546", 8)]
    tags = {"0.2.534": commit_of("0.2.534"), "0.2.540": "1" * 40, "0.2.546": "2" * 40}
    asked = []

    def after_the_branch(commit: str) -> bool:
        asked.append(commit)
        return commit != "2" * 40

    decision = decide(releases, tags=tags, descends=after_the_branch)
    assert decision.version == "0.2.540"
    assert sorted(asked) == ["1" * 40, "2" * 40], "0.2.545 has no tag to ask about"


def test_the_branch_never_goes_back_nor_moves_to_where_it_is():
    """Releases at or below the branch's are never named, however long PyPI has had them."""
    decision = decide([released("0.2.500", 90), released("0.2.534", 30)])
    assert not decision.move and "stays at v0.2.534" in decision.why


@pytest.mark.parametrize(
    ("stable", "newer", "named"),
    [
        ("0.2.9", ["0.2.10"], "0.2.10"),
        ("0.2.534", ["0.2.999", "0.2.1000"], "0.2.1000"),
        ("0.2.534", ["0.2.540.1", "0.2.540"], "0.2.540.1"),
    ],
    ids=["two digits after one", "four after three", "a fourth number"],
)
def test_versions_are_compared_as_numbers(stable, newer, named):
    decision = decide([released(version, 10) for version in newer], stable=stable)
    assert decision.version == named


@pytest.mark.parametrize(
    ("ready", "named"),
    [
        (["0.2.540", "0.2.560"], "0.2.560"),
        (["0.2.560", "0.3.0", "0.3.4"], "0.3.4"),
        (["0.2.560", "0.3.0", "0.3.4", "0.4.1", "1.0.0"], "0.3.4"),
        (["0.2.560", "0.4.0", "0.4.2", "0.5.0"], "0.4.2"),
        (["0.2.560", "1.0", "1.0.3", "1.1.0"], "1.0.3"),
    ],
    ids=["one line", "the next line", "two lines and a major on", "0.3 skipped", "to 1.0"],
)
def test_a_move_crosses_one_minor_line_at_most(ready, named):
    """From 0.2.x the branch goes no further than the newest release of the next line,
    whatever its number, and is there for the next move to go on from."""
    assert decide([released(version, 10) for version in ready]).version == named


@pytest.mark.parametrize(
    ("unready", "named"),
    [
        (released("0.3.0", 3), "0.2.560"),
        (released("0.3.0", 10, complete=False), "0.2.560"),
        (released("0.3.0", 10, yanked=True), "0.4.1"),
    ],
    ids=["too young", "a file missing", "yanked"],
)
def test_a_line_with_a_release_not_ready_is_not_stepped_over(unready, named):
    """0.3 has a release on PyPI that is not ready, and 0.4 one that is: the branch stays on
    0.2 until 0.3 is ready, rather than cross two lines. A line whose every release is yanked
    is no line (round 1 of #1178)."""
    releases = [released("0.2.560", 10), unready, released("0.4.1", 10)]
    assert decide(releases).version == named


def test_an_open_issue_labelled_regression_holds_the_branch():
    decision = decide([released("0.2.545", 10)], holds=[7, 12])
    assert not decision.move
    assert decision.why == "open and labelled regression: #7, #12; stable stays at v0.2.534"


@pytest.mark.parametrize("ci", ["failure", "cancelled", "timed_out", "startup_failure", ""])
def test_main_s_ci_not_passed_holds_the_branch(ci):
    decision = decide([released("0.2.545", 10)], ci=ci)
    assert not decision.move and "stays at v0.2.534" in decision.why
    assert f"concluded {ci or 'nothing'}" in decision.why


def test_a_move_that_stopped_before_the_mark_is_finished_whatever_holds_a_move():
    """The branch is already at the release, so marking it is no move: a hold that came
    after leaves GitHub's latest behind the branch only until the next run."""
    decision = decide(
        [released("0.2.550", 10)], stable="0.2.545", latest="0.2.534", holds=[3], ci="failure"
    )
    assert (decision.move, decision.version, decision.previous) == (True, "0.2.545", "0.2.534")
    assert "stopped before it marked the release" in decision.why


@pytest.mark.parametrize("latest", ["0.2.550", "0.3.0"])
def test_a_latest_release_past_the_branch_stops_the_run(latest):
    with pytest.raises(SystemExit, match="outside these rules"):
        decide([released("0.2.560", 10)], latest=latest)


def test_no_latest_release_stops_the_run():
    with pytest.raises(SystemExit, match="no release the latest"):
        rules.decide(
            now=NOW, stable="0.2.534", latest=None, releases={}, tags={},
            descends=lambda commit: True, holds=[], ci="success",
        )


# -------------------------------------------------------------------------- what PyPI has


def pypi_file(kind: str, at: str, **more) -> dict:
    return {"packagetype": kind, "upload_time_iso_8601": at, "yanked": False, **more}


def test_a_release_is_complete_when_pypi_has_its_second_file():
    document = {
        "releases": {
            "0.2.540": [
                pypi_file("bdist_wheel", "2026-12-10T04:16:28.1Z"),
                pypi_file("sdist", "2026-12-10T04:16:31.5Z"),
            ],
            "0.2.541": [pypi_file("bdist_wheel", "2026-12-10T10:36:14Z")],
            "0.2.542": [
                pypi_file("bdist_wheel", "2026-12-10T12:55:14Z", yanked=True),
                pypi_file("sdist", "2026-12-10T12:55:15Z"),
            ],
            "0.2.543": [
                pypi_file("bdist_wheel", "2026-12-10T20:22:21Z"),
                {"packagetype": "sdist", "upload_time_iso_8601": "2026-12-10T20:22:22Z"},
            ],
            "0.2.544": [],
            "0.2.545rc1": [pypi_file("sdist", "2026-12-11T00:00:00Z")],
        }
    }
    found = rules.releases_from(document)
    assert sorted(found) == ["0.2.540", "0.2.541", "0.2.542", "0.2.543", "0.2.544"]
    assert found["0.2.540"].complete == datetime(2026, 12, 10, 4, 16, 31, 500000, timezone.utc)
    assert not found["0.2.540"].yanked
    assert found["0.2.541"].complete is None, "a wheel alone"
    assert found["0.2.542"].yanked
    assert found["0.2.543"].yanked, "a file that does not say it is not yanked"
    assert found["0.2.544"].complete is None


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("2026-12-10T04:16:28Z", datetime(2026, 12, 10, 4, 16, 28, 0, timezone.utc)),
        ("2026-12-10T04:16:28.1Z", datetime(2026, 12, 10, 4, 16, 28, 100000, timezone.utc)),
        ("2026-12-10T04:16:28.524Z", datetime(2026, 12, 10, 4, 16, 28, 524000, timezone.utc)),
        ("2026-12-10T04:16:28.524052Z", datetime(2026, 12, 10, 4, 16, 28, 524052, timezone.utc)),
        ("2026-12-10T04:16:28.5240529Z", datetime(2026, 12, 10, 4, 16, 28, 524052, timezone.utc)),
        (
            "2026-12-10T13:16:28.52+09:00",
            datetime(2026, 12, 10, 4, 16, 28, 520000, timezone.utc),
        ),
    ],
    ids=["no fraction", "one digit", "three", "six", "seven", "another zone"],
)
def test_pypi_s_times_are_read_whatever_their_fraction(written, read):
    """Python 3.10 reads a fraction of three or six digits alone, and no `Z` (round 3's CI on
    3.10, #1178): the time is read as PyPI writes it on every Python the package supports."""
    assert rules._moment(written) == read


@pytest.mark.parametrize(
    "document",
    [
        [],
        {"info": {}},
        {"releases": []},
        {"releases": {"0.2.540": {}}},
        {"releases": {"0.2.540": ["sdist"]}},
        {"releases": {"0.2.540": [pypi_file("sdist", "yesterday")]}},
        {"releases": {"0.2.540": [pypi_file("sdist", "2026-12-10T04:16:28")]}},
        {"releases": {"0.2.540": [{"packagetype": "sdist"}]}},
        {"releases": {"0.2.540": [pypi_file("sdist", "2026-12-10T04:16:28.Z")]}},
        {"releases": {"0.2.540": [pypi_file("sdist", "2026-13-10T04:16:28Z")]}},
    ],
    ids=[
        "a list", "no releases", "releases as a list", "files as a mapping", "a file as text",
        "a time unread", "a time with no zone", "no time", "a point and no fraction",
        "a thirteenth month",
    ],
)
def test_a_document_pypi_sent_in_another_shape_stops_the_run(document):
    with pytest.raises(SystemExit, match="PyPI"):
        rules.releases_from(document)


# ------------------------------------------------------------------------ what GitHub says

REPOSITORY = "owner/name"


class Reader:
    """Answers each address it is given, and keeps what it was asked and with which headers."""

    def __init__(self, answers: dict):
        self.answers = answers
        self.asked: list[tuple[str, dict]] = []

    def __call__(self, url, headers):
        self.asked.append((url, dict(headers)))
        for start, answer in self.answers.items():
            if url.startswith(start):
                return answer
        raise AssertionError(f"{url} was asked, and need not have been")


def test_github_s_token_goes_to_github_alone():
    reader = Reader({rules.PYPI: (200, {}), rules.API: (200, {})})
    rules.read(rules.PYPI, "secret", reader)
    rules.read(f"{rules.API}repos/{REPOSITORY}", "secret", reader)
    (pypi, pypi_headers), (github, github_headers) = reader.asked
    assert pypi == rules.PYPI and "Authorization" not in pypi_headers
    assert github_headers["Authorization"] == "Bearer secret"


@pytest.mark.parametrize("status", [301, 403, 404, 429, 500, 503])
def test_an_answer_but_200_stops_the_run(status):
    with pytest.raises(SystemExit, match=f"answered {status}: nothing moves"):
        rules.read(rules.PYPI, "", Reader({rules.PYPI: (status, None)}))


def test_github_marking_no_release_the_latest_reads_as_none():
    latest = f"{rules.API}repos/{REPOSITORY}/releases/latest"
    assert rules.latest_named(REPOSITORY, "", Reader({latest: (404, None)})) is None
    named = Reader({latest: (200, {"tag_name": "v0.2.5"})})
    assert rules.latest_named(REPOSITORY, "", named) == "0.2.5"
    for tag in ("0.2.5", "v0.2.5-rc1", "stable", None):
        with pytest.raises(SystemExit, match="not a release's"):
            rules.latest_named(REPOSITORY, "", Reader({latest: (200, {"tag_name": tag})}))


def test_the_branch_s_commit_is_read_from_github():
    url = f"{rules.API}repos/{REPOSITORY}/branches/stable"
    sha = commit_of("0.2.534")
    found = Reader({url: (200, {"commit": {"sha": sha}})})
    assert rules.branch_commit(REPOSITORY, "", found) == sha
    for document in ({}, {"commit": {"sha": "abc"}}, {"commit": None}, []):
        with pytest.raises(SystemExit, match="no commit for stable"):
            rules.branch_commit(REPOSITORY, "", Reader({url: (200, document)}))


def test_the_holds_are_the_open_issues_labelled_regression():
    reader = Reader({rules.API: (200, [{"number": 12}, {"number": 7}])})
    assert rules.open_holds(REPOSITORY, "", reader) == [7, 12]
    (url, _), = reader.asked
    assert "labels=regression" in url and "state=open" in url
    for issues in ({}, [{"title": "no number"}], ["#7"]):
        with pytest.raises(SystemExit):
            rules.open_holds(REPOSITORY, "", Reader({rules.API: (200, issues)}))


def test_main_s_ci_is_the_newest_finished_run_of_a_push():
    reader = Reader({rules.API: (200, {"workflow_runs": [{"conclusion": "failure"}]})})
    assert rules.main_ci(REPOSITORY, "", reader) == "failure"
    (url, _), = reader.asked
    for asked in ("ci.yml", "branch=main", "event=push", "status=completed", "per_page=1"):
        assert asked in url
    assert rules.main_ci(REPOSITORY, "", Reader({rules.API: (200, {"workflow_runs": []})})) == ""
    with pytest.raises(SystemExit):
        rules.main_ci(REPOSITORY, "", Reader({rules.API: (200, {"runs": []})}))


# ---------------------------------------------------------------------------- what git has


def git(where: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=where, capture_output=True, text=True, check=True, timeout=60
    ).stdout.strip()


@pytest.fixture
def history(tmp_path: Path) -> dict[str, str]:
    """A repository with v0.2.1 (a light tag), v0.2.2 (an annotated one) after it, and
    v0.2.3 on a history of its own, after neither. Each name to its commit."""
    git(tmp_path, "init", "-q")
    for key, value in [
        ("core.fsmonitor", "false"), ("commit.gpgsign", "false"), ("tag.gpgsign", "false"),
        ("user.name", "Test"), ("user.email", "test@example.invalid"),
    ]:
        git(tmp_path, "config", key, value)
    commits = {}
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "first")
    git(tmp_path, "tag", "v0.2.1")
    commits["v0.2.1"] = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "second")
    git(tmp_path, "tag", "-a", "v0.2.2", "-m", "annotated")
    commits["v0.2.2"] = git(tmp_path, "rev-parse", "HEAD")
    git(tmp_path, "checkout", "-q", "--orphan", "aside")
    git(tmp_path, "commit", "-q", "--allow-empty", "-m", "aside")
    git(tmp_path, "tag", "v0.2.3")
    git(tmp_path, "tag", "not-a-release")
    commits["v0.2.3"] = git(tmp_path, "rev-parse", "HEAD")
    commits["root"] = str(tmp_path)
    return commits


@needs_git
def test_each_release_s_tag_is_read_with_its_commit(history):
    checkout = Path(history["root"])
    assert rules.tagged(checkout) == {
        "0.2.1": history["v0.2.1"], "0.2.2": history["v0.2.2"], "0.2.3": history["v0.2.3"],
    }


@needs_git
def test_what_descends_from_the_branch_is_asked_of_git(history):
    checkout = Path(history["root"])
    assert rules.descends(checkout, history["v0.2.1"], history["v0.2.2"])
    assert rules.descends(checkout, history["v0.2.1"], history["v0.2.1"])
    assert not rules.descends(checkout, history["v0.2.2"], history["v0.2.1"])
    assert not rules.descends(checkout, history["v0.2.1"], history["v0.2.3"])
    with pytest.raises(SystemExit, match="could not say"):
        rules.descends(checkout, history["v0.2.1"], "f" * 40)


def test_the_branch_at_a_commit_no_release_names_stops_the_run():
    tags = {"0.2.1": "1" * 40, "0.2.2": "2" * 40, "0.2.2.0": "2" * 40}
    assert rules.version_at("2" * 40, tags) in ("0.2.2", "0.2.2.0")
    with pytest.raises(SystemExit, match="takes no commit of its own"):
        rules.version_at("3" * 40, tags)


# ---------------------------------------------------------------------------- the whole run


def answers(history: dict, *, stable: str, latest: str, holds=(), ci="success") -> Reader:
    base = f"{rules.API}repos/{REPOSITORY}/"
    old = "2026-12-01T00:00:00Z"
    return Reader({
        rules.PYPI: (200, {"releases": {
            version: [pypi_file("sdist", old), pypi_file("bdist_wheel", old)]
            for version in ("0.2.1", "0.2.2", "0.2.3")
        }}),
        f"{base}branches/stable": (200, {"commit": {"sha": history[f"v{stable}"]}}),
        f"{base}releases/latest": (200, {"tag_name": f"v{latest}"}),
        f"{base}issues": (200, [{"number": number} for number in holds]),
        f"{base}actions/workflows/ci.yml/runs": (200, {"workflow_runs": [{"conclusion": ci}]}),
    })


def run(history: dict, reader: Reader) -> int:
    argv = ["stable_decision.py", "--checkout", history["root"], "--repository", REPOSITORY]
    return rules.main(argv, get=reader, now=NOW)


@needs_git
def test_the_run_prints_the_lines_the_workflow_reads(history, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert run(history, answers(history, stable="0.2.1", latest="0.2.1")) == 0
    printed = capsys.readouterr()
    lines = dict(line.split("=", 1) for line in printed.out.splitlines())
    assert lines.pop("why") in printed.err
    assert lines == {
        "move": "true", "tag": "v0.2.2", "commit": history["v0.2.2"], "previous": "v0.2.1",
    }, "0.2.3 is not after the branch"
    outputs = workflow()["jobs"]["decide"]["outputs"]
    assert set(outputs) == {*lines, "why"}, "the workflow reads what the script prints"


@needs_git
def test_a_run_that_moves_nothing_prints_one_line_and_says_why_on_its_page(
    history, capsys, monkeypatch, tmp_path
):
    page = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(page))
    assert run(history, answers(history, stable="0.2.1", latest="0.2.1", holds=[4])) == 0
    printed = capsys.readouterr()
    assert printed.out.splitlines() == ["move=false"]
    assert "#4" in printed.err and "#4" in page.read_text(encoding="utf-8")


@needs_git
def test_a_run_after_one_that_stopped_half_way_marks_the_release_at_the_branch(
    history, capsys, monkeypatch
):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert run(history, answers(history, stable="0.2.2", latest="0.2.1", holds=[4])) == 0
    lines = dict(line.split("=", 1) for line in capsys.readouterr().out.splitlines())
    assert (lines["move"], lines["tag"], lines["previous"]) == ("true", "v0.2.2", "v0.2.1")
    assert lines["commit"] == history["v0.2.2"]


@needs_git
@pytest.mark.parametrize(
    ("branch", "latest", "said"),
    [
        ("v0.2.1", "0.2.2", "outside these rules"),
        ("e" * 40, "0.2.1", "no release's tag names"),
    ],
    ids=["latest past the branch", "the branch at a commit of its own"],
)
def test_a_run_that_cannot_decide_prints_nothing_for_the_workflow(
    history, capsys, branch, latest, said
):
    """What the script prints goes into the workflow's outputs, so a run that stops must leave
    them empty: the job that moves the branch then does not run."""
    reader = answers(history, stable="0.2.1", latest=latest)
    sha = history.get(branch, branch)
    reader.answers[f"{rules.API}repos/{REPOSITORY}/branches/stable"] = (
        200, {"commit": {"sha": sha}},
    )
    with pytest.raises(SystemExit, match=said):
        run(history, reader)
    assert capsys.readouterr().out == ""


def test_the_repository_must_be_named():
    with pytest.raises(SystemExit, match="is not a repository"):
        rules.main(["stable_decision.py", "--repository", "../../x"], get=Reader({}), now=NOW)


# ----------------------------------------------------------------------------- the workflow


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_the_workflow_runs_every_monday_at_six_and_by_hand_and_on_nothing_else():
    started = workflow()[True]  # YAML 1.1 reads the key `on` as true
    assert started == {"schedule": [{"cron": "0 6 * * 1"}], "workflow_dispatch": None}


def test_nothing_runs_until_the_variable_says_so_and_never_in_a_fork():
    decide_job = workflow()["jobs"]["decide"]
    assert " ".join(decide_job["if"].split()) == (
        "github.repository == 'BasileChretien/manuscript-guard'"
        " && vars.MANUSCRIPT_GUARD_STABLE == 'true'"
    )
    assert decide_job["permissions"] == {"contents": "read", "issues": "read", "actions": "read"}


#: GitHub's host key, as https://api.github.com/meta lists it.
GITHUB_HOST_KEY = (
    "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
)


def test_the_branch_is_pushed_forward_only_with_the_key_alone():
    """The run's own token cannot move the branch past a change to a workflow file, so a
    deploy key pushes it (round 1 of #1178). The key can write any branch of the repository:
    one job holds it, with no right of the token, in an environment only main can use, and
    runs git and ssh alone. Its push has neither `+` nor --force, so git refuses anything but
    a fast-forward."""
    jobs = workflow()["jobs"]
    holding = [name for name, job in jobs.items() if "secrets." in str(job)]
    assert holding == ["move"]
    move = jobs["move"]
    assert move["needs"] == "decide"
    assert move["if"] == "needs.decide.outputs.move == 'true'"
    assert move["environment"]["name"] == "stable"
    assert move["permissions"] == {}
    assert "github.token" not in str(move)
    (step,) = move["steps"]
    assert "uses" not in step, "nothing checked out or run"
    assert step["env"]["DEPLOY_KEY"] == "${{ secrets.STABLE_DEPLOY_KEY }}"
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
    assert push == 'git push origin "$COMMIT:refs/heads/stable"'
    assert not [command for command in commands if "--force" in command or "+$COMMIT" in command]
    assert "::error::STABLE_DEPLOY_KEY is not a key ssh-add can read" in script


def test_the_release_is_marked_after_the_move_by_the_one_job_the_token_lets_write():
    jobs = workflow()["jobs"]
    mark = jobs["mark"]
    assert mark["needs"] == ["decide", "move"]
    assert mark["permissions"] == {"contents": "write"}
    (step,) = mark["steps"]
    assert "uses" not in step
    script = step["run"]
    assert "${{" not in script
    assert "--prerelease=false --latest" in script
    assert 'previous_tag_name="$PREVIOUS"' in script
    assert "git " not in script, "the token pushes nothing"
    assert set(jobs) == {"decide", "move", "mark"}


def test_contributing_states_the_rules_the_script_applies():
    """The section the docs send a reader to says what the code does."""
    text = CONTRIBUTING.read_text(encoding="utf-8")
    section = text.split("## The named release", 1)[1].split("\n## ", 1)[0]
    flat = " ".join(section.split())
    for said in (
        "seven days", f"`{rules.HOLD_LABEL}`", "`MANUSCRIPT_GUARD_STABLE`", "Monday",
        "06:00 UTC", "one minor line", "without force", "`STABLE_DEPLOY_KEY`",
        "the `stable` environment",
    ):
        assert said in flat, said
    assert timedelta(days=7) == rules.AGE, "the section says seven days"
