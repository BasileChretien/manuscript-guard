"""Decide whether the `stable` branch moves, and to which release.

Run by stable.yml every Monday, and when it is started by hand, in a checkout of main with
every tag: `python .github/scripts/stable_decision.py`. It prints, for the workflow to read,
`move=true` or `move=false`, and after `move=true` the lines `tag=v<number>`, `commit=<sha>`,
`previous=v<number>` and `why=<one sentence>`. The sentence goes to stderr in every case, and
to the run's summary page.

`stable` is the plugin's channel for the named release (CONTRIBUTING.md, "The named release").
Basile set its rules on 2026-12-18, and they are these, each held by tests/test_stable.py:

- A release can be named once PyPI has had its source distribution and its wheel for seven
  days, and neither is yanked. publish.yml releases nothing CI did not pass on Ubuntu,
  Windows and macOS.
- The branch takes the newest such release above the one it is at, whose tag names a commit
  that descends from the branch's, and crosses one minor line at most in a move: from 0.2.x
  it goes no further than the newest 0.3.y, and never to 0.4 while 0.3 has a release not
  yanked, ready or not. A line whose every release is yanked does not count.
- Nothing moves while an issue labelled `regression` is open, or while the newest run of CI
  on main that has finished did not pass.
- The branch goes forward only: the workflow pushes it without force, which git refuses for
  anything but a fast-forward.

A run that moved the branch and stopped before it marked the release leaves GitHub's latest
release behind the branch. The next run finds that and marks the release at the branch,
whatever holds a move, since the branch is already there.

Where an answer cannot be had, because PyPI, GitHub or git did not give it, nothing moves and
the run fails, where somebody sees it. Nothing is then printed on stdout, so the workflow's
outputs stay empty and its job that moves the branch does not run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT = "manuscript-guard"
#: How long PyPI has had a release, both its files, before it can be named.
AGE = timedelta(days=7)
#: While an open issue carries this label, the branch stays where it is.
HOLD_LABEL = "regression"
#: The only branch this script reads, and the only one stable.yml moves.
BRANCH = "stable"
#: A version as this project numbers them, and a release's tag.
VERSION = re.compile(r"\d+(?:\.\d+)*")
TAG = re.compile(r"v(\d+(?:\.\d+)*)")
COMMIT = re.compile(r"[0-9a-f]{40}")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
API = "https://api.github.com/"
PYPI = f"https://pypi.org/pypi/{PROJECT}/json"
#: The two files every release has on PyPI.
FILES = frozenset({"sdist", "bdist_wheel"})

#: A reader of a web address: its HTTP status and its JSON, None where it gave none.
Get = Callable[[str, Mapping[str, str]], tuple[int, object]]


@dataclass(frozen=True)
class Release:
    """A release as PyPI has it: when it had both its files, None where it lacks one, and
    whether any of its files is yanked."""

    version: str
    complete: datetime | None
    yanked: bool


@dataclass(frozen=True)
class Decision:
    """Whether the branch moves, why, the version it moves to and the named one before it."""

    move: bool
    why: str
    version: str = ""
    previous: str = ""


def numbers_of(version: str) -> tuple[int, ...]:
    """A version as numbers, so that 0.2.9 is below 0.2.10, with the zeros at its end left
    off, so that 0.2 and 0.2.0 are one version, as they are to PyPI."""
    numbers = [int(part) for part in version.split(".")]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers)


def line_of(version: str) -> tuple[int, int]:
    """The major and minor numbers of a version: 0.2.534 is on the line 0.2, and 1 on 1.0."""
    major, minor, *_ = [*(int(part) for part in version.split(".")), 0, 0]
    return major, minor


def decide(
    *,
    now: datetime,
    stable: str,
    latest: str | None,
    releases: Mapping[str, Release],
    tags: Mapping[str, str],
    descends: Callable[[str], bool],
    holds: list[int],
    ci: str,
) -> Decision:
    """Where the branch goes, by the rules above. `stable` is the version whose tag names the
    branch's commit, `latest` the one GitHub marks the latest release, `tags` each version's
    commit, `descends` whether a commit descends from the branch's, `holds` the open issues
    labelled HOLD_LABEL, and `ci` how the newest finished run of CI on main concluded."""
    if latest is None:
        raise SystemExit(
            "GitHub marks no release the latest, so the named release before the next one is "
            "not known: nothing moves"
        )
    if numbers_of(latest) > numbers_of(stable):
        raise SystemExit(
            f"GitHub marks v{latest} the latest release, past v{stable}, where {BRANCH} is: "
            "a release was marked outside these rules, and nothing moves until the two agree"
        )
    if numbers_of(latest) < numbers_of(stable):
        return Decision(
            True,
            f"v{stable} was named by the rules on a run that moved {BRANCH} to it and stopped "
            f"before it marked the release, which GitHub's latest, v{latest}, shows: this run "
            "marks it",
            stable,
            latest,
        )
    if holds:
        named = ", ".join(f"#{number}" for number in holds)
        return Decision(
            False, f"open and labelled {HOLD_LABEL}: {named}; {BRANCH} stays at v{stable}"
        )
    if ci != "success":
        return Decision(
            False,
            f"the newest run of CI on main that finished concluded {ci or 'nothing'}: "
            f"{BRANCH} stays at v{stable}",
        )
    return _newest(now, stable, releases, tags, descends)


def _newest(
    now: datetime,
    stable: str,
    releases: Mapping[str, Release],
    tags: Mapping[str, str],
    descends: Callable[[str], bool],
) -> Decision:
    """The newest release past `stable` that can be named, one minor line on at most. The next
    line is the lowest past the branch's with a release on PyPI not yanked, ready or not: a
    line whose releases are all too young, or lack a file, is not stepped over. One whose
    every release is yanked is no line."""
    ready = [
        version
        for version, release in releases.items()
        if numbers_of(version) > numbers_of(stable)
        and release.complete is not None
        and now - release.complete >= AGE
        and not release.yanked
        and version in tags
        and descends(tags[version])
    ]
    beyond = sorted(
        {
            line_of(version)
            for version, release in releases.items()
            if numbers_of(version) > numbers_of(stable) and not release.yanked
        }
        - {line_of(stable)}
    )
    lines = {line_of(stable), *beyond[:1]}
    within = [version for version in ready if line_of(version) in lines]
    if not within:
        return Decision(
            False,
            f"no release past v{stable} has had both its files on PyPI for {AGE.days} days, "
            f"unyanked, with its tag on a commit after {BRANCH}'s: {BRANCH} stays at v{stable}",
        )
    chosen = max(within, key=numbers_of)
    since = releases[chosen].complete
    return Decision(
        True,
        f"v{chosen} is named by the rules: both its files on PyPI since {since:%Y-%m-%d}, "
        f"{AGE.days} days or more, none yanked; no open issue labelled {HOLD_LABEL}; CI "
        f"passed on main; the newest such release within one minor line of v{stable}",
        chosen,
        stable,
    )


# ---------------------------------------------------------------------------- what PyPI has


#: A time as PyPI writes it: a date, a time, a fraction of a second of any length or none,
#: and a zone. Python 3.10's `datetime.fromisoformat` reads neither `Z` nor a fraction of
#: other than three or six digits, so the fraction is made six digits first.
MOMENT = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)")


def _moment(text: object) -> datetime:
    found = MOMENT.fullmatch(text) if isinstance(text, str) else None
    if found is None:
        raise ValueError(f"{text!r} is not a time with its zone")
    whole, fraction, zone = found.groups()
    micro = (fraction or "")[:6].ljust(6, "0")
    return datetime.fromisoformat(f"{whole}.{micro}{'+00:00' if zone == 'Z' else zone}")


def releases_from(document: object) -> dict[str, Release]:
    """Every release PyPI's JSON document lists, by version. A version written other than in
    digits and dots is not one this project makes, and is left out; a document of another
    shape stops the run."""
    listed = document.get("releases") if isinstance(document, dict) else None
    if not isinstance(listed, dict):
        raise SystemExit("PyPI's document lists no releases: nothing moves")
    found = {}
    for version, files in listed.items():
        if not VERSION.fullmatch(str(version)):
            continue
        if not isinstance(files, list) or not all(isinstance(file, dict) for file in files):
            raise SystemExit(f"PyPI lists the files of {version} in an unknown form: nothing moves")
        try:
            uploaded = [_moment(file.get("upload_time_iso_8601")) for file in files]
        except ValueError as unread:
            raise SystemExit(f"PyPI's times for {version}: {unread}; nothing moves") from unread
        kinds = {file.get("packagetype") for file in files}
        complete = max(uploaded) if kinds >= FILES else None
        yanked = any(file.get("yanked") is not False for file in files)
        found[version] = Release(version, complete, yanked)
    return found


# -------------------------------------------------------------------------- what GitHub says


def http_get(url: str, headers: Mapping[str, str]) -> tuple[int, object]:
    """The status of a fixed https address and its JSON. A refusal is a status, with nothing;
    no answer at all, or one that is not JSON, stops the run."""
    request = urllib.request.Request(url, headers=dict(headers))
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310 - fixed https
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as refused:
        return refused.code, None
    except (OSError, ValueError) as failed:
        raise SystemExit(f"{url} could not be read ({failed}): nothing moves") from failed


def read(url: str, token: str, get: Get, *, missing_ok: bool = False) -> object:
    """A document, from PyPI or GitHub. GitHub's token goes to GitHub alone. Anything but a
    200 stops the run, except a 404 where `missing_ok`, which reads as None."""
    headers = {"Accept": "application/json"}
    if url.startswith(API):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
    status, document = get(url, headers)
    if status == 404 and missing_ok:
        return None
    if status != 200:
        raise SystemExit(f"{url} answered {status}: nothing moves")
    return document


def branch_commit(repository: str, token: str, get: Get) -> str:
    document = read(f"{API}repos/{repository}/branches/{BRANCH}", token, get)
    commit = document.get("commit") if isinstance(document, dict) else None
    sha = commit.get("sha") if isinstance(commit, dict) else None
    if not isinstance(sha, str) or not COMMIT.fullmatch(sha):
        raise SystemExit(f"GitHub names no commit for {BRANCH}: nothing moves")
    return sha


def latest_named(repository: str, token: str, get: Get) -> str | None:
    """The version of the release GitHub marks the latest, None where it marks none."""
    url = f"{API}repos/{repository}/releases/latest"
    document = read(url, token, get, missing_ok=True)
    if document is None:
        return None
    tag = document.get("tag_name") if isinstance(document, dict) else None
    named = TAG.fullmatch(tag) if isinstance(tag, str) else None
    if named is None:
        raise SystemExit(f"GitHub's latest release has the tag {tag!r}, not a release's")
    return named.group(1)


def open_holds(repository: str, token: str, get: Get) -> list[int]:
    """The open issues labelled HOLD_LABEL. A label nobody made has none."""
    url = f"{API}repos/{repository}/issues?labels={HOLD_LABEL}&state=open&per_page=100"
    issues = read(url, token, get)
    if not isinstance(issues, list) or not all(isinstance(issue, dict) for issue in issues):
        raise SystemExit("GitHub's list of open issues is not a list: nothing moves")
    numbers = [issue.get("number") for issue in issues]
    if not all(isinstance(number, int) for number in numbers):
        raise SystemExit("an open issue has no number: nothing moves")
    return sorted(numbers)


def main_ci(repository: str, token: str, get: Get) -> str:
    """How the newest run of CI on main that has finished concluded, "" where none has."""
    url = (
        f"{API}repos/{repository}/actions/workflows/ci.yml/runs"
        "?branch=main&event=push&status=completed&per_page=1"
    )
    document = read(url, token, get)
    runs = document.get("workflow_runs") if isinstance(document, dict) else None
    if not isinstance(runs, list):
        raise SystemExit("GitHub's list of CI's runs is not a list: nothing moves")
    if not runs:
        return ""
    conclusion = runs[0].get("conclusion") if isinstance(runs[0], dict) else None
    return conclusion if isinstance(conclusion, str) else ""


# ----------------------------------------------------------------------------- what git has


def _git(checkout: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=checkout, capture_output=True, text=True, timeout=60
    )


def tagged(checkout: Path) -> dict[str, str]:
    """Each release's version and the commit its tag names, an annotated tag's peeled."""
    shown = _git(
        checkout,
        "for-each-ref",
        "--format=%(refname:strip=2) %(objectname) %(*objectname)",
        "refs/tags/v*",
    )
    if shown.returncode != 0:
        raise SystemExit(f"git could not list the tags ({shown.stderr.strip()}): nothing moves")
    found = {}
    for line in shown.stdout.splitlines():
        name, *objects = line.split()
        named = TAG.fullmatch(name)
        if named and objects:
            found[named.group(1)] = objects[-1]
    return found


def version_at(commit: str, tags: Mapping[str, str]) -> str:
    """The version whose tag names the branch's commit. The branch takes no commit of its
    own, so one no tag names stops the run."""
    versions = [version for version, tagged_at in tags.items() if tagged_at == commit]
    if not versions:
        raise SystemExit(
            f"{BRANCH} is at {commit}, which no release's tag names: it takes no commit of its "
            "own, and nothing moves until it is at a release"
        )
    return max(versions, key=numbers_of)


def descends(checkout: Path, ancestor: str, commit: str) -> bool:
    """Whether `commit` is `ancestor` or comes after it. Anything git cannot answer stops."""
    asked = _git(checkout, "merge-base", "--is-ancestor", ancestor, commit)
    if asked.returncode not in (0, 1):
        raise SystemExit(
            f"git could not say whether {commit} descends from {ancestor} "
            f"({asked.stderr.strip()}): nothing moves"
        )
    return asked.returncode == 0


# ---------------------------------------------------------------------------------- the run


def report(why: str) -> None:
    print(why, file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as page:
            page.write(f"{why}\n")


def main(argv: list[str], *, get: Get = http_get, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--checkout", type=Path, default=Path.cwd())
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    args = parser.parse_args(argv[1:])
    if not REPOSITORY.fullmatch(args.repository):
        raise SystemExit(f"{args.repository!r} is not a repository: nothing moves")
    token = os.environ.get("GH_TOKEN", "")
    tags = tagged(args.checkout)
    at = branch_commit(args.repository, token, get)
    decision = decide(
        now=now or datetime.now(timezone.utc),
        stable=version_at(at, tags),
        latest=latest_named(args.repository, token, get),
        releases=releases_from(read(PYPI, token, get)),
        tags=tags,
        descends=lambda commit: descends(args.checkout, at, commit),
        holds=open_holds(args.repository, token, get),
        ci=main_ci(args.repository, token, get),
    )
    report(decision.why)
    print(f"move={'true' if decision.move else 'false'}")
    if decision.move:
        print(f"tag=v{decision.version}")
        print(f"commit={tags[decision.version]}")
        print(f"previous=v{decision.previous}")
        print(f"why={decision.why}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
